"""Replay the production OPS+/ERA+ calculation against saved MLB totals and B-R season tables."""

import argparse
import json
from collections import Counter
from pathlib import Path

from app.ingestion.mlb import reconciliation_scope
from app.ingestion.reference import ERA, OPS, parse_file, reconcile
from scripts.validate_reference_components import read_table


def validate(season, batting, pitching, mlb_people, directory):
    people = {str(p["id"]): p for p in json.loads(mlb_people.read_text())["people"]}
    report = {}
    for metric, path, side, group, rate, workload in (
        (OPS, batting, "batting", "hitting", "b_onbase_plus_slugging_plus", "b_pa"),
        (ERA, pitching, "pitching", "pitching", "p_earned_run_avg_plus", "p_ip"),
    ):
        source = parse_file(path.read_bytes(), season, metric)
        table = read_table(directory / f"{season}-{side}.html", f"players_standard_{side}")
        counts, differences = Counter(), []
        seen = set()
        for mlb_id, rows in source.players.items():
            opportunities = sum(r.opportunities for r in rows)
            if not opportunities:
                continue
            reference_id = source.reference_ids[mlb_id]
            seen.add(reference_id)
            benchmark = table.get(reference_id)
            if benchmark is None or mlb_id not in people:
                counts["missing_benchmark_or_mlb"] += 1
                continue
            scope = reconciliation_scope(people[mlb_id], group, season)
            if scope is None:
                counts["missing_scope"] += 1
                continue
            result = reconcile(rows, scope, season, metric)
            displayed = int(benchmark[rate]) if benchmark[rate] else None
            published_workload = benchmark[workload]
            if metric == ERA:
                innings, _, outs = published_workload.partition(".")
                published_workload = 3 * int(innings) + int(outs or 0)
            if (
                int(published_workload) != opportunities
                or result.status not in {"ready", "undefined"}
                or result.value != displayed
            ):
                counts["difference"] += 1
                differences.append(
                    {
                        "id": mlb_id,
                        "status": result.status,
                        "csv": result.value,
                        "published": displayed,
                    }
                )
            else:
                counts["match" if displayed is not None else "both_undefined"] += 1
        outside = [p for p, r in table.items() if p not in seen and float(r[workload]) > 0]
        report[metric.key] = {
            "counts": dict(counts),
            "differences": differences,
            "benchmark_only": outside,
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", required=True, type=int)
    for name in ("batting", "pitching", "mlb-people", "benchmark-dir"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    report = validate(args.season, args.batting, args.pitching, args.mlb_people, args.benchmark_dir)
    print(json.dumps(report, indent=2))
    return int(
        any(
            r["benchmark_only"] or any(k not in {"match", "both_undefined"} for k in r["counts"])
            for r in report.values()
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
