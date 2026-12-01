"""Offline black-box tests for the macOS launcher."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

SOURCE = Path(__file__).resolve().parents[2]
TOKEN = "fixture-secret-never-published"

FAKE_PYTHON = '''#!/usr/bin/env python3
import os, sys
from pathlib import Path
log = Path(os.environ["TEST_TRACE"])
args = sys.argv[1:]
with log.open("a") as f:
    f.write("python " + " ".join(args) + "\\n")
assert "CONTROL_PLANE_API_KEY" not in os.environ
if "install" in args:
    state = Path(__file__).parent.parent / "installed.txt"
    req = Path(args[args.index("-r")+1])
    if "--dry-run" in args:
        sys.exit(0 if state.exists() and state.read_bytes() == req.read_bytes() else 1)
    state.write_bytes(req.read_bytes())
if "unittest" in args:
    assert os.environ["JOB_SEARCH_DATA"] != str(Path.home()/".job-search-mcp")
    assert "JOB_SEARCH_OAUTH_ISSUER" not in os.environ
'''

FAKE_TUNNEL = '''#!/usr/bin/env python3
import json, os, signal, sys
from pathlib import Path
trace = Path(os.environ["TEST_TRACE"])
cmd = sys.argv[1]
key = os.environ.get("CONTROL_PLANE_API_KEY")
assert not key or key not in sys.argv
# Model the upstream CLI: an explicit empty path overrides environment/profile;
# a nonempty path is a literal file name, including the string "stdout".
if cmd in ("doctor", "run"):
    file_flags = [arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--log.file=")]
    log_file = file_flags[-1] if file_flags else os.environ.get("LOG_FILE", "")
    if log_file:
        Path(log_file).write_text("synthetic log")
    assert "--log.http-raw-unsafe=false" in sys.argv
    assert "--tracing.enabled=false" in sys.argv
with trace.open("a") as f:
    f.write("tunnel " + cmd + "\\n")
if cmd == "profiles":
    assert key is None
    print(json.dumps([{"name":"job-search", "path": str(Path.home()/"job-search.yaml")}]))
elif cmd == "doctor":
    assert key
    fail = os.environ.get("TEST_DOCTOR_FAILURE")
    print(json.dumps({"result":"fail" if fail else "ok",
       "failed_checks":["health_listener"] if fail else [],
       "checks":[{"id":"config_source", "status":"PASS", "summary":"profile: job-search"},
                 {"id":"mcp_target", "status":"PASS", "summary":
                     os.environ.get("TEST_TARGET", str(Path.cwd()/"job-serch/.venv/bin/python")+" "+str(Path.cwd()/"job-serch/mcp_server/server.py"))},
                 {"id":"health_listener", "status":"FAIL" if fail else "PASS",
                     "summary": "health address busy " + key if fail else "will bind http://127.0.0.1:8080"}]}))
    sys.exit(1 if fail else 0)
else:
    assert key
    assert "--profile" in sys.argv and sys.argv[sys.argv.index("--profile")+1] == "job-search"
    print("tunnel started "+key, flush=True)
    if os.environ.get("TEST_RUN_WAIT"):
        def stop(sig, _frame):
            with trace.open("a") as f:
                f.write("tunnel stopped "+str(sig)+"\\n")
            raise SystemExit(0)
        signal.signal(signal.SIGINT, stop)
        signal.signal(signal.SIGTERM, stop)
        with trace.open("a") as f:
            f.write("tunnel ready for signal\\n")
        while True:
            signal.pause()
    sys.exit(int(os.environ.get("TEST_RUN_EXIT","0")))
'''


class LauncherTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="job-start-test-")
        self.addCleanup(temp.cleanup)
        self.workspace = Path(temp.name)
        self.home = self.workspace/"home"
        self.home.mkdir(mode=0o700)
        self.repo = self.workspace/"checkout"
        self.repo.mkdir()
        self.remote = self.workspace/"upstream.git"
        self.trace = self.workspace/"trace"
        self.bin = self.workspace/"bin"
        self.bin.mkdir()
        self.data = self.home/".job-search-mcp"
        self.data.mkdir(mode=0o700)
        self.inbox = self.home/"Downloads/job-search-inputs"
        self.inbox.mkdir(mode=0o700, parents=True)
        self.env = {key:value for key,value in os.environ.items() if not key.startswith(
            ("JOB_SEARCH_", "TUNNEL_CLIENT_", "CONTROL_PLANE_", "GIT_"))}
        self.env.update(HOME=str(self.home), PATH=str(self.bin)+os.pathsep+os.environ["PATH"],
                        CONTROL_PLANE_API_KEY=TOKEN, TEST_TRACE=str(self.trace),
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for name in ("job-serch/start.sh", ".gitignore", "job-serch/mcp_server/start_mcp.py"):
            source = SOURCE/name
            if source.is_file():
                target = self.repo/name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        for name in ("job-serch/mcp_server/server.py", "job-serch/harness/run.py",
                     "job-serch/mcp_server/requirements.txt"):
            target = self.repo/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("fixture>=1\n" if name.endswith(".txt") else "# fixture\n")
        self.requirements = self.repo/"job-serch/mcp_server/requirements.txt"
        self.program(self.bin/"tunnel-client", FAKE_TUNNEL)
        (self.home/"job-search.yaml").write_text("# offline fixture profile\n")
        self.program(self.bin/"security", '''#!/usr/bin/env python3
import os, sys
assert "CONTROL_PLANE_API_KEY" not in os.environ
if os.environ.get("TEST_KEYCHAIN_VALUE"):
    assert "find-generic-password" in sys.argv and "-w" in sys.argv
    print(os.environ["TEST_KEYCHAIN_VALUE"])
else:
    sys.exit(44)
''')
        self.stub_venv()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "launcher@example.test")
        self.git("add", "--", "job-serch")
        self.git("add", "--", ".gitignore")
        self.git("commit", "-m", "fixture")
        self.git("init", "--bare", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "origin", "main")

    @staticmethod
    def program(path, source):
        path.write_text(source)
        path.chmod(0o700)

    def git(self, *args, root=None):
        return subprocess.check_output(["git", *args], cwd=root or self.repo, env=self.env,
                                       stderr=subprocess.STDOUT, text=True).strip()

    def stub_venv(self, relative="job-serch/.venv"):
        venv = self.repo/relative
        (venv/"bin").mkdir(parents=True, exist_ok=True)
        self.program(venv/"bin/python", FAKE_PYTHON)
        (venv/"pyvenv.cfg").write_text("home = fixture\n")
        (venv/"installed.txt").write_bytes(self.requirements.read_bytes())

    def run_start(self, *args, env=None):
        return subprocess.run([str(self.repo/"job-serch/start.sh"), *args], cwd=self.workspace, env=env or self.env,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=12)

    def history(self):
        return self.trace.read_text() if self.trace.exists() else ""

    def successful(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn(TOKEN, result.stdout + result.stderr)

    def publish_requirements(self, content):
        other = self.workspace/"upstream-checkout"
        self.git("clone", "--branch", "main", str(self.remote), str(other))
        self.git("config", "user.name", "Test", root=other)
        self.git("config", "user.email", "launcher@example.test", root=other)
        (other/self.requirements.relative_to(self.repo)).write_text(content)
        self.git("add", "job-serch/mcp_server/requirements.txt", root=other)
        self.git("commit", "-m", "new dependencies", root=other)
        self.git("push", "origin", "main", root=other)

    def test_normal_up_to_date_run_preserves_existing_work(self):
        files = {self.data/"evaluation.sqlite":b"sqlite fixture", self.data/"run.csv":b"row,fixture",
                 self.inbox/"page.html":b"<html>fixture</html>"}
        for file, data in files.items():
            file.write_bytes(data)
        before = self.git("rev-parse", "HEAD")
        result = self.run_start()
        self.successful(result)
        self.assertIn("이미 최신", result.stdout)
        self.assertIn("tunnel doctor\ntunnel run", self.history())
        self.assertNotIn("install -r", self.history())
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.assertTrue(all(path.read_bytes() == data for path,data in files.items()))

    def test_dependency_change_is_installed_once_after_fast_forward(self):
        self.publish_requirements("fixture>=2\n")
        self.successful(self.run_start())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main"))
        self.assertEqual(sum(" -r " in line and " install " in line and "--dry-run" not in line
                             for line in self.history().splitlines()), 1)
        self.successful(self.run_start("--no-update"))
        self.assertEqual(sum(" -r " in line and " install " in line and "--dry-run" not in line
                             for line in self.history().splitlines()), 1)

    def test_dirty_or_wrong_branch_stops_before_tunnel(self):
        self.requirements.write_text("local edit\n")
        with open(self.repo/"private.html","w") as file:
            file.write("local file")
        for args in ((), ("--no-update",)):
            result = self.run_start(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("로컬 변경", result.stderr)
        self.assertFalse(self.history())
        self.git("restore", "job-serch/mcp_server/requirements.txt")
        (self.repo/"private.html").unlink()
        self.git("switch", "-c", "local-branch")
        result = self.run_start()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("main", result.stderr)
        self.successful(self.run_start("--no-update"))

    def test_check_is_read_only_and_no_update_never_fetches(self):
        self.publish_requirements("fixture>=2\n")
        keyless = self.env.copy()
        keyless.pop("CONTROL_PLANE_API_KEY")
        result = self.run_start("--check", env=keyless)
        self.successful(result)
        self.assertNotIn("tunnel doctor", self.history())
        self.assertNotIn("tunnel run", self.history())
        self.assertFalse((self.home/".cache/job-search-mcp").exists())
        before = self.git("rev-parse","HEAD")
        self.successful(self.run_start("--no-update"))
        self.assertEqual(self.git("rev-parse","HEAD"), before)

    def test_missing_venv_is_created_only_when_starting(self):
        shutil.rmtree(self.repo/"job-serch/.venv")
        real = shutil.which("python3")
        self.program(self.bin/"python3", f'''#!/bin/bash
if [[ "${{1-}}" = "-m" && "${{2-}}" = "venv" ]]; then
  mkdir -p "$3/bin"
  printf "fixture\\n" > "$3/pyvenv.cfg"
  cp "$HOME/fake-python" "$3/bin/python"
  printf "venv created\\n" >> "$TEST_TRACE"
  exit 0
fi
exec "{real}" "$@"
''')
        self.program(self.home/"fake-python", FAKE_PYTHON.replace("#!/usr/bin/env python3", "#!"+real))
        self.assertNotEqual(self.run_start("--check").returncode, 0)
        self.assertFalse((self.repo/"job-serch/.venv").exists())
        target = self.repo/"job-serch/.venv/bin/python"
        env = {**self.env, "TEST_TARGET": str(target) + " " + str(self.repo/"job-serch/mcp_server/server.py")}
        self.successful(self.run_start("--no-update", env=env))
        self.assertIn("venv created", self.history())
        self.assertTrue(target.is_file())
        self.assertFalse((self.repo/".venv").exists())

    def test_missing_key_fails_headless_and_keychain_supply_is_masked(self):
        keyless = self.env.copy()
        keyless.pop("CONTROL_PLANE_API_KEY")
        failed = self.run_start("--no-update", env=keyless)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("CONTROL_PLANE_API_KEY", failed.stderr)
        self.assertNotIn("tunnel doctor", self.history())
        self.successful(self.run_start("--no-update", env={**keyless,"TEST_KEYCHAIN_VALUE":TOKEN}))

    def test_hidden_interactive_input(self):
        keyless = self.env.copy()
        keyless.pop("CONTROL_PLANE_API_KEY")
        pid, fd = pty.fork()
        if pid == 0:
            os.execve(self.repo/"job-serch/start.sh", ["start.sh","--no-update"], keyless)
        output = bytearray()
        supplied = False
        try:
            deadline = time.monotonic()+10
            while time.monotonic() < deadline:
                if not select.select([fd], [], [], 1)[0]:
                    continue
                try:
                    entry = os.read(fd,4096)
                except OSError:
                    break
                if not entry:
                    break
                output.extend(entry)
                if not supplied and b"Runtime API Key:" in output:
                    os.write(fd,(TOKEN+"\n").encode())
                    supplied = True
            waited, status = os.waitpid(pid, os.WNOHANG)
            while not waited and time.monotonic() < deadline:
                time.sleep(.01)
                waited, status = os.waitpid(pid, os.WNOHANG)
            if not waited:
                os.kill(pid, signal.SIGTERM)
                os.waitpid(pid, 0)
                self.fail("interactive launcher did not finish")
            self.assertEqual(os.waitstatus_to_exitcode(status),0)
            self.assertTrue(supplied)
            self.assertNotIn(TOKEN.encode(),output)
            self.assertIn(b"tunnel started",output)
        finally:
            os.close(fd)

    def test_doctor_failure_and_wrong_checkout_never_start(self):
        for extra in ({"TEST_DOCTOR_FAILURE":"1"}, {"TEST_TARGET":str(self.workspace / "other/.venv/bin/python") + " " + str(self.workspace / "other/server.py")}):
            result = self.run_start("--no-update", env={**self.env, **extra})
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(TOKEN, result.stdout+result.stderr)
        self.assertNotIn("tunnel run", self.history())

    def test_server_lock_prevents_start_without_fetch_or_doctor(self):
        lock = self.data/".runner.lock"
        lock.touch(mode=0o600)
        with lock.open("rb") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.run_start()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("실행 중", result.stderr)
            self.assertNotIn("tunnel doctor", self.history())

    def test_manual_tunnel_process_is_detected(self):
        self.program(self.bin/"ps", '#!/bin/sh\nprintf "%s\\n" "/opt/tunnel-client run --profile job-search"\n')
        result = self.run_start()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("터널", result.stderr)
        self.assertNotIn("tunnel doctor", self.history())

    def test_concurrent_start_and_ctrl_c_release_the_lock(self):
        with subprocess.Popen([self.repo/"job-serch/start.sh","--no-update"], cwd=self.repo,
                 env={**self.env,"TEST_RUN_WAIT":"1"}, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                deadline = time.monotonic()+7
                while proc.poll() is None and "tunnel ready for signal" not in self.history() and time.monotonic()<deadline:
                    time.sleep(.03)
                self.assertIn("tunnel ready for signal", self.history())
                duplicate = self.run_start("--no-update")
                self.assertNotEqual(duplicate.returncode,0)
                self.assertEqual(self.history().count("tunnel run"),1)
                proc.send_signal(signal.SIGINT)
                out, err = proc.communicate(timeout=5)
                self.assertEqual(proc.returncode, 130, (out,err))
                self.assertIn("tunnel stopped 2", self.history())
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=5)
        self.successful(self.run_start("--no-update"))

    def test_tunnel_error_is_reported_without_exposing_key(self):
        result = self.run_start("--no-update", env={**self.env,"TEST_RUN_EXIT":"7"})
        self.assertEqual(result.returncode,7)
        self.assertNotIn(TOKEN,result.stdout+result.stderr)
        self.assertIn("7",result.stderr)

    def test_help_and_test_modes_do_not_start_tunnel(self):
        keyless = self.env.copy()
        keyless.pop("CONTROL_PLANE_API_KEY")
        keyless["JOB_SEARCH_OAUTH_ISSUER"] = "https://fixture.example"
        self.successful(self.run_start("--help",env=keyless))
        self.assertFalse(self.history())
        self.successful(self.run_start("--test",env=keyless))
        self.assertIn("job-serch/mcp_server", self.history())
        self.assertIn("job-serch/harness/tests", self.history())
        self.assertNotIn("tunnel run", self.history())

    def test_ahead_or_diverged_main_is_left_untouched(self):
        self.git("commit", "--allow-empty", "-m", "local only")
        head = self.git("rev-parse", "HEAD")
        self.publish_requirements("fixture>=2\n")
        result = self.run_start()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("이력이 갈라졌습니다", result.stderr)
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertNotIn("tunnel doctor", self.history())

    def test_test_mode_never_installs_into_the_operating_environment(self):
        (self.repo/"job-serch/.venv/installed.txt").unlink()
        result = self.run_start("--test")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.repo/"job-serch/.venv/installed.txt").exists())
        self.assertNotIn("tunnel", self.history())

    def test_module_is_only_entry_and_venv_is_ignored(self):
        self.assertFalse((SOURCE/"start.sh").exists())
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.successful(self.run_start("--no-update"))
        self.assertFalse((self.repo/".venv").exists())

    def test_root_venv_is_not_used_or_modified(self):
        self.stub_venv(".venv")
        legacy = self.repo/".venv/installed.txt"
        legacy.write_text("legacy fixture")
        self.successful(self.run_start("--no-update"))
        self.assertEqual(legacy.read_text(), "legacy fixture")
        shutil.rmtree(self.repo/"job-serch/.venv")
        result = self.run_start("--check")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(".venv", result.stderr)
        self.assertFalse((self.repo/"job-serch/.venv").exists())
        self.assertEqual(legacy.read_text(), "legacy fixture")

    def test_legacy_profile_is_rejected(self):
        self.stub_venv(".venv")
        env = {**self.env, "TEST_TARGET": str(self.repo/".venv/bin/python") + " " + str(self.repo/"job-serch/mcp_server/server.py")}
        result = self.run_start("--no-update", env=env)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("프로필 대상", result.stderr)
        self.assertNotIn("tunnel run", self.history())

    def test_module_venv_symlink_is_rejected(self):
        shutil.rmtree(self.repo/"job-serch/.venv")
        self.stub_venv(".venv")
        (self.repo/"job-serch/.venv").symlink_to(self.repo/".venv", target_is_directory=True)
        result = self.run_start("--no-update")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("심볼릭 링크", result.stderr)
        self.assertNotIn("tunnel run", self.history())


    def test_tunnel_logs_use_masked_stream_and_keep_checkout_clean(self):
        env = {**self.env, "LOG_FILE": str(self.repo/"env.log")}
        for args in ((), ("--no-update",)):
            result = self.run_start(*args, env=env)
            self.successful(result)
            self.assertIn("tunnel started [가림]", result.stdout)
            self.assertFalse((self.repo/"stdout").exists())
            self.assertFalse((self.repo/"env.log").exists())
            self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.history().count("tunnel doctor"), 2)
        self.assertEqual(self.history().count("tunnel run"), 2)
