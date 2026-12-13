import csv
import io
import math
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .demo_presentation import display_demo_metadata
from .domain import CRITERIA
from .forms import PremiseForm, RegisterForm, ScenarioForm
from .models import Calculation, Premise, Scenario
from .services import (
    criterion_preferences,
    delete_scenario,
    normalized_text,
    run_calculation,
    save_scenario,
    seed_for_user,
    select_premises,
)


def register(request):
    if request.user.is_authenticated:
        return redirect("selection:dashboard")
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(
            request, "Аккаунт создан. Добавьте помещения или загрузите учебный пример."
        )
        return redirect("selection:dashboard")
    return render(request, "registration/register.html", {"form": form})


def guide(request):
    return render(request, "selection/guide.html")


@login_required
def dashboard(request):
    premises = Premise.objects.filter(owner=request.user)
    scenarios = Scenario.objects.filter(owner=request.user)
    calculations = Calculation.objects.filter(owner=request.user)
    return render(
        request,
        "selection/dashboard.html",
        {
            "premises_count": premises.count(),
            "scenarios_count": scenarios.count(),
            "calculations_count": calculations.count(),
            "recent_premises": premises.order_by("-created_at")[:4],
            "recent_calculations": calculations[:5],
            "latest_scenario": scenarios.first(),
        },
    )


@login_required
def premises(request):
    # Python casefold keeps Cyrillic search independent of PostgreSQL's locale.
    items = list(Premise.objects.filter(owner=request.user))
    city_names = {normalized_text(item.city): item.city for item in items}
    cities = sorted(city_names.values(), key=normalized_text)
    query = request.GET.get("q", "").strip()
    city = request.GET.get("city", "").strip()
    if query:
        needle = normalized_text(query)
        items = [
            item
            for item in items
            if any(
                needle in normalized_text(value)
                for value in (item.name, item.address, item.district)
            )
        ]
    if city:
        city_key = normalized_text(city)
        items = [item for item in items if normalized_text(item.city) == city_key]
        city = city_names.get(city_key, city)
    selected_id = request.GET.get("selected", "")
    selected_premise = next(
        (item for item in items if str(item.pk) == selected_id), items[0] if items else None
    )
    preview_data = []
    for item in items:
        item.preview_url = "?" + urlencode({"q": query, "city": city, "selected": item.pk})
        preview_data.append(
            {
                "id": item.pk,
                "name": item.name,
                "city": item.city,
                "district": item.district,
                "address": item.address,
                "area": item.area,
                "rent": item.rent,
                "renovation": item.renovation,
                "footfall": item.footfall,
                "population": item.population,
                "competitors": item.competitors,
                "accessibility": item.accessibility,
                "observed_on": item.observed_on.strftime("%d.%m.%Y"),
                "detail_url": item.get_absolute_url(),
                "edit_url": reverse("selection:premise_update", args=[item.pk]),
            }
        )
    return render(
        request,
        "selection/premise_list.html",
        {
            "premises": items,
            "query": query,
            "city": city,
            "cities": cities,
            "selected_premise": selected_premise,
            "preview_data": preview_data,
        },
    )


@login_required
def premise_detail(request, pk):
    premise = get_object_or_404(Premise, owner=request.user, pk=pk)
    return render(
        request,
        "selection/premise_detail.html",
        {
            "premise": premise,
            "metric_rows": [
                {**criterion, "value": getattr(premise, criterion["key"])} for criterion in CRITERIA
            ],
        },
    )


@login_required
def premise_form(request, pk=None):
    premise = get_object_or_404(Premise, owner=request.user, pk=pk) if pk else None
    form = PremiseForm(request.POST or None, instance=premise)
    if request.method == "POST" and form.is_valid():
        saved = form.save(commit=False)
        saved.owner = request.user
        saved.save()
        messages.success(request, "Помещение сохранено.")
        return redirect(saved)
    return render(
        request,
        "selection/premise_form.html",
        {
            "form": form,
            "regular_fields": list(form),
            "object": premise,
            "editing": bool(premise),
            "title": "Редактировать помещение" if premise else "Новое помещение",
            "cancel_url": premise.get_absolute_url() if premise else reverse("selection:premises"),
        },
    )


@login_required
def premise_delete(request, pk):
    premise = get_object_or_404(Premise, owner=request.user, pk=pk)
    if request.method == "POST":
        premise.delete()
        messages.success(
            request, "Помещение удалено. Сохранённые расчёты сохранили его показатели."
        )
        return redirect("selection:premises")
    return render(
        request,
        "selection/confirm_delete.html",
        {
            "object": premise,
            "type_label": "помещение",
            "title": "Удалить помещение",
            "cancel_url": premise.get_absolute_url(),
        },
    )


@login_required
def scenarios(request):
    return render(
        request,
        "selection/scenario_list.html",
        {"scenarios": Scenario.objects.filter(owner=request.user)},
    )


@login_required
def scenario_detail(request, pk):
    scenario = get_object_or_404(Scenario, owner=request.user, pk=pk)
    eligible, excluded = select_premises(scenario)
    return render(
        request,
        "selection/scenario_detail.html",
        {
            "scenario": scenario,
            "criteria_preferences": criterion_preferences(scenario.preferences),
            "eligible": eligible,
            "excluded": excluded,
            "calculations": scenario.calculations.all()[:5],
        },
    )


@login_required
def scenario_form(request, pk=None):
    scenario = get_object_or_404(Scenario, owner=request.user, pk=pk) if pk else None
    form = ScenarioForm(request.POST or None, instance=scenario)
    if request.method == "POST" and form.is_valid():
        saved = save_scenario(form, request.user)
        messages.success(
            request, "Сценарий сохранён. Выполните расчёт, чтобы получить новый рейтинг."
        )
        return redirect(saved)
    return render(
        request,
        "selection/scenario_form.html",
        {
            "form": form,
            "regular_fields": form.regular_fields,
            "preference_rows": form.preference_rows,
            "object": scenario,
            "editing": bool(scenario),
            "title": "Настроить сценарий" if scenario else "Новый сценарий",
            "cancel_url": (
                scenario.get_absolute_url() if scenario else reverse("selection:scenarios")
            ),
        },
    )


@login_required
def scenario_delete(request, pk):
    scenario = get_object_or_404(Scenario, owner=request.user, pk=pk)
    if request.method == "POST":
        delete_scenario(scenario)
        messages.success(request, "Сценарий удалён. История расчётов сохранена.")
        return redirect("selection:scenarios")
    return render(
        request,
        "selection/confirm_delete.html",
        {
            "object": scenario,
            "type_label": "сценарий",
            "title": "Удалить сценарий",
            "cancel_url": scenario.get_absolute_url(),
        },
    )


@login_required
@require_POST
def calculate(request, pk):
    scenario = get_object_or_404(Scenario, owner=request.user, pk=pk)
    try:
        calculation = run_calculation(scenario, request.user)
    except (ValueError, ValidationError) as error:
        messages.error(
            request,
            "Расчёт не выполнен: "
            + "; ".join(error.messages if isinstance(error, ValidationError) else [str(error)]),
        )
        return redirect(scenario)
    if calculation.status == Calculation.Status.READY:
        messages.success(request, "Рейтинг рассчитан и сохранён в истории.")
    else:
        messages.warning(
            request,
            "Для сравнения нужны как минимум два подходящих помещения. Список исключений сохранён.",
        )
    return redirect(calculation)


@login_required
def results(request):
    return render(
        request,
        "selection/result_list.html",
        {"calculations": Calculation.objects.filter(owner=request.user)},
    )


@login_required
def result_detail(request, pk):
    calculation = get_object_or_404(Calculation, owner=request.user, pk=pk)
    if calculation.is_vikor:
        return vikor_result_detail(request, calculation)
    eligible = [display_demo_metadata(item) for item in calculation.premises_snapshot]
    excluded = [display_demo_metadata(item) for item in calculation.excluded]
    snapshots = {str(item["id"]): item for item in eligible}
    ranking = [
        {**snapshots[str(row["id"])], **row, "bar_width": abs(row["phi"]) * 100}
        for row in calculation.result.get("ranking", [])
    ]
    ids = [str(item["id"]) for item in ranking]
    pair_a = request.GET.get("a", ids[0] if ids else "")
    pair_b = request.GET.get("b", ids[1] if len(ids) > 1 else "")
    if pair_a not in ids:
        pair_a = ids[0] if ids else ""
    if pair_b not in ids:
        pair_b = ids[1] if len(ids) > 1 else ""
    pair = reverse_pair = None
    for item in calculation.result.get("pairwise", []):
        if str(item["a_id"]) == pair_a and str(item["b_id"]) == pair_b:
            pair = item
        if str(item["a_id"]) == pair_b and str(item["b_id"]) == pair_a:
            reverse_pair = item
    if pair:
        units = {criterion["key"]: criterion["unit"] for criterion in CRITERIA}
        pair = {
            **pair,
            "a_name": snapshots[pair_a]["name"],
            "b_name": snapshots[pair_b]["name"],
            "criteria": [{**item, "unit": units[item["key"]]} for item in pair["criteria"]],
        }
    matrix_rows = [
        {"name": snapshots[str(identity)]["name"], "values": values}
        for identity, values in zip(
            calculation.result.get("ids", []), calculation.result.get("matrix", [])
        )
    ]
    matrix_names = [
        snapshots[str(identity)]["name"] for identity in calculation.result.get("ids", [])
    ]
    return render(
        request,
        "selection/result_detail.html",
        {
            "calculation": calculation,
            "ranking": ranking,
            "eligible": eligible,
            "excluded": excluded,
            "criteria": calculation.result.get("criteria", []),
            "pair": pair,
            "reverse_pair": reverse_pair,
            "pair_a": int(pair_a) if pair_a else None,
            "pair_b": int(pair_b) if pair_b else None,
            "pair_a_name": snapshots[pair_a]["name"] if pair_a else "",
            "pair_b_name": snapshots[pair_b]["name"] if pair_b else "",
            "leader_ties": sum(row["rank"] == 1 for row in ranking),
            "matrix_rows": matrix_rows,
            "matrix_names": matrix_names,
            "scenario_snapshot": calculation.scenario_snapshot,
            "status_message": "Для ранжирования нужны как минимум два подходящих помещения. Уточните требования или добавьте сопоставимые данные.",
        },
    )


def vikor_result_detail(request, calculation):
    result = calculation.result
    eligible = [display_demo_metadata(item) for item in calculation.premises_snapshot]
    excluded = [display_demo_metadata(item) for item in calculation.excluded]
    snapshots = {str(item["id"]): item for item in eligible}
    ranking = [
        {**snapshots[str(row["id"])], **row} for row in result.get("ranking", [])
    ]
    rows_by_id = {str(row["id"]): row for row in ranking}
    ids = list(rows_by_id)
    pair_a = request.GET.get("a", ids[0] if ids else "")
    pair_b = request.GET.get("b", ids[1] if len(ids) > 1 else "")
    if pair_a not in ids:
        pair_a = ids[0] if ids else ""
    if pair_b not in ids:
        pair_b = ids[1] if len(ids) > 1 else ""

    assessments = {
        str(item["id"]): {row["key"]: row for row in item["criteria"]}
        for item in result.get("assessments", [])
    }
    pair_criteria = []
    if pair_a and pair_b and pair_a != pair_b:
        for criterion in result.get("criteria", []):
            key = criterion["key"]
            first = assessments[pair_a][key]
            second = assessments[pair_b][key]
            pair_criteria.append(
                {
                    **criterion,
                    "a_value": first["value"],
                    "b_value": second["value"],
                    "a_gap": first["normalized_gap"],
                    "b_gap": second["normalized_gap"],
                    "a_weighted_gap": first["weighted_gap"],
                    "b_weighted_gap": second["weighted_gap"],
                }
            )

    compromise = result.get("compromise")
    compromise_ids = {str(value) for value in compromise["ids"]} if compromise else set()
    rankings = result.get("rankings", {})
    assessment_rows = [
        {**row, "criteria": list(assessments[str(row["id"])].values())}
        for row in ranking
    ]
    worked_example = None
    for row in assessment_rows:
        for criterion in row["criteria"]:
            definition = next(
                item for item in result["criteria"] if item["key"] == criterion["key"]
            )
            if definition["normalized_weight"] > 0 and 0 < criterion["normalized_gap"] < 1:
                largest_weight = max(item["weight"] for item in result["criteria"])
                scaled_total = sum(item["weight"] / largest_weight for item in result["criteria"])
                total_weight = largest_weight * scaled_total
                if not math.isfinite(total_weight):
                    total_weight = None
                worked_example = {
                    **criterion,
                    "premise_name": row["name"],
                    "weight": definition["weight"],
                    "normalized_weight": definition["normalized_weight"],
                    "weight_total": total_weight,
                }
                break
        if worked_example:
            break
    return render(
        request,
        "selection/result_detail_vikor.html",
        {
            "calculation": calculation,
            "ranking": ranking,
            "leader": ranking[0] if ranking else None,
            "eligible": eligible,
            "excluded": excluded,
            "criteria": result.get("criteria", []),
            "v": result.get("v", calculation.scenario_snapshot.get("vikor_v")),
            "compromise": compromise,
            "compromise_rows": [row for row in ranking if str(row["id"]) in compromise_ids],
            "rankings_s": [rows_by_id[str(value)] for value in rankings.get("s", [])],
            "rankings_r": [rows_by_id[str(value)] for value in rankings.get("r", [])],
            "assessment_rows": assessment_rows,
            "worked_example": worked_example,
            "q_second": ranking[1] if len(ranking) > 1 else None,
            "one_minus_v": 1 - result.get("v", calculation.scenario_snapshot.get("vikor_v", 7 / 12)),
            "criteria_count": len(result.get("criteria", [])),
            "ranges": result.get("ranges", {}),
            "pair_a": int(pair_a) if pair_a else None,
            "pair_b": int(pair_b) if pair_b else None,
            "pair_a_name": snapshots[pair_a]["name"] if pair_a else "",
            "pair_b_name": snapshots[pair_b]["name"] if pair_b else "",
            "pair_criteria": pair_criteria,
            "scenario_snapshot": calculation.scenario_snapshot,
            "status_message": "Для ранжирования нужны как минимум два подходящих помещения. Уточните требования или добавьте сопоставимые данные.",
        },
    )


def safe_csv_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


@login_required
def result_csv(request, pk):
    calculation = get_object_or_404(Calculation, owner=request.user, pk=pk)
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(
        ["Расчёт", calculation.pk, "Сценарий", safe_csv_cell(calculation.scenario_name)]
    )
    writer.writerow(
        ["Версия", calculation.algorithm_version, "Дата", calculation.created_at.isoformat()]
    )
    writer.writerow(["Статус", calculation.get_status_display()])
    writer.writerow([])
    if calculation.is_vikor:
        write_vikor_csv(writer, calculation)
        response = HttpResponse("\ufeff" + buffer.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="pvz-calculation-{calculation.pk}.csv"'
        return response
    writer.writerow(
        [
            "Место",
            "Помещение",
            "Адрес",
            "Phi+",
            "Phi-",
            "Phi",
            *[criterion["label"] for criterion in CRITERIA],
            "Источник",
            "Дата оценки",
        ]
    )
    premises = {item["id"]: display_demo_metadata(item) for item in calculation.premises_snapshot}
    for row in calculation.result.get("ranking", []):
        premise = premises[row["id"]]
        values = [
            row["rank"],
            row["name"],
            premise["address"],
            row["phi_plus"],
            row["phi_minus"],
            row["phi"],
            *[premise[criterion["key"]] for criterion in CRITERIA],
            premise["data_source"],
            premise["observed_on"],
        ]
        writer.writerow([safe_csv_cell(value) for value in values])
    writer.writerow([])
    writer.writerow(["Исключённые помещения", "Адрес", "Причины"])
    for snapshot in calculation.excluded:
        premise = display_demo_metadata(snapshot)
        writer.writerow(
            [
                safe_csv_cell(premise["name"]),
                safe_csv_cell(premise["address"]),
                "; ".join(premise["reasons"]),
            ]
        )
    writer.writerow([])
    writer.writerow(["Критерий", "Вес", "Нормированный вес", "q", "p"])
    for criterion in calculation.result.get("criteria", []):
        writer.writerow(
            [
                criterion["label"],
                criterion["weight"],
                criterion["normalized_weight"],
                criterion["q"],
                criterion["p"],
            ]
        )
    response = HttpResponse("\ufeff" + buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="pvz-calculation-{calculation.pk}.csv"'
    return response


def write_vikor_csv(writer, calculation):
    result = calculation.result

    def write_row(values):
        writer.writerow([safe_csv_cell(value) for value in values])

    write_row(["Метод", "VIKOR", "Параметр v", result.get("v")])
    write_row(
        [
            "Место по Q", "Помещение", "Адрес", "S — суммарное взвешенное отклонение от идеала", "R — максимальное индивидуальное сожаление", "Q — компромиссный показатель", "Место по S",
            "Место по R", "Компромиссный вариант",
            *[criterion["label"] for criterion in CRITERIA], "Источник", "Дата оценки",
        ]
    )
    premises = {
        item["id"]: display_demo_metadata(item) for item in calculation.premises_snapshot
    }
    for row in result.get("ranking", []):
        premise = premises[row["id"]]
        write_row(
            [
                row["rank"], row["name"], premise["address"], row["s"], row["r"], row["q"],
                row["s_rank"], row["r_rank"], "Да" if row["in_compromise"] else "Нет",
                *[premise[criterion["key"]] for criterion in CRITERIA],
                premise["data_source"], premise["observed_on"],
            ]
        )
    compromise = result.get("compromise")
    if compromise:
        write_row([])
        write_row(["Проверка компромиссного решения"])
        write_row(["Приемлемое преимущество (C1)", "Да" if compromise["acceptable_advantage"] else "Нет"])
        write_row(["Приемлемая устойчивость принятия решения (C2)", "Да" if compromise["acceptable_stability"] else "Нет"])
        write_row(["Разрыв между первыми двумя Q", compromise["gap"], "DQ", compromise["dq"]])
        write_row(["Единственный рекомендованный вариант", "Да" if compromise["unique"] else "Нет"])
        write_row(["Компромиссные варианты"])
        for identity in compromise["ids"]:
            write_row([identity, premises[identity]["name"]])
    write_row([])
    write_row(["Исключённые помещения", "Адрес", "Причины"])
    for snapshot in calculation.excluded:
        premise = display_demo_metadata(snapshot)
        write_row([premise["name"], premise["address"], "; ".join(premise["reasons"])])
    write_row([])
    write_row(["Критерий", "Вес", "Нормированный вес", "Лучшее значение", "Худшее значение"])
    for criterion in result.get("criteria", []):
        write_row(
            [
                criterion["label"], criterion["weight"], criterion["normalized_weight"],
                criterion.get("best", ""), criterion.get("worst", ""),
            ]
        )
    write_row([])
    write_row(["Отставания по критериям"])
    write_row(["Помещение", "Критерий", "Значение", "Лучшее", "Худшее", "Нормированное отставание", "Вклад с весом"])
    for assessment in result.get("assessments", []):
        for criterion in assessment["criteria"]:
            write_row(
                [
                    premises[assessment["id"]]["name"], criterion["label"], criterion["value"],
                    criterion["best"], criterion["worst"], criterion["normalized_gap"],
                    criterion["weighted_gap"],
                ]
            )


@login_required
@require_POST
def demo(request):
    seeded = seed_for_user(request.user)
    messages.success(
        request,
        f"Учебный пример готов: добавлено помещений — {seeded['premises_created']}. Существующие записи сохранены.",
    )
    return redirect(seeded["scenario"])
