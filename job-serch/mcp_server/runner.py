"""Single-tenant job runner. No arbitrary commands or paths."""
import hashlib
import http.client
import importlib
import importlib.metadata
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import ssl
from urllib.parse import urlsplit
import uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from stage_inputs import load_staged, StageError

HARNESS = Path(__file__).resolve().parents[1] / "harness/run.py"
MAX_FILE = 12 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024
MAX_RUNS = 20

def sha(data):
    return hashlib.sha256(data).hexdigest()

def save(path, obj):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)

class UploadError(ValueError):
    """A public diagnostic whose message/details never contain signed URLs or file bytes."""
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code = code
        self.details = details

def file_host(file):
    try:
        raw = file["download_url"]
        if not isinstance(raw, str) or any(ord(c) <= 32 or ord(c) == 127 for c in raw) or "\\" in raw:
            raise ValueError()
        url = urlsplit(raw)
        host = url.hostname
        if (url.scheme != "https" or not host or url.username is not None
                or url.password is not None or url.port not in (None, 443) or url.fragment
                or not re.fullmatch(r"[a-z0-9.-]{1,253}", host)):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise UploadError("INVALID_FILE_URL", "Expected an HTTPS download URL without credentials.") from None
    return host

def validate_files(files):
    if not isinstance(files, list) or not 1 <= len(files) <= 30:
        raise UploadError("INVALID_FILE_COUNT", "Require 1–30 attached HTML files.")
    ids = set()
    for f in files:
        if not isinstance(f, dict) or not all(isinstance(f.get(k), str) and f[k].strip()
                                              for k in ("file_id", "download_url")):
            raise UploadError("FILE_REFERENCE_NOT_RESOLVED",
                              "ChatGPT must resolve the attachment to file_id and download_url; bare IDs and local paths cannot be used.")
        if f["file_id"] in ids:
            raise UploadError("DUPLICATE_FILE", "Each attachment must be distinct.")
        ids.add(f["file_id"])
        file_host(f)

# Deliberately narrower than the general ChatGPT firewall allowlist:
# https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps
# "files" is documented; sdmnt is the observed attachment-host family.
# Unknown families fail closed. Explicit exact hosts override these defaults.
DEFAULT_FILE_HOST = re.compile(r"(?:files|sdmnt[a-z0-9]{1,58})\.oaiusercontent\.com")

# Azure account names are customer-controlled, not an OpenAI ownership proof.
# https://learn.microsoft.com/en-us/azure/azure-resource-manager/troubleshooting/error-storage-account-name
# Exact host observed in the authenticated ChatGPT attachment tool invocation
# on 2026-11-29 (FILE_HOST_NOT_APPROVED); operator authorized this narrow policy
# update. This is operational evidence, not independent ownership attestation.
OBSERVED_AZURE_FILE_HOSTS = frozenset({
    "oaisdmntpraustraliaeast.blob.core.windows.net",
})

def approved_file_host(file, hosts):
    host = file_host(file)
    allowed = host in hosts if hosts else (\
        host in OBSERVED_AZURE_FILE_HOSTS or DEFAULT_FILE_HOST.fullmatch(host) is not None)
    if not allowed:
        raise UploadError("FILE_HOST_NOT_APPROVED",
                          "Unknown file host; verify the exact hostname before changing the operator policy.",
                          observed_host=host)
    return host

def public_address(value):
    ip = ipaddress.ip_address(value)
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    if ip.version == 6:
        # Exclude scoped, mapped, transition and well-known NAT64 addresses.
        return (ip.scope_id is None and ip.ipv4_mapped is None
                and ip.sixtofour is None and ip.teredo is None
                and ip in ipaddress.ip_network("2000::/3"))
    return True

class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to the checked sockaddr without resolving the hostname again."""
    def __init__(self, host, addresses, timeout=30):
        self.tls_context = ssl.create_default_context()
        super().__init__(host, port=443, timeout=timeout, context=self.tls_context)
        self.addresses = addresses

    def connect(self):
        for family, socktype, proto, _, sockaddr in self.addresses:
            raw = socket.socket(family, socktype, proto)
            try:
                raw.settimeout(self.timeout)
                raw.connect(sockaddr)
                # Keep the original DNS name for certificate validation and SNI.
                self.sock = self.tls_context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError:
                raw.close()
        raise OSError("Could not connect to a validated public address")

def download(file, hosts, limit):
    host = approved_file_host(file, hosts)
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        raise UploadError("FILE_DNS_FAILED", "Approved host could not be resolved.") from None
    if not addresses or any(not public_address(x[4][0]) for x in addresses):
        raise UploadError("NON_PUBLIC_FILE_HOST", "File host resolved to a non-public address.")
    # No environment proxies or automatic redirects; TLS verifies the DNS name.
    # Egress filtering remains recommended as defense in depth.
    url = urlsplit(file["download_url"])
    target = (url.path or "/") + ("?" + url.query if url.query else "")
    connection = PinnedHTTPSConnection(host, addresses)
    try:
        connection.request("GET", target, headers={"Accept-Encoding": "identity"})
        with connection.getresponse() as response:
            if 300 <= response.status < 400:
                raise UploadError("FILE_REDIRECT_BLOCKED", "File download redirects are not permitted.")
            if response.status != 200:
                raise UploadError("FILE_HTTP_ERROR", "File download failed; a fresh attachment reference may be required.",
                                  http_status=response.status)
            data = response.read(limit + 1)
            if response.length not in (None, 0) and len(data) <= limit:
                raise UploadError("FILE_NETWORK_ERROR", "File response was incomplete.")
    except (OSError, http.client.HTTPException, UnicodeError):
        raise UploadError("FILE_NETWORK_ERROR", "Approved file host could not be reached.") from None
    finally:
        connection.close()
    if len(data) > limit or not data:
        raise UploadError("FILE_SIZE_LIMIT", "File is empty or exceeds the size limit.")
    return data

class Runner:
    def __init__(self, root, hosts, fetch=download, harness=HARNESS):
        self.root = Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.hosts = {h.strip().lower() for h in hosts if h.strip()}
        self.fetch = fetch
        self.harness = Path(harness).resolve()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.RLock()
        # Single server process only. Mark interrupted executions fail-closed.
        for p in self.root.glob("*/state.json"):
            s = json.loads(p.read_text())
            if s["status"] in {"running", "queued"}:
                s["status"] = "failed"
                s["error"] = "Runner restarted; create a fresh run"
                save(p, s)

    def path(self, run_id):
        if not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise ValueError("Invalid run ID")
        p = self.root / run_id
        if not p.is_dir() or p.is_symlink():
            raise ValueError("Unknown run")
        return p

    def validate_scope(self, applied, scope):
        if not isinstance(applied, list) or not all(isinstance(n,str) and n.strip() for n in applied):
            raise UploadError("INVALID_APPLIED", "Applied names must be a list of nonempty company names.")
        # Reuse the original scope validator. Never fabricate Notion counts.
        import runpy
        try:
            runpy.run_path(str(self.harness))["check_scope"](scope, len(applied))
        except Exception:
            raise UploadError("INVALID_NOTION_SCOPE",
                              "Use actual counts: 지원목록 N/N · 취업 기준 N/N · 프로젝트 N/N. Applied count must match.") from None
    def upload(self, files, applied, scope):
        validate_files(files)
        self.validate_scope(applied, scope)
        # Reject before creating a run; expose only the hostname, never the signed URL.
        for f in files:
            approved_file_host(f, self.hosts)
        def inputs():
            total = 0
            for i, f in enumerate(files, 1):
                name = f.get("file_name") or f"page-{i}.html"
                if Path(name).suffix.lower() not in {".html",".htm"}:
                    raise UploadError("INVALID_FILE_TYPE", "Only .html and .htm files accepted.")
                data = self.fetch(f, self.hosts, min(MAX_FILE, MAX_TOTAL-total))
                total += len(data)
                yield name, data
        return self.store_inputs(inputs(), applied, scope)

    def upload_staged(self, batch_id, applied, scope):
        self.validate_scope(applied, scope)
        if not isinstance(batch_id, str) or not re.fullmatch(r"[0-9a-f]{32}", batch_id):
            raise UploadError("INVALID_STAGED_BATCH", "Expected a locally staged batch ID, not a path or URL.")
        applied_digest = sha(json.dumps(applied, ensure_ascii=False).encode("utf-8"))
        # Single-server lock prevents duplicate runs for the same local snapshot.
        with self.lock:
            for state_path in self.root.glob("*/state.json"):
                state = self.state(state_path.parent)
                if state.get("source_batch") != batch_id:
                    continue
                if state.get("scope") != scope or state.get("applied_sha256") != applied_digest:
                    raise UploadError("STAGED_BATCH_ALREADY_USED", "This batch was used with different inputs; stage again.")
                if state["status"] == "uploading" or not state.get("files"):
                    raise UploadError("STAGED_IMPORT_INCOMPLETE", "A prior local import did not complete; stage again.", run_id=state_path.parent.name)
                return {"run_id": state_path.parent.name, **state}
            try:
                inputs = load_staged(self.root, batch_id)
            except (StageError, OSError) as exc:
                raise UploadError("INVALID_STAGED_BATCH", "Local batch unavailable, expired or invalid; stage the originals again.") from None
            return self.store_inputs(inputs, applied, scope, source_batch=batch_id)

    def store_inputs(self, inputs, applied, scope, source_batch=None):
        with self.lock:
            if len(list(self.root.glob("*/state.json"))) >= MAX_RUNS:
                raise ValueError("Run quota reached; operator must purge expired runs")
            p = self.root / uuid.uuid4().hex
            p.mkdir(mode=0o700)
            source = {"source_batch":source_batch} if source_batch else {}
            save(p / "state.json", {"status":"uploading", **source})
        try:
            records = []
            total = 0
            for i, (name, data) in enumerate(inputs, 1):
                total += len(data)
                if total > MAX_TOTAL or not 0 < len(data) <= MAX_FILE:
                    raise UploadError("FILE_SIZE_LIMIT", "Total upload limit exceeded.")
                target = f"page-{i:03}.html"
                (p / target).write_bytes(data)
                records.append({"name":target,"original_name":Path(name).name,"bytes":len(data),"sha256":sha(data)})
            save(p / "applied.json", applied)
            state = {"status":"uploaded","files":records,"scope":scope,"applied_sha256":sha((p/"applied.json").read_bytes()), **source}
            save(p / "state.json", state)
            return {"run_id":p.name, **state}
        except UploadError as exc:
            save(p / "state.json", {"status":"failed","error":exc.code, **source})
            raise UploadError(exc.code, str(exc), run_id=p.name, **exc.details) from None
        except Exception:
            save(p / "state.json", {"status":"failed","error":"UPLOAD_FAILED", **source})
            raise UploadError("UPLOAD_FAILED", "Upload failed before execution; inspect operator logs.", run_id=p.name) from None

    def state(self, p):
        return json.loads((p / "state.json").read_text())

    def health(self):
        packages = {}
        for module in ("mcp", "uvicorn", "starlette"):
            try:
                importlib.import_module(module)
                packages[module] = {"installed": True, "version": importlib.metadata.version(module)}
            except (ImportError, importlib.metadata.PackageNotFoundError):
                packages[module] = {"installed": False}
        # Original harness uses the standard library; no extra pip dependency is assumed.
        root = self.harness.parent.parent
        scripts = ("new-job-list-csv/scripts/build.py", "html-job-list-to-csv/scripts/extract.py",
                   "rank-companies/scripts/collect_postings.py", "rank-companies/scripts/pack_batches.py",
                   "rank-companies/scripts/build_outputs.py", "rank-companies/scripts/score.py")
        missing = [name for name in scripts if not (root / name).is_file()]
        return {"harness_present": self.harness.is_file(), "file_hosts_configured": True,
                "file_host_policy": "explicit-exact" if self.hosts else "chatgpt-default",
                "explicit_file_host_count": len(self.hosts),
                "default_observed_azure_host_count": len(OBSERVED_AZURE_FILE_HOSTS),
                "file_host_policy_version": 2,
                "network_verified": False, "deployment": "single-tenant prototype",
                "upload_protocol": "file-object-v2", "diagnostics_version": 8,
                "local_staging_protocol": "local-snapshot-v1",
                "local_staging_supported": True,
                "python_version": sys.version.split()[0], "python_supported": sys.version_info >= (3, 10),
                "dependencies": packages, "missing_scripts": missing,
                "dependencies_ready": all(x["installed"] for x in packages.values())}

    @staticmethod
    def safe_diagnostic(value):
        # Never return signed URL query parameters or authorization values.
        value = str(value or "")
        value = re.sub(r"https?://[^\s<>]+", "[URL REDACTED]", value)
        value = re.sub(r"(?i)(?:bearer\s+|(?:api[_ -]?key|token|authorization|password|secret)\s*[:=]\s*)[^\s,;]+", "[CREDENTIAL REDACTED]", value)
        return value

    def execution_log(self, run_id, offset=0):
        p = self.path(run_id)
        log = p / "execution.log"
        if not log.is_file() or log.is_symlink():
            return {"run_id":run_id,"available":False}
        if type(offset) is not int or offset < 0:
            raise ValueError("Invalid log offset")
        # Bound the returned page and read a complete UTF-8 character sequence.
        # Limit raw log size for remote diagnostics; local logs remain intact.
        if log.stat().st_size > 2 * 1024 * 1024:
            raise ValueError("Log exceeds remote diagnostic limit")
        content = self.safe_diagnostic(log.read_text(encoding="utf-8",errors="replace"))
        if offset > len(content):
            raise ValueError("Invalid log offset")
        part = content[offset:offset+8000]
        return {"run_id":run_id,"available":True,"offset":offset,
                "next_offset":offset+len(part) if offset+len(part)<len(content) else None,
                "text":part,"redacted":True}

    def status(self, run_id):
        p = self.path(run_id)
        state = self.state(p)
        manifest = p / "work/manifest.json"
        if manifest.is_file():
            m = json.loads(manifest.read_text())
            state["harness"] = {k:m.get(k) for k in ("status","collection","listing_rows","result")}
            steps = m.get("steps", {})
            labels = ("build","collect","pack","outputs")
            state["harness"]["steps"] = {k:{"status":steps.get(k,{}).get("status","pending"),
                **{x:steps[k][x] for x in ("started","finished","exit_code") if x in steps.get(k,{})},
                **({"error":self.safe_diagnostic(steps[k]["error"])} if "error" in steps.get(k,{}) else {})}
                for k in labels}
            state["harness"]["verified_steps"] = sum(steps.get(k,{}).get("status")=="verified" for k in labels)
            state["harness"]["total_steps"] = len(labels)
            state["harness"]["failed_step"] = next((k for k in labels if steps.get(k,{}).get("status")=="failed"),None)
            state["harness"]["can_repair_pack"] = (state["status"]=="failed" and m.get("status")=="failed"
                and all(steps.get(k,{}).get("status")=="verified" for k in ("build","collect"))
                and steps.get("pack",{}).get("status")=="failed")
            state["harness"]["can_retry_finalize"] = (state["status"]=="failed" and m.get("status")=="failed"
                and all(steps.get(k,{}).get("status")=="verified" for k in ("build","collect","pack"))
                and steps.get("outputs",{}).get("status")=="failed")
            # Older manifests may not yet contain these top-level counts.
            if state["harness"]["listing_rows"] is None and steps.get("build",{}).get("status")=="verified":
                import csv
                with (p/"work/채용공고.csv").open(encoding="utf-8-sig",newline="") as handle:
                    state["harness"]["listing_rows"] = sum(1 for _ in csv.DictReader(handle))
            if state["harness"]["collection"] is None and steps.get("collect",{}).get("status")=="verified":
                state["harness"]["collection"] = json.loads((p/"work/summary.json").read_text()).get("statuses")
        state["run_id"] = run_id
        state["workflow"] = self.next_action(state)
        return state

    @staticmethod
    def next_action(state):
        status = state["status"]
        h = state.get("harness", {})
        if status == "uploaded":
            action = "advance_pipeline"
        elif status in {"queued","running","uploading"}:
            action = "advance_pipeline"
        elif status == "awaiting_judgments" or h.get("can_retry_finalize"):
            action = "review_and_submit_judgments"
        elif h.get("can_repair_pack"):
            action = "advance_pipeline"
        elif status in {"complete","partial"}:
            action = "download_and_verify"
        else:
            action = "inspect_execution_log"
        return {"next_action":action, "server_terminal":status in {"complete","partial"},
                "delivery_verified":False, "requires_client":action in {"review_and_submit_judgments","download_and_verify","inspect_execution_log"},
                "blocked":status=="failed" and action=="inspect_execution_log"}

    def advance(self, run_id, judgments=None, wait_seconds=8):
        """Idempotent continuation; never invent judgments or claim client delivery."""
        import time
        if type(wait_seconds) is not int or not 0 <= wait_seconds <= 10:
            raise UploadError("INVALID_WAIT","wait_seconds must be 0–10")
        with self.lock:
            s = self.status(run_id)
            status = s["status"]
            h = s.get("harness",{})
            if status == "uploaded":
                self.enqueue(run_id,"start")
            elif h.get("can_repair_pack"):
                self.enqueue(run_id,"repair_pack")
            elif (status=="awaiting_judgments" or h.get("can_retry_finalize")) and judgments is not None:
                try:
                    self.enqueue(run_id,"finalize",judgments)
                except UploadError as exc:
                    if exc.code != "INVALID_JUDGMENTS":
                        raise
                    return {**self.status(run_id),"validation":{"valid":False,"errors":exc.details.get("errors",[])}}
            elif judgments is not None and status not in {"queued","running","complete","partial"}:
                raise UploadError("FINALIZATION_BLOCKED","Run is not ready for judgments",run_id=run_id)
        deadline = time.monotonic()+wait_seconds
        while True:
            s = self.status(run_id)
            if s["status"] not in {"queued","running"} or time.monotonic() >= deadline:
                break
            time.sleep(min(0.25,max(0,deadline-time.monotonic())))
        if s["workflow"]["next_action"]=="review_and_submit_judgments":
            s["review_files"]=self.outputs(run_id)
        elif s["workflow"]["next_action"]=="download_and_verify":
            s["result_files"]=self.outputs(run_id,True)
        elif s["workflow"]["blocked"]:
            s["diagnostic"]=self.execution_log(run_id)
        return s

    def begin(self, files, applied, scope, wait_seconds=8):
        if type(wait_seconds) is not int or not 0 <= wait_seconds <= 10:
            raise UploadError("INVALID_WAIT","wait_seconds must be 0–10")
        uploaded=self.upload(files,applied,scope)
        return self.advance(uploaded["run_id"],wait_seconds=wait_seconds)

    def begin_local(self, batch_id, applied, scope, wait_seconds=8):
        if type(wait_seconds) is not int or not 0 <= wait_seconds <= 10:
            raise UploadError("INVALID_WAIT","wait_seconds must be 0–10")
        uploaded = self.upload_staged(batch_id, applied, scope)
        return self.advance(uploaded["run_id"], wait_seconds=wait_seconds)

    def list_runs(self):
        """Recover persisted IDs after a chat disconnect; no signed URLs or content."""
        with self.lock:
            paths=sorted(self.root.glob("*/state.json"),key=lambda p:p.stat().st_mtime,reverse=True)
            result=[]
            for p in paths[:MAX_RUNS]:
                s=self.state(p.parent)
                result.append({"run_id":p.parent.name,"status":s["status"],
                    "files":[f["original_name"] for f in s.get("files",[])],
                    "phase":s.get("phase")})
            return result

    def validate_judgments(self, run_id, judgments):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        import runpy
        with self.lock:
            p = self.path(run_id)
            s = self.state(p)
            if s["status"] not in {"awaiting_judgments","failed"}:
                raise ValueError("Validation requires completed collection and pack")
            m = json.loads((p/"work/manifest.json").read_text())
            ns = runpy.run_path(str(self.harness))
            try:
                errors = ns["validate_finalization"](p/"work",m,judgments,
                    datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat(),True)
            except (ValueError, OSError, KeyError, TypeError, ns["GateError"]) as exc:
                raise UploadError("FINALIZATION_BLOCKED", self.safe_diagnostic(exc), run_id=run_id) from None
            errors = [{**e,"message":self.safe_diagnostic(e["message"])} for e in errors]
            return {"run_id":run_id,"valid":not errors,"errors":errors,
                    "judgment_count":len(judgments) if isinstance(judgments,list) else None}

    def enqueue(self, run_id, phase, judgments=None):
        with self.lock:
            p = self.path(run_id)
            s = self.state(p)
            if phase == "start":
                if s["status"] != "uploaded":
                    raise ValueError("Start requires uploaded inputs")
                for f in s["files"]:
                    if sha((p/f["name"]).read_bytes()) != f["sha256"]:
                        raise ValueError("Input hash mismatch")
                if sha((p/"applied.json").read_bytes()) != s["applied_sha256"]:
                    raise ValueError("Applied hash mismatch")
                args = ["start","--html",*[str(p/f["name"]) for f in s["files"]],
                        "--applied",str(p/"applied.json"),"--notion-scope",s["scope"],
                        "--out",str(p/"work")]
            elif phase == "repair_pack":
                if not self.status(run_id).get("harness",{}).get("can_repair_pack"):
                    raise ValueError("Repair requires verified build and collect and failed pack")
                for f in s["files"]:
                    if sha((p/f["name"]).read_bytes()) != f["sha256"]:
                        raise ValueError("Input hash mismatch")
                if sha((p/"applied.json").read_bytes()) != s["applied_sha256"]:
                    raise ValueError("Applied hash mismatch")
                args = ["start","--resume","--repair-pack","--out",str(p/"work")]
            elif phase == "finalize":
                if s["status"] not in {"awaiting_judgments","failed"} or not isinstance(judgments,list):
                    raise ValueError("Finalize requires completed start and judgments array")
                validation = self.validate_judgments(run_id,judgments)
                if not validation["valid"]:
                    raise UploadError("INVALID_JUDGMENTS","Correct all listed errors and resubmit the same run.",run_id=run_id,errors=validation["errors"])
                if (p/"judgments.json").is_file():
                    previous=(p/"judgments.json").read_bytes()
                    archive=p/("judgments-"+sha(previous)+".json")
                    if not archive.exists():
                        archive.write_bytes(previous)
                save(p/"judgments.json", judgments)
                args = ["finalize","--out",str(p/"work"),"--judgments",str(p/"judgments.json"),"--guro-estimate"]
            else:
                raise ValueError("Invalid phase")
            s.pop("error",None)
            s.pop("exit_code",None)
            s.update(status="queued",phase=phase)
            save(p/"state.json",s)
            self.pool.submit(self.execute,p,args)
            return {"run_id":run_id,"status":"queued","phase":phase}

    def execute(self,p,args):
        s = self.state(p)
        s["status"] = "running"
        save(p/"state.json",s)
        try:
            env = {k:v for k,v in os.environ.items() if k in {"PATH","LANG","LC_ALL","TZ","SSL_CERT_FILE","SSL_CERT_DIR"}}
            env["TZ"] = "Asia/Seoul"
            with (p/"execution.log").open("ab") as log:
                proc = subprocess.run([sys.executable,"-I",str(self.harness),*args],
                                      stdout=log,stderr=log,timeout=5400,env=env)
            m = json.loads((p/"work/manifest.json").read_text())
            allowed = {"awaiting_judgments"} if args[0]=="start" else {"complete","partial"}
            s.update(exit_code=proc.returncode,status=m["status"] if proc.returncode==0 and m["status"] in allowed else "failed")
        except Exception:
            s.update(status="failed",error="Execution failed; inspect server logs")
        save(p/"state.json",s)

    def outputs(self,run_id,final=False):
        p = self.path(run_id)
        state = self.state(p)
        permitted = {"complete","partial"} if final else {"awaiting_judgments","complete","partial"}
        if state["status"] not in permitted:
            if final or not self.status(run_id).get("harness",{}).get("can_retry_finalize"):
                raise ValueError("Output unavailable in current state")
        work = p/"work"
        if final:
            m = json.loads((work/"manifest.json").read_text())
            paths = [Path(x) for x in m["result"]["paths"]]
            expected = m["steps"]["outputs"]["artifacts"]
            for x in paths:
                if x.parent.resolve()!=work.resolve() or sha(x.read_bytes())!=expected.get(str(x.resolve())):
                    raise ValueError("Final output hash mismatch")
            paths.append(work/"manifest.json")
        else:
            paths = [work/"nonit_titles.md",work/"unavailable.md",*sorted((work/"batches").glob("batch_*.md"))]
            m = json.loads((work/"manifest.json").read_text())
            for x in paths:
                if sha(x.read_bytes())!=m["steps"]["pack"]["artifacts"].get(str(x.resolve())):
                    raise ValueError("Review batch hash mismatch")
        return [{"name":str(x.relative_to(work)),"bytes":x.stat().st_size,"sha256":sha(x.read_bytes())} for x in paths]

    def read(self,run_id,name,offset=0,final=False):
        import base64
        meta = next((x for x in self.outputs(run_id,final) if x["name"]==name),None)
        if meta is None or type(offset) is not int or not 0<=offset<=meta["bytes"]:
            raise ValueError("Invalid output name or offset")
        data = (self.path(run_id)/"work"/name).read_bytes()
        if final:
            part = data[offset:offset+12288]
            return {**meta,"offset":offset,"next_offset":offset+len(part) if offset+len(part)<len(data) else None,"base64":base64.b64encode(part).decode()}
        # Text review is paged by Unicode characters so Korean is never split.
        text = data.decode("utf-8")
        if offset>len(text):
            raise ValueError("Invalid character offset")
        part = text[offset:offset+10000]
        return {**meta,"offset":offset,"next_offset":offset+len(part) if offset+len(part)<len(text) else None,"text":part}
