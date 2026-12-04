"""V2: the skill taxonomy data is large, consistent and covers the legacy skills."""
import json

import pytest

from app.services import skill_taxonomy as tx
from app.services.skill_extractor import SKILL_TAXONOMY


@pytest.fixture(scope="module")
def taxonomy():
    tx.load_taxonomy.cache_clear()
    return tx.load_taxonomy()


def test_taxonomy_has_at_least_500_skills(taxonomy):
    assert len(taxonomy.skills) >= 500


def test_taxonomy_has_no_problems(taxonomy):
    assert tx.validate_taxonomy(taxonomy) == []


def test_every_legacy_skill_and_alias_is_still_known(taxonomy):
    missing = []
    for name, aliases in SKILL_TAXONOMY.items():
        if taxonomy.canonical(name) != name:
            missing.append(name)
        for alias in aliases:
            if taxonomy.canonical(alias) != name:
                missing.append(f"{name}:{alias}")
    assert missing == []


def test_lookup_is_case_and_space_insensitive(taxonomy):
    assert taxonomy.canonical("  PostgreSQL ") == "PostgreSQL"
    assert taxonomy.canonical("K8S") == "Kubernetes"
    assert taxonomy.canonical("not a skill at all") is None


def test_categories_cover_the_expected_groups(taxonomy):
    assert {"Programming Languages", "Cloud & DevOps", "Data, ML & AI", "Security"} <= set(taxonomy.categories)
    assert taxonomy.category_of("Docker") == "Cloud & DevOps"


def test_ambiguous_aliases_are_flagged(taxonomy):
    assert taxonomy.is_ambiguous("go")
    assert not taxonomy.is_ambiguous("postgresql")


def test_validation_reports_alias_collisions(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps([
        {"name": "Alpha", "category": "X", "aliases": ["shared"]},
        {"name": "Beta", "category": "X", "aliases": ["shared"]},
    ]), encoding="utf-8")
    broken = tx._read_files(tmp_path)
    assert any("shared" in p for p in tx.validate_taxonomy(broken))


def test_validation_reports_duplicates_and_bad_entries(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps([
        {"name": "Alpha", "category": "X"},
        {"name": "alpha", "category": "X"},
        {"category": "X"},
    ]), encoding="utf-8")
    problems = tx.validate_taxonomy(tx._read_files(tmp_path))
    assert any("duplicate" in p for p in problems)
    assert any("needs 'name'" in p for p in problems)


def test_unreadable_file_is_reported_not_raised(tmp_path):
    (tmp_path / "a.json").write_text("{not json", encoding="utf-8")
    assert any("JSON" in p for p in tx.validate_taxonomy(tx._read_files(tmp_path)))
