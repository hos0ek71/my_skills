"""Connect sealed harness artifacts to leased, recoverable AI review."""
from datetime import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import runpy
import stat
import time
from urllib.parse import urlsplit

from build_outputs import assess
from collect_postings import strip_personal
from events import iso
from judgment_schema import VERSION
from review import ReviewQueue, error, fingerprint
from stage_inputs import stamp, write_private

STEPS = ("build", "collect", "pack")
ARTIFACT = re.compile(
    r"채용공고\.csv|input-report\.json|postings\.jsonl|companies\.jsonl|summary\.json|"
    r"blocked_hosts\.json|collect-profile\.json|list-review\.jsonl|"
    r"unavailable\.md|nonit_titles\.md|batches/batch_\d+\.md"
)
CONTINUATION = "review.continuation_ready"
MAX_SIGNALS = 3
QUIET_SECONDS = 120
LOG = logging.getLogger("job-search")


class ReviewError(ValueError):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.details = code, details


def revision_required(revision):
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{64}", revision):
        raise ReviewError("NOTION_REVISION_REQUIRED", "Re-read the approved Notion sources and provide the SHA-256 revision.")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local_bytes(path, limit=128 * 1024 * 1024):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        before = os.fstat(fd)
        if (not stat.S_ISREG(before.st_mode) or before.st_uid != os.getuid()
                or before.st_nlink != 1 or before.st_size > limit):
            raise ValueError("Invalid sealed artifact")
        data = handle.read(limit+1)
        if len(data) != before.st_size or stamp(before) != stamp(os.fstat(fd)):
            raise ValueError("Sealed artifact changed during read")
        return data


def evidence_url(raw):
    try:
        url = urlsplit(raw)
        if url.scheme == "https" and url.hostname and not url.username and not url.password:
            return raw if len(raw) <= 2048 else ""
    except (TypeError, ValueError):
        pass
    return ""


class ReviewWorkflow:
    def review_queue(self, path):
        return ReviewQueue(path / "evaluation.sqlite")

    def review_material(self, path, state, *, allow_older_scripts=False, cached=False):
        """Verify the source independently of its queue and output state."""
        path = path.resolve()
        work = path / "work"
        cache = self.review_material_cache
        state_identity = fingerprint([state["files"], state["scope"], state["applied_sha256"]])
        previous = cache.pop(path, None)
        if cached and previous and previous[0] == state_identity:
            try:
                if all(stamp(file.lstat()) == identity for file, identity in previous[1].items()):
                    cache[path] = previous
                    return previous[2]
            except OSError:
                pass
        ns = runpy.run_path(str(self.harness))
        try:
            raw = local_bytes(work / "manifest.json", 8 * 1024 * 1024)
            manifest = json.loads(raw)
            inputs = [path / f["name"] for f in state["files"]] + [path / "applied.json"]
            if any(p.parent != path for p in inputs):
                raise ValueError("Invalid input")
            expected_inputs = {str(p): item["sha256"] for p, item in zip(inputs, state["files"])}
            expected_inputs[str(inputs[-1])] = state["applied_sha256"]
            if manifest["inputs"] != expected_inputs or manifest["scope"] != ns["check_scope"](state["scope"], manifest["applied_count"]) or work.resolve() != work:
                raise ValueError("Manifest does not match the Run")
            dependencies = [*inputs, work/"manifest.json"]
            for label in STEPS:
                for absolute in manifest["steps"][label]["artifacts"]:
                    file = Path(absolute)
                    if not ARTIFACT.fullmatch(file.relative_to(work).as_posix()) or file.resolve() != file:
                        raise ValueError("Invalid review artifact")
                    dependencies.append(file)
            scripts = ns["SCRIPTS"] if not allow_older_scripts else ()
            witnesses = {file: stamp(file.lstat()) for file in (*dependencies, *scripts)} if cached else {}
            if cached and digest(local_bytes(work/"manifest.json", 8 * 1024 * 1024)) != digest(raw):
                raise ValueError("Manifest changed during seal verification")
            ns["verify_hashes"](expected_inputs, "input")
            entries = {}
            for label in STEPS:
                step = manifest["steps"][label]
                if step["status"] != "verified" or step["exit_code"] != 0 or not step["artifacts"]:
                    raise ValueError("Unverified stage")
                artifacts = step["artifacts"]
                names = []
                for absolute, expected in artifacts.items():
                    file = Path(absolute)
                    name = file.relative_to(work).as_posix()
                    if (not ARTIFACT.fullmatch(name) or file.resolve() != file
                            or not re.fullmatch(r"[0-9a-f]{64}", expected)):
                        raise ValueError("Invalid artifact name")
                    if digest(local_bytes(file)) != expected:
                        raise ValueError("Artifact checksum mismatch")
                    names.append(name)
                entries[label] = {name: artifacts[str(work / name)] for name in names}
            required = {"build": {"채용공고.csv", "input-report.json"},
                        "collect": {"postings.jsonl", "summary.json", "companies.jsonl"},
                        "pack": {"nonit_titles.md", "unavailable.md"}}
            if any(not keys <= entries[label].keys() for label, keys in required.items()):
                raise ValueError("Manifest is missing required evidence")
            if not allow_older_scripts and manifest["scripts"] != ns["artifact_hashes"](ns["SCRIPTS"]):
                raise ReviewError("REVIEW_MIGRATION_REQUIRED", "Activate a linked evaluation Run with migrate=true.")
            rows = ns["listing"](work/"채용공고.csv", allow_empty=bool(manifest.get("extraction")))
            posts, _ = ns["collected"](work, rows)
            if set(ns["packed"](work, posts)) != {work / name for name in entries["pack"]}:
                raise ValueError("Pack coverage does not match sealed files")
            if manifest["listing_rows"] != len(posts):
                raise ValueError("Manifest row count does not match")
        except ReviewError:
            raise
        except (OSError, ValueError, TypeError, KeyError, ns["GateError"]) as exc:
            raise ReviewError("REVIEW_EVIDENCE_INVALID", "The Run inputs or Build, Collect and Pack seals failed verification.") from exc
        # Provenance includes original verified script digests. The queue seal
        # remains constant when the Outputs step or executable status changes.
        seal = fingerprint([VERSION, expected_inputs, entries, manifest["scripts"], manifest["scope"]])
        material = ns, manifest, entries, rows, posts, seal, digest(raw)
        if cached:
            if any(stamp(file.lstat()) != identity for file, identity in witnesses.items()):
                raise ReviewError("REVIEW_EVIDENCE_INVALID", "Evidence changed while verifying its seal.")
            cache[path] = (state_identity, witnesses, material)
            if len(cache) > 2:
                cache.popitem(last=False)
        return material

    @staticmethod
    def packets(rows, posts):
        return {
            i: {"row_id": i, "posting_id": str(post.get("posting_id") or rows[i-1]["공고ID"]),
                "company": strip_personal(rows[i-1]["기업명"]), "title": strip_personal(rows[i-1]["공고명"]),
                "url": evidence_url(rows[i-1]["공고URL"]),
                "source_url": evidence_url(post.get("source_url", "")),
                "conditions": {key: strip_personal(rows[i-1][key]) for key in
                               ("근무지역", "학력", "경력", "고용형태", "마감표시", "직무태그") if rows[i-1].get(key)},
                "status": post["status"], "has_images": bool(post.get("has_images") or post["status"] == "image"),
                "image_source_url": evidence_url(rows[i-1]["공고URL"]) if post["status"] == "image" else None,
                "body": post.get("text", "") if post["status"] in {"ok", "mixed", "image"} else ""}
            for i, post in posts.items()
        }

    def initialize_review(self, path, state, revision, material):
        queue = self.review_queue(path)
        ns, manifest, _, rows, posts, seal, _ = material
        packets = self.packets(rows, posts)
        if queue.path.exists():
            queue.binding(revision, seal)
            return queue, packets, 0
        legacy = self.judgment_draft(path / "judgment-draft.json")
        # Unbound legacy decisions cannot establish that a single revision was used.
        candidates = legacy if state.get("notion_revision") == revision else []
        accepted = {}
        if candidates:
            errors = ns["validate_finalization"](path/"work", manifest, candidates, "", True, require_all=False)
            if any(e["row_id"] is None for e in errors):
                candidates = []
            invalid = {e["row_id"] for e in errors}
            accepted = {j["row_id"]: j for j in candidates if isinstance(j, dict) and j.get("row_id") not in invalid}
        queue.initialize(revision, seal, packets, list(accepted.values()))
        return queue, packets, len(legacy) - len(accepted)

    @staticmethod
    def check_review_row(item, delivered, rows, posts):
        i = item["row_id"]
        post = posts[i]
        status = post["status"]
        evidence = item.get("evidence", {})
        if status in {"ok", "mixed", "image"} and delivered < len(post.get("text", "")):
            return [error(i, "body", "EVIDENCE_NOT_READ", "Read the remaining pages before submitting.")]
        if item.get("image_reviewed") and (status not in {"image", "mixed"} or not evidence):
            return [error(i, "image_reviewed", "IMAGE_SOURCE_REQUIRED", "Claim image review only for an actual image and cite evidence.")]
        readable = status in {"ok", "mixed"} or status == "image" and item.get("image_reviewed") is True
        if not readable and (item["decision"] not in {"insufficient", "check"}
                             or any(e.get("score") is not None for e in evidence.values())):
            return [error(i, "decision", "UNAVAILABLE_EVIDENCE", "Use check or insufficient and leave scores empty for unreadable postings.")]
        try:
            assess(item, rows[i-1], post, True, None)
        except (ValueError, TypeError, KeyError, AttributeError):
            return [error(i, "evidence", "EVIDENCE_RULE", "Compare the evidence status, score and decision with the schema.")]
        return []

    def review_progress(self, run_id):
        path = self.path(run_id)
        state = self.state(path)
        queue = self.review_queue(path)
        if not queue.path.exists():
            label = {"awaiting_judgments":"review_ready","complete":"complete","partial":"partial",
                     "failed":"failed"}.get(state["status"], "review_pending")
            return {"run_id": run_id, "state": label, "activated": False}
        info = queue.progress()
        if state["status"] in {"complete", "partial"}:
            info["state"] = state["status"]
        elif not info["remaining"] and info["finalization_attempts"] >= 3 and state["status"] != "running" and state["status"] != "queued":
            info["state"] = "finalization_failed"
        elif state.get("phase") == "finalize":
            if state["status"] in {"queued", "running"}:
                info["state"] = "finalizing"
            elif state["status"] == "failed":
                info["state"] = "finalization_failed"
        return {"run_id": run_id, "activated": True, **info}

    def next_review_batch(self, run_id, revision, *, batch=None, token=None, row_id=None, offset=None):
        revision_required(revision)
        with self.lock:
            path = self.path(run_id)
            state = self.state(path)
            if state["status"] != "awaiting_judgments":
                return {"run_id": run_id, "batch_id": None, "reason": state["status"]}
            if not self.review_queue(path).path.exists() and not state.get("notion_revision"):
                raise ReviewError("REVIEW_ACTIVATION_REQUIRED", "Activate with resume_review and the verified criteria revision.")
            if state.get("notion_revision") and revision != state["notion_revision"]:
                raise ReviewError("NOTION_REVISION_MISMATCH", "Use the original approved criteria revision.")
            material = self.review_material(path, state, cached=True)
            queue, packets, _ = self.initialize_review(path, state, revision, material)
            if any(value is not None for value in (batch, token, row_id, offset)):
                if not (batch and token and type(row_id) is int and type(offset) is int):
                    raise ReviewError("INVALID_PAGE", "Provide batch_id, lease_id, row_id and offset together.")
                result = queue.page(packets, revision, batch, token, row_id, offset)
            else:
                result = queue.lease(packets, revision)
                if not result["batch_id"] and queue.completed(revision) is not None:
                    self.finish_review(path, state, queue, revision)
            return {"run_id": run_id, "schema_version": VERSION, "notion_scope": state["scope"], **result}

    def submit_review_batch(self, run_id, revision, batch, token, judgments):
        revision_required(revision)
        with self.lock:
            path = self.path(run_id)
            state = self.state(path)
            if state["status"] not in {"awaiting_judgments", "queued", "running", "complete", "partial"}:
                raise ReviewError("REVIEW_NOT_READY", "Check the stored review and Outputs status before continuing.")
            _, _, _, rows, posts, seal, _ = self.review_material(path, state, cached=True)
            queue = self.review_queue(path)
            queue.binding(revision, seal)
            result = queue.submit(revision, batch, token, judgments,
                                  lambda item, delivered: self.check_review_row(item, delivered, rows, posts))
            if state["status"] == "awaiting_judgments":
                self.finish_review(path, state, queue, revision)
            return {**result, "run_id": run_id, "review": self.review_progress(run_id)}

    def resume_review(self, run_id, revision, *, migrate=False, retry_paused=False):
        revision_required(revision)
        with self.lock:
            path = self.path(run_id)
            state = self.state(path)
            if migrate:
                return self.link_evaluation(path, state, revision)
            if state["status"] not in {"awaiting_judgments", "failed"}:
                return self.review_progress(run_id)
            if state.get("notion_revision") and state["notion_revision"] != revision:
                raise ReviewError("NOTION_REVISION_MISMATCH", "Use the original revision or explicitly create a linked evaluation Run.")
            material = self.review_material(path, state)
            queue, _, discarded = self.initialize_review(path, state, revision, material)
            if retry_paused and queue.progress()["counts"].get("paused"):
                queue.allow_retry()
            self.finish_review(path, state, queue, revision, allow_failed=True)
            return {**self.review_progress(run_id), "legacy_judgments_not_adopted": discarded}

    def finish_review(self, path, state, queue, revision, *, allow_failed=False):
        items = queue.completed(revision)
        if items is None or state["status"] not in ({"awaiting_judgments", "failed"} if allow_failed else {"awaiting_judgments"}):
            return
        ns, manifest, _, _, posts, seal, _ = self.review_material(path, state)
        queue.binding(revision, seal)
        if {item["row_id"] for item in items} != posts.keys() or len(items) != len(posts):
            raise ReviewError("REVIEW_INCOMPLETE", "The judgment row IDs do not match the verified listings.")
        if state["status"] == "failed" and manifest.get("output_publication"):
            if ns["recover_managed_outputs"]((path/"work").resolve(), manifest, (path/"judgments.json").resolve()):
                state.update(status=manifest["status"], exit_code=0, recovered_manifest=True)
                state.pop("error", None)
                self.publish_state(path, state)
                return
        if not queue.reserve_finalization():
            raise ReviewError("FINALIZATION_BUDGET", "Inspect Outputs logs before attempting a new linked run.")
        self.enqueue(path.name, "finalize", items, notion_revision=state.get("notion_revision"), managed_review=True)

    def link_evaluation(self, path, state, revision):
        from runner import save
        if state["status"] != "awaiting_judgments":
            raise ReviewError("REVIEW_NOT_READY", "A linked evaluation requires a Run with sealed Build, Collect and Pack.")
        ns, manifest, entries, _, _, _, original_manifest = self.review_material(path, state, allow_older_scripts=True)
        key = fingerprint([path.name, original_manifest, revision, ns["artifact_hashes"](ns["SCRIPTS"])])
        for candidate in self.run_paths():
            current = self.state(candidate)
            if current.get("evaluation_link") != key:
                continue
            if self.review_queue(candidate).path.is_file() and current["status"] not in {"uploading", "uploaded"}:
                return {**self.review_progress(candidate.name), "parent_run": path.name}
            if current["status"] != "uploaded":
                raise ReviewError("LINK_INCOMPLETE", "Inspect the incomplete linked Run before retrying.",
                                  run_id=candidate.name)
            self.verified_snapshot(candidate, current)
            child_id = candidate.name
            break
        else:
            inputs, applied = self.verified_snapshot(path, state)
            child_id = self.store_inputs(inputs, applied, state["scope"], parent_run=path.name,
                                         evaluation_link=key, notion_revision=revision)["run_id"]
        child = self.path(child_id).resolve()
        work = child/"work"
        work.mkdir(mode=0o700, exist_ok=True)
        if work.is_symlink():
            raise ReviewError("LINK_INCOMPLETE", "The linked workspace is not a regular directory.", run_id=child_id)
        for label, artifacts in entries.items():
            rebased = {}
            for name, checksum in artifacts.items():
                src, destination = path/"work"/name, work/name
                body = local_bytes(src)
                if digest(body) != checksum:
                    raise ReviewError("REVIEW_EVIDENCE_INVALID", "Source artifact changed during copy.")
                destination.parent.mkdir(mode=0o700, exist_ok=True)
                if destination.parent.resolve() != destination.parent:
                    raise ReviewError("LINK_INCOMPLETE", "The linked artifact directory is unsafe.", run_id=child_id)
                try:
                    write_private(destination, body)
                except FileExistsError:
                    if digest(local_bytes(destination)) != checksum:
                        raise ReviewError("LINK_INCOMPLETE", "Existing linked evidence failed verification.", run_id=child_id) from None
                rebased[str(destination)] = checksum
            manifest["steps"][label]["artifacts"] = rebased
        source_draft, linked_draft = path/"judgment-draft.json", child/"judgment-draft.json"
        if state.get("notion_revision") == revision and source_draft.is_file():
            draft = local_bytes(source_draft, 32 * 1024 * 1024)
            try:
                write_private(linked_draft, draft)
            except FileExistsError:
                if local_bytes(linked_draft, 32 * 1024 * 1024) != draft:
                    raise ReviewError("LINK_INCOMPLETE", "Existing linked draft failed verification.", run_id=child_id) from None
        manifest.update(work=str(work), input_html=[str(child/f["name"]) for f in state["files"]],
                        applied=str(child/"applied.json"),
                        inputs={str(child/Path(name).name): sha for name, sha in manifest["inputs"].items()},
                        evaluation_source={"run_id": path.name, "manifest_sha256": original_manifest,
                                           "original_script_sha256": manifest["scripts"]},
                        scripts=ns["artifact_hashes"](ns["SCRIPTS"]), status="awaiting_judgments")
        manifest["steps"]["collect"].pop("checkpoints", None)
        save(work/"manifest.json", manifest)
        current = self.state(child)
        current.update(status="awaiting_judgments", exit_code=0, phase="evaluation_only")
        material = self.review_material(child, current)
        self.initialize_review(child, current, revision, material)
        # A migration is not a new Pack transition, so no past review_ready is replayed.
        save(child/"state.json", current)
        return {**self.review_progress(child_id), "parent_run": path.name}

    def reconcile_reviews(self, *, interrupted=False):
        for path in self.run_paths():
            queue = self.review_queue(path)
            with self.lock:
                try:
                    state = self.state(path)
                    if not queue.path.is_file():
                        if (state["status"] != "awaiting_judgments" or not state.get("notion_revision")
                                or not self.events.active_review(path.name, CONTINUATION)):
                            continue
                        material = self.review_material(path, state, cached=True)
                        self.initialize_review(path, state, state["notion_revision"], material)
                    if state["status"] == "failed" and state.get("error") == "RUN_INTERRUPTED" and interrupted:
                        self.recover_interrupted_review(path, state)
                        state = self.state(path)
                    if state["status"] != "awaiting_judgments":
                        continue
                    progress = queue.progress()
                    revision = progress["criteria_revision"]
                    if not progress["remaining"] and progress["finalization_attempts"] >= 3:
                        continue
                    if not progress["remaining"]:
                        self.finish_review(path, state, queue, revision)
                    else:
                        self.signal_review(path, state, progress)
                except Exception as exc:
                    LOG.warning("Evaluation reconciliation deferred (%s)", type(exc).__name__)

    def recover_interrupted_review(self, path, state):
        from runner import save
        if state.get("phase") != "finalize":
            return
        ns, manifest, _, _, _, _, _ = self.review_material(path, state)
        if manifest["status"] == "running":
            if ns["recover_managed_outputs"]((path/"work").resolve(), manifest, (path/"judgments.json").resolve()):
                state.update(status=manifest["status"], exit_code=0, recovered_manifest=True)
                state.pop("error", None)
                self.publish_state(path, state)
                return
            previous = manifest["steps"].get("outputs", {})
            manifest["steps"]["outputs"] = {**previous, "status":"failed", "error":"RUN_INTERRUPTED"}
            manifest["status"] = "failed"
            save(path/"work/manifest.json", manifest)
        elif manifest["status"] == "awaiting_judgments":
            state.update(status="awaiting_judgments")
            save(path/"state.json", state)
            return
        queue = self.review_queue(path)
        self.finish_review(path, state, queue, queue.progress()["criteria_revision"], allow_failed=True)

    def signal_review(self, path, state, progress):
        if not self.events.active_review(path.name, CONTINUATION) or progress["state"] not in {
            "review_waiting_client", "review_retry_pending"
        }:
            return
        journal = state.get("event_journal", [])
        sent = [event for event in journal if event["name"] == CONTINUATION]
        last = datetime.fromisoformat(sent[-1]["timestamp"].replace("Z", "+00:00")).timestamp() if sent else 0
        moment = time.time()
        if len(sent) >= MAX_SIGNALS or moment - max(progress["last_activity_at"], last) < QUIET_SECONDS:
            return
        _, manifest, _, _, _, _, _ = self.review_material(path, state)
        version = state.get("state_version", 0) + 1
        event = {
            "eventId": "evt_"+fingerprint([path.name, CONTINUATION, len(sent)+1]), "name": CONTINUATION,
            "timestamp": iso(moment), "cursor": None,
            "data": {"run_id": path.name, "status":"awaiting_judgments", "phase":"review",
                     "state_version":version, "listing_rows":progress["total"],
                     "processed":sum(manifest["collection"].values()), "review_ready":True,
                     "results_ready":False, "recoverable":True, "error_code":None},
        }
        self.publish_state(path, state, explicit_event=event)
