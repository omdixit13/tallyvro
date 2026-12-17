import json
import re
from datetime import datetime, time, timedelta, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .auth import current_user, require_merchant
from .config import TIMEZONE
from .db import all_rows, engine, one, q
from .documents import Citation, index_document, retrieve, router as documents_router, seed_demo_policy
from .openai_provider import OpenAIProvider, ProviderError
from .reconcile import create_evidence, payout_evidence, payout_result
from .schemas import SafeNumbers

router = APIRouter()
router.include_router(documents_router)
conversations = APIRouter(prefix="/merchants/{merchant_id}/conversations", tags=["investigations"])
LOCAL_TZ = ZoneInfo(TIMEZONE)
Intent = Literal["payout", "recorded_fee", "unmatched_count", "unmatched_total", "unmatched_list", "case_count",
                 "differences_total", "compare", "policy", "unsupported", "clarify"]
PayoutId = Annotated[str, StringConstraints(min_length=1, max_length=64)]
PAYOUT_TOKEN = re.compile(r"(?i)\bpayout\s+(?:id\s+)?(?:`([^`]{1,64})`|\"([^\"]{1,64})\"|([a-z0-9_-]{1,64}))|\b(S\d{2,}\b)")
PAYOUT_STOPWORDS = {"a", "the", "is", "in", "for", "was", "does", "policy", "reference", "difference", "total", "with", "that"}
POLICY_TERMS = {
    "fee": "fee",
    "refund": "refund",
    "adjustment": "adjustment",
    "reserve": "reserve",
    "tax": "tax",
    "chargeback": "chargeback",
    "payout": "payout",
}
CLUE_WORDS = set("sum list show count compare changes changed why difference differences mismatches mismatch fee fees policy rule "
                 "recorded credited applied bank payout payouts calendar week previous last snapshot these those their total "
                 "many how amount amounts explain source records rows unmatched open resolved cases investigation all "
                 "refund adjustment reserve tax taxes chargeback unjustified actual permitted processing find settle "
                 "documentation document method configured".split())


class ConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot_id: int = Field(gt=0)
    payout_id: PayoutId | None = None
    compare_snapshot_id: int | None = Field(None, gt=0)


class Conversation(ConversationRequest):
    id: int
    ai_available: bool


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(min_length=1, max_length=600, strip_whitespace=True)]
    payout_id: PayoutId | None = None


class Answer(BaseModel):
    answer: str
    verified_facts: SafeNumbers
    unresolved_items: list[str]
    citations: list[Citation]
    applied_filters: dict
    evidence_bundle_id: int | None
    model: str | None
    mode: Literal["deterministic", "openai_interpreted", "provider_fallback"]
    ai_available: bool


class Message(BaseModel):
    id: int
    question: str
    response: Answer
    created_at: datetime


class MessageList(BaseModel):
    items: list[Message]
    ai_available: bool


def calendar_week(reference, timezone_name=TIMEZONE):
    """Previous complete Monday-to-Monday calendar week, in the named display zone."""
    zone = ZoneInfo(timezone_name)
    local_date = reference.astimezone(zone).date()
    monday = local_date - timedelta(days=local_date.weekday())
    start = datetime.combine(monday - timedelta(days=7), time.min, zone)
    end = datetime.combine(monday, time.min, zone)
    return {"start": start.isoformat(), "end": end.isoformat(), "timezone": timezone_name,
            "anchor": reference.astimezone(zone).isoformat()}


def amount(minor):
    if minor is None:
        return "unavailable"
    whole, cents = divmod(abs(minor), 100)
    return f"INR {'-' if minor < 0 else ''}{whole:,}.{cents:02d}"


def question_plan(question, state, selected_payout=None):
    words = set(re.findall(r"[a-z]+", question.lower()))
    text = question.lower()
    payout_id = selected_payout or next((token for match in PAYOUT_TOKEN.finditer(question) for token in match.groups()
                                         if token and token.lower() not in PAYOUT_STOPWORDS), None)
    previous = state.get("intent")
    relative = bool(re.search(r"\b(?:last|previous) (?:calendar )?week\b", text))
    document = bool(words & {"policy", "document", "documentation", "guidance", "handbook"})
    if re.search(r"\bselect\b.+\bfrom\b", text) or words & {"sql", "shell", "dump"}:
        return "unsupported", None, relative
    if "merchant" in words and words & {"another", "other", "different", "switch"}:
        return "clarify", None, relative
    if words & {"changed", "changes", "compare", "between"} and words & {"snapshot", "snapshots", "cases"}:
        return "compare", payout_id, relative
    if ("fee" in words or "fees" in words) and words & {"recorded", "charged", "applied", "actual", "actually"} and not document:
        return "recorded_fee", payout_id, relative
    if document:
        return "policy", payout_id, relative
    if "unmatched" in words or (previous in {"unmatched_count", "unmatched_total", "unmatched_list"}
                                    and words & {"those", "their", "them"}):
        if words & {"total", "sum", "amount"}:
            return "unmatched_total", payout_id, relative
        if words & {"count", "many", "number"}:
            return "unmatched_count", payout_id, relative
        return "unmatched_list", payout_id, relative
    if words & {"count", "many", "number"} and "cases" in words:
        return "case_count", payout_id, relative
    if words & {"sum", "total"} and words & {"differences", "difference"} and not payout_id:
        return "differences_total", payout_id, relative
    if payout_id or (state.get("payout_id") and words & {"difference", "why", "rows", "source", "payment", "adjustment"}):
        return "payout", payout_id, relative
    if relative and previous in {"payout", "recorded_fee", "unmatched_count", "unmatched_total", "unmatched_list",
                                 "differences_total", "case_count", "compare"}:
        return previous, payout_id, relative
    if words & {"those", "them", "their", "previous", "last"} or words & {"payout", "difference"}:
        return "clarify", None, relative
    return "unsupported", None, relative


def policy_terms(question, previous):
    words = set(re.findall(r"[a-z]+", question.lower()))
    if "missing" in words and words & {"policy", "document", "documentation"}:
        return ""
    if "fees" in words:
        words.add("fee")
    if "taxes" in words:
        words.add("tax")
    for term in POLICY_TERMS:
        if f"{term}s" in words:
            words.add(term)
    specific = [value for key, value in POLICY_TERMS.items() if key != "payout" and key in words]
    return " ".join(specific) if specific else (previous if words & {"this", "that", "same"} else "") or (
        "payout" if "payout" in words else "")


def get_snapshot(conn, merchant_id, snapshot_id):
    row = one(conn, """SELECT s.*,r.id AS run_id,r.rule_version FROM snapshots s
        LEFT JOIN LATERAL (SELECT id,rule_version FROM runs WHERE snapshot_id=s.id ORDER BY id DESC LIMIT 1) r ON true
        WHERE s.id=:snapshot AND s.merchant_id=:merchant""", snapshot=snapshot_id, merchant=merchant_id)
    if row is None:
        raise HTTPException(404, "Snapshot not found.")
    return row


def get_conversation(conn, merchant_id, conversation_id, user_id, lock=False):
    require_merchant(conn, merchant_id, user_id)
    row = one(conn, """SELECT * FROM conversations WHERE merchant_id=:merchant AND id=:id AND user_id=:user"""
              + (" FOR UPDATE" if lock else ""), merchant=merchant_id, id=conversation_id, user=user_id)
    if row is None:
        raise HTTPException(404, "Conversation not found.")
    return row


def payout_answer(conn, run_id, payout_id, intent, date_range):
    if not payout_id:
        return "Which payout ID should I inspect in this snapshot?", {}, ["Payout ID required."], False
    detail = payout_evidence(conn, run_id, payout_id, limit=1)
    if not detail or (date_range and not (datetime.fromisoformat(date_range["start"]) <= detail["event_at"] <
                                         datetime.fromisoformat(date_range["end"]))):
        return f"Payout {payout_id} does not appear in the selected data and date range.", {}, ["Payout evidence missing."], False
    result = payout_result(detail)
    fee = next((group for group in result["groups"] if group["event_type"] == "FEE"), None)
    source_event = "FEE" if intent == "recorded_fee" else "ADJUSTMENT"
    refs = all_rows(conn, """SELECT r.id,r.business_id,sr.import_id,sr.row_number
        FROM snapshot_records sr JOIN records r ON r.id=sr.record_id
        WHERE sr.snapshot_id=:snapshot AND r.source='events' AND r.payout_ref=:payout
            AND r.payload->>'event_type'=:event ORDER BY r.id LIMIT 5""",
        snapshot=detail["snapshot_id"], payout=payout_id, event=source_event)
    if refs:
        result["highlighted_rows"] = refs
    labels = ", ".join(row["business_id"] for row in refs)
    if intent == "recorded_fee":
        if fee:
            trace = f" Open the source evidence to review fee rows such as {labels}." if labels else ""
            return (f"Yes. The provider event rows for {payout_id} contain a recorded fee of {amount(fee['amount_minor'])}. "
                    f"The event records establish this charge.{trace}", result, [], True)
        return (f"The provider events in this snapshot contain no fee row for {payout_id}.", result,
                ["Fees outside the available provider records cannot be assessed."], True)
    expected = amount(result["expected_minor"])
    bank = amount(result["bank_minor"])
    difference = result["difference_minor"]
    parts = [group["amount_minor"] for group in result["groups"]]
    formula = amount(parts[0]) + "".join((" − " if value < 0 else " + ") + amount(abs(value)) for value in parts[1:])
    answer = f"{payout_id} expected payout = {formula} = {expected}."
    if labels:
        answer += f" This total includes the adjustment recorded in source evidence such as {labels}."
    unresolved = []
    if difference is None:
        answer += f" {detail['rationale']}"
        unresolved.append("The available bank evidence cannot establish a single difference.")
    else:
        answer += f" Expected payout − bank credit = {expected} − {bank} = {amount(difference)}."
        if difference:
            answer += f" The {amount(abs(difference))} difference is unexplained."
            unresolved.append(detail["rationale"])
    if result["status"] == "INCOMPLETE_DATA":
        unresolved.append("This snapshot was published with incomplete data.")
    return answer, result, unresolved, True


def aggregate_answer(conn, run_id, intent, date_range, incomplete):
    range_args = dict(start=date_range["start"] if date_range else None, end=date_range["end"] if date_range else None)
    if intent == "case_count":
        result = {"count": q(conn, """SELECT COUNT(*) FROM cases WHERE run_id=:run
            AND (CAST(:start AS timestamptz) IS NULL OR created_at>=CAST(:start AS timestamptz))
            AND (CAST(:end AS timestamptz) IS NULL OR created_at<CAST(:end AS timestamptz))""",
            run=run_id, **range_args).scalar_one()}
        return f"This run contains {result['count']} investigation cases.", result, []
    status = "DIFFERENCE" if intent == "differences_total" else "UNMATCHED"
    args = dict(run=run_id, status=status, **range_args)
    where = """WHERE run_id=:run AND status=:status
        AND (CAST(:start AS timestamptz) IS NULL OR event_at>=CAST(:start AS timestamptz))
        AND (CAST(:end AS timestamptz) IS NULL OR event_at<CAST(:end AS timestamptz))"""
    result = one(conn, """SELECT COUNT(*) AS count,COALESCE(SUM(expected_minor),0) AS expected_minor,
        COALESCE(SUM(difference_minor),0) AS difference_minor FROM payouts """ + where, **args)
    result = {key: int(value) for key, value in result.items()}
    unresolved = ["This snapshot was published with incomplete data."] if incomplete else []
    if intent == "unmatched_count":
        return f"There are {result['count']} unmatched payouts in the selected data.", result, unresolved
    if intent == "unmatched_total":
        return f"The unmatched payouts have an expected total of {amount(result['expected_minor'])}.", result, unresolved
    if intent == "differences_total":
        return f"The net signed unexplained difference is {amount(result['difference_minor'])}.", result, unresolved
    result["payout_ids"] = q(conn, "SELECT payout_id FROM payouts " + where + " ORDER BY payout_id LIMIT 30", **args).scalars().all()
    if not result["payout_ids"]:
        return "No payouts have the unmatched status in the selected data.", result, unresolved
    return (f"Unmatched payouts ({result['count']}): {', '.join(result['payout_ids'])}."
            + (" Showing the first 30." if result["count"] > 30 else "")), result, unresolved


def comparison_answer(conn, base_run, compare_run):
    changed = all_rows(conn, """WITH findings AS (
      SELECT c.run_id,c.kind,c.subject_ref,c.summary,p.expected_minor,p.bank_minor,p.difference_minor,p.status
      FROM cases c LEFT JOIN payouts p ON p.run_id=c.run_id AND c.kind='PAYOUT' AND p.payout_id=c.subject_ref
      WHERE c.run_id IN (:a,:b)
      ), a AS (SELECT * FROM findings WHERE run_id=:a), b AS (SELECT * FROM findings WHERE run_id=:b)
      SELECT COALESCE(a.kind,b.kind) AS kind,COALESCE(a.subject_ref,b.subject_ref) AS subject_ref,
        CASE WHEN a.kind IS NULL THEN 'ADDED' WHEN b.kind IS NULL THEN 'CLEARED' ELSE 'CHANGED' END AS change,
        a.summary AS base_summary,b.summary AS compared_summary,a.difference_minor AS base_difference_minor,
        b.difference_minor AS compared_difference_minor,COUNT(*) OVER() AS total
      FROM a FULL JOIN b USING(kind,subject_ref)
      WHERE (a.summary,a.expected_minor,a.bank_minor,a.difference_minor,a.status) IS DISTINCT FROM
            (b.summary,b.expected_minor,b.bank_minor,b.difference_minor,b.status)
      ORDER BY kind,subject_ref LIMIT 30""", a=base_run, b=compare_run)
    count = changed[0]["total"] if changed else 0
    for row in changed:
        row.pop("total")
    result = {"count": count, "changed_cases": changed, "compare_run_id": compare_run}
    summary = ", ".join(f"{row['kind']} {row['subject_ref']} ({row['change'].lower()})" for row in changed)
    answer = f"{count} reconciliation findings changed: {summary}." if changed else "No reconciliation findings changed."
    return answer + (" Showing the first 30." if count > 30 else ""), result


def compose_answer(conn, row, snapshot, question, provider, selected_payout=None):
    context = row["context"]
    intent, explicit_payout, relative = question_plan(question, {**context, "payout_id": row["payout_id"]}, selected_payout)
    payout_id = explicit_payout or row["payout_id"]
    compare_run = row["compare_run_id"]
    run_id = row["run_id"]
    source = snapshot["source_label"]
    model, mode = None, "deterministic"
    date_range = None
    if relative and intent in {"payout", "recorded_fee", "case_count", "unmatched_count", "unmatched_total",
                              "unmatched_list", "differences_total"}:
        date_range = calendar_week(datetime.now(timezone.utc), row["timezone"])
    elif (context.get("intent") == intent or (intent.startswith("unmatched_") and
            (context.get("intent") or "").startswith("unmatched_"))) and not explicit_payout:
        date_range = context.get("date_range")
    filters = {"merchant_id": row["merchant_id"], "snapshot_id": snapshot["id"], "source_label": source,
               "run_id": run_id, "rule_version": snapshot["rule_version"], "timezone": row["timezone"],
               "currency": "INR", "unit": "minor", "date_range": date_range}
    if date_range:
        filters["date_field"] = "created_at" if intent == "case_count" else "event_at"
    if intent in {"payout", "recorded_fee", "policy"} and payout_id:
        filters["payout_id"] = payout_id
    if intent == "compare":
        filters.update(compare_snapshot_id=row["compare_snapshot_id"], compare_run_id=compare_run)
    terms = policy_terms(question, context.get("policy_terms")) if intent == "policy" and not relative else ""
    citations = retrieve(conn, row["merchant_id"], snapshot["created_at"].astimezone(LOCAL_TZ).date(), source, terms, provider)
    if provider.available and (intent in {"policy", "unsupported", "clarify"}):
        clues = [word for word in re.findall(r"[a-z]+", question.lower()) if word in CLUE_WORDS][:30]
        passages = [{"id": c["chunk_id"], "excerpt": c["excerpt"]} for c in citations
                    if c["source_type"] == "FICTIONAL_DEMO_POLICY" or provider.allow_user_documents]
        # Interpretation never receives private IDs, monetary numbers, raw prompts or source bank records.
        allowed = {intent, "unsupported"}
        if intent == "unsupported" and set(clues) & {"settle", "mismatch", "mismatches", "credited"} and payout_id:
            allowed.add("payout")
        try:
            choice = provider.interpret(clues, passages, allowed)
            intent = choice.intent
            if intent == "payout" and payout_id:
                filters["payout_id"] = payout_id
            if intent == "policy" and choice.citation_ids:
                citations = [c for c in citations if c["chunk_id"] in choice.citation_ids]
            if intent != "policy":
                citations = []
            model, mode = provider.model, "openai_interpreted"
        except ProviderError:
            mode = "provider_fallback"
    evidence_id, facts, unresolved = None, {}, []
    if intent in {"payout", "recorded_fee", "unmatched_count", "unmatched_total", "unmatched_list", "case_count",
                  "differences_total", "compare"} and not run_id:
        answer = "Reconcile the selected snapshot before asking about financial results."
        unresolved = ["The selected snapshot has no completed reconciliation run."]
    elif intent in {"payout", "recorded_fee"}:
        answer, facts, unresolved, supported = payout_answer(conn, run_id, payout_id, intent, date_range)
        if supported:
            evidence_id = create_evidence(conn, run_id, "get_payout_evidence", filters, facts)
    elif intent in {"unmatched_count", "unmatched_total", "unmatched_list", "case_count", "differences_total"}:
        answer, facts, unresolved = aggregate_answer(conn, run_id, intent, date_range, snapshot["incomplete"])
        filters["status"] = ("DIFFERENCE" if intent == "differences_total" else
                             "UNMATCHED" if intent.startswith("unmatched") else None)
        evidence_id = create_evidence(conn, run_id, intent, filters, facts)
    elif intent == "compare":
        if relative:
            answer, unresolved = ("Case comparison uses entire snapshots. Ask for the comparison without a date restriction.",
                                  ["Date-filtered case comparisons are unsupported."])
        elif not compare_run:
            answer, unresolved = "Which completed snapshot should I compare with this one?", ["Comparison snapshot required."]
        else:
            answer, facts = comparison_answer(conn, run_id, compare_run)
            evidence_id = create_evidence(conn, run_id, "compare_cases", filters, facts)
    elif intent == "policy":
        if relative:
            answer, unresolved = ("Policy sources are selected using the snapshot's effective date. Choose the snapshot you want to use.",
                                  ["Relative dates cannot change policy source selection."])
            citations = []
        elif citations:
            lead = "The authorized policy passages below provide context."
            if any(citation["source_type"] == "FICTIONAL_DEMO_POLICY" and citation["locator"] == "Fees and fee evidence"
                   for citation in citations) and terms == "fee":
                lead = "The fictional demo policy permits processing fees and describes how fee events appear in the provider ledger."
            answer = f"{lead} Verify any actual fee against the provider event rows."
            unresolved = ["A policy passage alone cannot establish what caused a payout difference."]
        else:
            answer = "No authorized policy passage supports an answer for this question."
            unresolved = ["Supporting document evidence is missing for the selected snapshot."]
    elif intent == "clarify":
        answer = "Which payout, group of payouts, or comparison snapshot do you mean? Continue within the selected merchant."
        unresolved = ["Question scope is ambiguous."]
    else:
        answer = "This investigation supports payout evidence, unmatched totals, case comparisons, and policy passages."
        unresolved = ["Question outside supported investigation scope."]
    if date_range:
        field_name = "Case creation" if intent == "case_count" else "Payout event"
        answer += f" {field_name} date range ({row['timezone']}): {date_range['start'][:10]} through {date_range['end'][:10]} (end exclusive)."
    return ({"answer": answer, "verified_facts": facts, "unresolved_items": unresolved, "citations": citations,
             "applied_filters": filters, "evidence_bundle_id": evidence_id, "model": model,
             "mode": mode, "ai_available": provider.available}, intent, payout_id, terms, date_range)


@conversations.post("", status_code=201, response_model=Conversation)
def create_conversation(merchant_id: int, body: ConversationRequest, user=Depends(current_user)):
    with engine.begin() as conn:
        require_merchant(conn, merchant_id, user["id"])
        snapshot = get_snapshot(conn, merchant_id, body.snapshot_id)
        compare = get_snapshot(conn, merchant_id, body.compare_snapshot_id) if body.compare_snapshot_id else None
        if compare and (compare["id"] == snapshot["id"] or compare["source_label"] != snapshot["source_label"]):
            raise HTTPException(422, "Select a different snapshot with the same data source label.")
        row = one(conn, """INSERT INTO conversations(merchant_id,user_id,snapshot_id,run_id,
                    compare_snapshot_id,compare_run_id,payout_id,timezone)
            VALUES(:merchant,:user,:snapshot,:run,:compare,:compare_run,:payout,:timezone)
            RETURNING id,snapshot_id,compare_snapshot_id,payout_id""", merchant=merchant_id, user=user["id"],
            snapshot=snapshot["id"], run=snapshot["run_id"], compare=compare and compare["id"],
            compare_run=compare and compare["run_id"], payout=body.payout_id, timezone=TIMEZONE)
    return {**row, "ai_available": OpenAIProvider().available}


@conversations.get("/{conversation_id}/messages", response_model=MessageList)
def list_messages(merchant_id: int, conversation_id: int, limit: int = Query(30, ge=1, le=100),
                  offset: int = Query(0, ge=0), user=Depends(current_user)):
    with engine.connect() as conn:
        get_conversation(conn, merchant_id, conversation_id, user["id"])
        items = all_rows(conn, """SELECT id,question,response,created_at FROM investigation_messages
            WHERE conversation_id=:id ORDER BY id DESC LIMIT :limit OFFSET :offset""",
            id=conversation_id, limit=limit, offset=offset)
    return {"items": list(reversed(items)), "ai_available": OpenAIProvider().available}


@conversations.post("/{conversation_id}/messages", status_code=201, response_model=Message)
def ask_question(merchant_id: int, conversation_id: int, body: Question, user=Depends(current_user)):
    with engine.begin() as conn:
        row = get_conversation(conn, merchant_id, conversation_id, user["id"], lock=True)
        snapshot = get_snapshot(conn, merchant_id, row["snapshot_id"])
        if row["run_id"] is None:
            row["run_id"] = snapshot["run_id"]
        if row["compare_snapshot_id"] and row["compare_run_id"] is None:
            row["compare_run_id"] = get_snapshot(conn, merchant_id, row["compare_snapshot_id"])["run_id"]
        if row["run_id"]:
            snapshot["rule_version"] = q(conn, "SELECT rule_version FROM runs WHERE id=:id", id=row["run_id"]).scalar_one()
        response, intent, payout_id, terms, date_range = compose_answer(conn, row, snapshot, body.question,
                                                                       OpenAIProvider(), body.payout_id)
        context = row["context"] if intent in {"unsupported", "clarify"} else {
            "intent": intent, "policy_terms": terms or row["context"].get("policy_terms"), "date_range": date_range}
        q(conn, """UPDATE conversations SET run_id=:run,compare_run_id=:compare,payout_id=:payout,
            context=CAST(:context AS jsonb) WHERE id=:id""", run=row["run_id"], compare=row["compare_run_id"],
            payout=payout_id, context=json.dumps(context), id=row["id"])
        return one(conn, """INSERT INTO investigation_messages(conversation_id,question,response,evidence_id)
            VALUES(:id,:question,CAST(:response AS jsonb),:evidence) RETURNING id,question,response,created_at""",
            id=row["id"], question=body.question, response=json.dumps(response), evidence=response["evidence_bundle_id"])


router.include_router(conversations)
