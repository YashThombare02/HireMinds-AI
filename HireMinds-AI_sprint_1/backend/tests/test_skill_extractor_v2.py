"""V3: the taxonomy-driven extractor. A small fixed taxonomy keeps these tests exact."""
import json

import numpy as np
import pytest

from app.core.config import settings
from app.services import skill_extractor, skill_extractor_v2 as v2
from app.services.skill_taxonomy import _read_files

ENTRIES = [
    {"name": "Python", "category": "L", "aliases": ["python", "py"], "ambiguous_aliases": ["py"]},
    {"name": "Go", "category": "L", "aliases": ["go", "golang"], "ambiguous_aliases": ["go"]},
    {"name": "R", "category": "L", "aliases": ["r", "r language"], "ambiguous_aliases": ["r"]},
    {"name": "C++", "category": "L", "aliases": ["c++", "cpp"]},
    {"name": "C#", "category": "L", "aliases": ["c#", "csharp"]},
    {"name": "JavaScript", "category": "L", "aliases": ["javascript", "js"]},
    {"name": "PostgreSQL", "category": "D", "aliases": ["postgresql", "postgres"]},
    {"name": "Kubernetes", "category": "C", "aliases": ["kubernetes", "k8s"]},
    {"name": "Machine Learning", "category": "M", "aliases": ["machine learning", "ml"]},
    {"name": "Node.js", "category": "W", "aliases": ["node.js", "nodejs"]},
    {"name": "Scikit-Learn", "category": "M", "aliases": ["scikit-learn", "sklearn"]},
    {"name": "Spring Boot", "category": "W", "aliases": ["spring boot", "spring"], "ambiguous_aliases": ["spring"]},
    {"name": "Docker", "category": "C", "aliases": ["docker"]},
]


@pytest.fixture(scope="module")
def tax(tmp_path_factory):
    folder = tmp_path_factory.mktemp("tax")
    (folder / "t.json").write_text(json.dumps(ENTRIES), encoding="utf-8")
    return _read_files(folder)


def skills(tax, text, **kw):
    return v2.extract_skills(text, taxonomy=tax, **kw)


def test_boundaries_do_not_match_inside_words(tax):
    assert skills(tax, "Pythonic pythons and jsonify, mldata") == []


def test_symbol_skills_match(tax):
    assert set(skills(tax, "SKILLS\nC++, C#, Node.js")) == {"C++", "C#", "Node.js"}


def test_aliases_and_hyphen_space_variants(tax):
    found = skills(tax, "SKILLS\nk8s, sklearn, machine-learning, Machine   Learning")
    assert set(found) == {"Kubernetes", "Scikit-Learn", "Machine Learning"}


def test_longer_phrase_wins_over_its_prefix(tax):
    assert skills(tax, "SKILLS\nSpring Boot") == ["Spring Boot"]


def test_english_go_and_spring_are_not_skills(tax):
    assert skills(tax, "I like to go to the market in spring. Let us go.") == []


def test_ambiguous_alias_counts_in_a_skills_list(tax):
    assert set(skills(tax, "SKILLS\nGo, R, Python")) == {"Go", "R", "Python"}


def test_ambiguous_alias_counts_with_technical_context(tax):
    assert "Go" in skills(tax, "Built backend services using Go and Docker.")


def test_lowercase_ambiguous_word_never_counts(tax):
    assert skills(tax, "Experience in docker and go to production") == ["Docker"]


def test_typo_and_split_word_are_recovered(tax):
    found = skills(tax, "SKILLS\nJavascipt, Postgre SQL, Kubernets")
    assert {"JavaScript", "PostgreSQL", "Kubernetes"} <= set(found)


def test_fuzzy_can_be_switched_off(tax):
    assert skills(tax, "SKILLS\nJavascipt", fuzzy=False) == []


def test_fuzzy_does_not_invent_skills_from_common_words(tax):
    text = "EXPERIENCE\nManaged a team that delivered reliable software products on schedule."
    assert skills(tax, text) == []


def test_location_weighting_orders_results(tax):
    text = "SUMMARY\nI know Docker a little.\n\nSKILLS\nPython, Kubernetes"
    ranked = skills(tax, text)
    assert ranked.index("Docker") > ranked.index("Python")
    hits = v2.extract_skill_hits(text, taxonomy=tax)
    assert hits["Python"].weight > hits["Docker"].weight
    assert hits["Python"].sections == {"skills"}


def test_repetition_helps_but_is_capped(tax):
    many = "EXPERIENCE\n" + "Docker. " * 50
    hits = v2.extract_skill_hits(many, taxonomy=tax)
    assert hits["Docker"].weight <= hits["Docker"].base_weight + 0.2 + 1e-9


def test_inline_skills_heading_is_recognised(tax):
    hits = v2.extract_skill_hits("Skills: Python, Docker", taxonomy=tax)
    assert hits["Python"].sections == {"skills"}


def test_empty_input(tax):
    assert skills(tax, "") == [] and skills(tax, "   \n") == []


def test_embedding_match_for_unseen_phrase_uses_the_encoder(tax):
    names = list(tax.skills)

    def encoder(texts):
        vectors = []
        for text in texts:
            vec = np.zeros(len(names))
            if text in names:
                vec[names.index(text)] = 1.0
            elif text == "container platform":
                vec[names.index("Docker")] = 1.0
            else:
                vec[0] = 0.01
            vectors.append(vec / (np.linalg.norm(vec) or 1.0))
        return np.array(vectors)

    found = skills(tax, "SKILLS\nPython, container platform", encoder=encoder)
    assert "Docker" in found
    hits = v2.extract_skill_hits("SKILLS\ncontainer platform", taxonomy=tax, encoder=encoder)
    assert hits["Docker"].via == {"embedding"}


def test_embedding_failure_keeps_exact_matches(tax):
    def broken(_texts):
        raise RuntimeError("model gone")

    assert skills(tax, "SKILLS\nPython, mystery tool", encoder=broken) == ["Python"]


def test_embeddings_are_not_used_unless_asked(tax, monkeypatch):
    monkeypatch.setattr(settings, "SKILL_EMBEDDING_MATCH_ENABLED", False)
    monkeypatch.setattr(v2, "_default_encoder", lambda: pytest.fail("model must not load"))
    assert skills(tax, "SKILLS\nPython") == ["Python"]


# ---- the public entry point and the flag ------------------------------------
def test_flag_off_uses_the_legacy_extractor(monkeypatch):
    monkeypatch.setattr(settings, "NEW_SKILL_EXTRACTOR_ENABLED", False)
    monkeypatch.setattr(v2, "extract_skills", lambda *_a, **_k: pytest.fail("new extractor must not run"))
    assert "Python" in skill_extractor.extract_skills_from_text("I write Python.")


def test_flag_default_is_on_since_the_benchmark_flip():
    # Flipped after docs/ACCURACY_REPORT.md showed F1 0.849 vs 0.731 for the legacy extractor.
    assert settings.NEW_SKILL_EXTRACTOR_ENABLED is True


def test_flag_on_uses_the_new_extractor(monkeypatch):
    monkeypatch.setattr(settings, "NEW_SKILL_EXTRACTOR_ENABLED", True)
    monkeypatch.setattr(v2, "extract_skills", lambda text, **_k: ["from-new"])
    assert skill_extractor.extract_skills_from_text("anything") == ["from-new"]


def test_flag_on_falls_back_when_the_new_extractor_crashes(monkeypatch):
    monkeypatch.setattr(settings, "NEW_SKILL_EXTRACTOR_ENABLED", True)

    def boom(*_a, **_k):
        raise RuntimeError("bug")

    monkeypatch.setattr(v2, "extract_skills", boom)
    assert "Python" in skill_extractor.extract_skills_from_text("I write Python.")


def test_same_interface_returns_a_list_of_strings(monkeypatch):
    monkeypatch.setattr(settings, "NEW_SKILL_EXTRACTOR_ENABLED", True)
    result = skill_extractor.extract_skills_from_text("SKILLS\nPython, Docker")
    assert isinstance(result, list) and all(isinstance(s, str) for s in result)


def test_new_extractor_beats_legacy_on_the_benchmark():
    """The reason the new extractor exists; if this fails the taxonomy or matcher regressed."""
    from scripts import compare_skill_extractors as cmp

    result = cmp.run()
    assert result["new"]["f1"] > result["legacy"]["f1"]
    assert result["new"]["recall"] > result["legacy"]["recall"]
