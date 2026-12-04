"""
Job-fit scoring (v2) on top of the v3 parse.

    ATS = sum(w_i * S_i) over the components that could be assessed, weights renormalised, then
          scaled by a skills gate when most required skills are missing.

Components (each 0-100, each with rationale, evidence and a status; a component that cannot be assessed
is excluded rather than scored as zero, which is the rule the first version already followed):

skills      required skills matched with evidence-aware credit (used in a job > listed > mentioned in
            passing), same-family substitutes at partial credit, preferred skills as a small bonus.
experience  relevant years against the job's minimum (relevant work counts fully, internships half,
            unrelated work 40%), blended with how close the candidate's job titles are to the role.
education   degree level against the requirement, final-year students credited, field of study as a
            minor term, "or equivalent experience" honoured.
projects    required-skill coverage in project tech stacks, and the share of projects that are relevant.
semantic    MiniLM similarity between the job and the resume's most relevant jobs/skills text, calibrated
            from raw cosine (which rarely exceeds 0.6) onto 0-100.

Nothing here reads a database or the network. ``encoder`` is injected so the scorer can run offline.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from app.resume_ai import education as edu
from app.resume_ai.dates import total_months
from app.resume_ai.skills import clean_for_skills
from app.services.skill_extractor_v2 import extract_skills
from app.services.skill_taxonomy import load_taxonomy

SCORING_VERSION = "ats-v2.0"
DEFAULT_WEIGHTS: Dict[str, float] = {"skills": 0.45, "experience": 0.25, "education": 0.10, "projects": 0.05, "semantic": 0.15}
COMPONENT_LABELS = {"skills": "Skill Match", "experience": "Experience Relevance", "education": "Education Match",
                    "projects": "Project Relevance", "semantic": "Semantic Similarity"}
COMPONENT_ORDER = ("skills", "experience", "education", "projects", "semantic")

# Skills that substitute for each other in practice. A resume with one of a family partially covers a job that
# names another: React for Vue is real transferable experience, but it is not the same as having used Vue.
FAMILIES: List[Tuple[str, ...]] = [
    ("React", "Vue.js", "Angular", "Svelte", "Next.js", "Nuxt.js"),
    ("Django", "Flask", "FastAPI", "Tornado", "Pyramid"),
    ("Node.js", "Express.js", "NestJS", "Koa", "Fastify"),
    ("Spring Boot", "Hibernate", "Spring Cloud", "Micronaut", "Quarkus", "Jakarta EE"),
    ("MySQL", "PostgreSQL", "Microsoft SQL Server", "Oracle Database", "MariaDB", "SQLite", "Amazon RDS", "IBM Db2"),
    ("MongoDB", "Apache Cassandra", "Amazon DynamoDB", "CouchDB", "Azure Cosmos DB"),
    ("Amazon Web Services (AWS)", "Microsoft Azure", "Google Cloud Platform (GCP)"),
    ("Docker", "Podman", "Docker Compose"),
    ("Kubernetes", "Red Hat OpenShift", "Amazon EKS", "Helm", "Amazon ECS"),
    ("Terraform", "Pulumi", "AWS CloudFormation", "Ansible", "Puppet", "Infrastructure as Code"),
    ("PyTorch", "TensorFlow", "Keras", "JAX"),
    ("Scikit-Learn", "XGBoost", "Machine Learning", "Deep Learning"),
    ("Tableau", "Power BI", "Looker", "Qlik", "Metabase"),
    ("Selenium", "Cypress", "Playwright", "Puppeteer", "Test Automation"),
    ("Apache Kafka", "RabbitMQ", "Amazon SQS", "Apache Pulsar"),
    ("Apache Spark", "PySpark", "Apache Flink", "Hadoop", "Dask"),
    ("Apache Airflow", "dbt", "Apache NiFi", "ETL", "Data Pipelines"),
    ("Java", "Kotlin", "C#", "Scala"),
    ("JavaScript", "TypeScript"),
    ("Kotlin", "Android Development", "Jetpack Compose"),
    ("Swift", "SwiftUI", "iOS Development", "UIKit"),
    ("Flutter", "React Native", "Xamarin", "Ionic"),
    ("Jenkins", "CI/CD", "GitHub Actions", "GitLab CI", "CircleCI", "Azure DevOps", "Argo CD"),
    ("Prometheus", "Grafana", "Datadog", "Observability", "Splunk"),
    ("Git", "Bitbucket", "Subversion"),
    ("Figma", "Adobe XD", "Sketch", "Wireframing", "Prototyping"),
    ("Jira", "Asana", "Trello", "Monday.com", "ClickUp", "Linear"),
    ("Agile", "Scrum", "Kanban", "SAFe"),
    ("Microsoft Excel", "Google Sheets"),
    ("Penetration Testing", "Ethical Hacking", "Vulnerability Assessment", "Burp Suite", "Metasploit"),
    ("SIEM", "Splunk", "Security Operations Center", "Incident Response"),
    ("SAP", "SAP HANA", "Oracle Database"),
    ("Redis", "Memcached", "Caching Strategies"),
    ("Elasticsearch", "OpenSearch", "Apache Solr"),
    ("REST API", "GraphQL", "API Design", "gRPC", "OpenAPI"),
    ("Microservices", "Distributed Systems", "Event-Driven Architecture", "Software Architecture"),
]
_FAMILY_OF: Dict[str, List[int]] = {}
for _i, _fam in enumerate(FAMILIES):
    for _name in _fam:
        _FAMILY_OF.setdefault(_name, []).append(_i)
TITLE_HEADLINE_BONUS = True
FAMILY_CREDIT = 0.45
# A skill that only appears in a skills list, with no job or project using it, is the cheapest claim to make.
LISTED_CREDIT = 0.7

_SENIORITY = {"senior", "sr", "junior", "jr", "lead", "principal", "staff", "associate", "intern", "trainee", "head", "chief", "i", "ii", "iii",
              "iv", "contract", "freelance", "the", "and", "of", "at", "for", "in", "a", "an", "internship", "summer", "graduate", "entry", "level"}
_ROLE_SYNONYMS = {"developer": "engineer", "programmer": "engineer", "sde": "engineer", "swe": "engineer", "dev": "engineer", "engineering": "engineer",
                  "analytics": "analyst", "scientist": "scientist", "devops": "devops", "sre": "devops", "reliability": "devops",
                  "frontend": "frontend", "front": "frontend", "ui": "frontend", "backend": "backend", "back": "backend", "fullstack": "fullstack",
                  "full": "fullstack", "stack": "fullstack", "mobile": "mobile", "android": "mobile", "ios": "mobile", "flutter": "mobile",
                  "ml": "ml", "machine": "ml", "learning": "ml", "ai": "ml", "data": "data", "qa": "qa", "tester": "qa", "testing": "qa",
                  "test": "qa", "sdet": "qa", "automation": "qa", "cloud": "cloud", "security": "security", "cybersecurity": "security",
                  "software": "software", "web": "web", "python": "python", "java": "java", "javascript": "javascript", "react": "frontend",
                  "node": "backend", "net": "dotnet", "manager": "manager", "project": "project", "product": "product", "design": "design",
                  "designer": "design", "ux": "design", "sap": "sap", "consultant": "consultant", "architect": "architect"}
_STOP_ROLE = {"engineer", "software", "web"}  # too generic to carry the match on their own


def _tokens(title: str) -> set:
    toks = re.findall(r"[a-z][a-z+#.]*", (title or "").lower())
    out = {_ROLE_SYNONYMS.get(t, t) for t in toks if t not in _SENIORITY}
    return {t for t in out if t}


def title_similarity(a: str, b: str) -> Optional[float]:
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return None
    inter = ta & tb
    if not inter:
        return 0.0
    core = inter - _STOP_ROLE
    base = len(inter) / len(ta | tb)
    # Sharing only "engineer" says nothing; sharing a domain word ("backend", "data", "qa") says a lot.
    return round(min(1.0, base + (0.25 if core else -0.15)), 3)


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #
def _clamp(v: float) -> float:
    return max(0.0, min(100.0, float(v)))


def _make(key: str, weight: float, score: Optional[float], status: str, rationale: str, *, evidence=None, missing=None,
          details=None, data_quality: str = "auto_extracted_unverified", reviewed: bool = False) -> Dict[str, Any]:
    confidence = "none" if status in ("insufficient_data", "not_applicable") else ("low" if status == "partial" else
                                                                                 ("high" if reviewed or data_quality == "candidate_reviewed" else "medium"))
    return {
        "key": key, "label": COMPONENT_LABELS[key], "weight": round(float(weight), 4), "effective_weight": 0.0,
        "score": None if score is None else round(_clamp(score), 2), "weighted_contribution": 0.0, "status": status,
        "confidence": confidence, "rationale": rationale, "evidence": evidence or [], "missing_information": missing or [],
        "data_quality": data_quality, "details": details or {},
    }


def _sentences(text: str) -> List[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [p.strip(" -•*\t") for p in parts if len(p.strip(" -•*\t")) >= 8]


def _alias_pattern(name: str) -> "re.Pattern[str]":
    tax = load_taxonomy()
    skill = tax.skills.get(tax.canonical(name) or "")
    aliases = list(skill.aliases) if skill else [name.lower()]
    parts = [re.escape(a).replace(r"\ ", r"[\s\-]+") for a in sorted(aliases, key=len, reverse=True)]
    return re.compile(r"(?<![\w#+])(?:" + "|".join(parts) + r")(?![\w#+])", re.IGNORECASE)


def _evidence_sentence(name: str, sentences: List[str]) -> Optional[str]:
    pat = _alias_pattern(name)
    for s in sentences:
        if pat.search(s):
            return s[:260]
    return None


def job_requirements(job) -> Dict[str, Any]:
    """Required and preferred skills as canonical names; derived from the description when the job lists none."""
    tax = load_taxonomy()

    def canon_list(values) -> List[Tuple[str, str]]:
        seen, out = set(), []
        for v in values or []:
            if isinstance(v, str) and v.strip():
                c = tax.canonical(v) or v.strip()
                if c.lower() not in seen:
                    seen.add(c.lower())
                    out.append((v.strip(), c))
        return out

    required = canon_list(getattr(job, "required_skills", None))
    preferred = [p for p in canon_list(getattr(job, "preferred_skills", None)) if p[1].lower() not in {c.lower() for _, c in required}]
    derived = False
    if not required and not preferred:
        text = " ".join([getattr(job, "title", "") or "", getattr(job, "description", "") or ""])
        names = [n for n in extract_skills(clean_for_skills(text)) if tax.skills.get(n) and tax.skills[n].category != "Professional Skills"][:10]
        required = [(n, n) for n in names]
        derived = bool(required)
    return {"required": required, "preferred": preferred, "derived": derived}


# --------------------------------------------------------------------------- #
# Skills                                                                       #
# --------------------------------------------------------------------------- #
def _usage_factor(rec: Dict[str, Any]) -> Tuple[float, str]:
    sections = set(rec.get("sections") or [])
    if rec.get("months", 0) > 0 or sections & {"experience", "projects"}:
        factor, how = 1.0, "used in work or projects"
    elif "skills" in sections:
        factor, how = LISTED_CREDIT, "listed in skills (no work or project evidence)"
    else:
        factor, how = 0.7, "mentioned in passing"
    if rec.get("tier") == "concept" and "skills" not in sections:
        factor *= 0.85
    return factor, how


def match_skill(req_name: str, canon: str, by_name: Dict[str, Dict[str, Any]], text_norm: str) -> Dict[str, Any]:
    rec = by_name.get(canon)
    if rec:
        factor, how = _usage_factor(rec)
        return {"status": "covered", "credit": factor, "matched_via": "skill", "skill": rec["name"], "how": how, "months": rec.get("months", 0)}
    best, best_name = 0.0, None
    for fam_idx in _FAMILY_OF.get(canon, []):
        for other in FAMILIES[fam_idx]:
            if other != canon and other in by_name:
                f, _ = _usage_factor(by_name[other])
                if FAMILY_CREDIT * f > best:
                    best, best_name = FAMILY_CREDIT * f, other
    if best_name:
        return {"status": "partial", "credit": best, "matched_via": "related_skill", "skill": best_name, "how": f"similar skill: {best_name}"}
    if canon not in load_taxonomy().skills and len(canon) >= 3:
        # A requirement the taxonomy does not know ("SAP FICO"): trust a literal phrase match in the text.
        if re.search(r"(?<![a-z0-9])" + re.escape(canon.lower()) + r"(?![a-z0-9])", text_norm):
            return {"status": "covered", "credit": 0.9, "matched_via": "text", "skill": canon, "how": "phrase found in resume"}
    return {"status": "missing", "credit": 0.0, "matched_via": None}


def score_skills(parsed: Dict[str, Any], job, weight: float, reqs: Dict[str, Any], text_norm: str, sentences: List[str], dq: str) -> Dict[str, Any]:
    required, preferred = reqs["required"], reqs["preferred"]
    if not required and not preferred:
        return _make("skills", weight, None, "not_applicable", "The job lists no required or preferred skills and none could be read from its description.", data_quality=dq)
    by_name = {s["name"]: s for s in parsed.get("skills", [])}
    if not by_name and parsed.get("quality", {}).get("completeness", 1) < 0.5:
        return _make("skills", weight, None, "insufficient_data", "No skills could be read from the resume. Skill match is unknown, not zero.",
                     missing=["No skills were extracted from the resume."], data_quality=dq)
    items, evidence = [], []
    for kind, pool in (("required", required), ("preferred", preferred)):
        for raw, canon in pool:
            m = match_skill(raw, canon, by_name, text_norm)
            sentence = _evidence_sentence(m["skill"], sentences) if m["status"] != "missing" and m.get("skill") else None
            items.append({"requirement": raw, "kind": "skill", "importance": kind, "status": m["status"], "score": round(m["credit"], 3),
                          "matched_via": m["matched_via"], "evidence": sentence or m.get("how"), **({"related_skill": m["skill"]} if m["matched_via"] == "related_skill" else {})})
            if sentence and m["status"] == "covered":
                evidence.append({"skill": raw, "evidence": sentence})
    req_items = [i for i in items if i["importance"] == "required"]
    pref_items = [i for i in items if i["importance"] == "preferred"]
    if req_items:
        base = sum(i["score"] for i in req_items) / len(req_items) * 100.0
        coverage = sum(1 for i in req_items if i["status"] == "covered") / len(req_items)
        bonus = (sum(i["score"] for i in pref_items) / len(pref_items)) if pref_items else 0.0
        score = base + (100.0 - base) * 0.25 * bonus if pref_items else base
        status = "scored"
    else:
        base = sum(i["score"] for i in pref_items) / len(pref_items) * 100.0
        coverage, score, status = base / 100.0, base, "partial"
    covered = [i["requirement"] for i in req_items if i["status"] == "covered"]
    partial = [i["requirement"] for i in req_items if i["status"] == "partial"]
    missing = [i["requirement"] for i in req_items if i["status"] == "missing"]
    rationale = (f"Covers {len(covered)} of {len(req_items)} required skills" + (f", {len(partial)} through similar skills" if partial else "") +
                 f" ({score:.0f}%)." + (" Required skills were read from the job description." if reqs["derived"] else "") +
                 (f" Missing: {', '.join(missing[:6])}." if missing else ""))
    return _make("skills", weight, score, status, rationale, evidence=evidence[:8], missing=[], data_quality=dq, details={
        "required_skills": [r for r, _ in required], "preferred_skills": [r for r, _ in preferred],
        "matched_required": covered, "partial_required": partial, "missing_required": missing,
        "matched_preferred": [i["requirement"] for i in pref_items if i["status"] != "missing"],
        "missing_preferred": [i["requirement"] for i in pref_items if i["status"] == "missing"],
        "total_required": len(req_items), "total_preferred": len(pref_items), "total_resume_skills": len(by_name),
        "required_coverage": round(coverage, 4), "requirement_items": items})


# --------------------------------------------------------------------------- #
# Experience                                                                   #
# --------------------------------------------------------------------------- #
def _entry_relevance(entry: Dict[str, Any], job_skills: set, job_title: str) -> Tuple[bool, Optional[float]]:
    sim = title_similarity(entry.get("title") or "", job_title)
    overlap = len(set(entry.get("skills") or []) & job_skills)
    return (overlap >= 1 or (sim is not None and sim >= 0.34)), sim


def score_experience(parsed: Dict[str, Any], job, weight: float, reqs: Dict[str, Any], dq: str, today_ranges, headline: str = "") -> Dict[str, Any]:
    needed = float(getattr(job, "min_experience_years", 0) or 0)
    entries = parsed.get("experience", [])
    claimed = parsed.get("claimed_experience_years")
    months_all = parsed.get("total_experience_months", 0)
    if needed <= 0:
        return _make("experience", weight, None, "not_applicable", "The job specifies no minimum experience, so experience was excluded rather than assumed.",
                     data_quality=dq, details={"required_years": needed, "total_years": round(months_all / 12, 1)})
    completeness = parsed.get("quality", {}).get("completeness", 1.0)
    if not entries and not claimed:
        if completeness >= 0.6:
            return _make("experience", weight, 0.0, "scored", f"No work history was found in the resume against a {needed:g}-year requirement.",
                         data_quality=dq, details={"required_years": needed, "total_years": 0.0, "effective_years": 0.0},
                         missing=["No dated work history was found."])
        return _make("experience", weight, None, "insufficient_data", "No work history could be read from the resume. Experience is unknown, not zero.",
                     missing=["No dated work history was found and the resume could not be read well."], data_quality=dq, details={"required_years": needed})
    job_skills = {c for _, c in reqs["required"] + reqs["preferred"]}
    job_title = getattr(job, "title", "") or ""
    rel_ranges, rel_nonintern, all_ranges = [], [], []
    sims, rel_entries = [], []
    for e in entries:
        rng = e.get("_range") or _range_from_entry(e)
        if rng is None:
            continue
        all_ranges.append(rng)
        relevant, sim = _entry_relevance(e, job_skills, job_title)
        if sim is not None:
            sims.append((e["start"], sim))
        if relevant:
            rel_ranges.append(rng)
            rel_entries.append(e)
            if not e.get("is_internship"):
                rel_nonintern.append(rng)
    total = total_months(all_ranges)
    rel_all = total_months(rel_ranges)
    rel_full = total_months(rel_nonintern)
    eff_months = rel_full + 0.5 * (rel_all - rel_full) + 0.4 * (total - rel_all)
    years_eff = eff_months / 12.0
    if claimed and claimed * 0.9 > total / 12.0:
        # Resumes often list only the last few jobs; an explicit "N years of experience" fills the gap at a discount.
        years_eff = max(years_eff, claimed * 0.9 * (years_eff / (total / 12.0) if total else 0.7))
    ratio = min(1.0, years_eff / needed)
    years_score = ratio * 100.0
    title_part = None
    if sims:
        sims.sort(reverse=True)  # most recent first
        weights = [1.0, 0.8, 0.6] + [0.4] * 10
        pairs = list(zip(weights, [s for _, s in sims]))
        title_part = max(w * s for w, s in pairs)
    if TITLE_HEADLINE_BONUS and job_title and headline:
        # The exact job title in the headline or summary is what recruiters' literal title searches hit.
        if re.search(r"(?<![a-z0-9])" + re.escape(job_title.lower()) + r"(?![a-z0-9])", headline.lower()):
            title_part = max(title_part or 0.0, 0.6)
    if title_part is not None:
        score = 0.8 * years_score + 0.2 * min(1.0, title_part / 0.6) * 100.0
        rationale = (f"{years_eff:.1f} relevant-equivalent years of {total / 12:.1f} total against a {needed:g}-year requirement "
                     f"({years_score:.0f}%, 80% weight); job title closeness {min(1.0, title_part / 0.6) * 100:.0f}% (20% weight).")
        status = "scored"
    else:
        score, status = years_score, "partial"
        rationale = f"{years_eff:.1f} relevant-equivalent years against a {needed:g}-year requirement ({years_score:.0f}%); no job titles were read."
    return _make("experience", weight, score, status, rationale, data_quality=dq, details={
        "required_years": needed, "total_years": round(total / 12, 2), "relevant_years": round(rel_all / 12, 2), "effective_years": round(years_eff, 2),
        "years_ratio": round(ratio, 4), "title_similarity": None if title_part is None else round(title_part, 3),
        "claimed_years": claimed, "identified_roles": [e.get("title") for e in entries if e.get("title")][:5],
        "sub_weights": {"years": 0.8, "title": 0.2}},
        evidence=[{"text": f"{e.get('title') or 'Role'} at {e.get('company') or 'company'}, {e['start']} to {'present' if e.get('is_current') else e['end']}",
                   "source": "parsed_experience"} for e in (rel_entries or entries)[:4]],
        missing=[] if title_part is not None else ["No job titles were read, so role relevance was not assessed."])


def _range_from_entry(e: Dict[str, Any]):
    """DateRange from a stored entry (parsed_resume JSON has ISO strings, not DateRange objects)."""
    from app.resume_ai.dates import DateRange

    try:
        sy, sm = (int(x) for x in e["start"].split("-"))
        ey, em = (int(x) for x in e["end"].split("-"))
    except Exception:  # noqa: BLE001
        return None
    months = max(0, (ey - sy) * 12 + (em - sm) + 1)
    return DateRange((sy, sm), (ey, em), bool(e.get("is_current")), months, (0, 0), False)


# --------------------------------------------------------------------------- #
# Education                                                                    #
# --------------------------------------------------------------------------- #
_EQUIV = re.compile(r"equivalent|or\s+related|similar\s+field|relevant\s+field|any\s+discipline|any\s+stream", re.IGNORECASE)


def _required_education(text: str) -> Tuple[Optional[str], List[str]]:
    for line in re.split(r"[\n;]|(?<=\.)\s", text or ""):
        found = edu._classify_line(line.strip())  # noqa: SLF001 - same degree vocabulary as the parser
        if found:
            level = found[0]
            groups = [g for g, words in edu.FIELD_GROUPS.items() if any(f" {w} " in " " + re.sub(r"[^a-z0-9& ]+", " ", line.lower()) + " " for w in words)]
            return level, groups
    return None, []


def score_education(parsed: Dict[str, Any], job, weight: float, dq: str, rel_years: float, tech_job: bool) -> Dict[str, Any]:
    req_text = (getattr(job, "required_education", "") or "").strip()
    if not req_text:
        return _make("education", weight, None, "not_applicable", "The job specifies no education requirement, so education was excluded.", data_quality=dq)
    req_level, req_groups = _required_education(req_text)
    if req_level is None:
        return _make("education", weight, None, "not_applicable", "The education requirement could not be read as a degree level, so education was excluded.",
                     data_quality=dq, details={"required_education": req_text})
    records = parsed.get("education", [])
    if not records:
        return _make("education", weight, None, "insufficient_data", "No education was read from the resume. Education match is unknown, not zero.",
                     missing=["No degree could be read from the resume."], data_quality=dq, details={"required_education": req_text})
    from datetime import date

    year = date.today().year
    best_rank, best, note = 0, None, ""
    for r in records:
        rank = r["level_rank"]
        if r.get("in_progress"):
            end = r.get("end_year")
            if end and end <= year + 1:
                rank_eff, n = rank - 0.1, "final-year, credited"      # about to graduate
            else:
                rank_eff, n = rank - 1, "in progress, counted one level lower"
        else:
            rank_eff, n = rank, ""
        if rank_eff > best_rank:
            best_rank, best, note = rank_eff, r, n
    need = edu.LEVEL_RANK[req_level]
    gap = best_rank - need
    if gap >= -0.2:
        base, how = 100.0, "meets or exceeds"
    elif gap >= -1.2:
        base, how = 60.0, "is one level below"
    elif gap >= -2.2:
        base, how = 30.0, "is two levels below"
    else:
        base, how = 10.0, "is far below"
    equivalent = bool(_EQUIV.search(req_text))
    if base < 100 and rel_years >= 4 and equivalent:
        base, how = max(base, 85.0), how + "; relevant experience is accepted as equivalent"
    field = None
    cand_group = best.get("field_group") if best else None
    if req_groups:
        if cand_group in req_groups:
            field = 1.0
        elif cand_group and cand_group in edu.TECH_FIELDS and any(g in edu.TECH_FIELDS for g in req_groups):
            field = 0.8
        else:
            field = 0.7 if equivalent else 0.4
    elif tech_job and cand_group:
        field = 1.0 if cand_group in edu.TECH_FIELDS else (0.8 if cand_group in ("science", "data_science", "mechanical", "civil") else 0.65)
    score = 0.8 * base + 0.2 * (field if field is not None else 1.0) * 100.0
    label = f"{best['degree']}" + (f" ({note})" if note else "")
    rationale = (f"Highest degree {label} {how} the requirement ({req_level}). Level sub-score {base:.0f}% (80% weight)."
                 + (f" Field relevance {field * 100:.0f}% (20% weight)." if field is not None else " No field of study was required."))
    return _make("education", weight, score, "scored", rationale, data_quality=dq, details={
        "required_education": req_text, "required_level": req_level, "candidate_level": best["level"] if best else None,
        "level_gap": round(gap, 2), "level_base_score": base, "field_relevance": field, "candidate_field": best.get("field") if best else None,
        "sub_weights": {"level": 0.8, "field": 0.2}}, evidence=[{"degree": r["degree"], "institution_context": r.get("institution"), "year": r.get("end_year"),
                                                                  "grade_or_cgpa": (r.get("grade") or {}).get("value")} for r in records[:4]])


# --------------------------------------------------------------------------- #
# Projects                                                                     #
# --------------------------------------------------------------------------- #
def score_projects(parsed: Dict[str, Any], job, weight: float, reqs: Dict[str, Any], dq: str) -> Dict[str, Any]:
    projects = parsed.get("projects", [])
    if not projects:
        return _make("projects", weight, None, "insufficient_data", "No projects were read from the resume. Project relevance is unknown, not zero.",
                     missing=["No projects were found; the candidate may still have relevant work."], data_quality=dq, details={"project_count": 0})
    wanted = [c for _, c in reqs["required"]] or [c for _, c in reqs["preferred"]]
    if not wanted:
        return _make("projects", weight, None, "not_applicable", "The job lists no skills to compare projects against.", data_quality=dq,
                     details={"project_count": len(projects)})
    used = set()
    relevant = 0
    for p in projects:
        stack = set(p.get("tech_stack") or [])
        hit = {w for w in wanted if w in stack}
        for w in wanted:
            for fam in _FAMILY_OF.get(w, []):
                if stack & (set(FAMILIES[fam]) - {w}):
                    hit.add(w + "~")
        if hit:
            relevant += 1
        used |= {h for h in hit if not h.endswith("~")}
    coverage = len(used) / len(wanted)
    share = relevant / len(projects)
    score = 0.75 * coverage * 100.0 + 0.25 * share * 100.0
    return _make("projects", weight, score, "scored", f"{len(used)} of {len(wanted)} wanted skills appear in project tech stacks "
                 f"({coverage * 100:.0f}%, 75% weight); {relevant} of {len(projects)} projects are relevant ({share * 100:.0f}%, 25% weight).",
                 data_quality=dq, details={"project_count": len(projects), "skill_coverage": round(coverage, 4), "relevant_share": round(share, 4),
                                           "matched_required_skills": sorted(used), "sub_weights": {"coverage": 0.75, "relevant_share": 0.25}},
                 evidence=[{"title": p["title"], "description": (p.get("description") or "")[:240], "matched_skills": [s for s in (p.get("tech_stack") or []) if s in wanted]}
                           for p in projects[:4]])


# --------------------------------------------------------------------------- #
# Semantic                                                                     #
# --------------------------------------------------------------------------- #
# Raw MiniLM cosine for a resume against a job ad sits around 0.15 (unrelated) to 0.55 (strong fit); the
# calibration maps that band onto 0-100 so the component is comparable with the others.
SEM_LOW, SEM_HIGH = 0.15, 0.55


def _job_text(job) -> str:
    parts = [getattr(job, "title", "") or "", " ".join(getattr(job, "required_skills", None) or []),
             " ".join(getattr(job, "preferred_skills", None) or []), getattr(job, "description", "") or ""]
    return ". ".join(p for p in parts if p)[:1800]


def resume_chunks(parsed: Dict[str, Any]) -> List[Tuple[str, str, float]]:
    """(kind, text, weight) pieces of the resume, each short enough for the encoder's window."""
    chunks: List[Tuple[str, str, float]] = []
    for e in parsed.get("experience", [])[:5]:
        text = ". ".join(x for x in [e.get("title"), e.get("company")] if x) + ". " + " ".join(e.get("description", []))
        chunks.append(("experience", text[:900], 1.0))
    if parsed.get("skills"):
        chunks.append(("skills", "Skills: " + ", ".join(s["name"] for s in parsed["skills"] if not s.get("is_soft"))[:700], 0.8))
    for p in parsed.get("projects", [])[:3]:
        chunks.append(("projects", f"{p['title']}. {p.get('description', '')} {' '.join(p.get('tech_stack', []))}"[:700], 0.6))
    if parsed.get("summary"):
        chunks.append(("summary", parsed["summary"][:700], 0.6))
    return chunks


def score_semantic(parsed: Dict[str, Any], job, weight: float, encoder: Optional[Callable[[Sequence[str]], Any]], resume_text: str) -> Dict[str, Any]:
    chunks = resume_chunks(parsed)
    if not chunks and not resume_text.strip():
        return _make("semantic", weight, None, "insufficient_data", "The resume has no usable text for semantic comparison.",
                     missing=["Resume text is empty or could not be read."], data_quality="model_generated")
    if encoder is None:
        return _make("semantic", weight, None, "insufficient_data", "Semantic similarity could not be computed (model unavailable); the component is excluded, not scored as zero.",
                     missing=["Semantic similarity could not be computed for this pair."], data_quality="model_generated")
    import numpy as np

    try:
        texts = [_job_text(job)] + [c[1] for c in chunks] + [resume_text[:1500]]
        vecs = np.asarray(encoder(texts), dtype=float)
    except Exception:  # noqa: BLE001 - a model failure excludes the component rather than failing the score
        return _make("semantic", weight, None, "insufficient_data", "Semantic similarity failed to compute; the component is excluded.",
                     missing=["Semantic similarity could not be computed for this pair."], data_quality="model_generated")
    jv, cv, rv = vecs[0], vecs[1:-1], vecs[-1]
    sims = [float(c @ jv) for c in cv]
    by_kind: Dict[str, float] = {}
    for (kind, _, w), s in zip(chunks, sims):
        by_kind[kind] = max(by_kind.get(kind, -1.0), s)
    whole = float(rv @ jv)
    exp_s = by_kind.get("experience")
    parts = [(0.45, exp_s), (0.25, by_kind.get("skills")), (0.10, by_kind.get("projects")), (0.20, whole)]
    avail = [(w, s) for w, s in parts if s is not None]
    raw = sum(w * s for w, s in avail) / sum(w for w, _ in avail)
    score = _clamp((raw - SEM_LOW) / (SEM_HIGH - SEM_LOW) * 100.0)
    return _make("semantic", weight, score, "scored", f"Job-to-resume semantic similarity {raw:.3f} (cosine), calibrated to {score:.0f}/100 against the typical 0.15-0.55 range.",
                 data_quality="model_generated", details={"cosine_similarity": round(raw, 4), "by_section": {k: round(v, 4) for k, v in by_kind.items()},
                                                         "whole_resume": round(whole, 4), "calibration": [SEM_LOW, SEM_HIGH]})


# --------------------------------------------------------------------------- #
# Whole score                                                                  #
# --------------------------------------------------------------------------- #
GATE_FULL = 0.8       # required-skill coverage at which the gate opens fully
GATE_FLOOR = 0.55     # multiplier when no required skill is covered


def skills_gate(coverage: Optional[float]) -> float:
    if coverage is None:
        return 1.0
    return round(GATE_FLOOR + (1.0 - GATE_FLOOR) * min(1.0, coverage / GATE_FULL), 4)


def aggregate(components: List[Dict[str, Any]], coverage: Optional[float]) -> Dict[str, Any]:
    avail = [c for c in components if c["score"] is not None]
    total_w = sum(c["weight"] for c in avail)
    for c in components:
        if c["score"] is None or total_w <= 0:
            c["effective_weight"], c["weighted_contribution"] = 0.0, 0.0
        else:
            c["effective_weight"] = round(c["weight"] / total_w, 6)
            c["weighted_contribution"] = round(c["effective_weight"] * c["score"], 2)
    base = round(sum(c["weighted_contribution"] for c in avail), 2) if total_w > 0 else None
    gate = skills_gate(coverage)
    final = None if base is None else round(base * gate, 2)
    status = "insufficient_data" if final is None else ("scored" if all(c["score"] is not None and c["status"] == "scored" for c in components) else "partial")
    resume_comps = [c for c in avail if c["key"] != "semantic"]
    reviewed = bool(resume_comps) and all(c["data_quality"] == "candidate_reviewed" for c in resume_comps)
    cov_weight = round(total_w, 4)
    confidence = "none" if final is None else ("high" if status == "scored" and reviewed else ("medium" if cov_weight >= 0.6 else "low"))
    return {"ats_score": final, "base_score": base, "skills_gate": gate, "status": status, "confidence": confidence, "weight_coverage": cov_weight,
            "renormalized": total_w < 1.0 - 1e-9}


def score(parsed: Dict[str, Any], job, *, resume_text: str = "", encoder: Optional[Callable[[Sequence[str]], Any]] = None,
          weights: Optional[Dict[str, float]] = None, reviewed: bool = False, use_semantic: bool = True) -> Dict[str, Any]:
    """The full explainable score for one parsed resume against one job."""
    w = dict(DEFAULT_WEIGHTS)
    w.update(weights or {})
    dq = "candidate_reviewed" if reviewed else "auto_extracted_unverified"
    reqs = job_requirements(job)
    text_norm = re.sub(r"\s+", " ", clean_for_skills(resume_text or "").lower())
    sentences = _sentences(resume_text)
    skills_c = score_skills(parsed, job, w["skills"], reqs, text_norm, sentences, dq)
    headline = " ".join(filter(None, [(resume_text or "")[:300], parsed.get("summary") or ""]))
    exp_c = score_experience(parsed, job, w["experience"], reqs, dq, None, headline)
    tech_job = sum(1 for _, c in reqs["required"] if (load_taxonomy().skills.get(c) and load_taxonomy().skills[c].category not in ("Professional Skills",))) >= 2
    edu_c = score_education(parsed, job, w["education"], dq, exp_c.get("details", {}).get("relevant_years", 0.0), tech_job)
    proj_c = score_projects(parsed, job, w["projects"], reqs, dq)
    if use_semantic:
        sem_c = score_semantic(parsed, job, w["semantic"], encoder, resume_text)
    else:
        sem_c = _make("semantic", w["semantic"], None, "not_applicable", "Semantic scoring was disabled for this request, so the component was excluded.", data_quality="model_generated")
    components = [skills_c, exp_c, edu_c, proj_c, sem_c]
    coverage = skills_c.get("details", {}).get("required_coverage") if skills_c["score"] is not None and skills_c["details"].get("total_required") else None
    agg = aggregate(components, coverage)
    items = skills_c.get("details", {}).get("requirement_items", [])
    counts = {k: sum(1 for i in items if i["status"] == k) for k in ("covered", "partial", "missing")}
    req_only = [i for i in items if i["importance"] == "required"]
    req_pct = round(sum(i["score"] for i in req_only) / len(req_only) * 100, 1) if req_only else None
    breakdown = {
        "components": components,
        "component_scores": {c["key"]: c["score"] for c in components},
        "effective_weights": {c["key"]: c["effective_weight"] for c in components},
        "weight_coverage": agg["weight_coverage"], "renormalized": agg["renormalized"],
        "missing_information": [{"component": c["key"], "label": c["label"], "items": c["missing_information"]} for c in components if c["missing_information"]],
        "unverified_components": [c["key"] for c in components if c["data_quality"] == "auto_extracted_unverified"],
        "formula": "ATS = (" + " + ".join(f"{w[k]:.2f}{k[0].upper()}" for k in COMPONENT_ORDER) + ") x skills gate",
        "skills_gate": agg["skills_gate"], "base_score": agg["base_score"],
        "scoring_version": SCORING_VERSION, "computed_at": datetime.now(timezone.utc).isoformat(),
        "data_verification": dq, "status": agg["status"], "confidence": agg["confidence"],
        "parse_quality": parsed.get("quality"),
        "requirement_matches": {"items": items, "summary": {**counts, "required_coverage_pct": req_pct}},
    }
    return {"ats_score": agg["ats_score"], "status": agg["status"], "confidence": agg["confidence"], "weights": w,
            "effective_weights": breakdown["effective_weights"], "weight_coverage": agg["weight_coverage"], "renormalized": agg["renormalized"],
            "breakdown": breakdown, "scoring_version": SCORING_VERSION}
