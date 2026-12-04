"""Compare saved WAR files to saved published season tables. No database or network access."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal
from html.parser import HTMLParser
from pathlib import Path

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


def compare(players, column, benchmarks, precision, *, pitching=False):
    counts = defaultdict(Counter)
    differences = []
    for player, published in benchmarks.items():
        stints = players.get(player, [])
        cohort = "multi" if len(stints) > 1 else "single" if stints else "no_csv"
        active = [r for r in stints if int(r["G"])] if pitching else stints
        if not pitching and column in {"WAR", "WAA"}:
            # Pitcher-only rows can have fielding innings but no position-player value.
            active = [
                r
                for r in active
                if not (
                    r["pitcher"] == "Y" and r["G"] == r["PA"] == "0" and number(r[column]) is None
                )
            ]
        values = [number(r[column]) for r in active]
        if pitching and column == "WAA":
            # Empirically matches the published 2025 WAA column at display precision.
            values = [
                v.quantize(Decimal(".01"), rounding=ROUND_HALF_UP) if v is not None else None
                for v in values
            ]
        actual = summed(values)
        if published is None or actual is None:
            status = "missing_benchmark" if published is None else "missing_csv"
        elif actual.quantize(Decimal(precision), rounding=ROUND_HALF_UP) == published:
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


def read_players(path, season):
    result = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if row["year_ID"] == str(season):
                result[row["player_ID"]].append(row)
    return result


def validate(batting, pitching, season, directory):
    report = {}
    batters = read_players(batting, season)
    for group, prefix, players in (
        ("batting", "b", batters),
        ("pitching", "p", read_players(pitching, season)),
    ):
        table = read_table(directory / f"{season}-value-{group}.html", f"players_value_{group}")
        for column in ("WAA", "WAR"):
            benchmarks = {p: number(row[f"{prefix}_{column.lower()}"]) for p, row in table.items()}
            report[f"{group}_{column}"] = compare(
                players, column, benchmarks, "0.1", pitching=group == "pitching"
            )

    tables = {
        pos: read_table(
            directory / f"{season}-{pos}-fielding.html",
            "players_players_standard_fielding_fielding",
        )
        for pos in POSITIONS
    }
    for column, (positions, fields) in DEFENSE.items():
        values = defaultdict(list)
        for pos in positions:
            for player, row in tables[pos].items():
                values[player].extend(number(row[f]) for f in fields)
        benchmarks = {p: summed(v) for p, v in values.items()}
        report[column] = compare(batters, column, benchmarks, "1")
        if column == "runs_infield":
            # The league 1B/3B tables omit the double-play component. Check the
            # cohort whose infield workload is fully covered by the SS/2B tables.
            middle_only = {
                p: v
                for p, v in benchmarks.items()
                if p not in tables["1b"] and p not in tables["3b"]
            }
            report["runs_infield_middle_only"] = compare(batters, column, middle_only, "1")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batting", type=Path, required=True)
    parser.add_argument("--pitching", type=Path, required=True)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--benchmark-dir", type=Path, required=True)
    args = parser.parse_args()
    print(
        json.dumps(validate(args.batting, args.pitching, args.season, args.benchmark_dir), indent=2)
    )


if __name__ == "__main__":
    main()
