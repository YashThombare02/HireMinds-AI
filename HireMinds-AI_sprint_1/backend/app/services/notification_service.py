"""
Notification service (Lane Y).

STUB: contract C1 from TEAM_PLAYBOOK.md Section 3. The real implementation
(in-app rows, optional email through a BackgroundTask) lands in step Y3, once
the Notification model and its migration are on develop. Until then ``notify``
is a safe no-op so other lanes can call it without breaking anything.

The signature is frozen: it may gain new optional arguments but must never
change or lose existing ones.
"""
from typing import Any, Optional

from sqlalchemy.orm import Session


def notify(
    db: Session,
    user_id: int,
    type: str,  # noqa: A002 - name is part of the agreed contract
    title: str,
    message: str,
    link: Optional[str] = None,
    application_id: Optional[int] = None,
    email: bool = False,
) -> Optional[Any]:
    """
    Notify ``user_id``. Stub: records nothing and returns ``None``.

    The real version returns the stored ``Notification`` row.
    """
    return None
