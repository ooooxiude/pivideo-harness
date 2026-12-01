"""Read-only engineering dashboard. No model calls, subprocesses or arbitrary file paths."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
import json
import logging

from fastapi import APIRouter, Depends, Query, HTTPException
from .database import get_media_repository
from .run_ledger import ledger_user_id, check_media_owner
from .media import MediaAccessError
from scripts.evaluation.evaluate import read_database, build_report
from scripts.fault_injection.observe import verify

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/analysis/engineering')
RESULT_ROOT = Path(__file__).resolve().parents[1] / 'evaluation-results'
MAX_REPORT_BYTES = 2 * 1024 * 1024
CASE_TITLES = {
    'FI-01': '工具调用预算超限', 'FI-02': 'Token 预算超限',
    'FI-03': '执行超时与模型卡死', 'FI-04': 'Skill 与 Capability 权限控制',
    'FI-05': 'MCP 连接故障与清理', 'FI-06': '租约回收与凭证持久化',
    'FI-07': '重复任务投递与领取', 'FI-08': '用户主动取消',
    'FI-09': '迟到报告与旧 attempt 拦截', 'FI-10': '缓存与 Singleflight / 作用域',
}
LIVE_CASES = (('crash', 'step192-crash-v3'), ('cancel', 'step192-cancel'))


def envelope(data):
    return {'code': 0, 'message': 'success', 'data': data}


def load_report(root, relative):
    """All relative names come from server constants, never from a request."""
    root = root.resolve()
    try:
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            return None, 'UNAVAILABLE'
        with path.open('rb') as stream:
            raw = stream.read(MAX_REPORT_BYTES + 1)
        if len(raw) > MAX_REPORT_BYTES:
            return None, 'INVALID'
        data = json.loads(raw)
        if not isinstance(data, dict):
            return None, 'INVALID'
        return data, 'AVAILABLE'
    except FileNotFoundError:
        return None, 'MISSING'
    except (ValueError, OSError, RecursionError):
        return None, 'INVALID'


def simulated_results(root):
    doc, state = load_report(root, 'step192-simulated/summary.json')
    by_id = {}
    if doc is not None:
        items = doc.get('cases')
        if doc.get('level') != 'SIMULATED' or not isinstance(items, list):
            state = 'INVALID'
        else:
            for item in items:
                if not isinstance(item, dict):
                    state = 'INVALID'; break
                key = item.get('case')
                if not isinstance(key, str) or key not in CASE_TITLES or key in by_id:
                    state = 'INVALID'; break
                if item.get('status') not in ('PASS', 'FAIL') or item.get('level') != 'SIMULATED':
                    state = 'INVALID'; break
                checks = item.get('checks')
                if not isinstance(checks, list) or not checks or any(not isinstance(c, dict) for c in checks):
                    state = 'INVALID'; break
                # Recheck the aggregate against the runner's actual recorded subtests.
                passed = all(c.get('status') == 'PASS' and type(c.get('exit_code')) is int and c['exit_code'] == 0 for c in checks)
                if (item['status'] == 'PASS') != passed:
                    state = 'INVALID'; break
                by_id[key] = item['status']
    if state != 'AVAILABLE':
        by_id = {}
    return {'state': state, 'level': 'SIMULATED', 'source': 'step192-simulated/summary.json',
            'cases': [{'id': k, 'title': v, 'status': by_id.get(k, 'NOT_RUN')} for k, v in CASE_TITLES.items()]}


def live_result(root, scenario, directory, user_id, media_id=None, owner_check=None):
    # An absent/foreign-scope report looks the same to callers. Never expose raw snapshots.
    result = {'scenario': scenario, 'level': 'LIVE_LEDGER_OBSERVATION', 'state': 'MISSING',
              'source': f'{directory}/after.json'}
    after_doc, _ = load_report(root, f'{directory}/after.json')
    before, _ = load_report(root, f'{directory}/before.json')
    if not after_doc or not before:
        return result
    after = after_doc.get('snapshot')
    if not isinstance(after, dict):
        return result
    for snap in (before, after):
        if type(snap.get('user_id')) is not int or snap['user_id'] != user_id:
            return result
        mid = snap.get('media_id')
        if type(mid) is not int or mid < 1 or (media_id is not None and mid != media_id):
            return result
    if before['media_id'] != after['media_id']:
        return result
    if owner_check is not None:
        try:
            owner_check(after['media_id'])
        except MediaAccessError:
            return result
    try:
        rid = str(UUID(after['run_id']))
        if rid != after['run_id'] or before.get('run_id') != rid:
            raise ValueError('run scope mismatch')
        recorded = after_doc['verification']
        if not isinstance(recorded, dict) or recorded.get('scenario') != scenario:
            raise ValueError('wrong scenario')
        recomputed = verify(before, after, scenario)
        if recorded != recomputed:
            raise ValueError('stored result differs from current verifier')
        result.update(state='AVAILABLE', run_id=rid, media_id=after['media_id'],
                      verification=recomputed,
                      agent_status=after['run']['status'], agent_reason=after['run'].get('reason'),
                      research_status=(after.get('task') or {}).get('status'),
                      research_reason=(after.get('task') or {}).get('reason'))
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        result['state'] = 'INVALID'
    return result


def evaluation_snapshot(user_id, media_id, days):
    now = datetime.now(timezone.utc)
    # Database UTC DATETIME fields are naive; reuse Step191's exact cohort semantics.
    since = (now - timedelta(days=days)).replace(tzinfo=None) if days else None
    args = SimpleNamespace(user_id=user_id, media_id=media_id, since=since, until=None, run_id=[], limit=1000)
    report, _, _ = build_report(*read_database(args))
    report['cohort'] = {'media_id': media_id, 'since_utc': since.isoformat() + 'Z' if since else None,
                        'days': days, 'limit': args.limit, 'generated_at_utc': now.isoformat()}
    return report


@router.get('/evaluation')
def evaluation(mediaId: int | None = Query(default=None, gt=0, le=2**53-1),
               days: int = Query(default=30, ge=0, le=365),
               user_id: int = Depends(ledger_user_id), repository_factory=Depends(get_media_repository)):
    if mediaId is not None:
        check_media_owner(mediaId, user_id, repository_factory)
    try:
        return envelope(evaluation_snapshot(user_id, mediaId, days))
    except ValueError as exc:
        if 'Cohort exceeds' in str(exc):
            raise HTTPException(422, '评估样本超过1000条，请缩短时间范围或选择单个视频。') from None
        logger.exception('Engineering evaluation failed')
        raise HTTPException(503, '评估数据暂不可用，请检查后端数据库。') from None
    except Exception:
        logger.exception('Engineering evaluation failed')
        raise HTTPException(503, '评估数据暂不可用，请检查后端数据库。') from None


@router.get('/faults')
def faults(mediaId: int | None = Query(default=None, gt=0, le=2**53-1),
           user_id: int = Depends(ledger_user_id), repository_factory=Depends(get_media_repository)):
    if mediaId is not None:
        check_media_owner(mediaId, user_id, repository_factory)
    owner = lambda mid: check_media_owner(mid, user_id, repository_factory)
    return envelope({'simulated': simulated_results(RESULT_ROOT),
                     'live': [live_result(RESULT_ROOT, scenario, folder, user_id, mediaId, owner)
                              for scenario, folder in LIVE_CASES]})
