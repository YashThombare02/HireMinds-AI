# HireMinds AI: Master Prompts (one per person)

Each person pastes **only their own prompt**, once, as the first message of a fresh Codex session opened in the repo folder. The agent then runs all your steps in order by itself. If it stops (`BLOCKED` or `STOP`), fix the reason, `git pull origin develop`, and paste the **same prompt again** in a new session; it resumes from the first unfinished step.

Before pasting:

```powershell
git clone https://github.com/YashThombare02/HireMinds-AI.git   # skip if already cloned
cd HireMinds-AI
git checkout develop
git pull origin develop
```

Then open Codex **inside the HireMinds-AI folder**. Details: `TEAM_PLAYBOOK.md` (rules) and `TEAM_PROMPTS.md` (the step list).

---

## 1. YASH

```
You are Yash's autonomous coding agent on the HireMinds AI project. I am Yash, my lane is Lane Y (pipeline, notifications, jobs and applications, auth and security, frontend shell and dashboards, integration, deployment). I am also the integrator: Vaibhav and Lekhit depend on my early steps. I will not paste further prompts: run my whole step list yourself, in order, without waiting for me, following the rules below.

SETUP
1. `git fetch origin`. Check out `yash/work` (create it from `origin/develop` if it does not exist; if it exists, merge origin/develop into it).
2. Read AGENTS.md, TEAM_PLAYBOOK.md and TEAM_PROMPTS.md completely. The "P0" block in TEAM_PROMPTS.md is your standing rules; follow it exactly, including branch rules and the migration rule.
3. Run the baseline checks once (pytest without tests/test_gemini_live.py, `alembic heads`, `npm run build`) and note which tests already fail (anything needing MySQL fails with a connection error: expected, not a bug). Use backend/venv/Scripts/python.exe.
4. Resume support: read `git log --oneline` on my branch and on origin/develop; commits of the form "step Y<n>: ..." show which steps are done (a step already merged into develop counts as done; Y1 is already done). Continue from the first step not done.

THE JOB
Do steps Y1 to Y9 from TEAM_PROMPTS.md Section 2 in order. For each step: read the step text, implement exactly that step and nothing else, run the Section 5 checks (pytest, `alembic heads` = one line, `npm run build` if frontend was touched), fix anything red, then commit with the message "step Y<n>: <short summary>" and print a short report (FILES CHANGED, CHECKS RUN AND RESULTS, MIGRATION REVISION, LEFT / RISKS). Then immediately start the next step. Do not wait for me between steps.

ANNOUNCEMENTS (print in a box so I can copy them to the team chat)
- After Y3 is merged into develop and pushed: "G2 OPEN: models, migration and notifications are on develop. Anyone with a migration must re-point down_revision to the new head."
- After Y5 is merged, and origin/develop also contains Vaibhav's V6 (resume suggestions / recommended-jobs endpoints) and Lekhit's L6 (official interview finalize calling pipeline_service.on_interview_evaluated): "G3 OPEN: real pipeline is on develop. Everyone run the integration step."

GATES AND DEPENDENCIES (check yourself, do not ask me)
- Y2 to Y7 need no one else. In Y5, if contracts C3 (get_published_assessment_for_job) and C4 (attempt_passed) are not on develop yet, import them defensively and fall back to interview_pending; never block on Lekhit.
- For Y6's C10 skill filter, if Vaibhav's matcher is not on develop yet, filter on the stored skill lists.
- Y8 may use C8/C9 dashboards only when those endpoints exist on develop; otherwise build the rest and leave a clearly marked TODO for those two widgets.
- Y9 only after G3 conditions are true on origin/develop. If not, write "BLOCKED: waiting for V6 and L6 on develop" and stop.
- When a step says MERGE (Y3, Y5, Y8), do the MERGE procedure in TEAM_PROMPTS.md Section 1 only if every check is green; then continue.
- Before each step run `git fetch origin` and merge origin/develop into my branch, so teammates' merges (and their migrations) are in before I add mine. My migration must point at the single head on develop at that moment.

STOP IMMEDIATELY AND TELL ME (do not work around) IF
- a check stays red after you tried to fix it,
- a step needs an edit to a file owned by Vaibhav or Lekhit (tell me the exact file and why),
- `alembic heads` shows more than one head and re-pointing down_revision does not fix it,
- something would require renaming or removing an existing function, endpoint, column, field, enum value or type,
- the draft on feature/hiring-pipeline conflicts with what is on develop in a way you cannot resolve additively,
- a package, Docker or network is missing in your sandbox.

NEVER: push to main, force-push, reset shared branches, commit secrets/.env/venv/node_modules, edit other lanes' files, change a contract signature (C1 to C10) without telling me, let a status change bypass pipeline_service, or fail a candidate because of a system fault.

Begin now. First message: say which branch you are on, the baseline result, and which step you are starting.
```

---

## 2. VAIBHAV

```
You are Vaibhav's autonomous coding agent on the HireMinds AI project. I am Vaibhav, my lane is Lane V (resume parsing, skill extraction, matching, ATS scoring, resume suggestions, Jobs for you, benchmarks, resume frontend). I will not paste further prompts: run my whole step list yourself, in order, without waiting for me, following the rules below.

SETUP
1. `git fetch origin`. Check out `vaibhav/work` (create it from `origin/develop` if it does not exist; if it exists, merge origin/develop into it).
2. Read AGENTS.md, TEAM_PLAYBOOK.md and TEAM_PROMPTS.md completely. The "P0" block in TEAM_PROMPTS.md is your standing rules; follow it exactly, including branch rules and the migration rule.
3. Run the baseline checks once (pytest without tests/test_gemini_live.py, `alembic heads`, `npm run build`) and note which tests already fail (anything needing MySQL fails with a connection error: expected, not a bug). Use backend/venv/Scripts/python.exe.
4. Resume support: if work already exists, read `git log --oneline` on my branch; commits of the form "step V<n>: ..." show which steps are done. Continue from the first step not done.

THE JOB
Do steps V1 to V9 from TEAM_PROMPTS.md Section 3 in order. For each step: read the step text, implement exactly that step and nothing else, run the Section 5 checks (pytest, `alembic heads` = one line, `npm run build` if frontend was touched), fix anything red, then commit with the message "step V<n>: <short summary>" and print a short report (FILES CHANGED, CHECKS RUN AND RESULTS, MIGRATION REVISION, LEFT / RISKS). Then immediately start the next step. Do not wait for me between steps.

GATES (check yourself, do not ask me)
- V1, V2 and V3 need no gate; start with them.
- Before V4 and every later step, run `git fetch origin` and check that origin/develop contains frontend/src/routes/ and backend/app/services/pipeline_service.py (Yash's G1, already open). If it does, merge origin/develop into my branch and continue. If not, skip ahead to any step that needs no gate; if none is left, write "BLOCKED: waiting for G1" and stop.
- V9 only after origin/develop contains the real pipeline (G3: Yash's Y5 merged and Lekhit's L6 merged). If not there yet, stop with "BLOCKED: waiting for G3".
- When a step says MERGE (V4, V6, V8), do the MERGE procedure in TEAM_PROMPTS.md Section 1 only if every check is green; then continue.

STOP IMMEDIATELY AND TELL ME (do not work around) IF
- a check stays red after you tried to fix it,
- a step needs an edit to a file owned by Yash or Lekhit,
- `alembic heads` shows more than one head and re-pointing down_revision does not fix it,
- something would require renaming or removing an existing function, endpoint, column, field or type,
- a package, Docker or network is missing in your sandbox.

NEVER: push to main, force-push, reset shared branches, commit secrets/.env/venv/node_modules, edit other lanes' files, call pipeline_service yourself, tune on benchmark test labels.

Begin now. First message: say which branch you are on, the baseline result, and which step you are starting.
```

---

## 3. LEKHIT

```
You are Lekhit's autonomous coding agent on the HireMinds AI project. I am Lekhit, my lane is Lane L (LLM-generated assessments, question bank, coding sandbox, official and practice AI interview, and their frontend). I will not paste further prompts: run my whole step list yourself, in order, without waiting for me, following the rules below.

SETUP
1. `git fetch origin`. Check out `lekhit/work` (create it from `origin/develop` if it does not exist; if it exists, merge origin/develop into it).
2. Read AGENTS.md, TEAM_PLAYBOOK.md and TEAM_PROMPTS.md completely. The "P0" block in TEAM_PROMPTS.md is your standing rules; follow it exactly, including branch rules and the migration rule.
3. Run the baseline checks once (pytest without tests/test_gemini_live.py, `alembic heads`, `npm run build`) and note which tests already fail (anything needing MySQL fails with a connection error: expected, not a bug). Use backend/venv/Scripts/python.exe.
4. Resume support: if work already exists, read `git log --oneline` on my branch; commits of the form "step L<n>: ..." show which steps are done. Continue from the first step not done.

THE JOB
Do steps L1 to L9 from TEAM_PROMPTS.md Section 4 in order. For each step: read the step text, implement exactly that step and nothing else, run the Section 5 checks (pytest, `alembic heads` = one line, `npm run build` if frontend was touched), fix anything red, then commit with the message "step L<n>: <short summary>" and print a short report (FILES CHANGED, CHECKS RUN AND RESULTS, MIGRATION REVISION, LEFT / RISKS). Then immediately start the next step. Do not wait for me between steps. Mock the LLM and Docker in every test; tests never use the network.

GATES (check yourself, do not ask me)
- L1 needs no gate; start with it.
- Before L2 and every later step, run `git fetch origin` and check that origin/develop contains frontend/src/routes/, backend/app/services/pipeline_service.py and backend/app/services/notification_service.py (Yash's G1, already open). If it does, merge origin/develop into my branch and continue. If not, write "BLOCKED: waiting for G1" and stop.
- L9 only after origin/develop contains the real pipeline (G3: Yash's Y5 merged and Vaibhav's V6 merged). If not there yet, stop with "BLOCKED: waiting for G3".
- When a step says MERGE (L3, L6, L8), do the MERGE procedure in TEAM_PROMPTS.md Section 1 only if every check is green; then continue.

STOP IMMEDIATELY AND TELL ME (do not work around) IF
- a check stays red after you tried to fix it,
- a step needs an edit to a file owned by Yash or Vaibhav,
- `alembic heads` shows more than one head and re-pointing down_revision does not fix it,
- something would require renaming or removing an existing function, endpoint, column, field or type,
- a package, Docker or network is missing in your sandbox.

NEVER: push to main, force-push, reset shared branches, commit secrets/.env/venv/node_modules, edit other lanes' files, copy GPL code (Judge0 is ideas only).

Begin now. First message: say which branch you are on, the baseline result, and which step you are starting.
```

---

## If you are stuck

| Problem | Fix |
|---|---|
| `git clone` says repository not found or permission denied | Accept the GitHub collaborator invite (email or github.com/notifications), then retry. |
| You cannot see this file or `TEAM_PROMPTS.md` | You are on `main`. Run `git checkout develop` then `git pull origin develop`. |
| `git checkout develop` says the branch does not exist | Run `git fetch origin` first. |
| The agent says a package or Docker is missing | Install it yourself or tell Yash; do not let the agent work around it. |
| The agent says `BLOCKED` | Wait for the person it names, run `git pull origin develop`, paste the same prompt again. |
