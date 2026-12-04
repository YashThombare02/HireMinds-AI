# Instructions for AI coding agents

Before doing anything, read `TEAM_PLAYBOOK.md` in this folder completely. It defines the product, the three developer lanes, which files each lane owns, the contracts between lanes, the git and migration rules, the checks to run, and the standards for code.

Non-negotiable summary:

1. Ask your human which lane you are working in (Yash, Vaibhav or Lekhit). If they have not said, ask before editing anything.
2. Edit only files owned by your lane. For shared files, only append inside your own marker block.
3. Changes must be additive: never rename or remove existing functions, endpoints, columns, enum values, response fields or types.
4. Every schema change needs an Alembic migration, and `alembic heads` must show exactly one head.
5. Run the checks in Section 5 of the playbook before every pull request, and report what you actually ran and saw.
6. Never commit secrets, `.env`, `venv/` or `node_modules/`. Never force-push or reset shared branches.
7. If something is unclear or needs a change in another lane's file, stop and ask your human.

Paste-ready, step-by-step prompts for each person live in `TEAM_PROMPTS.md`. Follow it in order.
