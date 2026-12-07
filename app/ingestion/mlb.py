"""MLB StatsAPI adapter. No ORM or application database access."""

import json
import math
import re
import time
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.ingestion.contracts import (
    Dataset,
    FieldingSplit,
    PlayerRecord,
    PlayingTime,
    SeasonScope,
    TeamRecord,
)
from app.schemas.batting_stats import BattingStatsBase
from app.schemas.pitching_stats import PitchingStatsBase

BATTING = {
    "games_played": "gamesPlayed",
    "at_bats": "atBats",
    "runs": "runs",
    "hits": "hits",
    "doubles": "doubles",
    "triples": "triples",
    "home_runs": "homeRuns",
    "rbi": "rbi",
    "stolen_bases": "stolenBases",
    "caught_stealing": "caughtStealing",
    "walks": "baseOnBalls",
    "strikeouts": "strikeOuts",
    "batting_average": "avg",
    "on_base_percentage": "obp",
    "slugging_percentage": "slg",
    "ops": "ops",
    "babip": "babip",
}
PITCHING = {
    "games_played": "gamesPlayed",
    "games_started": "gamesStarted",
    "wins": "wins",
    "losses": "losses",
    "saves": "saves",
    "innings_pitched": "inningsPitched",
    "hits_allowed": "hits",
    "runs_allowed": "runs",
    "earned_runs": "earnedRuns",
    "walks": "baseOnBalls",
    "strikeouts": "strikeOuts",
    "home_runs_allowed": "homeRuns",
    "era": "era",
    "whip": "whip",
    "k_per_9": "strikeoutsPer9Inn",
    "bb_per_9": "walksPer9Inn",
    "k_bb_ratio": "strikeoutWalkRatio",
    "babip": "babip",
}


BATTING_SABERMETRICS = {
    "woba": "woba",
    "wraa": "wRaa",
    "wrc": "wRc",
    "wrc_plus_unrounded": "wRcPlus",
    "rar": "rar",
    "war": "war",
    "batting_runs": "batting",
    "fielding_runs": "fielding",
    "baserunning_runs": "baseRunning",
    "positional_adjustment": "positional",
    "league_adjustment": "wLeague",
    "replacement_runs": "replacement",
    "speed_score": "spd",
    "ubr": "ubr",
    "wgdp": "wGdp",
    "wsb": "wSb",
}
PITCHING_SABERMETRICS = {
    "fip": "fip",
    "xfip": "xfip",
    "fip_minus": "fipMinus",
    "ra9_war": "ra9War",
    "rar": "rar",
    "war": "war",
    "shutdowns": "sd",
    "meltdowns": "md",
    "pli": "pli",
    "inli": "inli",
    "gmli": "gmli",
    "exli": "exli",
    "era_minus": "eraMinus",
}


def number(value):
    if value is None or str(value).strip() in {"", "-", "--", ".---", "-.--", "*.**"}:
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def innings_to_outs(value):
    match = re.fullmatch(r"(\d+)(?:\.([012]))?", str(value))
    if not match:
        raise ValueError(f"Invalid baseball innings: {value}")
    return int(match[1]) * 3 + int(match[2] or 0)


def normalize_stats(raw, group, advanced):
    mapping = BATTING if group == "hitting" else PITCHING
    values = {key: number(raw.get(external)) for key, external in mapping.items()}
    metrics = BATTING_SABERMETRICS if group == "hitting" else PITCHING_SABERMETRICS
    values.update({key: number(advanced.get(external)) for key, external in metrics.items()})
    if group == "hitting":
        if values["wrc_plus_unrounded"] is not None:
            values["wrc_plus"] = round(values["wrc_plus_unrounded"])
        if values["slugging_percentage"] is not None and values["batting_average"] is not None:
            values["iso"] = round(values["slugging_percentage"] - values["batting_average"], 3)
        return BattingStatsBase(**values)
    if values["innings_pitched"] is not None:
        outs = innings_to_outs(raw["inningsPitched"])
        for key, count in [("k_per_9", "strikeouts"), ("bb_per_9", "walks")]:
            if values[key] is None and outs and values[count] is not None:
                values[key] = round(values[count] * 27 / outs, 2)
    return PitchingStatsBase(**values)


def season_splits(person, group, season):
    # A missing hydration key is an incomplete response, not proof of zero stats.
    if "stats" not in person:
        raise ValueError(f"Missing stats hydration for player {person['id']}")
    splits = {"season": [], "sabermetrics": []}
    for block in person["stats"]:
        if block["group"]["displayName"] != group:
            continue
        kind = block["type"]["displayName"]
        if kind not in splits:
            raise ValueError("Unexpected statistical scope")
        for split in block["splits"]:
            if str(split["season"]) != str(season) or split.get("gameType", "R") != "R":
                raise ValueError("Unexpected season or game type in statistics")
            splits[kind].append(split)
    return splits


def whole_season_stat(splits, player_id, group):
    if not splits:
        return None
    if len(splits) > 1:
        totals = [s for s in splits if not s.get("team")]
        if len(totals) != 1:
            raise ValueError(f"Ambiguous season totals for {player_id} ({group})")
        splits = totals
    return splits[0]["stat"]


def season_stats(person, group, season):
    blocks = season_splits(person, group, season)
    standard = whole_season_stat(blocks["season"], person["id"], group)
    advanced = whole_season_stat(blocks["sabermetrics"], person["id"], group)
    if standard is None and advanced is None:
        return None
    return normalize_stats(standard or {}, group, advanced or {})


def fielding_positions(person, season):
    positions = set()
    for split in season_splits(person, "fielding", season)["season"]:
        stat = split["stat"]
        games = str(stat.get("gamesPlayed", stat.get("games", "")))
        position = (stat.get("position") or split.get("position") or {}).get("abbreviation")
        if position and games.isascii() and games.isdigit() and int(games) > 0:
            positions.add(position)
    return sorted(positions)


def reconciliation_scope(person, group, season):
    """Keep the exact totals and team opportunities used by this MLB snapshot."""
    splits = season_splits(person, group, season)["season"]
    total = whole_season_stat(splits, person["id"], group)
    if total is None:
        return None
    opportunity = "plateAppearances" if group == "hitting" else "outs"
    fields = (
        ("hits", "baseOnBalls", "hitByPitch", "totalBases")
        if group == "hitting"
        else ("earnedRuns",)
    )

    def count(stats, key):
        value = stats.get(key)
        if key == "outs" and value is None and stats.get("inningsPitched") is not None:
            return innings_to_outs(stats["inningsPitched"])
        if isinstance(value, bool) or not str(value).isascii() or not str(value).isdigit():
            raise ValueError("Missing or invalid reconciliation count")
        return int(value)

    try:
        games, opportunities = Counter(), Counter()
        for split in splits:
            if team := split.get("team"):
                team_id = str(team["id"])
                games[team_id] += count(split["stat"], "gamesPlayed")
                opportunities[team_id] += count(split["stat"], opportunity)
        return SeasonScope(
            total=PlayingTime(
                games=count(total, "gamesPlayed"), opportunities=count(total, opportunity)
            ),
            teams={
                k: PlayingTime(games=g, opportunities=opportunities[k]) for k, g in games.items()
            },
            actuals={k: count(total, k) for k in fields},
            fielding_positions=fielding_positions(person, season) if group == "hitting" else [],
        )
    except (ValueError, KeyError):
        # Incomplete optional scope must not interrupt the core MLB roster import.
        return None


def fielding_splits(person, season):
    records = []
    for split in season_splits(person, "fielding", season)["sabermetrics"]:
        stat = split["stat"]
        team = split.get("team")
        records.append(
            FieldingSplit(
                position=stat["position"]["abbreviation"],
                team_external_id=str(team["id"]) if team else None,
                uzr=number(stat.get("uzr")),
            )
        )
    return records


class MLBClient:
    def __init__(self, timeout=30, interval=0.25, retries=3):
        self.timeout, self.interval, self.retries = timeout, interval, retries
        self.last_request = 0.0

    def get(self, path, **params):
        url = "https://statsapi.mlb.com/api/v1/" + path + "?" + urlencode(params)
        for attempt in range(self.retries + 1):
            time.sleep(max(0, self.interval - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            try:
                request = Request(
                    url, headers={"User-Agent": "DiamondMetrics/0.1", "Accept": "application/json"}
                )
                with urlopen(request, timeout=self.timeout) as response:
                    return json.load(response)
            except (HTTPError, URLError, TimeoutError) as error:
                if isinstance(error, HTTPError) and error.code not in {429, 500, 502, 503, 504}:
                    raise
                if attempt == self.retries:
                    raise
                retry_after = (
                    error.headers.get("Retry-After", "") if isinstance(error, HTTPError) else ""
                )
                delay = 2**attempt
                if retry_after.isdigit():
                    delay = float(retry_after)
                elif retry_after:
                    try:
                        delay = max(
                            0,
                            (
                                parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)
                            ).total_seconds(),
                        )
                    except (ValueError, TypeError):
                        pass
                # Do not retry earlier than the server asks; abort a long delay.
                if delay > 30:
                    raise RuntimeError(
                        "MLB requested a long retry delay; retry the import later"
                    ) from error
                time.sleep(delay)

    def people(self, ids, season):
        result = []
        for start in range(0, len(ids), 50):
            batch = ids[start : start + 50]
            payload = self.get(
                "people",
                personIds=",".join(batch),
                hydrate=f"stats(group=[hitting,pitching,fielding],type=[season,sabermetrics],season={season},gameType=R,sportIds=[1])",
            )
            people = payload["people"]
            if len(people) != len(batch) or {str(p["id"]) for p in people} != set(batch):
                raise ValueError("Incomplete player biography/statistics batch")
            for person in people:
                if person.get("stats") is None:
                    # Omitted hydration is ambiguous. Confirm with the dedicated
                    # endpoint, where an explicit [] means no matching season data.
                    stats_payload = self.get(
                        f"people/{person['id']}/stats",
                        stats="season,sabermetrics",
                        group="hitting,pitching,fielding",
                        season=season,
                        gameType="R",
                        sportIds=1,
                    )
                    if not isinstance(stats_payload.get("stats"), list):
                        raise ValueError(
                            f"Incomplete season stats response for player {person['id']}"
                        )
                    person["stats"] = stats_payload["stats"]
                elif not isinstance(person["stats"], list):
                    raise ValueError(f"Malformed stats hydration for player {person['id']}")
            result.extend(people)
        return result


class MLBProvider:
    name = "mlb"

    def __init__(self, client=None):
        self.client = client or MLBClient()

    def fetch(self, season):
        teams = []
        roster = {}
        raw_teams = self.client.get("teams", sportId=1, season=season)["teams"]
        if len(raw_teams) != 30:
            raise ValueError("Expected all 30 MLB teams")
        for team in raw_teams:
            external_id = str(team["id"])
            teams.append(
                TeamRecord(
                    external_id=external_id,
                    name=team["teamName"],
                    city=team["locationName"],
                    abbreviation=team["abbreviation"],
                    league=team["league"]["name"].replace(" League", ""),
                    division=team["division"]["name"].split()[-1],
                    logo_url=f"https://www.mlbstatic.com/team-logos/{external_id}.svg",
                )
            )
            # MLB's 40Man response can include additional injured-list players.
            # Preserve the provider's membership rather than enforcing a raw count.
            # Season controls totals, not roster history.
            entries = self.client.get(f"teams/{external_id}/roster", rosterType="40Man")["roster"]
            if not entries:
                raise ValueError(f"Empty MLB roster for team {external_id}")
            for entry in entries:
                person_id = str(entry["person"]["id"])
                if person_id in roster:
                    raise ValueError(f"Player {person_id} appears on multiple rosters; retry later")
                roster[person_id] = (external_id, entry)
        players = []
        for person in self.client.people(list(roster), season):
            person_id = str(person["id"])
            team_id, entry = roster[person_id]
            height = re.fullmatch(r"(\d+)'\s*(\d+)\"?", person.get("height", ""))
            jersey = entry.get("jerseyNumber", person.get("primaryNumber"))
            players.append(
                PlayerRecord(
                    external_id=person_id,
                    team_external_id=team_id,
                    first_name=person["firstName"],
                    last_name=person["lastName"],
                    position=entry["position"]["abbreviation"],
                    jersey_number=int(jersey) if jersey and str(jersey).isdigit() else None,
                    height_inches=int(height[1]) * 12 + int(height[2]) if height else None,
                    weight_lbs=person.get("weight"),
                    birth_date=person.get("birthDate"),
                    bats=person.get("batSide", {}).get("code"),
                    throws=person.get("pitchHand", {}).get("code"),
                    photo_url=f"https://img.mlbstatic.com/mlb-photos/image/upload/w_640,f_png/v1/people/{person_id}/headshot/silo/current",
                    batting_scope=reconciliation_scope(person, "hitting", season),
                    pitching_scope=reconciliation_scope(person, "pitching", season),
                    batting=season_stats(person, "hitting", season),
                    pitching=season_stats(person, "pitching", season),
                    fielding=fielding_splits(person, season),
                )
            )
        return Dataset(
            provider=self.name,
            season=season,
            teams=teams,
            players=players,
            roster_team_ids={t.external_id for t in teams},
        )


def create_provider(name):
    if name == "mlb":
        return MLBProvider()
    raise ValueError(f"Unsupported data provider: {name}")
