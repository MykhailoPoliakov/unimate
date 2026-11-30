"""Exercise the API on a disposable in-memory database, never on a server database."""
import base64
import json
import io
import importlib.util
import os
import sys
import types
import unittest
import urllib.error
import uuid
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


@event.listens_for(engine, "connect")
def enable_foreign_keys(connection, _):
    connection.execute("PRAGMA foreign_keys=ON")


Session = sessionmaker(bind=engine, expire_on_commit=False)
fake_db = types.ModuleType("app.db")
fake_db.Base = Base


def get_db():
    with Session() as db:
        yield db


fake_db.get_db = get_db
fake_db.SessionLocal = Session
fake_db.engine = engine
sys.modules["app.db"] = fake_db
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pypdf import PdfWriter  # noqa: E402

from app.exam_models import ExamGenerationLog, ExamPack, ExamPass, ExamQuestion, ExamStreak  # noqa: E402
from app.academic import academic_year_start  # noqa: E402
from app.exam_generation import extract_file, generate_questions  # noqa: E402
from app.models import Institution, Program, Social, SocialTranslation, User  # noqa: E402
from app.routers import exams, users  # noqa: E402


def gemini_response(questions, usage=None):
    return {"status": "completed", "steps": [{"type": "model_output", "content": [
        {"type": "text", "text": json.dumps({"questions": questions})},
    ]}], "usage": usage or {}}


class ExamApiTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        engine.dispose()

    def setUp(self):
        Base.metadata.create_all(engine)
        with Session() as db:
            institution = Institution(slug="campus", name="Campus")
            db.add(institution)
            db.flush()
            program = Program(institution_id=institution.id, slug="it", name="IT", duration_years=3)
            db.add(program)
            db.flush()
            student = User(program_id=program.id, enrollment_year=2025, role="student")
            moderator = User(program_id=program.id, enrollment_year=2025, role="moderator")
            limited = User(program_id=program.id, enrollment_year=2025, role="moderator",
                           moderator_scope=json.dumps({"institutions": ["campus"], "programs": ["it"], "years": [1]}))
            db.add_all([student, moderator, limited])
            db.commit()
            self.student = str(student.id)
            self.moderator = str(moderator.id)
            self.limited = str(limited.id)
            self.program_id = program.id
        app = FastAPI()
        app.include_router(exams.router)
        app.include_router(users.router)
        self.client = TestClient(app)
        self.env = patch.dict(os.environ, {"EXAM_AI_PASSWORD": "test-password", "GEMINI_API_KEY": "test-key"})
        self.env.start()

    def tearDown(self):
        self.client.close()
        self.env.stop()
        Base.metadata.drop_all(engine)

    def request(self, method, url, user, **kwargs):
        return self.client.request(method, url, headers={"X-User-Id": user}, **kwargs)

    def create_pack(self):
        cls = self.request("POST", "/exams/classes", self.moderator, json={
            "program_id": self.program_id, "year": 1, "term": 1, "name": "Linux",
        })
        self.assertEqual(cls.status_code, 201, cls.text)
        pack = self.request("POST", f"/exams/classes/{cls.json()['id']}/packs", self.moderator, json={
            "name": "Week 1", "sort_order": 1,
        })
        self.assertEqual(pack.status_code, 201, pack.text)
        return cls.json()["id"], pack.json()["id"]

    def test_class_academic_year_progress_and_legacy_clients(self):
        today = datetime.now(timezone.utc).date()
        current_year = academic_year_start(today)
        current_term = 1 if today.month >= 9 else 2
        def create(name, **options):
            return self.request("POST", "/exams/classes", self.moderator, json={
                "program_id": self.program_id, "year": 1, "term": current_term, "name": name, **options,
            })

        old = create("A old client")
        self.assertEqual(old.status_code, 201, old.text)
        self.assertEqual(old.json()["academic_year_start"], current_year)
        active = create("Z active", academic_year_start=current_year)
        self.assertEqual(active.status_code, 201, active.text)
        future = create("B future", academic_year_start=current_year + 1)
        self.assertEqual(future.status_code, 201, future.text)
        self.assertEqual(create("Partial", start_date=today.isoformat()).status_code, 422)
        self.assertEqual(create("Reversed", start_date=(today + timedelta(days=1)).isoformat(),
                                end_date=today.isoformat()).status_code, 422)
        self.assertEqual(create("Invalid", academic_year_start=10000).status_code, 422)
        self.assertEqual(create("Z active", academic_year_start=current_year).status_code, 409)
        self.assertEqual(create("Z active", academic_year_start=current_year + 1).status_code, 201)
        cls_id = active.json()["id"]
        with Session() as db:
            published = ExamPack(class_id=cls_id, name="Published", published=True)
            draft = ExamPack(class_id=cls_id, name="Draft", published=False)
            db.add_all([published, draft])
            db.flush()
            questions = [ExamQuestion(pack_id=pack.id, prompt="Question", kind="true_false", difficulty="hard",
                                      choices_json='["Yes", "No"]', correct_index=0, explanation="Yes")
                         for pack in (published, published, draft)]
            db.add_all(questions)
            db.flush()
            db.add_all([ExamPass(user_id=uuid.UUID(self.student), question_id=questions[0].id),
                        ExamPass(user_id=uuid.UUID(self.student), question_id=questions[2].id),
                        ExamPass(user_id=uuid.UUID(self.moderator), question_id=questions[1].id)])
            db.commit()
        classes = self.request("GET", "/exams/classes", self.student).json()
        self.assertEqual([item["name"] for item in classes], ["A old client", "Z active", "B future", "Z active"])
        self.assertEqual((classes[1]["active"], classes[1]["passed"], classes[1]["total"]), (True, 1, 2))
        self.assertEqual((classes[0]["active"], classes[0]["passed"], classes[0]["total"]), (True, 0, 0))
        self.assertFalse(classes[2]["active"])
        self.assertEqual(self.request("GET", f"/exams/classes/{future.json()['id']}/packs", self.student).status_code, 200)
        academic_year = {"academic_year_start": current_year - 1}
        for path, body in [("academic-year", academic_year),
                           ("schedule", {"start_date": f"{current_year}-09-01", "end_date": f"{current_year}-12-31"})]:
            self.assertEqual(self.request("PUT", f"/exams/classes/{cls_id}/{path}", self.limited, json=body).status_code, 404)
            self.assertEqual(self.request("PUT", f"/exams/classes/{cls_id}/{path}", self.student, json=body).status_code, 403)
            self.assertEqual(self.request("PUT", f"/exams/classes/{cls_id}/{path}", self.moderator, json=body).status_code, 409)
        unchanged = next(item for item in self.request("GET", "/exams/manage/classes", self.moderator).json() if item["id"] == cls_id)
        self.assertEqual(unchanged["academic_year_start"], current_year)
        with Session() as db:
            db.get(ExamPack, published.id).published = False
            db.commit()
        item = next(item for item in self.request("GET", "/exams/classes", self.student).json() if item["id"] == cls_id)
        self.assertEqual((item["passed"], item["total"]), (0, 0))

    def test_fixed_term_boundaries(self):
        cls = types.SimpleNamespace(id=1, program_id=self.program_id, year=1, term=1, name="Class",
                                    academic_year_start=2026, start_date=None, end_date=None)
        for day, term1_active, term2_active in [
            (date(2026, 8, 31), False, False),
            (date(2026, 9, 1), True, False),
            (date(2026, 12, 31), True, False),
            (date(2027, 1, 1), False, True),
            (date(2027, 8, 31), False, True),
            (date(2027, 9, 1), False, False),
        ]:
            cls.term = 1
            self.assertEqual(exams.class_data(cls, day)["active"], term1_active, day)
            cls.term = 2
            self.assertEqual(exams.class_data(cls, day)["active"], term2_active, day)

    def test_selected_management_program_keeps_existing_permissions(self):
        with Session() as db:
            institution = db.scalar(select(Institution).where(Institution.slug == "campus"))
            other = Program(institution_id=institution.id, slug="other", name="Other", duration_years=3)
            db.add(other)
            db.flush()
            other_id = other.id
            moderator = db.get(User, uuid.UUID(self.moderator))
            moderator.moderator_scope = json.dumps({"institutions": ["campus"], "programs": ["it", "other"], "years": []})
            db.commit()
        programs = self.request("GET", "/exams/programs", self.moderator).json()
        self.assertEqual({item["id"]: item["selected"] for item in programs},
                         {self.program_id: True, other_id: False})
        with Session() as db:
            db.get(User, uuid.UUID(self.moderator)).program_id = other_id
            db.commit()
        programs = self.request("GET", "/exams/programs", self.moderator).json()
        self.assertEqual({item["id"]: item["selected"] for item in programs},
                         {self.program_id: False, other_id: True})
        self.assertEqual(self.request("POST", "/exams/classes", self.limited, json={
            "program_id": other_id, "year": 1, "term": 1, "name": "Unauthorized",
        }).status_code, 404)

    def test_admin_can_manage_selected_program(self):
        with Session() as db:
            admin = User(program_id=self.program_id, enrollment_year=2025, role="admin")
            db.add(admin)
            db.commit()
            admin_id = str(admin.id)
        programs = self.request("GET", "/exams/programs", admin_id)
        self.assertEqual(programs.status_code, 200, programs.text)
        selected = [program for program in programs.json() if program["selected"]]
        self.assertEqual([program["id"] for program in selected], [self.program_id])
        response = self.request("POST", "/exams/classes", admin_id, json={
            "program_id": self.program_id, "year": 1, "term": 1, "name": "Admin class",
            "start_date": "2026-01-01", "end_date": "2026-12-31",
        })
        self.assertEqual(response.status_code, 201, response.text)

    def test_generation_review_progress_and_cascade(self):
        cls, pack = self.create_pack()
        self.assertEqual(self.request("GET", f"/exams/packs/{pack}/questions", self.student).status_code, 404)
        self.assertEqual(self.request("POST", "/exams/classes", self.limited, json={
            "program_id": self.program_id, "year": 1, "term": 1, "name": "Other",
        }).status_code, 404)
        generated = gemini_response([{
                "prompt": "Which command lists files?", "kind": "multiple_choice",
                "difficulty": "hard", "choices": ["ls", "cd"], "correct_index": 0,
                "explanation": "ls lists files.",
            }], {"total_input_tokens": 12, "total_output_tokens": 9, "total_tokens": 25,
                 "total_thought_tokens": 4})
        data = {"password": "test-password", "multiple_choice": "1", "true_false": "0"}
        files = [("files", ("week.txt", b"ls lists files", "text/plain"))]
        with patch.object(exams, "generate_questions", return_value=generated) as generate:
            bad = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                               data={**data, "password": "wrong"}, files=files)
            self.assertEqual(bad.status_code, 403, bad.text)
            generate.assert_not_called()
            response = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator, data=data, files=files)
            self.assertEqual(response.status_code, 200, response.text)
            generate.assert_called_once()
        with Session() as db:
            logs = db.scalars(select(ExamGenerationLog).order_by(ExamGenerationLog.id)).all()
            self.assertEqual([log.status for log in logs], ["bad_password", "success"])
            self.assertEqual((logs[-1].input_tokens, logs[-1].output_tokens), (12, 9))
            self.assertEqual((logs[-1].reasoning_tokens, logs[-1].total_tokens), (4, 25))
        review = self.request("GET", f"/exams/packs/{pack}/questions?manage=true", self.moderator).json()
        self.assertEqual(review[0]["correct_index"], 0)
        self.assertEqual(self.request("PUT", f"/exams/packs/{pack}/published?published=true", self.moderator).status_code, 200)
        public = self.request("GET", f"/exams/packs/{pack}/questions", self.student).json()
        self.assertNotIn("correct_index", public[0])
        self.assertNotIn("explanation", public[0])
        question = public[0]["id"]
        wrong = self.request("POST", f"/exams/questions/{question}/answer", self.student, json={"choice_index": 1})
        self.assertFalse(wrong.json()["correct"])
        self.assertEqual(self.request("GET", "/exams/streak", self.student).json()["count"], 0)
        correct = self.request("POST", f"/exams/questions/{question}/answer", self.student, json={"choice_index": 0})
        self.assertEqual(correct.status_code, 200, correct.text)
        self.assertTrue(correct.json()["correct"])
        self.assertEqual(self.request("GET", "/exams/streak", self.student).json()["count"], 1)
        packs = self.request("GET", f"/exams/classes/{cls}/packs", self.student).json()
        self.assertEqual((packs[0]["passed"], packs[0]["total"]), (1, 1))
        self.assertEqual(self.request("PUT", f"/exams/packs/{pack}/published?published=false", self.moderator).status_code, 200)
        review[0]["explanation"] = "Updated explanation"
        saved = self.request("PUT", f"/exams/packs/{pack}/questions", self.moderator, json=review)
        self.assertEqual(saved.status_code, 200, saved.text)
        with Session() as db:
            self.assertEqual(len(db.scalars(select(ExamPass)).all()), 1)
        review[0]["prompt"] = "Changed question"
        saved = self.request("PUT", f"/exams/packs/{pack}/questions", self.moderator, json=review)
        self.assertEqual(saved.status_code, 200, saved.text)
        with Session() as db:
            self.assertEqual(db.scalars(select(ExamPass)).all(), [])
        self.assertEqual(self.request("DELETE", f"/exams/packs/{pack}", self.moderator).status_code, 204)
        with Session() as db:
            self.assertEqual(db.scalars(select(ExamQuestion)).all(), [])
            self.assertEqual(db.scalars(select(ExamPass)).all(), [])

    def test_mixed_question_types_auto_generation_editing_and_legacy_clients(self):
        _, pack = self.create_pack()
        questions = [
            {"prompt": "Pick all valid", "kind": "multi_select", "difficulty": "hard",
             "choices": ["a", "b", "c"], "correct_indexes": [0, 2], "explanation": "a and c"},
            {"prompt": "How many bits in a byte? Enter a number", "kind": "short_answer", "difficulty": "hard",
             "accepted_answers": ["8", "eight"], "explanation": "8 bits",
             "diagram_svg": '<svg viewBox="0 0 10 10"><rect x="1" y="1" width="5" height="5"/></svg>'},
            {"prompt": "Bad diagram", "kind": "true_false", "difficulty": "easy", "choices": ["True", "False"],
             "correct_index": 1, "explanation": "no",
             "diagram_svg": '<svg viewBox="0 0 1 1"><script>alert(1)</script></svg>'},
        ]
        generated = gemini_response(questions)
        data = {"password": "test-password", "total": "3", "kinds": "multi_select,short_answer,true_false",
                "instructions": "Skip Python", "diagrams": "true"}
        files = [("files", ("week.txt", b"material", "text/plain"))]
        with patch.object(exams, "generate_questions", return_value=generated) as generate:
            response = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator, data=data, files=files)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(generate.call_args.args[2]["instructions"], "Skip Python")
            wrong_kind = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                                      data={**data, "kinds": "true_false"}, files=files)
            self.assertEqual(wrong_kind.status_code, 502, wrong_kind.text)
        review = self.request("GET", f"/exams/packs/{pack}/questions?manage=true&v=2", self.moderator).json()
        self.assertEqual([item["kind"] for item in review], ["multi_select", "short_answer", "true_false"])
        self.assertEqual(review[0]["correct_indexes"], [0, 2])
        self.assertIn("<rect", review[1]["diagram_svg"])
        self.assertIsNone(review[2]["diagram_svg"])
        legacy = self.request("GET", f"/exams/packs/{pack}/questions?manage=true", self.moderator).json()
        self.assertEqual([item["kind"] for item in legacy], ["true_false"])

        review[1]["accepted_answers"] = ["8", "eight", "8 bits"]
        review.append({"prompt": "Added by hand", "kind": "multiple_choice", "difficulty": "medium",
                       "choices": ["x", "y"], "correct_index": 1, "explanation": "y"})
        stale = self.request("PUT", f"/exams/packs/{pack}/questions", self.moderator, json=review)
        self.assertEqual(stale.status_code, 200, stale.text)
        review = self.request("GET", f"/exams/packs/{pack}/questions?manage=true&v=2", self.moderator).json()
        self.assertEqual(len(review), 4)
        removed = review.pop(2)
        self.assertEqual(self.request("PUT", f"/exams/packs/{pack}/questions", self.moderator, json=review).status_code, 409)
        done = self.request("PUT", f"/exams/packs/{pack}/questions?delete={removed['id']}", self.moderator, json=review)
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(self.request("PUT", f"/exams/packs/{pack}/published?published=true", self.moderator).status_code, 200)

        public = self.request("GET", f"/exams/packs/{pack}/questions?v=2", self.student).json()
        multi, typed, added = public
        self.assertNotIn("correct_indexes", multi)
        self.assertNotIn("accepted_answers", typed)
        answer = lambda question, body: self.request("POST", f"/exams/questions/{question['id']}/answer", self.student, json=body)
        self.assertFalse(answer(multi, {"choice_indexes": [0]}).json()["correct"])
        self.assertTrue(answer(multi, {"choice_indexes": [2, 0]}).json()["correct"])
        self.assertEqual(answer(typed, {"text": " "}).status_code, 422)
        self.assertFalse(answer(typed, {"text": "9"}).json()["correct"])
        self.assertTrue(answer(typed, {"text": " Eight. "}).json()["correct"])
        self.assertEqual(answer(multi, {"choice_index": 0}).status_code, 422)
        self.assertTrue(answer(added, {"choice_index": 1}).json()["correct"])

    def test_diagram_sanitizer_keeps_only_drawing_markup(self):
        from app.exam_diagrams import sanitize_svg
        safe = '<svg viewBox="0 0 9 9" width="50"><g stroke="#222"><path d="M0 0L9 9"/><text x="1" y="2">A &lt; B</text></g></svg>'
        cleaned = sanitize_svg(safe)
        self.assertIn("<path", cleaned)
        self.assertNotIn("width=\"50\"", cleaned)
        for unsafe in [
            '<svg viewBox="0 0 1 1"><image href="http://x/a.png"/></svg>',
            '<svg viewBox="0 0 1 1"><rect fill="url(http://x)"/></svg>',
            '<svg viewBox="0 0 1 1" onload="x()"></svg>',
            '<!DOCTYPE svg [<!ENTITY a "b">]><svg viewBox="0 0 1 1"/>',
            '<svg viewBox="0 0 1 1"><foreignObject/></svg>',
            "not xml",
        ]:
            self.assertIsNone(sanitize_svg(unsafe), unsafe)

    def test_new_packs_go_first_and_can_be_reordered(self):
        cls, first = self.create_pack()
        url = f"/exams/classes/{cls}/packs"
        ids = [first]
        for name in ["Week 2", "Week 3"]:
            created = self.request("POST", url, self.moderator, json={"name": name})
            self.assertEqual(created.status_code, 201, created.text)
            ids.insert(0, created.json()["id"])
        listed = lambda: [item["id"] for item in self.request("GET", f"{url}?manage=true", self.moderator).json()]
        self.assertEqual(listed(), ids)
        ids.reverse()
        self.assertEqual(self.request("PUT", f"{url}/order", self.student, json=ids).status_code, 403)
        self.assertEqual(self.request("PUT", f"{url}/order", self.limited, json=ids).status_code, 404)
        self.assertEqual(self.request("PUT", f"{url}/order", self.moderator, json=ids[:-1]).status_code, 409)
        self.assertEqual(self.request("PUT", f"{url}/order", self.moderator, json=ids).status_code, 200)
        self.assertEqual(listed(), ids)

    def test_invalid_generation_preserves_draft_and_logs_usage(self):
        _, pack = self.create_pack()
        with Session() as db:
            db.add(ExamQuestion(pack_id=pack, prompt="Existing", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.commit()
        generated = gemini_response([], {"total_input_tokens": 7, "total_output_tokens": 3})
        with patch.object(exams, "generate_questions", return_value=generated):
            response = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                                    data={"password": "test-password", "multiple_choice": "1", "true_false": "0"},
                                    files=[("files", ("week.txt", b"material", "text/plain"))])
        self.assertEqual(response.status_code, 502, response.text)
        with Session() as db:
            question = db.scalar(select(ExamQuestion))
            log = db.scalar(select(ExamGenerationLog))
            self.assertEqual(question.prompt, "Existing")
            self.assertEqual((log.status, log.input_tokens, log.output_tokens), ("failed", 7, 3))

    def test_extracts_office_text_and_rejects_unsupported_files(self):
        _, pack = self.create_pack()
        document = io.BytesIO()
        with zipfile.ZipFile(document, "w") as archive:
            archive.writestr("word/document.xml", '<w:document xmlns:w="urn:test"><w:t>Document lesson</w:t></w:document>')
        generated = gemini_response([{
                "prompt": "Question?", "kind": "true_false", "difficulty": "hard",
                "choices": ["True", "False"], "correct_index": 0, "explanation": "True.",
            }], {"total_input_tokens": 1, "total_output_tokens": 1})
        data = {"password": "test-password", "multiple_choice": "0", "true_false": "1"}
        with patch.object(exams, "generate_questions", return_value=generated) as generate:
            response = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator, data=data,
                                    files=[("files", ("lesson.docx", document.getvalue(), "application/octet-stream"))])
            self.assertEqual(response.status_code, 200, response.text)
            part = generate.call_args.args[0][0]
            self.assertEqual(part["mime_type"], "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            self.assertEqual(base64.b64decode(part["data"]), document.getvalue())
            response = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator, data=data,
                                    files=[("files", ("lesson.exe", b"not material", "application/octet-stream"))])
            self.assertEqual(response.status_code, 422, response.text)
            self.assertEqual(generate.call_count, 1)

    def test_slide_text_is_extracted_in_numeric_order(self):
        presentation = io.BytesIO()
        with zipfile.ZipFile(presentation, "w") as archive:
            archive.writestr("ppt/slides/slide10.xml", '<a:p xmlns:a="urn:test"><a:t>tenth</a:t></a:p>')
            archive.writestr("ppt/slides/slide2.xml", '<a:p xmlns:a="urn:test"><a:t>second</a:t></a:p>')
        self.assertEqual(extract_file(presentation.getvalue(), ".pptx"), "second\ntenth")

    def test_gemini_request_uses_stateless_structured_output(self):
        response = io.BytesIO(json.dumps(gemini_response([], {"total_input_tokens": 2})).encode())
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "gemini-4-hydrogen"}), \
             patch("app.exam_generation.urllib.request.urlopen", return_value=response) as urlopen:
            result = generate_questions([{"type": "text", "text": "Example"}], {"multiple_choice": 1, "true_false": 0})
        request = urlopen.call_args.args[0]
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(request.get_header("X-goog-api-key"), "test-key")
        self.assertEqual(request.get_header("Api-revision"), "2026-05-20")
        self.assertEqual(payload["model"], "gemini-4-hydrogen")
        self.assertFalse(payload["store"])
        self.assertEqual(payload["input"][-1], {"type": "text", "text": "Example"})
        self.assertEqual(payload["response_format"]["mime_type"], "application/json")
        prompt = payload["input"][0]["text"]
        self.assertIn("```python\nprint(1 + 1)\n```", prompt)
        self.assertIn("`x += 1`", prompt)
        self.assertIn("Do not add Markdown formatting to accepted_answers", prompt)
        self.assertEqual(payload["generation_config"]["max_output_tokens"], 32768)
        self.assertEqual(result["usage"]["total_input_tokens"], 2)

    def test_gemini_receives_image_only_pdf_and_saves_generated_questions(self):
        _, pack = self.create_pack()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        pdf = io.BytesIO()
        writer.write(pdf)
        questions = [{"prompt": "Is this valid?\n```python\nprint(1)\n```", "kind": "true_false", "difficulty": "hard",
                      "choices": ["True", "False"], "correct_index": 0, "explanation": "Yes, `print` is valid."}]
        response = io.BytesIO(json.dumps(gemini_response(questions, {
            "total_input_tokens": 10, "total_output_tokens": 5, "total_thought_tokens": 2, "total_tokens": 17,
        })).encode())
        with patch("app.exam_generation.urllib.request.urlopen", return_value=response) as urlopen:
            result = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                                  data={"password": "test-password", "multiple_choice": "0", "true_false": "1"},
                                  files=[("files", ("slides.pdf", pdf.getvalue(), "application/pdf"))])
        self.assertEqual(result.status_code, 200, result.text)
        payload = json.loads(urlopen.call_args.args[0].data)
        self.assertEqual(payload["input"][1]["mime_type"], "application/pdf")
        self.assertEqual(base64.b64decode(payload["input"][1]["data"]), pdf.getvalue())
        with Session() as db:
            question = db.scalar(select(ExamQuestion))
            self.assertEqual(question.prompt, questions[0]["prompt"])
            self.assertEqual(question.explanation, questions[0]["explanation"])
            log = db.scalar(select(ExamGenerationLog))
            self.assertEqual((log.model, log.input_tokens, log.output_tokens, log.reasoning_tokens, log.total_tokens),
                             ("gemini-4-hydrogen", 10, 5, 2, 17))

    def test_incomplete_gemini_response_preserves_draft(self):
        _, pack = self.create_pack()
        with Session() as db:
            db.add(ExamQuestion(pack_id=pack, prompt="Existing", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.commit()
        response = gemini_response([], {"total_input_tokens": 3})
        response["status"] = "incomplete"
        with patch.object(exams, "generate_questions", return_value=response):
            result = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                                  data={"password": "test-password", "multiple_choice": "0", "true_false": "1"},
                                  files=[("files", ("week.txt", b"material", "text/plain"))])
        self.assertEqual(result.status_code, 502)
        with Session() as db:
            self.assertEqual(db.scalar(select(ExamQuestion)).prompt, "Existing")
            log = db.scalar(select(ExamGenerationLog))
            self.assertEqual((log.status, log.input_tokens), ("failed", 3))

    def test_invalid_generation_reports_safe_reason_and_preserves_draft(self):
        _, pack = self.create_pack()
        with Session() as db:
            db.add(ExamQuestion(pack_id=pack, prompt="Existing", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.commit()
        data = {"password": "test-password", "total": "1", "kinds": "short_answer"}
        files = [("files", ("week.txt", b"private lesson", "text/plain"))]
        question = {"prompt": "private question", "kind": "short_answer", "difficulty": "hard",
                    "accepted_answers": ["Java", "java"], "explanation": "private explanation"}
        cases = [
            (gemini_response([]), "returned 0 questions; 1 were requested"),
            (gemini_response([question]), "Accepted answers must be distinct"),
            (gemini_response([{**question, "kind": "private kind"}]), "invalid question 1 (kind)"),
            ({"status": "completed", "steps": []}, "invalid question response"),
        ]
        for result, expected in cases:
            with self.subTest(expected=expected), patch.object(exams, "generate_questions", return_value=result):
                response = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                                        data=data, files=files)
                self.assertEqual(response.status_code, 502)
                self.assertIn(expected, response.json()["detail"])
                self.assertNotIn("private", response.json()["detail"])
        with Session() as db:
            self.assertEqual(db.scalar(select(ExamQuestion)).prompt, "Existing")

    def test_gemini_http_failure_preserves_draft(self):
        _, pack = self.create_pack()
        with Session() as db:
            db.add(ExamQuestion(pack_id=pack, prompt="Existing", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.commit()
        error = urllib.error.HTTPError("https://example.test", 429, "Quota exceeded", {}, None)
        with patch("app.exam_generation.urllib.request.urlopen", side_effect=error):
            result = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                                  data={"password": "test-password", "multiple_choice": "0", "true_false": "1"},
                                  files=[("files", ("week.txt", b"material", "text/plain"))])
        self.assertEqual(result.status_code, 502)
        self.assertIn("429", result.json()["detail"])
        with Session() as db:
            self.assertEqual(db.scalar(select(ExamQuestion)).prompt, "Existing")
            self.assertEqual(db.scalar(select(ExamGenerationLog)).status, "failed")

    def test_upload_limit_handles_known_and_streamed_body_sizes(self):
        from app.main import app

        client = TestClient(app, raise_server_exceptions=True)
        try:
            response = client.post("/exams/packs/1/generate", headers={
                "X-User-Id": self.moderator, "Content-Length": str(27 * 1024 * 1024),
            })
            self.assertEqual(response.status_code, 413)

            def body():
                yield b'--test\r\nContent-Disposition: form-data; name="files"; filename="x.txt"\r\n\r\n'
                for _ in range(27):
                    yield b"x" * (1024 * 1024)
                yield b"\r\n--test--\r\n"

            response = client.post("/exams/packs/1/generate", headers={
                "X-User-Id": self.moderator, "Content-Type": "multipart/form-data; boundary=test",
            }, content=body())
            self.assertEqual(response.status_code, 413, response.text)
        finally:
            client.close()

    def test_startup_preserves_existing_legacy_socials(self):
        with Session() as db:
            social = Social(url="https://example.test", is_active=True, translations=[
                SocialTranslation(lang="en", title="Existing social", description="Kept"),
            ])
            db.add(social)
            db.commit()
            social_id = social.id

        real_inspector = inspect(engine)
        limited_inspector = MagicMock()
        limited_inspector.get_table_names.return_value = ["socials", "social_translations"]
        limited_inspector.get_columns.side_effect = real_inspector.get_columns
        path = Path(__file__).resolve().parents[1] / "app" / "db.py"
        spec = importlib.util.spec_from_file_location("legacy_db_startup_test", path)
        module = importlib.util.module_from_spec(spec)
        with patch("sqlalchemy.create_engine", return_value=engine), \
             patch("sqlalchemy.inspect", return_value=limited_inspector), \
             patch.dict(os.environ, {"DATABASE_URL": "postgresql://test:test@localhost/test"}):
            spec.loader.exec_module(module)
        with Session() as db:
            stored = db.get(Social, social_id)
            self.assertEqual(stored.translations[0].title, "Existing social")

    def test_seed_refuses_to_drop_legacy_socials(self):
        from app.seed import reset_database

        with Session() as db:
            social = Social(url="https://example.test", is_active=True, translations=[
                SocialTranslation(lang="en", title="Keep this", description=None),
            ])
            db.add(social)
            db.commit()
            social_id = social.id
        with self.assertRaisesRegex(RuntimeError, "legacy social tables"):
            reset_database()
        with Session() as db:
            self.assertEqual(db.get(Social, social_id).translations[0].title, "Keep this")

    def test_legacy_social_api_serves_existing_rows_and_manages_them(self):
        from app.main import app

        with Session() as db:
            program = db.get(Program, self.program_id)
            social = Social(
                url="https://example.test", is_active=True, program_id=program.id,
                institution_id=program.institution_id,
                translations=[SocialTranslation(lang="en", title="Old link", description="Still available")],
            )
            db.add(social)
            db.commit()
            social_id = social.id
        client = TestClient(app)
        try:
            response = client.get("/socials", headers={"X-User-Id": self.student})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), [{
                "id": social_id, "title": "Old link", "description": "Still available",
                "url": "https://example.test", "icon": None, "platform": None,
            }])
            self.assertEqual(client.get("/socials/manage", headers={"X-User-Id": self.student}).status_code, 403)
            created = client.post("/socials", headers={"X-User-Id": self.moderator}, json={
                "url": "https://example.test/new", "institution": "campus",
                "programs": ["it"], "years": [1],
                "translations": [{"lang": "en", "title": "New link"}],
            })
            self.assertEqual(created.status_code, 201, created.text)
            social_id = created.json()["id"]
            updated = client.patch(f"/socials/{social_id}", headers={"X-User-Id": self.moderator},
                                   json={"translations": [{"lang": "en", "title": "Updated"}]})
            self.assertEqual(updated.status_code, 200, updated.text)
            self.assertEqual(updated.json()["translations"][0]["title"], "Updated")
            deleted = client.delete(f"/socials/{social_id}", headers={"X-User-Id": self.moderator})
            self.assertEqual(deleted.status_code, 204, deleted.text)
        finally:
            client.close()

    def test_deleting_social_author_preserves_social(self):
        from app.main import app

        with Session() as db:
            social = Social(
                url="https://example.test", is_active=True, author_id=uuid.UUID(self.moderator),
                translations=[SocialTranslation(lang="en", title="Existing", description=None)],
            )
            db.add(social)
            db.commit()
            social_id = social.id
        client = TestClient(app)
        try:
            response = client.delete(f"/users/{self.moderator}", headers={"X-User-Id": self.moderator})
            self.assertEqual(response.status_code, 204, response.text)
        finally:
            client.close()
        with Session() as db:
            social = db.get(Social, social_id)
            self.assertIsNotNone(social)
            self.assertIsNone(social.author_id)
            self.assertEqual(social.translations[0].title, "Existing")

    def test_program_deletion_is_blocked_by_legacy_socials(self):
        from app.main import app

        with Session() as db:
            student = db.get(User, uuid.UUID(self.student))
            admin = User(program_id=self.program_id, enrollment_year=2025, role="admin")
            other = Program(institution_id=student.program.institution_id,
                            slug="other", name="Other", duration_years=3)
            db.add_all([admin, other])
            db.flush()
            db.add(Social(
                url="https://example.test", program_id=other.id, is_active=True,
                translations=[SocialTranslation(lang="en", title="Existing", description=None)],
            ))
            db.commit()
            admin_id = str(admin.id)
        client = TestClient(app)
        try:
            response = client.delete("/institutions/campus/programs/other", headers={"X-User-Id": admin_id})
            self.assertEqual(response.status_code, 409, response.text)
        finally:
            client.close()
        with Session() as db:
            self.assertEqual(db.scalar(select(Social)).translations[0].title, "Existing")

    def test_generation_does_not_overwrite_concurrent_review(self):
        _, pack = self.create_pack()
        with Session() as db:
            db.add(ExamQuestion(pack_id=pack, prompt="Original", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.commit()

        def generate(*_args):
            with Session() as db:
                question = db.scalar(select(ExamQuestion))
                question.prompt = "Reviewed while generating"
                db.commit()
            return gemini_response([{
                "prompt": "Generated", "kind": "true_false", "difficulty": "hard",
                "choices": ["True", "False"], "correct_index": 0, "explanation": "True.",
            }], {"total_input_tokens": 2, "total_output_tokens": 2})

        with patch.object(exams, "generate_questions", side_effect=generate):
            response = self.request("POST", f"/exams/packs/{pack}/generate", self.moderator,
                                    data={"password": "test-password", "multiple_choice": "0", "true_false": "1"},
                                    files=[("files", ("week.txt", b"material", "text/plain"))])
        self.assertEqual(response.status_code, 409, response.text)
        with Session() as db:
            self.assertEqual(db.scalar(select(ExamQuestion)).prompt, "Reviewed while generating")
            self.assertEqual(db.scalar(select(ExamGenerationLog)).status, "failed")

    def test_streak_resets_only_when_questions_are_outstanding(self):
        cls, pack_id = self.create_pack()
        now = datetime.now(timezone.utc)
        with Session() as db:
            user = db.get(User, uuid.UUID(self.student))
            pack = db.get(ExamPack, pack_id)
            pack.published = True
            pack.published_at = now - timedelta(days=4)
            db.add(ExamQuestion(pack_id=pack_id, prompt="Q?", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.add(ExamStreak(user_id=user.id, count=3, last_pass_day=(now - timedelta(days=3)).date()))
            db.commit()
        self.assertEqual(self.request("GET", "/exams/streak", self.student).json()["count"], 0)
        with Session() as db:
            pack = db.get(ExamPack, pack_id)
            pack.published = False
            db.commit()
        self.assertEqual(self.request("GET", "/exams/streak", self.student).json()["count"], 0)
        with Session() as db:
            streak = db.get(ExamStreak, uuid.UUID(self.student))
            streak.count = 3
            streak.last_pass_day = (now - timedelta(days=3)).date()
            db.commit()
        self.assertEqual(self.request("GET", "/exams/streak", self.student).json()["count"], 3)

    def test_deleting_pending_material_does_not_restore_expired_streak(self):
        _, pack_id = self.create_pack()
        now = datetime.now(timezone.utc)
        with Session() as db:
            user = db.get(User, uuid.UUID(self.student))
            pack = db.get(ExamPack, pack_id)
            pack.published = True
            pack.published_at = now - timedelta(days=4)
            db.add(ExamQuestion(pack_id=pack_id, prompt="Q?", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.add(ExamStreak(user_id=user.id, count=3, last_pass_day=(now - timedelta(days=3)).date()))
            db.commit()
        self.assertEqual(self.request("DELETE", f"/exams/packs/{pack_id}", self.moderator).status_code, 204)
        self.assertEqual(self.request("GET", "/exams/streak", self.student).json()["count"], 0)

    def test_changing_program_does_not_restore_expired_streak(self):
        _, pack_id = self.create_pack()
        now = datetime.now(timezone.utc)
        with Session() as db:
            user = db.get(User, uuid.UUID(self.student))
            db.add(Program(institution_id=user.program.institution_id, slug="other", name="Other", duration_years=3))
            pack = db.get(ExamPack, pack_id)
            pack.published = True
            pack.published_at = now - timedelta(days=4)
            db.add(ExamQuestion(pack_id=pack_id, prompt="Q?", kind="true_false", difficulty="hard",
                                choices_json='["Yes", "No"]', correct_index=0, explanation="Yes"))
            db.add(ExamStreak(user_id=user.id, count=3, last_pass_day=(now - timedelta(days=3)).date()))
            db.commit()
        response = self.request("PATCH", f"/users/{self.student}", self.student, json={"program": "other"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.request("GET", "/exams/streak", self.student).json()["count"], 0)


if __name__ == "__main__":
    unittest.main()
