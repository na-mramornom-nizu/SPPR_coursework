from datetime import date

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class VikorMigrationTests(TransactionTestCase):
    def test_legacy_calculation_and_scenario_settings_survive_migration(self):
        previous = [("selection", "0002_refresh_demo_metadata")]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        try:
            executor.migrate(previous)
            old_apps = executor.loader.project_state(previous).apps
            user = old_apps.get_model("auth", "User").objects.create(username="migration_owner")
            preferences = [
                {"key": key, "weight": weight, "q": q, "p": p}
                for key, weight, q, p in [
                    ("rent", 45, 5000, 20000),
                    ("renovation", 25, 50000, 200000),
                    ("footfall", 10, 100, 500),
                    ("population", 5, 1000, 5000),
                    ("competitors", 10, 1, 4),
                    ("accessibility", 5, 0, 2),
                ]
            ]
            scenario = old_apps.get_model("selection", "Scenario").objects.create(
                owner_id=user.pk,
                name="Сценарий до перехода на VIKOR",
                period_start=date(2026, 10, 26),
                period_end=date(2026, 11, 1),
                preferences=preferences,
            )
            original_snapshot = {"name": scenario.name, "preferences": preferences}
            original_result = {"ranking": [{"id": 12, "phi": 0.37875, "rank": 1}]}
            saved = old_apps.get_model("selection", "Calculation").objects.create(
                owner_id=user.pk,
                scenario_id=scenario.pk,
                scenario_name=scenario.name,
                scenario_snapshot=original_snapshot,
                premises_snapshot=[],
                result=original_result,
                status="ready",
            )
            self.assertEqual(saved.algorithm_version, "promethee-ii-linear-v1")
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            new_apps = executor.loader.project_state(latest).apps
            restored = new_apps.get_model("selection", "Calculation").objects.get(pk=saved.pk)
            updated_scenario = new_apps.get_model("selection", "Scenario").objects.get(pk=scenario.pk)
            self.assertEqual(restored.result, original_result)
            self.assertEqual(restored.scenario_snapshot, original_snapshot)
            self.assertEqual(restored.algorithm_version, "promethee-ii-linear-v1")
            self.assertEqual(updated_scenario.preferences, preferences)
            self.assertAlmostEqual(updated_scenario.vikor_v, 7 / 12)
            field = new_apps.get_model("selection", "Calculation")._meta.get_field("algorithm_version")
            self.assertEqual(field.get_default(), "vikor-v1")
        finally:
            MigrationExecutor(connection).migrate(latest)
