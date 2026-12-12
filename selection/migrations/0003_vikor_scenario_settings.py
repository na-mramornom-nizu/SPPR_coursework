import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("selection", "0002_refresh_demo_metadata")]

    operations = [
        migrations.AddField(
            model_name="scenario",
            name="vikor_v",
            field=models.FloatField(
                default=7 / 12,
                help_text=(
                    "Число от 0 до 1: вес суммарного отставания по всем критериям. "
                    "Оставшаяся доля учитывает наибольшее отставание по одному критерию. "
                    "По умолчанию — 7/12."
                ),
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(1),
                ],
                verbose_name="Баланс VIKOR (v)",
            ),
        ),
        migrations.AlterField(
            model_name="calculation",
            name="algorithm_version",
            field=models.CharField(
                default="vikor-v1", max_length=80, verbose_name="Версия алгоритма"
            ),
        ),
    ]
