import copy
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.forms.models import model_to_dict
from django.test import Client, TestCase
from django.urls import reverse

from selection.domain import ALGORITHM_VERSION, CRITERIA, DEFAULT_V
from selection.forms import PremiseForm, ScenarioForm
from selection.models import AuditEvent, Calculation, Premise, Scenario
from selection.services import (
    criterion_preferences,
    delete_scenario,
    exclusion_reasons,
    run_calculation,
    save_scenario,
    seed_for_user,
    select_premises,
)
from selection.views import safe_csv_cell


class ServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="owner", password="test-only-owner-password"
        )
        cls.other = get_user_model().objects.create_user(
            username="other", password="test-only-other-password"
        )
        cls.scenario = seed_for_user(cls.user)["scenario"]
        cls.other_scenario = seed_for_user(cls.other)["scenario"]

    def setUp(self):
        self.client.force_login(self.user)

    def scenario_form_data(self, scenario=None):
        scenario = scenario or self.scenario
        data = model_to_dict(scenario, exclude=["owner", "preferences", "demo_key", "is_demo"])
        for criterion in scenario.preferences:
            data[f"{criterion['key']}_weight"] = criterion["weight"]
        return data

    def test_demo_is_idempotent_and_does_not_replace_edits(self):
        premise = Premise.objects.get(owner=self.user, demo_key="north")
        premise.rent = Decimal("70001")
        premise.save()
        result = seed_for_user(self.user)
        premise.refresh_from_db()
        self.assertEqual(result["premises_created"], 0)
        self.assertEqual(premise.rent, Decimal("70001"))
        self.assertEqual(Premise.objects.filter(owner=self.user).count(), 10)
        self.assertEqual(Scenario.objects.filter(owner=self.user).count(), 1)

    def test_required_filters_have_explicit_reasons(self):
        eligible, excluded = select_premises(self.scenario)
        self.assertEqual(len(eligible), 6)
        self.assertEqual(len(excluded), 4)
        all_reasons = {reason for item in excluded for reason in item["reasons"]}
        self.assertIn("Аренда превышает лимит", all_reasons)
        self.assertIn("Подготовка превышает бюджет", all_reasons)
        self.assertIn("Нет отдельного входа", all_reasons)
        self.assertIn("Не соответствует требуемому этажу", all_reasons)
        own_ids = set(Premise.objects.filter(owner=self.user).values_list("id", flat=True))
        self.assertEqual({item["id"] for item in eligible + excluded}, own_ids)

    def test_comparability_and_city_are_checked_before_ranking(self):
        premise = Premise.objects.get(owner=self.user, demo_key="north")
        premise.city = "  САНКТ-ПЕТЕРБУРГ "
        self.assertEqual(exclusion_reasons(premise, self.scenario), [])
        premise.catchment_radius_m = 800
        premise.competitor_radius_m = 1000
        premise.period_start += timedelta(days=1)
        reasons = exclusion_reasons(premise, self.scenario)
        self.assertEqual(len(reasons), 3)
        self.assertIn("Несопоставимый радиус зоны населения", reasons)
        self.assertIn("Несопоставимый радиус учёта конкурентов", reasons)
        self.assertIn("Другой период измерения потока", reasons)

    def test_calculation_is_snapshot_and_is_not_changed_by_edits_or_deletions(self):
        calculation = run_calculation(self.scenario, self.user)
        snapshot = copy.deepcopy(calculation.premises_snapshot)
        result = copy.deepcopy(calculation.result)
        premise = Premise.objects.get(pk=snapshot[0]["id"])
        premise.rent = Decimal("999999")
        premise.name = "Изменено после расчёта"
        premise.save()
        premise.delete()
        delete_scenario(self.scenario)
        calculation.refresh_from_db()
        self.assertIsNone(calculation.scenario_id)
        self.assertEqual(calculation.premises_snapshot, snapshot)
        self.assertEqual(calculation.result, result)
        self.assertEqual(calculation.eligible_count, 6)
        self.assertEqual(calculation.excluded_count, 4)
        self.assertTrue(
            AuditEvent.objects.filter(owner=self.user, event_type="CalculationCompleted").exists()
        )
        with self.assertRaises(ValidationError):
            calculation.save()

    def test_no_candidates_produces_saved_explanation(self):
        self.scenario.max_rent = 0
        self.scenario.save()
        calculation = run_calculation(self.scenario, self.user)
        self.assertEqual(calculation.status, Calculation.Status.INSUFFICIENT)
        self.assertEqual(calculation.result["ranking"], [])
        self.assertEqual(len(calculation.excluded), 10)

    def test_one_candidate_is_not_presented_as_comparative_winner(self):
        self.scenario.max_rent = 47000
        self.scenario.save()
        calculation = run_calculation(self.scenario, self.user)
        self.assertEqual(calculation.status, Calculation.Status.INSUFFICIENT)
        self.assertEqual(calculation.eligible_count, 1)
        self.assertEqual(calculation.result["ranking"], [])

    def test_large_finite_weights_remain_normalized_in_preview_and_insufficient_result(self):
        for criterion in self.scenario.preferences:
            criterion["weight"] = 1e308
        preview = criterion_preferences(self.scenario.preferences)
        self.assertAlmostEqual(sum(item["normalized_weight"] for item in preview), 1.0)
        self.scenario.max_rent = 0
        self.scenario.save()
        calculation = run_calculation(self.scenario, self.user)
        self.assertEqual(calculation.status, Calculation.Status.INSUFFICIENT)
        self.assertAlmostEqual(
            sum(item["normalized_weight"] for item in calculation.result["criteria"]), 1.0
        )

    def test_vikor_parameter_and_all_zero_weight_validation(self):
        data = self.scenario_form_data()
        data["vikor_v"] = 1.01
        form = ScenarioForm(data, instance=self.scenario)
        self.assertFalse(form.is_valid())
        self.assertIn("vikor_v", form.errors)
        data = self.scenario_form_data()
        for criterion in CRITERIA:
            data[f"{criterion['key']}_weight"] = 0
        form = ScenarioForm(data, instance=self.scenario)
        self.assertFalse(form.is_valid())
        self.assertIn("Хотя бы один", str(form.non_field_errors()))

    def test_valid_settings_are_saved_and_emit_domain_event(self):
        data = self.scenario_form_data()
        data["rent_weight"] = 40
        form = ScenarioForm(data, instance=self.scenario)
        self.assertTrue(form.is_valid(), form.errors.as_json())
        saved = save_scenario(form, self.user)
        self.assertEqual(
            next(item["weight"] for item in saved.preferences if item["key"] == "rent"), 40
        )
        self.assertTrue(
            AuditEvent.objects.filter(
                event_type="ScenarioChanged", payload__action="updated"
            ).exists()
        )

    def test_date_and_access_ranges_are_validated(self):
        premise = Premise.objects.get(owner=self.user, demo_key="north")
        data = model_to_dict(premise, exclude=["owner", "demo_key"])
        data["close_hour"] = data["open_hour"]
        data["period_end"] = data["period_start"] - timedelta(days=1)
        form = PremiseForm(data, instance=premise)
        self.assertFalse(form.is_valid())
        self.assertIn("close_hour", form.errors)
        self.assertIn("period_end", form.errors)

    def test_owner_isolation_for_all_detail_and_mutation_routes(self):
        other_premise = Premise.objects.filter(owner=self.other).first()
        other_result = run_calculation(self.other_scenario, self.other)
        objects = {
            "premise_detail": other_premise,
            "premise_update": other_premise,
            "premise_delete": other_premise,
            "scenario_detail": self.other_scenario,
            "scenario_update": self.other_scenario,
            "scenario_delete": self.other_scenario,
            "result_detail": other_result,
            "result_csv": other_result,
        }
        for route, obj in objects.items():
            with self.subTest(route=route):
                self.assertEqual(
                    self.client.get(reverse(f"selection:{route}", args=[obj.pk])).status_code, 404
                )
        self.assertEqual(
            self.client.post(
                reverse("selection:calculate", args=[self.other_scenario.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("selection:premise_delete", args=[other_premise.pk])
            ).status_code,
            404,
        )
        with self.assertRaises(Scenario.DoesNotExist):
            run_calculation(self.other_scenario, self.user)

    def test_calculation_and_demo_require_post_and_csrf(self):
        url = reverse("selection:calculate", args=[self.scenario.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.get(reverse("selection:demo")).status_code, 405)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        response = self.client.post(url)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Calculation.objects.filter(owner=self.user).count(), 1)

    def test_authentication_required(self):
        self.client.logout()
        for route in ("dashboard", "premises", "scenarios", "results"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(f"selection:{route}")).status_code, 302)

    def test_catalog_preview_selection_is_limited_to_owned_filtered_premises(self):
        url = reverse("selection:premises")
        own = Premise.objects.get(owner=self.user, demo_key="north")
        other = Premise.objects.filter(owner=self.other).first()
        response = self.client.get(url, {"selected": own.pk})
        self.assertEqual(response.context["selected_premise"].pk, own.pk)
        expected_ids = set(Premise.objects.filter(owner=self.user).values_list("id", flat=True))
        self.assertEqual({item["id"] for item in response.context["preview_data"]}, expected_ids)
        for selected in (str(other.pk), "invalid", "9999999999999999999999"):
            with self.subTest(selected=selected):
                response = self.client.get(url, {"selected": selected, "q": "север"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["selected_premise"].pk, own.pk)
                self.assertEqual(
                    [item["id"] for item in response.context["preview_data"]], [own.pk]
                )

    def test_empty_catalog_filter_does_not_retain_a_selected_preview(self):
        own = Premise.objects.filter(owner=self.user).first()
        response = self.client.get(
            reverse("selection:premises"), {"q": "несуществующее помещение", "selected": own.pk}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["selected_premise"])
        self.assertEqual(response.context["preview_data"], [])
        self.assertNotContains(response, 'id="premise-preview"')

    def test_catalog_cyrillic_search_is_case_insensitive(self):
        url = reverse("selection:premises")
        response = self.client.get(url, {"q": "север"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item.name for item in response.context["premises"]], ["Северный квартал"])
        response = self.client.get(url, {"q": "ПРОСПЕКТ"})
        names = {item.name for item in response.context["premises"]}
        self.assertEqual(
            names, {"Северный квартал", "Тихий проспект", "Пересечение улиц", "Второй этаж"}
        )
        self.assertTrue(all(item.owner_id == self.user.pk for item in response.context["premises"]))

    def test_catalog_city_filter_uses_unicode_casefold(self):
        url = reverse("selection:premises")
        response = self.client.get(url, {"city": "санкт-петербург", "q": "СЕВЕР"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item.name for item in response.context["premises"]], ["Северный квартал"])
        self.assertEqual(response.context["city"], "Санкт-Петербург")
        response = self.client.get(url, {"city": "САНКТ-ПЕТЕРБУРГ"})
        self.assertEqual(len(response.context["premises"]), 10)
        self.assertTrue(all(item.owner_id == self.user.pk for item in response.context["premises"]))

    def test_catalog_scenario_history_and_pairwise_pages_render(self):
        premise = Premise.objects.filter(owner=self.user).first()
        calculation = run_calculation(self.scenario, self.user)
        routes = [
            ("dashboard", []),
            ("premises", []),
            ("premise_create", []),
            ("premise_detail", [premise.pk]),
            ("premise_update", [premise.pk]),
            ("premise_delete", [premise.pk]),
            ("scenarios", []),
            ("scenario_create", []),
            ("scenario_detail", [self.scenario.pk]),
            ("scenario_update", [self.scenario.pk]),
            ("scenario_delete", [self.scenario.pk]),
            ("results", []),
            ("result_detail", [calculation.pk]),
        ]
        for route, arguments in routes:
            with self.subTest(route=route):
                response = self.client.get(reverse(f"selection:{route}", args=arguments))
                self.assertEqual(response.status_code, 200)
        first, second = calculation.result["ranking"][:2]
        response = self.client.get(
            reverse("selection:result_detail", args=[calculation.pk]),
            {"a": second["id"], "b": first["id"]},
        )
        self.assertEqual(response.context["pair_a"], second["id"])
        self.assertEqual(response.context["pair_a_name"], second["name"])
        self.assertEqual(len(response.context["pair_criteria"]), 6)

    def test_scenario_edit_post_changes_preferences_then_new_calculation(self):
        old_result = run_calculation(self.scenario, self.user)
        data = self.scenario_form_data()
        data["rent_weight"] = 80
        response = self.client.post(
            reverse("selection:scenario_update", args=[self.scenario.pk]), data
        )
        self.assertEqual(response.status_code, 302)
        self.scenario.refresh_from_db()
        new_result = run_calculation(self.scenario, self.user)
        self.assertNotEqual(
            new_result.scenario_snapshot["preferences"], old_result.scenario_snapshot["preferences"]
        )
        self.assertEqual(len(new_result.result["ranking"]), 6)

    def test_csv_export_contains_saved_values_and_neutralizes_formulas(self):
        premise = Premise.objects.get(owner=self.user, demo_key="north")
        premise.name = "=HYPERLINK(1)"
        premise.save()
        calculation = run_calculation(self.scenario, self.user)
        response = self.client.get(reverse("selection:result_csv", args=[calculation.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        content = response.content.decode("utf-8-sig")
        self.assertIn("'=HYPERLINK(1)", content)
        self.assertIn("Нормированный вес", content)
        self.assertIn("Исключённые помещения", content)
        self.assertEqual(safe_csv_cell(-0.5), -0.5)
        self.assertEqual(safe_csv_cell(" +SUM(1,2)"), "' +SUM(1,2)")
        self.assertIn("VIKOR", content)
        self.assertIn("Компромиссный вариант", content)
        self.assertNotIn("Phi+", content)

    def test_vikor_result_explains_all_three_scores_and_compromise(self):
        calculation = run_calculation(self.scenario, self.user)
        self.assertEqual(calculation.algorithm_version, ALGORITHM_VERSION)
        self.assertTrue(calculation.is_vikor)
        self.assertAlmostEqual(calculation.result["v"], DEFAULT_V)
        self.assertAlmostEqual(calculation.scenario_snapshot["vikor_v"], DEFAULT_V)
        response = self.client.get(calculation.get_absolute_url())
        self.assertTemplateUsed(response, "selection/result_detail_vikor.html")
        self.assertEqual(len(response.context["ranking"]), 6)
        self.assertEqual(len(response.context["rankings_s"]), 6)
        self.assertEqual(len(response.context["rankings_r"]), 6)
        self.assertEqual(
            {row["id"] for row in response.context["compromise_rows"]},
            set(calculation.result["compromise"]["ids"]),
        )
        self.assertContains(response, "VIKOR")
        self.assertNotContains(response, "Φ+")
        self.assertNotContains(response, "Матрица попарных предпочтений")

    def test_form_has_only_weights_and_v_and_accepts_old_preferences(self):
        thresholds = {"q": 1, "p": 5}
        self.scenario.preferences = [
            {**criterion, **thresholds} for criterion in self.scenario.preferences
        ]
        self.scenario.save()
        form = ScenarioForm(instance=self.scenario)
        self.assertIn("vikor_v", form.fields)
        self.assertNotIn("vikor_v", form.regular_field_names)
        self.assertNotIn("rent_q", form.fields)
        self.assertNotIn("rent_p", form.fields)
        calculation = run_calculation(self.scenario, self.user)
        self.assertTrue(calculation.is_vikor)
        self.assertTrue(all("q" not in item and "p" not in item for item in calculation.result["criteria"]))
        data = self.scenario_form_data()
        data["vikor_v"] = 0.25
        form = ScenarioForm(data, instance=self.scenario)
        self.assertTrue(form.is_valid(), form.errors.as_json())
        saved = save_scenario(form, self.user)
        self.assertAlmostEqual(saved.vikor_v, 0.25)
        self.assertTrue(all(set(item) == {"key", "weight"} for item in saved.preferences))

    def test_v_is_saved_in_history_and_does_not_change_old_calculation(self):
        first = run_calculation(self.scenario, self.user)
        snapshot = copy.deepcopy(first.scenario_snapshot)
        result = copy.deepcopy(first.result)
        self.scenario.vikor_v = 0.0
        self.scenario.save()
        second = run_calculation(self.scenario, self.user)
        first.refresh_from_db()
        self.assertEqual(first.scenario_snapshot, snapshot)
        self.assertEqual(first.result, result)
        self.assertEqual(second.result["v"], 0.0)
        self.assertNotEqual(first.result["v"], second.result["v"])

    def test_comparison_rejects_foreign_or_identical_selection(self):
        calculation = run_calculation(self.scenario, self.user)
        foreign = Premise.objects.filter(owner=self.other).first()
        response = self.client.get(calculation.get_absolute_url(), {"a": foreign.pk, "b": "invalid"})
        allowed = {row["id"] for row in calculation.result["ranking"]}
        self.assertIn(response.context["pair_a"], allowed)
        self.assertIn(response.context["pair_b"], allowed)
        identity = calculation.result["ranking"][0]["id"]
        response = self.client.get(calculation.get_absolute_url(), {"a": identity, "b": identity})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["pair_criteria"], [])

    def test_legacy_promethee_result_and_export_remain_readable(self):
        current = run_calculation(self.scenario, self.user)
        snapshots = copy.deepcopy(current.premises_snapshot[:2])
        first, second = [item["id"] for item in snapshots]
        legacy_preferences = [
            {**item, "q": 0, "p": 1} for item in criterion_preferences(self.scenario.preferences)
        ]
        legacy_result = {
            "ranking": [
                {"id": first, "name": snapshots[0]["name"], "rank": 1, "phi_plus": 0.5, "phi_minus": 0.2, "phi": 0.3},
                {"id": second, "name": snapshots[1]["name"], "rank": 2, "phi_plus": 0.2, "phi_minus": 0.5, "phi": -0.3},
            ],
            "ids": [first, second],
            "matrix": [[0.0, 0.5], [0.2, 0.0]],
            "criteria": legacy_preferences,
            "pairwise": [],
        }
        snapshot = {key: value for key, value in current.scenario_snapshot.items() if key != "vikor_v"}
        legacy = Calculation.objects.create(
            owner=self.user,
            scenario=self.scenario,
            scenario_name="Сохранённый сценарий",
            scenario_snapshot=snapshot,
            premises_snapshot=snapshots,
            excluded=current.excluded,
            result=legacy_result,
            status=Calculation.Status.READY,
            algorithm_version="promethee-ii-linear-v1",
        )
        response = self.client.get(legacy.get_absolute_url())
        self.assertTemplateUsed(response, "selection/result_detail.html")
        self.assertContains(response, "PROMETHEE II")
        self.assertContains(response, "Φ+")
        csv_response = self.client.get(reverse("selection:result_csv", args=[legacy.pk]))
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn("Phi+", csv_response.content.decode("utf-8-sig"))
        legacy.refresh_from_db()
        self.assertEqual(legacy.result, legacy_result)
        self.assertEqual(legacy.scenario_snapshot, snapshot)

    def test_invalid_v_is_rejected_by_model_and_form(self):
        for value in (float("nan"), float("inf"), -0.1, 1.1):
            with self.subTest(value=value):
                scenario = copy.deepcopy(self.scenario)
                scenario.vikor_v = value
                with self.assertRaises(ValidationError):
                    scenario.full_clean()
                data = self.scenario_form_data()
                data["vikor_v"] = value
                form = ScenarioForm(data, instance=self.scenario)
                self.assertFalse(form.is_valid())
        for value in (0.0, 1.0):
            data = self.scenario_form_data()
            data["vikor_v"] = value
            form = ScenarioForm(data, instance=self.scenario)
            self.assertTrue(form.is_valid(), form.errors.as_json())
