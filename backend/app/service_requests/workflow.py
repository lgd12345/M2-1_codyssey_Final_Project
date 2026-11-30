"""State transitions after filing: closure.

A request is 접수됨 -> 처리 중 (its first analysis starts, see analysis.begin) -> 종결 (an operator writes the result).
Every transition locks the request row first, so concurrent clicks cannot close twice. The server decides actors and times.
"""
from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.auth.service import AuthError
from app.service_requests.analysis import add_history

IN_PROGRESS = ('처리 중',)  # re-analysis is possible exactly while a request is being processed


class InvalidState(AuthError):
    status_code, code = 409, 'INVALID_STATE'
    message = '현재 요청 상태에서는 할 수 없는 작업입니다.'


class NotFound(AuthError):
    status_code, code = 404, 'REQUEST_NOT_FOUND'
    message = '요청 또는 장비를 찾을 수 없습니다.'


def lock(connection, number: int) -> dict[str, Any]:
    with connection.cursor(row_factory=dict_row) as cursor:
        row = cursor.execute('SELECT * FROM service_request WHERE id=%s FOR UPDATE', (number,)).fetchone()
    if row is None:
        raise NotFound()
    return row


def resolve(connection, number: int, actor, note: str) -> None:
    """Close the request with the result shown in the customer portal and completion mail."""
    row = lock(connection, number)
    if row['status'] != '처리 중' or connection.execute(
            "SELECT 1 FROM service_analysis WHERE request_id=%s AND status='running'", (number,)).fetchone():
        raise InvalidState()  # an analysis still running would finish into a closed request
    connection.execute("UPDATE service_request SET status='종결', resolution=%s WHERE id=%s",
                       (Jsonb({'by': actor.login_id, 'at': _now(connection), 'note': note}), number))
    add_history(connection, number, f'{actor.login_id} 종결', '서비스 요청이 완료되었습니다.')


def reclassify(connection, number: int, actor, reason: str, note: str) -> None:
    """An operator corrects the intake type, or confirms the customer's choice (same type). Allowed in every state:
    a wrong type must stay fixable after closing. Internal history only; customers are not told."""
    row = lock(connection, number)
    old = row['reason']
    if reason == old:
        connection.execute('UPDATE service_request SET reason_reviewed=TRUE WHERE id=%s', (number,))
        add_history(connection, number, f'{actor.login_id} 유형 확인: {old} 유지 · {note}')
        return
    connection.execute('''UPDATE service_request SET reason=%s, original_reason=COALESCE(original_reason, %s),
                          reason_reviewed=TRUE, reason_changed_at=now() WHERE id=%s''', (reason, old, number))
    add_history(connection, number, f'{actor.login_id} 유형 정정: {old} → {reason} · {note}')


class InvalidAssignee(AuthError):
    status_code, code = 422, 'INVALID_ASSIGNEE'
    message = '담당자는 활성 운영진 계정에서 선택해 주세요.'


def list_assignees(connection) -> list[dict]:
    rows = connection.execute("SELECT id,login_id FROM app_user WHERE role='admin' AND is_active ORDER BY login_id")
    return [{'id': str(identity), 'name': login} for identity, login in rows]


def update_triage(connection, number: int, actor, patch: dict) -> None:
    row = lock(connection, number)
    changes = {key: patch[key] for key in ('urgency', 'line_down', 'assignee_id', 'due_at')
               if key in patch and patch[key] != row[key]}
    if not changes:
        return
    summary = []
    if 'urgency' in changes:
        summary.append(f"긴급도: {changes['urgency'] or '미지정'}")
    if 'line_down' in changes:
        label = {True: '중단', False: '중단 아님', None: '미확인'}[changes['line_down']]
        summary.append(f'가동 중단: {label}')
    if 'assignee_id' in changes:
        assignee = changes['assignee_id']
        label = '미지정'
        if assignee is not None:
            found = connection.execute("SELECT login_id FROM app_user WHERE id=%s AND role='admin' AND is_active FOR SHARE",
                                       (assignee,)).fetchone()
            if not found:
                raise InvalidAssignee()
            label = found[0]
        summary.append(f'담당자: {label}')
    if 'due_at' in changes:
        summary.append(f"처리기한: {changes['due_at'] or '미지정'}")
    fields = ('urgency', 'line_down', 'assignee_id', 'due_at')
    values = [changes.get(field, row[field]) for field in fields]
    connection.execute('UPDATE service_request SET urgency=%s,line_down=%s,assignee_id=%s,due_at=%s WHERE id=%s',
                       (*values, number))
    add_history(connection, number, f"{actor.login_id} 처리 정보 변경 · " + ' · '.join(summary))


def _now(connection) -> str:
    return connection.execute('SELECT now()').fetchone()[0].isoformat()
