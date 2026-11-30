from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models import utcnow


class ExamClass(Base):
    __tablename__ = "exam_classes"
    __table_args__ = (
        CheckConstraint("year > 0"),
        CheckConstraint("term IN (1, 2)"),
        UniqueConstraint("program_id", "year", "term", "name", "academic_year_start",
                         name="exam_classes_academic_year_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id", ondelete="CASCADE"))
    year: Mapped[int]
    term: Mapped[int]
    name: Mapped[str] = mapped_column(String(200))
    academic_year_start: Mapped[int | None]
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)


class ExamPack(Base):
    __tablename__ = "exam_packs"
    __table_args__ = (UniqueConstraint("class_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("exam_classes.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(200))
    sort_order: Mapped[int] = mapped_column(default=0)
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExamQuestion(Base):
    __tablename__ = "exam_questions"
    __table_args__ = (
        CheckConstraint("difficulty IN ('easy', 'medium', 'hard')"),
        CheckConstraint("kind IN ('multiple_choice', 'multi_select', 'true_false', 'short_answer')",
                        name="exam_questions_kind_values"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pack_id: Mapped[int] = mapped_column(ForeignKey("exam_packs.id", ondelete="CASCADE"))
    prompt: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20))
    difficulty: Mapped[str] = mapped_column(String(10))
    choices_json: Mapped[str] = mapped_column(Text)
    correct_index: Mapped[int]
    answers_json: Mapped[str | None] = mapped_column(Text)
    diagram_svg: Mapped[str | None] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int] = mapped_column(default=0)


class ExamPass(Base):
    __tablename__ = "exam_passes"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("exam_questions.id", ondelete="CASCADE"), primary_key=True)
    passed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ExamStudyDay(Base):
    __tablename__ = "exam_study_days"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)


class ExamStreak(Base):
    __tablename__ = "exam_streaks"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    count: Mapped[int] = mapped_column(default=0)
    last_pass_day: Mapped[date | None] = mapped_column(Date)


class ExamGenerationLog(Base):
    __tablename__ = "exam_generation_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    model: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30))
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    reasoning_tokens: Mapped[int | None]
    total_tokens: Mapped[int | None]
