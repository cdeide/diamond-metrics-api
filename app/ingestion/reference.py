"""Offline parsing and reconciliation of a dated Baseball-Reference WAR archive."""

import csv
import hashlib
import io
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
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
    fields = {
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
        players[player].append(
            Stint(team, games, opportunities, decimal_value(row[metric.rate]), expected)
        )
    if not players:
        raise ValueError(f"No reference records for {season} in {metric.member}")
    return ReleaseFile(hashlib.sha256(content).hexdigest(), dict(players), identities)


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


def reconcile(rows: list[Stint], scope: SeasonScope, season: int, metric: Metric):
    teams = team_ids(season)
    games, opportunities = Counter(), Counter()
    for row in rows:
        if row.team not in teams:
            return IndexResult("unknown_team")
        team = str(teams[row.team])
        games[team] += row.games
        opportunities[team] += row.opportunities
    # Batting G can differ across providers at identical PA (including by team).
    # Pitching G distinguishes an actual zero-out outing from an unused stint.
    pitching_games_differ = metric == ERA and (
        sum(games.values()) != scope.total.games
        or games != Counter({k: v.games for k, v in scope.teams.items()})
    )
    if (
        pitching_games_differ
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
