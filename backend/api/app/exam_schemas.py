from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class ExamClassDates(BaseModel):
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_dates(self):
        if (self.start_date is None) != (self.end_date is None):
            raise ValueError("Both start and end dates are required")
        if self.start_date is not None and self.end_date is not None and self.start_date > self.end_date:
            raise ValueError("End date must be on or after start date")
        return self


class ExamClassIn(ExamClassDates):
    program_id: int = Field(gt=0)
    year: int = Field(gt=0, le=20)
    term: Literal[1, 2]
    name: str = Field(min_length=1, max_length=200)
    academic_year_start: int | None = Field(default=None, ge=1900, le=9998)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value


class ExamPackIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sort_order: int | None = Field(default=None, ge=0, le=10000)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value


QUESTION_KINDS = ("multiple_choice", "multi_select", "true_false", "short_answer")
LEGACY_KINDS = ("multiple_choice", "true_false")


class ExamQuestionIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=5000)
    kind: Literal["multiple_choice", "multi_select", "true_false", "short_answer"]
    difficulty: Literal["easy", "medium", "hard"]
    choices: list[str] = Field(default_factory=list, max_length=6)
    correct_index: int = Field(default=0, ge=0)
    correct_indexes: list[int] = Field(default_factory=list, max_length=6)
    accepted_answers: list[str] = Field(default_factory=list, max_length=10)
    diagram_svg: str | None = Field(default=None, max_length=20_000)
    explanation: str = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def validate_question(self):
        self.prompt = self.prompt.strip()
        self.explanation = self.explanation.strip()
        self.choices = [choice.strip() for choice in self.choices]
        if not self.prompt or not self.explanation or any(not choice or len(choice) > 2000 for choice in self.choices):
            raise ValueError("Question, explanation and choices must not be blank")
        if len(set(choice.casefold() for choice in self.choices)) != len(self.choices):
            raise ValueError("Choices must be distinct")
        if self.kind == "short_answer":
            if self.choices:
                raise ValueError("Typed-answer questions have no choices")
            answers = [" ".join(answer.split()) for answer in self.accepted_answers]
            if not answers or any(not answer or len(answer) > 200 for answer in answers):
                raise ValueError("Provide at least one accepted answer")
            if len({normalize_answer(answer) for answer in answers}) != len(answers):
                raise ValueError("Accepted answers must be distinct")
            self.accepted_answers = answers
            self.correct_indexes = []
            self.correct_index = 0
            return self
        self.accepted_answers = []
        if not 2 <= len(self.choices) <= 6:
            raise ValueError("Questions need between two and six choices")
        if self.kind == "multi_select":
            indexes = sorted(set(self.correct_indexes))
            if len(self.choices) < 3 or not 1 <= len(indexes) < len(self.choices) or indexes[-1] >= len(self.choices):
                raise ValueError("Select-all questions need three or more choices with a valid set of correct ones")
            self.correct_indexes = indexes
            self.correct_index = indexes[0]
            return self
        self.correct_indexes = []
        if self.correct_index >= len(self.choices):
            raise ValueError("Correct answer must refer to a choice")
        if self.kind == "true_false" and len(self.choices) != 2:
            raise ValueError("True/false questions must have two choices")
        return self


def normalize_answer(value: str) -> str:
    value = " ".join(value.casefold().split()).strip(" .!?;,")
    try:
        number = float(value.replace(",", "."))
    except ValueError:
        return value
    return str(int(number)) if number.is_integer() and abs(number) < 1e15 else repr(number)


class ExamAnswerIn(BaseModel):
    choice_index: int | None = Field(default=None, ge=0, le=5)
    choice_indexes: list[int] | None = Field(default=None, max_length=6)
    text: str | None = Field(default=None, max_length=500)


class ExamQuestionReview(ExamQuestionIn):
    id: int | None = Field(default=None, gt=0)


class ExamGenerateIn(BaseModel):
    multiple_choice: int = Field(default=0, ge=0, le=30)
    true_false: int = Field(default=0, ge=0, le=30)

    @model_validator(mode="after")
    def validate_total(self):
        if not 1 <= self.multiple_choice + self.true_false <= 30:
            raise ValueError("Select between 1 and 30 questions")
        return self


class ExamAutoGenerateIn(BaseModel):
    total: int = Field(ge=1, le=30)
    kinds: list[Literal["multiple_choice", "multi_select", "true_false", "short_answer"]] = Field(
        default_factory=lambda: list(QUESTION_KINDS), min_length=1)
    instructions: str = Field(default="", max_length=2000)
    diagrams: bool = True

    @field_validator("instructions")
    @classmethod
    def strip_instructions(cls, value: str) -> str:
        return value.strip()
