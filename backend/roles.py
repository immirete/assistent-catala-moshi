"""Rols de l'assistent: prompt de sistema, veu TTS i salutacions inicials.

El fitxer de rols (per defecte ``roles.json`` a l'arrel, configurable amb
``ROLES_FILE``) defineix perfils que la UI pot triar en crear una sessió.
Cada rol determina el system prompt del LLM, la veu i velocitat del TTS
(opcionals) i una llista de salutacions pre-generades per obrir la conversa.
"""

from __future__ import annotations

import json
import random
from functools import lru_cache

from .config import settings


class RoleError(ValueError):
    """Rol inexistent o fitxer de rols no vàlid."""


@lru_cache(maxsize=1)
def _load() -> dict:
    path = settings.roles_file
    if not path.is_file():
        raise RoleError(f"No existeix el fitxer de rols: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RoleError(f"JSON de rols invàlid ({path}): {exc}") from exc
    roles = data.get("roles")
    if not isinstance(roles, dict) or not roles:
        raise RoleError(f"El fitxer de rols ha de tenir un objecte 'roles' no buit: {path}")
    for role_id, role in roles.items():
        if not isinstance(role, dict):
            raise RoleError(f"El rol '{role_id}' ha de ser un objecte.")
        if not role.get("label"):
            raise RoleError(f"El rol '{role_id}' no té 'label'.")
        if not role.get("system_prompt"):
            raise RoleError(f"El rol '{role_id}' no té 'system_prompt'.")
        greetings = role.get("greetings", [])
        if not isinstance(greetings, list) or not all(isinstance(g, str) and g.strip() for g in greetings):
            raise RoleError(f"El rol '{role_id}' ha de tenir 'greetings' com a llista de textos.")
    return data


def default_role_id() -> str:
    data = _load()
    default = data.get("default_role") or next(iter(data["roles"]))
    if default not in data["roles"]:
        raise RoleError(f"default_role '{default}' no existeix a 'roles'.")
    return default


def list_roles() -> list[dict]:
    """Retorna la llista de rols per a la UI: id, label i si és el per defecte."""
    data = _load()
    default = default_role_id()
    return [
        {"id": role_id, "label": role["label"], "default": role_id == default}
        for role_id, role in data["roles"].items()
    ]


def get_role(role_id: str | None = None) -> dict:
    """Retorna el rol demanat (o el per defecte) amb el seu id inclòs."""
    data = _load()
    chosen = role_id or default_role_id()
    if chosen not in data["roles"]:
        raise RoleError(f"No existeix el rol '{chosen}'. Disponibles: {', '.join(data['roles'])}")
    role = dict(data["roles"][chosen])
    role["id"] = chosen
    return role


def pick_greeting(role: dict) -> str:
    """Tria una salutació del rol; si no en té, retorna una de neutra."""
    greetings = [g for g in role.get("greetings", []) if g.strip()]
    if not greetings:
        return "Hola! En què et puc ajudar?"
    return random.choice(greetings)
