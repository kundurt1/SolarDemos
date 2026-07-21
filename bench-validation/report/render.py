"""Turn a run record into a report: markdown, plots, and a validated JSON payload.

``python -m report.render --run out/runs/<id> --out reports/`` reads the run's
``run.json``, attaches a schema version and a content-hash signature (see
``report.schema``), and writes ``reports/<id>.json``, ``reports/<id>.md``, and
one PNG per recorded series.

``python -m report.render --verify reports/<id>.json`` re-validates a committed
report and recomputes its content hash, so a reviewer can check "has this been
touched since it was generated" without trusting a claim.

This module never computes a verdict. It displays the one ``harness.runner``
already computed and hashed into ``run.json``. See that module's docstring for
why that separation is load-bearing -- a renderer that could disagree with the
run it renders would turn one fact into two opinions.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

from report.schema import SCHEMA_VERSION, SchemaError, content_hash, validate

_VERDICT_MARK = {"pass": "PASS", "fail": "FAIL", "error": "ERROR"}


def format_duration(tb: dict[str, Any]) -> str:
    """Render a time basis the way invariant #... requires: never a bare '24 hours'.

    A time-compressed run states its wall-clock time and compression ratio
    alongside the device-time duration, e.g.
    ``24 h 0 m (simulated; 47.2 s wall clock, 1832x)``.
    """
    base = _hms(tb["observed_duration_s"])
    if tb["mode"] != "compressed":
        return base
    ratio = f"{tb['compression_ratio']:.0f}x"
    return f"{base} (simulated; {tb['wall_clock_duration_s']:.1f} s wall clock, {ratio})"


def _hms(total_s: float) -> str:
    h = int(total_s // 3600)
    m = int((total_s % 3600) // 60)
    s = total_s % 60
    if h:
        return f"{h} h {m} m"
    if m:
        return f"{m} m {s:.0f} s"
    return f"{s:.1f} s"


def _axis_labels(series_name: str) -> tuple[str, str]:
    """Most series are a value over device time; a few are swept over something
    else and say so in their name (``drop_vs_attenuation``)."""
    if "_vs_" in series_name:
        y_part, x_part = series_name.split("_vs_", 1)
        return x_part.replace("_", " "), y_part.replace("_", " ")
    return "t (s)", series_name.replace("_", " ")


def _slug(name: str) -> str:
    return name.replace("_", "-")


def render_plots(report: dict[str, Any], out_dir: Path, run_id: str) -> list[Path]:
    """One PNG per recorded series. Skipped for series with no samples."""
    paths: list[Path] = []
    for i, s in enumerate(report["series"]):
        if not s["values"]:
            continue
        x_label, y_label = _axis_labels(s["name"])
        fig, ax = plt.subplots(figsize=(6, 3.5))
        ax.plot(s["t_s"], s["values"], linewidth=1.2)
        ax.set_xlabel(x_label)
        ax.set_ylabel(f"{y_label} ({s['unit']})" if s["unit"] else y_label)
        ax.set_title(s["name"])
        ax.grid(True, alpha=0.3)
        fig.tight_layout()
        path = out_dir / f"{run_id}-{i:02d}-{_slug(s['name'])}.png"
        fig.savefig(path, dpi=110)
        plt.close(fig)
        paths.append(path)
    return paths


def _format_observed(value: float | int | bool | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool) or isinstance(value, int):
        return str(value)
    return f"{value:.4g}"


def _render_criteria_table(criteria: list[dict[str, Any]], results: list[dict[str, Any]]) -> str:
    by_id = {r["criterion_id"]: r for r in results}
    lines = [
        "| ID | Criterion | Evaluated as | Observed | Verdict |",
        "|----|-----------|--------------|----------|---------|",
    ]
    for c in criteria:
        r = by_id[c["id"]]
        unit = f" {c['unit']}" if c["unit"] else ""
        expr = f"{c['metric']} {c['op']} {c['threshold']}{unit}"
        observed = _format_observed(r["observed"])
        if observed != "—":
            observed = f"{observed}{unit}"
        lines.append(
            f"| {c['id']} | {c['statement']} | `{expr}` | {observed} | "
            f"{_VERDICT_MARK[r['verdict']]} |"
        )
    return "\n".join(lines)


def _render_flat_table(title: str, d: dict[str, Any]) -> str:
    if not d:
        return ""
    lines = [f"### {title}", "", "| field | value |", "|-------|-------|"]
    for k, v in d.items():
        if isinstance(v, list):
            v_str = f"{len(v)} item(s)" if v else "—"
        elif isinstance(v, dict):
            v_str = ", ".join(f"{kk}={vv}" for kk, vv in v.items()) or "—"
        else:
            v_str = str(v)
        lines.append(f"| {k} | {v_str} |")
    return "\n".join(lines)


def render_markdown(report: dict[str, Any], plot_paths: list[Path]) -> str:
    proc = report["procedure"]
    tb = report["time_basis"]
    lines = [
        f"# {proc['id']} v{proc['version']} — {proc['title']}",
        "",
        f"**Verdict: {report['verdict'].upper()}**",
        "",
    ]
    if tb["mode"] == "compressed":
        lines += [
            "> ⚠️ **Time-compressed run.** `evidence_class: engineering` — "
            "not qualification evidence. See the duration line below for the real "
            "wall-clock time this run actually took.",
            "",
        ]
    lines += [
        f"- Procedure doc: [`{proc['doc_path']}`](../{proc['doc_path']})",
        f"- Duration: {format_duration(tb)}",
        f"- Generated: {report['generated_at']}",
        f"- Run ID: `{report['run_id']}`",
        "",
        "## Provenance",
        "",
        "| field | value |",
        "|-------|-------|",
    ]
    prov = report["provenance"]
    for k in (
        "harness_git_sha",
        "harness_tree_clean",
        "firmware_sha",
        "firmware_version",
        "firmware_kind",
        "python_version",
        "platform",
        "host",
    ):
        lines.append(f"| {k} | `{prov[k]}` |")

    if report["sim"]:
        sim = report["sim"]
        lines += ["", "## Simulation", "", "| field | value |", "|-------|-------|"]
        for k in ("profile", "profile_sha", "seed"):
            lines.append(f"| {k} | `{sim[k]}` |")

    lines += ["", "## Criteria", "", _render_criteria_table(report["criteria"], report["results"])]

    link = report["counters"].get("link")
    if link:
        lines += ["", _render_flat_table("Link counters (raw)", link)]
    uptime = report["counters"].get("uptime")
    if uptime:
        lines += ["", _render_flat_table("Uptime counters (raw)", uptime)]
    if report["extra"]:
        lines += ["", _render_flat_table("Procedure-specific observations", report["extra"])]

    if report["events"]:
        lines += ["", "## Events", "", "| t (s) | kind | detail |", "|-------|------|--------|"]
        for e in report["events"]:
            lines.append(f"| {e['t_s']:.2f} | {e['kind']} | {e['detail']} |")

    if plot_paths:
        lines += ["", "## Plots", ""]
        for p in plot_paths:
            lines.append(f"![{p.stem}]({p.name})")

    sig = report["signature"]
    lines += [
        "",
        "---",
        "",
        f"Schema version `{report['schema_version']}`. Content hash `{sig['content_hash']}` — "
        "a tamper-evident hash, not a cryptographic signature (see the README). Verify with "
        "`python -m report.render --verify <this report's .json>`.",
        "",
    ]
    return "\n".join(lines) + "\n"


def build_report(run: dict[str, Any]) -> dict[str, Any]:
    """Attach a schema version and a content-hash signature to a run record."""
    payload = {"schema_version": SCHEMA_VERSION, **run}
    payload["signature"] = {"algorithm": "sha256", "content_hash": content_hash(payload)}
    return payload


def render(run_dir: Path, out_dir: Path) -> Path:
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    payload = build_report(run)
    validate(payload)  # raises SchemaError -- refuse to write a report that isn't one

    out_dir.mkdir(parents=True, exist_ok=True)
    run_id = payload["run_id"]

    json_path = out_dir / f"{run_id}.json"
    json_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    plot_paths = render_plots(payload, out_dir, run_id)
    md_path = out_dir / f"{run_id}.md"
    md_path.write_text(render_markdown(payload, plot_paths), encoding="utf-8")
    return md_path


def verify(report_path: Path) -> bool:
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    try:
        validate(payload)
    except SchemaError as e:
        print(f"INVALID: {report_path}: {e}", file=sys.stderr)
        return False

    stored = payload.get("signature", {}).get("content_hash")
    recomputed = content_hash(payload)
    if stored != recomputed:
        print(
            f"TAMPERED: {report_path}: stored hash {stored} != recomputed {recomputed}",
            file=sys.stderr,
        )
        return False
    print(f"OK: {payload.get('run_id')}: content hash verified ({recomputed})")
    return True


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python -m report.render",
        description="Render a run record into a signed report, or verify one already committed.",
    )
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", help="path to a run directory, e.g. out/runs/<id>")
    group.add_argument("--verify", help="path to a committed report JSON file")
    p.add_argument("--out", default="reports", help="output directory for --run")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.verify:
        return 0 if verify(Path(args.verify)) else 1

    try:
        md_path = render(Path(args.run), Path(args.out))
    except SchemaError as e:
        print(f"refusing to write an invalid report: {e}", file=sys.stderr)
        return 2
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
