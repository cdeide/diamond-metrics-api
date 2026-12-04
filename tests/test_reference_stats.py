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


def member(metric, rows):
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
        ]
    )
    writer.writerows(rows)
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
