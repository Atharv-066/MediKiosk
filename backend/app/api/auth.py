from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.services.demo_auth_service import (
    LoginError,
    get_current_identity,
    issue_demo_token,
    revoke_demo_token,
)

router = APIRouter(prefix="/api/v1/auth", tags=["Demo Authentication"])


class DemoLoginRequest(BaseModel):
    role: str
    identifier: str = Field(min_length=1, max_length=120)
    # Optional demonstration PIN (see docs/SECURITY_REVIEW.md). Not real identity verification.
    pin: str | None = Field(default=None, max_length=120)


@router.post("/demo-login")
def demo_login(request: DemoLoginRequest):
    """DEMONSTRATION sign-in for the patient, doctor and administrator portals."""
    role = request.role.strip().lower()
    identifier = request.identifier.strip()
    if role not in {"patient", "doctor", "admin"}:
        raise HTTPException(status_code=400, detail="Role must be patient, doctor or admin.")
    if not identifier:
        raise HTTPException(status_code=400, detail="An identifier is required.")
    try:
        return issue_demo_token(role, identifier, request.pin)
    except LoginError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/logout")
def demo_logout(identity: dict = Depends(get_current_identity)):
    revoke_demo_token(identity.get("token"))
    return {"message": "Signed out."}


@router.get("/me")
def current_identity(identity: dict = Depends(get_current_identity)):
    return {"role": identity["role"], "subject": identity["subject"]}
