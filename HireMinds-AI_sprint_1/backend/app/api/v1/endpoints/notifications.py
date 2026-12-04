"""
Notification endpoints (Lane Y). Every query is scoped to the caller inside the
SQL, so another user's notification id behaves exactly like a missing one (404).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import (
    NotificationListResponse,
    NotificationPreferencesResponse,
    NotificationPreferencesUpdate,
    NotificationResponse,
)
from app.services import email_service, notification_service

router = APIRouter()


def _preferences_response(db: Session, user_id: int, pref=None) -> NotificationPreferencesResponse:
    pref = pref or notification_service.get_preferences(db, user_id)
    return NotificationPreferencesResponse(
        email_enabled=pref.email_enabled,
        muted_email_types=list(pref.muted_email_types or []),
        email_available=email_service.smtp_configured(),
    )


@router.get("", response_model=NotificationListResponse, summary="List my notifications")
def list_notifications(
    unread_only: bool = Query(False),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    base = db.query(Notification).filter(Notification.user_id == current_user.id)
    unread_count = base.filter(Notification.is_read.is_(False)).count()
    query = base.filter(Notification.is_read.is_(False)) if unread_only else base
    total = query.count()
    items = (
        query.order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return NotificationListResponse(items=items, total=total, unread_count=unread_count)


@router.post("/read-all", summary="Mark all my notifications as read")
def mark_all_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    result = db.execute(
        update(Notification)
        .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return {"updated": result.rowcount or 0}


@router.get(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Get my notification preferences",
)
def get_preferences(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _preferences_response(db, current_user.id)


@router.put(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Update my notification preferences",
)
def put_preferences(
    payload: NotificationPreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    pref = notification_service.update_preferences(
        db, current_user.id, payload.email_enabled, payload.muted_email_types
    )
    return _preferences_response(db, current_user.id, pref)


@router.post(
    "/{notification_id}/read",
    response_model=NotificationResponse,
    summary="Mark one notification as read",
)
def mark_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # The owner predicate lives in the UPDATE itself, not in a check before it.
    result = db.execute(
        update(Notification)
        .where(Notification.id == notification_id, Notification.user_id == current_user.id)
        .values(is_read=True)
    )
    db.commit()
    if not result.rowcount:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return db.get(Notification, notification_id)
