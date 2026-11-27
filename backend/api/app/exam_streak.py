from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.exam_models import ExamClass, ExamPack, ExamPass, ExamQuestion, ExamStreak
from app.models import User


def current_streak(db: Session, user: User, streak: ExamStreak | None, today: date) -> int:
    if streak is None or streak.last_pass_day is None:
        return 0
    if streak.last_pass_day >= today - timedelta(days=1):
        return streak.count
    earliest = db.scalar(
        select(func.min(ExamPack.published_at))
        .join(ExamClass, ExamClass.id == ExamPack.class_id)
        .join(ExamQuestion, ExamQuestion.pack_id == ExamPack.id)
        .outerjoin(ExamPass, (ExamPass.question_id == ExamQuestion.id) & (ExamPass.user_id == user.id))
        .where(ExamClass.program_id == user.program_id, ExamPack.published.is_(True),
               ExamPass.question_id.is_(None))
    )
    if earliest is not None:
        if earliest.tzinfo is None:
            earliest = earliest.replace(tzinfo=timezone.utc)
        if earliest.astimezone(timezone.utc).date() < today:
            return 0
    return streak.count


def expire_user_streak(db: Session, user: User, today: date) -> int:
    streak = db.scalar(select(ExamStreak).where(ExamStreak.user_id == user.id).with_for_update())
    count = current_streak(db, user, streak, today)
    if streak is not None and count == 0 and streak.count:
        streak.count = 0
        streak.last_pass_day = None
    return count


def expire_program_streaks(db: Session, program_id: int) -> None:
    today = datetime.now(timezone.utc).date()
    users = db.scalars(
        select(User).join(ExamStreak, ExamStreak.user_id == User.id)
        .where(User.program_id == program_id).order_by(User.id)
    ).all()
    for user in users:
        expire_user_streak(db, user, today)
