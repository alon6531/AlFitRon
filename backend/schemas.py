from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, EmailStr
from models import ExerciseType

class UserRegister(BaseModel):
    name: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class GoogleAuthPayload(BaseModel):
    id_token: str

class ExerciseCreate(BaseModel):
    name: str
    metric_type: ExerciseType = ExerciseType.WEIGHT
    default_value: float

class ExerciseOut(ExerciseCreate):
    id: int
    updated_at: datetime

    class Config:
        from_attributes = True

class EventEntryCreate(BaseModel):
    exercise_id: int
    value: float

class GymEventCreate(BaseModel):
    notes: Optional[str] = ""
    entries: List[EventEntryCreate]

class TargetUpdate(BaseModel):
    weekly_target: int