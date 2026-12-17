from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, PlainSerializer

Source = Literal["orders", "events", "bank"]
SourceLabel = Literal["SYNTHETIC_DEMO", "USER_PROVIDED", "TEST_MODE"]
PayoutStatus = Literal["MATCHED", "DIFFERENCE", "UNMATCHED", "AMBIGUOUS", "INCOMPLETE_DATA", "REVIEW_REQUIRED"]
JS_SAFE_INTEGER = 2**53 - 1


def serialize_minor(value: int) -> int | str:
    return value if abs(value) <= JS_SAFE_INTEGER else str(value)


def serialize_numbers(value):
    if isinstance(value, dict):
        return {key: serialize_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [serialize_numbers(item) for item in value]
    if type(value) is int:
        return serialize_minor(value)
    return value


Minor = Annotated[int, PlainSerializer(serialize_minor, return_type=int | str, when_used="json")]
SafeNumbers = Annotated[dict, PlainSerializer(serialize_numbers, return_type=dict, when_used="json")]


class MerchantCreate(BaseModel):
    ref: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    source_label: Literal["USER_PROVIDED", "TEST_MODE"] = "USER_PROVIDED"


class MerchantUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")


class Merchant(MerchantUpdate):
    id: int
    ref: str
    source_label: SourceLabel


class Import(BaseModel):
    id: int
    filename: str
    source: Source
    schema_version: int
    sha256: str
    status: str
    total_rows: int
    invalid_rows: int
    duplicate_rows: int
    conflict_rows: int
    file_error: str | None = None
    job_id: int
    created_at: datetime


class StagedRow(BaseModel):
    row_number: int
    line_start: int
    line_end: int
    raw: dict
    outcome: str
    error: str | None
    record_id: int | None


class SnapshotCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120, pattern=r"\S")
    import_ids: list[int] = Field(min_length=1, max_length=100)
    accept_incomplete: bool = False
    review_note: str | None = Field(default=None, max_length=2000)


class Snapshot(BaseModel):
    id: int
    label: str
    source_label: SourceLabel
    incomplete: bool
    review_note: str | None = None
    created_at: datetime
    run_id: int | None = None


class SnapshotDetail(Snapshot):
    import_ids: list[int]


class Job(BaseModel):
    id: int
    kind: str
    state: str
    attempts: int
    processed: int
    total: int | None
    started_at: datetime | None
    finished_at: datetime | None
    result: dict | None
    error_code: str | None
    error_message: str | None


class Overview(BaseModel):
    payout_count: int
    matched_count: int
    case_count: int
    difference_minor: Minor
    expected_minor: Minor
    bank_minor: Minor


class Payout(BaseModel):
    payout_id: str
    currency: str
    expected_minor: Minor
    bank_minor: Minor | None
    difference_minor: Minor | None
    status: PayoutStatus
    rationale: str
    event_at: datetime


class Record(BaseModel):
    id: int
    business_id: str
    amount_minor: Minor
    currency: str
    occurred_at: datetime
    event_type: str | None
    import_id: int
    filename: str
    sha256: str
    uploaded_at: datetime
    row_number: int
    line_start: int
    line_end: int
    raw: dict


class MovementGroup(BaseModel):
    event_type: str
    amount_minor: Minor
    record_count: int


class PayoutDetail(Payout):
    run_id: int
    snapshot_id: int
    source_label: SourceLabel
    incomplete: bool
    rule_version: str
    case_id: int | None
    evidence_bundle_id: int
    events: list[Record]
    bank: list[Record]
    groups: list[MovementGroup]


class Case(BaseModel):
    id: int
    run_id: int
    kind: str
    subject_ref: str
    status: str
    summary: str
    created_at: datetime


class NoteCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000, pattern=r"\S")


class Note(NoteCreate):
    id: int
    kind: str
    author: str
    created_at: datetime


class CaseDetail(Case):
    notes: list[Note]


class Evidence(BaseModel):
    id: int
    merchant_id: int
    snapshot_id: int
    source_label: SourceLabel
    run_id: int
    rule_version: str
    calculation: str
    filters: dict
    result: SafeNumbers
    created_at: datetime


class DemoRequest(BaseModel):
    stage: Literal["initial", "adjustment"]


class DemoResult(BaseModel):
    snapshot_id: int
    run_id: int
