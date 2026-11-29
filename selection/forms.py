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


class ScenarioForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Scenario
        exclude = ("owner", "preferences", "demo_key", "is_demo", "created_at", "updated_at")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.regular_field_names = list(self.fields)
        saved = {item["key"]: item for item in self.instance.preferences or []}
        for criterion in CRITERIA:
            key = criterion["key"]
            settings = saved.get(key, criterion)
            for suffix, label in (("weight", "Вес"), ("q", "Порог q"), ("p", "Порог p")):
                self.fields[f"{key}_{suffix}"] = forms.FloatField(
                    label=f"{criterion['label']}: {label.lower()}",
                    min_value=0,
                    initial=settings[suffix],
                    widget=forms.NumberInput(attrs={"step": "any"}),
                )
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
                **{suffix: self[f"{criterion['key']}_{suffix}"] for suffix in ("weight", "q", "p")},
            }
            for criterion in CRITERIA
        ]

    def clean(self):
        cleaned = super().clean()
        preferences = []
        for criterion in CRITERIA:
            key = criterion["key"]
            fields = {suffix: f"{key}_{suffix}" for suffix in ("weight", "q", "p")}
            if not all(name in cleaned for name in fields.values()):
                continue
            values = {suffix: cleaned[name] for suffix, name in fields.items()}
            for suffix, value in values.items():
                if not math.isfinite(value):
                    self.add_error(fields[suffix], "Введите конечное число.")
            if values["p"] <= values["q"]:
                self.add_error(fields["p"], "Порог p должен быть строго больше q.")
            preferences.append({"key": key, **values})
        if len(preferences) == len(CRITERIA):
            if sum(item["weight"] for item in preferences) <= 0:
                self.add_error(None, "Хотя бы один критерий должен иметь положительный вес.")
            elif not self.errors:
                self.instance.preferences = preferences
        return cleaned
