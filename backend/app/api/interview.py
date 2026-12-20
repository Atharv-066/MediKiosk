from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.services.demo_auth_service import get_current_identity
from app.services.interview_engine import get_next_question


router = APIRouter(
    prefix="/api/v1/interview",
    tags=["Adaptive Interview"],
)


class NextQuestionRequest(BaseModel):
    complaint: str = Field(max_length=2000)
    answers: dict[str, Any] = Field(default_factory=dict)


@router.post("/next-question")
def next_question(
    request: NextQuestionRequest,
    identity: dict = Depends(get_current_identity),
):
    result = get_next_question(
        complaint=request.complaint,
        answers=request.answers,
    )

    return result
