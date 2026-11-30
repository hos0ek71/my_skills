"""Bounded metrics for the collector without recording URLs or response contents."""
from collections import Counter, defaultdict, deque
from contextvars import ContextVar
from contextlib import contextmanager
import resource
import threading
import time

CONTEXT = ContextVar("collection_profile", default=None)


class Profile:
    def __init__(self, detailed=False):
        self.lock = threading.Lock()
        self.detailed = detailed
        self.counts = Counter()
        self.durations = Counter()
        self.samples = defaultdict(lambda: deque(maxlen=4096))
        self.started, self.cpu = time.perf_counter(), time.process_time()

    def count(self, key, value=1):
        with self.lock:
            self.counts[key] += value

    def observe(self, key, elapsed):
        with self.lock:
            self.durations[key] += elapsed
            if key.startswith("request."):
                self.samples[key].append(elapsed)

    def counters(self):
        with self.lock:
            return dict(self.counts)

    def report(self, storage):
        with self.lock:
            percentiles = {}
            for key, values in self.samples.items():
                ordered = sorted(values)
                percentiles[key] = {f"p{p}_ms": round(ordered[(len(ordered)-1)*p//100]*1000, 3)
                                    for p in (50, 95, 99)}
            return {"counts": dict(self.counts), "seconds": {k: round(v, 6) for k, v in self.durations.items()},
                    "request_latency": percentiles, "wall_seconds": time.perf_counter()-self.started,
                    "cpu_seconds": time.process_time()-self.cpu,
                    "maxrss_raw": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, "storage": dict(storage)}


def count(key):
    profile = CONTEXT.get()
    if profile:
        profile.count(key)


@contextmanager
def span(key):
    profile = CONTEXT.get()
    if not profile or not profile.detailed:
        yield
        return
    started = time.perf_counter()
    try:
        yield
    finally:
        profile.observe(key, time.perf_counter()-started)
