"""Compare saved WAR files to saved published season tables. No database or network access."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from html.parser import HTMLParser
from pathlib import Path

from app.ingestion.mlb import reconciliation_scope
from app.ingestion.reference import (
    DEFENSIVE_COLUMNS,
    ERA,
    OPS,
    WIN_COLUMNS,
    component_totals,
    matching_games,
    parse_file,
    reconcile,
)

POSITIONS = ("c", "1b", "2b", "3b", "ss", "of")
DEFENSE = {
    "runs_outfield": (("of",), ("bis_runs_outfield",)),
    "runs_infield": (("2b", "ss"), ("bis_runs_infield",)),
    "runs_catcher": (("c",), ("bis_runs_catcher_er", "bis_runs_catcher_sb")),
    "runs_good_plays": (POSITIONS, ("bis_runs_good_plays",)),
}


class SeasonTable(HTMLParser):
    def __init__(self, table):
        super().__init__()
        self.table = table
        self.active = False
        self.row = None
        self.cell = self.player = None
        self.rows = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self.active = a.get("id") == self.table
        if not self.active:
            return
        if tag == "tr":
            self.row = None if "partial_table" in a.get("class", "").split() else {}
            self.player = None
        if tag in {"td", "th"} and self.row is not None:
            self.cell = a.get("data-stat")
            if self.cell:
                self.row[self.cell] = ""
            if self.cell in {"name_display", "player"}:
                self.player = a.get("data-append-csv")

    def handle_data(self, data):
        if self.active and self.row is not None and self.cell:
            self.row[self.cell] += data

    def handle_endtag(self, tag):
        if tag == "table":
            self.active = False
        if tag in {"td", "th"}:
            self.cell = None
        if tag == "tr" and self.active and self.row is not None and self.player:
            if self.player in self.rows:
                raise ValueError(f"Duplicate benchmark season row for {self.player}")
            self.rows[self.player] = self.row
            self.row = None

    def handle_comment(self, data):
        if f'id="{self.table}"' in data:
            nested = SeasonTable(self.table)
            nested.feed(data)
            self.rows.update(nested.rows)


def read_table(path, table):
    parser = SeasonTable(table)
    parser.feed(path.read_text(encoding="utf-8"))
    if not parser.rows:
        raise ValueError(f"Missing benchmark table {table} in {path}")
    return parser.rows


def number(value):
    if value.strip() in {"", "NULL"}:
        return None
    return Decimal(value.replace(",", "").replace("−", "-"))


def summed(values):
    return sum(values, Decimal(0)) if values and None not in values else None


def compare(players, benchmarks, withheld=None):
    counts = defaultdict(Counter)
    differences = []
    for player, published in benchmarks.items():
        stint_count, actual = players.get(player, (0, None))
        reason = (withheld or {}).get(player)
        cohort = "multi" if stint_count > 1 else "single" if stint_count else "no_csv"
        if published is None:
            status = "missing_benchmark"
        elif reason:
            status = reason
        elif actual is None:
            status = "missing_csv"
        elif actual == published:
            status = "match"
        else:
            status = "difference"
            differences.append(
                {"player": player, "csv_sum": str(actual), "published": str(published)}
            )
        counts[cohort][status] += 1
    return {
        "by_stint": dict(counts),
        "differences": differences,
        "csv_players_outside_benchmark": len(players.keys() - benchmarks.keys()),
    }


def infield_totals(path, season):
    # This component is still research-only. No infield values enter the production importer.
    stints = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["year_ID"] == str(season):
                stints[row["player_ID"]].append(number(row["runs_infield"]))
    totals = {}
    for player, values in stints.items():
        value = summed(values)
        totals[player] = (
            len(values),
            value.to_integral_value(rounding=ROUND_HALF_UP) if value is not None else None,
        )
    return totals


def validate(batting, pitching, season, directory, mlb_people=None):
    report = {}
    people = None
    if mlb_people is not None:
        people = {str(p["id"]): p for p in json.loads(mlb_people.read_text())["people"]}
    tables = {
        pos: read_table(
            directory / f"{season}-{pos}-fielding.html",
            "players_players_standard_fielding_fielding",
        )
        for pos in POSITIONS
    }
    # Saved position tables supply the eligible cohort for this offline comparison.
    # In production the positions come from MLB season fielding appearances.
    player_positions = defaultdict(set)
    for position, table in tables.items():
        for player in table:
            player_positions[player].add(position.upper())
    defense = defaultdict(dict)
    withheld = {"batting": {}, "pitching": {}}
    for group, prefix, path, metric in (
        ("batting", "b", batting, OPS),
        ("pitching", "p", pitching, ERA),
    ):
        parsed = parse_file(path.read_bytes(), season, metric)
        wins = defaultdict(dict)
        for mlb_id, stints in parsed.players.items():
            player = parsed.reference_ids[mlb_id]
            positions = player_positions[player]
            if people is not None:
                person = people.get(mlb_id)
                scope = (
                    reconciliation_scope(person, "hitting" if metric == OPS else "pitching", season)
                    if person
                    else None
                )
                if scope is None:
                    withheld[group][player] = "missing_mlb_scope"
                elif reconcile(stints, scope, season, metric).status in {
                    "scope_mismatch",
                    "unknown_team",
                }:
                    withheld[group][player] = "scope_mismatch"
                elif not matching_games(stints, scope, season):
                    withheld[group][player] = "component_games_mismatch"
                positions = set(scope.fielding_positions) if scope else set()
            totals = component_totals(stints, metric, positions)
            for key, column in WIN_COLUMNS.items():
                wins[column][player] = (len(stints), totals[key])
            if metric == OPS:
                for key, column in DEFENSIVE_COLUMNS.items():
                    defense[column][player] = (len(stints), totals[key])
        table = read_table(directory / f"{season}-value-{group}.html", f"players_value_{group}")
        for column in WIN_COLUMNS.values():
            players = wins[column]
            benchmarks = {p: number(row[f"{prefix}_{column.lower()}"]) for p, row in table.items()}
            report[f"{group}_{column}"] = compare(players, benchmarks, withheld[group])

    defense["runs_infield"] = infield_totals(batting, season)
    for column, (positions, fields) in DEFENSE.items():
        values = defaultdict(list)
        for pos in positions:
            for player, row in tables[pos].items():
                values[player].extend(number(row[f]) for f in fields)
        benchmarks = {p: summed(v) for p, v in values.items()}
        report[column] = compare(
            defense[column], benchmarks, withheld["batting"] if column != "runs_infield" else None
        )
        if column == "runs_infield":
            # The league 1B/3B tables omit the double-play component. Check the
            # cohort whose infield workload is fully covered by the SS/2B tables.
            middle_only = {
                p: v
                for p, v in benchmarks.items()
                if p not in tables["1b"] and p not in tables["3b"]
            }
            report["runs_infield_middle_only"] = compare(defense[column], middle_only)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batting", type=Path, required=True)
    parser.add_argument("--pitching", type=Path, required=True)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--benchmark-dir", type=Path, required=True)
    parser.add_argument(
        "--mlb-people",
        type=Path,
        help="Replay MLB workload and fielding eligibility using saved regular-season hitting, pitching and fielding splits.",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            validate(args.batting, args.pitching, args.season, args.benchmark_dir, args.mlb_people),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
