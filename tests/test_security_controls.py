import re

from main_window import MainWindow
from password_dialog import validate_new_password


def test_temporary_password_is_long_and_complex():
    password = MainWindow._generate_temporary_password()
    assert len(password) >= 16
    assert re.search(r"[A-Z]", password)
    assert re.search(r"[a-z]", password)
    assert re.search(r"\d", password)
    assert re.search(r"[^A-Za-z0-9]", password)


def test_temporary_passwords_are_unique_in_batch():
    passwords = {MainWindow._generate_temporary_password() for _ in range(100)}
    assert len(passwords) == 100


def test_password_policy_accepts_strong_password():
    assert validate_new_password(
        "OldPassword1!", "NewStrongPassword9#", "NewStrongPassword9#", "reader01"
    ) is None


def test_password_policy_rejects_short_password():
    assert "12 символов" in validate_new_password(
        "OldPassword1!", "Short1!", "Short1!", "reader01"
    )


def test_password_policy_rejects_password_containing_login():
    assert "логин" in validate_new_password(
        "OldPassword1!", "Reader01Strong#9", "Reader01Strong#9", "reader01"
    )


def test_password_policy_rejects_password_without_special_character():
    assert "специальный символ" in validate_new_password(
        "OldPassword1!", "NewStrongPassword99", "NewStrongPassword99", "reader01"
    )
