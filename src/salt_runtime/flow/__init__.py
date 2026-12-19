"""Local deterministic dependency waves backed by serial item checkpoints."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from graphlib import CycleError, TopologicalSorter
import json
import re
import sqlite3
import sys

from ..core.operations import identity, resolve
from ..core.serial import _execute_job
from ..errors import ExecutionError, InvalidWorkload, cli_error
from ..shield.validation import (MAX_ITEMS, OUTPUT_BYTES, integer, load_document,
                                 validate_job)


def _plan(doc):
    if (not isinstance(doc, dict) or set(doc) != {"version", "steps"}
            or type(doc["version"]) is not int or doc["version"] != 1
            or not isinstance(doc["steps"], dict) or not 1 <= len(doc["steps"]) <= 128):
        raise InvalidWorkload("expected Flow v1 with 1 to 128 named steps")
    steps = doc["steps"]
    graph = TopologicalSorter()
    for name, step in sorted(steps.items()):
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", name) or not isinstance(step, dict):
            raise InvalidWorkload("invalid step name or definition")
        resolve(step.get("operation"))
        if set(step) == {"operation", "items"}:
            validate_job(dict(version=1, **step))
            graph.add(name)
        elif set(step) == {"operation", "needs"}:
            needs = step["needs"]
            if (not isinstance(needs, list) or not needs or len(needs) > len(steps)
                    or any(not isinstance(n, str) or n not in steps for n in needs)
                    or len(set(needs)) != len(needs)):
                raise InvalidWorkload("invalid or unknown dependencies")
            graph.add(name, *needs)
        else:
            raise InvalidWorkload("each step requires operation and either items or needs")
    try:
        graph.prepare()
    except CycleError:
        raise InvalidWorkload("cyclic dependencies") from None
    waves, counts = [], {}
    while graph.is_active():
        wave = sorted(graph.get_ready())
        for name in wave:
            step = steps[name]
            counts[name] = (len(step["items"]) if "items" in step
                            else sum(counts[n] for n in step["needs"]))
            if sum(counts.values()) > MAX_ITEMS:
                raise InvalidWorkload("workflow exceeds aggregate item limit")
        waves.append(wave)
        graph.done(*wave)
    return waves


def run(path, database="flow.db", *, parallel=1, batch_size=1, _cancel=None, _progress=None):
    """Run or resume a workflow. Independent steps share a bounded thread pool."""
    integer("parallel", parallel, high=8)
    integer("batch_size", batch_size, high=MAX_ITEMS)
    doc = load_document(path)
    waves = _plan(doc)
    flow_id = identity(doc)
    results, reports = {}, {}
    remaining = OUTPUT_BYTES
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for wave in waves:
            if _cancel is not None and _cancel.is_set():
                raise ExecutionError("cancelled", "workflow stopped")
            jobs = {}
            for name in wave:
                step = doc["steps"][name]
                items = step.get("items")
                if items is None:
                    items = [item for parent in step["needs"] for item in results[parent]]
                operation = step["operation"]
                jobs[name] = validate_job(dict(version=1, operation=operation, items=items,
                                               flow_id=flow_id, step=name))
                size = resolve(operation).output_bytes
                remaining -= sum(size(item) for item in items)
                if remaining < 0:
                    raise InvalidWorkload("workflow exceeds aggregate output limit")
            if _progress:
                _progress(wave, reports)
            pending = {name: pool.submit(_execute_job, job, database, batch_size=batch_size,
                                         _cancel=_cancel)
                       for name, job in jobs.items()}
            for name, future in pending.items():
                report = future.result()
                if report["completed"] != len(jobs[name]["items"]):
                    raise ExecutionError("incomplete_step", "unexpected checkpoint count")
                results[name] = report["results"]
                reports[name] = {k: report[k] for k in
                                 ("execution_id", "completed", "newly_processed")}
    parents = {n for step in doc["steps"].values() for n in step.get("needs", [])}
    return dict(flow_id=flow_id, waves=waves, steps=reports,
                outputs={name: rows for name, rows in results.items() if name not in parents})


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("workflow")
    parser.add_argument("--db", default="flow.db")
    parser.add_argument("--parallel", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=1)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.workflow, args.db, parallel=args.parallel,
                             batch_size=args.batch_size), indent=2))
    except (ValueError, OSError, sqlite3.Error, ExecutionError) as error:
        print(cli_error(error), file=sys.stderr)
        raise SystemExit(1) from None
