from pydantic import BaseModel, ConfigDict, Field, field_validator
from typing import List, Optional


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_no: str
    question_type: str
    question: str
    options: Optional[List[str]] = None
    max_response: Optional[int] = None
    next_potential_question: List[str] = Field(
        ..., 
        description="List of next potential question numbers",
    )

    @field_validator("next_potential_question")
    @classmethod
    def check_unique_questions(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("next_potential_question must contain unique values")
        return value


class QuesTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: List[Question]
