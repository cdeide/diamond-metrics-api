import unittest

from app.search.service import SearchValidationError, parse_stat_filter


class SearchParserTests(unittest.TestCase):
    def test_parses_case_insensitive_metric_decimal_and_whitespace(self):
        parsed = parse_stat_filter("  era <= 3.00 ")

        self.assertEqual(parsed.alias, "ERA")
        self.assertEqual(parsed.operator, "<=")
        self.assertEqual(parsed.threshold, 3)
        self.assertEqual(parsed.targets[0].key, "era")

    def test_supports_every_comparison_operator(self):
        for comparison in [">", ">=", "<", "<=", "="]:
            with self.subTest(comparison=comparison):
                self.assertEqual(
                    parse_stat_filter(f"HR {comparison} 30").operator, comparison
                )

    def test_war_targets_batting_and_pitching(self):
        parsed = parse_stat_filter("WAR > 5")

        self.assertEqual(len(parsed.targets), 2)
        self.assertEqual(
            {target.model_name for target in parsed.targets}, {"batting", "pitching"}
        )

    def test_plain_text_is_not_a_filter(self):
        self.assertIsNone(parse_stat_filter("Aaron Judge"))

    def test_unknown_metric_has_clear_error(self):
        with self.assertRaises(SearchValidationError) as context:
            parse_stat_filter("XYZ > 10")

        self.assertEqual(context.exception.code, "unknown_metric")

    def test_rejects_malformed_and_compound_filters(self):
        for query in ["HR >", "HR > 30 AND AVG >= .300", "ERA => 3"]:
            with self.subTest(query=query):
                with self.assertRaises(SearchValidationError):
                    parse_stat_filter(query)


if __name__ == "__main__":
    unittest.main()
