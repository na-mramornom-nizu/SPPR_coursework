import math

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone


def default_preferences():
    from .domain import CRITERIA

    return [{key: criterion[key] for key in ("key", "weight")} for criterion in CRITERIA]


class OwnedRecord(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    updated_at = models.DateTimeField("Изменено", auto_now=True)

    class Meta:
        abstract = True


class Premise(OwnedRecord):
    name = models.CharField("Название", max_length=160)
    city = models.CharField("Город", max_length=100)
    district = models.CharField("Район", max_length=100)
    address = models.CharField("Адрес", max_length=250)
    area = models.DecimalField(
        "Площадь, м²", max_digits=9, decimal_places=2, validators=[MinValueValidator(1)]
    )
    floor = models.IntegerField(
        "Этаж (1 — первый, 0 — цокольный)",
        default=1,
        validators=[MinValueValidator(-5), MaxValueValidator(100)],
    )
    separate_entrance = models.BooleanField("Отдельный вход", default=True)
    step_free = models.BooleanField("Вход без ступеней или с доступным пандусом", default=False)
    open_hour = models.PositiveSmallIntegerField(
        "Доступ с, час", default=8, validators=[MaxValueValidator(23)]
    )
    close_hour = models.PositiveSmallIntegerField(
        "Доступ до, час", default=22, validators=[MinValueValidator(1), MaxValueValidator(24)]
    )
    rent = models.DecimalField(
        "Аренда, руб./месяц", max_digits=12, decimal_places=2, validators=[MinValueValidator(0)]
    )
    renovation = models.DecimalField(
        "Подготовка помещения, руб.",
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    footfall = models.PositiveIntegerField("Средний пешеходный поток, чел./день")
    population = models.PositiveIntegerField("Население в зоне доступности, чел.")
    competitors = models.PositiveIntegerField("Конкурирующие ПВЗ в заданном радиусе")
    accessibility = models.PositiveSmallIntegerField(
        "Удобство входа, баллы от 1 до 5", validators=[MinValueValidator(1), MaxValueValidator(5)]
    )
    catchment_radius_m = models.PositiveIntegerField(
        "Радиус зоны населения, м", default=1000, validators=[MinValueValidator(1)]
    )
    competitor_radius_m = models.PositiveIntegerField(
        "Радиус учёта конкурентов, м", default=500, validators=[MinValueValidator(1)]
    )
    period_start = models.DateField("Начало периода измерения потока")
    period_end = models.DateField("Конец периода измерения потока")
    data_source = models.TextField(
        "Источники показателей",
        help_text="Укажите источники для всех шести критериев. Если источник общий, достаточно одной записи.",
    )
    observed_on = models.DateField("Дата оценки показателей", default=timezone.localdate)
    description = models.TextField("Описание и примечания", blank=True)
    is_demo = models.BooleanField("Учебные данные", default=False)
    demo_key = models.CharField(max_length=40, blank=True, editable=False)

    class Meta:
        ordering = ["name", "pk"]
        verbose_name = "Помещение"
        verbose_name_plural = "Помещения"
        constraints = [
            models.CheckConstraint(
                condition=Q(close_hour__gt=F("open_hour")), name="premise_valid_access_hours"
            ),
            models.CheckConstraint(
                condition=Q(period_end__gte=F("period_start")), name="premise_valid_period"
            ),
            models.CheckConstraint(
                condition=Q(accessibility__gte=1, accessibility__lte=5),
                name="premise_accessibility_range",
            ),
            models.CheckConstraint(
                condition=Q(rent__gte=0, renovation__gte=0, area__gte=1),
                name="premise_nonnegative_costs",
            ),
            models.UniqueConstraint(
                fields=["owner", "demo_key"],
                condition=~Q(demo_key=""),
                name="unique_owner_demo_premise",
            ),
        ]

    def clean(self):
        errors = {}
        if (
            self.open_hour is not None
            and self.close_hour is not None
            and self.open_hour >= self.close_hour
        ):
            errors["close_hour"] = (
                "Время окончания доступа должно быть позже начала в пределах суток."
            )
        if self.period_start and self.period_end and self.period_start > self.period_end:
            errors["period_end"] = "Конец периода не может быть раньше начала."
        if self.period_end and self.observed_on and self.observed_on < self.period_end:
            errors["observed_on"] = "Дата оценки не может быть раньше окончания измерений."
        if errors:
            raise ValidationError(errors)

    def get_absolute_url(self):
        return reverse("selection:premise_detail", args=[self.pk])

    def __str__(self):
        return self.name


class Scenario(OwnedRecord):
    name = models.CharField("Название сценария", max_length=160)
    city = models.CharField("Город", max_length=100, default="Санкт-Петербург")
    district = models.CharField(
        "Район",
        max_length=100,
        blank=True,
        help_text="Оставьте пустым, чтобы рассматривать все районы города.",
    )
    max_rent = models.DecimalField(
        "Максимальная аренда, руб./месяц",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        default=100000,
    )
    max_renovation = models.DecimalField(
        "Бюджет подготовки, руб.",
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(0)],
        default=450000,
    )
    min_area = models.DecimalField(
        "Минимальная площадь, м²",
        max_digits=9,
        decimal_places=2,
        validators=[MinValueValidator(1)],
        default=40,
    )
    max_area = models.DecimalField(
        "Максимальная площадь, м²",
        max_digits=9,
        decimal_places=2,
        validators=[MinValueValidator(1)],
        blank=True,
        null=True,
    )
    required_floor = models.IntegerField(
        "Требуемый этаж (1 — первый, 0 — цокольный)",
        blank=True,
        null=True,
        validators=[MinValueValidator(-5), MaxValueValidator(100)],
        help_text="Пустое поле — любой этаж.",
    )
    require_separate_entrance = models.BooleanField("Обязателен отдельный вход", default=True)
    require_step_free = models.BooleanField(
        "Обязателен вход без ступеней или доступный пандус", default=False
    )
    required_open_hour = models.PositiveSmallIntegerField(
        "Требуется доступ с, час", default=9, validators=[MaxValueValidator(23)]
    )
    required_close_hour = models.PositiveSmallIntegerField(
        "Требуется доступ до, час",
        default=21,
        validators=[MinValueValidator(1), MaxValueValidator(24)],
    )
    catchment_radius_m = models.PositiveIntegerField(
        "Единый радиус зоны населения, м", default=1000, validators=[MinValueValidator(1)]
    )
    competitor_radius_m = models.PositiveIntegerField(
        "Единый радиус учёта конкурентов, м", default=500, validators=[MinValueValidator(1)]
    )
    period_start = models.DateField("Единое начало периода измерения потока")
    period_end = models.DateField("Единый конец периода измерения потока")
    preferences = models.JSONField("Настройки критериев", default=default_preferences)
    vikor_v = models.FloatField(
        "Баланс VIKOR (v)",
        default=7 / 12,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
        help_text=(
            "Число от 0 до 1: вес суммарного отставания по всем критериям. "
            "Оставшаяся доля учитывает наибольшее отставание по одному критерию. "
            "По умолчанию — 7/12."
        ),
    )
    is_demo = models.BooleanField("Учебный сценарий", default=False)
    demo_key = models.CharField(max_length=40, blank=True, editable=False)

    class Meta:
        ordering = ["-updated_at", "-pk"]
        verbose_name = "Сценарий"
        verbose_name_plural = "Сценарии"
        constraints = [
            models.CheckConstraint(
                condition=Q(required_close_hour__gt=F("required_open_hour")),
                name="scenario_valid_access_hours",
            ),
            models.CheckConstraint(
                condition=Q(period_end__gte=F("period_start")), name="scenario_valid_period"
            ),
            models.CheckConstraint(
                condition=Q(max_area__isnull=True) | Q(max_area__gte=F("min_area")),
                name="scenario_valid_area",
            ),
            models.CheckConstraint(
                condition=Q(max_rent__gte=0, max_renovation__gte=0, min_area__gte=1),
                name="scenario_nonnegative_costs",
            ),
            models.UniqueConstraint(
                fields=["owner", "demo_key"],
                condition=~Q(demo_key=""),
                name="unique_owner_demo_scenario",
            ),
        ]

    def clean(self):
        from .domain import CRITERIA

        errors = {}
        if (
            self.min_area is not None
            and self.max_area is not None
            and self.min_area > self.max_area
        ):
            errors["max_area"] = "Максимальная площадь должна быть не меньше минимальной."
        if (
            self.required_open_hour is not None
            and self.required_close_hour is not None
            and self.required_open_hour >= self.required_close_hour
        ):
            errors["required_close_hour"] = (
                "Окончание доступа должно быть позже начала в пределах суток."
            )
        if self.period_start and self.period_end and self.period_start > self.period_end:
            errors["period_end"] = "Конец периода не может быть раньше начала."
        try:
            if not math.isfinite(self.vikor_v) or not 0 <= self.vikor_v <= 1:
                raise ValueError
        except (ValueError, TypeError, OverflowError):
            errors["vikor_v"] = "Введите конечное число от 0 до 1."
        try:
            if not isinstance(self.preferences, list) or len(self.preferences) != len(CRITERIA):
                raise ValueError
            required_keys = {criterion["key"] for criterion in CRITERIA}
            if {item["key"] for item in self.preferences} != required_keys:
                raise ValueError
            total = 0.0
            for item in self.preferences:
                if isinstance(item["weight"], (bool, str, bytes)):
                    raise ValueError
                weight = float(item["weight"])
                if not math.isfinite(weight) or weight < 0:
                    raise ValueError
                total += weight
            if total <= 0:
                raise ValueError
        except (ValueError, TypeError, KeyError, OverflowError):
            errors["preferences"] = (
                "Нужны шесть критериев: веса — конечные неотрицательные числа, хотя бы один положителен."
            )
        if errors:
            raise ValidationError(errors)

    def get_absolute_url(self):
        return reverse("selection:scenario_detail", args=[self.pk])

    def __str__(self):
        return self.name


class Calculation(models.Model):
    class Status(models.TextChoices):
        READY = "ready", "Рейтинг рассчитан"
        INSUFFICIENT = "insufficient", "Недостаточно помещений"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    scenario = models.ForeignKey(
        Scenario, on_delete=models.SET_NULL, null=True, related_name="calculations"
    )
    scenario_name = models.CharField("Сценарий", max_length=160)
    scenario_snapshot = models.JSONField("Условия на момент расчёта")
    premises_snapshot = models.JSONField("Допущенные помещения")
    excluded = models.JSONField("Исключённые помещения", default=list)
    result = models.JSONField("Результат", default=dict)
    status = models.CharField("Статус", max_length=20, choices=Status.choices)
    algorithm_version = models.CharField(
        "Версия алгоритма", max_length=80, default="vikor-v1"
    )
    created_at = models.DateTimeField("Выполнено", auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Расчёт"
        verbose_name_plural = "Расчёты"

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            raise ValidationError("Сохранённый расчёт неизменяем. Выполните новый расчёт.")
        return super().save(*args, **kwargs)

    @property
    def eligible_count(self):
        return len(self.premises_snapshot)

    @property
    def excluded_count(self):
        return len(self.excluded)

    @property
    def is_vikor(self):
        return self.algorithm_version.startswith("vikor-")

    def get_absolute_url(self):
        return reverse("selection:result_detail", args=[self.pk])

    def __str__(self):
        return f"{self.scenario_name} — расчёт {self.pk}"


class AuditEvent(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    event_type = models.CharField(max_length=60)
    payload = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Событие"
        verbose_name_plural = "События"
