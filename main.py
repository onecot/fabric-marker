"""Local offline CLI for the 2D nesting research project."""

import argparse
import json
import math
import sys
from contextlib import nullcontext
from pathlib import Path
from time import monotonic

from nesting.model import export, parse_instance, read_json, write_json
from nesting.solvers import LOGGED_SOLVERS, SOLVERS, SOLVER_PARAMETERS, WORKER_SOLVERS
from nesting.workers import resolve_workers


def seconds(value):
    n = float(value)
    if not 0 < n <= 120:
        raise argparse.ArgumentTypeError("expected a time budget in (0, 120] seconds")
    return n


def positive_int(value):
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def worker_count(value):
    return "auto" if value == "auto" else positive_int(value)


def rotations(values):
    angles = {}
    for value in values:
        name, sep, angle = value.rpartition("=")
        if not name or not sep:
            raise ValueError("use --rotate PIECE_ID=DEGREES")
        angle = float(angle)
        if not math.isfinite(angle) or name in angles:
            raise ValueError(f"non-finite or duplicate angle for {name}")
        angles[name] = angle
    return angles


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    solve = commands.add_parser("solve", help="pack an input and export placements")
    check = commands.add_parser("check", help="validate serialized placements")
    render = commands.add_parser("render", help="draw serialized placements as SVG")
    bench = commands.add_parser("bench", help="run a fixed split with isolated solver processes")
    monitor = commands.add_parser("monitor", help="read-only terminal dashboard or offline demo")
    monitor.add_argument("source", choices=("demo", "local", "azure"))
    monitor.add_argument("target", nargs="?", metavar="RUN_OR_BATCH")
    monitor.add_argument("--suite", choices=("classic", "v4", "pilot", "v5", "v51-train"), help="solver group for monitor demo")
    monitor.add_argument("--panels", help="ordered list of pipeline,summary,solvers,results,workers,cases,events")
    monitor.add_argument("--once", action="store_true", help="print one plain snapshot")
    monitor.add_argument("--interval", type=float, metavar="SECONDS", help="terminal refresh interval")
    merge = commands.add_parser("merge", help="combine completed benchmark shards in split order")
    merge.add_argument("runs", type=Path, nargs="+", metavar="RUN")
    merge.add_argument("-o", "--output", type=Path, required=True, help="new run directory")
    merge.add_argument("--compare", type=Path, metavar="PREVIOUS_RUN")
    report = commands.add_parser("report", help="build an offline HTML report from saved runs")
    report.add_argument("run", type=Path)
    report.add_argument("-o", "--output", type=Path, required=True)
    report.add_argument("--compare", type=Path, metavar="REFERENCE")
    report.add_argument("--remeasure-checker", action="store_true",
                        help="time validation of saved placements for runs missing checker timings")
    report.add_argument("--case", action="append", default=[], metavar="ID")
    report.add_argument("--recreated-placements", type=Path, metavar="DIR")
    report.add_argument("--recreated-reference-placements", type=Path, metavar="DIR")
    for parser in (solve, check, render):
        parser.add_argument("input", type=Path)
    for parser in (solve, render):
        parser.add_argument("-o", "--output", required=True, type=Path)
    for parser in (check, render):
        parser.add_argument("solution", type=Path)
    for parser in (solve, bench):
        parser.add_argument("--solver", choices=SOLVERS, default="shelf")
        parser.add_argument("--no-progress", action="store_true", help="silence live terminal progress on stderr")
        parser.add_argument("--rotate", action="append", metavar="PIECE_ID=DEGREES", default=[])
        parser.add_argument("--num-workers", type=worker_count, metavar="auto|N",
                            help="workers per case (V4 defaults to 2, Sparrow to 1, auto shares CPUs)")
        parser.add_argument("--seed", type=int, default=0)
    solve.add_argument("--solver-log", type=Path, help="write V3, V4 or native Sparrow stage and attempt diagnostics")
    solve.add_argument("--budget", type=seconds, default=108)
    bench.add_argument("--timeout", type=seconds, default=120)
    bench.add_argument("--split", choices=("smoke", "sparrow-pilot", "dev", "hard", "dev-hard", "train"), default="smoke")
    bench.add_argument("--jobs", type=positive_int, default=1)
    bench.add_argument("--shard", metavar="I/N", help="1-based part of the split, for example 1/4")
    bench.add_argument("--batch-id", help="identifier shared by shards of one distributed experiment")
    bench.add_argument("--runs-dir", type=Path, default=Path("runs"))
    bench.add_argument("--compare", type=Path, metavar="PREVIOUS_RUN")
    bench.add_argument("--resume", type=Path, metavar="RUN", help="continue a checkpointed benchmark")
    # Keep explicit benchmark settings distinguishable from omitted defaults on resume.
    defaults = {name: bench.get_default(name) for name in
                ("solver", "rotate", "seed", "num_workers", "timeout", "split", "jobs", "runs_dir",
                 "compare", "shard", "batch_id")}
    bench.set_defaults(**dict.fromkeys(defaults))
    args = cli.parse_args(argv)
    try:
        if args.command == "monitor":
            from experiments.monitor.terminal import watch

            return watch(args)
        if args.command == "merge":
            from experiments.merge import merge_runs

            return int(merge_runs(args.runs, args.output, args.compare))
        if args.command == "bench":
            if args.resume is not None:
                overrides = [f"--{name.replace('_', '-')}" for name in defaults if getattr(args, name) is not None]
                if overrides:
                    raise ValueError(f"--resume uses the saved run settings. Remove {' '.join(overrides)}.")
                from experiments.bench import resume_benchmark

                return int(resume_benchmark(args.resume, not args.no_progress))
            for name, value in defaults.items():
                if getattr(args, name) is None:
                    setattr(args, name, value)
        if args.command in ("bench", "solve") and args.num_workers is not None and args.solver not in WORKER_SOLVERS:
            raise ValueError("--num-workers requires a V4 or native Sparrow solver")
        if args.command == "report":
            from experiments.report import build_report

            build_report(
                args.run, args.output, args.compare, args.case, args.recreated_placements,
                args.recreated_reference_placements, remeasure_checker=args.remeasure_checker,
            )
            print(f"Report: {args.output}")
            return 0
        if args.command == "bench":
            from experiments.bench import benchmark

            failed = benchmark(
                args.split,
                args.solver,
                args.seed,
                rotations(args.rotate),
                args.timeout,
                args.compare,
                args.runs_dir,
                args.jobs,
                args.num_workers,
                show_progress=not args.no_progress,
                shard=args.shard,
                batch_id=args.batch_id,
            )
            return int(failed)
        instance = parse_instance(read_json(args.input))
        if args.command == "solve":
            angles = rotations(args.rotate)
            unknown = angles.keys() - instance.pieces.keys()
            if unknown:
                raise ValueError(f"unknown piece IDs for rotation: {sorted(unknown)}")
            options = {}
            capacity = None
            if args.num_workers is not None:
                options["num_workers"], capacity = resolve_workers(args.num_workers)
            if args.solver_log:
                if args.solver not in LOGGED_SOLVERS:
                    raise ValueError("--solver-log requires V4, py-strip-v3 or a native Sparrow solver")
                options["diagnostic"] = {}
            monitor = nullcontext(None)
            if not args.no_progress:
                from nesting.progress import CaseProgress

                monitor = CaseProgress(args.input.stem, args.budget)
            with monitor as progress:
                if progress:
                    info = f"{args.solver} seed={args.seed} budget={args.budget:g}s"
                    if args.solver in WORKER_SOLVERS:
                        info += f" workers={options.get('num_workers', SOLVER_PARAMETERS[args.solver]['num_workers'])}"
                    if args.solver in LOGGED_SOLVERS or args.solver == "sparrow-v2":
                        options["progress"] = progress
                    progress.update(info)
                poses = SOLVERS[args.solver](
                    instance, seed=args.seed, deadline=monotonic() + args.budget, angles=angles, **options
                )
                write_json(args.output, export(instance, poses))
                if progress:
                    progress.update("exported", len({p.set_id for p in poses}))
            if args.solver_log:
                if capacity is not None:
                    options["diagnostic"].update(num_workers_requested="auto", available_cpus=capacity)
                write_json(args.solver_log, options["diagnostic"])
            return 0
        from nesting.checker import validate

        try:
            output = read_json(args.solution)
        except (UnicodeError, json.JSONDecodeError) as exc:
            report = validate(instance, None)
            report["errors"][0]["message"] = f"malformed solution JSON: {exc}"
            output = {}
        else:
            report = validate(instance, output)
        if args.command == "render":
            from nesting.render import render as draw

            draw(instance, output, report, args.output)
        print(json.dumps(report, ensure_ascii=False))
        return int(not report["valid"])
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
