"""Single-tenant job runner. No arbitrary commands or paths."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import urllib.request
from urllib.parse import urlsplit
import uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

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

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("File download redirects are not permitted")

def download(file, hosts, limit):
    url = urlsplit(file["download_url"])
    if (url.scheme != "https" or url.hostname not in hosts or url.username
            or url.password or url.port not in (None, 443)):
        raise ValueError("File URL host not approved")
    # Require a deployment egress firewall as an additional DNS-rebinding defense.
    if any(not ipaddress.ip_address(x[4][0]).is_global
           for x in socket.getaddrinfo(url.hostname, 443, type=socket.SOCK_STREAM)):
        raise ValueError("Non-public file host")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(file["download_url"], timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit or not data:
        raise ValueError("File is empty or exceeds size limit")
    return data

class Runner:
    def __init__(self, root, hosts, fetch=download, harness=HARNESS):
        self.root = Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.hosts = set(hosts)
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

    def upload(self, files, applied, scope):
        if not 1 <= len(files) <= 30 or len({f["file_id"] for f in files}) != len(files):
            raise ValueError("Require 1–30 distinct HTML files")
        if not isinstance(applied, list) or not all(isinstance(n,str) and n.strip() for n in applied):
            raise ValueError("Invalid applied names")
        # Reuse original scope validator, not a weaker copy.
        import runpy
        runpy.run_path(str(self.harness))["check_scope"](scope, len(applied))
        with self.lock:
            if len(list(self.root.glob("*/state.json"))) >= MAX_RUNS:
                raise ValueError("Run quota reached; operator must purge expired runs")
            p = self.root / uuid.uuid4().hex
            p.mkdir(mode=0o700)
            save(p / "state.json", {"status":"uploading"})
        try:
            records = []
            total = 0
            for i, f in enumerate(files, 1):
                name = f.get("file_name") or f"page-{i}.html"
                if Path(name).suffix.lower() not in {".html",".htm"}:
                    raise ValueError("Only HTML files accepted")
                data = self.fetch(f, self.hosts, min(MAX_FILE, MAX_TOTAL-total))
                total += len(data)
                if total > MAX_TOTAL or not data:
                    raise ValueError("Total upload limit exceeded")
                target = f"page-{i:03}.html"
                (p / target).write_bytes(data)
                records.append({"name":target,"original_name":Path(name).name,"bytes":len(data),"sha256":sha(data)})
            save(p / "applied.json", applied)
            state = {"status":"uploaded","files":records,"scope":scope,"applied_sha256":sha((p/"applied.json").read_bytes())}
            save(p / "state.json", state)
            return {"run_id":p.name, **state}
        except Exception:
            save(p / "state.json", {"status":"failed","error":"Upload failed; no execution started"})
            raise ValueError("Upload failed; check approved file host, file type and limits") from None

    def state(self, p):
        return json.loads((p / "state.json").read_text())

    def status(self, run_id):
        p = self.path(run_id)
        state = self.state(p)
        manifest = p / "work/manifest.json"
        if manifest.is_file():
            m = json.loads(manifest.read_text())
            state["harness"] = {k:m.get(k) for k in ("status","collection","listing_rows","result")}
        return state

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
            elif phase == "finalize":
                if s["status"] != "awaiting_judgments" or not isinstance(judgments,list):
                    raise ValueError("Finalize requires completed start and judgments array")
                save(p/"judgments.json", judgments)
                args = ["finalize","--out",str(p/"work"),"--judgments",str(p/"judgments.json"),"--guro-estimate"]
            else:
                raise ValueError("Invalid phase")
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
