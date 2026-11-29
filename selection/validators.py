import string

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

username_validator = RegexValidator(
    regex=r"\A[A-Za-z0-9_]+\Z",
    message="Используйте латинские буквы, цифры и знак подчёркивания (_).",
    code="invalid_username",
)


class PasswordValidator:
    min_length = 10
    max_length = 25
    special_characters = string.punctuation
    allowed_characters = string.ascii_letters + string.digits + special_characters + " "

    def validate(self, password, user=None):
        errors = []
        if len(password) < self.min_length:
            errors.append(
                ValidationError(
                    "Пароль должен содержать не менее 10 символов.",
                    code="password_too_short",
                )
            )
        if len(password) > self.max_length:
            errors.append(
                ValidationError(
                    "Пароль должен содержать не более 25 символов.",
                    code="password_too_long",
                )
            )
        if any(character not in self.allowed_characters for character in password):
            errors.append(
                ValidationError(
                    "В пароле допускаются латинские буквы, цифры, пробелы и спецсимволы, например !, @, # или _.",
                    code="password_invalid_characters",
                )
            )
        if sum(character in string.digits for character in password) < 2:
            errors.append(
                ValidationError(
                    "Пароль должен содержать не менее двух цифр (0–9).",
                    code="password_too_few_digits",
                )
            )
        if not any(character in self.special_characters for character in password):
            errors.append(
                ValidationError(
                    "Добавьте в пароль хотя бы один спецсимвол, например !, @, # или _.",
                    code="password_missing_special_character",
                )
            )
        if user is not None and password.casefold() == user.get_username().casefold():
            errors.append(
                ValidationError(
                    "Пароль должен отличаться от имени пользователя.",
                    code="password_matches_username",
                )
            )
        if errors:
            raise ValidationError(errors)

    def get_help_text(self):
        return (
            "От 10 до 25 символов, минимум две цифры и один спецсимвол. "
            "Буквы — только латинские. Пробелы допустимы."
        )
