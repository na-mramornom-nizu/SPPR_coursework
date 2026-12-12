import copy
from fractions import Fraction
import json
import math
import unittest

from selection.domain import (
    ALGORITHM_VERSION,
    CRITERIA,
    DEFAULT_V,
    _prepare_criteria,
    calculate_vikor,
)


def make_alternative(identifier, **values):
    return {
        "id": identifier,
        "name": f"Помещение {identifier}",
        "rent": 10,
        "renovation": 100,
        "footfall": 20,
        "population": 1000,
        "competitors": 2,
        "accessibility": 3,
        **values,
    }


def make_preferences(**weights):
    return [
        {"key": criterion["key"], "weight": weights.get(criterion["key"], 0)}
        for criterion in CRITERIA
    ]


def custom_problem(matrix, directions=None, weights=None, ids=None):
    """Use independent criterion definitions instead of remapping business keys."""
    count = len(matrix[0])
    directions = directions or ["min"] * count
    weights = weights or [1] * count
    ids = list(range(1, len(matrix) + 1)) if ids is None else ids
    criteria = [
        {"key": f"c{index}", "label": f"Критерий {index}", "unit": "ед.", "direction": direction}
        for index, direction in enumerate(directions)
    ]
    preferences = [
        {"key": criterion["key"], "weight": weight}
        for criterion, weight in zip(criteria, weights)
    ]
    alternatives = [
        {"id": identifier, "name": f"Вариант {identifier}", **dict(zip((c["key"] for c in criteria), values))}
        for identifier, values in zip(ids, matrix)
    ]
    return alternatives, preferences, criteria


def custom_calculate(matrix, *, directions=None, weights=None, ids=None, v=None):
    alternatives, preferences, criteria = custom_problem(matrix, directions, weights, ids)
    return calculate_vikor(alternatives, preferences, v, criteria=criteria)


def by_id(result):
    return {row["id"]: row for row in result["ranking"]}


class VikorTests(unittest.TestCase):
    def setUp(self):
        self.alternatives = [
            make_alternative("A", rent=10, footfall=20),
            make_alternative("B", rent=20, footfall=10),
            make_alternative("C", rent=15, footfall=30),
        ]
        self.preferences = make_preferences(rent=1, footfall=1)

    def test_book_initial_example_tables_2_5_and_2_6(self):
        """Section 2.2.1, pp. 35–37, formulas evaluated without rounding.

        The printed contribution 0.049 for criterion 2 at sites 4/6 is a typo:
        0.3 / 7 = 0.042857... agrees with the printed S totals. The book's
        implementation rounds S/R before Q; exact Q6 therefore rounds to .694
        instead of the printed .693. Rational expectations retain precision.
        """
        matrix = [
            [8, 7, 2, 1], [5, 3, 7, 5], [7, 5, 6, 4],
            [9, 9, 7, 3], [11, 10, 3, 7], [6, 9, 5, 4],
        ]
        result = custom_calculate(matrix, directions=["max"] * 4, weights=[0.4, 0.3, 0.1, 0.2], v=0.625)
        expected_s = [Fraction(22, 35), Fraction(23, 30), Fraction(631, 1050), Fraction(13, 42), Fraction(2, 25), Fraction(271, 525)]
        expected_r = [Fraction(1, 5), Fraction(2, 5), Fraction(4, 15), Fraction(2, 15), Fraction(2, 25), Fraction(1, 3)]
        expected_q = [Fraction(29529, 46144), 1, Fraction(15987, 23072), Fraction(3131, 11536), 0, Fraction(32019, 46144)]
        rows = by_id(result)
        for identifier, s, r, q in zip(range(1, 7), expected_s, expected_r, expected_q):
            with self.subTest(site=identifier):
                self.assertAlmostEqual(rows[identifier]["s"], float(s), places=14)
                self.assertAlmostEqual(rows[identifier]["r"], float(r), places=14)
                self.assertAlmostEqual(rows[identifier]["q"], float(q), places=14)
        printed_q = [.640, 1.000, .693, .271, .000, .693]
        for identifier, expected in enumerate(printed_q, start=1):
            self.assertAlmostEqual(rows[identifier]["q"], expected, delta=.001)
        self.assertEqual(result["rankings"]["s"], [5, 4, 6, 3, 1, 2])
        self.assertEqual(result["rankings"]["r"], [5, 4, 1, 3, 6, 2])
        self.assertEqual(result["rankings"]["q"], [5, 4, 1, 3, 6, 2])
        self.assertEqual(result["compromise"]["ids"], [5])
        self.assertTrue(result["compromise"]["acceptable_advantage"])
        self.assertTrue(result["compromise"]["acceptable_stability"])
        self.assertTrue(result["compromise"]["unique"])
        self.assertEqual(result["compromise"]["reason"], "unique")
        site4 = next(item for item in result["assessments"] if item["id"] == 4)
        self.assertAlmostEqual(site4["criteria"][1]["weighted_gap"], 3 / 70, places=14)
        self.assertEqual(
            [c["key"] for c in site4["criteria"] if c["is_max_regret"]], ["c0", "c3"]
        )
        self.assertEqual([(c["best"], c["worst"]) for c in result["criteria"]], [(11, 5), (10, 3), (7, 2), (7, 1)])

    def test_book_modified_example_table_2_7_proposes_sites_4_and_6(self):
        matrix = [
            [8, 7, 2, 1], [5, 3, 7, 5], [7, 5, 6, 4],
            [9, 9, 7, 3], [1, 1, 3, 7], [6, 9, 5, 4],
        ]
        result = custom_calculate(matrix, directions=["max"] * 4, weights=[0.4, 0.3, 0.1, 0.2], v=0.625)
        expected_s = [Fraction(17, 40), Fraction(59, 120), Fraction(37, 100), Fraction(2, 15), Fraction(39, 50), Fraction(29, 100)]
        expected_r = [Fraction(1, 5), Fraction(9, 40), Fraction(3, 20), Fraction(2, 15), Fraction(2, 5), Fraction(3, 20)]
        expected_q = [Fraction(583, 1552), Fraction(11801, 24832), Fraction(3131, 12416), 0, 1, Fraction(2171, 12416)]
        rows = by_id(result)
        for identifier, s, r, q in zip(range(1, 7), expected_s, expected_r, expected_q):
            with self.subTest(site=identifier):
                self.assertAlmostEqual(rows[identifier]["s"], float(s), places=14)
                self.assertAlmostEqual(rows[identifier]["r"], float(r), places=14)
                self.assertAlmostEqual(rows[identifier]["q"], float(q), places=14)
        for identifier, expected in enumerate([.376, .476, .253, 0, 1, .176], start=1):
            self.assertAlmostEqual(rows[identifier]["q"], expected, delta=.0012)
        self.assertEqual(result["rankings"]["q"], [4, 6, 3, 1, 2, 5])
        self.assertEqual(result["compromise"]["ids"], [4, 6])
        self.assertFalse(result["compromise"]["acceptable_advantage"])
        self.assertTrue(result["compromise"]["acceptable_stability"])
        self.assertFalse(result["compromise"]["unique"])
        self.assertEqual(result["compromise"]["reason"], "insufficient_advantage")
        self.assertEqual([row["id"] for row in result["ranking"] if row["in_compromise"]], [4, 6])

    def test_default_v_depends_on_actual_number_of_criteria(self):
        self.assertEqual(DEFAULT_V, 7 / 12)
        self.assertEqual(ALGORITHM_VERSION, "vikor-v1")
        self.assertEqual(calculate_vikor(self.alternatives, self.preferences)["v"], 7 / 12)
        self.assertEqual(custom_calculate([[0] * 4, [1] * 4])["v"], .625)
        self.assertEqual(custom_calculate([[0], [1]])["v"], 1)

    def test_min_and_max_directions_and_assessment_trace(self):
        result = custom_calculate([[10, 20], [20, 10], [15, 30]], directions=["min", "max"], weights=[3, 1], v=.5)
        rows = by_id(result)
        self.assertAlmostEqual(rows[1]["s"], .125)
        self.assertAlmostEqual(rows[1]["r"], .125)
        self.assertAlmostEqual(rows[2]["s"], 1)
        self.assertAlmostEqual(rows[2]["r"], .75)
        self.assertAlmostEqual(rows[3]["s"], .375)
        self.assertAlmostEqual(rows[3]["r"], .375)
        self.assertAlmostEqual(rows[3]["q"], 12 / 35)
        self.assertEqual([(c["best"], c["worst"]) for c in result["criteria"]], [(10, 20), (30, 10)])
        for assessment in result["assessments"]:
            row = rows[assessment["id"]]
            self.assertEqual(math.fsum(c["weighted_gap"] for c in assessment["criteria"]), row["s"])
            self.assertEqual(max(c["weighted_gap"] for c in assessment["criteria"]), row["r"])
            self.assertTrue(any(c["is_max_regret"] for c in assessment["criteria"]))
        self.assertEqual(result["assessments"][0]["criteria"][0]["normalized_gap"], 0)
        self.assertEqual(result["assessments"][0]["criteria"][1]["normalized_gap"], .5)

    def test_constant_criterion_contributes_zero_without_reassigning_its_weight(self):
        result = custom_calculate([[5, 0], [5, 1], [5, 2]], weights=[3, 1])
        self.assertTrue(result["criteria"][0]["constant"])
        self.assertFalse(result["criteria"][1]["constant"])
        self.assertEqual([c["normalized_weight"] for c in result["criteria"]], [.75, .25])
        self.assertEqual(by_id(result)[3]["s"], .25)
        for assessment in result["assessments"]:
            self.assertEqual(assessment["criteria"][0]["normalized_gap"], 0)
            self.assertEqual(assessment["criteria"][0]["weighted_gap"], 0)

    def test_identical_alternatives_are_all_compromise_solutions_and_tied(self):
        result = custom_calculate([[7, 4], [7, 4], [7, 4]], ids=["B", "A", "C"])
        self.assertEqual(result["ids"], ["B", "A", "C"])
        self.assertEqual(result["rankings"], {"s": ["A", "B", "C"], "r": ["A", "B", "C"], "q": ["A", "B", "C"]})
        self.assertEqual(result["compromise"]["ids"], ["A", "B", "C"])
        self.assertFalse(result["compromise"]["unique"])
        self.assertTrue(result["compromise"]["acceptable_stability"])
        for row in result["ranking"]:
            self.assertEqual((row["s"], row["r"], row["q"]), (0, 0, 0))
            self.assertEqual((row["rank"], row["s_rank"], row["r_rank"]), (1, 1, 1))
        self.assertEqual(result["ranges"], {"s_min": 0, "s_max": 0, "r_min": 0, "r_max": 0})
        json.dumps(result, allow_nan=False)

    def test_equal_s_range_contributes_zero(self):
        matrix = [[0, 1], [.5, .5], [1, 0]]
        rows = by_id(custom_calculate(matrix, v=.5))
        self.assertEqual([rows[i]["s"] for i in [1, 2, 3]], [.5] * 3)
        self.assertEqual([rows[i]["q"] for i in [1, 2, 3]], [.5, 0, .5])
        self.assertTrue(all(row["q"] == 0 for row in custom_calculate(matrix, v=1)["ranking"]))

    def test_equal_r_range_contributes_zero(self):
        matrix = [[1, 0], [1, .5], [0, 1], [1, 1]]
        rows = by_id(custom_calculate(matrix, v=.5))
        self.assertEqual([rows[i]["r"] for i in [1, 2, 3, 4]], [.5] * 4)
        self.assertEqual([rows[i]["q"] for i in [1, 2, 3, 4]], [0, .25, 0, .5])
        self.assertTrue(all(row["q"] == 0 for row in custom_calculate(matrix, v=0)["ranking"]))

    def test_only_c2_failure_returns_first_two(self):
        # Site 1 minimizes S; site 2 minimizes R; balanced site 3 leads Q.
        result = custom_calculate([[1, 0, 0], [.9, .9, .9], [.93, .06, .06], [1, 1, 1], [0, 1, 1], [1, 1, 1]], v=.5)
        self.assertEqual(result["ranking"][0]["id"], 3)
        self.assertEqual(result["rankings"]["s"][0], 1)
        self.assertEqual(result["rankings"]["r"][0], 2)
        self.assertTrue(result["compromise"]["acceptable_advantage"])
        self.assertFalse(result["compromise"]["acceptable_stability"])
        self.assertEqual(result["compromise"]["ids"], [3, 2])
        self.assertEqual(result["compromise"]["reason"], "unstable_leader")
        self.assertFalse(result["compromise"]["unique"])

    def test_c2_allows_a_tie_for_minimum_s(self):
        result = custom_calculate(
            [[1, 0, 0], [.5, .5, 0], [.4, .4, .4], [1, 1, 1], [0, 1, 1]], v=.9
        )
        self.assertEqual(result["ranking"][0]["id"], 2)
        self.assertTrue(result["compromise"]["acceptable_stability"])
        self.assertEqual(result["ranking"][0]["s_rank"], 1)
        self.assertGreater(result["ranking"][0]["r_rank"], 1)

    def test_c2_accepts_minimum_s_within_tie_tolerance(self):
        result = custom_calculate(
            [[1, 0, 0], [.500000000001, .5, 0], [.4, .4, .4], [1, 1, 1], [0, 1, 1]],
            v=.9,
        )
        leader = result["ranking"][0]
        self.assertEqual(leader["id"], 2)
        self.assertGreater(leader["s"], result["ranges"]["s_min"])
        self.assertGreater(leader["r"], result["ranges"]["r_min"])
        self.assertTrue(result["compromise"]["acceptable_stability"])

    def test_dq_equality_satisfies_c1(self):
        result = custom_calculate([[0], [.5], [1]])
        self.assertEqual(result["compromise"]["gap"], .5)
        self.assertEqual(result["compromise"]["dq"], .5)
        self.assertTrue(result["compromise"]["acceptable_advantage"])
        self.assertEqual(result["compromise"]["ids"], [1])

    def test_failed_c1_set_uses_strict_dq_boundary(self):
        result = custom_calculate([[0], [.1], [1 / 3], [1]])
        self.assertFalse(result["compromise"]["acceptable_advantage"])
        self.assertEqual(result["compromise"]["ids"], [1, 2])
        self.assertNotIn(3, result["compromise"]["ids"])

    def test_compromise_set_includes_every_close_alternative(self):
        result = custom_calculate([[0], [.02], [.03], [.04], [1]])
        self.assertEqual(result["compromise"]["ids"], [1, 2, 3, 4])
        self.assertEqual(result["compromise"]["dq"], .25)

    def test_v_boundaries_select_s_or_r_strategy(self):
        matrix = [[1, 0, 0], [.9, .9, .9], [.93, .06, .06], [1, 1, 1], [0, 1, 1]]
        at_zero, at_one = custom_calculate(matrix, v=0), custom_calculate(matrix, v=1)
        self.assertEqual(at_zero["rankings"]["q"], at_zero["rankings"]["r"])
        self.assertEqual(at_one["rankings"]["q"], at_one["rankings"]["s"])
        self.assertEqual(at_zero["ranking"][0]["id"], 2)
        self.assertEqual(at_one["ranking"][0]["id"], 1)

    def test_invalid_v_is_rejected(self):
        for value in [-.001, 1.001, float("nan"), float("inf"), -float("inf"), "0.5", True, False, [], object()]:
            with self.subTest(v=value):
                with self.assertRaises(ValueError):
                    calculate_vikor(self.alternatives, self.preferences, value)

    def test_scaled_weights_and_input_order_preserve_calculation(self):
        expected = calculate_vikor(self.alternatives, self.preferences)
        scaled = [{**item, "weight": item["weight"] * 17} for item in self.preferences]
        actual = calculate_vikor(list(reversed(self.alternatives)), list(reversed(scaled)))
        self.assertEqual(expected["ranking"], actual["ranking"])
        self.assertEqual(expected["rankings"], actual["rankings"])
        self.assertEqual(expected["compromise"], actual["compromise"])
        self.assertAlmostEqual(math.fsum(item["normalized_weight"] for item in actual["criteria"]), 1)

    def test_large_finite_weights_and_values_do_not_overflow(self):
        ordinary = calculate_vikor(self.alternatives, self.preferences)
        huge_weights = calculate_vikor(self.alternatives, make_preferences(rent=1e308, footfall=1e308))
        self.assertEqual(huge_weights["ranking"], ordinary["ranking"])
        result = custom_calculate([[-1e308], [0], [1e308]])
        self.assertEqual([by_id(result)[i]["q"] for i in [1, 2, 3]], [0, .5, 1])
        json.dumps(result, allow_nan=False)

    def test_units_do_not_change_range_normalized_result(self):
        expected = calculate_vikor(self.alternatives, self.preferences)
        alternatives = [{**item, "rent": item["rent"] * 100} for item in self.alternatives]
        actual = calculate_vikor(alternatives, self.preferences)
        self.assertEqual(actual["ranking"], expected["ranking"])

    def test_equal_q_receive_competition_ranks_and_deterministic_order(self):
        result = custom_calculate([[0], [0], [1]], ids=["B", "A", "C"])
        self.assertEqual(result["rankings"]["q"], ["A", "B", "C"])
        self.assertEqual([row["rank"] for row in result["ranking"]], [1, 1, 3])
        self.assertEqual(result["compromise"]["ids"], ["A", "B"])
        self.assertFalse(result["compromise"]["unique"])
        mixed = custom_calculate([[0], [0], [1]], ids=["1", 1, "C"])
        reversed_mixed = custom_calculate([[1], [0], [0]], ids=["C", 1, "1"])
        self.assertEqual(mixed["ranking"], reversed_mixed["ranking"])

    def test_near_ties_use_absolute_tolerance_without_rounding_values(self):
        result = custom_calculate([[0], [5e-13], [1]])
        rows = by_id(result)
        self.assertNotEqual(rows[1]["q"], rows[2]["q"])
        self.assertEqual((rows[1]["rank"], rows[2]["rank"], rows[3]["rank"]), (1, 1, 3))
        self.assertEqual(rows[2]["s_rank"], 1)
        self.assertEqual(rows[2]["r_rank"], 1)
        separate = custom_calculate([[0], [2e-12], [1]])
        self.assertEqual([row["rank"] for row in separate["ranking"]], [1, 2, 3])

    def test_inputs_and_global_definitions_are_not_mutated_and_json_is_finite(self):
        alternatives, preferences, criteria = custom_problem([[0, 1], [2, 3]])
        before = copy.deepcopy((alternatives, preferences, criteria, CRITERIA))
        result = calculate_vikor(alternatives, preferences, criteria=criteria)
        self.assertEqual((alternatives, preferences, criteria, CRITERIA), before)
        self.assertEqual(json.loads(json.dumps(result, ensure_ascii=False, allow_nan=False)), result)
        self.assertEqual(result["method"], "VIKOR")
        self.assertEqual(result["algorithm_version"], "vikor-v1")

    def test_legacy_q_p_are_ignored_and_not_returned(self):
        legacy = [{**item, "q": float("nan"), "p": -1} for item in self.preferences]
        expected = calculate_vikor(self.alternatives, self.preferences)
        actual = calculate_vikor(self.alternatives, legacy)
        self.assertEqual(actual, expected)
        self.assertTrue(all("q" not in item and "p" not in item for item in CRITERIA))
        prepared = _prepare_criteria(legacy)
        self.assertTrue(all("q" not in item and "p" not in item for item in prepared))
        self.assertEqual([item["weight"] for item in prepared], [1, 0, 1, 0, 0, 0])

    def test_invalid_preference_configuration_is_rejected(self):
        invalid = []
        for value in [-1, float("nan"), float("inf"), "1", True, None, []]:
            preferences = copy.deepcopy(self.preferences)
            preferences[0]["weight"] = value
            invalid.append(preferences)
        missing_weight = copy.deepcopy(self.preferences)
        del missing_weight[0]["weight"]
        invalid.extend([
            make_preferences(), self.preferences[:-1], self.preferences + [self.preferences[0]],
            [{**self.preferences[0], "key": "unknown"}] + self.preferences[1:],
            [{**self.preferences[0], "key": []}] + self.preferences[1:],
            missing_weight, "not a list", None, [None] + self.preferences[1:],
        ])
        for preferences in invalid:
            with self.subTest(preferences=preferences):
                with self.assertRaises(ValueError):
                    calculate_vikor(self.alternatives, preferences)

    def test_invalid_alternatives_are_rejected(self):
        invalid = [[], self.alternatives[:1], "not a list", None, [None, self.alternatives[1]]]
        for field, value in [
            ("id", "B"), ("id", None), ("id", ""), ("id", " "), ("id", True), ("id", []),
            ("name", ""), ("name", 1), ("rent", float("nan")), ("rent", float("inf")),
            ("rent", "10"), ("rent", True), ("footfall", None),
        ]:
            alternatives = copy.deepcopy(self.alternatives)
            alternatives[0][field] = value
            invalid.append(alternatives)
        alternatives = copy.deepcopy(self.alternatives)
        del alternatives[0]["footfall"]
        invalid.append(alternatives)
        for alternatives in invalid:
            with self.subTest(alternatives=alternatives):
                with self.assertRaises(ValueError):
                    calculate_vikor(alternatives, self.preferences)

    def test_invalid_custom_criterion_definitions_are_rejected(self):
        alternatives, preferences, criteria = custom_problem([[0], [1]])
        for definitions in [[], "invalid", [None], [criteria[0], criteria[0]], [{"key": "", "direction": "min"}], [{"key": "id", "direction": "min"}], [{"key": "name", "direction": "min"}], [{"key": "c0", "direction": "sideways"}], [{"key": "c0", "direction": "min", "unit": 5}]]:
            with self.subTest(criteria=definitions):
                with self.assertRaises(ValueError):
                    calculate_vikor(alternatives, preferences, criteria=definitions)


if __name__ == "__main__":
    unittest.main()
