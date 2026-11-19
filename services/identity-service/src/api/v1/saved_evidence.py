"""
Saved evidence -- each user's own library, kept on the server so it follows
the account across browsers and devices.

Mounted under /profile/me so the existing gateway route to the identity
service already covers it.
"""

from typing import List

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...domain.models import User
from ...schemas.saved_evidence import (
    CollectionCreate,
    CollectionResponse,
    SavedEvidenceCreate,
    SavedEvidenceResponse,
    SavedEvidenceUpdate,
)
from ...services.saved_evidence_service import SavedEvidenceService
from ..deps import get_current_user

router = APIRouter(prefix="/profile/me", tags=["Saved Evidence"])


@router.get("/evidence", response_model=List[SavedEvidenceResponse])
def list_saved_evidence(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Everything the user has saved, newest first."""
    return SavedEvidenceService(db).list_items(str(current_user.id))


@router.post("/evidence", response_model=SavedEvidenceResponse, status_code=status.HTTP_201_CREATED)
def save_evidence(
    req: SavedEvidenceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Save an item. Saving the same client_key again returns the existing item."""
    return SavedEvidenceService(db).save(str(current_user.id), req)


@router.patch("/evidence/{key}", response_model=SavedEvidenceResponse)
def move_saved_evidence(
    key: str,
    req: SavedEvidenceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Move an item (by id or client_key) to a collection, or out of one."""
    return SavedEvidenceService(db).update(str(current_user.id), key, req)


@router.delete("/evidence/{key}", status_code=status.HTTP_204_NO_CONTENT)
def delete_saved_evidence(
    key: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove an item by id or client_key."""
    SavedEvidenceService(db).delete(str(current_user.id), key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/collections", response_model=List[CollectionResponse])
def list_collections(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return SavedEvidenceService(db).list_collections(str(current_user.id))


@router.post("/collections", response_model=CollectionResponse, status_code=status.HTTP_201_CREATED)
def create_collection(
    req: CollectionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a collection; creating an existing name returns it."""
    return SavedEvidenceService(db).create_collection(str(current_user.id), req.name)
