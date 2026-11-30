import json
import os
import secrets
from threading import Lock
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.academic import academic_year_start
from app.audience import moderator_scope
from app.db import get_db
from app.deps import get_current_user, require_news_manager
from app.exam_diagrams import sanitize_svg
from app.exam_generation import DEFAULT_GEMINI_MODEL, extract_material, generate_questions
from app.exam_models import ExamClass, ExamGenerationLog, ExamPack, ExamPass, ExamQuestion, ExamStreak, ExamStudyDay
from app.exam_schemas import (
    LEGACY_KINDS, QUESTION_KINDS, ExamAnswerIn, ExamAutoGenerateIn, ExamClassIn,
    ExamGenerateIn, ExamPackIn, ExamQuestionIn, ExamQuestionReview, normalize_answer,
)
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


def stored_fields(question: ExamQuestionIn) -> dict:
    answers = question.accepted_answers if question.kind == "short_answer" else question.correct_indexes
    return {"prompt": question.prompt, "kind": question.kind, "difficulty": question.difficulty,
            "choices_json": json.dumps(question.choices), "correct_index": question.correct_index,
            "answers_json": json.dumps(answers) if answers else None,
            "diagram_svg": sanitize_svg(question.diagram_svg), "explanation": question.explanation}


def question_data(question: ExamQuestion, review: bool = False) -> dict:
    result = {
        "id": question.id,
        "prompt": question.prompt,
        "kind": question.kind,
        "difficulty": question.difficulty,
        "choices": json.loads(question.choices_json),
        "diagram_svg": question.diagram_svg,
    }
    if review:
        answers = json.loads(question.answers_json) if question.answers_json else []
        result.update(correct_index=question.correct_index, explanation=question.explanation,
                      correct_indexes=answers if question.kind == "multi_select" else [],
                      accepted_answers=answers if question.kind == "short_answer" else [])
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
        ExamQuestion.answers_json, ExamQuestion.diagram_svg, ExamQuestion.sort_order,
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
@router.put("/classes/{class_id}/academic-year")
def class_dates_are_fixed(class_id: int, user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    managed_class(db, user, class_id)
    raise HTTPException(409, "The academic year is set when the class is created and cannot be changed")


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
    values = data.model_dump()
    if data.sort_order is None:
        # New packs go first; the rest shift down so the order stays explicit.
        db.execute(update(ExamPack).where(ExamPack.class_id == class_id).values(sort_order=ExamPack.sort_order + 1))
        values["sort_order"] = 0
    pack = ExamPack(class_id=class_id, **values)
    db.add(pack)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "Pack already exists") from error
    db.refresh(pack)
    return pack_data(pack)


@router.put("/classes/{class_id}/packs/order")
def reorder_packs(class_id: int, pack_ids: list[int], user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    managed_class(db, user, class_id)
    packs = {pack.id: pack for pack in db.scalars(
        select(ExamPack).where(ExamPack.class_id == class_id).order_by(ExamPack.id).with_for_update()).all()}
    if len(pack_ids) != len(set(pack_ids)) or set(pack_ids) != set(packs):
        raise HTTPException(409, "Packs changed; reload the class before reordering")
    for order, pack_id in enumerate(pack_ids):
        packs[pack_id].sort_order = order
    db.commit()
    return {"count": len(pack_ids)}


@router.delete("/packs/{pack_id}", status_code=204)
def delete_pack(pack_id: int, user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    pack = visible_pack(db, user, pack_id, manage=True, lock=True)
    if pack.published:
        expire_program_streaks(db, db.get(ExamClass, pack.class_id).program_id)
    db.delete(pack)
    db.commit()
    return Response(status_code=204)


@router.get("/packs/{pack_id}/questions")
def list_questions(pack_id: int, manage: bool = False, v: int = 1, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    visible_pack(db, user, pack_id, manage)
    query = select(ExamQuestion).where(ExamQuestion.pack_id == pack_id)
    if v < 2:
        # Older app versions cannot render the newer question types.
        query = query.where(ExamQuestion.kind.in_(LEGACY_KINDS))
    questions = db.scalars(query.order_by(ExamQuestion.sort_order, ExamQuestion.id)).all()
    passed = set(db.scalars(select(ExamPass.question_id).where(ExamPass.user_id == user.id)).all())
    return [{**question_data(question, manage), "passed": question.id in passed} for question in questions]


@router.put("/packs/{pack_id}/questions")
def replace_questions(pack_id: int, questions: list[ExamQuestionReview], delete: str = "", user: User = Depends(require_news_manager), db: Session = Depends(get_db)):
    pack = visible_pack(db, user, pack_id, manage=True, lock=True)
    if pack.published:
        raise HTTPException(409, "Unpublish the pack before editing questions")
    if len(questions) > 30:
        raise HTTPException(422, "At most 30 questions are allowed")
    try:
        removed = {int(item) for item in delete.split(",") if item}
    except ValueError as error:
        raise HTTPException(422, "Invalid delete list") from error
    existing = {question.id: question for question in db.scalars(
        select(ExamQuestion).where(ExamQuestion.pack_id == pack_id)
    ).all()}
    kept = [question.id for question in questions if question.id is not None]
    if len(kept) != len(set(kept)) or set(kept) & removed or set(kept) | removed != set(existing):
        raise HTTPException(409, "Questions changed; reload the pack before saving")
    for question_id in removed:
        db.delete(existing[question_id])
    for order, question in enumerate(questions):
        values = stored_fields(question)
        if question.id is None:
            db.add(ExamQuestion(pack_id=pack_id, sort_order=order, **values))
            continue
        stored = existing[question.id]
        keys = ("prompt", "kind", "choices_json", "correct_index", "answers_json")
        if any(getattr(stored, key) != values[key] for key in keys):
            db.query(ExamPass).filter(ExamPass.question_id == stored.id).delete(synchronize_session=False)
        for key, value in values.items():
            setattr(stored, key, value)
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
    total: int = Form(default=0),
    kinds: str = Form(default=""),
    instructions: str = Form(default=""),
    diagrams: bool = Form(default=True),
    user: User = Depends(require_news_manager),
    db: Session = Depends(get_db),
):
    pack = visible_pack(db, user, pack_id, manage=True, lock=True)
    if pack.published:
        raise HTTPException(409, "Unpublish the pack before generating questions")
    original_questions = question_snapshot(db, pack_id)
    log = ExamGenerationLog(user_id=user.id, model=os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL), status="started")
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
        auto = None
        if total > 0:
            try:
                auto_request = ExamAutoGenerateIn(
                    total=total, kinds=[kind for kind in kinds.split(",") if kind] or list(QUESTION_KINDS),
                    instructions=instructions, diagrams=diagrams)
            except ValidationError as error:
                raise HTTPException(422, "Select between 1 and 30 questions of valid types") from error
            auto = auto_request.model_dump()
            expected_total = auto_request.total
        else:
            try:
                request = ExamGenerateIn(multiple_choice=multiple_choice, true_false=true_false)
            except ValidationError as error:
                raise HTTPException(422, "Select between 1 and 30 questions") from error
            expected_total = request.multiple_choice + request.true_false
        material = await extract_material(files)
        result = await run_in_threadpool(generate_questions, material, None if auto else request.model_dump(), auto)
        usage = result.get("usage", {})
        if not isinstance(usage, dict):
            raise HTTPException(502, "Gemini returned invalid usage information")
        values = [usage.get("total_input_tokens"), usage.get("total_output_tokens"),
                  usage.get("total_thought_tokens"), usage.get("total_tokens")]
        if any(value is not None and (type(value) is not int or value < 0 or value > 2_147_483_647) for value in values):
            raise HTTPException(502, "Gemini returned invalid usage information")
        log.input_tokens, log.output_tokens, log.reasoning_tokens, log.total_tokens = values
        if result.get("status") != "completed":
            raise HTTPException(502, "Gemini generation did not complete; please retry")
        try:
            if not isinstance(result["steps"], list):
                raise ValueError("Expected steps")
            outputs = [part["text"] for step in result["steps"] if step["type"] == "model_output"
                       for part in step["content"] if part["type"] == "text"]
            if not outputs or any(not isinstance(text, str) for text in outputs):
                raise ValueError("Missing text output")
            generated = json.loads("".join(outputs))["questions"]
            if not isinstance(generated, list):
                raise ValueError("Expected an array")
        except (KeyError, IndexError, TypeError, ValueError) as error:
            raise HTTPException(502, "Gemini returned an invalid question response; please retry") from error
        if len(generated) != expected_total:
            raise HTTPException(502, f"Gemini returned {len(generated)} questions; {expected_total} were requested")
        questions = []
        for index, item in enumerate(generated, 1):
            try:
                questions.append(ExamQuestionIn.model_validate(item))
            except ValidationError as error:
                details = error.errors(include_input=False, include_url=False)[0]
                field = details["loc"][0] if details["loc"] else None
                field_label = f" ({field})" if field in ExamQuestionIn.model_fields else ""
                reason = str(details.get("ctx", {}).get("error", ""))
                if reason in {
                    "Question, explanation and choices must not be blank",
                    "Choices must be distinct",
                    "Typed-answer questions have no choices",
                    "Provide at least one accepted answer",
                    "Accepted answers must be distinct",
                    "Questions need between two and six choices",
                    "Select-all questions need three or more choices with a valid set of correct ones",
                    "Correct answer must refer to a choice",
                    "True/false questions must have two choices",
                }:
                    field_label = f" ({reason})"
                raise HTTPException(502, f"Gemini returned invalid question {index}{field_label}; please retry") from error
        if auto:
            if any(question.kind not in auto["kinds"] for question in questions):
                raise HTTPException(502, "Gemini used a question type that was not selected; please retry")
        else:
            counts = request.model_dump()
            if any(sum(q.kind == kind for q in questions) != count for kind, count in counts.items()):
                raise HTTPException(502, "Gemini returned the wrong number or types of questions")
        minimum_hard = 2 if len(questions) >= 3 else 1
        if sum(question.difficulty == "hard" for question in questions) < minimum_hard:
            raise HTTPException(502, "Gemini did not include enough hard questions; please retry")
        pack = visible_pack(db, user, pack_id, manage=True, lock=True)
        if pack.published:
            raise HTTPException(409, "The pack was published during generation; generated questions were not saved")
        if question_snapshot(db, pack_id) != original_questions:
            raise HTTPException(409, "Questions changed during generation; generated questions were not saved")
        db.query(ExamQuestion).filter(ExamQuestion.pack_id == pack_id).delete(synchronize_session=False)
        for order, question in enumerate(questions):
            values = stored_fields(question)
            if not (auto and auto["diagrams"]):
                values["diagram_svg"] = None
            db.add(ExamQuestion(pack_id=pack_id, sort_order=order, **values))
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
    stored_answers = json.loads(question.answers_json) if question.answers_json else []
    if question.kind == "short_answer":
        if answer.text is None or not answer.text.strip():
            raise HTTPException(422, "Enter an answer")
        correct = normalize_answer(answer.text) in {normalize_answer(item) for item in stored_answers}
    elif question.kind == "multi_select":
        if answer.choice_indexes is None or any(not 0 <= index < len(choices) for index in answer.choice_indexes):
            raise HTTPException(422, "Invalid choice")
        correct = set(answer.choice_indexes) == set(stored_answers)
    else:
        if answer.choice_index is None or answer.choice_index >= len(choices):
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
    return {"correct": correct, "correct_index": question.correct_index, "explanation": question.explanation,
            "correct_indexes": stored_answers if question.kind == "multi_select" else [],
            "accepted_answers": stored_answers if question.kind == "short_answer" else []}
