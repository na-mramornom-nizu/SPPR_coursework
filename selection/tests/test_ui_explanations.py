import copy

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from selection.services import run_calculation, seed_for_user


class VikorExplanationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("ui_reader")
        cls.scenario = seed_for_user(cls.user)["scenario"]

    def setUp(self):
        self.client.force_login(self.user)

    def test_guide_is_available_before_registration_and_explains_both_conditions(self):
        self.client.logout()
        response = self.client.get(reverse("selection:guide"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Приемлемое преимущество")
        self.assertContains(response, "Приемлемая устойчивость принятия решения")
        self.assertContains(response, "i обозначает помещение, j — критерий")
        self.assertContains(response, "не означает 20% качества")
        self.assertNotContains(response, self.scenario.name)

    def test_worked_example_and_criterion_trace_use_saved_calculation(self):
        calculation = run_calculation(self.scenario, self.user)
        original_result = copy.deepcopy(calculation.result)
        self.scenario.preferences[0]["weight"] = 999
        self.scenario.save()
        response = self.client.get(calculation.get_absolute_url())
        example = response.context["worked_example"]
        expected_gap = (example["best"] - example["value"]) / (example["best"] - example["worst"])
        self.assertAlmostEqual(example["normalized_gap"], expected_gap)
        self.assertAlmostEqual(example["weighted_gap"], expected_gap * example["normalized_weight"])
        self.assertEqual(len(response.context["assessment_rows"]), 6)
        for row in response.context["assessment_rows"]:
            self.assertAlmostEqual(row["s"], sum(item["weighted_gap"] for item in row["criteria"]))
            self.assertAlmostEqual(row["r"], max(item["weighted_gap"] for item in row["criteria"]))
        calculation.refresh_from_db()
        self.assertEqual(calculation.result, original_result)

    def test_worked_example_handles_large_finite_weights_without_infinite_sum(self):
        self.scenario.preferences = [
            {**item, "weight": 1e308} for item in self.scenario.preferences
        ]
        self.scenario.save()
        calculation = run_calculation(self.scenario, self.user)
        response = self.client.get(calculation.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["worked_example"]["weight_total"])
        self.assertAlmostEqual(response.context["worked_example"]["normalized_weight"], 1 / 6)
