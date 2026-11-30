"""HTTP surface of the request workflow. Every action here is an operator action (admin, session and CSRF).

Customers file a request and follow its progress; they have no actions after filing."""
from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import Field, StrictBool, field_validator

from app.auth.deps import require_operator, require_operator_csrf
from app.auth.service import SessionInfo
from app.llm_budget import client_ip, consume
from app.mail.deps import get_mail_sender
from app.service_requests import analysis as analysis_flow
from app.service_requests import views, workflow
from app.service_requests.routes import (
    Input, NoBody, Reason, execute_analysis, queue_mail, request_database, request_number,
)
router = APIRouter(prefix='/api/v1/service-requests', tags=['service-requests-workflow'])


class ResolveIn(Input):
    note: str = Field(min_length=1, max_length=2000)  # processing result: customer portal and completion mail


class ReclassifyIn(Input):
    reason: Reason  # the same type as now means "confirmed"
    note: str = Field(min_length=1, max_length=500)  # why: kept in the internal history


class TriageIn(Input):
    urgency: Literal['높음', '보통', '낮음'] | None = None
    line_down: StrictBool | None = None
    assignee_id: UUID | None = None
    due_at: date | None = None

    @field_validator('due_at', mode='before')
    @classmethod
    def iso_date(cls, value):
        if value is not None and (not isinstance(value, str) or len(value) != 10
                                  or date.fromisoformat(value).isoformat() != value):
            raise ValueError('처리기한은 YYYY-MM-DD 형식이어야 합니다.')
        return value


def _operator_item(connection, number: int) -> dict:
    return views.fetch_items(connection, 'r.id=%s', (number,), staff=True)[0]


@router.get('/triage/assignees')
def list_assignees(_session: SessionInfo = Depends(require_operator)):
    with request_database() as connection:
        return {'assignees': workflow.list_assignees(connection)}


@router.patch('/{identity}/triage')
def update_triage(identity: str, body: TriageIn, session: SessionInfo = Depends(require_operator_csrf)):
    number = request_number(identity)
    with request_database() as connection:
        workflow.update_triage(connection, number, session.user, body.model_dump(exclude_unset=True))
        return _operator_item(connection, number)


@router.post('/{identity}/reanalysis', status_code=202)
def reanalyze(identity: str, background: BackgroundTasks, body: NoBody | None = None,
              session: SessionInfo = Depends(require_operator_csrf),
              runner: analysis_flow.AnalysisRunner = Depends(analysis_flow.get_analysis_runner),
              ip: str = Depends(client_ip)):
    number = request_number(identity)
    with request_database() as connection, connection.transaction():
        analysis_id, request_input, _ = analysis_flow.begin(
            connection, number, session.user.id, first=False, history='재분석 요청')
        consume(connection, ip, 'analysis')
    background.add_task(execute_analysis, analysis_id, request_input, runner)
    return {'id': identity, 'status': '처리 중'}


@router.post('/{identity}/reclassification')
def reclassify(identity: str, body: ReclassifyIn, session: SessionInfo = Depends(require_operator_csrf)):
    number = request_number(identity)
    with request_database() as connection:
        workflow.reclassify(connection, number, session.user, body.reason, body.note.strip())
        return _operator_item(connection, number)


@router.post('/{identity}/resolution')
def resolve(identity: str, body: ResolveIn, background: BackgroundTasks,
            session: SessionInfo = Depends(require_operator_csrf), sender=Depends(get_mail_sender)):
    number = request_number(identity)
    with request_database() as connection:
        workflow.resolve(connection, number, session.user, body.note.strip())
        queue_mail(connection, background, sender, number, 'resolved')
        return _operator_item(connection, number)
