# HireMinds AI: Team Prompts (copy and paste in order)

This file is the **one thing each of us opens**. It holds short, numbered prompts for Yash (Y), Vaibhav (V) and Lekhit (L). Paste them into your coding agent (Codex / GPT) **one at a time, in order**. Never paste the next prompt until the agent has reported and you have checked the report.

The full rules, file ownership and contract definitions are in `TEAM_PLAYBOOK.md`. This file tells you **what to paste and when**.

---

## 0. Setup (everyone, once)

```powershell
git clone https://github.com/YashThombare02/HireMinds-AI.git
cd HireMinds-AI
git checkout develop
git checkout -b <yourname>/work      # yash/work, vaibhav/work, lekhit/work
```

**Branch rules**
- `main` is demo-ready; nobody pushes to it. `develop` is the integration branch; you reach it only through the MERGE prompt.
- Your branch is `yash/work`, `vaibhav/work` or `lekhit/work`, always cut from the latest `origin/develop`. If it already exists: `git checkout <yourname>/work; git merge origin/develop`.
- Make small commits (`feat(...)`, `fix(...)`, `test(...)`, `docs(...)`).
- Never force-push, never `git reset --hard` on shared branches, never delete a branch you did not create.

Open your agent **inside this folder**. Then paste **P0** below (once per new agent session), then your prompts in order.

## P0. Paste first in every new session

```
Read AGENTS.md and TEAM_PLAYBOOK.md at the repo root completely. I am <YASH | VAIBHAV | LEKHIT>, so you work only in my lane (Playbook Section 2): Yash = Lane Y, Vaibhav = Lane V, Lekhit = Lane L.

Standing rules for every prompt I give you:
1. Do only the step I paste. Do not start the next step.
2. Edit only files my lane owns. In shared files, append only inside my own marker block. If something needs a change in another lane's file, stop and tell me.
3. Changes are additive: never rename or remove existing functions, endpoints, columns, enum values, response fields or types.
4. Any schema change needs an Alembic migration, and `alembic heads` must show exactly ONE head. Create the migration last, right after `git pull origin develop`, with down_revision set to the head that is on develop at that moment.
5. Tests must mock the LLM, Docker and the network. Never put secrets, .env, venv/ or node_modules/ in a commit.
6. When the step is done: run the Section 5 checks from the playbook (backend pytest, `alembic heads`, and `npm run build` if you touched the frontend), commit with a clear message, then STOP and report in this format:
   FILES CHANGED: ...
   CHECKS RUN AND RESULTS: ... (real output, not a guess)
   MIGRATION REVISION: ... or none
   LEFT / RISKS: ...
7. If a check fails, fix it before reporting. If you cannot, say so plainly.
8. Branch workflow: stay on my own branch (<yourname>/work, cut from origin/develop), make small commits (`feat(...)`, `fix(...)`, `test(...)`, `docs(...)`), never push to main, never force-push, never reset shared branches. Merge into develop only through the MERGE prompt.
Reply "ready" and wait for my first step.
```

---

## 1. Sync gates (what is allowed to start when)

| Gate | Opens when | Who tells the team |
|---|---|---|
| **G0** | Everyone has cloned, is on their own branch from `develop`, and P0 has been pasted. | Everyone |
| **G1** | Yash has merged **Y1** (scaffolding and contract stubs) into `develop`. | Yash posts "G1 open". Others run `git pull origin develop`. |
| **G2** | Yash has merged **Y3** (models, migration, notifications) into `develop`. | Yash posts "G2 open". Everyone pulls. |
| **G3** | V6 and L6 are merged and Yash has merged **Y5** (real pipeline). | Yash posts "G3 open". Integration begins. |

Order of work, so nobody is blocked:

- **Right now, in parallel:** Y1, V1, V2, V3, L1 (these touch no shared files).
- **After G1:** L2 onward and V4 onward (they need the route and nav split and the stubs).
- **After G2:** anything that adds a migration is rebased onto the current head.
- **After G3:** Y8 and Y9 (end-to-end and deployment).

### Merge procedure (use the MERGE prompt whenever a step says MERGE)

```
MERGE: run `git fetch origin`, then `git merge origin/develop` into my branch. Resolve conflicts only in my own files; if a conflict is in someone else's file, stop and tell me. If I added a migration, set its down_revision to the single current head on develop and confirm `alembic heads` shows ONE head. Run the full Section 5 checks. If all pass, push my branch and merge it into develop with `git checkout develop; git pull origin develop; git merge --no-ff <my branch>; git push origin develop`. Report the checks and the commit hash.
```

**Do not merge on red checks.** If `develop` breaks, whoever merged last fixes it first.

### Migration rule (the number one cause of breakage)

The Alembic chain must stay one line. Only create your migration at merge time, pointing at the head that exists on `develop` then. If two people merge migrations close together, the second must re-point `down_revision` and rerun the single-head test.

---

## 2. YASH: prompts Y1 to Y9

### Y1 (do first, blocks everyone)
```
STEP Y1: scaffolding. On a branch from develop do all of the following with NO behaviour change:
(a) Split the route list in frontend/src/App.tsx into frontend/src/routes/{types.ts,pipelineRoutes.tsx,resumeRoutes.tsx,assessmentRoutes.tsx,index.ts} as arrays of {path, roles, element}, rendered through RoleRoute. Same URLs and roles as today.
(b) Split nav links in frontend/src/components/layout/Navbar.tsx into frontend/src/nav/{types.ts,pipelineNav.ts,resumeNav.ts,assessmentNav.ts,index.ts} as {role,to,label,icon,order,mobile}. Keep desktop and mobile menus identical (the recruiter "Explore Jobs" link is desktop only).
(c) Create stubs, safe no-ops with correct signatures and docstrings, for contracts C1, C5, C6, C7 in backend/app/services/notification_service.py and backend/app/services/pipeline_service.py.
(d) Add backend/tests/test_alembic_single_head.py using alembic ScriptDirectory (no database needed).
(e) Add scripts/check.ps1 that runs the playbook Section 5 checks. Add THIRD_PARTY.md with an empty table (component, project, licence, what we reused).
Run `npm run build`, pytest (without test_auth.py, which needs MySQL), and `alembic heads`. Then MERGE.
```
**After it merges: tell the team "G1 open".**

### Y2
```
STEP Y2: review the draft model changes on branch feature/hiring-pipeline (git diff main..feature/hiring-pipeline -- HireMinds-AI_sprint_1/backend/app/models). Bring them onto my branch, keep what is correct, fix what is not (statuses interview_pending, recommended, not_progressed; Job.pipeline_enabled, shortlist_threshold, interview_pass_score; JobApplication.screening_score, screening_details, stage_failed; ApplicationEvent; Notification; InterviewSession.application_id). Export new models in models/__init__.py inside my marker block. Do NOT write the migration yet. Add model tests on SQLite.
```

### Y3
```
STEP Y3: (a) the Alembic migration for everything from Y2, with down_revision at the current head on develop, plus a data-safe upgrade and a working downgrade; confirm a single head. (b) notification_service: in-app always; email only if SMTP settings are configured, sent from a FastAPI BackgroundTask so a slow mail server never blocks a request; add SMTP settings to core/config.py without changing existing defaults. (c) endpoints GET /notifications, POST /notifications/{id}/read, POST /notifications/read-all, GET and PUT /notifications/preferences, owner-scoped. Tests for all. Then MERGE.
```
**After it merges: tell the team "G2 open".**

### Y4
```
STEP Y4: pipeline_service, part 1 (screening). Implement the transition table from the playbook Section 1 as one data-driven table. On apply: run ats_service.compute_and_store (contract C2), store screening_score and screening_details, move to shortlisted or not_progressed per job.shortlist_threshold, write an application_events row for every change, notify the recruiter of each new application. Idempotent: running it twice must not duplicate events or notifications. A system fault leaves the status unchanged and flags it. Hook it into the existing apply endpoint without changing its response shape. Unit tests for every transition and for idempotency.
```

### Y5
```
STEP Y5: pipeline_service, part 2 (the real contracts). Replace the stubs with real implementations: on_assessment_evaluated (C5), on_interview_evaluated (C6), require_application_status (C7), shortlist invite (uses C3 get_published_assessment_for_job and C4 attempt_passed when they exist on develop; if not yet, import them defensively and fall back to interview_pending), recruiter override with a mandatory reason, rescreen preview and confirm. Tests for each, including override from not_progressed and fault handling. Keep every stub signature unchanged. Then MERGE.
```
**After V6, L6 and this are merged: tell the team "G3 open".**

### Y6
```
STEP Y6: jobs endpoints. Pipeline settings on job create and edit (threshold fields validated 0 to 100), applicants list with must-have and nice-to-have skill filters (contract C10; if Vaibhav's matcher is not on develop yet, filter on the stored skill lists), application timeline from application_events, override and rescreen endpoints. Owner-scoped (404, never 403). Additive response fields only. Tests.
```

### Y7
```
STEP Y7: auth hardening. No insecure default SECRET_KEY outside development (fail at startup in production), refresh tokens, login rate limit, password reset by email through notification_service, and fix the over-permissive CORS regex in backend/app/main.py (restrict to configured origins). Existing login and register behaviour and response shapes must keep working. Tests.
```

### Y8
```
STEP Y8: frontend. Notification bell (unread count, list, mark read), My Applications page with a stage tracker driven by the timeline, recruiter applicant filters by skill, override screen with a required reason, job pipeline settings form, and dashboards using C8 (recommended jobs) and C9 (suggestions) once they exist. Use my lane's route and nav files. Types in types/pipeline.ts. `npm run build` and `npm run lint` clean. Then MERGE.
```

### Y9 (after G3)
```
STEP Y9: integration. Write and run the end-to-end scenario from playbook Section 8 against a test database: register, upload resume, apply, auto shortlist, assessment, pass, official interview, pass, recommended, recruiter notified, accept. Also run the not-progressed and override paths. Fix integration bugs in my own lane; for bugs in another lane, tell me which lane and the exact failing call. Update report_service, docker-compose, docs, and the four submission diagrams listed in WhatToDo.md.
```

---

## 3. VAIBHAV: prompts V1 to V9

### V1 (start now, no shared files)
```
STEP V1: benchmarks data. Create backend/benchmarks/ with at least 50 synthetic resumes (no real personal data) and 15 jobs, human labels (strong, partial, poor fit) for resume and job pairs, hand-listed skills per resume, and a LABELLING.md guide. Optionally note the public Hugging Face dataset cnamuangtoun/resume-job-description-fit as a second benchmark, but check its licence first and record it in the report; do not download it into the repo. Add a test that validates every file and label.
```

### V2 (start now)
```
STEP V2: skill taxonomy as data. Under backend/app/data/skills/ create taxonomy files: target 500+ skills with aliases and categories, ESCO-aligned. Add a loader and tests (no duplicate aliases across skills, all skills have a category). Do not change skill_extractor.py yet.
```

### V3 (start now)
```
STEP V3: new skill extractor, behind a flag. Implement it behind the same extract_skills_from_text(text) -> List[str] signature: boundary-safe phrase matching, fuzzy matching for typos, embedding match to the taxonomy for unseen phrases, weighting by where the skill appears. Add setting NEW_SKILL_EXTRACTOR_ENABLED (default false). Write a small script that scores old and new extractors on the V1 benchmark (precision, recall, F1). Tests. Keep the old extractor as the default.
```
**Pull `develop` after G1 is open, then continue.**

### V4 (after G1)
```
STEP V4: resume parser upgrade. Layout-aware PDF and DOCX text, OCR fallback for scanned PDFs (clear error if OCR is unavailable), section detection by headings, experience entries with parsed date ranges and computed months of experience, education, projects with tech stack, certifications. Keep existing resume model fields and function signatures; new fields are nullable columns with a migration created last (see migration rule). Tests with sample files. Then MERGE.
```

### V5
```
STEP V5: matching upgrade. BM25 and TF-IDF fitted on the real job corpus (not two documents), cached MiniLM embeddings, requirement-level matching (each job requirement matched to the best resume sentence and marked covered, partial or missing with the evidence sentence), section-to-section comparison. Extend the ATS breakdown additively; keep the five-factor weights (40/25/15/10/10), the 0 to 100 score, and the signatures of compute_ats_score and compute_and_store (contract C2). Tests.
```

### V6
```
STEP V6: suggestions and recommendations. resume_suggestion_service with GET /resumes/{id}/suggestions (contract C9): missing sections, no dates, no measurable results, weak verbs, missing links, top missing skills ranked by how many open jobs ask for them; every suggestion carries its evidence; cache in a resume_suggestions table. job_recommendation_service with GET /resumes/{id}/recommended-jobs (contract C8): score against every open job, cache, refresh on resume or job change, return matched and missing skills and a one-line reason. Owner-scoped. Migration last. Tests. Then MERGE.
```
**After it merges: tell the team V6 is done (feeds G3).**

### V7
```
STEP V7: benchmark runner. backend/benchmarks/run_benchmark.py that with one command writes docs/ACCURACY_REPORT.md: skill extraction precision, recall, F1; TF-IDF, BM25, embedding and hybrid ranking (Spearman, NDCG@10, top-3 hit rate); ablation; ATS weight sensitivity; a redaction test (score changes by less than 2 points when name, gender and college are removed); selection rate and impact ratio per fit group with an honest limits statement. Report what is measured; never tune on test labels. If the new extractor beats the old one, flip NEW_SKILL_EXTRACTOR_ENABLED to true in a separate, clearly labelled commit.
```

### V8
```
STEP V8: frontend. ResumeManagementPage, ResumeDetailPage (parsed sections, editable), suggestions panel, JobsForYouPage, MatchAtsDetailPage with requirement-level evidence. Types in types/resume.ts. Use only my lane's route and nav files. `npm run build` and `npm run lint` clean. Then MERGE.
```

### V9 (after G3)
```
STEP V9: support integration. Run the full backend suite against develop, fix failures in my lane, and for any failure in another lane tell me the exact test and call. Confirm contracts C2, C8, C9, C10 work as the pipeline calls them.
```

---

## 4. LEKHIT: prompts L1 to L9

### L1 (start now, no shared files)
```
STEP L1: question bank. Under backend/app/data/question_bank/ create at least 60 multiple-choice and 15 coding questions across Python, JavaScript, SQL, React, FastAPI, OOP, DSA, Git, Docker, with difficulty, skill tag, answer key, explanation; for coding add starter code, test cases and a reference solution. Add a loader and backend/scripts/seed_question_bank.py. Add a validation test proving every question is well formed and every reference solution passes its own test cases. No LLM and no network.
```
**Pull `develop` after G1 is open, then continue.**

### L2 (after G1)
```
STEP L2: assessment hardening, part 1. Strict JSON schema and validation of LLM output, one retry on invalid output, automatic fallback to the question bank filtered by the job's skills when the LLM is unavailable, a published flag and invite deadline in hours on assessments. Migration last (single head). Mock the LLM in tests. Existing assessment endpoints must keep working.
```

### L3
```
STEP L3: assessment hardening, part 2. Per-candidate shuffling of question and option order, a server-enforced timer with auto-submit, one attempt per candidate, answer keys never in candidate responses (add a test that scans candidate responses for answer fields). Add contract functions get_published_assessment_for_job (C3) and attempt_passed (C4) with the exact signatures in the playbook. Only an application in status assessment_pending may start the test: call pipeline_service.require_application_status (C7) from develop's stub. After grading, call pipeline_service.on_assessment_evaluated (C5). Tests. Then MERGE.
```
**After it merges: tell the team C3, C4 are on develop.**

### L4
```
STEP L4: sandbox hardening. One container per submission: no network, read-only filesystem, tmpfs scratch, memory, CPU and process limits, hard timeout, output size cap, no host mounts, container destroyed afterwards. Result states: passed, failed, error, timeout, sandbox_unavailable. If the sandbox is unavailable, coding questions are marked not evaluated and excluded from the score; they are never treated as wrong. Tests (Docker mocked in CI): infinite loop stops within the timeout, network access fails, oversized output is truncated. Document the design in docs/PHASE8_TECHNICAL_ASSESSMENTS.md. Judge0 is GPL-3.0: study its ideas only, copy no code, and note it in the doc.
```

### L5
```
STEP L5: official interview, part 1. POST /interviews/official/start for an application in status interview_pending (gate through C7). The interviewer prompt is grounded in the job description, the candidate's resume skills and the weak areas from the test result. One question at a time with adaptive follow-ups, time-boxed, resumable after a disconnect. Creates InterviewSession with application_id set. Mock the LLM. Tests.
```

### L6
```
STEP L6: official interview, part 2. Rubric scoring per criterion (correctness, relevance, clarity, reasoning) in a fixed order with a written justification for each, deterministic fallback when the LLM fails, finalize produces a transcript and report and calls pipeline_service.on_interview_evaluated (C6). A model or system failure must never fail the candidate: leave status unchanged and flag it. Tests including failure paths. Then MERGE.
```
**After it merges: tell the team L6 is done (feeds G3).**

### L7
```
STEP L7: practice mode stays separate. Keep practice interviews working with no application_id. Add a test proving a practice interview never changes an application and never calls the pipeline. Add scoring-consistency tests: same answers scored repeatedly with a mocked model give a stable aggregate, and answer order does not change the deterministic part.
```

### L8
```
STEP L8: frontend. AssessmentRunnerPage (timer, auto-submit, autosave), CandidateAssessmentsPage (invitations and results), OfficialInterviewPage (chat UI with timer), MockInterviewListPage and MockInterviewRunnerPage for practice; recruiter AssessmentManagementPage (generate with job, counts, difficulty, duration, pass mark; preview, edit, publish), AssessmentDetailPage, InterviewResultsPage (transcript, rubric, justifications). Types in types/assessment.ts and types/interview.ts. Use only my lane's route and nav files. `npm run build` and `npm run lint` clean. Then MERGE.
```

### L9 (after G3)
```
STEP L9: support integration. Run the full backend suite against develop, fix failures in my lane, and for failures in another lane tell me the exact test and call. Confirm contracts C3, C4, C5, C6, C7 behave as the pipeline expects, including the not-progressed and override paths.
```

---

## 5. If something goes wrong

- **Agent edited a file outside its lane:** `git checkout origin/develop -- <that file>`, then tell the owner.
- **Two heads in Alembic:** do not merge. Re-point your migration's `down_revision` to the head on `develop`, rerun `alembic heads`.
- **Check fails after merge:** the last person to merge fixes it before anyone else merges.
- **Agent wants to rename or delete something existing:** answer no. Contracts and existing names stay; add new ones instead.
- **Unsure which prompt is next:** it is the next number in your list; do not skip ahead past a gate.
