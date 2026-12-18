import os
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, Depends, HTTPException, Header, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from passlib.context import CryptContext
from jose import jwt, JWTError
from google.oauth2 import id_token as google_id_token
from google.auth.transport import requests as google_requests
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

from database import engine, Base, get_db
from models import User, ExerciseDefault, GymEvent, GymEventEntry, ExerciseType
from schemas import (
    UserRegister, UserLogin, GoogleAuthPayload,
    ExerciseCreate, ExerciseOut, GymEventCreate, TargetUpdate
)
from metrics import (
    GYM_EVENTS_TOTAL, EXERCISE_PR_UPGRADES_TOTAL,
    WEEKLY_SESSIONS_COMPLETED, WEEKLY_TARGET,
    WEEKLY_STREAK, EXERCISE_CURRENT_DEFAULT
)

app = FastAPI(title="AlFitRon API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Lock this down to your domain in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SECRET_KEY = os.getenv("JWT_SECRET", "change-me-in-production")
ALGORITHM = "HS256"
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

@app.on_event("startup")
async def on_startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

def create_token(user_id: int) -> str:
    payload = {"sub": str(user_id), "exp": datetime.now(timezone.utc) + timedelta(days=7)}
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user(
    authorization: str = Header(...),
    db: AsyncSession = Depends(get_db)
) -> User:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid auth header")
    token = authorization.split(" ")[1]
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload.get("sub"))
    except (JWTError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid token")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user

def start_of_current_week() -> datetime:
    now = datetime.now(timezone.utc)
    days_since_sunday = (now.weekday() + 1) % 7
    return (now - timedelta(days=days_since_sunday)).replace(hour=0, minute=0, second=0, microsecond=0)
# --- Auth Endpoints ---

@app.post("/auth/register")
async def register(data: UserRegister, db: AsyncSession = Depends(get_db)):
    exists = await db.execute(select(User).where(User.email == data.email))
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(
        name=data.name,
        email=data.email,
        password_hash=pwd_context.hash(data.password),
        weekly_target=3
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return {"access_token": create_token(user.id), "user": {"id": user.id, "name": user.name, "email": user.email}}

@app.post("/auth/login")
async def login(data: UserLogin, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == data.email))
    user = result.scalar_one_or_none()
    if not user or not user.password_hash or not pwd_context.verify(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    return {"access_token": create_token(user.id), "user": {"id": user.id, "name": user.name, "email": user.email}}

@app.post("/auth/google")
async def google_login(payload: GoogleAuthPayload, db: AsyncSession = Depends(get_db)):
    try:
        info = google_id_token.verify_oauth2_token(
            payload.id_token,
            google_requests.Request(),
            GOOGLE_CLIENT_ID
        )
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid Google token")

    email = info["email"]
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if not user:
        user = User(
            name=info.get("name", email.split("@")[0]),
            email=email,
            google_sub=info["sub"],
            weekly_target=3
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

    return {"access_token": create_token(user.id), "user": {"id": user.id, "name": user.name, "email": user.email}}

# --- Dashboard & Target ---

@app.get("/dashboard")
async def get_dashboard(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    week_start = start_of_current_week()
    events_res = await db.execute(
        select(GymEvent).where(GymEvent.user_id == user.id, GymEvent.created_at >= week_start)
    )
    weekly_completed = len(events_res.scalars().all())
    approved = weekly_completed >= user.weekly_target

    WEEKLY_SESSIONS_COMPLETED.labels(user_id=str(user.id)).set(weekly_completed)
    WEEKLY_TARGET.labels(user_id=str(user.id)).set(user.weekly_target)
    WEEKLY_STREAK.labels(user_id=str(user.id)).set(user.current_streak)

    return {
        "weekly_target": user.weekly_target,
        "weekly_completed": weekly_completed,
        "approved": approved,
        "current_streak": user.current_streak
    }

@app.put("/target")
async def update_target(data: TargetUpdate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if data.weekly_target < 1 or data.weekly_target > 7:
        raise HTTPException(status_code=400, detail="Weekly target must be between 1 and 7")
    user.weekly_target = data.weekly_target
    await db.commit()
    WEEKLY_TARGET.labels(user_id=str(user.id)).set(user.weekly_target)
    return {"weekly_target": user.weekly_target}

# --- Exercises ---

@app.get("/exercises", response_model=list[ExerciseOut])
async def list_exercises(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(ExerciseDefault).where(ExerciseDefault.user_id == user.id))
    return res.scalars().all()

@app.post("/exercises", response_model=ExerciseOut)
async def create_exercise(data: ExerciseCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ex = ExerciseDefault(
        user_id=user.id,
        name=data.name,
        metric_type=data.metric_type,
        default_value=data.default_value
    )
    db.add(ex)
    await db.commit()
    await db.refresh(ex)

    EXERCISE_CURRENT_DEFAULT.labels(
        user_id=str(user.id), exercise_name=ex.name, metric_type=ex.metric_type.value
    ).set(ex.default_value)
    return ex

# --- Gym Events (with Automatic PR Default Upgrades) ---

@app.post("/events")
async def log_gym_event(data: GymEventCreate, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    event = GymEvent(user_id=user.id, notes=data.notes or "")
    db.add(event)
    await db.flush()

    upgrades = []
    for item in data.entries:
        ex_res = await db.execute(
            select(ExerciseDefault).where(ExerciseDefault.id == item.exercise_id, ExerciseDefault.user_id == user.id)
        )
        ex = ex_res.scalar_one_or_none()
        if not ex:
            continue

        is_pr = item.value > ex.default_value
        if is_pr:
            ex.default_value = item.value
            ex.updated_at = datetime.now(timezone.utc)
            upgrades.append({"exercise": ex.name, "new_default": item.value})

            EXERCISE_PR_UPGRADES_TOTAL.labels(
                user_id=str(user.id), exercise_name=ex.name, metric_type=ex.metric_type.value
            ).inc()
            EXERCISE_CURRENT_DEFAULT.labels(
                user_id=str(user.id), exercise_name=ex.name, metric_type=ex.metric_type.value
            ).set(ex.default_value)

        entry = GymEventEntry(
            event_id=event.id,
            exercise_id=ex.id,
            exercise_name=ex.name,
            metric_type=ex.metric_type,
            value=item.value,
            was_pr_upgrade=is_pr
        )
        db.add(entry)

    # Check if this event just fulfilled the weekly target
    week_start = start_of_current_week()
    events_res = await db.execute(
        select(GymEvent).where(GymEvent.user_id == user.id, GymEvent.created_at >= week_start)
    )
    weekly_completed = len(events_res.scalars().all())
    if weekly_completed == user.weekly_target:
        user.current_streak += 1

    await db.commit()

    GYM_EVENTS_TOTAL.labels(user_id=str(user.id)).inc()
    WEEKLY_SESSIONS_COMPLETED.labels(user_id=str(user.id)).set(weekly_completed)
    WEEKLY_STREAK.labels(user_id=str(user.id)).set(user.current_streak)

    return {
        "event_id": event.id,
        "weekly_completed": weekly_completed,
        "approved": weekly_completed >= user.weekly_target,
        "current_streak": user.current_streak,
        "upgrades": upgrades
    }

@app.get("/events")
async def list_gym_events(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    events_res = await db.execute(
        select(GymEvent)
        .where(GymEvent.user_id == user.id)
        .order_by(GymEvent.created_at.desc())
    )
    events = events_res.scalars().all()

    response = []
    for event in events:
        entries_res = await db.execute(
            select(GymEventEntry).where(GymEventEntry.event_id == event.id)
        )
        entries = entries_res.scalars().all()
        response.append({
            "id": event.id,
            "date": event.created_at.strftime("%Y-%m-%d"),
            "note": event.notes or "",
            "entries": [
                {
                    "name": entry.exercise_name,
                    "type": entry.metric_type.value,
                    "value": entry.value,
                    "isPR": bool(entry.was_pr_upgrade),
                }
                for entry in entries
            ],
        })
    return response


@app.delete("/events/{event_id}")
async def delete_gym_event(
    event_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    event_res = await db.execute(
        select(GymEvent).where(GymEvent.id == event_id, GymEvent.user_id == user.id)
    )
    event = event_res.scalar_one_or_none()
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    entries_res = await db.execute(
        select(GymEventEntry).where(GymEventEntry.event_id == event.id)
    )
    for entry in entries_res.scalars().all():
        await db.delete(entry)

    await db.delete(event)
    await db.commit()
    return {"deleted": event_id}

# --- Prometheus Scrape Endpoint ---

@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)