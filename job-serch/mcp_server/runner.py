"""Single-tenant job runner. No arbitrary commands or paths."""
import hashlib
import fcntl
import http.client
import importlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import re
import socket
import sqlite3
import signal
import time
import subprocess
import sys
import threading
import stat
from urllib.parse import urlsplit
import uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
from stage_inputs import (BATCH_ID, MAX_FILES, MAX_FILE, MAX_TOTAL, StageError,
                          UnsettledFile, load_staged, private_dir, read_regular,
                          stamp, write_private)

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "harness/run.py"
sys.path.insert(0, str(ROOT / "rank-companies/scripts"))
from safe_http import PinnedHTTPSConnection, public_address
from events import EventStore, OfflineEventIndex, iso
from progress import collect_progress
from review_flow import ReviewError, ReviewWorkflow
MAX_RUNS = 20

def sha(data):
    return hashlib.sha256(data).hexdigest()

def save(path, obj):
    temp = path.with_suffix(".tmp")
    try:
        write_private(temp, json.dumps(obj, ensure_ascii=False).encode("utf-8"))
    except FileExistsError:
        # A previous process can leave a scratch file during an interrupted write.
        temp = path.with_name(f".{path.name}-{uuid.uuid4().hex}.tmp")
        write_private(temp, json.dumps(obj, ensure_ascii=False).encode("utf-8"))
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

class Runner(ReviewWorkflow):
    def __init__(self, root, hosts, fetch=download, harness=HARNESS, *, inbox=None, settle_seconds=3,
                 event_owner=None, event_hosts=()):
        self.root = private_dir(Path(root).expanduser().absolute(), create=True)
        self.inbox = Path(inbox).expanduser().absolute() if inbox is not None else None
        self.settle_seconds = settle_seconds
        # Kernel-owned lock survives a dead MCP worker while its harness child exits.
        fd = os.open(self.root / ".runner.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        self.process_lock = os.fdopen(fd, "rb")
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1 or info.st_mode & 0o077:
                raise ValueError("Invalid runner lock")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except Exception:
            self.process_lock.close()
            raise
        self.hosts = {h.strip().lower() for h in hosts if h.strip()}
        self.fetch = fetch
        self.harness = Path(harness).resolve()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.lock = threading.RLock()
        self.active_children = {}
        self.review_material_cache = OrderedDict()
        try:
            self.events = EventStore(self.root, event_owner, self.event_access, hosts=event_hosts)
        except (OSError, ValueError, sqlite3.Error):
            logging.getLogger("job-search").warning("Events index unavailable; pipeline tools remain enabled")
            self.events = OfflineEventIndex()
        # Single server process only. Mark interrupted executions fail-closed.
        for p in self.run_paths():
            state = self.state(p)
            if state["status"] in {"running", "queued", "uploading"}:
                if not self.recover_finished_phase(p, state):
                    state.update(status="failed", error="RUN_INTERRUPTED")
                    if state.get("phase") == "finalize" and self.review_queue(p).path.exists():
                        save(p / "state.json", state)
                        continue
                self.publish_state(p, state)
        self.reconcile_events()
        self.reconcile_reviews(interrupted=True)

    def event_access(self, run_id):
        try:
            return self.state(self.path(run_id))["status"]
        except (OSError, ValueError, KeyError):
            return None

    def recover_finished_phase(self, path, state):
        if state["status"] != "running":
            return False
        import runpy
        try:
            manifest = json.loads((path / "work/manifest.json").read_text())
            goal = manifest["status"]
            ready = goal == "awaiting_judgments" and state.get("phase") != "finalize"
            done = goal in {"complete", "partial"} and state.get("phase") == "finalize"
            if not (ready or done):
                return False
            ns = runpy.run_path(str(self.harness))
            ns["preflight"](manifest)
            steps = ("build", "collect", "pack", "outputs") if done else ("build", "collect", "pack")
            if not all(manifest["steps"][k]["status"] == "verified" and
                       manifest["steps"][k]["exit_code"] == 0 for k in steps):
                return False
            if done:
                ns["verify_hashes"](manifest["steps"]["outputs"]["artifacts"], "outputs")
            state.update(status=goal, exit_code=0, recovered_manifest=True)
            return True
        except Exception:
            return False

    def publish_state(self, path, state, *, explicit_event=None):
        # Atomic state document is the journal. SQLite is a derived delivery index.
        status = state["status"]
        state["state_version"] = state.get("state_version", 0) + 1
        try:
            event = explicit_event or self.transition_event(path, state)
        except (OSError, ValueError, TypeError, KeyError):
            logging.getLogger("job-search").warning("Run transition metadata was unavailable for Events")
            event = None
        if event:
            state.setdefault("event_journal", []).append(event)
        save(path / "state.json", state)
        if event:
            try:
                self.events.record([event])
            except Exception:
                logging.getLogger("job-search").warning("Event index write deferred to reconciliation")
                self.events.wake.set()

    def transition_event(self, path, state):
        status = state["status"]
        journal = state.get("event_journal", [])
        name = {"running": "started", "awaiting_judgments": "review_ready",
                "complete": "completed", "partial": "completed", "failed": "failed"}.get(status)
        if not name:
            return None
        if name == "started" and (state.get("phase") != "start"
                                  or any(e["name"] == "pipeline.started" for e in journal)):
            return None
        try:
            manifest = json.loads((path / "work/manifest.json").read_text())
        except (OSError, ValueError):
            manifest = {}
        steps = manifest.get("steps", {})
        phase = next((k for k in ("build", "collect", "pack", "outputs")
                      if steps.get(k, {}).get("status") in {"running", "failed"}), None)
        if not phase:
            phase = {"started": "build", "review_ready": "pack", "completed": "outputs"}.get(name, "pipeline")
        required = ("build", "collect", "pack")
        verified = all(steps.get(k, {}).get("status") == "verified" and steps[k].get("exit_code") == 0
                       for k in required)
        total = manifest.get("listing_rows")
        if name == "review_ready" and not (verified and total and state.get("exit_code") == 0):
            return None
        if name == "completed" and not (verified and steps.get("outputs", {}).get("status") == "verified"
                                        and steps["outputs"].get("exit_code") == 0 and state.get("exit_code") == 0):
            return None
        if name in {"review_ready", "completed"}:
            step = "pack" if name == "review_ready" else "outputs"
            artifacts = steps[step].get("artifacts", {})
            work = (path / "work").resolve()
            try:
                if not artifacts or any(
                    not Path(file).is_relative_to(work) or Path(file).is_symlink()
                    or sha(Path(file).read_bytes()) != expected for file, expected in artifacts.items()
                ):
                    return None
            except (OSError, ValueError):
                return None
        recovery = (name == "failed" and steps.get("build", {}).get("status") == "verified"
                    and phase in {"collect", "pack", "outputs"} and not state.get("retries", {}).get(phase))
        version = state["state_version"]
        label = "pipeline." + name
        counts = manifest.get("collection")
        return {"eventId": "evt_" + sha(f"{path.name}:{version}:{label}".encode()),
                "name": label, "timestamp": iso(time.time()), "cursor": None,
                "data": {"run_id": path.name, "status": status, "phase": phase, "state_version": version,
                         "listing_rows": total, "processed": sum(counts.values()) if isinstance(counts, dict) else None,
                         "review_ready": name == "review_ready", "results_ready": name == "completed",
                         "recoverable": recovery, "error_code": ("RUN_INTERRUPTED" if state.get("error") == "RUN_INTERRUPTED"
                            else "PIPELINE_FAILED") if name == "failed" else None}}

    def reconcile_events(self):
        for path in self.run_paths():
            try:
                events = self.state(path).get("event_journal", [])
                if events:
                    self.events.record(events)
            except Exception:
                logging.getLogger("job-search").warning("Run event reconciliation deferred")

    def run_paths(self):
        return [p for p in self.root.iterdir()
                if BATCH_ID.fullmatch(p.name) and (p / "state.json").is_file() and not p.is_symlink()]

    def close(self):
        self.pool.shutdown()
        self.process_lock.close()

    def __del__(self):
        lock = getattr(self, "process_lock", None)
        if lock is not None:
            lock.close()

    def path(self, run_id):
        if not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise ValueError("Invalid run ID")
        p = self.root / run_id
        if not p.is_dir() or p.is_symlink():
            raise ValueError("Unknown run")
        return private_dir(p)

    def validate_scope(self, applied, scope):
        if (not isinstance(applied, list) or len(applied) > 10_000
                or not all(isinstance(n, str) and 0 < len(n) <= 512 and n.strip() for n in applied)
                or not isinstance(scope, str) or len(scope) > 512):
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
            for path in self.run_paths():
                state = self.state(path)
                if state.get("source_batch") != batch_id:
                    continue
                if state.get("scope") != scope or state.get("applied_sha256") != applied_digest:
                    raise UploadError("STAGED_BATCH_ALREADY_USED", "This batch was used with different inputs; stage again.")
                if state["status"] == "uploading" or not state.get("files"):
                    raise UploadError("STAGED_IMPORT_INCOMPLETE", "A prior local import did not complete; stage again.", run_id=path.name)
                return {"run_id": path.name, **state}
            try:
                inputs = load_staged(self.root, batch_id)
            except (StageError, OSError) as exc:
                raise UploadError("INVALID_STAGED_BATCH", "Local batch unavailable, expired or invalid; stage the originals again.") from None
            return self.store_inputs(inputs, applied, scope, source_batch=batch_id)

    def store_inputs(self, inputs, applied, scope, source_batch=None, **provenance):
        with self.lock:
            if len(self.run_paths()) >= MAX_RUNS:
                raise ValueError("Run quota reached; operator must purge expired runs")
            p = self.root / uuid.uuid4().hex
            p.mkdir(mode=0o700)
            source = {"source_batch": source_batch, **provenance} if source_batch else provenance
            save(p / "state.json", {"status":"uploading", **source})
        try:
            records = []
            total = 0
            for i, (name, data) in enumerate(inputs, 1):
                total += len(data)
                if total > MAX_TOTAL or not 0 < len(data) <= MAX_FILE:
                    raise UploadError("FILE_SIZE_LIMIT", "Total upload limit exceeded.")
                target = f"page-{i:03}.html"
                write_private(p / target, data)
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
        # Atomic replacement can unlink the opened inode before fstat. A fresh
        # read still enforces ownership, regular-file and hard-link checks.
        for attempt in range(3):
            try:
                return json.loads(read_regular(p / "state.json", 256 * 1024, owned=True))
            except StageError:
                if attempt == 2:
                    raise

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
                "upload_protocol": "file-object-v2", "diagnostics_version": 11, "review_protocol": "leased-review-v1",
                "events_transport_enabled": self.events.owner is not None,
                "inbox_protocol": "local-inbox-v2" if self.inbox else None,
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
        diagnostics = p / "work/collect-diagnostics.log"
        live = []
        if diagnostics.is_file() and not diagnostics.is_symlink():
            with diagnostics.open("rb") as stream:
                stream.seek(max(0, diagnostics.stat().st_size - 4096))
                live = self.safe_diagnostic(stream.read(4096).decode("utf-8", errors="replace")).splitlines()[-4:]
        if not log.is_file() or log.is_symlink():
            return {"run_id":run_id,"available":False,"collector_diagnostics":live}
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
                "text":part,"redacted":True,"collector_diagnostics":live}

    def status(self, run_id):
        p = self.path(run_id)
        state = self.state(p)
        state.pop("event_journal", None)
        if self.events.owner is not None:
            try:
                state["review_subscription_active"] = self.events.active_review(run_id)
                state["review_continuation_subscription_active"] = self.events.active_review(run_id, "review.continuation_ready")
                state["event_deliveries"] = self.events.delivery_status(run_id)
            except sqlite3.Error:
                state["review_subscription_active"] = False
                state["event_index_unavailable"] = True
        manifest = p / "work/manifest.json"
        if manifest.is_file():
            m = json.loads(manifest.read_text())
            state["harness"] = {k:m.get(k) for k in ("status","collection","listing_rows","result")}
            extraction = m.get("extraction")
            if extraction:
                original = {f["name"]: f["original_name"] for f in state.get("files", [])}
                state["harness"]["extraction"] = {**extraction, "files": [
                    {**f, "original_name": original.get(f["name"], f["name"])}
                    for f in extraction["files"]]}
            steps = m.get("steps", {})
            collect_step = steps.get("collect", {})
            state["active_stage"] = next((label for label in ("build", "collect", "pack", "outputs")
                                          if steps.get(label, {}).get("status") == "running"), None)
            process = self.active_children.get(run_id)
            state["process_running"] = process is not None and process.poll() is None
            if collect_step.get("started") and type(m.get("listing_rows")) is int:
                state["progress"] = collect_progress(p / "work", m["listing_rows"], collect_step,
                    running=(state["process_running"] and collect_step.get("status") == "running"))
                state["progress"].update(m.get("listing_counts") or {})
            labels = ("build","collect","pack","outputs")
            state["harness"]["steps"] = {k:{"status":steps.get(k,{}).get("status","pending"),
                **{x:steps[k][x] for x in ("started","finished","exit_code") if x in steps.get(k,{})},
                **({"error":self.safe_diagnostic(steps[k]["error"])} if "error" in steps.get(k,{}) else {})}
                for k in labels}
            for key, step in state["harness"]["steps"].items():
                if step.get("started"):
                    start_time = datetime.fromisoformat(step["started"].replace("Z", "+00:00"))
                    end_time = (datetime.fromisoformat(step["finished"].replace("Z", "+00:00"))
                                if step.get("finished") else datetime.now(timezone.utc))
                    step["elapsed_seconds"] = max(0, round((end_time - start_time).total_seconds()))
            state["harness"]["verified_steps"] = sum(steps.get(k,{}).get("status")=="verified" for k in labels)
            state["harness"]["total_steps"] = len(labels)
            state["harness"]["failed_step"] = next((k for k in labels if steps.get(k,{}).get("status")=="failed"),None)
            incomplete = lambda name: steps.get(name, {}).get("status") in {"running", "failed"}
            stopped = state["status"] == "failed" and m.get("status") in {"running", "failed"}
            attempts = state.get("retries", {})
            build_verified = steps.get("build", {}).get("status") == "verified"
            collect_verified = steps.get("collect", {}).get("status") == "verified"
            state["harness"]["can_retry_collect"] = (stopped and build_verified and not attempts.get("collect")
                and (incomplete("collect") or not steps.get("collect")))
            state["harness"]["can_repair_pack"] = (stopped and build_verified and collect_verified
                and not attempts.get("pack") and (incomplete("pack") or not steps.get("pack")))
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
        if state["status"] == "awaiting_judgments":
            draft = self.judgment_draft(p / "judgment-draft.json")
            if draft:
                state["judgment_progress"] = {"saved": len(draft), "row_ids": [x["row_id"] for x in draft]}
        state["run_id"] = run_id
        if self.review_queue(p).path.exists():
            try:
                state["review"] = self.review_progress(run_id)
            except (OSError, ValueError, sqlite3.Error):
                state["review"] = {"activated": True, "state": "unavailable"}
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
            review = state.get("review", {}).get("state")
            action = {"reviewing":"get_review_progress", "review_paused":"resume_review",
                      "finalization_failed":"resume_review", "review_completed":"resume_review",
                      "review_waiting_client":"get_next_review_batch", "review_retry_pending":"get_next_review_batch",
                      "unavailable":"inspect_execution_log"}.get(review, "review_and_submit_judgments")
        elif h.get("can_repair_pack") or h.get("can_retry_collect"):
            action = "advance_pipeline"
        elif status in {"complete","partial"}:
            action = "download_and_verify"
        else:
            action = "inspect_execution_log"
        return {"next_action":action, "server_terminal":status in {"complete","partial"},
                "delivery_verified":False, "requires_client":action in {"review_and_submit_judgments","download_and_verify","inspect_execution_log","get_next_review_batch","resume_review","get_review_progress"},
                "blocked":status=="failed" and action=="inspect_execution_log"}

    def advance(self, run_id, judgments=None, wait_seconds=8, *, merge_judgments=False,
                require_review_subscription=False, notion_revision=None):
        """Idempotent continuation; never invent judgments or claim client delivery."""
        import time
        if type(wait_seconds) is not int or not 0 <= wait_seconds <= 10:
            raise UploadError("INVALID_WAIT","wait_seconds must be 0–10")
        with self.lock:
            s = self.status(run_id)
            status = s["status"]
            h = s.get("harness",{})
            if status == "uploaded":
                if require_review_subscription and not self.events.active_review(run_id):
                    raise UploadError("REVIEW_SUBSCRIPTION_REQUIRED", "Subscribe to pipeline.review_ready for this run before starting.")
                self.enqueue(run_id,"start")
            elif h.get("can_repair_pack") or h.get("can_retry_collect"):
                self.resume(run_id)
            elif (status=="awaiting_judgments" or h.get("can_retry_finalize")) and judgments is not None:
                try:
                    self.check_notion_revision(s, notion_revision)
                    if merge_judgments:
                        judgments = self.merge_judgments(run_id, judgments, h.get("listing_rows"))
                        if judgments is None:
                            return self.status(run_id)
                    self.enqueue(run_id,"finalize",judgments, notion_revision=notion_revision)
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
        if s["status"] == "awaiting_judgments" and s.get("harness", {}).get("listing_rows") == 0:
            return self.advance(run_id, judgments=[], wait_seconds=max(0, int(deadline - time.monotonic())),
                                notion_revision=s.get("notion_revision"))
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

    def scan_inbox(self):
        if self.inbox is None:
            raise UploadError("INBOX_NOT_CONFIGURED", "Configure a dedicated inbox on the Mac.")
        fd = None
        try:
            fd = os.open(self.inbox, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
            info = os.fstat(fd)
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise UploadError("INBOX_UNSAFE_DIRECTORY", "The inbox must be operator-owned with mode 0700.")
            entries = sorted(os.listdir(fd))
            filenames = [name for name in entries if Path(name).suffix.lower() in {".html", ".htm"}]
            if len(filenames) > MAX_FILES:
                raise UploadError("INBOX_FILE_LIMIT", "The inbox contains more than 30 HTML files.")
            files = {}
            observed = {}
            total = 0
            for name in filenames:
                try:
                    before = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    data = read_regular(name, min(MAX_FILE, MAX_TOTAL - total), dir_fd=fd,
                                        owned=True, settle=self.settle_seconds)
                    if stamp(before) != stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)):
                        raise UnsettledFile("Input was replaced.")
                except (UnsettledFile, FileNotFoundError):
                    raise UploadError("INBOX_UNSETTLED", "Wait for the file save to finish.", filename=name) from None
                except (StageError, OSError):
                    raise UploadError("INBOX_UNSAFE_FILE", "Check HTML ownership, links, format and size.", filename=name) from None
                total += len(data)
                observed[name] = stamp(before)
                files.setdefault(sha(data), (name, data))
            pending = (".part", ".download", ".crdownload", ".tmp")
            if (any(name.lower().endswith(pending) for name in entries)
                    or sorted(os.listdir(fd)) != entries
                    or any(stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)) != initial
                           for name, initial in observed.items())):
                raise UploadError("INBOX_UNSETTLED", "Wait for active downloads and file saves to finish.")
            return files
        except FileNotFoundError:
            if fd is None:
                raise UploadError("INBOX_NOT_FOUND", "Create the dedicated inbox with mode 0700 on the Mac.") from None
            raise UploadError("INBOX_UNSETTLED", "An input was removed during the scan.") from None
        except OSError:
            raise UploadError("INBOX_UNSAFE_DIRECTORY", "The dedicated inbox could not be opened safely.") from None
        finally:
            if fd is not None:
                os.close(fd)

    def inbox_selection(self, files, mode):
        if mode not in ("full", "incremental"):
            raise UploadError("INVALID_INBOX_MODE", "Choose full or incremental.")
        if not files:
            return "empty", {}, None, 0

        history = []
        for path in self.run_paths():
            state = self.state(path)
            if state.get("input_mode") == "inbox" and state.get("files"):
                history.append((path, state, {file["sha256"] for file in state["files"]}))
        history.sort(key=lambda record: (record[0] / "state.json").stat().st_mtime_ns, reverse=True)

        completed = set().union(*(keys for _, state, keys in history if state["status"] == "complete"))
        unseen = {key: value for key, value in files.items() if key not in completed}
        selected = files if mode == "full" else unseen
        if not selected:
            return "already_processed", {}, None, 0

        keys = set(selected)
        pending = [(path, saved_keys) for path, state, saved_keys in history
                   if state["status"] in {"queued", "running", "uploaded", "awaiting_judgments"}
                   and keys & saved_keys]
        if len(pending) > 1 or (pending and pending[0][1] != keys):
            raise UploadError("INBOX_AMBIGUOUS", "The selected inputs overlap a different unfinished run.",
                              run_ids=[path.name for path, _ in pending], new_files=len(unseen),
                              selected_files=len(selected), mode=mode)
        if pending:
            return "existing", selected, pending[0][0].name, len(unseen)
        for path, _, saved_keys in history:
            if keys == saved_keys:
                return "existing", selected, path.name, len(unseen)
        return "new", selected, None, len(unseen)

    def inbox_status(self, *, mode="full"):
        with self.lock:
            files = self.scan_inbox()
            status, selected, run_id, new_count = self.inbox_selection(files, mode)
            result = {"status": status, "mode": mode, "unique_files": len(files),
                      "new_files": new_count, "selected_files": len(selected)}
            if run_id:
                result.update(run_id=run_id, run_status=self.state(self.path(run_id))["status"])
            return result

    def begin_inbox(self, applied, scope, wait_seconds=8, *, mode="full", prepare_only=False, notion_revision=None):
        self.check_wait(wait_seconds)
        self.validate_scope(applied, scope)
        if prepare_only and (self.events.owner is None or not isinstance(notion_revision, str)
                             or not re.fullmatch(r"[0-9a-f]{64}", notion_revision)):
            raise UploadError("EVENT_PREPARATION_UNAVAILABLE", "Use authenticated Events HTTP and supply a Notion evidence SHA-256.")
        with self.lock:
            status, selected, run_id, _ = self.inbox_selection(self.scan_inbox(), mode)
            if status == "new":
                provenance = {"notion_revision": notion_revision} if prepare_only else {}
                run_id = self.store_inputs(selected.values(), applied, scope, input_mode="inbox",
                                           inbox_mode=mode, **provenance)["run_id"]
            if run_id is None:
                return {"status": status, "mode": mode}
            state = self.state(self.path(run_id))
            expected = sha(json.dumps(applied, ensure_ascii=False).encode("utf-8"))
            if state["scope"] != scope or state["applied_sha256"] != expected:
                raise UploadError("NOTION_SNAPSHOT_CHANGED", "The existing run used a different Notion snapshot.",
                                  run_id=run_id)
            if prepare_only:
                if state.get("notion_revision") != notion_revision:
                    raise UploadError("NOTION_SNAPSHOT_CHANGED", "The existing run has a different Notion evidence revision.",
                                      run_id=run_id)
                return self.status(run_id)
        return self.advance(run_id, wait_seconds=wait_seconds)

    def verified_snapshot(self, path, state):
        try:
            files = state["files"]
            if not 1 <= len(files) <= MAX_FILES:
                raise ValueError("Invalid file count")
            applied = read_regular(path / "applied.json", 8 * 1024 * 1024, owned=True)
            if sha(applied) != state["applied_sha256"]:
                raise ValueError("Invalid Notion hash")
            snapshot, total = [], 0
            for index, record in enumerate(files, 1):
                if record["name"] != f"page-{index:03}.html":
                    raise ValueError("Invalid input filename")
                data = read_regular(path / record["name"], min(MAX_FILE, MAX_TOTAL - total), owned=True)
                if len(data) != record["bytes"] or sha(data) != record["sha256"]:
                    raise ValueError("Invalid input hash")
                total += len(data)
                snapshot.append((record["original_name"], data))
            return snapshot, json.loads(applied)
        except (OSError, ValueError, TypeError, KeyError):
            raise UploadError("RUN_INPUT_INTEGRITY", "Run input is missing or failed snapshot validation.",
                              run_id=path.name) from None

    def replay(self, run_id, wait_seconds=8, *, applied=None, scope=None):
        self.check_wait(wait_seconds)
        import runpy
        with self.lock:
            path = self.path(run_id)
            state = self.state(path)
            if state["status"] not in {"failed", "partial"}:
                raise UploadError("REPLAY_BLOCKED", "Replay requires a failed or partial run.", run_id=run_id)
            snapshot, saved_applied = self.verified_snapshot(path, state)
            if (scope is None) != (applied is None):
                raise UploadError("INVALID_NOTION_SCOPE", "Pass refreshed names and counts together.")
            if scope is None:
                scope, applied = state["scope"], saved_applied
            self.validate_scope(applied, scope)
            ns = runpy.run_path(str(self.harness))
            scripts = ns["artifact_hashes"](ns["SCRIPTS"])
            revision = sha(json.dumps([scripts, applied, scope], sort_keys=True).encode("utf-8"))
            for candidate in self.run_paths():
                child = self.state(candidate)
                if child.get("parent_run") == run_id and child.get("replay_revision") == revision:
                    if not child.get("files"):
                        raise UploadError("REPLAY_BLOCKED", "A previous replay did not import the snapshot.", run_id=candidate.name)
                    child_id = candidate.name
                    break
            else:
                provenance = {"parent_run": run_id, "replay_revision": revision}
                for field in ("input_mode", "inbox_mode"):
                    if field in state:
                        provenance[field] = state[field]
                child_id = self.store_inputs(snapshot, applied, scope, **provenance)["run_id"]
        return self.advance(child_id, wait_seconds=wait_seconds)

    @staticmethod
    def check_wait(value):
        if type(value) is not int or not 0 <= value <= 10:
            raise UploadError("INVALID_WAIT", "wait_seconds must be 0–10")

    def list_runs(self):
        """Recover persisted IDs after a chat disconnect; no signed URLs or content."""
        with self.lock:
            paths = sorted(self.run_paths(), key=lambda p: (p / "state.json").stat().st_mtime, reverse=True)
            result=[]
            for p in paths[:MAX_RUNS]:
                s=self.state(p)
                result.append({"run_id":p.name,"status":s["status"],
                    "files":[f["original_name"] for f in s.get("files",[])],
                    "phase":s.get("phase")})
            return result

    def merge_judgments(self, run_id, judgments, total):
        if type(total) is not int:
            raise UploadError("FINALIZATION_BLOCKED", "The verified listing count is unavailable.")
        result = self.validate_judgments(run_id, judgments, require_all=False)
        if not result["valid"]:
            raise UploadError("INVALID_JUDGMENTS", "Correct all listed errors and resubmit.", errors=result["errors"])
        p = self.path(run_id)
        draft = p / "judgment-draft.json"
        if self.review_queue(p).path.exists():
            raise ReviewError("USE_REVIEW_QUEUE", "Submit judgments to the active leased review queue.")
        previous = self.judgment_draft(draft)
        merged = {item["row_id"]: item for item in previous}
        merged.update((item["row_id"], item) for item in judgments)
        combined = [merged[i] for i in sorted(merged)]
        save(draft, combined)
        return combined if len(combined) == total else None

    @staticmethod
    def judgment_draft(path):
        if path.exists():
            return json.loads(read_regular(path, 32 * 1024 * 1024, private=True))
        return []

    def validate_judgments(self, run_id, judgments, *, require_all=True):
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
                    datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat(), True, require_all=require_all)
            except (ValueError, OSError, KeyError, TypeError, ns["GateError"]) as exc:
                raise UploadError("FINALIZATION_BLOCKED", self.safe_diagnostic(exc), run_id=run_id) from None
            errors = [{**e,"message":self.safe_diagnostic(e["message"])} for e in errors]
            return {"run_id":run_id,"valid":not errors,"errors":errors,
                    "judgment_count":len(judgments) if isinstance(judgments,list) else None}

    def resume(self, run_id):
        with self.lock:
            status = self.status(run_id).get("harness", {})
            phase = "retry_collect" if status.get("can_retry_collect") else "repair_pack"
            return self.enqueue(run_id, phase)

    @staticmethod
    def check_notion_revision(state, revision):
        if state.get("notion_revision") and state["notion_revision"] != revision:
            raise UploadError("NOTION_REVISION_MISMATCH", "Re-read the approved Notion evidence and verify its fingerprint before judging.")

    def enqueue(self, run_id, phase, judgments=None, *, notion_revision=None, managed_review=False):
        with self.lock:
            p = self.path(run_id)
            s = self.state(p)
            if phase == "start":
                if s["status"] != "uploaded":
                    raise ValueError("Start requires uploaded inputs")
                self.verified_snapshot(p, s)
                args = ["start","--html",*[str(p/f["name"]) for f in s["files"]],
                        "--applied",str(p/"applied.json"),"--notion-scope",s["scope"],
                        "--out",str(p/"work")]
            elif phase in {"repair_pack", "retry_collect"}:
                flag = "can_repair_pack" if phase == "repair_pack" else "can_retry_collect"
                if not self.status(run_id).get("harness", {}).get(flag):
                    raise ValueError("No eligible failed phase to resume")
                self.verified_snapshot(p, s)
                import runpy
                ns = runpy.run_path(str(self.harness))
                manifest = json.loads((p / "work/manifest.json").read_text())
                try:
                    ns["preflight"](manifest)
                except ns["GateError"] as exc:
                    raise UploadError("REPLAY_REQUIRED", self.safe_diagnostic(exc), run_id=run_id) from None
                step = "pack" if phase == "repair_pack" else "collect"
                s.setdefault("retries", {})[step] = 1
                args = ["start", "--resume", "--out", str(p / "work")]
            elif phase == "finalize":
                if not managed_review and self.review_queue(p).path.exists():
                    raise ReviewError("USE_REVIEW_QUEUE", "The active review queue automatically starts Outputs.")
                self.check_notion_revision(s, notion_revision)
                if s["status"] not in {"awaiting_judgments","failed"} or not isinstance(judgments,list):
                    raise ValueError("Finalize requires completed start and judgments array")
                validation = self.validate_judgments(run_id,judgments)
                if not validation["valid"]:
                    raise UploadError("INVALID_JUDGMENTS","Correct all listed errors and resubmit the same run.",run_id=run_id,errors=validation["errors"])
                if (p/"judgments.json").is_file():
                    previous=(p/"judgments.json").read_bytes()
                    archive=p/("judgments-"+sha(previous)+".json")
                    if not archive.exists():
                        write_private(archive, previous)
                save(p/"judgments.json", judgments)
                args = ["finalize","--out",str(p/"work"),"--judgments",str(p/"judgments.json"),"--guro-estimate"]
                if managed_review:
                    args.append("--managed-outputs")
            else:
                raise ValueError("Invalid phase")
            s.pop("error",None)
            s.pop("exit_code",None)
            s.update(status="queued",phase=phase)
            self.publish_state(p, s)
            self.pool.submit(self.execute,p,args)
            return {"run_id":run_id,"status":"queued","phase":phase}

    def execute(self,p,args):
        s = self.state(p)
        s["status"] = "running"
        self.publish_state(p, s)
        try:
            env = {k:v for k,v in os.environ.items() if k in {"PATH","LANG","LC_ALL","TZ","SSL_CERT_FILE","SSL_CERT_DIR"}}
            env["TZ"] = "Asia/Seoul"
            with (p/"execution.log").open("ab") as log:
                with subprocess.Popen([sys.executable,"-I",str(self.harness),*args], stdout=log, stderr=log,
                                      env=env, start_new_session=True, pass_fds=(self.process_lock.fileno(),)) as proc:
                    self.active_children[p.name] = proc
                    try:
                        proc.wait(timeout=14_400)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        raise
                    finally:
                        self.active_children.pop(p.name, None)
            m = json.loads((p/"work/manifest.json").read_text())
            allowed = {"awaiting_judgments"} if args[0]=="start" else {"complete","partial"}
            s.update(exit_code=proc.returncode,status=m["status"] if proc.returncode==0 and m["status"] in allowed else "failed")
        except Exception:
            s.update(status="failed",error="Execution failed; inspect server logs")
        with self.lock:
            self.publish_state(p, s)
            if s["status"] == "awaiting_judgments" and m.get("listing_rows") == 0:
                try:
                    self.enqueue(p.name, "finalize", [], notion_revision=s.get("notion_revision"))
                except (OSError, ValueError):
                    logging.getLogger("job-search").warning("Empty result finalization requires continuation")

    def outputs(self,run_id,final=False):
        p = self.path(run_id)
        state = self.state(p)
        permitted = {"complete","partial"} if final else {"awaiting_judgments","complete","partial"}
        if state["status"] not in permitted:
            if final or not self.status(run_id).get("harness",{}).get("can_retry_finalize"):
                raise ValueError("Output unavailable in current state")
        work = (p / "work").resolve()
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
        rows = {}
        if final:
            rows = dict(zip(m["result"]["paths"],
                            (m["result"].get("ranking_rows", m["result"].get("total")),
                             m["result"].get("evidence_rows"))))
        return [{"name":str(x.relative_to(work)),"bytes":x.stat().st_size,"sha256":sha(x.read_bytes()),
                 **({"rows":rows[str(x)]} if rows.get(str(x)) is not None else {})} for x in paths]

    def read(self,run_id,name,offset=0,final=False):
        import base64
        meta = next((x for x in self.outputs(run_id,final) if x["name"]==name),None)
        if meta is None or type(offset) is not int or not 0<=offset<=meta["bytes"]:
            raise ValueError("Invalid output name or offset")
        path = self.path(run_id) / "work" / name
        if path.is_symlink():
            raise ValueError("Output must be a regular file")
        data = path.read_bytes()
        if sha(data) != meta["sha256"]:
            raise ValueError("Output hash mismatch")
        if final:
            part = data[offset:offset+12288]
            return {**meta,"offset":offset,"next_offset":offset+len(part) if offset+len(part)<len(data) else None,"base64":base64.b64encode(part).decode()}
        # Text review is paged by Unicode characters so Korean is never split.
        text = data.decode("utf-8")
        if offset>len(text):
            raise ValueError("Invalid character offset")
        part = text[offset:offset+10000]
        return {**meta,"offset":offset,"next_offset":offset+len(part) if offset+len(part)<len(text) else None,"text":part}
