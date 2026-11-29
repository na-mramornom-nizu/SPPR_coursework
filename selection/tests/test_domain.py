import copy
import json
import math
import unittest

from selection.domain import CRITERIA, calculate_promethee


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
        {"key": criterion["key"], "weight": weights.get(criterion["key"], 0), "q": 0, "p": 10}
        for criterion in CRITERIA
    ]


class PrometheeTests(unittest.TestCase):
    def setUp(self):
        self.alternatives = [
            make_alternative("A", rent=10, footfall=20),
            make_alternative("B", rent=20, footfall=10),
            make_alternative("C", rent=15, footfall=30),
        ]
        self.preferences = make_preferences(rent=1, footfall=1)

    def test_hand_calculated_matrix_flows_and_ranking(self):
        result = calculate_promethee(self.alternatives, self.preferences)
        expected_matrix = [[0.0, 1.0, 0.25], [0.0, 0.0, 0.0], [0.5, 0.75, 0.0]]
        self.assertEqual(result["matrix"], expected_matrix)
        self.assertEqual(result["ids"], ["A", "B", "C"])
        self.assertEqual([row["id"] for row in result["ranking"]], ["C", "A", "B"])
        expected_flows = {
            "A": (0.625, 0.25, 0.375),
            "B": (0.0, 0.875, -0.875),
            "C": (0.625, 0.125, 0.5),
        }
        for row in result["ranking"]:
            self.assertEqual(
                (row["phi_plus"], row["phi_minus"], row["phi"]),
                expected_flows[row["id"]],
            )
        self.assertAlmostEqual(sum(row["phi"] for row in result["ranking"]), 0.0)
        self.assertEqual([row["rank"] for row in result["ranking"]], [1, 2, 3])

    def test_pairwise_trace_reconstructs_aggregate(self):
        result = calculate_promethee(self.alternatives, self.preferences)
        self.assertEqual(len(result["pairwise"]), 6)
        pair = next(
            pair for pair in result["pairwise"] if pair["a_id"] == "A" and pair["b_id"] == "C"
        )
        rent = next(criterion for criterion in pair["criteria"] if criterion["key"] == "rent")
        self.assertEqual(rent["difference"], 5)
        self.assertEqual(rent["preference"], 0.5)
        self.assertEqual(rent["weighted_preference"], 0.25)
        for pair in result["pairwise"]:
            self.assertEqual(
                math.fsum(item["weighted_preference"] for item in pair["criteria"]),
                pair["preference_index"],
            )

    def test_book_example_matches_table_3_10(self):
        """Papathanasiou/Ploskas, section 3.2.1, pp. 65–72.

        The weights follow code line 58 on p. 72 and Tables 3.8–3.10:
        0.4, 0.3, 0.1, 0.2. Table 3.3 has a 0.4/0.3 typo in column 2.
        Four benefit criteria are mapped to the fixed business keys; negating
        the environmental score converts it to a cost-oriented rent value.
        The remaining two criteria have zero weight. This is an algorithm
        fixture, not example rental data for the service.
        """
        source_values = [
            (8, 7, 2, 1),
            (5, 3, 7, 5),
            (7, 5, 6, 4),
            (9, 9, 7, 3),
            (11, 10, 3, 7),
            (6, 9, 5, 4),
        ]
        alternatives = [
            make_alternative(
                index,
                footfall=investment,
                population=employment,
                accessibility=social,
                rent=-environmental,
            )
            for index, (investment, employment, social, environmental) in enumerate(
                source_values, start=1
            )
        ]
        preferences = make_preferences(footfall=0.4, population=0.3, accessibility=0.1, rent=0.2)
        for preference in preferences:
            preference.update(q=1, p=2)
        expected = [
            (0.28, 0.54, -0.26),
            (0.14, 0.66, -0.52),
            (0.22, 0.44, -0.22),
            (0.52, 0.16, 0.36),
            (0.78, 0.08, 0.70),
            (0.26, 0.32, -0.06),
        ]
        result = calculate_promethee(alternatives, preferences)
        self.assertEqual([row["id"] for row in result["ranking"]], [5, 4, 6, 3, 1, 2])
        for row in result["ranking"]:
            for field, expected_value in zip(
                ("phi_plus", "phi_minus", "phi"), expected[row["id"] - 1]
            ):
                self.assertAlmostEqual(row[field], expected_value, places=12)

    def test_q_and_p_boundaries(self):
        preferences = make_preferences(footfall=1)
        preferences[2].update(q=2, p=6)
        for difference, expected in [(-1, 0), (0, 0), (2, 0), (4, 0.5), (6, 1), (7, 1)]:
            with self.subTest(difference=difference):
                alternatives = [
                    make_alternative("A", footfall=20 + difference),
                    make_alternative("B", footfall=20),
                ]
                result = calculate_promethee(alternatives, preferences)
                self.assertEqual(result["matrix"][0][1], expected)

    def test_lower_cost_is_preferred(self):
        result = calculate_promethee(self.alternatives[:2], make_preferences(rent=1))
        self.assertEqual(result["matrix"], [[0, 1], [0, 0]])
        self.assertEqual(result["ranking"][0]["id"], "A")

    def test_weight_scaling_and_input_order_do_not_change_flows(self):
        expected = calculate_promethee(self.alternatives, self.preferences)
        scaled = [{**item, "weight": item["weight"] * 17} for item in self.preferences]
        actual = calculate_promethee(list(reversed(self.alternatives)), scaled)
        self.assertEqual(expected["ranking"], actual["ranking"])
        self.assertAlmostEqual(sum(item["normalized_weight"] for item in actual["criteria"]), 1)

    def test_unit_conversion_requires_threshold_conversion(self):
        expected = calculate_promethee(self.alternatives, self.preferences)
        alternatives = [{**item, "rent": item["rent"] * 100} for item in self.alternatives]
        preferences = copy.deepcopy(self.preferences)
        preferences[0]["q"] *= 100
        preferences[0]["p"] *= 100
        actual = calculate_promethee(alternatives, preferences)
        self.assertEqual(actual["matrix"], expected["matrix"])
        self.assertEqual(actual["ranking"], expected["ranking"])

    def test_ties_receive_same_rank_without_invented_winner(self):
        alternatives = [make_alternative("B"), make_alternative("A"), make_alternative("C")]
        result = calculate_promethee(alternatives, self.preferences)
        self.assertEqual([row["id"] for row in result["ranking"]], ["A", "B", "C"])
        self.assertEqual([row["rank"] for row in result["ranking"]], [1, 1, 1])
        self.assertTrue(all(row["phi"] == 0 for row in result["ranking"]))

    def test_near_ties_use_declared_tolerance(self):
        result = calculate_promethee(
            [make_alternative("A", footfall=20 + 1e-12), make_alternative("B", footfall=20)],
            make_preferences(footfall=1),
        )
        self.assertEqual([row["rank"] for row in result["ranking"]], [1, 1])

    def test_inputs_are_not_mutated_and_result_is_json_serializable(self):
        before_alternatives = copy.deepcopy(self.alternatives)
        before_preferences = copy.deepcopy(self.preferences)
        result = calculate_promethee(self.alternatives, self.preferences)
        self.assertEqual(self.alternatives, before_alternatives)
        self.assertEqual(self.preferences, before_preferences)
        json.dumps(result, ensure_ascii=False, allow_nan=False)

    def test_large_finite_weights_are_normalized_without_overflow(self):
        result = calculate_promethee(
            self.alternatives, make_preferences(rent=1e308, footfall=1e308)
        )
        self.assertEqual(
            result["matrix"], calculate_promethee(self.alternatives, self.preferences)["matrix"]
        )

    def test_invalid_preference_configuration_is_rejected(self):
        invalid = []
        for field, value in [
            ("weight", -1),
            ("weight", float("nan")),
            ("weight", float("inf")),
            ("q", -1),
            ("q", float("nan")),
            ("p", 0),
            ("p", float("inf")),
            ("weight", "1"),
            ("weight", True),
        ]:
            preferences = copy.deepcopy(self.preferences)
            preferences[0][field] = value
            invalid.append(preferences)
        invalid.extend(
            [
                make_preferences(),
                self.preferences[:-1],
                self.preferences + [self.preferences[0]],
                [{**self.preferences[0], "key": "unknown"}] + self.preferences[1:],
                [{"key": "rent", "weight": 1, "q": 0}] + self.preferences[1:],
                "not a list",
            ]
        )
        for preferences in invalid:
            with self.subTest(preferences=preferences):
                with self.assertRaises(ValueError):
                    calculate_promethee(self.alternatives, preferences)

    def test_invalid_alternatives_are_rejected(self):
        invalid = [[], self.alternatives[:1], "not a list"]
        for field, value in [
            ("id", "B"),
            ("id", None),
            ("id", ""),
            ("id", True),
            ("name", ""),
            ("rent", float("nan")),
            ("rent", float("inf")),
            ("rent", "invalid"),
            ("footfall", None),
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
                    calculate_promethee(alternatives, self.preferences)


if __name__ == "__main__":
    unittest.main()
