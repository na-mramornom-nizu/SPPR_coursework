"""PROMETHEE II with linear preference functions and indifference thresholds.

All thresholds use the original units of their criterion. Directions are fixed
by the decision problem; only the criterion weights are normalized.
"""

from collections.abc import Mapping, Sequence
import math

CRITERIA = [
    {
        "key": "rent",
        "label": "Аренда в месяц",
        "unit": "руб./мес.",
        "direction": "min",
        "weight": 25,
        "q": 5000,
        "p": 20000,
    },
    {
        "key": "renovation",
        "label": "Подготовка помещения",
        "unit": "руб.",
        "direction": "min",
        "weight": 15,
        "q": 50000,
        "p": 200000,
    },
    {
        "key": "footfall",
        "label": "Пешеходный поток",
        "unit": "чел./день",
        "direction": "max",
        "weight": 20,
        "q": 100,
        "p": 500,
    },
    {
        "key": "population",
        "label": "Население в зоне доступности",
        "unit": "чел.",
        "direction": "max",
        "weight": 15,
        "q": 1000,
        "p": 5000,
    },
    {
        "key": "competitors",
        "label": "Конкурирующие ПВЗ",
        "unit": "шт.",
        "direction": "min",
        "weight": 15,
        "q": 1,
        "p": 4,
    },
    {
        "key": "accessibility",
        "label": "Удобство входа",
        "unit": "баллы 1–5",
        "direction": "max",
        "weight": 10,
        "q": 0,
        "p": 2,
    },
]


def _finite_number(value, label):
    if isinstance(value, (bool, str, bytes)):
        raise ValueError(f"{label}: требуется конечное число.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{label}: требуется конечное число.") from error
    if not math.isfinite(number):
        raise ValueError(f"{label}: требуется конечное число.")
    return number


def _validate_sequence(value, label):
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise ValueError(f"{label}: требуется список.")


def _prepare_criteria(preferences):
    _validate_sequence(preferences, "Настройки критериев")
    supplied = {}
    known_keys = {criterion["key"] for criterion in CRITERIA}
    for preference in preferences:
        if not isinstance(preference, Mapping):
            raise ValueError("Каждая настройка критерия должна быть словарём.")
        key = preference.get("key")
        if not isinstance(key, str) or key not in known_keys:
            raise ValueError("В настройках указан неизвестный критерий.")
        if key in supplied:
            raise ValueError(f"Критерий {key} указан более одного раза.")
        supplied[key] = preference
    if supplied.keys() != known_keys:
        raise ValueError("Требуются настройки всех шести критериев.")

    criteria = []
    for criterion in CRITERIA:
        preference = supplied[criterion["key"]]
        values = {}
        for field in ("weight", "q", "p"):
            if field not in preference:
                raise ValueError(f"Для критерия «{criterion['label']}» не задано поле {field}.")
            values[field] = _finite_number(preference[field], f"{criterion['label']}, {field}")
        if values["weight"] < 0:
            raise ValueError("Веса критериев не могут быть отрицательными.")
        if values["q"] < 0 or values["p"] <= values["q"]:
            raise ValueError(f"{criterion['label']}: пороги должны удовлетворять 0 ≤ q < p.")
        criteria.append({**criterion, **values})

    largest_weight = max(criterion["weight"] for criterion in criteria)
    if largest_weight == 0:
        raise ValueError("Хотя бы один вес критерия должен быть положительным.")
    scaled_total = math.fsum(criterion["weight"] / largest_weight for criterion in criteria)
    for criterion in criteria:
        criterion["normalized_weight"] = criterion["weight"] / largest_weight / scaled_total
    return criteria


def _prepare_alternatives(alternatives):
    _validate_sequence(alternatives, "Помещения")
    if len(alternatives) < 2:
        raise ValueError("Для сравнения нужны как минимум два подходящих помещения.")
    prepared = []
    seen_ids = set()
    for alternative in alternatives:
        if not isinstance(alternative, Mapping):
            raise ValueError("Каждое помещение должно быть словарём.")
        alternative_id = alternative.get("id")
        if (
            isinstance(alternative_id, bool)
            or not isinstance(alternative_id, (int, str))
            or isinstance(alternative_id, str)
            and not alternative_id.strip()
        ):
            raise ValueError("У каждого помещения должен быть непустой идентификатор.")
        if alternative_id in seen_ids:
            raise ValueError("Идентификаторы помещений должны быть уникальными.")
        seen_ids.add(alternative_id)
        name = alternative.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("У каждого помещения должно быть название.")
        values = {"id": alternative_id, "name": name}
        for criterion in CRITERIA:
            key = criterion["key"]
            if key not in alternative:
                raise ValueError(f"У помещения «{name}» не задан критерий «{criterion['label']}».")
            values[key] = _finite_number(alternative[key], f"{name}: {criterion['label']}")
        prepared.append(values)
    return prepared


def _linear_preference(difference, indifference, strict_preference):
    if difference <= indifference:
        return 0.0
    if difference >= strict_preference:
        return 1.0
    return (difference - indifference) / (strict_preference - indifference)


def calculate_promethee(alternatives, preferences):
    """Return an explainable, JSON-serializable PROMETHEE II calculation.

    ``matrix[i][j]`` is the aggregate preference of ``ids[i]`` over ``ids[j]``.
    ``pairwise`` retains the oriented difference and weighted contribution of
    every criterion for each ordered pair of different alternatives. Ranking
    uses descending net flow and competition ranks (1, 1, 3 for a top tie).
    Invalid or insufficient input raises ``ValueError`` without mutating it.
    """
    criteria = _prepare_criteria(preferences)
    prepared = _prepare_alternatives(alternatives)
    count = len(prepared)
    matrix = [[0.0 for _ in range(count)] for _ in range(count)]
    pairwise = []

    for first_index, first in enumerate(prepared):
        for second_index, second in enumerate(prepared):
            if first_index == second_index:
                continue
            contributions = []
            for criterion in criteria:
                key = criterion["key"]
                difference = first[key] - second[key]
                if criterion["direction"] == "min":
                    difference = -difference
                if not math.isfinite(difference):
                    raise ValueError("Разница значений критерия слишком велика для расчёта.")
                preference = _linear_preference(difference, criterion["q"], criterion["p"])
                weighted_preference = criterion["normalized_weight"] * preference
                contributions.append(
                    {
                        "key": key,
                        "label": criterion["label"],
                        "a_value": first[key],
                        "b_value": second[key],
                        "difference": difference,
                        "preference": preference,
                        "weighted_preference": weighted_preference,
                    }
                )
            preference_index = math.fsum(
                contribution["weighted_preference"] for contribution in contributions
            )
            matrix[first_index][second_index] = preference_index
            pairwise.append(
                {
                    "a_id": first["id"],
                    "b_id": second["id"],
                    "criteria": contributions,
                    "preference_index": preference_index,
                }
            )

    ranking = []
    for index, alternative in enumerate(prepared):
        phi_plus = math.fsum(matrix[index]) / (count - 1)
        phi_minus = math.fsum(row[index] for row in matrix) / (count - 1)
        ranking.append(
            {
                "id": alternative["id"],
                "name": alternative["name"],
                "phi_plus": phi_plus,
                "phi_minus": phi_minus,
                "phi": phi_plus - phi_minus,
            }
        )
    ranking.sort(key=lambda row: (-row["phi"], str(row["id"]), row["name"]))
    anchor_phi = None
    rank = 0
    for position, row in enumerate(ranking, start=1):
        if anchor_phi is None or not math.isclose(
            row["phi"], anchor_phi, rel_tol=0.0, abs_tol=1e-12
        ):
            rank = position
            anchor_phi = row["phi"]
        row["rank"] = rank

    return {
        "ranking": ranking,
        "matrix": matrix,
        "ids": [alternative["id"] for alternative in prepared],
        "criteria": criteria,
        "pairwise": pairwise,
    }
