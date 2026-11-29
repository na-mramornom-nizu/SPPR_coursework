"""Application services: selection rules, immutable calculations and demo data."""

import math
from datetime import date
from decimal import Decimal

from django.db import transaction

from .domain import CRITERIA, calculate_promethee
from .events import CalculationCompleted, ScenarioChanged, dispatch
from .models import Calculation, Premise, Scenario, default_preferences


def normalized_text(value):
    return " ".join(value.split()).casefold()


def primitive(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def premise_snapshot(premise):
    fields = (
        "id",
        "name",
        "city",
        "district",
        "address",
        "area",
        "floor",
        "separate_entrance",
        "step_free",
        "open_hour",
        "close_hour",
        "rent",
        "renovation",
        "footfall",
        "population",
        "competitors",
        "accessibility",
        "catchment_radius_m",
        "competitor_radius_m",
        "period_start",
        "period_end",
        "data_source",
        "observed_on",
        "description",
        "is_demo",
    )
    return {field: primitive(getattr(premise, field)) for field in fields}


def scenario_snapshot(scenario):
    fields = (
        "id",
        "name",
        "city",
        "district",
        "max_rent",
        "max_renovation",
        "min_area",
        "max_area",
        "required_floor",
        "require_separate_entrance",
        "require_step_free",
        "required_open_hour",
        "required_close_hour",
        "catchment_radius_m",
        "competitor_radius_m",
        "period_start",
        "period_end",
        "preferences",
        "is_demo",
    )
    return {field: primitive(getattr(scenario, field)) for field in fields}


def exclusion_reasons(premise, scenario):
    reasons = []
    if normalized_text(premise.city) != normalized_text(scenario.city):
        reasons.append("Другой город")
    if scenario.district and normalized_text(premise.district) != normalized_text(
        scenario.district
    ):
        reasons.append("Другой район")
    if premise.rent > scenario.max_rent:
        reasons.append("Аренда превышает лимит")
    if premise.renovation > scenario.max_renovation:
        reasons.append("Подготовка превышает бюджет")
    if premise.area < scenario.min_area:
        reasons.append("Недостаточная площадь")
    if scenario.max_area is not None and premise.area > scenario.max_area:
        reasons.append("Площадь превышает установленный предел")
    if scenario.required_floor is not None and premise.floor != scenario.required_floor:
        reasons.append("Не соответствует требуемому этажу")
    if scenario.require_separate_entrance and not premise.separate_entrance:
        reasons.append("Нет отдельного входа")
    if scenario.require_step_free and not premise.step_free:
        reasons.append("Нет подтверждённого доступного входа без ступеней")
    if (
        premise.open_hour > scenario.required_open_hour
        or premise.close_hour < scenario.required_close_hour
    ):
        reasons.append("Недостаточный режим доступа")
    if premise.catchment_radius_m != scenario.catchment_radius_m:
        reasons.append("Несопоставимый радиус зоны населения")
    if premise.competitor_radius_m != scenario.competitor_radius_m:
        reasons.append("Несопоставимый радиус учёта конкурентов")
    if premise.period_start != scenario.period_start or premise.period_end != scenario.period_end:
        reasons.append("Другой период измерения потока")
    return reasons


def select_premises(scenario, premises=None):
    if premises is None:
        premises = Premise.objects.filter(owner_id=scenario.owner_id)
    eligible, excluded = [], []
    for premise in premises:
        snapshot = premise_snapshot(premise)
        reasons = exclusion_reasons(premise, scenario)
        if reasons:
            excluded.append({**snapshot, "reasons": reasons})
        else:
            eligible.append(snapshot)
    return eligible, excluded


def criterion_preferences(preferences):
    settings = {item["key"]: item for item in preferences}
    largest_weight = max(float(item["weight"]) for item in preferences)
    total = math.fsum(float(item["weight"]) / largest_weight for item in preferences)
    return [
        {
            **criterion,
            **settings[criterion["key"]],
            "normalized_weight": float(settings[criterion["key"]]["weight"])
            / largest_weight
            / total,
        }
        for criterion in CRITERIA
    ]


@transaction.atomic
def save_scenario(form, user):
    scenario = form.save(commit=False)
    action = "updated" if scenario.pk else "created"
    scenario.owner = user
    scenario.full_clean()
    scenario.save()
    dispatch(ScenarioChanged(user.pk, scenario.pk, action))
    return scenario


@transaction.atomic
def delete_scenario(scenario):
    dispatch(ScenarioChanged(scenario.owner_id, scenario.pk, "deleted"))
    scenario.delete()


@transaction.atomic
def run_calculation(scenario, user):
    scenario = Scenario.objects.select_for_update().get(pk=scenario.pk, owner=user)
    scenario.full_clean()
    premises = list(Premise.objects.select_for_update().filter(owner=user))
    eligible, excluded = select_premises(scenario, premises)
    if len(eligible) >= 2:
        result = calculate_promethee(eligible, scenario.preferences)
        status = Calculation.Status.READY
    else:
        result = {
            "ranking": [],
            "matrix": [],
            "ids": [item["id"] for item in eligible],
            "criteria": criterion_preferences(scenario.preferences),
            "pairwise": [],
        }
        status = Calculation.Status.INSUFFICIENT
    calculation = Calculation.objects.create(
        owner=user,
        scenario=scenario,
        scenario_name=scenario.name,
        scenario_snapshot=scenario_snapshot(scenario),
        premises_snapshot=eligible,
        excluded=excluded,
        result=result,
        status=status,
    )
    dispatch(CalculationCompleted(user.pk, calculation.pk, status, len(eligible)))
    return calculation


@transaction.atomic
def seed_for_user(user):
    """Add the same demonstration once per account; never overwrite user edits."""
    common = {
        "city": "Санкт-Петербург",
        "district": "Приморский",
        "floor": 1,
        "separate_entrance": True,
        "step_free": True,
        "open_hour": 8,
        "close_hour": 23,
        "catchment_radius_m": 1000,
        "competitor_radius_m": 500,
        "period_start": date(2026, 10, 26),
        "period_end": date(2026, 11, 1),
        "observed_on": date(2026, 11, 2),
        "is_demo": True,
        "data_source": "Учебный набор",
        "description": "",
    }
    examples = [
        (
            "north",
            "Северный квартал",
            "Комендантский проспект, 12",
            65,
            68000,
            180000,
            1800,
            12500,
            2,
            4,
            {},
        ),
        ("park", "Парк у дома", "Долгоозёрная улица, 8", 58, 54000, 260000, 1200, 14000, 1, 3, {}),
        (
            "crossroads",
            "Пересечение улиц",
            "проспект Испытателей, 21",
            78,
            89000,
            120000,
            2600,
            16500,
            5,
            5,
            {},
        ),
        (
            "quiet",
            "Тихий проспект",
            "Богатырский проспект, 4",
            47,
            46000,
            95000,
            900,
            9600,
            1,
            3,
            {"step_free": False},
        ),
        (
            "new",
            "Новый микрорайон",
            "Парашютная улица, 30",
            90,
            73000,
            390000,
            1650,
            22500,
            1,
            4,
            {},
        ),
        (
            "transit",
            "Транспортный узел",
            "Торфяная дорога, 6",
            70,
            98000,
            210000,
            3000,
            11000,
            4,
            5,
            {},
        ),
        (
            "window",
            "Большая витрина",
            "улица Савушкина, 17",
            95,
            128000,
            160000,
            3100,
            18500,
            3,
            5,
            {},
        ),
        (
            "yard",
            "Помещение во дворе",
            "Серебристый бульвар, 9",
            52,
            41000,
            170000,
            600,
            13500,
            2,
            2,
            {"separate_entrance": False},
        ),
        (
            "upper",
            "Второй этаж",
            "проспект Королёва, 3",
            62,
            49000,
            140000,
            1500,
            15800,
            2,
            2,
            {"floor": 2, "step_free": False},
        ),
        (
            "renovation",
            "Помещение под отделку",
            "Планерная улица, 11",
            84,
            62000,
            520000,
            2200,
            17200,
            2,
            4,
            {},
        ),
    ]
    created_count = 0
    for (
        key,
        name,
        address,
        area,
        rent,
        renovation,
        footfall,
        population,
        competitors,
        accessibility,
        overrides,
    ) in examples:
        defaults = {
            **common,
            "name": name,
            "address": address,
            "area": area,
            "rent": rent,
            "renovation": renovation,
            "footfall": footfall,
            "population": population,
            "competitors": competitors,
            "accessibility": accessibility,
            **overrides,
        }
        premise, created = Premise.objects.get_or_create(
            owner=user, demo_key=key, defaults=defaults
        )
        if created:
            premise.full_clean()
            created_count += 1
    scenario, created = Scenario.objects.get_or_create(
        owner=user,
        demo_key="balanced",
        defaults={
            "name": "ПВЗ в Приморском районе",
            "city": "Санкт-Петербург",
            "district": "Приморский",
            "max_rent": 100000,
            "max_renovation": 450000,
            "min_area": 40,
            "max_area": 100,
            "required_floor": 1,
            "require_separate_entrance": True,
            "require_step_free": False,
            "required_open_hour": 9,
            "required_close_hour": 21,
            "catchment_radius_m": 1000,
            "competitor_radius_m": 500,
            "period_start": date(2026, 10, 26),
            "period_end": date(2026, 11, 1),
            "preferences": default_preferences(),
            "is_demo": True,
        },
    )
    if created:
        scenario.full_clean()
        dispatch(ScenarioChanged(user.pk, scenario.pk, "created"))
    return {"premises_created": created_count, "scenario_created": created, "scenario": scenario}
