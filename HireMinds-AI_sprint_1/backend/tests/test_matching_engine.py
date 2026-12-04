"""V5: corpus-fitted lexical scoring, cached embeddings, requirement and section matching."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from app.services import ats_service, embedding_cache, matching_engine as me


def resume(**kw):
    base = dict(
        id=1, user_id=1,
        raw_text=("Built REST APIs with FastAPI and Python for a payments platform. "
                  "Deployed services with Docker on AWS. Led a team of four engineers."),
        extracted_skills=["Python", "FastAPI", "Docker", "Amazon Web Services (AWS)"],
        extracted_education=[{"degree": "B.Tech", "institution_context": "X Institute", "year": "2019"}],
        extracted_experience={"estimated_years": 3.0},
        extracted_projects=[],
        is_reviewed_by_candidate=False, candidate_corrected_data=None,
        parsed_resume=None, total_experience_months=None,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def job(**kw):
    base = dict(
        id=2, title="Backend Engineer", company_name="Acme",
        description=("We build payment APIs. Experience with Python and FastAPI is required. "
                     "Responsible for deploying services to the cloud. Strong communication."),
        required_skills=["Python", "FastAPI", "Kubernetes"], preferred_skills=["Docker"],
        min_experience_years=2.0, required_education="Bachelor's Degree",
    )
    base.update(kw)
    return SimpleNamespace(**base)


# ---- corpus-fitted lexical scoring ------------------------------------------
DOCS = [
    "python fastapi backend engineer building apis with docker and kubernetes",
    "react typescript frontend developer building user interfaces",
    "data engineer with spark airflow and python pipelines",
    "devops engineer kubernetes terraform aws docker pipelines",
]


def test_rare_terms_weigh_more_than_common_ones():
    corpus = me.JobCorpus(DOCS)
    assert corpus.idf("terraform") > corpus.idf("python")
    assert corpus.idf("never-seen-term") > corpus.idf("terraform")


def test_bm25_prefers_the_document_with_the_query_terms():
    corpus = me.JobCorpus(DOCS)
    match = corpus.bm25("kubernetes terraform", "experienced with kubernetes and terraform on aws")
    other = corpus.bm25("kubernetes terraform", "experienced baker of sourdough bread")
    assert match > other == 0.0


def test_bm25_coverage_is_between_zero_and_one_and_ranks_fit():
    corpus = me.JobCorpus(DOCS)
    job_text = DOCS[0]
    good = corpus.bm25_coverage(job_text, "python fastapi backend apis docker kubernetes engineer")
    poor = corpus.bm25_coverage(job_text, "react typescript user interfaces")
    assert 0.0 <= poor < good <= 1.0


def test_tfidf_uses_corpus_statistics_not_just_the_pair():
    corpus = me.JobCorpus(DOCS)
    close = corpus.tfidf_similarity("python fastapi kubernetes", DOCS[0])
    far = corpus.tfidf_similarity("react typescript", DOCS[0])
    assert close > far


def test_tiny_corpus_is_not_usable_and_returns_none():
    corpus = me.JobCorpus(["only one job"])
    assert not corpus.usable
    assert corpus.bm25_coverage("a", "b") is None and corpus.tfidf_similarity("a", "b") is None


def test_tokenizer_keeps_symbol_skills_and_drops_noise():
    assert me.tokenize("The C++ and C# developer, with Node.js") == ["c++", "c#", "developer", "node.js"]


# ---- embedding cache ----------------------------------------------------------
def test_embedding_cache_encodes_each_text_once():
    cache = embedding_cache.EmbeddingCache()
    calls = []

    def encode(texts):
        calls.append(list(texts))
        return np.array([[float(len(t)), 1.0] for t in texts])

    first = cache.embed(["alpha", "beta"], encode)
    second = cache.embed(["beta", "gamma", "alpha"], encode)
    assert calls == [["alpha", "beta"], ["gamma"]]
    assert second[0].tolist() == first[1].tolist() and second[2].tolist() == first[0].tolist()
    assert cache.hits == 2 and cache.misses == 3


def test_embedding_cache_is_bounded_and_evicts_oldest():
    cache = embedding_cache.EmbeddingCache(max_entries=2)
    encode = lambda texts: np.ones((len(texts), 2))  # noqa: E731
    cache.embed(["a", "b", "c"], encode)
    assert len(cache) == 2
    calls = []
    cache.embed(["a"], lambda t: calls.append(t) or np.ones((1, 2)))
    assert calls == [["a"]]  # "a" was evicted


def test_semantic_similarity_uses_the_cache(monkeypatch):
    from app.services import semantic_matcher

    encoded = []

    class FakeModel:
        def encode(self, texts, **_k):
            encoded.append(list(texts))
            return np.array([[1.0, 0.0] if "x" in t else [0.0, 1.0] for t in texts])

    embedding_cache.shared_cache.clear()
    monkeypatch.setattr(semantic_matcher, "_model", FakeModel())
    assert semantic_matcher.compute_semantic_similarity_optional("x one", "x two") == 1.0
    assert semantic_matcher.compute_semantic_similarity_optional("x one", "y two") == 0.0
    assert encoded == [["x one", "x two"], ["y two"]]
    embedding_cache.shared_cache.clear()


def test_loaded_encoder_is_none_until_the_model_is_loaded(monkeypatch):
    from app.services import semantic_matcher

    monkeypatch.setattr(semantic_matcher, "_model", None)
    assert embedding_cache.loaded_encoder() is None


# ---- requirement-level matching ------------------------------------------------
def by_requirement(result):
    return {i["requirement"]: i for i in result["items"]}


def test_skill_requirements_covered_missing_with_evidence():
    result = me.match_requirements(resume(), job())
    items = by_requirement(result)
    assert items["Python"]["status"] == "covered"
    assert "FastAPI" in items["FastAPI"]["evidence"]
    assert items["Kubernetes"]["status"] == "missing" and items["Kubernetes"]["evidence"] is None
    assert items["Docker"]["importance"] == "preferred" and items["Docker"]["status"] == "covered"
    summary = result["summary"]
    assert summary["missing"] >= 1 and summary["covered"] >= 3
    assert summary["required_coverage_pct"] == pytest.approx((1 + 1 + 0) / 3 * 100, abs=0.1)


def test_alias_in_resume_still_counts_as_covered():
    r = resume(extracted_skills=["k8s", "Python"], raw_text="Ran k8s clusters in production.")
    items = by_requirement(me.match_requirements(r, job()))
    assert items["Kubernetes"]["status"] == "covered"
    assert "k8s" in items["Kubernetes"]["evidence"]


def test_related_skill_is_partial_credit(monkeypatch):
    from app.services.skill_taxonomy import Skill, Taxonomy

    tax = Taxonomy()
    tax.skills = {
        "Django": Skill("Django", "W", ("django",), related=("Flask",)),
        "Flask": Skill("Flask", "W", ("flask",)),
    }
    tax.alias_to_skill = {"django": "Django", "flask": "Flask"}
    monkeypatch.setattr(me, "load_taxonomy", lambda: tax)
    r = resume(extracted_skills=["Flask"], raw_text="Built services in Flask.")
    item = by_requirement(me.match_requirements(r, job(required_skills=["Django"], preferred_skills=[])))["Django"]
    assert item["status"] == "partial" and item["related_skill"] == "Flask" and item["score"] == 0.5


def test_statement_requirements_use_skills_then_keyword_overlap():
    r = resume(raw_text="Python and FastAPI APIs. Spent two years deploying services to the cloud on AWS.")
    result = me.match_requirements(r, job())
    statements = [i for i in result["items"] if i["kind"] == "statement"]
    assert statements, "description lines with requirement cues become requirements"
    python_line = next(i for i in statements if "Python and FastAPI" in i["requirement"])
    assert python_line["status"] == "covered"
    deploy = next(i for i in statements if "deploying" in i["requirement"])
    assert deploy["status"] in {"covered", "partial"} and deploy["evidence"]


def test_embedding_marks_paraphrase_when_an_encoder_is_available():
    sentences_marker = "Orchestrated container workloads"
    r = resume(extracted_skills=[], raw_text=sentences_marker + ". Wrote docs.")

    def encoder(texts):
        return np.array([[1.0, 0.0] if ("container" in t.lower() or t == "Kubernetes") else [0.0, 1.0]
                         for t in texts])

    items = by_requirement(me.match_requirements(r, job(required_skills=["Kubernetes"], preferred_skills=[]),
                                                  encoder=encoder))
    assert items["Kubernetes"]["status"] == "partial"
    assert items["Kubernetes"]["matched_via"] == "semantic"
    assert items["Kubernetes"]["evidence"].startswith(sentences_marker)


def test_job_without_requirements_gives_no_coverage_figure():
    result = me.match_requirements(resume(), job(required_skills=[], preferred_skills=[], description="Hello."))
    assert result["items"] == [] and result["summary"]["required_coverage_pct"] is None


# ---- section comparison ----------------------------------------------------------
def sections(result):
    return {s["section"]: s for s in result}


def test_section_comparison_verdicts():
    r = resume(parsed_resume={"projects": [{"title": "P", "tech_stack": ["Python", "FastAPI"]}]},
               total_experience_months=48)
    j = job()
    reqs = me.match_requirements(r, j)
    secs = sections(me.compare_sections(r, j, reqs))
    assert secs["skills"]["status"] == "adequate"          # 67% of required skills
    assert secs["experience"]["status"] == "strong" and secs["experience"]["years_found"] == 4.0
    assert secs["education"]["status"] == "strong"
    assert secs["projects"]["status"] == "strong" and secs["projects"]["shared_skills"] == ["FastAPI", "Python"]


def test_section_comparison_reports_unknown_instead_of_zero():
    r = resume(extracted_education=[], extracted_experience={}, extracted_skills=[], raw_text="")
    j = job(min_experience_years=3, required_skills=[], preferred_skills=[])
    secs = sections(me.compare_sections(r, j, me.match_requirements(r, j)))
    assert {secs[k]["status"] for k in ("skills", "experience", "education", "projects")} == {"unknown"}


def test_experience_below_requirement_is_weak():
    r = resume(total_experience_months=6)
    j = job(min_experience_years=4)
    secs = sections(me.compare_sections(r, j, me.match_requirements(r, j)))
    assert secs["experience"]["status"] == "weak"


# ---- ATS integration (additive) ---------------------------------------------------
def test_ats_breakdown_gains_new_keys_without_changing_the_score_contract():
    result = ats_service.compute_ats_score(resume(), job(), use_semantic=False)
    breakdown = result["breakdown"]
    assert breakdown["formula"] == "ATS = 0.40K + 0.25E + 0.15D + 0.10P + 0.10M"
    assert len(breakdown["components"]) == 5
    assert 0 <= result["ats_score"] <= 100
    assert breakdown["requirement_matches"]["summary"]["covered"] >= 1
    assert {s["section"] for s in breakdown["section_comparison"]} == {"skills", "experience", "education", "projects"}
    assert breakdown["matching_engine_version"] == me.ENGINE_VERSION
    json.dumps(breakdown, default=str)


def test_score_is_identical_with_and_without_the_extras(monkeypatch):
    with_extras = ats_service.compute_ats_score(resume(), job(), use_semantic=False)["ats_score"]
    monkeypatch.setattr(me, "requirement_breakdown", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    without = ats_service.compute_ats_score(resume(), job(), use_semantic=False)
    assert without["ats_score"] == with_extras
    assert "requirement_matches" not in without["breakdown"]


def test_weights_and_signatures_are_unchanged():
    import inspect

    assert ats_service.get_weights() == {"skills": 0.40, "experience": 0.25, "education": 0.15,
                                         "projects": 0.10, "semantic": 0.10}
    assert list(inspect.signature(ats_service.compute_ats_score).parameters) == [
        "resume", "job", "use_semantic", "semantic_score"]
    assert list(inspect.signature(ats_service.compute_and_store).parameters) == [
        "db", "resume", "job", "use_semantic"]
