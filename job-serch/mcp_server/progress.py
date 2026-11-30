"""Read live collector counters without exposing posting text or remote URLs."""
from collections import Counter
from datetime import datetime, timezone
import json
import time

KNOWN = {"ok", "mixed", "image", "empty", "blocked", "expired", "invalid_input", "fetch_failed"}
STALL_SECONDS = 300


def checkpoint(work, total, started):
    sidecar = work / "collect-progress.json"
    try:
        if not sidecar.is_symlink() and sidecar.stat().st_size <= 16384:
            saved = json.loads(sidecar.read_bytes())
            counts = saved["statuses"]
            if (saved["total"] == total and counts.keys() <= KNOWN
                    and all(type(n) is int and n >= 0 for n in counts.values())
                    and sum(counts.values()) <= total and saved["started"] >= started - 1):
                return counts, saved["updated"], saved
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    # v9 also atomically replaced the JSONL after each posting. Read it in bounded space.
    path = work / "postings.jsonl"
    counts, seen = Counter(), set()
    try:
        if path.is_symlink() or path.stat().st_size > 64 * 1024 * 1024:
            return {}, None, {}
        with path.open("rb") as stream:
            while True:
                line = stream.readline(8 * 1024 * 1024 + 1)
                if not line:
                    break
                if len(line) > 8 * 1024 * 1024:
                    return {}, None, {}
                row = json.loads(line)
                row_id, status = row["row_id"], row["status"]
                if type(row_id) is int and 1 <= row_id <= total and row_id not in seen and status in KNOWN:
                    counts[status] += 1
                    seen.add(row_id)
            import os
            return counts, os.fstat(stream.fileno()).st_mtime, {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}, None, {}


def collect_progress(work, total, stage, running, now=None):
    now = time.time() if now is None else now
    started = datetime.fromisoformat(stage["started"].replace("Z", "+00:00")).timestamp()
    end = datetime.fromisoformat(stage["finished"].replace("Z", "+00:00")).timestamp() if stage.get("finished") else now
    counts, updated, live = checkpoint(work, total, started)
    elapsed = max(0, end - started)
    done = sum(counts.values())
    remaining = total - done
    text = counts.get("ok", 0) + counts.get("mixed", 0)
    image = counts.get("image", 0)
    reused = live.get("reused", 0)
    reused = reused if type(reused) is int and 0 <= reused <= done else 0
    current = done - reused
    rate = 60 * current / elapsed if elapsed > 0 and current else None
    stalled = running and now - (updated or started) >= STALL_SECONDS
    return {"stage": "collect", "total": total, "processed": done, "remaining": remaining,
            "succeeded": text + image, "text": text, "image_only": image,
            "failed": sum(counts.get(label, 0) for label in ("fetch_failed", "blocked", "invalid_input")),
            "statuses": dict(counts), "elapsed_seconds": round(elapsed),
            "cache_reused": reused, "processed_this_attempt": current,
            "phase": live.get("phase"), "site_total": live.get("site_total", {}),
            "site_processed": live.get("site_processed", {}), "workers": live.get("workers", {}),
            "requests": live.get("requests", {}), "company_target": live.get("company_target", 0),
            "company_done": live.get("company_done", 0), "retry_pending": 0,
            "last_progress_at": datetime.fromtimestamp(updated, timezone.utc).isoformat() if updated and done else None,
            "process_running": running, "heartbeat_at": datetime.fromtimestamp(now, timezone.utc).isoformat() if running else None,
            "stalled": stalled, "rows_per_minute": round(rate, 2) if rate else None,
            "eta_seconds": round(60 * remaining / rate) if rate and running and not stalled and current >= 3 else None}
