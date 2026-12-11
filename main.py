"""Local offline CLI for the 2D nesting research project."""

import argparse
import json
import math
import sys
from pathlib import Path
from time import monotonic

from nesting.model import export, parse_instance, read_json, write_json
from nesting.solvers import SOLVERS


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
        parser.add_argument("--rotate", action="append", metavar="PIECE_ID=DEGREES", default=[])
        parser.add_argument("--seed", type=int, default=0)
    solve.add_argument("--solver-log", type=Path, help="write Sparrow target and attempt diagnostics")
    solve.add_argument("--budget", type=seconds, default=108)
    bench.add_argument("--timeout", type=seconds, default=120)
    bench.add_argument("--split", choices=("smoke", "sparrow-pilot", "dev", "train"), default="smoke")
    bench.add_argument("--jobs", type=positive_int, default=1)
    bench.add_argument("--runs-dir", type=Path, default=Path("runs"))
    bench.add_argument("--compare", type=Path, metavar="PREVIOUS_RUN")
    args = cli.parse_args(argv)
    try:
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
            )
            return int(failed)
        instance = parse_instance(read_json(args.input))
        if args.command == "solve":
            angles = rotations(args.rotate)
            unknown = angles.keys() - instance.pieces.keys()
            if unknown:
                raise ValueError(f"unknown piece IDs for rotation: {sorted(unknown)}")
            options = {}
            if args.solver_log:
                if args.solver not in ("sparrow", "sparrow-auto"):
                    raise ValueError("--solver-log requires --solver sparrow or sparrow-auto")
                options["diagnostic"] = {}
            poses = SOLVERS[args.solver](
                instance, seed=args.seed, deadline=monotonic() + args.budget, angles=angles, **options
            )
            write_json(args.output, export(instance, poses))
            if args.solver_log:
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
