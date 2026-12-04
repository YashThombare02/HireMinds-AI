"""
Skill taxonomy loader.

The taxonomy lives in ``app/data/skills/*.json`` (one file per category, loosely
aligned with ESCO / O*NET technology groupings). This module only reads and
validates it; matching logic lives in ``skill_extractor_v2``.

Why a loader with validation: the data is edited by hand, and one alias that
points at two skills silently makes one of them unmatchable (the last file read
wins). ``validate_taxonomy`` turns that into a test failure instead.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Tuple

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "skills"

_ALIAS_MAX_LEN = 40


@dataclass(frozen=True)
class Skill:
    name: str
    category: str
    aliases: Tuple[str, ...]
    # Aliases that are also ordinary words or one/two letters ("go", "swift", "r").
    # They only count when the surrounding text looks technical.
    ambiguous: FrozenSet[str] = frozenset()
    related: Tuple[str, ...] = ()


@dataclass
class Taxonomy:
    skills: Dict[str, Skill] = field(default_factory=dict)          # canonical name -> Skill
    alias_to_skill: Dict[str, str] = field(default_factory=dict)    # lowercase alias -> canonical name
    problems: List[str] = field(default_factory=list)               # load-time problems

    @property
    def categories(self) -> List[str]:
        return sorted({s.category for s in self.skills.values()})

    def canonical(self, text: str) -> Optional[str]:
        """Canonical name for a skill name or alias (case-insensitive), else None."""
        return self.alias_to_skill.get(_norm(text))

    def category_of(self, text: str) -> Optional[str]:
        name = self.canonical(text)
        return self.skills[name].category if name else None

    def is_ambiguous(self, alias: str) -> bool:
        name = self.alias_to_skill.get(_norm(alias))
        return bool(name) and _norm(alias) in self.skills[name].ambiguous


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _read_files(data_dir: Path) -> Taxonomy:
    taxonomy = Taxonomy()
    for path in sorted(data_dir.glob("*.json")):
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            taxonomy.problems.append(f"{path.name}: cannot be read as JSON ({exc})")
            continue
        if not isinstance(entries, list):
            taxonomy.problems.append(f"{path.name}: top level must be a list")
            continue
        for index, entry in enumerate(entries):
            where = f"{path.name}[{index}]"
            if not isinstance(entry, dict) or not entry.get("name") or not entry.get("category"):
                taxonomy.problems.append(f"{where}: needs 'name' and 'category'")
                continue
            name = str(entry["name"]).strip()
            if name.lower() in {n.lower() for n in taxonomy.skills}:
                taxonomy.problems.append(f"{where}: duplicate skill name '{name}'")
                continue
            aliases = []
            for raw in entry.get("aliases") or []:
                alias = _norm(str(raw))
                if not alias or len(alias) > _ALIAS_MAX_LEN:
                    taxonomy.problems.append(f"{where} ({name}): bad alias {raw!r}")
                    continue
                if alias not in aliases:
                    aliases.append(alias)
            own = _norm(name)
            if own not in aliases:
                aliases.insert(0, own)
            ambiguous = frozenset(_norm(a) for a in entry.get("ambiguous_aliases") or [])
            stray = ambiguous - set(aliases)
            if stray:
                taxonomy.problems.append(f"{where} ({name}): ambiguous_aliases not in aliases: {sorted(stray)}")
            taxonomy.skills[name] = Skill(
                name=name,
                category=str(entry["category"]).strip(),
                aliases=tuple(aliases),
                ambiguous=ambiguous & set(aliases),
                related=tuple(entry.get("related") or ()),
            )
    for skill in taxonomy.skills.values():
        for alias in skill.aliases:
            owner = taxonomy.alias_to_skill.get(alias)
            if owner and owner != skill.name:
                taxonomy.problems.append(f"alias '{alias}' belongs to both '{owner}' and '{skill.name}'")
                continue
            taxonomy.alias_to_skill[alias] = skill.name
    for skill in taxonomy.skills.values():
        for other in skill.related:
            if other not in taxonomy.skills:
                taxonomy.problems.append(f"'{skill.name}' lists unknown related skill '{other}'")
    return taxonomy


@lru_cache(maxsize=1)
def load_taxonomy() -> Taxonomy:
    return _read_files(DATA_DIR)


def validate_taxonomy(taxonomy: Optional[Taxonomy] = None) -> List[str]:
    """Human-readable problems; an empty list means the data is consistent."""
    taxonomy = taxonomy or load_taxonomy()
    problems = list(taxonomy.problems)
    if not taxonomy.skills:
        problems.append("taxonomy is empty")
    return problems
