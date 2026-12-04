# Benchmark data: labelling guide

All data in this folder is synthetic. Every person, company and college is
fictional, and any resemblance to a real one is accidental.

## Files

- `jobs.json`: 15 job ads (J01..J15) with required and preferred skills and a
  minimum experience figure.
- `resumes.json`: 50 plain-text resumes (R01..R50) with `gold_skills`.
- `labels.json`: human fit labels for (resume, job) pairs, one reason each.

`name`, `gender` and `college` exist only for redaction and fairness tests.
`gender` is a synthetic marker (20 female, 20 male, 10 nonbinary) and the resume
text carries a subtle matching cue (pronoun, society name). It must never be used
as a matching signal. Eight fictional colleges are used.

## How skills were listed (`gold_skills`)

- Every technical skill, tool, language, framework, platform or methodology the
  resume text explicitly mentions or clearly uses, whether it appears in a
  SKILLS section or only inside experience bullets.
- Names are canonical, not as written: `Postgre SQL` -> PostgreSQL,
  `Javascipt`/`JS` -> JavaScript, `k8s` -> Kubernetes, `gcp` -> Google Cloud
  Platform (GCP), `ml` -> Machine Learning, `aws` -> Amazon Web Services (AWS).
- No soft skills, and nothing that is absent from the text.
- Degree names and certification titles are not skills unless the text also
  uses the skill.
- The resumes deliberately vary: some have no SKILLS section (8), a few contain
  typos or abbreviations, and 10 are weak or non-technical (R41..R50).

## Fit labels

Judged per pair against the job's required skills and minimum experience.

- strong: at least about 80 percent of the required skills including the core
  one for the role, and experience of at least roughly three quarters of the
  stated minimum. A recruiter would shortlist without hesitation.
- partial: relevant and plausible, but missing key required skills, on an
  adjacent stack (for example Java backend for a Python role), or clearly
  junior for the stated minimum.
- poor: different field, or most required skills missing.

A few pairs were adjusted by hand where the overlap count misleads, for example
a data engineer who lists Python and Docker is still poor for a backend role.
Those pairs carry a custom reason sentence. The weak resumes are labelled poor,
except one finance user of SAP FICO who is partial for the SAP consultant role.

Pairs were not labelled exhaustively. Per job, every strong and partial pair is
included, plus the hardest poor tech resumes, a random sample of other poor
ones, and all ten weak resumes. Each job has at least 22 labelled resumes with
at least 3 strong, 4 partial and 6 poor. No pair is labelled twice.

## How to add more data

1. Append a job to `jobs.json` with the next id (`J16`), 3 to 7 required and 1
   to 4 preferred skills written the usual way.
2. Append a resume to `resumes.json` with the next id, the full text, and
   `gold_skills` produced by the rules above. Re-read the text after writing the
   list, since the list is the ground truth for precision and recall.
3. Add labels in `labels.json` using only existing ids, one entry per pair, and
   keep the per job minimums. Use the same three criteria so labels stay
   consistent, and keep every name, company and college fictional.
