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


class ExamClassSchedule(ExamClassDates):
    start_date: date
    end_date: date


class ExamClassAcademicYear(BaseModel):
    academic_year_start: int = Field(ge=1900, le=9998)


class ExamPackIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sort_order: int = Field(default=0, ge=0, le=10000)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value


class ExamQuestionIn(BaseModel):
    prompt: str = Field(min_length=1, max_length=5000)
    kind: Literal["multiple_choice", "true_false"]
    difficulty: Literal["easy", "medium", "hard"]
    choices: list[str] = Field(min_length=2, max_length=6)
    correct_index: int = Field(ge=0)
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
        if self.correct_index >= len(self.choices):
            raise ValueError("Correct answer must refer to a choice")
        if self.kind == "true_false" and len(self.choices) != 2:
            raise ValueError("True/false questions must have two choices")
        return self


class ExamAnswerIn(BaseModel):
    choice_index: int = Field(ge=0, le=5)


class ExamQuestionReview(ExamQuestionIn):
    id: int = Field(gt=0)


class ExamGenerateIn(BaseModel):
    multiple_choice: int = Field(default=0, ge=0, le=30)
    true_false: int = Field(default=0, ge=0, le=30)

    @model_validator(mode="after")
    def validate_total(self):
        if not 1 <= self.multiple_choice + self.true_false <= 30:
            raise ValueError("Select between 1 and 30 questions")
        return self
