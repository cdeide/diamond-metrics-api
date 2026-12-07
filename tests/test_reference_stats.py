import csv
import io
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from app.ingestion.contracts import SeasonScope
from app.ingestion.reference import (
    ERA,
    OPS,
    IndexResult,
    Stint,
    component_totals,
    matching_games,
    parse_file,
    read_archive,
    reconcile,
)


def scope(teams, **actuals):
    return SeasonScope(
        teams={k: {"games": g, "opportunities": n} for k, (g, n) in teams.items()},
        total={
            "games": sum(g for g, _ in teams.values()),
            "opportunities": sum(n for _, n in teams.values()),
        },
        actuals=actuals,
    )


def member(metric, rows, components=None):
    data = io.StringIO()
    writer = csv.writer(data)
    writer.writerow(
        [
            "year_ID",
            "mlb_ID",
            "player_ID",
            "team_ID",
            "stint_ID",
            "G",
            metric.opportunities,
            metric.rate,
            *metric.expected,
            "WAA",
            "WAR",
            *(
                ["pitcher", "runs_outfield", "runs_catcher", "runs_good_plays"]
                if metric == OPS
                else []
            ),
        ]
    )
    default = ["1.25", "2.75", "N", 0, 4, -1] if metric == OPS else ["-1.2451", "0.65"]
    for index, row in enumerate(rows):
        writer.writerow([*row, *(components[index] if components is not None else default)])
    return data.getvalue().encode()


def archive(directory, day="2026-05-02", batting=None, pitching=None):
    path = Path(directory) / f"war_archive-{day}.zip"
    with ZipFile(path, "w") as f:
        f.writestr(
            OPS.member,
            member(
                OPS,
                batting
                if batting is not None
                else [(2026, 592450, "sample", "NYY", 1, 2, 8, "120.5", 2, 3)],
            ),
        )
        f.writestr(
            ERA.member,
            member(
                ERA,
                pitching
                if pitching is not None
                else [(2026, 592450, "sample", "NYY", 1, 1, 6, 130, 1.3)],
            ),
        )
    return path


class ReferenceIndexTests(unittest.TestCase):
    def test_traded_batter_rounds_once_and_checks_workload_by_team(self):
        rows = [
            Stint("NYY", 1, 6, None, (Decimal(2), Decimal(3))),
            Stint("LAD", 2, 12, None, (Decimal(4), Decimal(7))),
        ]
        stats = scope(
            {"147": (2, 6), "119": (2, 12)}, hits=4, baseOnBalls=1, hitByPitch=1, totalBases=8
        )
        self.assertEqual(reconcile(rows, stats, 2026, OPS), IndexResult("ready", 80))
        swapped = scope({"147": (2, 12), "119": (2, 6)}, **stats.actuals)
        self.assertEqual(reconcile(rows, swapped, 2026, OPS).status, "scope_mismatch")
        rows.append(Stint("NYY", 1, 2, None, (Decimal(1), Decimal(1))))
        returned = scope({"147": (2, 8), "119": (2, 12)}, **stats.actuals)
        self.assertEqual(reconcile(rows, returned, 2026, OPS).status, "ready")

    def test_single_stint_scope_negative_tie_zero_and_blank(self):
        stats = scope({"147": (2, 5)}, hits=0, baseOnBalls=0, hitByPitch=0, totalBases=0)
        for raw, value in [("-12.5", -13), ("0", 0)]:
            row = Stint("NYY", 2, 5, Decimal(raw), (Decimal(1), Decimal(2)))
            self.assertEqual(reconcile([row], stats, 2026, OPS), IndexResult("ready", value))
            self.assertEqual(
                reconcile([row], scope({"119": (2, 5)}, **stats.actuals), 2026, OPS).status,
                "scope_mismatch",
            )
        self.assertEqual(
            reconcile([Stint("NYY", 2, 5, None, (None, None))], stats, 2026, OPS).status,
            "missing_input",
        )

    def test_zero_game_placeholder_and_real_zero_out_appearances(self):
        stats = scope({"147": (1, 6), "119": (1, 0)}, earnedRuns=2)
        rows = [
            Stint("NYY", 1, 6, None, (Decimal("1.1"),)),
            Stint("LAD", 0, 0, None, (Decimal(".17"),)),
            Stint("LAD", 1, 0, None, (Decimal(".2"),)),
        ]
        self.assertEqual(reconcile(rows, stats, 2026, ERA), IndexResult("ready", 65))
        self.assertEqual(
            reconcile(rows, scope({"147": (1, 6), "119": (1, 0)}, earnedRuns=0), 2026, ERA).status,
            "undefined",
        )
        rows[-1] = Stint("LAD", 1, 0, None, (None,))
        self.assertEqual(reconcile(rows, stats, 2026, ERA).status, "missing_input")
        self.assertEqual(reconcile(rows[:-1], stats, 2026, ERA).status, "scope_mismatch")

    def test_earned_run_correction_conflicts_with_published_rate(self):
        active = Stint("NYY", 1, 3, Decimal("110"), (Decimal("1.1"),))
        self.assertEqual(
            reconcile([active], scope({"147": (1, 3)}, earnedRuns=0), 2026, ERA).status,
            "scope_mismatch",
        )

    def test_archive_schema_identity_duplicates_and_invalid_values(self):
        row = [2026, 42, "player", "NYY", 1, 1, 5, "10", 2, 3]
        for data in [
            b"year_ID\n2026\n",
            member(OPS, [row, row]),
            member(OPS, [row, [2026, 43, *row[2:]]]),
            member(OPS, [row[:-1]]),
            member(OPS, [[*row[:7], "NaN", 2, 3]]),
        ]:
            with self.assertRaises(ValueError):
                parse_file(data, 2026, OPS)
        with TemporaryDirectory() as tmp:
            path = archive(tmp, pitching=[(2026, 592450, "other", "NYY", 1, 1, 6, 130, 1.3)])
            with self.assertRaisesRegex(ValueError, "identities across"):
                read_archive(path, 2026)
            with ZipFile(path, "w") as f:
                f.writestr(OPS.member, member(OPS, [row]))
            with self.assertRaisesRegex(ValueError, "Missing or duplicate archive"):
                read_archive(path, 2026)

    def test_component_precision_missing_stints_and_position_eligibility(self):
        rows = [
            (2026, 42, "player", "NYY", 1, 1, 5, 100, 2, 3),
            (2026, 42, "player", "LAD", 2, 0, 0, "", 0, 0),
        ]
        data = member(OPS, rows, [["-.25", "1.22", "N", 0, 4, "-.5"], ["", ".02", "Y", 0, 0, 0]])
        stints = parse_file(data, 2026, OPS).players["42"]
        self.assertEqual(
            component_totals(stints, OPS, {"CF", "C"}),
            {
                "waa": Decimal("-.3"),
                "bwar": Decimal("1.2"),
                "outfield_arm_runs": 0,
                "catcher_runs": 4,
                "good_play_runs": -1,
            },
        )
        for positions in (set(), {"P", "DH"}):
            totals = component_totals(stints, OPS, positions)
            self.assertTrue(
                all(
                    totals[key] is None
                    for key in ("outfield_arm_runs", "catcher_runs", "good_play_runs")
                )
            )
        totals = component_totals(stints, OPS, {"SS"})
        self.assertIsNone(totals["catcher_runs"])
        self.assertIsNone(totals["outfield_arm_runs"])
        self.assertEqual(totals["good_play_runs"], -1)
        # A blank on a real contributing stint makes just that statistic unknown.
        stints = parse_file(
            member(OPS, rows, [["", 1, "N", "", 0, 0], [1, 2, "N", 3, 1, 2]]), 2026, OPS
        ).players["42"]
        totals = component_totals(stints, OPS, {"RF", "C"})
        self.assertIsNone(totals["waa"])
        self.assertIsNone(totals["outfield_arm_runs"])
        self.assertEqual(totals["bwar"], 3)
        self.assertEqual(totals["catcher_runs"], 1)

    def test_pitching_component_rounding_zero_outs_and_pitching_placeholders(self):
        rows = [
            (2026, 42, "player", "NYY", 1, 1, 3, 100, 1),
            (2026, 42, "player", "LAD", 2, 1, 0, "", ".2"),
            (2026, 42, "player", "ATL", 3, 0, 0, "", ".1"),
        ]
        stints = parse_file(
            member(ERA, rows, [[".0249", ".0249"], [".0251", ".0249"], [5, 10]]), 2026, ERA
        ).players["42"]
        self.assertEqual(
            component_totals(stints, ERA, set()), {"waa": Decimal(".1"), "bwar": Decimal("0.0")}
        )
        self.assertEqual(component_totals(stints[-1:], ERA, set()), {"waa": None, "bwar": None})

    def test_component_schema_and_zero_pa_scope(self):
        rows = [(2026, 42, "player", "NYY", 1, 1, 0, "", 0, 0)]
        data = member(OPS, rows)
        for bad in [
            data.replace(b"runs_good_plays", b"other"),
            data.replace(b"1.25", b"NaN"),
            data.replace(b",N,", b",ELSE,"),
        ]:
            with self.assertRaises(ValueError):
                parse_file(bad, 2026, OPS)
        # Some live archives omit the pitcher marker and one win metric for new batters.
        unset = parse_file(member(OPS, rows, [[".10", "NULL", "", 0, 0, 0]]), 2026, OPS).players[
            "42"
        ]
        self.assertEqual(component_totals(unset, OPS, set())["waa"], Decimal(".1"))
        self.assertIsNone(component_totals(unset, OPS, set())["bwar"])
        stints = parse_file(data, 2026, OPS).players["42"]
        self.assertEqual(
            reconcile(stints, scope({"147": (1, 0)}), 2026, OPS).status, "no_opportunities"
        )
        self.assertFalse(matching_games(stints, scope({"119": (1, 0)}), 2026))
