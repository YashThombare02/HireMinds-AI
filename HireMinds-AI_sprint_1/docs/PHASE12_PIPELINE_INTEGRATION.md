# Phase 12: Hiring pipeline integration

This is the Y9 integration document. The end-to-end scenario of TEAM_PLAYBOOK Section 8 is
executed by `backend/tests/test_end_to_end_scenario.py` over real HTTP routes and real auth
(in-memory SQLite; only the LLM and the MiniLM model are replaced). Contract call shapes are
pinned in `backend/tests/test_round9_contracts.py`.

## What the scenario test proves

| Test | Path |
|---|---|
| `test_full_happy_path_to_accept` | register, post job (pass marks default 60), publish test, upload resume (suggestions, Jobs for you), apply (recruiter notified), auto shortlist and test invite, interview refused before the test is passed, pass test, interview invite, official interview, `recommended`, recruiter notified, report readable, accept, timeline in order |
| `test_not_progressed_with_reasons_then_override` | weak resume stops at `not_progressed` with a reason, cannot start the test, override needs a reason, audit trail shows the recruiter move |
| `test_failing_the_test_stops_the_candidate_with_a_reason` | wrong answers give `not_progressed`, never an automatic `rejected` |
| `test_practice_interview_changes_nothing_in_the_pipeline` | a practice interview creates no application event and no notification |
| `test_official_interview_and_test_are_closed_to_other_candidates` | another candidate gets 404 |

## Integration fix made in this step

`report_service.build_mock_interview_section` picked the newest interview for a job and candidate
regardless of kind, so a finished official interview would be shown as a "mock interview" in the
candidate report. It now only considers practice sessions (`application_id IS NULL`).

## Not covered here (needs MySQL or the browser)

Tests that need a live MySQL server fail locally with connection errors (18 failed and 13 errors,
unchanged since before Round 1). The frontend was verified with `tsc` and `vite build`, not by a
browser run through the full flow.

## Running it

`docker-compose.yml` at the sprint root starts MySQL and the API; run the frontend with `npm run dev`.
It has not been executed on the build machine (no Docker daemon was used for this step).

## Submission diagrams

### 1. Use case

```mermaid
flowchart LR
    C([Candidate]) --- UC1[Register and log in]
    C --- UC2[Upload resume, see ATS score and suggestions]
    C --- UC3[Browse Jobs for you]
    C --- UC4[Apply to a job]
    C --- UC5[Take the assessment]
    C --- UC6[Take the official interview]
    C --- UC7[Practice interview]
    C --- UC8[Track application stages]
    R([Recruiter]) --- UC9[Post job and set pass marks]
    R --- UC10[Generate and publish assessment]
    R --- UC11[Filter applicants by skills]
    R --- UC12[Read interview report and rubric]
    R --- UC13[Override, accept or reject]
    R --- UC14[Receive notifications]
    S([System]) --- UC15[Auto screen and shortlist]
    S --- UC16[Send invitations]
    S --- UC17[Audit every transition]
```

### 2. Workflow (application stages)

```mermaid
stateDiagram-v2
    [*] --> applied
    applied --> shortlisted: score at or above shortlist mark
    applied --> not_progressed: below mark, reasons recorded
    shortlisted --> assessment_pending: published test exists
    shortlisted --> interview_pending: no published test
    assessment_pending --> interview_pending: test passed
    assessment_pending --> not_progressed: test failed
    interview_pending --> recommended: interview passed
    interview_pending --> not_progressed: interview failed
    not_progressed --> interview_pending: recruiter override with reason
    recommended --> accepted: recruiter
    recommended --> rejected: recruiter
```

System faults leave the status unchanged and set `pipeline_flag` for the recruiter.

### 3. Activity (candidate journey)

```mermaid
flowchart TD
    A[Register] --> B[Upload resume]
    B --> C[ATS score and suggestions]
    C --> D[Apply]
    D --> E{Screening score above mark?}
    E -- no --> N[Not progressed, reasons shown, recruiter told]
    E -- yes --> F[Test invitation]
    F --> G{Passed test?}
    G -- no --> N
    G -- yes --> H[Interview invitation]
    H --> I{Passed interview?}
    I -- no --> N
    I -- yes --> J[Recommended, recruiter notified]
    J --> K{Recruiter decision}
    K --> L[Accepted or rejected]
    N --> O{Recruiter override?}
    O -- yes --> H
```

### 4. Architecture

```mermaid
flowchart LR
    subgraph Browser
      FE[React 19 + Vite + Tailwind]
    end
    subgraph API[FastAPI backend]
      EP[Endpoints: auth, resumes, jobs, assessments, interviews, notifications, reports]
      PS[pipeline_service]
      ATS[ats_service + skill_matcher + extractors]
      AS[assessment_service + coding_sandbox]
      OI[official_interview_service + interview_service]
      NS[notification_service]
      RS[report_service]
    end
    DB[(MySQL 8)]
    LLM[[LLM provider]]
    SBX[[Docker sandbox]]
    SMTP[[SMTP]]
    FE -->|JWT over HTTPS| EP
    EP --> PS
    PS --> ATS
    PS --> AS
    PS --> OI
    PS --> NS
    EP --> RS
    AS --> LLM
    OI --> LLM
    AS --> SBX
    NS --> SMTP
    EP --> DB
    PS --> DB
```
