"""Unit tests, component: scan lifecycle (10)."""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from factlens_common.lifecycle import ScanStatus, ScanType, can_transition
from factlens_common.modelruns import record_raw_run
from factlens_common.scanflow import DegradationLog, LifecycleError, ScanLifecycle, ScanOutcome
from factlens_common.schema import Base, ModelRun


@pytest.fixture()
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


@pytest.fixture()
def flow(db):
    return ScanLifecycle(db)


def started(flow):
    scan = flow.accept(ScanType.SCAM, input_text="hello")
    flow.begin(scan.id)
    return scan


OUTCOME = ScanOutcome(result="LOW_RISK", confidence=0.9, summary="ok")


def test_accept_writes_a_pending_scan(flow):
    assert flow.accept(ScanType.RUMOR, input_text="x").status == "PENDING"


def test_begin_moves_to_processing_and_stamps_the_start(flow):
    scan = flow.begin(flow.accept(ScanType.RUMOR, input_text="x").id)
    assert scan.status == "PROCESSING" and scan.started_at is not None


def test_complete_stores_the_result(flow):
    scan = flow.complete(started(flow).id, OUTCOME)
    assert (scan.status, scan.result.result, scan.result.confidence) == ("COMPLETED", "LOW_RISK", 0.9)


def test_settle_is_partial_when_something_was_missing(flow):
    log = DegradationLog()
    log.add_model_unavailable("ScamNet-BN", "not loaded")
    scan = flow.settle(started(flow).id, OUTCOME, log)
    assert scan.status == "PARTIAL" and scan.degraded_reason[0]["component"] == "ScamNet-BN"


def test_settle_is_complete_when_nothing_was_missing(flow):
    assert flow.settle(started(flow).id, OUTCOME, DegradationLog()).status == "COMPLETED"


def test_fail_never_reads_as_a_verdict(flow):
    scan = flow.fail(started(flow).id, "boom")
    assert scan.status == "FAILED" and scan.result.result == "UNABLE_TO_ANALYZE"


def test_timeout_is_retryable_and_distinct_from_failed(flow):
    scan = flow.timeout(started(flow).id, 10)
    assert scan.status == "TIMEOUT"
    assert ScanStatus.TIMEOUT.is_retryable and not ScanStatus.FAILED.is_retryable


def test_a_finished_scan_cannot_be_reopened(flow):
    scan = flow.complete(started(flow).id, OUTCOME)
    with pytest.raises(LifecycleError):
        flow.begin(scan.id)
    assert not can_transition(ScanStatus.COMPLETED, ScanStatus.PROCESSING)


def test_unknown_scan_is_an_error(flow):
    with pytest.raises(LifecycleError):
        flow.begin("FL-MISSING")


def test_model_runs_record_even_a_missing_model(db, flow):
    scan = started(flow)
    record_raw_run(db, scan.id, "imageauth", "unloaded", "UNAVAILABLE", error_message="no weights")
    db.commit()
    row = db.query(ModelRun).one()
    assert (row.status, row.raw_output, row.error_message) == ("UNAVAILABLE", None, "no weights")
