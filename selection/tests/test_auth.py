from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from selection.forms import RegisterForm


class RegistrationPolicyTests(SimpleTestCase):
    def test_username_accepts_only_ascii_letters_digits_and_underscore(self):
        field = RegisterForm().fields["username"]
        for username in ("a", "User_123", "a" * 20):
            with self.subTest(username=username):
                self.assertEqual(field.clean(username), username)
        for username in (
            "",
            "a" * 21,
            "Иван",
            "René",
            "Ｕser12",
            "user١٢",
            "user.name",
            "user-name",
            "user@name",
            "user+name",
            "user name",
            " user",
            "user\n",
        ):
            with self.subTest(username=username):
                with self.assertRaises(ValidationError):
                    field.clean(username)

    def test_password_accepts_boundaries_and_preserves_spaces(self):
        user = get_user_model()(username="sample_user")
        for password in ("abcdefg12!", "a" * 22 + "12!", " abcde12! ", "abcdefg12_", "password12!"):
            with self.subTest(password=password):
                password_validation.validate_password(password, user)
        field = RegisterForm().fields["password1"]
        self.assertEqual(field.clean(" abcde12! "), " abcde12! ")

    def test_password_rejects_each_invalid_requirement(self):
        user = get_user_model()(username="Sample_123")
        examples = (
            ("abcdef12!", "password_too_short"),
            ("a" * 23 + "12!", "password_too_long"),
            ("abcdefgh1!", "password_too_few_digits"),
            ("abcdefgh12", "password_missing_special_character"),
            ("abcdefg12 ", "password_missing_special_character"),
            ("пароль123!", "password_invalid_characters"),
            ("abcdefg١٢!", "password_invalid_characters"),
            ("abcdefg12!\t", "password_invalid_characters"),
            ("abcdefg12!\n", "password_invalid_characters"),
            ("sAMPLE_123", "password_matches_username"),
        )
        for password, expected_code in examples:
            with self.subTest(password=password):
                with self.assertRaises(ValidationError) as caught:
                    password_validation.validate_password(password, user)
                self.assertIn(expected_code, [error.code for error in caught.exception.error_list])


class RegistrationFlowTests(TestCase):
    def test_form_displays_agreed_help_and_input_limits(self):
        response = self.client.get(reverse("selection:register"))
        self.assertContains(response, "Имя пользователя должно содержать не более 20 символов.")
        self.assertContains(
            response, "Допускаются латинские буквы, цифры и знак подчёркивания (_)."
        )
        self.assertContains(response, "От 10 до 25 символов, минимум две цифры и один спецсимвол.")
        self.assertNotContains(response, "слишком похож")
        self.assertNotContains(response, "распространенным")
        for name in ("password1", "password2"):
            attrs = response.context["form"].fields[name].widget.attrs
            self.assertEqual(attrs["minlength"], 10)
            self.assertEqual(attrs["maxlength"], 25)

    def test_registration_saves_hash_and_authenticates(self):
        password = " abcde12! "
        response = self.client.post(
            reverse("selection:register"),
            {
                "username": "New_user12",
                "password1": password,
                "password2": password,
            },
        )
        self.assertRedirects(response, reverse("selection:dashboard"))
        user = get_user_model().objects.get(username="New_user12")
        self.assertTrue(user.check_password(password))
        self.assertNotEqual(user.password, password)
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))

    def test_server_rejects_invalid_username_password_and_confirmation(self):
        examples = (
            (
                {"username": "wrong.name", "password1": "abcdefg12!", "password2": "abcdefg12!"},
                "username",
            ),
            (
                {"username": "new_user", "password1": "abcdefgh12", "password2": "abcdefgh12"},
                "password2",
            ),
            (
                {
                    "username": "new_user",
                    "password1": "a" * 23 + "12!",
                    "password2": "a" * 23 + "12!",
                },
                "password2",
            ),
            (
                {"username": "Sample_123", "password1": "sAMPLE_123", "password2": "sAMPLE_123"},
                "password2",
            ),
            (
                {"username": "new_user", "password1": "abcdefg12!", "password2": "abcdefg34!"},
                "password2",
            ),
        )
        for data, expected_field in examples:
            with self.subTest(username=data["username"], expected_field=expected_field):
                response = self.client.post(reverse("selection:register"), data)
                self.assertEqual(response.status_code, 200)
                self.assertIn(expected_field, response.context["form"].errors)
                self.assertFalse(
                    get_user_model().objects.filter(username=data["username"]).exists()
                )
        self.assertContains(response, "Пароли не совпадают.")

    def test_existing_account_can_log_in_with_its_saved_credentials(self):
        user = get_user_model().objects.create_user(
            username="старый.логин", password="saved-old-password"
        )
        response = self.client.post(
            reverse("login"), {"username": user.username, "password": "saved-old-password"}
        )
        self.assertRedirects(response, reverse("selection:dashboard"))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
