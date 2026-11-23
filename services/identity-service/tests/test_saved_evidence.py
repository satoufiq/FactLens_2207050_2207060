"""Saved evidence API: per-user, idempotent, addressed by id or client key."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from factlens_common.schema import Base, User

from src.api.deps import get_current_user
from src.api.v1.saved_evidence import router
from src.core.database import get_db


@pytest.fixture()
def env():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    db = Session()
    alice = User(email="alice@example.com", password_hash="x", role="ROLE_USER")
    bob = User(email="bob@example.com", password_hash="x", role="ROLE_USER")
    db.add_all([alice, bob])
    db.commit()

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: db
    current = {"user": alice}
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    yield TestClient(app), current, alice, bob
    db.close()


ITEM = {
    "client_key": "ev-FL-ABC123",
    "scan_id": "FL-ABC123",
    "item_type": "SCAM_SIGNAL",
    "title": "Prize message",
    "description": "High risk: asks for a processing fee.",
    "relationship": "RISK_INDICATOR",
    "source_name": "ScamNet-BN",
    "confidence": 99.3,
}


def test_save_list_and_idempotent_resave(env):
    client, *_ = env
    first = client.post("/api/v1/profile/me/evidence", json=ITEM)
    assert first.status_code == 201
    again = client.post("/api/v1/profile/me/evidence", json=ITEM)
    assert again.json()["id"] == first.json()["id"], "saving twice must not duplicate"

    items = client.get("/api/v1/profile/me/evidence").json()
    assert len(items) == 1
    assert items[0]["relationship"] == "RISK_INDICATOR"
    assert items[0]["item_type"] == "SCAM_SIGNAL"


def test_items_are_private_to_their_owner(env):
    client, current, alice, bob = env
    client.post("/api/v1/profile/me/evidence", json=ITEM)

    current["user"] = bob
    assert client.get("/api/v1/profile/me/evidence").json() == []
    assert client.delete(f"/api/v1/profile/me/evidence/{ITEM['client_key']}").status_code == 404

    current["user"] = alice
    assert len(client.get("/api/v1/profile/me/evidence").json()) == 1


def test_delete_by_client_key_or_id(env):
    client, *_ = env
    saved = client.post("/api/v1/profile/me/evidence", json=ITEM).json()
    assert client.delete(f"/api/v1/profile/me/evidence/{ITEM['client_key']}").status_code == 204
    assert client.get("/api/v1/profile/me/evidence").json() == []

    saved = client.post("/api/v1/profile/me/evidence", json=ITEM).json()
    assert client.delete(f"/api/v1/profile/me/evidence/{saved['id']}").status_code == 204


def test_collections_are_created_on_move_and_counted(env):
    client, *_ = env
    client.post("/api/v1/profile/me/collections", json={"name": "Bank scams"})
    client.post("/api/v1/profile/me/collections", json={"name": "Bank scams"})  # idempotent
    client.post("/api/v1/profile/me/evidence", json=ITEM)

    moved = client.patch(
        f"/api/v1/profile/me/evidence/{ITEM['client_key']}", json={"collection": "Exam rumours"}
    )
    assert moved.status_code == 200 and moved.json()["collection"] == "Exam rumours"

    cols = {c["name"]: c["count"] for c in client.get("/api/v1/profile/me/collections").json()}
    assert cols == {"Bank scams": 0, "Exam rumours": 1}


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "data:text/html,hi", "ftp://x"])
def test_only_http_links_are_stored(env, bad):
    client, *_ = env
    response = client.post("/api/v1/profile/me/evidence", json={**ITEM, "url": bad})
    assert response.status_code == 422


def test_blank_collection_name_is_rejected(env):
    client, *_ = env
    assert client.post("/api/v1/profile/me/collections", json={"name": "   "}).status_code == 422
