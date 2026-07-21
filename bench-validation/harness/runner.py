"""Execute a procedure against a device and write a run record.

The runner computes the verdict. Not the renderer -- that separation is
deliberate and load-bearing. The thing that judges a run is the thing that
watched it, and its judgement is hashed into run.json before anything is
rendered. A renderer that could recompute a verdict could disagree with one, and
then the report and the run would be two opinions rather than a record and a
view of it.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from enum import StrEnum
from pathlib import Path
from typing import Any

from harness.capabilities import CapabilityError, Device
from harness.clock import Clock, RealClock, VirtualClock, WallClockStopwatch
from harness.counters import UptimeCounters
from harness.criteria import CriterionResult, MetricValue, Verdict, overall_verdict
from harness.procedures import all_procedures, get
from harness.procedures.base import Procedure
from harness.provenance import collect, utc_now, utc_stamp
from harness.run_record import ProcedureRun, RunContext
from harness.sim.profiles import available, load_profile, profile_sha
from harness.sim_device import SimDevice

DEFAULT_OUT = Path("out/runs")


def build_device(args: argparse.Namespace, clock: Clock) -> Device:
    if args.device == "sim":
        return SimDevice(load_profile(args.sim_profile), clock, seed=args.seed)

    from harness.serial_device import SerialDevice

    if not args.port:
        raise SystemExit("--device serial requires --port")
    return SerialDevice(args.port, clock)


def preflight(proc: type[Procedure], device: Device) -> None:
    """Refuse impossible runs before they start, not halfway through.

    A serial-attached board has no programmable attenuator. Discovering that 20
    minutes into a TP-003 sweep, via an exception from a stub, is the failure
    mode capability protocols exist to prevent.
    """
    missing = [cap.__name__ for cap in proc.requires if not isinstance(device, cap)]
    if missing:
        provided = sorted(
            c.__name__
            for c in type(device).__mro__
            if c.__name__.endswith(("Link", "Control", "Sense", "Store"))
        )
        raise CapabilityError(
            f"{proc.id} requires {', '.join(missing)}; "
            f"{type(device).__name__} does not provide "
            f"{'them' if len(missing) > 1 else 'it'}.\n"
            f"  {type(device).__name__} provides: {', '.join(provided) or 'nothing relevant'}\n"
            f"Real hardware needs the corresponding bench instrument wired in and driven "
            f"by a device class that advertises the capability."
        )


def build_clock(args: argparse.Namespace, proc: type[Procedure]) -> Clock:
    if not args.fast:
        return RealClock()

    if args.device != "sim":
        # You cannot make a real 24h soak take a minute. Pretending otherwise is
        # precisely the lie this repo exists to refuse.
        raise SystemExit(
            "--fast time-compresses a virtual clock; it cannot compress real hardware.\n"
            "Against a real device there is no shortcut: 24 hours takes 24 hours."
        )
    if not proc.supports_fast:
        raise SystemExit(f"{proc.id} does not support --fast")
    return VirtualClock()


def run(args: argparse.Namespace) -> Path:
    proc_cls = get(args.procedure)
    proc = proc_cls()

    clock = build_clock(args, proc_cls)
    stopwatch = WallClockStopwatch()
    device = build_device(args, clock)
    preflight(proc_cls, device)

    device.open()
    try:
        ctx = RunContext(
            device=device,
            clock=clock,
            duration_s=args.duration,
            fast=args.fast,
            seed=args.seed,
            stopwatch=stopwatch,
        )
        ctx.start()
        procedure_run = proc.execute(ctx)
    finally:
        device.close()

    metrics = proc.derive_metrics(procedure_run)
    results = [c.evaluate(metrics) for c in proc_cls.criteria]
    verdict = overall_verdict(results)

    run_id = f"{proc_cls.id}-{utc_stamp()}-{args.seed:04x}"
    record = build_record(args, proc_cls, procedure_run, metrics, results, verdict, device, run_id)

    out_dir = Path(args.out) / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "run.json").write_text(
        json.dumps(record, indent=2, sort_keys=True, default=_json_default) + "\n",
        encoding="utf-8",
    )
    return out_dir


def build_record(
    args: argparse.Namespace,
    proc_cls: type[Procedure],
    procedure_run: ProcedureRun,
    metrics: dict[str, MetricValue],
    results: list[CriterionResult],
    verdict: Verdict,
    device: Device,
    run_id: str,
) -> dict[str, Any]:
    prov = collect()
    info = device.info()
    tb = procedure_run.time_basis

    sim: dict[str, Any] | None = None
    if args.device == "sim":
        sim = {
            "profile": args.sim_profile,
            "profile_sha": profile_sha(args.sim_profile),
            "seed": args.seed,
        }

    return {
        "run_id": run_id,
        "generated_at": utc_now().isoformat(),
        "procedure": {
            "id": proc_cls.id,
            "version": proc_cls.version,
            "title": proc_cls.title,
            "doc_path": proc_cls.doc_path,
            # The bar this run was judged against, recorded with the run. The
            # failing and passing TP-006 reports carry the same digest, and that
            # is checkable rather than asserted.
            "criteria_digest": proc_cls.criteria_digest(),
        },
        "criteria": [c.to_canonical() for c in proc_cls.criteria],
        "verdict": verdict,
        "results": [asdict(r) for r in results],
        "metrics": metrics,
        "counters": {
            "link": asdict(procedure_run.link) if procedure_run.link else None,
            "uptime": _uptime_dict(procedure_run.uptime),
        },
        "time_basis": {
            "mode": tb.mode,
            "nominal_duration_s": tb.nominal_duration_s,
            "observed_duration_s": tb.observed_duration_s,
            "wall_clock_duration_s": tb.wall_clock_duration_s,
            "compression_ratio": tb.compression_ratio,
            "evidence_class": tb.evidence_class,
            "duration_shortfall_s": tb.duration_shortfall_s,
        },
        "provenance": {
            "harness_git_sha": prov.git_sha,
            "harness_tree_clean": prov.tree_clean,
            "firmware_sha": info.firmware_sha,
            "firmware_version": info.firmware_version,
            "firmware_kind": info.kind,
            "python_version": prov.python_version,
            "platform": prov.platform,
            "host": prov.host,
        },
        "device": {
            "kind": info.kind,
            "model": info.model,
            "firmware_version": info.firmware_version,
            "hardware_serial": info.hardware_serial,
        },
        "sim": sim,
        "series": [asdict(s) for s in procedure_run.series],
        "events": [asdict(e) for e in procedure_run.events],
        "extra": procedure_run.extra,
    }


def _uptime_dict(u: UptimeCounters | None) -> dict[str, Any] | None:
    if u is None:
        return None
    return {
        "window_s": u.window_s,
        "down_s": u.down_s,
        "up_s": u.up_s,
        "uptime_pct": u.uptime_pct,
        "planned_resets": u.planned_resets,
        "unplanned_resets": u.unplanned_resets,
        "total_resets": u.total_resets,
        "planned_resets_excluded": u.planned_resets_excluded,
        "exclusion_rationale": u.exclusion_rationale,
        "resets": [asdict(r) for r in u.resets],
    }


def _json_default(o: object) -> str:
    """Serialise StrEnums (reset reasons, radio states) by value."""
    if isinstance(o, StrEnum):
        return o.value
    raise TypeError(f"cannot serialise {type(o).__name__}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m harness.runner",
        description="Execute a bench validation procedure against a device.",
    )
    known = ", ".join(x.id for x in all_procedures())
    p.add_argument("--procedure", required=True, help=f"one of: {known}")
    p.add_argument("--device", choices=["sim", "serial"], default="sim")
    p.add_argument("--port", help="serial port, for --device serial")
    p.add_argument("--duration", type=float, required=True, help="seconds of device time")
    p.add_argument(
        "--fast",
        action="store_true",
        help="time-compress against a virtual clock (simulated devices only)",
    )
    p.add_argument("--sim-profile", default="nominal", help=f"one of: {', '.join(available())}")
    p.add_argument("--seed", type=lambda s: int(s, 0), default=0)
    p.add_argument("--out", default=str(DEFAULT_OUT))
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        out_dir = run(args)
    except CapabilityError as e:
        print(f"preflight failed: {e}", file=sys.stderr)
        return 2
    except KeyError as e:
        print(str(e).strip("'\""), file=sys.stderr)
        return 2

    record = json.loads((out_dir / "run.json").read_text(encoding="utf-8"))
    verdict = record["verdict"]
    print(f"{record['procedure']['id']} v{record['procedure']['version']}: {verdict.upper()}")
    for r in record["results"]:
        mark = {"pass": "PASS", "fail": "FAIL", "error": "ERR "}[r["verdict"]]
        print(f"  [{mark}] {r['criterion_id']}: {r['detail']}")
    tb = record["time_basis"]
    if tb["mode"] == "compressed":
        print(
            f"\n  time-compressed: {tb['observed_duration_s']:.0f} s of device time in "
            f"{tb['wall_clock_duration_s']:.1f} s wall clock ({tb['compression_ratio']:.0f}x)"
        )
        print(f"  evidence class: {tb['evidence_class']} — not qualification evidence")
    print(f"\nrun record: {out_dir / 'run.json'}")
    return 0 if verdict == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
