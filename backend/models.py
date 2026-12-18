from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Enum
from sqlalchemy.orm import relationship
import enum
from database import Base

class ExerciseType(str, enum.Enum):
    WEIGHT = "weight"
    TIME = "time"

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    password_hash = Column(String, nullable=True)       # Nullable for Google OAuth users
    google_sub = Column(String, unique=True, nullable=True)
    weekly_target = Column(Integer, default=3, nullable=False)
    current_streak = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    exercises = relationship("ExerciseDefault", back_populates="user", cascade="all, delete-orphan")
    events = relationship("GymEvent", back_populates="user", cascade="all, delete-orphan")

class ExerciseDefault(Base):
    __tablename__ = "exercise_defaults"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    metric_type = Column(Enum(ExerciseType), default=ExerciseType.WEIGHT, nullable=False)
    default_value = Column(Float, nullable=False)       # kg for weight, seconds for time
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="exercises")

class GymEvent(Base):
    __tablename__ = "gym_events"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    notes = Column(String, default="")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="events")
    entries = relationship("GymEventEntry", back_populates="event", cascade="all, delete-orphan")

class GymEventEntry(Base):
    __tablename__ = "gym_event_entries"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("gym_events.id", ondelete="CASCADE"), nullable=False)
    exercise_id = Column(Integer, ForeignKey("exercise_defaults.id", ondelete="SET NULL"), nullable=True)
    exercise_name = Column(String, nullable=False)
    metric_type = Column(Enum(ExerciseType), nullable=False)
    value = Column(Float, nullable=False)
    was_pr_upgrade = Column(Boolean, default=False)

    event = relationship("GymEvent", back_populates="entries")