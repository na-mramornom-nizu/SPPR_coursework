"""Classical VIKOR, steps 1–5 of Papathanasiou and Ploskas, chapter 2.

Weights alone are normalized. Each criterion is measured as the distance from
its best observed value to its worst observed value, respecting its direction.
All intermediate values retain their full floating-point precision.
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
    },
    {
        "key": "renovation",
        "label": "Подготовка помещения",
        "unit": "руб.",
        "direction": "min",
        "weight": 15,
    },
    {
        "key": "footfall",
        "label": "Пешеходный поток",
        "unit": "чел./день",
        "direction": "max",
        "weight": 20,
    },
    {
        "key": "population",
        "label": "Население в зоне доступности",
        "unit": "чел.",
        "direction": "max",
        "weight": 15,
    },
    {
        "key": "competitors",
        "label": "Конкурирующие ПВЗ",
        "unit": "шт.",
        "direction": "min",
        "weight": 15,
    },
    {
        "key": "accessibility",
        "label": "Удобство входа",
        "unit": "баллы 1–5",
        "direction": "max",
        "weight": 10,
    },
]

DEFAULT_V = (len(CRITERIA) + 1) / (2 * len(CRITERIA))
ALGORITHM_VERSION = "vikor-v1"
TIE_TOLERANCE = 1e-12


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


def _criterion_definitions(criteria):
    source = CRITERIA if criteria is None else criteria
    _validate_sequence(source, "Критерии")
    if not source:
        raise ValueError("Нужен хотя бы один критерий.")
    definitions = []
    seen_keys = set()
    for criterion in source:
        if not isinstance(criterion, Mapping):
            raise ValueError("Каждое описание критерия должно быть словарём.")
        key = criterion.get("key")
        if (
            not isinstance(key, str)
            or not key.strip()
            or key in seen_keys
            or key in ("id", "name")
        ):
            raise ValueError("Ключи критериев должны быть непустыми и уникальными.")
        if criterion.get("direction") not in ("min", "max"):
            raise ValueError(f"{key}: направление критерия должно быть min или max.")
        label = criterion.get("label", key)
        unit = criterion.get("unit", "")
        if not isinstance(label, str) or not label.strip() or not isinstance(unit, str):
            raise ValueError(f"{key}: название и единица измерения должны быть строками.")
        seen_keys.add(key)
        definitions.append(
            {"key": key, "label": label, "unit": unit, "direction": criterion["direction"]}
        )
    return definitions


def _prepare_criteria(preferences, criteria=None):
    """Copy criterion metadata, validate weights, and normalize their sum to one.

    Legacy preference fields such as q and p are accepted and ignored. Optional
    criterion definitions allow independent examples without changing CRITERIA.
    """
    definitions = _criterion_definitions(criteria)
    _validate_sequence(preferences, "Настройки критериев")
    supplied = {}
    known_keys = {criterion["key"] for criterion in definitions}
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
        raise ValueError("Требуются настройки всех критериев.")

    prepared = []
    for definition in definitions:
        preference = supplied[definition["key"]]
        if "weight" not in preference:
            raise ValueError(f"Для критерия «{definition['label']}» не задан вес.")
        weight = _finite_number(preference["weight"], f"{definition['label']}, вес")
        if weight < 0:
            raise ValueError("Веса критериев не могут быть отрицательными.")
        prepared.append({**definition, "weight": weight})

    largest_weight = max(criterion["weight"] for criterion in prepared)
    if largest_weight == 0:
        raise ValueError("Хотя бы один вес критерия должен быть положительным.")
    # Scaling first prevents a finite collection of large weights from overflowing.
    scaled_total = math.fsum(criterion["weight"] / largest_weight for criterion in prepared)
    for criterion in prepared:
        criterion["normalized_weight"] = criterion["weight"] / largest_weight / scaled_total
    return prepared


def _prepare_alternatives(alternatives, criteria):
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
        for criterion in criteria:
            key = criterion["key"]
            if key not in alternative:
                raise ValueError(f"У помещения «{name}» не задан критерий «{criterion['label']}».")
            values[key] = _finite_number(alternative[key], f"{name}: {criterion['label']}")
        prepared.append(values)
    return prepared


def _is_tie(first, second):
    return math.isclose(first, second, rel_tol=0.0, abs_tol=TIE_TOLERANCE)


def _normalized_gap(value, best, worst):
    if best == worst:
        return 0.0
    numerator = best - value
    denominator = best - worst
    if not math.isfinite(numerator) or not math.isfinite(denominator):
        # Opposite finite extremes may have an unrepresentable raw difference.
        scale = max(abs(best), abs(worst))
        numerator = best / scale - value / scale
        denominator = best / scale - worst / scale
    return max(0.0, min(1.0, numerator / denominator))


def _rank_rows(rows, field):
    # Identifier and type resolve exact ties reproducibly, even for mixed IDs.
    ordered = sorted(
        rows,
        key=lambda row: (row[field], str(row["id"]), isinstance(row["id"], str), row["name"]),
    )
    ranks = {}
    anchor = None
    rank = 0
    for position, row in enumerate(ordered, start=1):
        if anchor is None or not _is_tie(row[field], anchor):
            rank = position
            anchor = row[field]
        ranks[row["id"]] = rank
    return ordered, ranks


def calculate_vikor(alternatives, preferences, v=None, *, criteria=None):
    """Return the three ascending VIKOR rankings and a compromise solution.

    S is total weighted distance to the ideal, R is maximum weighted regret,
    and Q combines their range-normalized values with weight v. If omitted,
    v = (n + 1) / (2n), following the book's modification for n criteria.
    Constant criteria and constant S/R ranges contribute zero. Ties use an
    absolute tolerance of 1e-12 and competition ranks (1, 1, 3).

    C1 uses Q(second) - Q(first) >= 1/(m-1). C2 requires the Q leader to
    minimize S and/or R, including ties. When C1 fails, all alternatives with
    Q - Q(first) strictly below 1/(m-1) form the compromise set. When only C2
    fails, the first two alternatives form the set. Inputs are never changed.
    """
    prepared_criteria = _prepare_criteria(preferences, criteria)
    prepared = _prepare_alternatives(alternatives, prepared_criteria)
    criterion_count = len(prepared_criteria)
    if v is None:
        v = (criterion_count + 1) / (2 * criterion_count)
    else:
        v = _finite_number(v, "Параметр v")
    if not 0 <= v <= 1:
        raise ValueError("Параметр v должен быть от 0 до 1.")

    # Step 1: the observed ideal and anti-ideal for each criterion.
    for criterion in prepared_criteria:
        values = [alternative[criterion["key"]] for alternative in prepared]
        minimum, maximum = min(values), max(values)
        if criterion["direction"] == "min":
            criterion["best"], criterion["worst"] = minimum, maximum
        else:
            criterion["best"], criterion["worst"] = maximum, minimum
        criterion["constant"] = minimum == maximum

    # Step 2: retain the complete criterion trace behind S and R.
    rows = []
    assessments = []
    for alternative in prepared:
        contributions = []
        for criterion in prepared_criteria:
            value = alternative[criterion["key"]]
            gap = _normalized_gap(value, criterion["best"], criterion["worst"])
            contributions.append(
                {
                    "key": criterion["key"],
                    "label": criterion["label"],
                    "unit": criterion["unit"],
                    "direction": criterion["direction"],
                    "value": value,
                    "best": criterion["best"],
                    "worst": criterion["worst"],
                    "normalized_gap": gap,
                    "weighted_gap": criterion["normalized_weight"] * gap,
                }
            )
        s = math.fsum(item["weighted_gap"] for item in contributions)
        r = max(item["weighted_gap"] for item in contributions)
        for contribution in contributions:
            contribution["is_max_regret"] = _is_tie(contribution["weighted_gap"], r)
        rows.append({"id": alternative["id"], "name": alternative["name"], "s": s, "r": r})
        assessments.append({"id": alternative["id"], "criteria": contributions})

    # Step 3: constant S/R ranges carry no discriminating information.
    s_min, s_max = min(row["s"] for row in rows), max(row["s"] for row in rows)
    r_min, r_max = min(row["r"] for row in rows), max(row["r"] for row in rows)
    for row in rows:
        normalized_s = 0.0 if s_min == s_max else (row["s"] - s_min) / (s_max - s_min)
        normalized_r = 0.0 if r_min == r_max else (row["r"] - r_min) / (r_max - r_min)
        row["q"] = math.fsum((v * normalized_s, (1 - v) * normalized_r))

    # Step 4: three rankings; display order never manufactures a winning rank.
    by_s, s_ranks = _rank_rows(rows, "s")
    by_r, r_ranks = _rank_rows(rows, "r")
    by_q, q_ranks = _rank_rows(rows, "q")

    # Step 5: both conditions are needed for a unique compromise solution.
    leader = by_q[0]
    dq = 1 / (len(prepared) - 1)
    advantage_gap = by_q[1]["q"] - leader["q"]
    acceptable_advantage = advantage_gap >= dq
    acceptable_stability = _is_tie(leader["s"], s_min) or _is_tie(leader["r"], r_min)
    if not acceptable_advantage:
        compromise_rows = [row for row in by_q if row["q"] - leader["q"] < dq]
        reason = "insufficient_advantage"
    elif not acceptable_stability:
        compromise_rows = by_q[:2]
        reason = "unstable_leader"
    else:
        compromise_rows = by_q[:1]
        reason = "unique"
    compromise_ids = [row["id"] for row in compromise_rows]
    compromise_id_set = set(compromise_ids)
    for row in by_q:
        row["rank"] = q_ranks[row["id"]]
        row["s_rank"] = s_ranks[row["id"]]
        row["r_rank"] = r_ranks[row["id"]]
        row["in_compromise"] = row["id"] in compromise_id_set

    return {
        "method": "VIKOR",
        "algorithm_version": ALGORITHM_VERSION,
        "v": v,
        "ids": [alternative["id"] for alternative in prepared],
        "criteria": prepared_criteria,
        "ranking": by_q,
        "rankings": {
            "s": [row["id"] for row in by_s],
            "r": [row["id"] for row in by_r],
            "q": [row["id"] for row in by_q],
        },
        "assessments": assessments,
        "compromise": {
            "ids": compromise_ids,
            "unique": len(compromise_ids) == 1,
            "acceptable_advantage": acceptable_advantage,
            "acceptable_stability": acceptable_stability,
            "dq": dq,
            "gap": advantage_gap,
            "reason": reason,
        },
        "ranges": {"s_min": s_min, "s_max": s_max, "r_min": r_min, "r_max": r_max},
    }
