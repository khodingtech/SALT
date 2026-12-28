"""Bounded streams for trusted host applications. No database writes or global pools."""
from collections import deque
from contextlib import closing
from concurrent.futures import ProcessPoolExecutor
import csv
from io import BytesIO
import multiprocessing
import os
from pathlib import Path
import runpy
import sys
from time import perf_counter

from ..services.compute import _format
from ..services.data import _number
from ..services.rag import Knowledge, _check
from ..shield.validation import integer

MIB = 1024 * 1024
MAX_LINE = 64 * 1024


def _resources():
    cpus = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    try:
        cpus = min(cpus, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        pass
    try:
        from ..studio.resources import counters
        available = counters()[3] // MIB
    except (OSError, ValueError, IndexError, KeyError):
        available = None
    return cpus, available


def _plan(workers, large):
    if workers != "auto":
        integer("workers", workers, high=4)
    cpus, available = _resources()
    # Reserve a logical processor and memory for Windows and foreground apps.
    if available is None or available < 1536:
        limit, reason = 1, "low or unknown free memory"
    elif cpus < 3:
        limit, reason = 1, "reserve CPU capacity"
    else:
        limit = min(cpus - 1, 2 if available < 3072 else 4)
        reason = "CPU and memory allowance"
    if workers == "auto":
        count = min(2, limit) if large else 1
        if not large:
            reason = "avoid process startup for a small or unsized stream"
    else:
        count = min(workers, limit)
        if count == workers:
            reason = "manual setting"
    block = 128 * 1024 if available is None or available < 1536 else 512 * 1024
    return dict(workers=count, reason=reason, logical_cpus=cpus, available_mib=available,
                block_bytes=block, max_pending=count * 2 if count > 1 else 1)


def _peak():
    """Lifetime high-water mark for this process only, in bytes."""
    try:
        if sys.platform == "win32":
            import ctypes as c
            class Counters(c.Structure):
                _fields_ = [("size", c.c_uint32), ("faults", c.c_uint32),
                            ("peak", c.c_size_t), ("other", c.c_size_t * 7)]
            info = Counters(c.sizeof(Counters))
            if c.windll.psapi.GetProcessMemoryInfo(c.c_void_p(-1), c.byref(info), info.size):
                return info.peak
        elif sys.platform in ("linux", "darwin"):
            import resource
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            return peak if sys.platform == "darwin" else peak * 1024
    except (ImportError, OSError, AttributeError):
        pass
    return None


def _adaptive(fn, items, plan, workers, size, length):
    """Use actual work as the sample so the input is read exactly once."""
    if workers == "auto" and plan["workers"] > 1:
        first = next(items, None)
        if first is None:
            return
        start = perf_counter()
        result = fn(first)
        seconds = perf_counter() - start
        projected = seconds * max(0, size / length(first) - 1)
        plan["estimated_remaining_seconds"] = round(projected, 4)
        if projected < 0.55:
            plan.update(workers=1, max_pending=1, reason="sample indicates a short run")
        else:
            plan["reason"] = "sample indicates enough work for parallel processing"
        yield result
    yield from _ordered(fn, items, plan)


def _ordered(fn, items, plan):
    if plan["workers"] == 1:
        yield from map(fn, items)
        return
    # Executor.map on older Python versions eagerly materialises the iterable.
    pending = deque()
    pool = ProcessPoolExecutor(max_workers=plan["workers"],
                               mp_context=multiprocessing.get_context("spawn"),
                               initializer=runpy.run_path,
                               initargs=(str(Path(__file__).with_name("_bootstrap.py")),))
    try:
        for item in items:
            pending.append(pool.submit(fn, item))
            if len(pending) >= plan["max_pending"]:
                yield pending.popleft().result()
        while pending:
            yield pending.popleft().result()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _blocks(stream, spec, size, end):
    first = 2
    while stream.tell() < end:
        raw = stream.read(min(size, end - stream.tell()))
        if not raw:
            raise ValueError("The source changed during analysis.")
        if not raw.endswith(b"\n"):
            raw += stream.readline(min(MAX_LINE + 1, end - stream.tell()))
        if not raw.endswith(b"\n") and len(raw) >= size + MAX_LINE:
            raise ValueError("CSV row exceeds 64 KiB.")
        yield raw, first, spec
        first += raw.count(b"\n")


def _lines(raw):
    # Decode one physical line at a time. Keep the byte limit independent
    # of Unicode character width and exclude the optional newline.
    for line in BytesIO(raw):
        if len(line) > MAX_LINE and len(line.removesuffix(b"\n")) > MAX_LINE:
            raise ValueError("CSV row exceeds 64 KiB.")
        yield line.decode("utf-8")


def _partial(task):
    raw, first, (width, fields, grouping) = task
    groups = {}
    if b"\r" in raw:
        raw = raw.replace(b"\r\n", b"\n")
    if b"\0" in raw or b"\r" in raw:
        raise ValueError(f"Invalid or oversized CSV row in block starting at line {first}.")
    rows = 0
    try:
        reader = csv.reader(_lines(raw), strict=True)
        for row in reader:
            rows += 1
            if reader.line_num != rows or len(row) != width:
                raise ValueError("Use one complete record per line and match the header.")
            group = row[grouping].strip() if grouping is not None else None
            if group not in groups:
                if len(groups) >= 200 or (group is not None and
                                         (not group or len(group.encode()) > 256)):
                    raise ValueError("Use up to 200 nonempty group names of at most 256 bytes.")
                groups[group] = [[0, 0, None, None] for _ in fields]
            for (index, kind), stats in zip(fields, groups[group]):
                value = _number(row[index].strip(), kind)
                stats[0] += 1
                stats[1] += value
                if stats[2] is None or value < stats[2]:
                    stats[2] = value
                if stats[3] is None or value > stats[3]:
                    stats[3] = value
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"Check CSV near line {first+max(0, rows-1)} ({exc}).") from None
    return groups, rows, os.getpid(), _peak()


def _merge(total, partial):
    for group, columns in partial.items():
        if group not in total:
            if len(total) >= 200:
                raise ValueError("Choose a field with at most 200 groups.")
            total[group] = columns
        else:
            for target, incoming in zip(total[group], columns):
                target[0] += incoming[0]
                target[1] += incoming[1]
                target[2] = min(target[2], incoming[2])
                target[3] = max(target[3], incoming[3])


def _schema(stream, columns, group_by):
    if (type(columns) is not dict or not 1 <= len(columns) <= 8
            or any(type(k) is not str or not k or v not in ("money", "int", "uint")
                   for k, v in columns.items())):
        raise ValueError("Specify 1 to 8 named money, int or uint columns.")
    raw = stream.readline(MAX_LINE + 1)
    if not raw or len(raw) > MAX_LINE or b"\0" in raw:
        raise ValueError("Check the CSV header.")
    try:
        header = [s.strip() for s in next(csv.reader([raw.decode("utf-8-sig")], strict=True))]
    except (csv.Error, ValueError):
        raise ValueError("Use a UTF-8 CSV header.") from None
    if (not 1 <= len(header) <= 64 or len(header) != len(set(header)) or not all(header)
            or not columns.keys() <= set(header) or (group_by is not None and group_by not in header)):
        raise ValueError("Check field names. Use 1 to 64 unique CSV headers.")
    return (len(header), [(header.index(k), v) for k, v in columns.items()],
            header.index(group_by) if group_by is not None else None)


def _texts(texts):
    batch, size = [], 0
    for text in texts:
        _check(text, 8192)
        length = len(text.encode())
        if len(batch) == 64 or size + length > 32768:
            yield batch
            batch, size = [], 0
        batch.append(text)
        size += length
    if batch:
        yield batch


def _embed(batch):
    # Avoid repeated model work while preserving independent mutable results.
    unique = dict.fromkeys(batch)
    return {text: Knowledge.embed(text) for text in unique}, batch


class Engine:
    @staticmethod
    def summarize_csv(path, columns, *, group_by=None, workers="auto"):
        """Read one immutable UTF-8 CSV. Count every row, without importing or deduplicating."""
        start = perf_counter()
        path = Path(path)
        if not path.is_file():
            raise ValueError("Choose a local CSV file.")
        groups, peaks = {}, {}
        rows = blocks = 0
        with path.open("rb") as stream:
            original = os.fstat(stream.fileno())
            spec = _schema(stream, columns, group_by)
            plan = _plan(workers, original.st_size >= 4*MIB)
            items = _blocks(stream, spec, plan["block_bytes"], original.st_size)
            with closing(_adaptive(_partial, items, plan, workers, original.st_size,
                                   lambda block: len(block[0]))) as results:
                for partial, count, pid, peak in results:
                    _merge(groups, partial)
                    rows += count
                    blocks += 1
                    peaks[pid] = peak
            after = path.stat()
            if (not os.path.samestat(original, after) or original.st_size != after.st_size
                    or original.st_mtime_ns != after.st_mtime_ns):
                raise ValueError("The source changed during analysis. Retry with a stable file.")
        if not rows:
            raise ValueError("No data records found.")
        result = {name: _format(groups, i, kind == "money")
                  for i, (name, kind) in enumerate(columns.items())}
        peaks.pop(os.getpid(), None)
        elapsed = perf_counter() - start
        return dict(rows=rows, results=result, counting="all_rows", group_by=group_by,
                    plan=plan, blocks=blocks,
                    source_bytes=original.st_size, seconds=elapsed,
                    rows_per_second=round(rows / max(elapsed, .000001)),
                    parent_peak_bytes=_peak(), worker_peaks_bytes=list(peaks.values()))

    @staticmethod
    def embed_stream(texts, *, workers="auto"):
        """Yield vectors in order. Close the iterator if stopping early."""
        if isinstance(texts, (str, bytes, dict)):
            raise ValueError("Supply an iterable of texts.")
        large = isinstance(texts, (list, tuple)) and len(texts) >= 10000
        plan = _plan(workers, large)
        with closing(_adaptive(_embed, _texts(texts), plan, workers,
                               len(texts) if large else 0, len)) as results:
            for vectors, batch in results:
                for text in batch:
                    vector = vectors[text]
                    yield dict(vector, indices=vector["indices"].copy(), values=vector["values"].copy())
