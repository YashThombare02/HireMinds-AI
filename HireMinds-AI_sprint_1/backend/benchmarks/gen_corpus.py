"""
Generate a messy, varied resume corpus WITH ground truth, for parser and scorer testing.

The hand-written benchmark resumes in ``benchmarks/data`` all share one clean template, so a
parser can score perfectly there and still fail on real uploads. This generator renders the same
structured person in many layouts (heading wording, date formats, one-line vs stacked job
headers, bullet glyphs, missing bullets, inline skill lists, school-leaving entries, grades in
several notations, optional two-column PDF) and records exactly what a correct parser should
find. Everything is synthetic; every name, company and college is fictional.

    python benchmarks/gen_corpus.py            # writes benchmarks/data/messy_corpus.json
"""
from __future__ import annotations

import json
import random
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

OUT = Path(__file__).resolve().parent / "data" / "messy_corpus.json"
SEED = 20261204

# --------------------------------------------------------------------------- #
# Pools                                                                        #
# --------------------------------------------------------------------------- #
DOMAINS: Dict[str, Dict[str, Any]] = {
    "backend": {
        "titles": ["Backend Developer", "Software Engineer", "Python Developer", "Senior Backend Engineer", "API Engineer"],
        "core": ["Python", "FastAPI", "Django", "Flask", "PostgreSQL", "MySQL", "Redis", "Docker", "REST API", "Celery",
                 "Apache Kafka", "Git", "Linux", "CI/CD", "Amazon Web Services (AWS)", "Microservices", "SQLAlchemy"],
        "extra": ["Kubernetes", "GraphQL", "RabbitMQ", "Terraform", "Unit Testing"],
        "tech": True,
    },
    "java": {
        "titles": ["Java Developer", "Software Engineer", "Senior Java Engineer", "Backend Engineer"],
        "core": ["Java", "Spring Boot", "Hibernate", "MySQL", "Microservices", "REST API", "Maven", "Git", "Docker",
                 "Apache Kafka", "Jenkins", "Oracle Database", "JUnit"],
        "extra": ["Kubernetes", "Redis", "Amazon Web Services (AWS)"],
        "tech": True,
    },
    "frontend": {
        "titles": ["Frontend Developer", "React Developer", "UI Engineer", "Senior Frontend Engineer", "Web Developer"],
        "core": ["JavaScript", "TypeScript", "React", "Redux", "HTML", "CSS", "Tailwind CSS", "Next.js", "Jest", "Cypress",
                 "Webpack", "Git", "Figma", "REST API", "Sass"],
        "extra": ["GraphQL", "Storybook", "Node.js"],
        "tech": True,
    },
    "fullstack": {
        "titles": ["Full Stack Developer", "Software Engineer", "Full Stack Engineer", "Web Developer"],
        "core": ["JavaScript", "TypeScript", "React", "Node.js", "Express.js", "MongoDB", "PostgreSQL", "Docker", "Git",
                 "REST API", "HTML", "CSS", "Redis", "Amazon Web Services (AWS)"],
        "extra": ["GraphQL", "Kubernetes", "Next.js"],
        "tech": True,
    },
    "data": {
        "titles": ["Data Scientist", "Machine Learning Engineer", "Data Analyst", "Senior Data Scientist", "ML Engineer"],
        "core": ["Python", "SQL", "Pandas", "NumPy", "Scikit-Learn", "TensorFlow", "PyTorch", "Machine Learning", "Tableau",
                 "Power BI", "Apache Spark", "Statistics", "Jupyter Notebook", "Deep Learning", "XGBoost", "Matplotlib"],
        "extra": ["Natural Language Processing (NLP)", "Apache Airflow", "MLflow", "Docker"],
        "tech": True,
    },
    "devops": {
        "titles": ["DevOps Engineer", "Site Reliability Engineer", "Cloud Engineer", "Platform Engineer"],
        "core": ["Amazon Web Services (AWS)", "Terraform", "Kubernetes", "Docker", "Jenkins", "Ansible", "Prometheus", "Grafana",
                 "Linux", "Bash", "CI/CD", "Git", "Python", "Google Cloud Platform (GCP)", "Helm"],
        "extra": ["Argo CD", "Datadog", "Istio"],
        "tech": True,
    },
    "mobile": {
        "titles": ["Android Developer", "Mobile App Developer", "iOS Developer", "Flutter Developer"],
        "core": ["Kotlin", "Android Development", "Jetpack Compose", "Firebase", "Retrofit", "Git", "REST API", "Java",
                 "Flutter", "Dart", "Swift", "SwiftUI", "React Native"],
        "extra": ["Unit Testing", "Google Play Console"],
        "tech": True,
    },
    "qa": {
        "titles": ["QA Engineer", "Test Automation Engineer", "Software Tester", "SDET"],
        "core": ["Selenium", "Cypress", "Postman", "JMeter", "Manual Testing", "Test Automation", "Python", "Java", "Jira",
                 "API Testing", "Regression Testing", "Git", "Cucumber", "TestNG"],
        "extra": ["Playwright", "Jenkins"],
        "tech": True,
    },
    "business": {
        "titles": ["Business Analyst", "Sales Executive", "HR Executive", "Operations Manager", "Accountant", "Marketing Associate"],
        "core": ["Microsoft Excel", "SAP", "Salesforce", "Communication", "Stakeholder Management", "Project Management",
                 "Business Analysis", "Jira", "HubSpot", "Leadership"],
        "extra": ["Tableau", "Power BI"],
        "tech": False,
    },
}

COMPANIES = ["Orbitek Solutions", "Kestrel Payments", "Cobalt Commerce", "Larkspur Media", "Zephyr Logistics",
             "Nimbus Forge Technologies", "Halcyon Health Systems", "Brightwave Analytics", "Quartz Retail", "Tessera Labs",
             "Marlowe Software", "Ironbridge Capital", "Sablefin Games", "Meridian Telecom", "Pinecrest Education",
             "Atlas Freight Tech", "Lumen Robotics", "Fernhill Insurance", "Cedarpoint Systems", "Opaline Networks"]
COLLEGES = ["Northvale Institute of Technology", "Eastgate College of Engineering", "Marlowe University", "Silverlake School of Technology",
            "Riverbend University", "Kingsfield College", "Harrowgate Institute of Science", "Westmark University",
            "Ashford Technical University", "Lakeshore Engineering College"]
FIRST = ["Aarav", "Meera", "Rohan", "Sana", "Kabir", "Ishita", "Dev", "Tara", "Neil", "Anya", "Vikram", "Zoya", "Arjun", "Leena", "Omar"]
LAST = ["Verma", "Nambiar", "Castellano", "Ishikawa", "Brandt", "Okafor", "Desai", "Holm", "Raman", "Petrov", "Kulkarni", "Lindqvist"]
CITIES = ["Pune", "Bengaluru", "Hyderabad", "Mumbai", "Chennai", "Delhi", "Noida", "Kochi", "Remote"]

# Written differently in the text than the canonical taxonomy name.
ALIASES: Dict[str, List[str]] = {
    "JavaScript": ["JS", "Javascript"], "Node.js": ["NodeJS", "Node"], "React": ["ReactJS", "React.js"],
    "PostgreSQL": ["Postgres", "PostgreSQL"], "Kubernetes": ["k8s", "Kubernetes"],
    "Amazon Web Services (AWS)": ["AWS", "Amazon Web Services"], "Google Cloud Platform (GCP)": ["GCP", "Google Cloud"],
    "Machine Learning": ["ML", "Machine Learning"], "Scikit-Learn": ["scikit-learn", "sklearn"],
    "MongoDB": ["Mongo DB", "MongoDB"], "TypeScript": ["TS", "Typescript"], "CI/CD": ["CI/CD", "CICD"],
    "Natural Language Processing (NLP)": ["NLP"], "Microsoft Excel": ["MS Excel", "Excel"], "REST API": ["REST APIs", "RESTful APIs"],
    "Spring Boot": ["SpringBoot", "Spring Boot"], "Vue.js": ["Vue", "VueJS"], "Express.js": ["Express", "ExpressJS"],
}

BULLETS = [
    "Built {n} services with {a} and {b} that handle around {num} requests a day.",
    "Developed and maintained features using {a}, improving page load time by {pct}%.",
    "Implemented {a} integrations and reduced manual work for the team by {pct}%.",
    "Led migration of a legacy module to {a} and {b}, cutting incidents by {pct}%.",
    "Designed schemas and queries in {a}; tuned slow reports from {num} ms to {pct} ms.",
    "Automated releases with {a} and wrote tests, raising coverage to {pct}%.",
    "Collaborated with product and design to ship {n} customer-facing releases using {a}.",
    "Mentored {n} junior engineers and reviewed pull requests for {a} code.",
    "Monitored production with {a}, responding to on-call alerts and writing post-incident notes.",
    "Worked on {a} and {b} for an internal tool used by {num} employees.",
]
BIZ_BULLETS = [
    "Managed {n} client accounts using {a}, growing renewals by {pct}%.",
    "Prepared weekly reports in {a} and presented findings to {b} stakeholders.",
    "Coordinated with {n} teams to deliver projects on schedule using {a}.",
    "Reduced month-end close time by {pct}% by redesigning workflows in {a}.",
]
PROJECT_NAMES = ["Ledger Sync", "Campus Connect", "Traffic Insight", "Health Tracker", "Notes Hub", "Price Radar", "Quiz Arena",
                 "Resume Ranker", "Crop Advisor", "Fleet Monitor", "Chat Relay", "Expense Tamer", "Library Pro", "Smart Parking"]
CERTS = ["AWS Certified Developer - Associate", "Google Data Analytics Professional Certificate", "Certified Kubernetes Administrator",
         "Microsoft Azure Fundamentals (AZ-900)", "PMP", "Scrum Master (PSM I)", "Oracle Certified Java Programmer", "Coursera Machine Learning Specialization"]

DEGREES = {
    "bachelor": [("B.Tech", "B.Tech"), ("B.E.", "B.E."), ("Bachelor of Technology", "B.Tech"), ("Bachelor of Engineering", "B.E."),
                 ("B.Sc.", "B.Sc"), ("BSc", "B.Sc"), ("Bachelor of Science", "B.Sc"), ("BCA", "BCA"), ("B.S.", "B.S"), ("BS", "B.S"),
                 ("B.Com", "B.Com"), ("BBA", "BBA"), ("Bachelor's degree", "Bachelor's")],
    "master": [("M.Tech", "M.Tech"), ("M.S.", "M.S"), ("MS", "M.S"), ("MSc", "M.Sc"), ("M.Sc.", "M.Sc"), ("Master of Science", "M.Sc"),
               ("MCA", "MCA"), ("MBA", "MBA"), ("Master of Technology", "M.Tech"), ("Master's degree", "Master's")],
    "phd": [("Ph.D.", "PhD"), ("PhD", "PhD"), ("Doctor of Philosophy", "PhD")],
    "diploma": [("Diploma", "Diploma"), ("Polytechnic Diploma", "Diploma")],
}
FIELDS = {
    True: ["Computer Science", "Information Technology", "Electronics and Communication", "Computer Science and Engineering",
           "Data Science", "Software Engineering", "Mechanical Engineering"],
    False: ["Commerce", "Business Administration", "Economics", "Human Resource Management", "Marketing"],
}
MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


# --------------------------------------------------------------------------- #
# Rendering helpers                                                            #
# --------------------------------------------------------------------------- #
def fmt_date(y: int, m: int, style: str) -> str:
    if style == "mon_yyyy":
        return f"{MONTHS_SHORT[m - 1]} {y}"
    if style == "month_yyyy":
        return f"{MONTHS_LONG[m - 1]} {y}"
    if style == "mm_yyyy":
        return f"{m:02d}/{y}"
    if style == "yyyy_mm":
        return f"{y}-{m:02d}"
    if style == "mon_apos":
        return f"{MONTHS_SHORT[m - 1]}'{str(y)[2:]}"
    if style == "mon_comma":
        return f"{MONTHS_SHORT[m - 1]}, {y}"
    if style == "sept":
        return f"{'Sept' if m == 9 else MONTHS_SHORT[m - 1]}. {y}"
    return str(y)  # year only


DATE_STYLES = ["mon_yyyy", "month_yyyy", "mm_yyyy", "yyyy_mm", "mon_apos", "mon_comma", "sept", "yyyy"]
SEPS = [" - ", " – ", " — ", " to ", "-", " – "]
PRESENT = ["Present", "Current", "Till date", "Ongoing", "Now", "present"]


def span_text(start: Tuple[int, int], end: Optional[Tuple[int, int]], style: str, sep: str, present: str) -> str:
    a = fmt_date(start[0], start[1], style)
    b = present if end is None else fmt_date(end[0], end[1], style)
    return f"{a}{sep}{b}"


def spell(skill: str, rng: random.Random, use_alias: float) -> str:
    if skill in ALIASES and rng.random() < use_alias:
        return rng.choice(ALIASES[skill])
    return skill


def months_between(a: Tuple[int, int], b: Tuple[int, int]) -> int:
    return max(0, (b[0] - a[0]) * 12 + (b[1] - a[1]) + 1)


def merged_months(entries: List[Dict[str, Any]], today: date) -> int:
    spans = []
    for e in entries:
        s = tuple(e["start"])
        en = tuple(e["end"]) if e.get("end") else (today.year, today.month)
        spans.append((s, en))
    spans.sort()
    total, cs, ce = 0, None, None
    for s, e in spans:
        nxt = (ce[0] + 1, 1) if ce and ce[1] == 12 else ((ce[0], ce[1] + 1) if ce else None)
        if ce is None or s > nxt:
            if ce is not None:
                total += months_between(cs, ce)
            cs, ce = s, e
        elif e > ce:
            ce = e
    if ce is not None:
        total += months_between(cs, ce)
    return total


# --------------------------------------------------------------------------- #
# One person                                                                   #
# --------------------------------------------------------------------------- #
def make_person(i: int, rng: random.Random, today: date) -> Dict[str, Any]:
    domain = rng.choices(list(DOMAINS), weights=[5, 2, 4, 3, 4, 2, 2, 2, 3][: len(DOMAINS)])[0]
    d = DOMAINS[domain]
    tech = d["tech"]
    level = rng.choices(["student", "junior", "mid", "senior"], weights=[2, 3, 4, 3])[0]
    n_jobs = {"student": rng.choice([0, 0, 1]), "junior": rng.choice([1, 1, 2]), "mid": rng.choice([2, 3]), "senior": rng.choice([3, 4])}[level]
    grad_year = {"student": today.year + rng.choice([0, 1]), "junior": today.year - rng.choice([1, 2]),
                 "mid": today.year - rng.choice([4, 5, 6, 7]), "senior": today.year - rng.choice([9, 11, 13])}[level]
    edu_level = rng.choices(["bachelor", "master", "phd", "diploma"], weights=[70, 22, 3, 5])[0] if tech else rng.choices(
        ["bachelor", "master"], weights=[70, 30])[0]
    edu_len = {"bachelor": 4, "master": 2, "phd": 4, "diploma": 3}[edu_level]
    skills_pool = list(d["core"])
    rng.shuffle(skills_pool)
    skills = skills_pool[: rng.randint(6, min(12, len(skills_pool)))]
    if rng.random() < 0.5:
        skills += rng.sample(d["extra"], k=min(len(d["extra"]), rng.randint(1, 2)))

    # Jobs, newest first, working backwards from today or the last job end.
    jobs: List[Dict[str, Any]] = []
    cursor = (today.year, today.month) if level != "student" else (today.year, today.month)
    first_start = (grad_year, rng.choice([6, 7, 8]))
    if n_jobs:
        # Build chronologically forward from graduation so dates are consistent.
        cur = first_start
        for j in range(n_jobs):
            last = j == n_jobs - 1
            length = rng.randint(8, 40) if level != "student" else rng.randint(2, 6)
            end_idx = cur[0] * 12 + cur[1] - 1 + length
            end = (end_idx // 12, end_idx % 12 + 1)
            if end > (today.year, today.month) or last and rng.random() < 0.55:
                end = None
            title = rng.choice(d["titles"])
            if level == "student" or (j == 0 and level == "junior" and rng.random() < 0.3):
                title = rng.choice(["Software Engineering Intern", "Data Intern", "Summer Intern", "Trainee Engineer"]) if tech else "Marketing Intern"
            elif j == n_jobs - 1 and level == "senior" and "Senior" not in title:
                title = "Senior " + title if tech else title
            jobs.append({"title": title, "company": rng.choice(COMPANIES), "start": cur, "end": end})
            if end is None:
                break
            gap = rng.choice([0, 0, 1, 2, 4]) if j < n_jobs - 1 else 0
            nxt = end[0] * 12 + end[1] - 1 + 1 + gap
            cur = (nxt // 12, nxt % 12 + 1)
            if cur > (today.year, today.month):
                break
        # Occasionally an overlapping side gig.
        if len(jobs) >= 2 and rng.random() < 0.18:
            base = jobs[0]
            jobs.append({"title": "Freelance " + rng.choice(d["titles"]), "company": "Self-employed",
                         "start": (base["start"][0], min(12, base["start"][1] + 1)), "end": base["end"] if base["end"] else None,
                         "_overlap": True})
    jobs = [j for j in jobs if j["start"] <= (today.year, today.month)]
    jobs.sort(key=lambda j: j["start"], reverse=True)
    for j in jobs:
        n = rng.randint(2, 4)
        picks = rng.sample(skills, k=min(len(skills), n * 2))
        bl = []
        tpl = BULLETS if tech else BIZ_BULLETS
        for b in range(n):
            a, bb = picks[(2 * b) % len(picks)], picks[(2 * b + 1) % len(picks)]
            bl.append({"tpl": rng.choice(tpl), "a": a, "b": bb, "n": rng.randint(2, 9), "num": rng.choice([800, 3000, 20000, 120]),
                       "pct": rng.randint(12, 70)})
        j["bullets"] = bl

    projects = []
    if tech and (level in ("student", "junior") or rng.random() < 0.4):
        for _ in range(rng.randint(1, 3)):
            tech_stack = rng.sample(skills, k=min(len(skills), rng.randint(2, 4)))
            projects.append({"title": rng.choice([p for p in PROJECT_NAMES if p not in [x["title"] for x in projects]]),
                             "tech": tech_stack, "desc": rng.choice(["A tool that helps users track and review their data.",
                                                                    "Dashboard with search, filters and role-based access.",
                                                                    "Mobile friendly app with login, notifications and offline mode."])})

    field = rng.choice(FIELDS[tech])
    deg_text, deg_norm = rng.choice(DEGREES[edu_level])
    education = [{"level": edu_level, "degree_text": deg_text, "field": field, "college": rng.choice(COLLEGES),
                  "start_year": grad_year - edu_len, "end_year": grad_year,
                  "grade": rng.choice([("cgpa", 8.4), ("cgpa", 7.6), ("gpa", 3.6), ("pct", 78.5), ("pct", 84.0), ("class", "First Class"), None])}]
    if edu_level == "master" and rng.random() < 0.6:
        education.append({"level": "bachelor", "degree_text": rng.choice(DEGREES["bachelor"])[0], "field": field,
                          "college": rng.choice(COLLEGES), "start_year": grad_year - 6, "end_year": grad_year - 2, "grade": None})
    school = rng.random() < 0.4
    if school:
        education.append({"level": "high_school", "degree_text": rng.choice(["Class XII", "HSC", "Senior Secondary (12th)"]),
                          "field": "Science", "college": "Greenfield Public School", "start_year": None,
                          "end_year": grad_year - edu_len - 0, "grade": ("pct", 88.0)})

    certs = rng.sample(CERTS, k=rng.randint(0, 2)) if rng.random() < 0.6 else []
    person = {
        "id": f"M{i:03d}",
        "name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
        "city": rng.choice(CITIES),
        "domain": domain, "level": level, "tech": tech,
        "skills": skills, "jobs": jobs, "projects": projects, "education": education, "certs": certs,
        "summary_years": None,
    }
    if level in ("mid", "senior") and rng.random() < 0.6 and jobs:
        person["summary_years"] = round(merged_months(jobs, today) / 12)
    return person


# --------------------------------------------------------------------------- #
# Render one person in a random layout                                         #
# --------------------------------------------------------------------------- #
HEAD = {
    "summary": ["SUMMARY", "Professional Summary", "PROFILE", "Career Objective", "About Me", "Objective"],
    "skills": ["SKILLS", "Technical Skills", "Core Competencies", "KEY SKILLS", "Skills & Tools", "Tech Stack", "TECHNICAL EXPERTISE"],
    "experience": ["EXPERIENCE", "Work Experience", "Professional Experience", "Employment History", "WORK HISTORY", "Career History",
                   "Internships", "PROFESSIONAL EXPERIENCE"],
    "education": ["EDUCATION", "Education", "Academic Qualifications", "ACADEMIC BACKGROUND", "Education & Training", "Qualifications"],
    "projects": ["PROJECTS", "Academic Projects", "Personal Projects", "Key Projects", "Selected Projects", "Projects"],
    "certifications": ["CERTIFICATIONS", "Certifications & Courses", "Licenses & Certifications", "Courses", "Training"],
}
BULLET_GLYPHS = ["•", "-", "*", "▪", "–", "·", ""]


def render(p: Dict[str, Any], rng: random.Random, today: date) -> Tuple[str, Dict[str, Any]]:
    style = {
        "heading_case": rng.choice(["asis", "upper", "title"]),
        "heading_colon": rng.random() < 0.25,
        "heading_rule": rng.random() < 0.2,
        "bullet": rng.choice(BULLET_GLYPHS),
        "date_style": rng.choice(DATE_STYLES),
        "sep": rng.choice(SEPS),
        "present": rng.choice(PRESENT),
        "job_layout": rng.choice(["one_line", "stacked", "company_first", "right_dates", "three_line"]),
        "skills_layout": rng.choice(["comma", "categories", "pipe", "bullets", "dots"]),
        "edu_layout": rng.choice(["one_line", "stacked", "pipes"]),
        "proj_layout": rng.choice(["title_bullets", "dash_inline", "paren_stack"]),
        "alias": rng.choice([0.0, 0.3, 0.7]),
        "two_column": rng.random() < 0.18,
    }
    bl = style["bullet"]
    ba = (bl + " ") if bl else ""

    def head(kind: str) -> List[str]:
        h = rng.choice(HEAD[kind])
        if style["heading_case"] == "upper":
            h = h.upper()
        elif style["heading_case"] == "title":
            h = h.title()
        if style["heading_colon"]:
            h += ":"
        out = [h]
        if style["heading_rule"]:
            out.append("-" * 20)
        return out

    def sp(s: str) -> str:
        return spell(s, rng, style["alias"])

    def fill(b: Dict[str, Any]) -> str:
        return b["tpl"].format(a=sp(b["a"]), b=sp(b["b"]), n=b["n"], num=b["num"], pct=b["pct"])

    blocks: Dict[str, List[str]] = {}
    mentioned = set(p["skills"])

    # contact
    contact = [p["name"], f"{p['name'].split()[0].lower()}@mailbox.example | +91 90000 {rng.randint(10000, 19999)} | {p['city']}"]
    if rng.random() < 0.5:
        contact.append(f"linkedin.com/in/{p['name'].split()[0].lower()}{rng.randint(10, 99)} | github.com/{p['name'].split()[0].lower()}{rng.randint(1, 9)}")
    blocks["contact"] = contact

    if rng.random() < 0.7:
        summ = f"{p['level'].title()} {p['domain']} professional" + (f" with {p['summary_years']} years of experience" if p["summary_years"] else "")
        blocks["summary"] = head("summary") + [summ + " focused on reliable delivery."]

    # skills
    sk = [sp(s) for s in p["skills"]]
    sl = style["skills_layout"]
    body: List[str]
    if sl == "comma":
        body = [", ".join(sk)]
    elif sl == "categories":
        third = max(1, len(sk) // 3)
        body = [f"Languages & Frameworks: {', '.join(sk[:third])}", f"Data & Cloud: {', '.join(sk[third:2 * third])}", f"Tools: {', '.join(sk[2 * third:])}"]
    elif sl == "pipe":
        body = [" | ".join(sk)]
    elif sl == "dots":
        body = [" • ".join(sk)]
    else:
        body = [f"{ba or '- '}{s}" for s in sk]
    blocks["skills"] = head("skills") + body

    # experience
    exp: List[str] = []
    for j in p["jobs"]:
        sp_txt = span_text(j["start"], j["end"], style["date_style"], style["sep"], style["present"])
        jl = style["job_layout"]
        if jl == "one_line":
            exp.append(f"{j['title']}, {j['company']} ({sp_txt})")
        elif jl == "stacked":
            exp += [j["title"], f"{j['company']} | {sp_txt}"]
        elif jl == "company_first":
            exp += [f"{j['company']}, {p['city']}", f"{j['title']}  {sp_txt}"]
        elif jl == "right_dates":
            left = f"{j['title']} at {j['company']}"
            exp.append(left + " " * max(2, 58 - len(left)) + sp_txt)
        else:
            exp += [j["title"], j["company"], sp_txt]
        for b in j["bullets"]:
            exp.append(ba + fill(b))
            mentioned.update([b["a"], b["b"]])
    blocks["experience"] = (head("experience") + exp) if exp else []

    # projects
    if p["projects"]:
        pr: List[str] = []
        pl = style["proj_layout"]
        for pj in p["projects"]:
            techs = ", ".join(sp(t) for t in pj["tech"])
            mentioned.update(pj["tech"])
            if pl == "title_bullets":
                pr += [f"{pj['title']} | {techs}", ba + pj["desc"], ba + "Deployed and documented for other students."]
            elif pl == "dash_inline":
                pr.append(f"{pj['title']} - {pj['desc']} Tech stack: {techs}.")
            else:
                pr += [f"{pj['title']} (Tech stack: {techs})", pj["desc"] + " Added tests and a short README."]
        blocks["projects"] = head("projects") + pr

    # education
    ed: List[str] = []
    for e in p["education"]:
        if e["level"] == "high_school":
            ed.append(f"{e['degree_text']} - {e['college']}, {e['end_year']} | {e['grade'][1]}%")
            continue
        degree = e["degree_text"]
        if degree.startswith(("Bachelor's", "Master's")) or degree == "Diploma" or degree == "Polytechnic Diploma":
            degree_line = f"{degree} in {e['field']}"
        elif rng.random() < 0.5:
            degree_line = f"{degree} in {e['field']}"
        else:
            degree_line = f"{degree} ({e['field']})"
        years = f"{e['start_year']} - {e['end_year']}" if e["start_year"] and rng.random() < 0.7 else f"{e['end_year']}"
        g = e["grade"]
        gtxt = ""
        if g:
            gtxt = {"cgpa": f"CGPA: {g[1]}/10", "gpa": f"GPA: {g[1]}/4.0", "pct": f"{g[1]}%", "class": g[1]}[g[0]]
        el = style["edu_layout"]
        if el == "one_line":
            ed.append(f"{degree_line}, {e['college']}, {years}" + (f" ({gtxt})" if gtxt else ""))
        elif el == "stacked":
            ed += [degree_line, e["college"], years] + ([gtxt] if gtxt else [])
        else:
            ed.append(" | ".join([degree_line, e["college"], years] + ([gtxt] if gtxt else [])))
    blocks["education"] = head("education") + ed

    if p["certs"]:
        blocks["certifications"] = head("certifications") + [ba + c for c in p["certs"]]

    # assemble
    order = ["summary", "skills", "experience", "projects", "education", "certifications"]
    if rng.random() < 0.25:
        order = ["summary", "education", "skills", "experience", "projects", "certifications"]
    if not p["jobs"] and rng.random() < 0.7:
        order = ["summary", "education", "projects", "skills", "certifications", "experience"]
    lines: List[str] = list(blocks["contact"]) + [""]
    for k in order:
        if blocks.get(k):
            lines += blocks[k] + [""]
    text = "\n".join(lines).strip() + "\n"
    style["_blocks"] = {k: v for k, v in blocks.items()}
    return text, style, mentioned


def gold_of(p: Dict[str, Any], mentioned: set, today: date) -> Dict[str, Any]:
    entries = [{"title": j["title"], "company": j["company"], "start": f"{j['start'][0]:04d}-{j['start'][1]:02d}",
                "end": (f"{j['end'][0]:04d}-{j['end'][1]:02d}" if j["end"] else None)} for j in p["jobs"]]
    spans = [{"start": list(j["start"]), "end": list(j["end"]) if j["end"] else None} for j in p["jobs"]]
    return {
        "domain": p["domain"], "level": p["level"],
        "experience": entries,
        "total_months_as_of_generation": merged_months(spans, today),
        "education": [{"level": e["level"], "field": e["field"], "end_year": e["end_year"]} for e in p["education"]],
        "highest_education": max((e["level"] for e in p["education"]),
                                 key=lambda l: ["high_school", "diploma", "bachelor", "master", "phd"].index(l)),
        "projects": [{"title": x["title"], "tech": x["tech"]} for x in p["projects"]],
        "skills": sorted(mentioned),
        "certs": p["certs"],
    }


def build(count: int = 160) -> List[Dict[str, Any]]:
    rng = random.Random(SEED)
    today = date.today()
    out = []
    for i in range(1, count + 1):
        person = make_person(i, rng, today)
        text, style, mentioned = render(person, rng, today)
        blocks = style.pop("_blocks")
        out.append({"id": person["id"], "name": person["name"], "domain": person["domain"], "style": style,
                    "text": text, "blocks": blocks, "gold": gold_of(person, mentioned, today), "generated_on": today.isoformat()})
    return out


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 160
    data = build(n)
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {len(data)} resumes to {OUT}")
