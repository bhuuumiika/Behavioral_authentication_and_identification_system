"""User management endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_internal_api_key
from app.api.schemas import UserCreateRequest, UserResponse
from app.repositories.user_repository import UserRepository

router = APIRouter(prefix="/api/users", tags=["users"], dependencies=[Depends(require_internal_api_key)])


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreateRequest, db: Session = Depends(get_db)) -> UserResponse:
    repo = UserRepository(db)
    if repo.get_by_username(payload.username) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Username '{payload.username}' is already enrolled.",
        )
    user = repo.create(username=payload.username, full_name=payload.full_name, email=payload.email)
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


@router.get("", response_model=list[UserResponse])
def list_users(db: Session = Depends(get_db)) -> list[UserResponse]:
    repo = UserRepository(db)
    return [UserResponse.model_validate(u) for u in repo.list()]


@router.get("/{user_id}", response_model=UserResponse)
def get_user(user_id: int, db: Session = Depends(get_db)) -> UserResponse:
    repo = UserRepository(db)
    user = repo.get(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return UserResponse.model_validate(user)
