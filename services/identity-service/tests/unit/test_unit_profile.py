"""Unit tests, component: profile and saved evidence (10)."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from factlens_common.schema import Base, User

from src.schemas.profile import UserProfileUpdateRequest
from src.schemas.saved_evidence import CollectionCreate, SavedEvidenceCreate, SavedEvidenceUpdate
from src.services import saved_evidence_service as module
from src.services.profile_service import ProfileService
from src.services.saved_evidence_service import SavedEvidenceService


@pytest.fixture()
def env():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, expire_on_commit=False)()
    user = User(email="a@example.com", password_hash="x")
    db.add(user)
    db.commit()
    yield ProfileService(db), SavedEvidenceService(db), user.id
    db.close()


def item(key="ev-1", **kw):
    return SavedEvidenceCreate(**{"client_key": key, "title": "t", **kw})


def test_first_read_creates_an_empty_profile(env):
    profiles, _, uid = env
    assert profiles.get_profile(uid).email == "a@example.com"


def test_unknown_user_is_not_found(env):
    with pytest.raises(HTTPException) as e:
        env[0].get_profile("missing")
    assert e.value.status_code == 404


def test_update_changes_only_the_given_fields(env):
    profiles, _, uid = env
    profiles.update_profile(uid, UserProfileUpdateRequest(phone="017", location="Khulna"))
    after = profiles.update_profile(uid, UserProfileUpdateRequest(location="Dhaka"))
    assert (after.phone, after.location) == ("017", "Dhaka")


def test_preferences_are_merged_not_replaced(env):
    profiles, _, uid = env
    profiles.update_profile(uid, UserProfileUpdateRequest(preferences={"theme": "dark"}))
    after = profiles.update_profile(uid, UserProfileUpdateRequest(preferences={"language": "bn"}))
    assert after.preferences == {"theme": "dark", "language": "bn"}


def test_role_cannot_be_edited_through_the_profile(env):
    profiles, _, uid = env
    request = UserProfileUpdateRequest(**{"full_name": "Karim", "role": "ROLE_ADMIN"})
    assert profiles.update_profile(uid, request).role != "ROLE_ADMIN"


def test_saved_items_are_listed_newest_first(env):
    _, saved, uid = env
    for key in ("a", "b", "c"):
        saved.save(uid, item(key))
    listed = saved.list_items(uid)
    assert len(listed) == 3
    assert [i.created_at for i in listed] == sorted((i.created_at for i in listed), reverse=True)


def test_saving_the_same_key_twice_keeps_one_item(env):
    _, saved, uid = env
    assert saved.save(uid, item()).id == saved.save(uid, item(title="changed")).id
    assert len(saved.list_items(uid)) == 1


def test_item_limit_is_enforced(env, monkeypatch):
    _, saved, uid = env
    monkeypatch.setattr(module, "MAX_ITEMS_PER_USER", 2)
    saved.save(uid, item("a"))
    saved.save(uid, item("b"))
    with pytest.raises(HTTPException) as e:
        saved.save(uid, item("c"))
    assert e.value.status_code == 409


def test_moving_an_item_creates_the_collection(env):
    _, saved, uid = env
    saved.save(uid, item())
    saved.update(uid, "ev-1", SavedEvidenceUpdate(collection="Exams"))
    assert [(c.name, c.count) for c in saved.list_collections(uid)] == [("Exams", 1)]


def test_unsafe_links_and_blank_names_are_rejected():
    with pytest.raises(ValidationError):
        item(url="javascript:alert(1)")
    with pytest.raises(ValidationError):
        CollectionCreate(name="   ")
