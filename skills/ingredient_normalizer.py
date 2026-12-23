"""Normalize ingredient aliases and reject obvious non-ingredient shopping rows."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict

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


def normalize_shopping(items: Dict[str, str]) -> Dict[str, str]:
    normalized: Dict[str, str] = {}
    for raw_name, quantity in items.items():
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
