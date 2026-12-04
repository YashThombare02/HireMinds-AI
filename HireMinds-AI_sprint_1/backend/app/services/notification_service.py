"""
Notification service (Lane Y): contract C1 from TEAM_PLAYBOOK.md Section 3.

An in-app row is always written. Email is only attempted when the caller asks
for it, SMTP is configured and the recipient has not turned it off. Delivery
runs after the response (FastAPI BackgroundTask, or a daemon thread when there
is no request context) so a slow mail server never blocks a request.

The ``notify`` signature is frozen: it may gain new optional arguments but must
never change or lose existing ones.
"""
import logging
import threading
from typing import List, Optional

from fastapi import BackgroundTasks
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models.notification import Notification, NotificationPreference
from app.models.user import User
from app.services import email_service

logger = logging.getLogger(__name__)


def get_preferences(db: Session, user_id: int) -> NotificationPreference:
    """Stored preferences, or unsaved defaults when the user never set any."""
    pref = db.get(NotificationPreference, user_id)
    if pref is None:
        pref = NotificationPreference(user_id=user_id, email_enabled=True, muted_email_types=[])
    return pref


def update_preferences(
    db: Session, user_id: int, email_enabled: bool, muted_email_types: List[str]
) -> NotificationPreference:
    pref = db.get(NotificationPreference, user_id)
    if pref is None:
        pref = NotificationPreference(user_id=user_id)
        db.add(pref)
    pref.email_enabled = email_enabled
    # De-duplicate but keep the user's order.
    pref.muted_email_types = list(dict.fromkeys(muted_email_types))
    db.commit()
    db.refresh(pref)
    return pref


# Security mail the user cannot opt out of: a muted "password_reset" would lock them out.
ALWAYS_EMAIL_TYPES = frozenset({"password_reset"})


def _wants_email(db: Session, user_id: int, type_: str) -> bool:
    if type_ in ALWAYS_EMAIL_TYPES:
        return True
    pref = get_preferences(db, user_id)
    return pref.email_enabled and type_ not in (pref.muted_email_types or [])


def _deliver_email(session_factory: sessionmaker, notification_id: int) -> None:
    """Send the email for a stored notification and record the outcome."""
    try:
        with session_factory() as db:
            notification = db.get(Notification, notification_id)
            if notification is None:
                return
            user = db.get(User, notification.user_id)
            if user is None:
                return
            body = notification.message
            if notification.link:
                body += f"\n\n{settings.FRONTEND_BASE_URL.rstrip('/')}{notification.link}"
            if email_service.send_email(user.email, notification.title, body):
                db.execute(
                    update(Notification)
                    .where(Notification.id == notification_id)
                    .values(email_sent=True)
                )
                db.commit()
    except Exception as exc:  # noqa: BLE001 - delivery is best effort
        logger.warning("Notification email task failed: %s", type(exc).__name__)


def notify(
    db: Session,
    user_id: int,
    type: str,  # noqa: A002 - name is part of the agreed contract
    title: str,
    message: str,
    link: Optional[str] = None,
    application_id: Optional[int] = None,
    email: bool = False,
    background_tasks: Optional[BackgroundTasks] = None,
    commit: bool = True,
) -> Notification:
    """
    Notify ``user_id`` and return the stored ``Notification`` row.

    ``commit=False`` flushes only, for callers (the pipeline) that own a larger
    transaction and must not have a notification committed ahead of a status
    change. Email is then not queued here: call ``send_pending_email`` after
    the caller's own commit.
    """
    notification = Notification(
        user_id=user_id,
        type=type,
        title=title[:200],
        message=message,
        link=link,
        application_id=application_id,
    )
    db.add(notification)
    if commit:
        db.commit()
        db.refresh(notification)
    else:
        db.flush()

    if email and commit:
        send_pending_email(db, notification, background_tasks)
    return notification


def send_pending_email(
    db: Session,
    notification: Notification,
    background_tasks: Optional[BackgroundTasks] = None,
) -> bool:
    """
    Queue email for an already committed notification, honouring SMTP config and
    the recipient's preferences. Returns whether delivery was queued.
    """
    if not email_service.smtp_configured():
        return False
    if not _wants_email(db, notification.user_id, notification.type):
        return False
    # A fresh session in the task: the request session is closed by then.
    session_factory = sessionmaker(bind=db.get_bind())
    if background_tasks is not None:
        background_tasks.add_task(_deliver_email, session_factory, notification.id)
    else:
        threading.Thread(
            target=_deliver_email, args=(session_factory, notification.id), daemon=True
        ).start()
    return True
