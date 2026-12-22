"""Authentication & student profile/settings endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from backend.auth import create_access_token, get_current_student, hash_password, verify_password
from backend.database import get_db
from backend.models import Student
from backend.schemas import LoginRequest, RegisterRequest, StudentProfile, TokenResponse, UpdateSettingsRequest

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    uname = payload.username.strip().lower()
    email = payload.email.strip().lower()
    existing = db.execute(select(Student).where(or_(Student.username == uname, Student.email == email))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username or email is already registered.")

    student = Student(
        username=uname,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        skill_level=payload.skill_level,
        explanation_style=payload.explanation_style,
        preferred_language=payload.preferred_language.lower().strip(),
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(student)
    db.commit()
    db.refresh(student)

    token = create_access_token(student.id, student.username)
    return TokenResponse(access_token=token, student=StudentProfile.model_validate(student))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    ident = payload.username_or_email.strip().lower()
    student = db.execute(select(Student).where(or_(Student.username == ident, Student.email == ident))).scalar_one_or_none()
    if not student or not verify_password(payload.password, student.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid username/email or password.")
    if not student.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    student.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(student)

    token = create_access_token(student.id, student.username)
    return TokenResponse(access_token=token, student=StudentProfile.model_validate(student))


@router.get("/me", response_model=StudentProfile)
def get_me(current_student: Student = Depends(get_current_student)):
    return StudentProfile.model_validate(current_student)


@router.patch("/settings", response_model=StudentProfile)
def update_settings(
    payload: UpdateSettingsRequest,
    current_student: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
):
    if payload.full_name is not None:
        current_student.full_name = payload.full_name.strip()
    if payload.skill_level is not None:
        current_student.skill_level = payload.skill_level
    if payload.explanation_style is not None:
        current_student.explanation_style = payload.explanation_style
    if payload.preferred_language is not None:
        current_student.preferred_language = payload.preferred_language.lower().strip()
    if payload.daily_goal_minutes is not None:
        current_student.daily_goal_minutes = payload.daily_goal_minutes

    db.commit()
    db.refresh(current_student)
    return StudentProfile.model_validate(current_student)
