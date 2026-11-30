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
        if not sidecar.is_symlink() and sidecar.stat().st_size <= 4096:
            saved = json.loads(sidecar.read_bytes())
            counts = saved["statuses"]
            if (saved["total"] == total and counts.keys() <= KNOWN
                    and all(type(n) is int and n >= 0 for n in counts.values())
                    and sum(counts.values()) <= total and saved["started"] >= started - 1):
                return counts, saved["updated"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    # v9 also atomically replaced the JSONL after each posting. Read it in bounded space.
    path = work / "postings.jsonl"
    counts, seen = Counter(), set()
    try:
        if path.is_symlink() or path.stat().st_size > 64 * 1024 * 1024:
            return {}, None
        with path.open("rb") as stream:
            while True:
                line = stream.readline(8 * 1024 * 1024 + 1)
                if not line:
                    break
                if len(line) > 8 * 1024 * 1024:
                    return {}, None
                row = json.loads(line)
                row_id, status = row["row_id"], row["status"]
                if type(row_id) is int and 1 <= row_id <= total and row_id not in seen and status in KNOWN:
                    counts[status] += 1
                    seen.add(row_id)
            import os
            return counts, os.fstat(stream.fileno()).st_mtime
    except (OSError, ValueError, KeyError, TypeError):
        return {}, None


def collect_progress(work, total, stage, running, now=None):
    now = time.time() if now is None else now
    started = datetime.fromisoformat(stage["started"].replace("Z", "+00:00")).timestamp()
    end = datetime.fromisoformat(stage["finished"].replace("Z", "+00:00")).timestamp() if stage.get("finished") else now
    counts, updated = checkpoint(work, total, started)
    elapsed = max(0, end - started)
    done = sum(counts.values())
    remaining = total - done
    text = counts.get("ok", 0) + counts.get("mixed", 0)
    image = counts.get("image", 0)
    rate = 60 * done / elapsed if elapsed > 0 and done else None
    stalled = running and now - (updated or started) >= STALL_SECONDS
    return {"stage": "collect", "total": total, "processed": done, "remaining": remaining,
            "succeeded": text + image, "text": text, "image_only": image,
            "failed": sum(counts.get(label, 0) for label in ("fetch_failed", "blocked", "invalid_input")),
            "statuses": dict(counts), "elapsed_seconds": round(elapsed),
            "last_progress_at": datetime.fromtimestamp(updated, timezone.utc).isoformat() if updated and done else None,
            "process_running": running, "heartbeat_at": datetime.fromtimestamp(now, timezone.utc).isoformat() if running else None,
            "stalled": stalled, "rows_per_minute": round(rate, 2) if rate else None,
            "eta_seconds": round(60 * remaining / rate) if rate and running and not stalled and done >= 3 else None}
