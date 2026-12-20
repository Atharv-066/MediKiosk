from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.services.demo_auth_service import get_current_identity
from app.services.translation_service import translate_text


router = APIRouter(
    prefix="/api/v1/translation",
    tags=["Translation"],
)


class TranslationRequest(BaseModel):
    text: str = Field(max_length=5000)
    target_language: str = Field(max_length=60)


@router.post("/translate")
def translate(
    request: TranslationRequest,
    identity: dict = Depends(get_current_identity),
):
    translated = translate_text(
        text=request.text,
        target_language=request.target_language,
    )

    return {
        "original": request.text,
        "translated": translated,
        "target_language": request.target_language,
    }
