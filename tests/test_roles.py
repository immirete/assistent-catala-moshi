"""Tests del catàleg de rols."""
import pytest

from backend import roles


def test_default_role_exists():
    role = roles.get_role()
    assert role["id"] == roles.default_role_id()
    assert role["system_prompt"]
    assert role["greetings"]


def test_list_roles_marks_default():
    items = roles.list_roles()
    assert any(item["default"] for item in items)
    assert all({"id", "label"} <= set(item) for item in items)


def test_unknown_role_raises():
    with pytest.raises(roles.RoleError):
        roles.get_role("no_existeix")


def test_pick_greeting_from_role():
    role = roles.get_role()
    assert roles.pick_greeting(role) in role["greetings"]
