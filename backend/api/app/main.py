from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.db import Base, engine
from app.exam_models import ExamClass, ExamGenerationLog, ExamPack, ExamPass, ExamQuestion, ExamStreak, ExamStudyDay
from app.models import Social, SocialTranslation
from app.routers import buttons, exams, home_buttons, institutions, news, notifications, socials, users

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(174234501)"))
        inspector = inspect(connection)
        if not inspector.has_table("socials") or not inspector.has_table("social_translations"):
            logger.warning("Legacy social tables are missing; creating empty tables cannot restore deleted data")
        Base.metadata.create_all(connection, tables=[
            Social.__table__, SocialTranslation.__table__,
            ExamClass.__table__, ExamPack.__table__, ExamQuestion.__table__, ExamPass.__table__,
            ExamStudyDay.__table__, ExamStreak.__table__, ExamGenerationLog.__table__,
        ])
        connection.execute(text("ALTER TABLE exam_questions ADD COLUMN IF NOT EXISTS answers_json TEXT"))
        connection.execute(text("ALTER TABLE exam_questions ADD COLUMN IF NOT EXISTS diagram_svg TEXT"))
        connection.execute(text("ALTER TABLE exam_questions DROP CONSTRAINT IF EXISTS exam_questions_kind_check"))
        if not any(item["name"] == "exam_questions_kind_values"
                   for item in inspect(connection).get_check_constraints("exam_questions")):
            connection.execute(text(
                "ALTER TABLE exam_questions ADD CONSTRAINT exam_questions_kind_values "
                "CHECK (kind IN ('multiple_choice', 'multi_select', 'true_false', 'short_answer'))"
            ))
        connection.execute(text("ALTER TABLE exam_classes ADD COLUMN IF NOT EXISTS start_date DATE"))
        connection.execute(text("ALTER TABLE exam_classes ADD COLUMN IF NOT EXISTS end_date DATE"))
        connection.execute(text("ALTER TABLE exam_classes ADD COLUMN IF NOT EXISTS academic_year_start INTEGER"))
        connection.execute(text("""
            UPDATE exam_classes SET academic_year_start = (
                EXTRACT(YEAR FROM COALESCE(start_date, (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date)) -
                CASE WHEN EXTRACT(MONTH FROM COALESCE(start_date, (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date)) < 9
                     THEN 1 ELSE 0 END
            )::integer WHERE academic_year_start IS NULL
        """))
        constraints = inspect(connection).get_unique_constraints("exam_classes")
        columns = {"program_id", "year", "term", "name", "academic_year_start"}
        if not any(set(item["column_names"]) == columns for item in constraints):
            connection.execute(text(
                "ALTER TABLE exam_classes ADD CONSTRAINT exam_classes_academic_year_key "
                "UNIQUE (program_id, year, term, name, academic_year_start)"
            ))
        for item in constraints:
            if set(item["column_names"]) == columns - {"academic_year_start"} and item["name"]:
                name = connection.dialect.identifier_preparer.quote(item["name"])
                connection.execute(text(f"ALTER TABLE exam_classes DROP CONSTRAINT {name}"))
    yield


class LimitExamUploads:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        path = scope.get("path", "")
        if scope["type"] != "http" or scope["method"] != "POST" or not path.startswith("/exams/packs/") or not path.endswith("/generate"):
            await self.app(scope, receive, send)
            return
        limit = 26 * 1024 * 1024
        length = Headers(scope=scope).get("content-length")
        if length is not None and (not length.isascii() or not length.isdecimal()):
            await JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})(scope, receive, send)
            return
        if length is not None and int(length) > limit:
            await JSONResponse(status_code=413, content={"detail": "Upload is too large"})(scope, receive, send)
            return
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(413, "Upload is too large")
            return message

        await self.app(scope, limited_receive, send)


app = FastAPI(title="UniMate API", lifespan=lifespan)
app.add_middleware(LimitExamUploads)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:5173",
        "http://localhost:8081",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8081",
    ],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(buttons.router)
app.include_router(home_buttons.router)
app.include_router(institutions.router)
app.include_router(users.router)
app.include_router(news.router)
app.include_router(notifications.router)
app.include_router(socials.router)
app.include_router(exams.router)


@app.get("/health")
def health():
    return {"status": "ok"}