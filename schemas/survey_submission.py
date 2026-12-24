
from typing import Any

from pydantic import BaseModel, EmailStr, Field


class AnswerItem(BaseModel):
    question_no: str
    answer: Any


class SurveySubmission(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    age: int = Field(gt=0, le=120)
    gender: str = Field(min_length=1, max_length=50)
    email: EmailStr
    answers: list[AnswerItem]
