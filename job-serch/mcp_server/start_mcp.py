"""Prepare the local checkout and run the existing Job Search tunnel in the foreground."""
import argparse
from contextlib import contextmanager
import fcntl
import getpass
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import warnings

PROFILE = "job-search"
KEY_NAME = "CONTROL_PLANE_API_KEY"
SERVICE = "Job Search MCP Runtime"
ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "job-serch"
SERVER = MODULE / "mcp_server/server.py"
REQUIREMENTS = SERVER.with_name("requirements.txt")
HARNESS = MODULE / "harness/run.py"
MODULE_VENV = MODULE / ".venv"
LEGACY_VENV = ROOT / ".venv"
# Keep existing installs working; never move a virtualenv or rewrite a profile.
# A present (even dangling) module symlink must fail validation, not fall back.
VENV = (MODULE_VENV if MODULE_VENV.exists() or MODULE_VENV.is_symlink()
        or not (LEGACY_VENV.exists() or LEGACY_VENV.is_symlink()) else LEGACY_VENV)
PYTHON = VENV / "bin/python"
DEFAULT_DATA = "~/.job-search-mcp"
DEFAULT_INBOX = "~/Downloads/job-search-inputs"
TUNNEL_FLAGS = (
    "--profile", PROFILE, "--control-plane.api-key", f"env:{KEY_NAME}",
    "--log.file=stdout", "--log.http-raw-unsafe=false", "--tracing.enabled=false",
)
KEY_PATTERN = re.compile(r"\bsk-[A-Za-z0-9_-]{12,}")


class StartError(Exception):
    pass


def step(number, label):
    print(f"[{number}/7] {label}", flush=True)


def capture(argv, env, timeout=30):
    """Keep third-party output private until its fields have been checked."""
    return subprocess.run(argv, env=env, text=True, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)


def git(env, *args):
    result = capture(["git", *args], env, timeout=90)
    if result.returncode:
        operation = "merge" if args[0] == "-c" else args[0]
        raise StartError(f"Git {operation} 단계 실패 (종료 코드 {result.returncode}). 저장소 상태와 origin 접근을 확인하세요.")
    return result.stdout.strip()


def inspect_checkout(env, *, update=False, clean=False):
    if Path(git(env, "rev-parse", "--show-toplevel")).resolve() != ROOT:
        raise StartError("Job Search MCP 체크아웃 루트에서 실행해야 합니다.")
    branch = git(env, "branch", "--show-current")
    changes = git(env, "--no-optional-locks", "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none")
    print(f"  브랜치 {branch or '(분리된 HEAD)'} · {'로컬 변경 있음' if changes else '작업 트리 깨끗함'}", flush=True)
    if clean and changes:
        raise StartError("로컬 변경 또는 미추적 파일이 있습니다. git status로 확인하고 깨끗한 체크아웃에서 다시 실행하세요.")
    if update and branch != "main":
        raise StartError("자동 업데이트는 main에서만 가능합니다. 브랜치를 확인하거나 --no-update로 현재 코드를 실행하세요.")


def fast_forward(env):
    git(env, "fetch", "--no-tags", "--no-recurse-submodules", "origin", "refs/heads/main:refs/remotes/origin/main")
    head = git(env, "rev-parse", "HEAD")
    remote = git(env, "rev-parse", "refs/remotes/origin/main")
    if head == remote:
        print(f"  이미 최신 ({head[:8]})", flush=True)
        return
    check = capture(["git", "merge-base", "--is-ancestor", head, remote], env)
    if check.returncode:
        raise StartError("로컬 main이 origin/main보다 앞서 있거나 이력이 갈라졌습니다. 커밋을 확인하세요.")
    inspect_checkout(env, update=True, clean=True)
    git(env, "-c", "submodule.recurse=false", "merge", "--ff-only", remote)
    print(f"  fast-forward 완료 ({head[:8]} → {remote[:8]})", flush=True)


def private_directory(path, label, *, create=False, optional=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return
        if not create:
            raise StartError(f"{label} 폴더가 없습니다. 시작 모드에서 준비하거나 소유권과 경로를 확인하세요.") from None
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
            or info.st_mode & 0o077 or not os.access(path, os.R_OK | os.W_OK | os.X_OK)):
        raise StartError(f"{label} 폴더에는 소유자만 읽고 쓸 수 있어야 합니다. 실제 디렉터리와 권한을 확인하세요.")


def open_lock(path, *, create=False):
    flags = os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_RDWR | os.O_CREAT if create else os.O_RDONLY)
    fd = os.open(path, flags, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
            raise StartError("실행 잠금 파일의 소유권 또는 형식이 올바르지 않습니다.")
        return fd
    except BaseException:
        os.close(fd)
        raise


@contextmanager
def launch_lock():
    folder = Path.home() / ".cache/job-search-mcp"
    private_directory(folder, "실행 잠금", create=True)
    fd = open_lock(folder / "start.lock", create=True)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StartError("Job Search MCP 시작 스크립트 또는 이 스크립트가 시작한 터널이 이미 실행 중입니다.") from None
        yield fd
    finally:
        os.close(fd)


def runner_is_busy(data):
    try:
        fd = open_lock(data / ".runner.lock")
    except FileNotFoundError:
        return False
    try:
        try:
            # The existing Runner uses an exclusive flock. This shared probe
            # reads no run data and releases its own descriptor immediately.
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False
    finally:
        os.close(fd)


def tunnel_is_running(env):
    listing = capture(["ps", "-axww", "-o", "args="], env)
    if listing.returncode:
        raise StartError("ps로 실행 중인 터널을 확인하지 못했습니다.")
    for line in listing.stdout.splitlines():
        try:
            parts = shlex.split(line)
        except ValueError:
            continue
        if len(parts) < 2 or Path(parts[0]).name != "tunnel-client" or parts[1] != "run":
            continue
        profile = None
        for i, part in enumerate(parts[2:], 2):
            name, sep, value = part.partition("=")
            if name in {"--profile", "--profile-file"}:
                selected = value if sep else (parts[i+1] if i+1 < len(parts) else "")
                profile = Path(selected).stem if name == "--profile-file" else selected
        # A manually started daemon without a visible profile might use the
        # same profile via its environment. Leave it alone and fail closed.
        if not profile or profile == PROFILE:
            return True
    return False


def ensure_idle(env, data):
    if runner_is_busy(data):
        raise StartError("선택된 데이터 폴더의 MCP 서버 또는 하네스가 이미 실행 중입니다. 현재 작업을 먼저 확인하세요.")
    if tunnel_is_running(env):
        raise StartError("같은 프로필이거나 프로필을 확인할 수 없는 터널이 이미 실행 중입니다.")


def validate_files():
    for path in (SERVER, HARNESS, REQUIREMENTS):
        if not path.is_file() or path.is_symlink() or not os.access(path, os.R_OK):
            raise StartError(f"필수 파일을 읽을 수 없습니다. {path.relative_to(ROOT)}")


def prepare_python(env, *, check=False):
    if sys.version_info < (3, 10):
        raise StartError("Python 3.10 이상이 필요합니다.")
    venv = VENV
    if venv.is_symlink():
        raise StartError(".venv가 심볼릭 링크입니다. 저장소 안의 가상환경을 사용하세요.")
    if not venv.exists():
        if check:
            raise StartError(".venv가 없습니다. 시작 모드에서 가상환경을 생성합니다.")
        result = capture(["python3", "-m", "venv", str(venv)], env, timeout=180)
        if result.returncode:
            raise StartError("가상환경 생성에 실패했습니다. Python의 venv와 ensurepip를 확인하세요.")
    if not ((venv / "pyvenv.cfg").is_file() and PYTHON.is_file() and os.access(PYTHON, os.X_OK)):
        raise StartError("기존 .venv가 불완전합니다. 해당 가상환경을 확인하세요.")
    probe = "import sys; sys.exit(sys.prefix == sys.base_prefix or sys.version_info < (3, 10))"
    if capture([str(PYTHON), "-I", "-B", "-c", probe], env).returncode:
        raise StartError(".venv Python을 실행할 수 없거나 Python 3.10 미만입니다.")


def prepare_dependencies(env, *, check=False):
    pip = [str(PYTHON), "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check"]
    requirements = ["--require-hashes", "-r", str(REQUIREMENTS)]
    probe = capture([*pip, "install", "--dry-run", "--no-index", *requirements], env)
    if "no such option: --dry-run" in probe.stderr:
        raise StartError(".venv의 pip 22.2 이상이 필요합니다. 가상환경의 pip를 확인하세요.")
    if probe.returncode or "Would install" in probe.stdout:
        if check:
            raise StartError("설치된 의존성이 requirements.txt를 충족하지 않습니다. 시작 모드에서 설치하세요.")
        print("  누락되거나 요구 범위를 벗어난 의존성을 설치합니다.", flush=True)
        result = subprocess.run([*pip, "install", *requirements], env=env, timeout=600, check=False)
        if result.returncode:
            raise StartError(f"의존성 설치 실패 (종료 코드 {result.returncode}). 위 pip 출력을 확인하세요.")
    else:
        print("  현재 설치된 패키지가 요구 범위를 충족합니다.", flush=True)
    if capture([*pip, "check"], env).returncode:
        raise StartError("가상환경의 패키지 의존성이 충돌합니다. .venv/bin/python -m pip check를 확인하세요.")


def installed_tunnel(env):
    executable = shutil.which("tunnel-client")
    if not executable:
        raise StartError("공식 tunnel-client를 설치하고 PATH에 추가하세요.")
    for override in ("TUNNEL_CLIENT_CONFIG", "TUNNEL_CLIENT_PROFILE_FILE"):
        if env.get(override):
            raise StartError(f"{override}가 프로필 선택에 영향을 줍니다. job-search 프로필을 쓰는 셸에서 실행하세요.")
    args = [executable, "profiles", "list", "--json"]
    if env.get("TUNNEL_CLIENT_PROFILE_DIR"):
        args += ["--profile-dir", env["TUNNEL_CLIENT_PROFILE_DIR"]]
    result = capture(args, env)
    try:
        profiles = json.loads(result.stdout) if result.returncode == 0 else []
        if any(profile["name"] == PROFILE for profile in profiles):
            return executable
    except (ValueError, TypeError, KeyError):
        pass
    raise StartError("tunnel-client의 job-search 프로필을 확인할 수 없습니다. profiles list로 설정을 확인하세요.")


def runtime_key(value, env):
    if not value:
        security = shutil.which("security")
        if security:
            account = pwd.getpwuid(os.getuid()).pw_name
            result = capture([security, "find-generic-password", "-s", SERVICE, "-a", account, "-w"], env)
            if result.returncode == 0:
                value = result.stdout.rstrip("\r\n")
    if not value:
        if not sys.stdin.isatty():
            raise StartError(f"{KEY_NAME}가 없습니다. 환경 변수, macOS 키체인 또는 터미널의 숨김 입력을 사용하세요.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                value = getpass.getpass("기존 Runtime API Key: ")
        except (getpass.GetPassWarning, EOFError):
            raise StartError("Runtime API Key를 화면에 숨겨 입력할 수 있는 터미널에서 실행하세요.") from None
    if not value or not value.isascii() or not 1 <= len(value) <= 4096 or not all(33 <= ord(c) <= 126 for c in value):
        raise StartError("Runtime API Key 값이 비어 있거나 잘못된 문자를 포함합니다.")
    return value


def redact(text, key):
    return KEY_PATTERN.sub("[가림]", text.replace(key, "[가림]"))


def diagnose(executable, env, key):
    result = capture([executable, "doctor", *TUNNEL_FLAGS, "--json"], env, timeout=90)
    try:
        report = json.loads(result.stdout)
        checks = {item["id"]: item for item in report["checks"]}
    except (ValueError, TypeError, KeyError):
        raise StartError(f"tunnel-client doctor가 유효한 진단 결과를 반환하지 않았습니다 (종료 코드 {result.returncode}).") from None
    if result.returncode or report.get("result") != "ok":
        failures = []
        for name, item in checks.items():
            if item.get("status") == "FAIL":
                summary = redact(str(item.get("summary", "")), key).splitlines()
                label = redact(str(name), key)
                failures.append(f"{label} ({summary[0][:240] if summary else '실패'})")
        detail = ", ".join(failures) or f"종료 코드 {result.returncode}"
        raise StartError(f"tunnel-client doctor 실패 — {detail}")
    if checks.get("config_source", {}).get("summary") != f"profile: {PROFILE}":
        raise StartError("tunnel-client가 job-search 프로필을 사용했는지 확인할 수 없습니다.")
    target = checks.get("mcp_target", {}).get("summary", "")
    try:
        command = shlex.split(target)
    except (ValueError, AttributeError):
        command = []
    if (len(command) < 2 or Path(os.path.abspath(command[0])) != PYTHON
            or Path(os.path.abspath(command[-1])) != SERVER
            or any(flag not in {"-I", "-B", "-u"} for flag in command[1:-1])):
        raise StartError("프로필 대상이 선택한 가상환경의 bin/python과 현재 server.py가 아닙니다. job-search의 stdio 설정을 확인하세요.")
    print("  doctor 통과 · 현재 체크아웃의 표준 입출력 서버 확인", flush=True)
    health = checks.get("health_listener", {}).get("summary", "")
    if health.startswith("will bind http://127.0.0.1:"):
        print(f"  준비 상태 확인 주소 {redact(health.removeprefix('will bind '), key)}/readyz", flush=True)


def run_tunnel(executable, env, key, lock_fd):
    proc = None
    requested = None

    def forward(signum, _frame):
        nonlocal requested
        if requested is not None:
            return
        requested = signum
        if proc is not None and proc.poll() is None:
            proc.send_signal(signum)

    handled = (signal.SIGINT, signal.SIGTERM)
    previous = {sig: signal.signal(sig, forward) for sig in handled}
    try:
        if requested is not None:
            return 128 + requested
        with subprocess.Popen([executable, "run", *TUNNEL_FLAGS], env=env, start_new_session=True,
                              pass_fds=(lock_fd,), text=True, encoding="utf-8", errors="replace",
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            if requested is not None:
                proc.send_signal(requested)
            for line in proc.stdout:
                print(redact(line, key), end="", flush=True)
            code = proc.wait()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    if requested is not None:
        print("Job Search 터널 종료 요청을 처리했습니다.", flush=True)
        return 128 + requested
    if not code:
        print("Job Search 터널이 정상 종료됐습니다.", flush=True)
        return 0
    code = 128 - code if code < 0 else code
    print(f"오류 — Job Search 터널 종료 코드 {code}. 위 터널 로그를 확인하세요.", file=sys.stderr)
    return code


def test_environment(env):
    with tempfile.TemporaryDirectory(prefix="job-search-launcher-tests-") as scratch:
        testing = {key: val for key, val in env.items() if not key.startswith("JOB_SEARCH_")}
        testing.update(JOB_SEARCH_DATA=str(Path(scratch) / "runs"),
                       JOB_SEARCH_INBOX=str(Path(scratch) / "inbox"))
        for directory in ("job-serch/mcp_server", "job-serch/harness/tests"):
            result = subprocess.run([str(PYTHON), "-B", "-m", "unittest", "discover", "-s", directory, "-v"],
                                    env=testing, check=False)
            if result.returncode:
                raise StartError(f"테스트 실패 — {directory}")
    print("MCP 서버와 하네스 테스트 통과.", flush=True)


def start(mode, env, key, lock_fd):
    data = Path(env.get("JOB_SEARCH_DATA", DEFAULT_DATA)).expanduser()
    inbox = Path(env.get("JOB_SEARCH_INBOX", DEFAULT_INBOX)).expanduser()
    checking = mode == "check"
    test_only = mode == "test"
    read_only = checking or test_only
    executable = None
    if not test_only:
        private_directory(data, "실행 데이터", optional=True)
        if lock_fd is not None:
            ensure_idle(env, data)
        executable = installed_tunnel(env)
    step(2, "최신 코드 확인")
    if mode == "update":
        fast_forward(env)
    else:
        print("  Git 업데이트 건너뜀", flush=True)
    step(3, "Python 환경 확인")
    validate_files()
    if not test_only:
        private_directory(inbox, "HTML 입력", create=not checking)
    prepare_python(env, check=read_only)
    step(4, "의존성 확인")
    prepare_dependencies(env, check=read_only)
    if test_only:
        step(5, "격리된 MCP 서버 및 하네스 테스트")
        test_environment(env)
        return 0
    if checking:
        print("로컬 환경 검사 통과. 인증과 터널 진단은 시작 모드에서 수행합니다.", flush=True)
        return 0
    step(5, "인증정보 확인")
    key = runtime_key(key, env)
    tunnel_env = {**env, KEY_NAME: key}
    step(6, "MCP 터널 진단")
    diagnose(executable, tunnel_env, key)
    ensure_idle(env, data)
    step(7, "Job Search MCP 실행")
    print("  터널이 현재 터미널에서 실행됩니다. 종료하려면 Ctrl+C를 누르세요.", flush=True)
    return run_tunnel(executable, tunnel_env, key, lock_fd)


def main():
    parser = argparse.ArgumentParser(prog="./start.sh", description="Job Search MCP와 기존 job-search 터널을 시작합니다.")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--no-update", dest="mode", action="store_const", const="local")
    options.add_argument("--check", dest="mode", action="store_const", const="check")
    options.add_argument("--test", dest="mode", action="store_const", const="test")
    parser.set_defaults(mode="update")
    mode = parser.parse_args().mode
    # Keep the exported key out of Git, pip, diagnostics helpers and tests.
    key = os.environ.pop(KEY_NAME, None)
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    os.chdir(ROOT)
    try:
        step(1, "Git 저장소 확인")
        launches = mode in {"update", "local"}
        inspect_checkout(env, update=mode == "update", clean=launches)
        if not launches:
            return start(mode, env, key, None)
        with launch_lock() as fd:
            return start(mode, env, key, fd)
    except StartError as exc:
        print(f"오류 — {exc}", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired as exc:
        program = Path(exc.cmd[0]).name
        print(f"오류 — {program} 응답 시간이 초과됐습니다 ({exc.timeout}초).", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"오류 — 실행 중 시스템 오류가 발생했습니다 ({exc.strerror or type(exc).__name__}).", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n실행 준비를 취소했습니다.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
