"""
Submit assessment attempts whose time has run out (Lane L).

A candidate who starts a timed assessment and then closes the browser would leave
their application waiting forever. Attempts are also finished lazily whenever
someone opens them, but run this on a schedule (for example every minute) so the
hiring pipeline moves on without anyone looking:

    .\\venv\\Scripts\\python.exe scripts\\auto_submit_expired.py

Only the answers the candidate had autosaved are submitted. Safe to run as often
as you like: attempts that are not expired are left alone.
"""
import sys
from pathlib import Path

# Make `app` importable when run as a plain script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.database import SessionLocal  # noqa: E402
from app.services import assessment_service  # noqa: E402


def main() -> int:
    db = SessionLocal()
    try:
        count = assessment_service.auto_submit_expired_attempts(db)
    finally:
        db.close()
    print(f"Auto-submitted {count} expired attempt(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
