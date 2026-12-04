"""
Matching engine (V5): corpus-fitted BM25 / TF-IDF, requirement-level matching with
evidence, and section-by-section comparison.

Everything here is additive. The 0-100 ATS score, its 40/25/15/10/10 weights and
the signatures of ``compute_ats_score`` / ``compute_and_store`` are untouched; the
results land under new keys of the existing breakdown JSON.

No LLM, no network. Embeddings are used only when the MiniLM model is already
loaded in the process (the semantic component loads it); otherwise requirement
matching runs on skills, related skills and keyword overlap.
"""
from __future__ import annotations

import math
import re
import threading
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from app.services.skill_extractor_v2 import extract_skills
from app.services.skill_taxonomy import load_taxonomy

ENGINE_VERSION = "match-v2.0"

_STOPWORDS = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the to was were will with you your we our "
    "this these those their they them such into over under about across per via etc using use used within without "
    "can may must should would could also including include able ability strong good excellent knowledge experience "
    "years year work working team teams role skills skill required requirements preferred plus".split()
)
_TOKEN = re.compile(r"[a-z0-9][a-z0-9+#.\-]*[a-z0-9+#]|[a-z0-9]")


def tokenize(text: str) -> List[str]:
    tokens = [t.strip(".-") for t in _TOKEN.findall((text or "").lower())]
    return [t for t in tokens if t and t not in _STOPWORDS and (len(t) > 1 or t in {"c", "r"})]


# --------------------------------------------------------------------------- #
# Corpus-fitted lexical scoring                                                #
# --------------------------------------------------------------------------- #
class JobCorpus:
    """
    Document frequencies learned from real job descriptions.

    Fitting on the job corpus (not on the two texts being compared) is what makes
    "kubernetes" count for more than "responsibilities": rarity is measured
    against what employers actually write.
    """

    def __init__(self, documents: Sequence[str]):
        self.documents = [d for d in documents if d and d.strip()]
        tokenized = [tokenize(d) for d in self.documents]
        self.size = len(tokenized)
        self.df: Counter = Counter()
        for tokens in tokenized:
            self.df.update(set(tokens))
        self.avg_len = (sum(len(t) for t in tokenized) / self.size) if self.size else 0.0
        self._vectorizer = None

    @property
    def usable(self) -> bool:
        return self.size >= 2

    def idf(self, term: str) -> float:
        # Okapi BM25 idf with the +1 inside the log so it is never negative.
        return math.log(1.0 + (self.size - self.df.get(term, 0) + 0.5) / (self.df.get(term, 0) + 0.5))

    def bm25(self, query: str, document: str, k1: float = 1.5, b: float = 0.75) -> float:
        doc_tokens = tokenize(document)
        if not doc_tokens or not self.usable:
            return 0.0
        tf = Counter(doc_tokens)
        norm = k1 * (1 - b + b * len(doc_tokens) / (self.avg_len or 1.0))
        score = 0.0
        for term in set(tokenize(query)):
            freq = tf.get(term, 0)
            if freq:
                score += self.idf(term) * freq * (k1 + 1) / (freq + norm)
        return score

    def bm25_coverage(self, job_text: str, resume_text: str) -> Optional[float]:
        """
        BM25 of the resume for the job text, divided by the best score a document
        containing exactly the job's own terms would get. 0..1, comparable across jobs.
        """
        if not self.usable:
            return None
        best = self.bm25(job_text, job_text)
        if best <= 0:
            return None
        return round(min(1.0, self.bm25(job_text, resume_text) / best), 4)

    def tfidf_similarity(self, text_a: str, text_b: str) -> Optional[float]:
        if not self.usable:
            return None
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.metrics.pairwise import cosine_similarity

        if self._vectorizer is None:
            self._vectorizer = TfidfVectorizer(
                sublinear_tf=True, analyzer="word", tokenizer=tokenize, token_pattern=None,
                lowercase=False, ngram_range=(1, 2), min_df=1,
            ).fit(self.documents)
        matrix = self._vectorizer.transform([text_a, text_b])
        return round(float(cosine_similarity(matrix[0:1], matrix[1:2])[0][0]), 4)


_corpus_lock = threading.Lock()
_corpus_cache: Dict[str, Any] = {"key": None, "corpus": None}


def get_job_corpus(db) -> JobCorpus:
    """Corpus of all active job texts, rebuilt only when jobs were added or edited."""
    from sqlalchemy import func

    from app.models.job import Job

    count, newest = db.query(func.count(Job.id), func.max(Job.updated_at)).filter(Job.is_active.is_(True)).one()
    key = (count, str(newest))
    with _corpus_lock:
        if _corpus_cache["key"] == key and _corpus_cache["corpus"] is not None:
            return _corpus_cache["corpus"]
    from app.services.ats_service import _job_text

    jobs = db.query(Job).filter(Job.is_active.is_(True)).all()
    corpus = JobCorpus([_job_text(j) for j in jobs])
    with _corpus_lock:
        _corpus_cache.update(key=key, corpus=corpus)
    return corpus


def corpus_signals(db, resume, job) -> Dict[str, Any]:
    """Extra lexical signals for the breakdown; empty when the corpus is too small."""
    from app.services.ats_service import _job_text, sanitize_text_for_scoring

    corpus = get_job_corpus(db)
    if not corpus.usable:
        return {"corpus_size": corpus.size, "note": "Too few jobs to fit corpus statistics."}
    resume_text = sanitize_text_for_scoring(getattr(resume, "raw_text", "") or "")
    job_text = _job_text(job)
    return {
        "corpus_size": corpus.size,
        "tfidf_corpus_similarity": corpus.tfidf_similarity(resume_text, job_text),
        "bm25_coverage": corpus.bm25_coverage(job_text, resume_text),
    }


# --------------------------------------------------------------------------- #
# Requirement-level matching                                                   #
# --------------------------------------------------------------------------- #
_REQ_CUES = re.compile(
    r"\b(experience (?:in|with|of)|knowledge of|proficien\w+|familiar\w*|ability to|must|required|expertise|"
    r"understanding of|hands-on|degree|responsible for|worked? with|strong)\b",
    re.IGNORECASE,
)
_SCORE = {"covered": 1.0, "partial": 0.5, "missing": 0.0}


def _sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [p.strip(" -•*\t") for p in parts if len(p.strip(" -•*\t")) >= 3]


def build_requirements(job) -> List[Dict[str, Any]]:
    """Skill requirements first, then requirement-like sentences from the description."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for importance, skills in (("required", job.required_skills), ("preferred", job.preferred_skills)):
        for skill in skills or []:
            if isinstance(skill, str) and skill.strip() and skill.strip().lower() not in seen:
                seen.add(skill.strip().lower())
                out.append({"text": skill.strip(), "kind": "skill", "importance": importance})
    statements = 0
    for sentence in _sentences(getattr(job, "description", "") or ""):
        if statements >= 8:
            break
        if 25 <= len(sentence) <= 220 and _REQ_CUES.search(sentence) and sentence.lower() not in seen:
            seen.add(sentence.lower())
            out.append({"text": sentence, "kind": "statement", "importance": "required"})
            statements += 1
    return out


def _alias_regex(skill_name: str) -> "re.Pattern[str]":
    taxonomy = load_taxonomy()
    skill = taxonomy.skills.get(taxonomy.canonical(skill_name) or "")
    aliases = list(skill.aliases) if skill else [skill_name.lower()]
    parts = [re.escape(a).replace(r"\ ", r"[\s\-]+") for a in sorted(aliases, key=len, reverse=True)]
    return re.compile(r"(?<![\w#+])(?:" + "|".join(parts) + r")(?![\w#+])", re.IGNORECASE)


def _evidence_for_skill(skill_name: str, sentences: List[str]) -> Optional[str]:
    pattern = _alias_regex(skill_name)
    for sentence in sentences:
        if pattern.search(sentence):
            return sentence[:300]
    return None


def _best_overlap(requirement: str, sentences: List[str]) -> Tuple[float, Optional[str]]:
    wanted = set(tokenize(requirement))
    if not wanted:
        return 0.0, None
    best, best_sentence = 0.0, None
    for sentence in sentences:
        ratio = len(wanted & set(tokenize(sentence))) / len(wanted)
        if ratio > best:
            best, best_sentence = ratio, sentence
    return best, (best_sentence[:300] if best_sentence else None)


def _best_semantic(requirement: str, sentences: List[str], encoder) -> Tuple[float, Optional[str]]:
    if not sentences:
        return 0.0, None
    vectors = np.asarray(encoder([requirement] + sentences[:60]), dtype=float)
    scores = vectors[1:] @ vectors[0]
    idx = int(scores.argmax())
    return float(scores[idx]), sentences[idx][:300]


def _match_skill(requirement: str, resume_skills: set, sentences: List[str], encoder) -> Dict[str, Any]:
    taxonomy = load_taxonomy()
    canonical = taxonomy.canonical(requirement) or requirement
    if canonical in resume_skills:
        evidence = _evidence_for_skill(canonical, sentences)
        return {"status": "covered", "matched_via": "skill", "evidence": evidence or "Listed in the resume skills."}
    skill = taxonomy.skills.get(canonical)
    if skill:
        for related in skill.related:
            if related in resume_skills:
                evidence = _evidence_for_skill(related, sentences)
                return {"status": "partial", "matched_via": "related_skill", "related_skill": related,
                        "evidence": evidence or f"Resume lists the related skill {related}."}
    if encoder is not None:
        score, sentence = _best_semantic(requirement, sentences, encoder)
        if score >= 0.55:
            return {"status": "partial", "matched_via": "semantic", "evidence": sentence,
                    "similarity": round(score, 3)}
    return {"status": "missing", "matched_via": None, "evidence": None}


def _match_statement(requirement: str, resume_skills: set, sentences: List[str], encoder) -> Dict[str, Any]:
    named = extract_skills(requirement)
    if named:
        have = [s for s in named if s in resume_skills]
        if len(have) == len(named):
            return {"status": "covered", "matched_via": "skill",
                    "evidence": _evidence_for_skill(have[0], sentences) or "Listed in the resume skills.",
                    "skills": named}
        if have:
            return {"status": "partial", "matched_via": "skill",
                    "evidence": _evidence_for_skill(have[0], sentences), "skills": named,
                    "missing_skills": [s for s in named if s not in resume_skills]}
    overlap, sentence = _best_overlap(requirement, sentences)
    status = "covered" if overlap >= 0.6 else "partial" if overlap >= 0.3 else "missing"
    result = {"status": status, "matched_via": "keywords" if status != "missing" else None,
              "evidence": sentence if status != "missing" else None, "overlap": round(overlap, 3)}
    if encoder is not None and status != "covered":
        score, sem_sentence = _best_semantic(requirement, sentences, encoder)
        if score >= 0.65:
            return {"status": "covered", "matched_via": "semantic", "evidence": sem_sentence,
                    "similarity": round(score, 3)}
        if score >= 0.5 and status == "missing":
            return {"status": "partial", "matched_via": "semantic", "evidence": sem_sentence,
                    "similarity": round(score, 3)}
    return result


def match_requirements(
    resume, job, encoder: Optional[Callable[[Sequence[str]], Any]] = None
) -> Dict[str, Any]:
    """Each job requirement as covered / partial / missing with the resume sentence that supports it."""
    from app.services.ats_service import _resume_skills, sanitize_text_for_scoring

    taxonomy = load_taxonomy()
    resume_skills = {taxonomy.canonical(s) or s for s in _resume_skills(resume)}
    sentences = _sentences(sanitize_text_for_scoring(getattr(resume, "raw_text", "") or ""))
    items = []
    for req in build_requirements(job):
        matcher = _match_skill if req["kind"] == "skill" else _match_statement
        result = matcher(req["text"], resume_skills, sentences, encoder)
        items.append({"requirement": req["text"], "kind": req["kind"], "importance": req["importance"],
                      "score": _SCORE[result["status"]], **result})
    # Coverage is over the job's required *skills*; description sentences are
    # evidence lines and would dilute it with soft requirements.
    required = [i for i in items if i["importance"] == "required" and i["kind"] == "skill"]
    counts = Counter(i["status"] for i in items)
    coverage = (sum(i["score"] for i in required) / len(required) * 100.0) if required else None
    return {
        "items": items,
        "summary": {
            "covered": counts.get("covered", 0),
            "partial": counts.get("partial", 0),
            "missing": counts.get("missing", 0),
            "required_coverage_pct": round(coverage, 1) if coverage is not None else None,
        },
    }


# --------------------------------------------------------------------------- #
# Section comparison                                                           #
# --------------------------------------------------------------------------- #
def _section(name: str, status: str, detail: str, **extra) -> Dict[str, Any]:
    return {"section": name, "status": status, "detail": detail, **extra}


def compare_sections(resume, job, requirements: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Resume vs job, one verdict per resume section: strong / adequate / weak / unknown."""
    from app.services.ats_service import _degree_level

    sections: List[Dict[str, Any]] = []

    # Skills
    pct = requirements["summary"]["required_coverage_pct"]
    if pct is None:
        sections.append(_section("skills", "unknown", "The job lists no required skills."))
    else:
        status = "strong" if pct >= 80 else "adequate" if pct >= 50 else "weak"
        sections.append(_section("skills", status, f"{pct:.0f}% of required skills are covered.", coverage_pct=pct))

    # Experience
    parsed = getattr(resume, "parsed_resume", None)
    parsed = parsed if isinstance(parsed, dict) else {}
    months = getattr(resume, "total_experience_months", None)
    years = round(months / 12, 1) if isinstance(months, (int, float)) and months else None
    if years is None:
        legacy = getattr(resume, "extracted_experience", None)
        years = legacy.get("estimated_years") if isinstance(legacy, dict) else None
    needed = float(getattr(job, "min_experience_years", 0) or 0)
    if needed <= 0:
        sections.append(_section("experience", "unknown", "The job has no minimum experience requirement."))
    elif years is None:
        sections.append(_section("experience", "unknown", "No dated experience could be read from the resume."))
    else:
        status = "strong" if years >= needed else "adequate" if years >= needed * 0.7 else "weak"
        sections.append(_section("experience", status, f"{years} years found; {needed:g} required.",
                                 years_found=years, years_required=needed))

    # Education
    records = list(getattr(resume, "extracted_education", None) or [])
    degrees = " ".join(str(r.get("degree", "")) for r in records if isinstance(r, dict))
    have_level, have_label = _degree_level(degrees) if degrees else (None, None)
    need_level, need_label = _degree_level(getattr(job, "required_education", "") or "")
    if need_level is None:
        sections.append(_section("education", "unknown", "The job names no specific degree level."))
    elif have_level is None:
        sections.append(_section("education", "unknown", "No degree could be read from the resume."))
    else:
        status = "strong" if have_level >= need_level else "weak"
        sections.append(_section("education", status, f"Resume: {have_label}; job asks for {need_label}."))

    # Projects
    required = {load_taxonomy().canonical(s) or s for s in (job.required_skills or []) if isinstance(s, str)}
    stacks = set()
    for project in (parsed.get("projects") or getattr(resume, "extracted_projects", None) or []):
        if isinstance(project, dict):
            stacks.update(project.get("tech_stack") or [])
    if not required:
        sections.append(_section("projects", "unknown", "The job lists no required skills to compare against."))
    elif not stacks:
        sections.append(_section("projects", "unknown", "No project tech stacks were found in the resume."))
    else:
        shared = sorted(required & stacks)
        status = "strong" if len(shared) >= max(1, len(required) // 2) else "adequate" if shared else "weak"
        sections.append(_section("projects", status,
                                 f"Projects use {len(shared)} of the {len(required)} required skills.",
                                 shared_skills=shared))
    return sections


def requirement_breakdown(resume, job, use_semantic: bool = True) -> Dict[str, Any]:
    """The additive keys merged into ``ats_breakdown`` by ``compute_ats_score``."""
    encoder = None
    if use_semantic:
        from app.services.embedding_cache import loaded_encoder

        encoder = loaded_encoder()
    requirements = match_requirements(resume, job, encoder)
    return {
        "requirement_matches": requirements,
        "section_comparison": compare_sections(resume, job, requirements),
        "matching_engine_version": ENGINE_VERSION,
    }
