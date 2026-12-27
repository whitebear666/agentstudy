"""Normalize ingredient aliases and reject obvious non-ingredient shopping rows."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Iterable, Tuple

import yaml

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def _load_rules() -> tuple[Dict[str, str], set[str], list[re.Pattern[str]]]:
    aliases: Dict[str, str] = {}
    raw = yaml.safe_load((DATA_DIR / "ingredient_synonyms.yaml").read_text(encoding="utf-8")) or {}
    for canonical, names in raw.get("canonical", {}).items():
        aliases[canonical] = canonical
        aliases.update({str(name): canonical for name in names})
    excluded = yaml.safe_load((DATA_DIR / "non_ingredients.yaml").read_text(encoding="utf-8")) or {}
    return aliases, set(excluded.get("exact", [])), [re.compile(p, re.I) for p in excluded.get("patterns", [])]


ALIASES, NON_INGREDIENTS, NON_INGREDIENT_PATTERNS = _load_rules()
_ALIAS_LOOKUP = {key.casefold(): value.casefold() for key, value in ALIASES.items()}
_ALIAS_PATTERN = re.compile("|".join(re.escape(key) for key in sorted(_ALIAS_LOOKUP, key=len, reverse=True)))


def matches_avoid(name: str, ingredients: Dict[str, str], avoid) -> bool:
    """匹配菜名和食材中的直接名称及已知别名，不推断隐含过敏原。"""
    def canonicalize(value):
        value = str(value).strip().casefold()
        return _ALIAS_PATTERN.sub(lambda match: _ALIAS_LOOKUP[match.group()], value) if _ALIAS_LOOKUP else value

    names = [str(name).casefold(), *(str(key).casefold() for key in ingredients)]
    normalized = [canonicalize(value) for value in names]
    for term in avoid or ():
        raw = str(term).strip().casefold()
        if raw and (any(raw in value for value in names) or any(canonicalize(raw) in value for value in normalized)):
            return True
    return False


def normalize_shopping(items: Dict[str, str]) -> Dict[str, str]:
    return merge_shopping(items.items())


def merge_shopping(items: Iterable[Tuple[str, str]]) -> Dict[str, str]:
    """合并来自不同菜谱的同名食材，保留无法合并的原始用量。"""
    normalized: Dict[str, str] = {}
    for raw_name, quantity in items:
        name = str(raw_name).strip()
        if not name or name in NON_INGREDIENTS or any(p.search(name) for p in NON_INGREDIENT_PATTERNS):
            continue
        canonical = ALIASES.get(name, name)
        quantity = str(quantity).strip()
        if canonical in normalized:
            previous = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(\D*)\s*", normalized[canonical])
            current = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(\D*)\s*", quantity)
            if previous and current and previous.group(2).strip() == current.group(2).strip():
                total = float(previous.group(1)) + float(current.group(1))
                number = str(int(total)) if total.is_integer() else str(total)
                normalized[canonical] = f"{number}{previous.group(2).strip()}"
            else:
                normalized[canonical] = f"{normalized[canonical]} + {quantity}"
        else:
            normalized[canonical] = quantity
    return normalized
