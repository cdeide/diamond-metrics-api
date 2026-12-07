"""Offline parsing and reconciliation of a dated Baseball-Reference WAR archive."""

import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from zipfile import ZipFile

from app.ingestion.contracts import SeasonScope


@dataclass(frozen=True)
class Metric:
    key: str
    member: str
    opportunities: str
    rate: str
    expected: tuple[str, ...]


OPS = Metric("ops_plus", "war_daily_bat.txt", "PA", "OPS_plus", ("TOB_lg", "TB_lg"))
ERA = Metric("era_plus", "war_daily_pitch.txt", "IPouts", "ERA_plus", ("ER_lg",))

WIN_COLUMNS = {"waa": "WAA", "bwar": "WAR"}
DEFENSIVE_COLUMNS = {
    "outfield_arm_runs": "runs_outfield",
    "catcher_runs": "runs_catcher",
    "good_play_runs": "runs_good_plays",
}
OUTFIELD = {"LF", "CF", "RF", "OF"}
DEFENSIVE_POSITIONS = {
    "outfield_arm_runs": OUTFIELD,
    "catcher_runs": {"C"},
    "good_play_runs": OUTFIELD | {"C", "1B", "2B", "3B", "SS"},
}


# Current franchises. The dated aliases below cover relocations within this scope.
TEAM_IDS = {
    "ARI": 109,
    "ATL": 144,
    "BAL": 110,
    "BOS": 111,
    "CHC": 112,
    "CHW": 145,
    "CIN": 113,
    "CLE": 114,
    "COL": 115,
    "DET": 116,
    "HOU": 117,
    "KCR": 118,
    "LAA": 108,
    "LAD": 119,
    "MIL": 158,
    "MIN": 142,
    "NYM": 121,
    "NYY": 147,
    "PHI": 143,
    "PIT": 134,
    "SDP": 135,
    "SEA": 136,
    "SFG": 137,
    "STL": 138,
    "TEX": 140,
    "TOR": 141,
}


def team_ids(season):
    return TEAM_IDS | {
        ("ATH" if season >= 2025 else "OAK"): 133,
        ("WSN" if season >= 2005 else "MON"): 120,
        ("MIA" if season >= 2012 else "FLA"): 146,
        ("TBR" if season >= 2008 else "TBD"): 139,
    }


@dataclass(frozen=True)
class Stint:
    team: str
    games: int
    opportunities: int
    rate: Decimal | None
    expected: tuple[Decimal | None, ...]
    components: dict[str, Decimal | None] = field(default_factory=dict)
    pitcher: bool = False


@dataclass
class ReleaseFile:
    digest: str
    players: dict[str, list[Stint]]
    reference_ids: dict[str, str]


def decimal_value(value):
    if value.strip() in {"", "NULL"}:
        return None
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError("Non-finite reference statistic")
    return number


def parse_file(content, season, metric):
    reader = csv.DictReader(
        io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig", newline=""), strict=True
    )
    columns = WIN_COLUMNS | DEFENSIVE_COLUMNS if metric == OPS else WIN_COLUMNS
    fields = {
        *columns.values(),
        "mlb_ID",
        "player_ID",
        "year_ID",
        "team_ID",
        "stint_ID",
        "G",
        metric.opportunities,
        metric.rate,
        *metric.expected,
    }
    if metric == OPS:
        fields.add("pitcher")
    header = reader.fieldnames or []
    if not fields.issubset(header) or len(header) != len(set(header)):
        raise ValueError(f"Missing or duplicate columns in {metric.member}")
    players = defaultdict(list)
    identities, reverse, stints = {}, {}, set()
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Incomplete {metric.member} record at line {reader.line_num}")
        if row["year_ID"] != str(season) or row["mlb_ID"] in {"", "NULL"}:
            continue
        player, reference, team = row["mlb_ID"], row["player_ID"], row["team_ID"]
        key = (player, team, row["stint_ID"])
        if not player.isdecimal() or not reference or not team or not key[2] or key in stints:
            raise ValueError(f"Invalid or duplicate reference stint {key}")
        if (
            identities.setdefault(player, reference) != reference
            or reverse.setdefault(reference, player) != player
        ):
            raise ValueError(f"Ambiguous reference identity for {player}")
        stints.add(key)
        games, opportunities = int(row["G"]), int(row[metric.opportunities])
        expected = tuple(decimal_value(row[k]) for k in metric.expected)
        if (
            min(games, opportunities) < 0
            or (not games and opportunities)
            or any(v is not None and v < 0 for v in expected)
        ):
            raise ValueError(f"Invalid reference opportunity or expectation for {player}")
        if metric == OPS and row["pitcher"] not in {"Y", "N", "", "NULL"}:
            raise ValueError(f"Invalid pitcher indicator for {player}")
        players[player].append(
            Stint(
                team,
                games,
                opportunities,
                decimal_value(row[metric.rate]),
                expected,
                {key: decimal_value(row[column]) for key, column in columns.items()},
                row.get("pitcher") == "Y",
            )
        )
    if not players:
        raise ValueError(f"No reference records for {season} in {metric.member}")
    return ReleaseFile(hashlib.sha256(content).hexdigest(), dict(players), identities)


def component_totals(rows: list[Stint], metric: Metric, positions: set[str]):
    """Aggregate the published stint values for one player, season and role."""
    active = [r for r in rows if r.games] if metric == ERA else rows
    totals = {}
    for key in WIN_COLUMNS:
        values = [
            row.components[key]
            for row in active
            if not (
                row.pitcher
                and not row.games
                and not row.opportunities
                and row.components[key] is None
            )
        ]
        if not values or None in values:
            totals[key] = None
            continue
        if metric == ERA and key == "waa":
            values = [v.quantize(Decimal(".01"), rounding=ROUND_HALF_UP) for v in values]
        totals[key] = sum(values).quantize(Decimal(".1"), rounding=ROUND_HALF_UP)
    if metric == OPS:
        for key, applicable in DEFENSIVE_POSITIONS.items():
            values = [r.components[key] for r in rows]
            totals[key] = (
                int(sum(values).to_integral_value(rounding=ROUND_HALF_UP))
                if positions & applicable and None not in values
                else None
            )
    return totals


def read_archive(path: Path, season: int):
    match = re.fullmatch(r"war_archive-(\d{4}-\d{2}-\d{2})\.zip", path.name)
    if not match:
        raise ValueError("Expected war_archive-YYYY-MM-DD.zip")
    release_date = date.fromisoformat(match[1])
    if release_date.year < season or release_date > date.today():
        raise ValueError("Invalid archive date for season")
    files = {}
    with ZipFile(path) as archive:
        for metric in (OPS, ERA):
            if archive.namelist().count(metric.member) != 1:
                raise ValueError(f"Missing or duplicate archive member {metric.member}")
            if archive.getinfo(metric.member).file_size > 256 * 1024 * 1024:
                raise ValueError(f"Unexpected archive member size for {metric.member}")
            files[metric] = parse_file(archive.read(metric.member), season, metric)
    bat, pitch = files[OPS].reference_ids, files[ERA].reference_ids
    if any(bat[p] != pitch[p] for p in bat.keys() & pitch.keys()) or len(
        set((bat | pitch).values())
    ) != len(bat | pitch):
        raise ValueError("Conflicting reference identities across archive members")
    return release_date, files


@dataclass(frozen=True)
class IndexResult:
    status: str
    value: int | None = None


def matching_games(rows, scope, season):
    teams = team_ids(season)
    games = Counter()
    for row in rows:
        games[str(teams[row.team])] += row.games
    return sum(games.values()) == scope.total.games and games == Counter(
        {team: time.games for team, time in scope.teams.items()}
    )


def reconcile(rows: list[Stint], scope: SeasonScope, season: int, metric: Metric):
    teams = team_ids(season)
    opportunities = Counter()
    for row in rows:
        if row.team not in teams:
            return IndexResult("unknown_team")
        team = str(teams[row.team])
        opportunities[team] += row.opportunities
    # Batting G can differ across providers at identical PA (including by team).
    # Pitching G distinguishes an actual zero-out outing from an unused stint.
    if (
        (metric == ERA and not matching_games(rows, scope, season))
        or sum(opportunities.values()) != scope.total.opportunities
        or opportunities != Counter({k: v.opportunities for k, v in scope.teams.items()})
    ):
        return IndexResult("scope_mismatch")
    if not scope.total.opportunities:
        return IndexResult("no_opportunities")
    if metric == ERA and not scope.actuals["earnedRuns"]:
        if any(row.games and row.rate is not None for row in rows):
            return IndexResult("scope_mismatch")
        return IndexResult("undefined")
    if len(rows) == 1:
        rate = rows[0].rate
        if rate is None:
            # A published blank with positive workload can mean an undefined denominator
            # (e.g. no at-bats). Only replace an old rate when this is demonstrable.
            if metric == OPS and any(n == 0 for n in rows[0].expected):
                return IndexResult("undefined")
            return IndexResult("missing_input")
    else:
        expected = [Decimal(0)] * len(metric.expected)
        for row in rows:
            if metric == ERA and not row.games:
                continue
            for i, value in enumerate(row.expected):
                if value is None:
                    if row.opportunities or (metric == ERA and row.games):
                        return IndexResult("missing_input")
                else:
                    expected[i] += value
        actual = scope.actuals
        if metric == OPS:
            if not all(expected):
                return IndexResult("undefined")
            tob = actual["hits"] + actual["baseOnBalls"] + actual["hitByPitch"]
            rate = 100 * (tob / expected[0] + actual["totalBases"] / expected[1] - 1)
        else:
            rate = 100 * expected[0] / actual["earnedRuns"]
    return IndexResult("ready", int(rate.to_integral_value(rounding=ROUND_HALF_UP)))
