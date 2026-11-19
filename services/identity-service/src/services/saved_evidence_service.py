"""
A user's saved evidence and collections.

Saving is idempotent on the page's own key (``client_key``), so a double click
or a retry never creates duplicates. An item is addressed by its id or its
client key -- the result pages only know the latter.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from factlens_common.schema import EvidenceCollection, SavedEvidence

from ..schemas.saved_evidence import (
    CollectionResponse,
    SavedEvidenceCreate,
    SavedEvidenceResponse,
    SavedEvidenceUpdate,
)

#: Upper bound per user, so one account cannot grow the table without limit.
MAX_ITEMS_PER_USER = 1000
MAX_COLLECTIONS_PER_USER = 100


def _to_response(item: SavedEvidence) -> SavedEvidenceResponse:
    return SavedEvidenceResponse(
        id=item.id,
        client_key=item.client_key,
        scan_id=item.scan_id,
        item_type=item.item_type,
        title=item.title,
        title_bn=item.title_bn,
        description=item.description,
        description_bn=item.description_bn,
        relationship=item.relationship_label,
        source_name=item.source_name,
        source_type=item.source_type,
        url=item.url,
        confidence=item.confidence,
        collection=item.collection,
        created_at=item.created_at,
    )


class SavedEvidenceService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # -- items -------------------------------------------------------------

    def list_items(self, user_id: str) -> List[SavedEvidenceResponse]:
        rows = (
            self.db.query(SavedEvidence)
            .filter(SavedEvidence.user_id == user_id)
            .order_by(SavedEvidence.created_at.desc())
            .all()
        )
        return [_to_response(r) for r in rows]

    def _find(self, user_id: str, key: str) -> Optional[SavedEvidence]:
        return (
            self.db.query(SavedEvidence)
            .filter(
                SavedEvidence.user_id == user_id,
                or_(SavedEvidence.id == key, SavedEvidence.client_key == key),
            )
            .one_or_none()
        )

    def save(self, user_id: str, req: SavedEvidenceCreate) -> SavedEvidenceResponse:
        existing = self._find(user_id, req.client_key)
        if existing is not None:
            return _to_response(existing)

        count = self.db.query(func.count(SavedEvidence.id)).filter(SavedEvidence.user_id == user_id).scalar()
        if count >= MAX_ITEMS_PER_USER:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"You can keep up to {MAX_ITEMS_PER_USER} saved items. Remove some to save more.",
            )

        if req.collection:
            self._ensure_collection(user_id, req.collection)

        item = SavedEvidence(
            user_id=user_id,
            client_key=req.client_key,
            scan_id=req.scan_id,
            item_type=req.item_type,
            title=req.title,
            title_bn=req.title_bn,
            description=req.description,
            description_bn=req.description_bn,
            relationship_label=req.relationship,
            source_name=req.source_name,
            source_type=req.source_type,
            url=req.url,
            confidence=req.confidence,
            collection=req.collection,
        )
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return _to_response(item)

    def update(self, user_id: str, key: str, req: SavedEvidenceUpdate) -> SavedEvidenceResponse:
        item = self._find(user_id, key)
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved item not found.")
        if req.collection:
            self._ensure_collection(user_id, req.collection)
        item.collection = req.collection or None
        self.db.commit()
        self.db.refresh(item)
        return _to_response(item)

    def delete(self, user_id: str, key: str) -> None:
        item = self._find(user_id, key)
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved item not found.")
        self.db.delete(item)
        self.db.commit()

    # -- collections -------------------------------------------------------

    def _ensure_collection(self, user_id: str, name: str) -> EvidenceCollection:
        name = name.strip()
        existing = (
            self.db.query(EvidenceCollection)
            .filter(EvidenceCollection.user_id == user_id, EvidenceCollection.name == name)
            .one_or_none()
        )
        if existing is not None:
            return existing
        count = (
            self.db.query(func.count(EvidenceCollection.id))
            .filter(EvidenceCollection.user_id == user_id)
            .scalar()
        )
        if count >= MAX_COLLECTIONS_PER_USER:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"You can have up to {MAX_COLLECTIONS_PER_USER} collections.",
            )
        collection = EvidenceCollection(user_id=user_id, name=name)
        self.db.add(collection)
        self.db.flush()
        return collection

    def list_collections(self, user_id: str) -> List[CollectionResponse]:
        counts: Dict[str, int] = dict(
            self.db.query(SavedEvidence.collection, func.count(SavedEvidence.id))
            .filter(SavedEvidence.user_id == user_id, SavedEvidence.collection.isnot(None))
            .group_by(SavedEvidence.collection)
            .all()
        )
        rows = (
            self.db.query(EvidenceCollection)
            .filter(EvidenceCollection.user_id == user_id)
            .order_by(EvidenceCollection.created_at.asc())
            .all()
        )
        return [
            CollectionResponse(id=r.id, name=r.name, count=counts.get(r.name, 0), created_at=r.created_at)
            for r in rows
        ]

    def create_collection(self, user_id: str, name: str) -> CollectionResponse:
        collection = self._ensure_collection(user_id, name)
        self.db.commit()
        self.db.refresh(collection)
        count = (
            self.db.query(func.count(SavedEvidence.id))
            .filter(SavedEvidence.user_id == user_id, SavedEvidence.collection == collection.name)
            .scalar()
        )
        return CollectionResponse(
            id=collection.id, name=collection.name, count=count, created_at=collection.created_at
        )
