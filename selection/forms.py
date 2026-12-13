import math
from datetime import timedelta

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import get_user_model
from django.utils import timezone

from .domain import CRITERIA
from .models import Premise, Scenario
from .validators import PasswordValidator, username_validator


class StyledFormMixin:
    def style_fields(self):
        for field in self.fields.values():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "checkbox-input"
            else:
                field.widget.attrs["class"] = "form-input"
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(
                    format="%Y-%m-%d", attrs={"type": "date", "class": "form-input"}
                )


class RegisterForm(StyledFormMixin, UserCreationForm):
    username = forms.CharField(
        label="Имя пользователя",
        min_length=1,
        max_length=20,
        strip=False,
        validators=[username_validator],
        help_text=(
            "Имя пользователя должно содержать не более 20 символов. "
            "Допускаются латинские буквы, цифры и знак подчёркивания (_)."
        ),
        widget=forms.TextInput(attrs={"autocomplete": "username", "pattern": "[A-Za-z0-9_]+"}),
        error_messages={"max_length": "Имя пользователя должно содержать не более 20 символов."},
    )
    error_messages = {
        **UserCreationForm.error_messages,
        "password_mismatch": "Пароли не совпадают.",
    }

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("password1", "password2"):
            self.fields[name].widget.attrs.update(
                {
                    "minlength": PasswordValidator.min_length,
                    "maxlength": PasswordValidator.max_length,
                }
            )
        self.style_fields()


class PremiseForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Premise
        exclude = ("owner", "demo_key", "is_demo", "created_at", "updated_at")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "data_source": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.style_fields()
        if not self.instance.pk:
            today = timezone.localdate()
            self.initial.setdefault("period_start", today - timedelta(days=6))
            self.initial.setdefault("period_end", today)
        self.fields["accessibility"].help_text = (
            "Единая шкала: 1 — неудобный подход; 2 — заметные препятствия; 3 — обычный доступ; 4 — удобный заметный вход; 5 — максимально удобный доступ и навигация."
        )
        self.fields["open_hour"].help_text = (
            "Часы в пределах суток: например, 8 и 22. Для круглосуточного доступа — 0 и 24."
        )
        explanations = {
            "address": "Улица, номер дома и при необходимости номер помещения. Адрес нужен, чтобы узнавать вариант в сравнении.",
            "rent": "Полная ежемесячная аренда в рублях. Чем меньше, тем предпочтительнее при прочих равных.",
            "renovation": "Разовые затраты до открытия: ремонт, вывеска и подготовка. Сравнивайте одинаковый состав расходов.",
            "footfall": "Среднее число пешеходов за день за указанный ниже период наблюдений. Это измерение потока, а не число будущих клиентов.",
            "population": "Число жителей в пределах указанного радиуса от помещения. У всех вариантов используйте один радиус.",
            "competitors": "Количество других ПВЗ в пределах указанного радиуса. Считайте конкурентов по одному правилу для всех помещений.",
            "data_source": "Откуда взяты показатели: замер на месте, объявление об аренде, карта или другой источник.",
            "observed_on": "Дата, на которую актуальны показатели помещения.",
            "catchment_radius_m": "Расстояние от помещения, в пределах которого посчитаны жители. Например, 1000 м.",
            "competitor_radius_m": "Расстояние от помещения, в пределах которого посчитаны другие ПВЗ. Например, 500 м.",
            "period_start": "Первый день периода, за который рассчитан средний пешеходный поток.",
            "period_end": "Последний день того же периода. Даты должны совпадать у всех сравниваемых вариантов.",
        }
        for name, explanation in explanations.items():
            self.fields[name].help_text = explanation


class ScenarioForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Scenario
        exclude = ("owner", "preferences", "demo_key", "is_demo", "created_at", "updated_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.regular_field_names = [name for name in self.fields if name != "vikor_v"]
        saved = {item["key"]: item for item in self.instance.preferences or []}
        for criterion in CRITERIA:
            key = criterion["key"]
            settings = saved.get(key, criterion)
            self.fields[f"{key}_weight"] = forms.FloatField(
                label=f"{criterion['label']}: вес",
                min_value=0,
                initial=settings["weight"],
                widget=forms.NumberInput(attrs={"step": "any"}),
            )
        self.fields["vikor_v"].widget.attrs["step"] = "any"
        self.fields["vikor_v"].label = "Вес стратегии большинства критериев (v)"
        self.fields["vikor_v"].help_text = (
            "От 0 до 1. Большее значение усиливает стратегию большинства критериев — "
            "минимизацию суммарного взвешенного отклонения S. Меньшее усиливает "
            "минимизацию максимального индивидуального сожаления R — самого большого "
            "взвешенного проигрыша по одному критерию. Для начала оставьте 7/12 ≈ 0,5833."
        )
        explanations = {
            "name": "Название ваших условий выбора. Например, «Небольшой бюджет» или «Приоритет пешеходного потока».",
            "max_rent": "Жёсткое ограничение: более дорогие помещения исключаются до VIKOR, даже если у них хорошие остальные показатели.",
            "max_renovation": "Максимальная сумма разовых затрат до открытия. Превышение исключает помещение из расчёта.",
            "catchment_radius_m": "Должен совпадать с радиусом, по которому посчитаны жители в карточках помещений.",
            "competitor_radius_m": "Должен совпадать с радиусом учёта конкурентов в карточках помещений.",
            "period_start": "Начало периода измерения пешеходного потока. Подойдут только помещения с таким же периодом.",
            "period_end": "Конец того же периода. Это позволяет сравнивать показатели за одинаковые даты.",
        }
        for name, explanation in explanations.items():
            self.fields[name].help_text = explanation
        self.style_fields()
        if not self.instance.pk:
            today = timezone.localdate()
            self.initial.setdefault("period_start", today - timedelta(days=6))
            self.initial.setdefault("period_end", today)

    @property
    def regular_fields(self):
        return [self[name] for name in self.regular_field_names]

    @property
    def preference_rows(self):
        return [
            {
                **criterion,
                "weight": self[f"{criterion['key']}_weight"],
            }
            for criterion in CRITERIA
        ]

    def clean(self):
        cleaned = super().clean()
        preferences = []
        for criterion in CRITERIA:
            key = criterion["key"]
            field_name = f"{key}_weight"
            if field_name not in cleaned:
                continue
            weight = cleaned[field_name]
            if not math.isfinite(weight):
                self.add_error(field_name, "Введите конечное число.")
            preferences.append({"key": key, "weight": weight})
        if "vikor_v" in cleaned and not math.isfinite(cleaned["vikor_v"]):
            self.add_error("vikor_v", "Введите конечное число от 0 до 1.")
        if len(preferences) == len(CRITERIA):
            if not any(item["weight"] > 0 for item in preferences):
                self.add_error(None, "Хотя бы один критерий должен иметь положительный вес.")
            elif not self.errors:
                self.instance.preferences = preferences
        return cleaned
