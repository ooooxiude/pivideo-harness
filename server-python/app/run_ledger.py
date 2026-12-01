"""Task-scoped audit ledger with incremental receipts and final reconciliation."""
import hashlib
import logging
from contextlib import asynccontextmanager
import anyio
import json
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .database import connect_mysql, get_media_repository
from .media import owned_media_source
from .pi_agent import get_pi_capability_service
from .session import get_session_store

logger = logging.getLogger(__name__)
LEASE_SECONDS = 90
SCAN_SECONDS = 30
# Old rows predate heartbeat support; allow a conservative migration grace period.
LEGACY_GRACE_SECONDS = 600


def recover_stale_runs(connect=connect_mysql):
    """Bounded, atomic recovery; never re-execute a model or fabricate receipts."""
    conn = connect()
    cur = conn.cursor()
    try:
        cur.execute("SET SESSION innodb_lock_wait_timeout=3")
        cur.execute("""UPDATE agent_runs
            SET reason=CASE WHEN status='STOP_REQUESTED' THEN 'STOP_LEASE_EXPIRED' WHEN status IN ('PENDING','DISPATCHING') THEN 'DISPATCH_LEASE_EXPIRED' WHEN lease_expires_at IS NULL
                THEN 'LEGACY_RUN_STALE' ELSE 'LEASE_EXPIRED' END, status='INTERRUPTED',
                finished_at=UTC_TIMESTAMP(3)
            WHERE status IN ('RUNNING','STOP_REQUESTED','PENDING','DISPATCHING') AND (
                lease_expires_at <= UTC_TIMESTAMP(3) OR
                (lease_expires_at IS NULL AND started_at <= TIMESTAMPADD(SECOND,-%s,UTC_TIMESTAMP(3))))
            ORDER BY started_at,run_id LIMIT 100""", (LEGACY_GRACE_SECONDS,))
        count = cur.rowcount
        conn.commit()
        return count
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


async def recovery_loop():
    logger.info("[Run Ledger] stale scanner started interval=%ss lease=%ss", SCAN_SECONDS, LEASE_SECONDS)
    while True:
        try:
            count = await anyio.to_thread.run_sync(recover_stale_runs)
            if count:
                logger.info("[Run Ledger] recovered interrupted runs=%s", count)
        except Exception:
            logger.exception("[Run Ledger] stale scanner failed")
        await anyio.sleep(SCAN_SECONDS)


@asynccontextmanager
async def ledger_lifespan(app):
    async with anyio.create_task_group() as tg:
        tg.start_soon(recovery_loop)
        try:
            yield
        finally:
            tg.cancel_scope.cancel()


router = APIRouter(lifespan=ledger_lifespan)
Tool = Literal["search_video_segments", "get_segment_context", "get_video_metadata", "get_transcription_status", "get_analysis_status", "get_analysis_history", "get_analysis_report"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Scope(StrictModel):
    runId: UUID
    userId: int = Field(strict=True, gt=0, le=2**53-1)
    mediaId: int = Field(strict=True, gt=0, le=2**53-1)
    capability: str = Field(min_length=1, max_length=512)


class Start(Scope):
    executionMode: Literal["research", "lightweight"]
    taskType: Literal["VIDEO_RESEARCH", "TASK_MONITOR", "RESEARCH_MEMORY"]
    skill: Literal["video-research", "task-monitor", "research-memory"]
    prepared: bool = False


class Receipt(StrictModel):
    receiptId: UUID
    runId: UUID
    sequence: int = Field(strict=True, ge=1, le=512)
    stage: Literal["PLANNER", "EXECUTOR", "CRITIC", "LIGHTWEIGHT"]
    toolName: Tool
    mediaId: int = Field(strict=True, gt=0, le=2**53-1)
    userId: int = Field(strict=True, gt=0, le=2**53-1)
    status: Literal["SUCCESS", "FAILED", "REJECTED", "CANCELLED", "INCOMPLETE"]
    source: Literal["NONE", "MCP", "CACHE_HIT", "CACHE_JOIN"]
    inputHash: str | None = Field(pattern=r"^[a-f0-9]{64}$")
    outputHash: str | None = Field(pattern=r"^[a-f0-9]{64}$")
    startedAt: datetime
    durationMs: int = Field(strict=True, ge=0, le=2**53-1)
    budgetUsed: int = Field(strict=True, ge=0, le=200)
    charged: bool = Field(strict=True)
    evidenceCount: int | None = Field(ge=0, le=10000)
    reason: str | None = Field(max_length=64, pattern=r"^[A-Z0-9_]+$")

    @field_validator("startedAt")
    @classmethod
    def aware(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timezone required")
        return value

    @model_validator(mode="after")
    def check_result(self):
        if self.status == "SUCCESS" and (not self.charged or self.source == "NONE" or not self.outputHash or self.reason is not None):
            raise ValueError("invalid successful receipt")
        if self.status == "REJECTED" and (self.charged or self.source != "NONE"):
            raise ValueError("invalid rejected receipt")
        if self.status != "SUCCESS" and self.outputHash is not None:
            raise ValueError("invalid failed output")
        return self


class Finish(Scope):
    status: Literal["SUCCEEDED", "FAILED"]
    reason: str | None = Field(max_length=64, pattern=r"^[A-Z0-9_]+$")
    criticPassed: bool | None = Field(strict=True)
    summary: dict
    receipts: list[Receipt] = Field(max_length=512)

    @model_validator(mode="after")
    def check_scope(self):
        if (self.status == "SUCCEEDED") != (self.reason is None):
            raise ValueError("invalid outcome")
        if self.status == "FAILED" and self.criticPassed is not None:
            raise ValueError("invalid failed review")
        if len({r.sequence for r in self.receipts}) != len(self.receipts) or len({r.receiptId for r in self.receipts}) != len(self.receipts):
            raise ValueError("duplicate receipt")
        for r in self.receipts:
            if (r.runId, r.userId, r.mediaId) != (self.runId, self.userId, self.mediaId):
                raise ValueError("receipt scope mismatch")
        if set(self.summary) != {"budget", "usage", "cache", "connection", "receipts", "elapsedMs", "durationLimitMs"}:
            raise ValueError("invalid summary fields")
        if len(encode(self.summary)) > 32768:
            raise ValueError("summary too large")
        return self


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def authorize(body, request, token):
    capability = get_pi_capability_service()()
    capability.require_service(request.client.host if request.client else None, token,
        forwarded=any(h in request.headers for h in ("forwarded", "x-forwarded-for", "x-real-ip")))
    if not capability.verify(body.capability, body.userId, body.mediaId):
        raise HTTPException(403, "invalid capability")
    repo = get_media_repository()()
    try:
        owned_media_source(repo.get_by_id(body.mediaId), body.userId)
    finally:
        repo.close()


def start_run(body, connect=connect_mysql):
    if body.prepared:
        return start_prepared_run(body, connect)
    conn = connect()
    cur = conn.cursor()
    try:
        identity = (body.userId, body.mediaId, body.executionMode, body.taskType, body.skill)
        cur.execute("INSERT INTO agent_runs (run_id,user_id,media_id,execution_mode,task_type,skill,started_at,last_heartbeat_at,lease_expires_at) VALUES (%s,%s,%s,%s,%s,%s,UTC_TIMESTAMP(3),UTC_TIMESTAMP(3),TIMESTAMPADD(SECOND,%s,UTC_TIMESTAMP(3))) ON DUPLICATE KEY UPDATE run_id=run_id", (str(body.runId), *identity, LEASE_SECONDS))
        cur.execute("SELECT user_id,media_id,execution_mode,task_type,skill,status, (lease_expires_at > UTC_TIMESTAMP(3)) FROM agent_runs WHERE run_id=%s FOR UPDATE", (str(body.runId),))
        row = cur.fetchone()
        if not row or tuple(row[:5]) != identity or row[5] != "RUNNING" or not row[6]:
            raise HTTPException(409, "run identity or state conflict")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


class AppendReceipt(Scope):
    receipt: Receipt

    @model_validator(mode="after")
    def check_scope(self):
        r = self.receipt
        if (r.runId, r.userId, r.mediaId) != (self.runId, self.userId, self.mediaId):
            raise ValueError("receipt scope mismatch")
        return self


RECEIPT_COLUMNS = "receipt_id,run_id,sequence_no,stage,tool_name,status,source,input_hash,output_hash,started_at,duration_ms,budget_used,charged,evidence_count,reason"


def receipt_values(r):
    stamp = r.startedAt.astimezone(timezone.utc).replace(tzinfo=None)
    # DATETIME(3) and the JavaScript source both use milliseconds.
    stamp = stamp.replace(microsecond=(stamp.microsecond // 1000) * 1000)
    return (str(r.receiptId), str(r.runId), r.sequence, r.stage, r.toolName,
            r.status, r.source, r.inputHash, r.outputHash, stamp, r.durationMs,
            r.budgetUsed, r.charged, r.evidenceCount, r.reason)


def read_committed_receipts(cur, run_id):
    # All writes serialize on the parent run row; use a current, locking read.
    cur.execute(f"SELECT {RECEIPT_COLUMNS} FROM agent_tool_receipts WHERE run_id=%s FOR UPDATE", (str(run_id),))
    return {row[2]: tuple(row) for row in cur.fetchall()}


def insert_receipt(cur, values):
    cur.execute(f"INSERT INTO agent_tool_receipts ({RECEIPT_COLUMNS}) VALUES ({','.join(['%s'] * 15)})", values)


def append_receipt(body, connect=connect_mysql):
    """Idempotent immutable receipt; never change run status or renew its lease."""
    conn = connect()
    cur = conn.cursor()
    try:
        cur.execute("SELECT user_id,media_id,status FROM agent_runs WHERE run_id=%s FOR UPDATE", (str(body.runId),))
        row = cur.fetchone()
        if not row or tuple(row[:2]) != (body.userId, body.mediaId):
            raise HTTPException(404, "run not found")
        values = receipt_values(body.receipt)
        existing = read_committed_receipts(cur, body.runId)
        previous = existing.get(body.receipt.sequence)
        if previous is not None:
            if previous != values:
                raise HTTPException(409, "receipt conflict")
            # Exact retries are harmless even if FINISH already committed.
            conn.commit()
            return row[2]
        if row[2] not in ("RUNNING", "STOP_REQUESTED"):
            raise HTTPException(409, "run terminal")
        cur.execute("SELECT lease_expires_at > UTC_TIMESTAMP(3) FROM agent_runs WHERE run_id=%s", (str(body.runId),))
        if not cur.fetchone()[0]:
            raise HTTPException(409, "run lease expired")
        if any(old[0] == values[0] for old in existing.values()):
            raise HTTPException(409, "receipt identity conflict")
        insert_receipt(cur, values)
        conn.commit()
        return row[2]
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


@router.post("/internal/pi/ledger/receipt")
def ledger_receipt(body: AppendReceipt, request: Request, token: str | None = Header(None, alias="x-agent-service-token")):
    authorize(body, request, token)
    return {"code": 0, "data": {"status": append_receipt(body)}}


def finish_run(body, connect=connect_mysql):
    payload = body.model_dump(mode="json", exclude={"capability"})
    digest = hashlib.sha256(encode(payload).encode()).hexdigest()
    conn = connect()
    cur = conn.cursor()
    try:
        cur.execute("SELECT user_id,media_id,status,finish_hash FROM agent_runs WHERE run_id=%s FOR UPDATE", (str(body.runId),))
        row = cur.fetchone()
        if not row or tuple(row[:2]) != (body.userId, body.mediaId):
            raise HTTPException(404, "run not found")
        if row[2] not in ("RUNNING", "STOP_REQUESTED"):
            if row[3] != digest:
                raise HTTPException(409, "terminal run conflict")
            conn.commit()
            return row[2]
        # Read the clock after obtaining the row lock, not before a lock wait.
        cur.execute("SELECT (lease_expires_at > UTC_TIMESTAMP(3) OR (lease_expires_at IS NULL AND started_at > TIMESTAMPADD(SECOND,-%s,UTC_TIMESTAMP(3)))) FROM agent_runs WHERE run_id=%s", (LEGACY_GRACE_SECONDS, str(body.runId)))
        if not cur.fetchone()[0]:
            raise HTTPException(409, "run lease expired")
        final_status = "CANCELLED" if row[2] == "STOP_REQUESTED" else body.status
        final_reason = "USER_CANCELLED" if final_status == "CANCELLED" else body.reason
        final_critic = None if final_status == "CANCELLED" else body.criticPassed
        # Reconcile the full final snapshot against immutable incremental rows.
        # A missing or altered prior receipt is a conflict, not an overwrite.
        existing = read_committed_receipts(cur, body.runId)
        incoming = {r.sequence: receipt_values(r) for r in body.receipts}
        if any(incoming.get(seq) != values for seq, values in existing.items()):
            raise HTTPException(409, "final receipt snapshot conflict")
        for seq, values in incoming.items():
            if seq not in existing:
                insert_receipt(cur, values)
        cur.execute("UPDATE agent_runs SET status=%s,reason=%s,critic_passed=%s,summary=%s,finish_hash=%s,finished_at=UTC_TIMESTAMP(3) WHERE run_id=%s AND status IN ('RUNNING','STOP_REQUESTED')", (final_status, final_reason, final_critic, encode(body.summary), digest, str(body.runId)))
        if cur.rowcount != 1:
            raise HTTPException(409, "run state conflict")
        conn.commit()
        return final_status
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


@router.post("/internal/pi/ledger/start")
def ledger_start(body: Start, request: Request, token: str | None = Header(None, alias="x-agent-service-token")):
    authorize(body, request, token)
    state = start_run(body)
    return {"code": 0, "data": {"status": state} if state is not None else None}


def heartbeat_run(body, connect=connect_mysql):
    conn = connect()
    cur = conn.cursor()
    try:
        cur.execute("""SELECT user_id,media_id,status,(lease_expires_at > UTC_TIMESTAMP(3))
            FROM agent_runs WHERE run_id=%s FOR UPDATE""", (str(body.runId),))
        row = cur.fetchone()
        if not row or tuple(row[:2]) != (body.userId, body.mediaId):
            raise HTTPException(404, "run not found")
        if row[2] == "STOP_REQUESTED":
            conn.commit()
            return "STOP_REQUESTED"  # do not renew a stopped run
        if row[2] != "RUNNING" or not row[3]:
            raise HTTPException(409, "run terminal or lease expired")
        cur.execute("""UPDATE agent_runs SET last_heartbeat_at=UTC_TIMESTAMP(3),
            lease_expires_at=TIMESTAMPADD(SECOND,%s,UTC_TIMESTAMP(3))
            WHERE run_id=%s AND status='RUNNING' AND lease_expires_at > UTC_TIMESTAMP(3)""",
            (LEASE_SECONDS, str(body.runId)))
        # A no-op in the same millisecond is valid if the lease is still live.
        if cur.rowcount == 0:
            cur.execute("SELECT lease_expires_at > UTC_TIMESTAMP(3) FROM agent_runs WHERE run_id=%s", (str(body.runId),))
            if not cur.fetchone()[0]:
                raise HTTPException(409, "run lease expired")
        conn.commit()
        return "RUNNING"
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


@router.post("/internal/pi/ledger/heartbeat")
def ledger_heartbeat(body: Scope, request: Request, token: str | None = Header(None, alias="x-agent-service-token")):
    authorize(body, request, token)
    status = heartbeat_run(body)
    return {"code": 0, "data": {"status": status}}


@router.post("/internal/pi/ledger/research-control")
def research_agent_control(body: Scope, request: Request, token: str | None = Header(None, alias="x-agent-service-token")):
    authorize(body, request, token)
    from .research_tasks import ResearchTasks, ResearchNotFound
    try:
        state = ResearchTasks().agent_control(str(body.runId), body.userId, body.mediaId)
    except ResearchNotFound:
        raise HTTPException(404, "research task not found") from None
    return {"code": 0, "data": {"status": state}}


@router.post("/internal/pi/ledger/finish")
def ledger_finish(body: Finish, request: Request, token: str | None = Header(None, alias="x-agent-service-token")):
    authorize(body, request, token)
    status = finish_run(body)
    return {"code": 0, "data": {"status": status}}


# User-facing, read-only audit views. Reuse the same session and ownership checks as main.py.
def ledger_user_id(authorization: str | None = Header(default=None), session_store_factory=Depends(get_session_store)) -> int:
    store = session_store_factory()
    try:
        return store.resolve_user(authorization)
    finally:
        store.close()


def check_media_owner(media_id: int, user_id: int, repository_factory):
    repo = repository_factory()
    try:
        owned_media_source(repo.get_by_id(media_id), user_id)
    finally:
        repo.close()


class PrepareQuick(StrictModel):
    requestId: UUID
    mediaId: int = Field(strict=True, gt=0, le=2**53-1)


def prepare_quick_run(user_id: int, media_id: int, run_id: UUID, connect=connect_mysql):
    """Reserve the exact identity before dispatch. Repeated registration never resets state."""
    conn = connect(); cur = conn.cursor()
    try:
        cur.execute("""INSERT INTO agent_runs (run_id,user_id,media_id,execution_mode,task_type,skill,status,started_at,lease_expires_at)
            VALUES (%s,%s,%s,'lightweight','PENDING','pending','PENDING',UTC_TIMESTAMP(3),TIMESTAMPADD(SECOND,%s,UTC_TIMESTAMP(3)))
            ON DUPLICATE KEY UPDATE run_id=run_id""", (str(run_id),user_id,media_id,LEASE_SECONDS))
        cur.execute("SELECT user_id,media_id,execution_mode,status FROM agent_runs WHERE run_id=%s FOR UPDATE",(str(run_id),))
        row=cur.fetchone()
        if not row or tuple(row[:3]) != (user_id,media_id,'lightweight'):
            raise HTTPException(404,'run not found')
        conn.commit()
        return row[3]
    except Exception:
        conn.rollback(); raise
    finally:
        cur.close(); conn.close()


@router.post('/analysis/run-ledger/prepare')
def prepare_quick(body: PrepareQuick, user_id: int = Depends(ledger_user_id), repository_factory=Depends(get_media_repository)):
    check_media_owner(body.mediaId,user_id,repository_factory)
    state=prepare_quick_run(user_id,body.mediaId,body.requestId)
    return {"code":0,"message":"success","data":{"runId":str(body.requestId),"mediaId":body.mediaId,"status":state}}


def claim_quick_run(user_id: int, media_id: int, run_id: UUID, connect=connect_mysql):
    """Exactly one HTTP submission may dispatch this reservation; never replay a model call."""
    conn=connect(); cur=conn.cursor()
    try:
        cur.execute("SELECT user_id,media_id,execution_mode,status FROM agent_runs WHERE run_id=%s FOR UPDATE",(str(run_id),))
        row=cur.fetchone()
        if not row or tuple(row[:3]) != (user_id,media_id,'lightweight'):
            raise HTTPException(404,'run not found')
        if row[3]=='CANCELLED':
            raise HTTPException(409,'本次智能问答已取消')
        if row[3]!='PENDING':
            raise HTTPException(409,'任务已提交或结束，请勿重复执行')
        cur.execute("""UPDATE agent_runs SET status='DISPATCHING',lease_expires_at=TIMESTAMPADD(SECOND,%s,UTC_TIMESTAMP(3))
            WHERE run_id=%s AND status='PENDING' AND lease_expires_at>UTC_TIMESTAMP(3)""",(LEASE_SECONDS,str(run_id)))
        if cur.rowcount!=1: raise HTTPException(409,'任务登记已过期，请重新提问')
        conn.commit()
    except Exception:
        conn.rollback(); raise
    finally:
        cur.close(); conn.close()


def start_prepared_run(body, connect=connect_mysql):
    """START and STOP serialize on the same row. Never revive a cancelled reservation."""
    if body.executionMode!='lightweight': raise HTTPException(409,'invalid prepared mode')
    conn=connect(); cur=conn.cursor()
    try:
        cur.execute("SELECT user_id,media_id,execution_mode,task_type,skill,status FROM agent_runs WHERE run_id=%s FOR UPDATE",(str(body.runId),))
        row=cur.fetchone()
        if not row or tuple(row[:3])!=(body.userId,body.mediaId,'lightweight'):
            raise HTTPException(404,'run not found')
        state=row[5]
        if state=='CANCELLED':
            conn.commit(); return state
        if state=='DISPATCHING':
            cur.execute("""UPDATE agent_runs SET status='RUNNING',task_type=%s,skill=%s,last_heartbeat_at=UTC_TIMESTAMP(3),
                lease_expires_at=TIMESTAMPADD(SECOND,%s,UTC_TIMESTAMP(3)) WHERE run_id=%s AND status='DISPATCHING' AND lease_expires_at>UTC_TIMESTAMP(3)""",(body.taskType,body.skill,LEASE_SECONDS,str(body.runId)))
            if cur.rowcount!=1: raise HTTPException(409,'run lease expired')
            state='RUNNING'
        elif state in ('RUNNING','STOP_REQUESTED') and tuple(row[3:5])==(body.taskType,body.skill):
            cur.execute("SELECT lease_expires_at>UTC_TIMESTAMP(3) FROM agent_runs WHERE run_id=%s",(str(body.runId),))
            if not cur.fetchone()[0]: raise HTTPException(409,'run lease expired')
        else:
            raise HTTPException(409,'run identity or state conflict')
        conn.commit(); return state
    except Exception:
        conn.rollback(); raise
    finally:
        cur.close(); conn.close()


def request_stop(user_id: int, media_id: int, run_id: UUID, connect=connect_mysql):
    """Linearize user stop against FINISH; never stop another run or revive a terminal row."""
    conn = connect()
    cur = conn.cursor()
    try:
        cur.execute("SELECT user_id,media_id,execution_mode,status FROM agent_runs WHERE run_id=%s FOR UPDATE", (str(run_id),))
        row = cur.fetchone()
        if not row or tuple(row[:2]) != (user_id, media_id):
            raise HTTPException(404, "run not found")
        if row[2] != "lightweight":
            raise HTTPException(409, "当前仅支持智能问答任务取消")
        if row[3] in ("STOP_REQUESTED", "CANCELLED"):
            conn.commit()
            return row[3]
        if row[3] in ('PENDING','DISPATCHING'):
            # No model can start before prepared START is confirmed.
            cur.execute("""UPDATE agent_runs SET status='CANCELLED',reason='USER_CANCELLED',finished_at=UTC_TIMESTAMP(3)
                WHERE run_id=%s AND status IN ('PENDING','DISPATCHING')""",(str(run_id),))
            if cur.rowcount!=1: raise HTTPException(409,'run state conflict')
            conn.commit(); return 'CANCELLED'
        if row[3] != "RUNNING":
            raise HTTPException(409, "任务已结束，无法取消")
        cur.execute("""UPDATE agent_runs SET status='STOP_REQUESTED', reason='USER_CANCELLED'
            WHERE run_id=%s AND status='RUNNING' AND lease_expires_at > UTC_TIMESTAMP(3)""", (str(run_id),))
        if cur.rowcount != 1:
            raise HTTPException(409, "任务租约已失效，请刷新账本")
        conn.commit()
        return "STOP_REQUESTED"
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


@router.post("/analysis/run-ledger/{run_id}/stop")
def ledger_stop(run_id: UUID, mediaId: int = Query(gt=0, le=2**53-1),
                user_id: int = Depends(ledger_user_id), repository_factory=Depends(get_media_repository)):
    check_media_owner(mediaId, user_id, repository_factory)
    status = request_stop(user_id, mediaId, run_id)
    return {"code": 0, "message": "success", "data": {"runId": str(run_id), "mediaId": mediaId, "status": status}}


def utc_iso(value):
    return value.replace(tzinfo=timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z") if value is not None else None


RUN_COLUMNS = "run_id,media_id,execution_mode,task_type,skill,status,reason,critic_passed,started_at,finished_at,last_heartbeat_at,lease_expires_at"


def run_view(row):
    return {"runId": row["run_id"], "mediaId": row["media_id"], "executionMode": row["execution_mode"],
            "taskType": row["task_type"], "skill": row["skill"], "status": row["status"], "reason": row["reason"],
            "criticPassed": None if row["critic_passed"] is None else bool(row["critic_passed"]),
            "startedAt": utc_iso(row["started_at"]), "finishedAt": utc_iso(row["finished_at"]),
            "lastHeartbeatAt": utc_iso(row.get("last_heartbeat_at")), "leaseExpiresAt": utc_iso(row.get("lease_expires_at")),
            "ledgerStatus": "START_ONLY" if row["status"] in ("RUNNING", "STOP_REQUESTED", "PENDING", "DISPATCHING") else "RECOVERED" if row["status"] == "INTERRUPTED" else "CONFIRMED"}


def read_runs(user_id: int, media_id: int, limit: int, connect=connect_mysql):
    conn = connect()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(f"SELECT {RUN_COLUMNS} FROM agent_runs WHERE user_id=%s AND media_id=%s ORDER BY started_at DESC,run_id DESC LIMIT %s", (user_id,media_id,limit))
        return [run_view(row) for row in cur.fetchall()]
    finally:
        cur.close()
        conn.close()


def read_run_detail(user_id: int, media_id: int, run_id: UUID, connect=connect_mysql):
    conn = connect()
    cur = conn.cursor(dictionary=True)
    try:
        # One connection, one read transaction; do not combine a snapshot with another run's receipts.
        cur.execute(f"SELECT {RUN_COLUMNS},summary FROM agent_runs WHERE user_id=%s AND media_id=%s AND run_id=%s", (user_id,media_id,str(run_id)))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404,"run not found")
        view = run_view(row)
        summary = row["summary"]
        if isinstance(summary,(str,bytes,bytearray)):
            summary = json.loads(summary)
        if isinstance(summary,dict):
            for key in ("budget","usage","cache","connection","receipts","elapsedMs","durationLimitMs"):
                if key in summary:
                    view[key] = summary[key]
        # Incrementally committed receipts are visible for active and interrupted runs.
        # A live receipt list is partial, never a claim of a complete final snapshot.
        view["toolReceipts"] = []
        cur.execute("""SELECT receipt_id,sequence_no,stage,tool_name,status,source,input_hash,output_hash,started_at,duration_ms,budget_used,charged,evidence_count,reason
                       FROM agent_tool_receipts WHERE run_id=%s ORDER BY sequence_no""", (str(run_id),))
        view["toolReceipts"] = [{"receiptId": r["receipt_id"], "sequence": r["sequence_no"], "stage": r["stage"],
            "toolName": r["tool_name"], "status": r["status"], "source": r["source"], "inputHash": r["input_hash"],
            "outputHash": r["output_hash"], "startedAt": utc_iso(r["started_at"]), "durationMs": r["duration_ms"],
            "budgetUsed": r["budget_used"], "charged": bool(r["charged"]), "evidenceCount": r["evidence_count"], "reason": r["reason"]}
            for r in cur.fetchall()]
        return view
    finally:
        cur.close()
        conn.close()


@router.get("/analysis/run-ledger")
def ledger_history(mediaId: int = Query(gt=0, le=2**53-1), limit: int = Query(default=10, ge=1, le=20),
                   user_id: int = Depends(ledger_user_id), repository_factory=Depends(get_media_repository)):
    check_media_owner(mediaId,user_id,repository_factory)
    return {"code":0,"message":"success","data":read_runs(user_id,mediaId,limit)}


@router.get("/analysis/run-ledger/{run_id}")
def ledger_detail(run_id: UUID, mediaId: int = Query(gt=0,le=2**53-1),
                  user_id: int = Depends(ledger_user_id), repository_factory=Depends(get_media_repository)):
    check_media_owner(mediaId,user_id,repository_factory)
    return {"code":0,"message":"success","data":read_run_detail(user_id,mediaId,run_id)}


@router.get('/analysis/engineering')
def engineering_overview(user_id: int = Depends(ledger_user_id)):
    # The browser never receives the internal service token or endpoint configuration.
    from urllib.request import Request as UrlRequest
    from urllib.parse import urljoin
    from .pi_agent import PiAgentClient, open_pi_request
    try:
        client = PiAgentClient()
        request = UrlRequest(urljoin(client.base_url, 'internal/engineering'), headers={'x-agent-service-token': client.token}, method='GET')
        with open_pi_request(request, timeout=5) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError('snapshot too large')
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get('skills'), list) or not isinstance(data.get('tools'), list):
            raise ValueError('invalid snapshot')
    except Exception:
        raise HTTPException(503, 'Agent 工程目录暂不可用，请检查 Pi Agent 服务') from None
    return {'code': 0, 'message': 'success', 'data': data}


class McpDiscoveryRequest(StrictModel):
    mediaId: int = Field(strict=True, gt=0, le=2**53-1)


@router.post('/analysis/engineering/mcp-test')
def engineering_mcp_test(body: McpDiscoveryRequest, user_id: int = Depends(ledger_user_id), repository_factory=Depends(get_media_repository)):
    from urllib.request import Request as UrlRequest
    from urllib.parse import urljoin
    from .pi_agent import PiAgentClient, open_pi_request
    check_media_owner(body.mediaId, user_id, repository_factory)
    capability = get_pi_capability_service()().issue(user_id, body.mediaId)
    try:
        client = PiAgentClient()
        request = UrlRequest(urljoin(client.base_url, 'internal/engineering/mcp-test'),
            data=json.dumps({'mediaId': body.mediaId, 'userId': user_id, 'capability': capability}).encode(),
            headers={'x-agent-service-token': client.token, 'Content-Type': 'application/json'}, method='POST')
        with open_pi_request(request, timeout=15) as response:
            raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError('response too large')
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get('tools'), list):
            raise ValueError('invalid discovery result')
    except Exception:
        raise HTTPException(503, 'MCP 连接测试失败，请检查 Python MCP 环境和 Pi Agent 日志') from None
    return {'code': 0, 'message': 'success', 'data': data}
