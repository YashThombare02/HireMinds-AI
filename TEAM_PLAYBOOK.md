# HireMinds AI — Team Playbook for Three Parallel Developers (and Their AI Agents)

Read this whole file before writing any code. It is written for three humans (Yash, Vaibhav, Lekhit) **and** for the AI coding agents they each use (Codex, GPT, Claude, etc.). Each agent starts with no memory of this project, so everything it needs is here.

**Goal for today:** turn the working-but-shallow prototype into a production-quality, fully connected hiring platform, with three people building in parallel and nothing breaking.

---

## 0. How to use this file

1. Every person opens their own AI agent session in the repo root and pastes **Section 1 (Shared brief)** followed by **their own prompt from Section 10**.
2. The agent must also read the rest of this file when it needs details (rules, contracts, commands).
3. If a rule here conflicts with something an agent "thinks is better", the rule wins. If the rule seems wrong, stop and ask your human.

---

## 1. Shared brief (paste to every agent)

You are helping build **HireMinds AI**, an AI-powered hiring platform. You are one of three developers working in parallel; each has their own lane. Stay in your lane.

**Product in one paragraph.** Two roles: candidate and recruiter. A candidate registers, uploads a resume, sees an ATS score and suggestions to improve the resume, sees open jobs ranked by fit ("Jobs for you"), browses all jobs and applies. When they apply, the resume is screened automatically against the job. If the score is high enough they are shortlisted and get an LLM-generated test. If they pass, they get a live AI interview (text chat). If they pass that, the recruiter is notified that the candidate cleared every stage. The recruiter is also notified of each new application and can filter resumes by skills, generate tests with an LLM, view interview results, and override any automatic stop. A human recruiter makes every final decision. Nothing is auto-deleted or auto-rejected.

**Stack.** Backend: Python 3.12, FastAPI, SQLAlchemy 2.0 (typed `Mapped` style), Alembic, Pydantic v2, MySQL 8 (tests use in-memory SQLite). ML: scikit-learn, sentence-transformers (`all-MiniLM-L6-v2`), spaCy, PyMuPDF. LLM: Gemini or DeepSeek through `app/services/llm_client.py`. Frontend: React 19, TypeScript, Vite, Tailwind, React Router, Axios, Recharts.

**Repository layout** (git root is the folder containing this file):

    HireMinds-AI_sprint_1/
      backend/app/
        api/v1/endpoints/   thin HTTP handlers (auth, resumes, jobs, matching, ats, assessments, interviews, reports, health)
        api/deps.py         auth + role dependencies (require_candidate, require_recruiter, check_resource_owner)
        core/               config.py, database.py, security.py
        models/             SQLAlchemy models
        schemas/            Pydantic request/response models
        services/           ALL business logic lives here
        main.py             FastAPI app
      backend/alembic/versions/   migrations (single linear chain)
      backend/tests/        pytest suite
      frontend/src/
        pages/{common,candidate,recruiter}/   screens
        components/{ui,layout,guards}/        shared UI
        services/                             one Axios service file per backend area
        types/index.ts                        shared TypeScript types
        context/AuthContext.tsx, App.tsx

**The application pipeline (the heart of the product).** Statuses are stored as strings in `job_applications.status`:

| Status | Entered when | Next on pass | Next on fail |
|---|---|---|---|
| `applied` | candidate applies | screening runs immediately | `not_progressed` if ATS below the job's shortlist mark |
| `shortlisted` | ATS ≥ job.shortlist_threshold (default 60) | `assessment_pending` if job has a published assessment, else `interview_pending` | — |
| `assessment_pending` | test invite sent | `interview_pending` when score ≥ assessment.passing_score | `not_progressed` |
| `interview_pending` | test passed (or no test configured) | `recommended` when interview score ≥ job.interview_pass_score (default 60) | `not_progressed` |
| `recommended` | all stages passed | recruiter accepts or rejects | — |
| `not_progressed` | any stage below its mark | recruiter override moves it to a later stage | — |
| `accepted` / `rejected` | recruiter decision only | final | final |

Rules: only the pipeline service and recruiter actions change a status. Every change writes an `application_events` audit row (who, from, to, reason, scores). A candidate stopped by a system fault (LLM down, sandbox off) stays in its current status; never fail a candidate because of our bug. Practice interviews (no `application_id`) never affect the pipeline. Candidate-facing responses never contain answer keys.

---

## 2. Lanes and file ownership

Each file has exactly **one owner**. You may read anything. You may edit only your own files, plus the "shared hot files" in Section 4 using the append-only rules there. If you need a change in someone else's file, **stop and tell your human to ask the owner**. Do not make the change yourself, not even "a tiny fix".

### Lane Y — Yash: Pipeline, Notifications, Auth, Platform, Integration

Backend owns: `models/job.py`, `models/notification.py`, `models/user.py`, `services/pipeline_service.py` (new), `services/notification_service.py` (new), `services/email_service.py` (new), `services/report_service.py`, `api/v1/endpoints/jobs.py`, `notifications.py` (new), `auth.py`, `reports.py`, `health.py`, `core/security.py`, `api/deps.py`, `main.py`, `schemas/job.py`, `schemas/auth.py`, `schemas/user.py`, `schemas/notification.py` (new), `schemas/report.py`, `tests/test_jobs.py`, `test_auth.py`, `test_pipeline.py` (new), `test_notifications.py` (new), `test_reports_integration.py`, `docker-compose.yml`, `run.bat`, `run.sh`, `docs/` diagrams.

Frontend owns: `App.tsx`, `routes/*` (new), `components/layout/*`, `components/guards/*`, `context/AuthContext.tsx`, `pages/common/*`, `pages/candidate/CandidateDashboard.tsx`, `JobBrowsePage.tsx`, `JobDetailPage.tsx`, `CandidateReportPage.tsx`, new `MyApplicationsPage.tsx`, `pages/recruiter/RecruiterDashboard.tsx`, `JobListPage.tsx`, `JobCreateEditPage.tsx`, `ApplicantRankingPage.tsx`, `RecruiterCandidateReportPage.tsx`, new notification bell components, `services/api.ts`, `authService.ts`, `jobService.ts`, `reportService.ts`, `notificationService.ts` (new), `types/pipeline.ts` (new).

Also owns: integration branch `develop`, Alembic merge/ordering, the end-to-end script, deployment.

### Lane V — Vaibhav: Resume Engine, Matching, ATS, Benchmarks

Backend owns: `services/pdf_parser.py`, `section_extractor.py`, `skill_extractor.py`, `skill_matcher.py`, `tfidf_matcher.py`, `semantic_matcher.py`, `match_service.py`, `ats_service.py`, new `resume_suggestion_service.py`, `job_recommendation_service.py`, `bm25_matcher.py`, `models/resume.py`, `models/match.py`, new `models/skill.py`, `models/resume_suggestion.py`, `api/v1/endpoints/resumes.py`, `matching.py`, `ats.py`, `schemas/resume.py`, `match.py`, `ats.py`, new `schemas/suggestion.py`, data files `backend/app/data/skills/*`, `backend/benchmarks/*` (new), `tests/test_resumes.py`, `test_matching.py`, `test_ats.py`, new `test_suggestions.py`, `test_recommendations.py`.

Frontend owns: `pages/candidate/ResumeManagementPage.tsx`, `ResumeDetailPage.tsx`, `MatchAtsDetailPage.tsx`, new `JobsForYouPage.tsx`, new resume/suggestion components under `components/resume/`, `services/resumeService.ts`, `matchingService.ts`, `types/resume.ts` (new).

### Lane L — Lekhit: Assessments, Coding Sandbox, AI Interview

Backend owns: `services/assessment_service.py`, `coding_sandbox.py`, `llm_client.py`, `gemini_client.py`, `deepseek_client.py`, `interview_service.py`, `models/assessment.py`, `models/interview.py`, `api/v1/endpoints/assessments.py`, `interviews.py`, `schemas/assessment.py`, `interview.py`, data files `backend/app/data/question_bank/*` (new), seed script `backend/scripts/seed_question_bank.py` (new), `tests/test_assessments.py`, `test_interviews.py`, `test_gemini_live.py`.

Frontend owns: `pages/candidate/CandidateAssessmentsPage.tsx`, `AssessmentRunnerPage.tsx`, `MockInterviewListPage.tsx`, `MockInterviewRunnerPage.tsx`, new `OfficialInterviewPage.tsx`, `pages/recruiter/AssessmentManagementPage.tsx`, `AssessmentDetailPage.tsx`, new `InterviewResultsPage.tsx`, `components/assessment/*`, `components/interview/*` (new), `services/assessmentService.ts`, `interviewService.ts`, `types/assessment.ts`, `types/interview.ts` (new).

**Known exception:** the uncommitted draft on Yash's branch added `application_id` to `models/interview.py`. Lekhit keeps that field when merging; Yash must not touch that file again.

---

## 3. Contracts between lanes (the only allowed coupling)

Lanes talk **only** through these function signatures and endpoint shapes. A contract may be extended (new optional fields) but never changed or removed without all three agreeing in chat first.

Yash creates **stub versions of every contract below within the first hour and merges them to `develop`** (stubs are safe no-ops or return `None`). Until the stubs are on `develop`, Vaibhav and Lekhit build internals and **do not import** the other lanes' functions. Wire the hooks last.

| # | Contract | Provider | Callers | Signature / shape |
|---|---|---|---|---|
| C1 | Notify a user | Yash | everyone | `notification_service.notify(db, user_id: int, type: str, title: str, message: str, link: str \| None = None, application_id: int \| None = None, email: bool = False) -> Notification` |
| C2 | Resume ATS result | Vaibhav (exists today) | Yash | `ats_service.compute_and_store(db, resume, job, use_semantic=True) -> tuple[MatchResult, dict]`. The dict must keep `ats_score` (float 0-100 or `None`), `status`, `confidence`, `breakdown`. Additive changes only. |
| C3 | Published assessment for a job | Lekhit | Yash | `assessment_service.get_published_assessment_for_job(db, job_id: int) -> Assessment \| None` |
| C4 | Did the attempt pass? | Lekhit | Yash | `assessment_service.attempt_passed(attempt) -> bool \| None` (`None` while not evaluated) |
| C5 | Assessment finished | Yash | Lekhit | `pipeline_service.on_assessment_evaluated(db, attempt) -> None` — Lekhit calls this at the end of `submit_attempt` flow |
| C6 | Official interview finished | Yash | Lekhit | `pipeline_service.on_interview_evaluated(db, session) -> None` — called when an interview with `application_id` is finalized |
| C7 | Stage gate | Yash | Lekhit | `pipeline_service.require_application_status(db, application_id: int, candidate_id: int, allowed: set[ApplicationStatus]) -> JobApplication` — raises HTTP 404 if not the candidate's application, HTTP 409 if wrong status |
| C8 | Jobs for you | Vaibhav | Yash (dashboard) | `GET /api/v1/resumes/{resume_id}/recommended-jobs` → list of `{job_id, title, company_name, match_percent, matched_skills[], missing_skills[], reason}` |
| C9 | Resume suggestions | Vaibhav | Yash (dashboard) | `GET /api/v1/resumes/{resume_id}/suggestions` → list of `{id, category, severity, title, detail, evidence}` |
| C10 | Skill filter for applicants | Vaibhav | Yash | `skill_matcher.match_skills(required: list[str], candidate: list[str]) -> dict` keeps its current return keys; Yash builds recruiter must-have / nice-to-have filters on top |

Any new status value, new notification `type`, or new shared field must be announced in the team chat **before** it is merged.

---

## 4. Shared hot files (conflict magnets) — append-only protocol

These files are touched by more than one lane. Merge conflicts here are the most likely way to break things. Rules:

1. **Add only; never reformat, reorder, rename or "clean up"** anything in a hot file.
2. Add your lines inside your own marker block, created once at the end of the section:
   `# --- lane V ---` … `# --- end lane V ---` (use `//` comments in TypeScript).
3. Do not touch another lane's block.

| File | How each lane adds to it |
|---|---|
| `backend/app/models/__init__.py` | one import line and one `__all__` entry in your block |
| `backend/app/api/v1/api.py` | one `include_router` line in your block |
| `backend/app/core/config.py` | new settings inside your own commented block (`# ---- lane V settings ----`); give every setting a safe default |
| `backend/requirements.txt` | new dependency under a `# lane V` comment, pinned to a minimum version; explain in the PR why it is needed |
| `backend/.env.example` | document each new variable under your lane comment |
| `frontend/src/types/index.ts` | **do not edit.** Put your types in `types/<your-file>.ts`; Yash re-exports them once |
| `frontend/src/App.tsx`, `components/layout/Navbar.tsx` | **Yash only.** In the first hour Yash splits routes into `routes/pipelineRoutes.tsx`, `routes/resumeRoutes.tsx`, `routes/assessmentRoutes.tsx` and nav items into per-lane files. After that each lane edits only its own route and nav file |
| `frontend/src/services/api.ts` | Yash only. Use the exported Axios instance; never create a second one |

### Database migrations (Alembic) — the single biggest risk

Current migration chain (one head): `1a960099e232 → 1d62e861b918 → b91f78cbadbe → 0e72ba8e5bf5 → 7f3c9a1b2d4e → 8b7d4e2f1a90 → 6f4e2d8c1b3a` (head).

Rules:
1. Every schema change needs a migration. One migration file per lane per change set, with a lane prefix in the message: `alembic revision -m "lane_v add resume suggestions table"`.
2. There must always be **exactly one head** on `develop`. Before opening a pull request run `alembic heads`. If another lane merged a migration first, edit **your** file's `down_revision` to the new head (do not create a merge migration unless Yash asks).
3. Yash adds `tests/test_alembic_single_head.py` in the first hour (reads the script directory, needs no database). It must stay green.
4. Never edit or delete a migration that is already on `develop`. Fix forward with a new one.
5. Prefer **additive** changes: new nullable columns, new tables, new indexes. Never drop or rename a column or table that exists today.
6. Status values are stored as strings, so adding a new status needs no migration; renaming one is forbidden.

---

## 5. Environment setup (each person, on their own machine)

Never share a database or an `.env` file. Each person runs their own MySQL.

PowerShell, from the repo root:

    cd HireMinds-AI_sprint_1\backend
    py -3.12 -m venv venv
    .\venv\Scripts\python.exe -m pip install -r requirements.txt
    copy .env.example .env      # then edit DB_PASSWORD, add your own GEMINI_API_KEY if you have one

Python 3.12 or newer is required; the default Python 3.9 on some machines will not work.

MySQL 8 in Docker (optional but needed for `test_auth.py` and running the real app):

    docker run -d --name hireminds-mysql -e MYSQL_ROOT_PASSWORD=root -e MYSQL_DATABASE=hireminds_ai -p 3306:3306 mysql:8

Then set `DB_PASSWORD=root` in `.env` and run `.\venv\Scripts\python.exe -m alembic upgrade head`.

Run the app: backend `.\venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000` (docs at `/api/v1/docs`); frontend `cd ..\frontend; npm install; npm run dev` (port 5173, proxies `/api` to 8000).

**Checks that must pass before every pull request:**

    cd HireMinds-AI_sprint_1\backend
    .\venv\Scripts\python.exe -m pytest -q --deselect tests/test_gemini_live.py
    .\venv\Scripts\python.exe -m alembic heads        # exactly one line
    cd ..\frontend
    npm run build                                      # runs tsc and vite build; must have zero errors

Notes for agents: `tests/test_auth.py` needs a real MySQL server; without one it fails with a connection error that is **not** a code bug (report it, do not "fix" it). All other tests use in-memory SQLite. The frontend has no lint or unit-test script yet, so `npm run build` is the gate.

**Baseline first.** At the very start each person runs the full suite once and notes which tests already fail, so nobody is blamed for, or "fixes", pre-existing failures. Post the list in the team chat.

---

## 6. Git workflow

- `main` is always demo-ready. Nobody pushes to it directly.
- `develop` is the integration branch. Yash creates it from `main` and pushes it first: `git switch -c develop main; git push -u origin develop`.
- Branches: `yash/<topic>`, `vaibhav/<topic>`, `lekhit/<topic>`, always cut from the latest `origin/develop`. (Yash's draft currently lives on `feature/hiring-pipeline`; keep working there or rename it, then rebase onto `develop`.)
- Make **small commits** (one logical change each) with clear messages: `feat(resume): fuzzy skill matching`, `fix(pipeline): ...`, `test(...)`, `docs(...)`.
- Before opening a PR: `git fetch origin && git rebase origin/develop`, then run the checks in Section 5.
- Merge to `develop` at least every ~2 hours so work stays integrated. A PR touching only your lane's files and passing all checks can be merged by its author. A PR touching anything else needs the file owner's approval.
- `develop` → `main` only at sync gates (Section 8), after the whole team has run the end-to-end scenario.
- **Forbidden for agents:** `git push --force` to shared branches, `git reset --hard` on shared branches, rewriting history that others have pulled, committing `.env`, API keys, tokens or the `venv/` and `node_modules/` folders, deleting branches you did not create.
- Repository: the shared team repo is `https://github.com/YashThombare02/HireMinds-AI.git`. Vaibhav and Lekhit clone it, so for them `origin` is that repo. Yash adds both as collaborators (repo Settings → Collaborators) before anyone pushes.
- Yash's local clone still has `origin` pointing at the original repo (`Aayush9004/HireMinds-AI`, where Yash has no write access). Fix it once: `git remote rename origin upstream; git remote rename mine origin`. After that every command in this file that says `origin` means the team repo.

---

## 7. Engineering standards (rules for the agent writing code)

**Do not break things**
1. Changes are **additive**. Do not rename or remove public functions, endpoints, DB columns, enum values, response fields or TypeScript types that already exist. New response fields must be optional.
2. Keep every existing function's signature and return keys. If you need new behaviour, add a new function or an optional parameter with a default.
3. Do not change existing tests to make them pass. If an old test fails because of your change, your change is wrong, unless the owner of that test agrees the old behaviour was a bug.
4. No drive-by refactors, formatting passes or dependency upgrades outside your task.
5. Any risky or behaviour-changing feature goes behind a setting that defaults to the old behaviour (for example `NEW_PARSER_ENABLED=false`), then flip the default once the team has verified it.

**Backend style (follow what is already there)**
- Endpoints are thin: validate input, check role and ownership, call a service, return a schema. Business logic lives in `services/`.
- SQLAlchemy 2.0 typed models (`Mapped[...]`, `mapped_column`). Pydantic v2 schemas with `model_config = ConfigDict(from_attributes=True)`.
- Use the existing dependencies `require_candidate`, `require_recruiter`, `get_current_user`, and `check_resource_owner`. A recruiter may only see applicants of their own jobs; a candidate only their own data.
- Never return answer keys, hashed passwords, internal prompts or API keys to a client.
- LLM calls go through `get_llm_client()`. Every LLM feature needs a **deterministic fallback** so the product works without an API key, and strict JSON validation of the model's output. Model output is data, never executed.
- Comments explain **why** (a measurement, a failure that happened, a rejected alternative), not what the line does.
- Secrets only from environment variables via `core/config.py`. No new hard-coded keys.
- Log without personal data (no resume text, no emails).

**Tests**
- Every new service function and endpoint gets pytest tests in your lane's test files. Follow the fixture pattern in `tests/test_assessments.py` (in-memory SQLite, dependency overrides).
- Mock the LLM and Docker in tests. Tests must never call the network, a real Gemini key, or a container.
- Test the failure paths too: wrong role, someone else's resource, LLM error, empty input.

**Frontend style**
- TypeScript strict; no `any` unless unavoidable and commented. Use the existing `components/ui/*` building blocks and the shared Axios instance in `services/api.ts`.
- Every screen has loading, empty and error states. Keyboard-accessible forms, labels on inputs, works at 375 px width.
- Do not import another lane's page or service. Share only via `components/ui` and the contract endpoints.

**Honesty rules for agents**
- Never claim something works without running it. Report exactly what you ran and what it printed. If you could not run it, say so.
- Never silence a failing test or skip it to get green.
- If requirements are unclear, ask your human; do not guess on contracts, statuses or schema.

---

## 8. Day plan and sync gates

Times are relative; adapt to your day.

| When | Yash | Vaibhav | Lekhit |
|---|---|---|---|
| Hour 0 (everyone) | Environment setup, run baseline, post failing-test list | same | same |
| Hours 0–1 | **Scaffolding gate:** create `develop`, split App.tsx routes and nav per lane, add contract stubs C1/C5/C6/C7, add `test_alembic_single_head.py`, add `scripts\check.ps1` running the Section 5 checks, add `THIRD_PARTY.md` | Read the resume/matching code, create the benchmark data (synthetic resumes, jobs and human labels), no shared-file edits yet | Read assessment/interview code, create the question bank JSON (60 MCQ + 15 coding) and its loader, no shared-file edits yet |
| **Gate 1** | Merge scaffolding to `develop`; everyone `git rebase origin/develop` | rebase | rebase |
| Hours 1–5 | Pipeline models + migration, notification service, pipeline service, jobs endpoints, auth hardening | Skill taxonomy and new extractor, parser upgrade, matching upgrade, suggestions, jobs-for-you | Assessment hardening, sandbox hardening, official interview engine |
| **Gate 2** (every ~2 h) | Merge to `develop`, re-run all checks | same | same |
| Hours 5–7 | Frontend: bell, tracker, filters, override, job pipeline settings | Frontend: resume, suggestions, Jobs for you | Frontend: assessment runner, official interview, recruiter assessment and results |
| **Gate 3 (integration)** | Wire C5/C6/C7 hooks to Lekhit's code, C2 to Vaibhav's engine; run the end-to-end scenario | support Yash | support Yash |
| Final | Docs, diagrams, deploy, merge `develop` → `main` | accuracy report | question bank report |

**End-to-end scenario (all three must pass it before anything goes to `main`):**
1. Register a candidate and a recruiter. Recruiter posts a job (pass marks default to 60) and publishes an LLM-generated or bank-generated assessment for it.
2. Candidate uploads a resume: ATS score and at least five suggestions appear; Jobs for you lists the job.
3. Candidate applies: recruiter gets a notification; candidate sees an instant screening result.
4. Above the mark → test invite arrives; below it → `not_progressed` with reasons and the recruiter is told.
5. Candidate passes the test → interview invite; opening the interview or the test too early is refused.
6. Candidate passes the interview → `recommended`; recruiter notified in app and by email (if SMTP configured).
7. Recruiter overrides a stopped candidate with a reason; the audit trail shows it.
8. A practice interview changes nothing in the pipeline.

---

## 9. Definition of done (every task)

- [ ] Code is in your own lane's files (plus append-only hot-file lines).
- [ ] New and old tests pass; failing-before tests are unchanged and listed.
- [ ] `alembic heads` shows exactly one head; migration included if schema changed.
- [ ] `npm run build` has zero errors (if frontend touched).
- [ ] No secrets, no `.env`, no `venv` or `node_modules` in the diff.
- [ ] Contracts unchanged, or the change was agreed in chat.
- [ ] Docs updated (a short note in `docs/` for new settings, endpoints or data files).
- [ ] The agent's final report lists: files changed, tests run with results, migrations added, contracts touched, anything left undone.

Use this as the PR description:

    ## What
    ## Why
    ## Files changed (lane check: all mine? yes/no)
    ## Migration (revision id, or none)
    ## Contracts touched (none / list)
    ## Tests run and results (paste the summary lines)
    ## Not done / follow-ups

---

## 10. Prompts to paste (one per person)

Paste Section 1 first, then your own prompt below. Replace nothing; they are ready to use.

### 10.1 Prompt for Yash (Pipeline, Notifications, Auth, Platform, Integration)

    You are Yash's coding agent. Read TEAM_PLAYBOOK.md at the repo root completely first. You own Lane Y (Section 2): pipeline engine, notifications, jobs and applications, auth and security, the frontend shell and dashboards, the integration branch, and deployment. You are also the integrator: you unblock the other two lanes.

    State of the code: an uncommitted draft exists on branch feature/hiring-pipeline in backend/app/models: new application statuses (interview_pending, recommended, not_progressed), job pipeline settings (pipeline_enabled, shortlist_threshold, interview_pass_score), job_applications.screening_score / screening_details / stage_failed, an ApplicationEvent audit model, a Notification model, and interview_sessions.application_id. Run `git status` and `git diff` to see it, review it, keep what is correct, then continue. No migration exists for it yet.

    Do these in order, committing after each:

    STEP 1 (FIRST HOUR, blocks the others, do it before anything else):
    - Create branch develop from main and push it.
    - Split frontend routes in App.tsx into routes/pipelineRoutes.tsx, routes/resumeRoutes.tsx, routes/assessmentRoutes.tsx and split nav items in Navbar.tsx into per-lane files, without changing any behaviour. Verify npm run build is clean and every old URL still works.
    - Create stub implementations of contracts C1, C5, C6, C7 (Section 3) in services/notification_service.py and services/pipeline_service.py as safe no-ops with correct signatures and docstrings.
    - Add tests/test_alembic_single_head.py (uses alembic ScriptDirectory, no database needed).
    - Add scripts/check.ps1 that runs the Section 5 checks.
    - Add THIRD_PARTY.md (empty table: component, project, licence, what we reused).
    - Commit, merge into develop, tell the team in chat that Gate 1 is open.

    STEP 2: finish the models draft, write the Alembic migration (single head!), and export new models in models/__init__.py inside your marker block.
    STEP 3: notification_service (in-app always; email through SMTP settings only if configured, sent from a FastAPI BackgroundTask so a slow mail server never blocks a request), endpoints GET /notifications, POST /notifications/{id}/read, POST /notifications/read-all, GET and PUT /notifications/preferences, with tests.
    STEP 4: pipeline_service: transition table from Section 1, screening on apply (call ats_service.compute_and_store, contract C2), audit events, shortlist invite, on_assessment_evaluated, on_interview_evaluated, require_application_status, recruiter override with mandatory reason, rescreen preview and confirm. Idempotent: running a step twice must not duplicate events or notifications. Hook it into the apply endpoint. Use contracts C3 and C4 to look up the assessment. Full unit tests of every transition, including override and fault handling.
    STEP 5: jobs endpoints: pipeline settings on create and edit, applicants list with must-have and nice-to-have skill filters (contract C10), application timeline, override, rescreen.
    STEP 6: auth hardening: no insecure default SECRET_KEY outside development, refresh tokens, login rate limit, password reset by email, and fix the over-permissive CORS regex in main.py (it currently allows any origin with credentials).
    STEP 7: frontend: notification bell, My Applications with a stage tracker, recruiter applicant filters, override screen, job pipeline settings form, dashboards using C8 and C9 when available.
    STEP 8 (Gate 3): wire the hooks with Vaibhav's and Lekhit's code, write and run the end-to-end scenario from Section 8, update report_service, docker-compose, docs and the four submission diagrams listed in WhatToDo.md.

    Never edit files owned by Vaibhav or Lekhit. Never change a contract signature without telling the team. After each step report: files changed, tests run with results, migration revision, and what is left.

### 10.2 Prompt for Vaibhav (Resume Engine, Matching, ATS, Benchmarks)

    You are Vaibhav's coding agent. Read TEAM_PLAYBOOK.md at the repo root completely first. You own Lane V (Section 2): resume parsing, skill extraction, matching, ATS scoring, resume suggestions, Jobs for you, benchmarks and the resume-related frontend.

    Why this lane needs work: skill_extractor.py matches about 90 hard-coded skills with regex; section_extractor.py uses fixed regex and takes the first "N years" it sees as experience; tfidf_matcher.py fits TF-IDF on only two documents (the resume and the job), so the IDF part carries almost no information. Rebuild these to production depth while keeping every existing function signature and return key (contracts C2 and C10).

    Do these in order, committing after each, with tests:

    STEP 1 (no shared files needed): create backend/benchmarks/ with a dataset of at least 50 synthetic resumes (no real personal data) and 15 jobs, with human labels (strong, partial, poor fit) for resume-job pairs and hand-listed skills per resume. Write the labelling guide. A public labeled set such as the Hugging Face dataset cnamuangtoun/resume-job-description-fit may be added for a second benchmark; check its licence first.
    STEP 2: skill taxonomy as data files under backend/app/data/skills/ (target 500+ skills with aliases and categories, ESCO-aligned), and a new extractor behind the same extract_skills_from_text(text) -> List[str] function: boundary-safe phrase matching, fuzzy matching for typos, embedding match to the taxonomy for unseen phrases, weighting by where a skill appears (skills section, project, experience bullet). Behind a setting NEW_SKILL_EXTRACTOR_ENABLED that defaults to false until your benchmark shows it is better; then flip the default.
    STEP 3: parser upgrade: layout-aware PDF and DOCX text, OCR fallback for scanned PDFs (clear error if OCR is unavailable), section detection by headings, experience entries with parsed date ranges and computed months of experience, education, projects with tech stack, certifications. Keep the existing resume model fields; add new ones as nullable columns via a migration.
    STEP 4: matching upgrade: BM25 and TF-IDF fitted on the real job corpus, cached MiniLM embeddings, requirement-level matching (each job requirement matched to the best resume sentence and marked covered, partial or missing, with the evidence sentence), section-to-section comparison. Extend the ATS breakdown additively; keep the five-factor weights (40/25/15/10/10) and the 0-100 score.
    STEP 5: resume_suggestion_service and GET /resumes/{id}/suggestions (contract C9): missing sections, no dates, no measurable results, weak verbs, missing links, top missing skills ranked by how many open jobs ask for them. Every suggestion carries the evidence that triggered it. Cache in a resume_suggestions table.
    STEP 6: job_recommendation_service and GET /resumes/{id}/recommended-jobs (contract C8): score the resume against every open job, cache, refresh when a resume or job changes, return the top matches with matched and missing skills and a one-line reason.
    STEP 7: benchmark runner backend/benchmarks/run_benchmark.py that, with one command, writes docs/ACCURACY_REPORT.md: skill extraction precision, recall, F1; TF-IDF, BM25, embedding and hybrid ranking quality (Spearman and NDCG@10 against human labels, top-3 hit rate); ablation (each signal removed); ATS weight sensitivity; a redaction test showing the score changes by less than 2 points when name, gender and college are removed; selection rate and impact ratio per fit group with an honest statement of limits. Report what is measured; never tune on the test labels.
    STEP 8: frontend: ResumeManagementPage, ResumeDetailPage (parsed sections, editable), suggestions panel, JobsForYouPage, MatchAtsDetailPage with requirement-level evidence. Put types in types/resume.ts and use your lane's route and nav files.

    Never edit files owned by Yash or Lekhit. Do not call pipeline_service yourself; Yash calls your engine through contract C2. Your engines must work with no LLM key and no internet after the first model download. After each step report: files changed, tests run with results, migration revision, benchmark numbers, and what is left.

### 10.3 Prompt for Lekhit (Assessments, Coding Sandbox, AI Interview)

    You are Lekhit's coding agent. Read TEAM_PLAYBOOK.md at the repo root completely first. You own Lane L (Section 2): LLM-generated assessments, the question bank, the coding sandbox, and the AI interview, plus their frontend.

    Context: assessments exist but are not gated (any candidate can take any active assessment) and no question bank exists; the coding sandbox is off by default; the interview exists only as a self-service practice tool. The product needs: recruiter generates a test with an LLM and publishes it, only shortlisted candidates receive it, passing it unlocks an official AI interview tied to the application, and the pipeline (Yash's lane) is told the results through contracts C5 and C6.

    Do these in order, committing after each, with tests (mock the LLM and Docker; never call the network in tests):

    STEP 1 (no shared files needed): question bank under backend/app/data/question_bank/: at least 60 multiple-choice and 15 coding questions across Python, JavaScript, SQL, React, FastAPI, OOP, DSA, Git, Docker, with difficulty, skill tag, answer key, explanation, and for coding: starter code, test cases and a reference solution. A loader and backend/scripts/seed_question_bank.py. A validation test proving every question is well formed and every reference solution passes its own test cases.
    STEP 2: assessment generation hardening: strict JSON schema and validation, one retry on invalid model output, automatic fallback to the question bank filtered by the job's skills when the LLM is unavailable, a published flag and an invite deadline in hours (additive migration, single head), per-candidate shuffling of question and option order, server-enforced timer with auto-submit, one attempt per candidate, answer keys never in candidate responses. Add get_published_assessment_for_job (C3) and attempt_passed (C4). Only candidates whose application status is assessment_pending may start it: call pipeline_service.require_application_status (C7) once Yash has merged the stub, and call pipeline_service.on_assessment_evaluated (C5) after grading.
    STEP 3: sandbox hardening: container per submission with no network, read-only filesystem, tmpfs for scratch, memory, CPU and process limits, a hard timeout, output size cap, no host mounts, container destroyed afterwards, clear result states (passed, failed, error, timeout, sandbox unavailable). If the sandbox is unavailable, coding questions are marked not evaluated and excluded from the score; they are never treated as wrong. Tests: infinite loop stops within the timeout, network access fails, oversized output is truncated. Document the design in docs/PHASE8_TECHNICAL_ASSESSMENTS.md. Study Judge0 and its isolate approach for ideas only; Judge0 is GPL-3.0, so do not copy its code.
    STEP 4: official interview: POST /interviews/official/start for an application in status interview_pending (C7 gate); the interviewer is grounded in the job description, the candidate's resume skills and the weak areas from the test result; one question at a time with adaptive follow-ups; time-boxed and resumable after a disconnect; rubric scored per criterion (correctness, relevance, clarity, reasoning) in a fixed order with a written justification for each; deterministic fallback when the LLM fails; finalize produces transcript and report and calls pipeline_service.on_interview_evaluated (C6). A model or system failure must never fail the candidate: leave the status unchanged and flag it.
    STEP 5: keep practice mode working and separate (no application_id). Add a test proving a practice interview never changes an application or calls the pipeline.
    STEP 6: tests for scoring consistency: run the rubric on the same answers several times with a mocked model and check the aggregation is stable; check that answer order does not change scores in the deterministic part.
    STEP 7: frontend: AssessmentRunnerPage (timer, auto-submit, autosave), CandidateAssessmentsPage (invitations and results), OfficialInterviewPage (chat UI with timer), MockInterviewListPage and MockInterviewRunnerPage for practice; recruiter AssessmentManagementPage (generate with job, counts, difficulty, duration, pass mark; preview, edit, publish) and AssessmentDetailPage, plus InterviewResultsPage (transcript, rubric, justifications). Put types in types/assessment.ts and types/interview.ts and use your lane's route and nav files.

    Never edit files owned by Yash or Vaibhav (except the interview_sessions.application_id field already added to models/interview.py, which you keep). Until Yash's stubs are on develop, do not import pipeline_service. After each step report: files changed, tests run with results, migration revision, and what is left.

---

## 11. Quick reference

- API docs when the backend runs: `http://127.0.0.1:8000/api/v1/docs`
- Frontend dev server: `http://localhost:5173`
- Default pass marks: shortlist 60, assessment 60, interview 60 (per job, recruiter can change)
- Submission deliverables list: `WhatToDo.md` (diagrams, accuracy, question pool)
- Open-source reuse: only adopt MIT or Apache-2.0 code; learn from GPL or AGPL projects (Judge0, mockinterview) but never copy their code; record every reuse in `THIRD_PARTY.md`
- When blocked or unsure: stop, write down the question, and ask your human. A wrong guess on a contract costs the whole team more time than waiting five minutes.
