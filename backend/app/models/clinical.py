from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field


class PatientDemographics(BaseModel):
    name: str
    age: int = Field(ge=0, le=150)
    sex: Optional[str] = None
    preferred_language: str = "English"


class ChiefComplaint(BaseModel):
    complaint: str
    duration: Optional[str] = None
    severity: Optional[int] = Field(default=None, ge=0, le=10)


class HPI(BaseModel):
    onset: Optional[str] = None
    location: Optional[str] = None
    character: Optional[str] = None
    radiation: Optional[str] = None
    aggravating_factors: list[str] = []
    relieving_factors: list[str] = []
    associated_symptoms: list[str] = []
    previous_episodes: Optional[str] = None


class MedicalHistory(BaseModel):
    conditions: list[str] = []
    surgeries: list[str] = []
    medications: list[str] = []
    allergies: list[str] = []


class FamilyHistory(BaseModel):
    # ``conditions`` is the flat list used by clinical validation. ``entries`` is the structured
    # profile (condition, yes/no/unknown, relatives); see services/profile_service.py.
    conditions: list[str] = []
    entries: list[dict] = []


class PersonalHistory(BaseModel):
    diet: Optional[str] = None
    sleep: Optional[str] = None
    activity: Optional[str] = None
    smoking: Optional[str] = None
    alcohol: Optional[str] = None
    tobacco: Optional[str] = None


# ---- request models for the persistent patient profile (validated again in the service) ----

class FamilyRelative(BaseModel):
    relative: Literal["father", "mother", "sibling", "grandparent", "other_relative"]
    age_at_diagnosis: Optional[int] = Field(default=None, ge=0, le=120)
    notes: Optional[str] = Field(default=None, max_length=500)


class FamilyHistoryEntry(BaseModel):
    condition: Literal["diabetes", "hypertension", "heart_disease", "cancer", "hereditary"]
    # "not_provided" clears an earlier answer; leaving a condition out of the request changes nothing.
    status: Literal["yes", "no", "unknown", "not_provided"]
    condition_name: Optional[str] = Field(default=None, max_length=120)
    relatives: list[FamilyRelative] = []
    notes: Optional[str] = Field(default=None, max_length=500)


class FamilyHistoryUpdate(BaseModel):
    entries: list[FamilyHistoryEntry] = Field(min_length=1, max_length=30)


class PersonalHabit(BaseModel):
    value: str = Field(max_length=30)
    type: Optional[str] = Field(default=None, max_length=500)
    duration: Optional[str] = Field(default=None, max_length=500)
    frequency: Optional[str] = Field(default=None, max_length=500)
    details: Optional[str] = Field(default=None, max_length=500)


class PersonalHistoryUpdate(BaseModel):
    diet: Optional[PersonalHabit] = None
    sleep: Optional[PersonalHabit] = None
    activity: Optional[PersonalHabit] = None
    smoking: Optional[PersonalHabit] = None
    alcohol: Optional[PersonalHabit] = None
    tobacco: Optional[PersonalHabit] = None


class ReviewOfSystems(BaseModel):
    positive_symptoms: list[str] = []
    negative_symptoms: list[str] = []


class RedFlag(BaseModel):
    detected: bool = False
    symptoms: list[str] = []
    priority: Optional[str] = None


class ClinicalHistory(BaseModel):
    patient: PatientDemographics
    chief_complaint: ChiefComplaint
    hpi: HPI = HPI()
    medical_history: MedicalHistory = MedicalHistory()
    family_history: FamilyHistory = FamilyHistory()
    personal_history: PersonalHistory = PersonalHistory()
    review_of_systems: ReviewOfSystems = ReviewOfSystems()
    red_flags: RedFlag = RedFlag()
    recorded_date: date = Field(default_factory=date.today)