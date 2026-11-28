import json
import os
import secrets
from threading import Lock
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.academic import academic_year_start
from app.audience import moderator_scope
from app.db import get_db
from app.deps import get_current_user, require_news_manager
from app.exam_generation import extract_material, generate_questions
from app.exam_models import ExamClass, ExamGenerationLog, ExamPack, ExamPass, ExamQuestion, ExamStreak, ExamStudyDay
from app.exam_schemas import ExamAnswerIn, ExamClassAcademicYear, ExamClassIn, ExamClassSchedule, ExamGenerateIn, ExamPackIn, ExamQuestionIn, ExamQuestionReview
from app.exam_streak import current_streak, expire_program_streaks, expire_user_streak
from app.models import Institution, Program, User

router = APIRouter(prefix="/exams", tags=["exams"])
generation_lock = Lock()


def can_manage(user: User, program: Program | None) -> bool:
    if program is None:
        return False
    if user.role == "admin":
        return True
    if user.role != "moderator":
        return False
    scope = moderator_scope(user)
    return (
        program.institution.slug in scope["institutions"]
        and program.slug in scope["programs"]
        and (not scope["years"] or set(range(1, program.duration_years + 1)).issubset(scope["years"]))
    )


def managed_class(db: Session, user: User, class_id: int) -> ExamClass:
    item = db.get(ExamClass, class_id)
    if item is None or not can_manage(user, db.get(Program, item.program_id)):
        raise HTTPException(404, "Class not found")
    return item


def visible_pack(db: Session, user: User, pack_id: int, manage: bool = False, lock: bool = False) -> ExamPack:
    if lock:
        pack = db.scalar(select(ExamPack).where(ExamPack.id == pack_id).with_for_update().execution_options(populate_existing=True))
    else:
        pack = db.get(ExamPack, pack_id)
    if pack is None:
        raise HTTPException(404, "Pack not found")
    cls = db.get(ExamClass, pack.class_id)
    if cls is None:
        raise HTTPException(404, "Pack not found")
    program = db.get(Program, cls.program_id)
    if manage:
        if not can_manage(user, program):
            raise HTTPException(404, "Pack not found")
    elif program is None or program.id != user.program_id or not pack.published:
        raise HTTPException(404, "Pack not found")
    return pack


def question_data(question: ExamQuestion, review: bool = False) -> dict:
    result = {
        "id": question.id,
        "prompt": question.prompt,
        "kind": question.kind,
        "difficulty": question.difficulty,
        "choices": json.loads(question.choices_json),
    }
    if review:
        result.update(correct_index=question.correct_index, explanation=question.explanation)
    return result


def pack_data(pack: ExamPack) -> dict:
    return {"id": pack.id, "class_id": pack.class_id, "name": pack.name,
            "sort_order": pack.sort_order, "published": pack.published}


def class_data(cls: ExamClass, today) -> dict:
    academic_year = cls.academic_year_start
    if academic_year is None:
        academic_year = academic_year_start(cls.start_date or today)
    term = 1 if today.month >= 9 else 2
    return {"id": cls.id, "program_id": cls.program_id, "year": cls.year, "term": cls.term,
            "name": cls.name, "start_date": cls.start_date, "end_date": cls.end_date,
            "academic_year_start": academic_year,
            "active": academic_year == academic_year_start(today) and cls.term == term}


def question_snapshot(db: Session, pack_id: int) -> list:
    return db.execute(select(
        ExamQuestion.id, ExamQuestion.prompt, ExamQuestion.kind, ExamQuestion.difficulty,
        ExamQuestion.choices_json, ExamQuestion.correct_index, ExamQuestion.explanation,
        ExamQuestion.sort_order,
    ).where(ExamQuestion.pack_id == pack_id).order_by(ExamQuestion.id)).all()


@router.get("/programs")
def management_programs(user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    programs = db.scalars(select(Program).join(Institution).order_by(Institution.name, Program.name)).all()
    return [{"id": program.id, "institution": program.institution.name, "name": program.name,
             "duration_years": program.duration_years, "selected": program.id == user.program_id,
             "academic_year_supported": True}
            for program in programs if can_manage(user, program)]


@router.get("/classes")
def list_classes(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    classes = db.scalars(
        select(ExamClass).where(ExamClass.program_id == user.program_id)
        .order_by(ExamClass.year, ExamClass.term, ExamClass.name)
    ).all()
    counts = db.execute(
        select(ExamPack.class_id, func.count(ExamQuestion.id), func.count(ExamPass.question_id))
        .join(ExamClass, ExamClass.id == ExamPack.class_id)
        .join(ExamQuestion, ExamQuestion.pack_id == ExamPack.id)
        .outerjoin(ExamPass, (ExamPass.question_id == ExamQuestion.id) & (ExamPass.user_id == user.id))
        .where(ExamClass.program_id == user.program_id, ExamPack.published.is_(True))
        .group_by(ExamPack.class_id)
    ).all()
    progress = {class_id: (total, passed) for class_id, total, passed in counts}
    today = datetime.now(timezone.utc).date()
    result = []
    for cls in classes:
        total, passed = progress.get(cls.id, (0, 0))
        result.append({**class_data(cls, today), "total": total, "passed": passed})
    return sorted(result, key=lambda item: not item["active"])


@router.get("/manage/classes")
def list_managed_classes(user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    classes = db.scalars(select(ExamClass).order_by(ExamClass.year, ExamClass.term, ExamClass.name)).all()
    today = datetime.now(timezone.utc).date()
    result = [class_data(cls, today) for cls in classes if can_manage(user, db.get(Program, cls.program_id))]
    return sorted(result, key=lambda item: not item["active"])


@router.post("/classes", status_code=201)
def create_class(data: ExamClassIn, user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    program = db.get(Program, data.program_id)
    if program is None or not can_manage(user, program):
        raise HTTPException(404, "Program not found")
    if data.year > program.duration_years:
        raise HTTPException(422, "Year exceeds program duration")
    values = data.model_dump()
    academic_year = data.academic_year_start
    if academic_year is None:
        academic_year = academic_year_start(data.start_date or datetime.now(timezone.utc).date())
    values["academic_year_start"] = academic_year
    if data.start_date is None:
        values["start_date"] = date(academic_year, 9, 1) if data.term == 1 else date(academic_year + 1, 1, 1)
        values["end_date"] = date(academic_year, 12, 31) if data.term == 1 else date(academic_year + 1, 8, 31)
    cls = ExamClass(**values)
    db.add(cls)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Class already exists") from error
    db.refresh(cls)
    return class_data(cls, datetime.now(timezone.utc).date())


@router.put("/classes/{class_id}/schedule")
def update_class_schedule(class_id: int, data: ExamClassSchedule,
                          user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    cls = managed_class(db, user, class_id)
    cls.start_date = data.start_date
    cls.end_date = data.end_date
    cls.academic_year_start = academic_year_start(data.start_date)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Class already exists") from error
    return class_data(cls, datetime.now(timezone.utc).date())


@router.put("/classes/{class_id}/academic-year")
def update_class_academic_year(class_id: int, data: ExamClassAcademicYear,
                               user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    cls = managed_class(db, user, class_id)
    cls.academic_year_start = data.academic_year_start
    cls.start_date = date(data.academic_year_start, 9, 1) if cls.term == 1 else date(data.academic_year_start + 1, 1, 1)
    cls.end_date = date(data.academic_year_start, 12, 31) if cls.term == 1 else date(data.academic_year_start + 1, 8, 31)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Class already exists") from error
    return class_data(cls, datetime.now(timezone.utc).date())


@router.delete("/classes/{class_id}", status_code=204)
def delete_class(class_id: int, user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    cls = managed_class(db, user, class_id)
    db.scalars(select(ExamPack).where(ExamPack.class_id == class_id).order_by(ExamPack.id).with_for_update()).all()
    expire_program_streaks(db, cls.program_id)
    db.delete(cls)
    db.commit()
    return Response(status_code=204)


@router.get("/classes/{class_id}/packs")
def list_packs(class_id: int, manage: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cls = db.get(ExamClass, class_id)
    if cls is None:
        raise HTTPException(404, "Class not found")
    if manage:
        managed_class(db, user, class_id)
    elif cls.program_id != user.program_id:
        raise HTTPException(404, "Class not found")
    query = select(ExamPack).where(ExamPack.class_id == class_id)
    if not manage:
        query = query.where(ExamPack.published.is_(True))
    packs = db.scalars(query.order_by(ExamPack.sort_order, ExamPack.id)).all()
    result = []
    for pack in packs:
        total = db.scalar(select(func.count()).select_from(ExamQuestion).where(ExamQuestion.pack_id == pack.id))
        passed = db.scalar(select(func.count()).select_from(ExamPass).join(ExamQuestion).where(
            ExamQuestion.pack_id == pack.id, ExamPass.user_id == user.id))
        result.append({**pack_data(pack), "total": total, "passed": passed})
    return result


@router.post("/classes/{class_id}/packs", status_code=201)
def create_pack(class_id: int, data: ExamPackIn, user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    managed_class(db, user, class_id)
    pack = ExamPack(class_id=class_id, **data.model_dump())
    db.add(pack)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Pack already exists") from error
    db.refresh(pack)
    return pack_data(pack)


@router.delete("/packs/{pack_id}", status_code=204)
def delete_pack(pack_id: int, user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    pack = visible_pack(db, user, pack_id, manage=True, lock=True)
    if pack.published:
        expire_program_streaks(db, db.get(ExamClass, pack.class_id).program_id)
    db.delete(pack)
    db.commit()
    return Response(status_code=204)


@router.get("/packs/{pack_id}/questions")
def list_questions(pack_id: int, manage: bool = False, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    visible_pack(db, user, pack_id, manage)
    questions = db.scalars(select(ExamQuestion).where(ExamQuestion.pack_id == pack_id)
                           .order_by(ExamQuestion.sort_order, ExamQuestion.id)).all()
    passed = set(db.scalars(select(ExamPass.question_id).where(ExamPass.user_id == user.id)).all())
    return [{**question_data(question, manage), "passed": question.id in passed} for question in questions]


@router.put("/packs/{pack_id}/questions")
def replace_questions(pack_id: int, questions: list[ExamQuestionReview], user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    pack = visible_pack(db, user, pack_id, manage=True, lock=True)
    if pack.published:
        raise HTTPException(409, "Unpublish the pack before editing questions")
    if len(questions) > 30:
        raise HTTPException(422, "At most 30 questions are allowed")
    existing = {question.id: question for question in db.scalars(
        select(ExamQuestion).where(ExamQuestion.pack_id == pack_id)
    ).all()}
    if len(questions) != len(existing) or {question.id for question in questions} != set(existing):
        raise HTTPException(409, "Questions changed; reload the pack before saving")
    for order, question in enumerate(questions):
        stored = existing[question.id]
        choices_json = json.dumps(question.choices)
        if (stored.prompt, stored.kind, stored.choices_json, stored.correct_index) != (
            question.prompt, question.kind, choices_json, question.correct_index
        ):
            db.query(ExamPass).filter(ExamPass.question_id == stored.id).delete(synchronize_session=False)
        stored.prompt = question.prompt
        stored.kind = question.kind
        stored.difficulty = question.difficulty
        stored.choices_json = choices_json
        stored.correct_index = question.correct_index
        stored.explanation = question.explanation
        stored.sort_order = order
    db.commit()
    return {"count": len(questions)}


@router.post("/packs/{pack_id}/generate")
async def generate_pack(
    pack_id: int,
    files: list[UploadFile] = File(),
    password: str = Form(),
    multiple_choice: int = Form(default=0),
    true_false: int = Form(default=0),
    user: User = Depends(require_news_manager),
    db: Session = Depends(get_db),
):
    pack = visible_pack(db, user, pack_id, manage=True, lock=True)
    if pack.published:
        raise HTTPException(409, "Unpublish the pack before generating questions")
    original_questions = question_snapshot(db, pack_id)
    log = ExamGenerationLog(user_id=user.id, model=os.getenv("XAI_MODEL", "grok-4.3"), status="started")
    db.add(log)
    db.commit()
    acquired = False
    try:
        configured_password = os.getenv("EXAM_AI_PASSWORD")
        if not configured_password:
            raise HTTPException(503, "EXAM_AI_PASSWORD is not configured")
        recent_failures = db.scalar(select(func.count()).select_from(ExamGenerationLog).where(
            ExamGenerationLog.created_at >= datetime.now(timezone.utc) - timedelta(minutes=5),
            ExamGenerationLog.status == "bad_password",
        ))
        if recent_failures >= 10:
            raise HTTPException(429, "Too many failed password attempts; try again later")
        if not secrets.compare_digest(password.encode("utf-8"), configured_password.encode("utf-8")):
            log.status = "bad_password"
            raise HTTPException(403, "Incorrect AI password")
        acquired = generation_lock.acquire(blocking=False)
        if not acquired:
            raise HTTPException(429, "Another generation is already running")
        try:
            request = ExamGenerateIn(multiple_choice=multiple_choice, true_false=true_false)
        except ValidationError as error:
            raise HTTPException(422, "Select between 1 and 30 questions") from error
        material = await extract_material(files)
        result = await run_in_threadpool(generate_questions, material, request.model_dump())
        usage = result.get("usage") or {}
        if not isinstance(usage, dict):
            raise HTTPException(502, "Grok returned invalid usage information")
        details = usage.get("completion_tokens_details") or {}
        if not isinstance(details, dict):
            raise HTTPException(502, "Grok returned invalid usage information")
        values = [usage.get("prompt_tokens"), usage.get("completion_tokens"),
                  details.get("reasoning_tokens"), usage.get("total_tokens")]
        if any(value is not None and (type(value) is not int or value < 0 or value > 2_147_483_647) for value in values):
            raise HTTPException(502, "Grok returned invalid usage information")
        log.input_tokens, log.output_tokens, log.reasoning_tokens, log.total_tokens = values
        try:
            generated = json.loads(result["choices"][0]["message"]["content"])["questions"]
            if not isinstance(generated, list):
                raise ValueError("Expected an array")
            if len(generated) != request.multiple_choice + request.true_false:
                raise ValueError("Wrong question count")
            questions = [ExamQuestionIn.model_validate(item) for item in generated]
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as error:
            raise HTTPException(502, "Grok returned invalid questions; please retry") from error
        counts = request.model_dump()
        if any(sum(q.kind == kind for q in questions) != count for kind, count in counts.items()):
            raise HTTPException(502, "Grok returned the wrong number or types of questions")
        minimum_hard = 2 if len(questions) >= 3 else 1
        if sum(question.difficulty == "hard" for question in questions) < minimum_hard:
            raise HTTPException(502, "Grok did not include enough hard questions; please retry")
        pack = visible_pack(db, user, pack_id, manage=True, lock=True)
        if pack.published:
            raise HTTPException(409, "The pack was published during generation; generated questions were not saved")
        if question_snapshot(db, pack_id) != original_questions:
            raise HTTPException(409, "Questions changed during generation; generated questions were not saved")
        db.query(ExamQuestion).filter(ExamQuestion.pack_id == pack_id).delete(synchronize_session=False)
        for order, question in enumerate(questions):
            db.add(ExamQuestion(pack_id=pack_id, prompt=question.prompt, kind=question.kind,
                                difficulty=question.difficulty, choices_json=json.dumps(question.choices),
                                correct_index=question.correct_index, explanation=question.explanation,
                                sort_order=order))
        log.status = "success"
        db.commit()
        return {"count": len(questions)}
    except HTTPException:
        if log.status != "bad_password":
            log.status = "failed"
        db.commit()
        raise
    finally:
        if acquired:
            generation_lock.release()


@router.put("/packs/{pack_id}/published")
def set_published(pack_id: int, published: bool, user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    pack = visible_pack(db, user, pack_id, manage=True, lock=True)
    if published and not db.scalar(select(func.count()).select_from(ExamQuestion).where(ExamQuestion.pack_id == pack.id)):
        raise HTTPException(422, "Add questions before publishing")
    if published:
        total = db.scalar(select(func.count()).select_from(ExamQuestion).where(ExamQuestion.pack_id == pack.id))
        hard = db.scalar(select(func.count()).select_from(ExamQuestion).where(
            ExamQuestion.pack_id == pack.id, ExamQuestion.difficulty == "hard"
        ))
        if hard < (2 if total >= 3 else 1):
            raise HTTPException(422, "Add more hard questions before publishing")
    if published and not pack.published:
        pack.published_at = datetime.now(timezone.utc)
    if not published and pack.published:
        expire_program_streaks(db, db.get(ExamClass, pack.class_id).program_id)
    pack.published = published
    db.commit()
    return pack_data(pack)


@router.get("/streak")
def read_streak(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    today = datetime.now(timezone.utc).date()
    count = expire_user_streak(db, user, today)
    db.commit()
    days = db.scalars(select(ExamStudyDay.day).where(
        ExamStudyDay.user_id == user.id, ExamStudyDay.day >= today - timedelta(days=7)
    )).all()
    return {"count": count, "days": [day.isoformat() for day in days]}


@router.post("/questions/{question_id}/answer")
def answer_question(question_id: int, answer: ExamAnswerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    question = db.get(ExamQuestion, question_id)
    if question is None:
        raise HTTPException(404, "Question not found")
    visible_pack(db, user, question.pack_id, lock=True)
    question = db.scalar(select(ExamQuestion).where(ExamQuestion.id == question_id).execution_options(populate_existing=True))
    if question is None:
        raise HTTPException(404, "Question not found")
    choices = json.loads(question.choices_json)
    if answer.choice_index >= len(choices):
        raise HTTPException(422, "Invalid choice")
    correct = answer.choice_index == question.correct_index
    if correct:
        now = datetime.now(timezone.utc)
        db.execute(insert(ExamStreak).values(user_id=user.id, count=0)
                   .on_conflict_do_nothing(index_elements=["user_id"]))
        streak = db.scalar(select(ExamStreak).where(ExamStreak.user_id == user.id).with_for_update())
        if streak.last_pass_day != now.date():
            streak.count = current_streak(db, user, streak, now.date()) + 1
            streak.last_pass_day = now.date()
        db.execute(insert(ExamPass).values(user_id=user.id, question_id=question.id, passed_at=now)
                   .on_conflict_do_nothing(index_elements=["user_id", "question_id"]))
        db.execute(insert(ExamStudyDay).values(user_id=user.id, day=now.date())
                   .on_conflict_do_nothing(index_elements=["user_id", "day"]))
        db.commit()
    return {"correct": correct, "correct_index": question.correct_index, "explanation": question.explanation}
