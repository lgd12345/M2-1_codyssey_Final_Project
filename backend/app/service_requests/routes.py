"""Authenticated intake/list/detail; the server owns identity, time and IDs."""
import asyncio
import logging
from contextlib import contextmanager
from typing import Literal
from uuid import UUID
import re

from fastapi import APIRouter, BackgroundTasks, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.auth.deps import database, require_user, require_customer_csrf, require_operator_csrf
from app.auth.service import AuthError, SessionInfo
from app.llm_budget import client_ip, consume
from app.mail import outbox as mail_outbox
from app.mail.deps import get_mail_sender
from app.service_requests import analysis as analysis_flow
from app.service_requests import views
from app.service_requests.reason_check import suggest_reason

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/api/v1/service-requests', tags=['service-requests'])


class CompanyRequired(AuthError):
    status_code, code = 403, 'COMPANY_REQUIRED'
    message = '고객사 소속이 등록되지 않았습니다. 관리자에게 문의해 주세요.'


class RequestNotFound(AuthError):
    status_code, code = 404, 'REQUEST_NOT_FOUND'
    message = '요청 또는 장비를 찾을 수 없습니다.'


class RequestsNotReady(AuthError):
    status_code, code = 503, 'REQUESTS_NOT_READY'
    message = '요청 저장소가 준비되지 않았습니다. 관리자에게 문의해 주세요.'


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


Reason = Literal['공구 교환 이상', '스핀들 이상', '이송축 이상', '유압·공압·윤활 이상', '알람·전장 이상', '가공 정밀도 이상', '부품 교체·문의', '교육·기술지원', '기타 증상']


class Intake(Input):
    equipment_id: UUID
    reason: Reason
    message: str = Field(min_length=1, max_length=10000)
    alarm_numbers: list[str] = Field(default_factory=list, max_length=20)
    serial_number: str | None = Field(default=None, max_length=80)
    nc_series: str | None = Field(default=None, max_length=80)
    occurrence_conditions: str | None = Field(default=None, max_length=1000)

    @field_validator('serial_number', 'nc_series', 'occurrence_conditions')
    @classmethod
    def optional_text(cls, value):
        if value and '\x00' in value:
            raise ValueError('invalid character')
        return value or None

    @field_validator('alarm_numbers')
    @classmethod
    def alarms(cls, values):
        if any(len(value.strip()) > 80 or '\x00' in value for value in values):
            raise ValueError('invalid alarm number')
        return [value.strip() for value in values if value.strip()]


@contextmanager
def request_database():
    try:
        with database() as connection:
            yield connection
    except psycopg.errors.UndefinedTable:
        # Deliberately do not create tables at startup or fall back to demo data.
        raise RequestsNotReady() from None


def membership(connection, session):
    with connection.cursor(row_factory=dict_row) as cursor:
        return cursor.execute('''SELECT c.id, c.name FROM service_company c
            JOIN service_company_member m ON m.company_id=c.id WHERE m.user_id=%s''',
                              (session.user.id,)).fetchone()


def access_company(connection, session):
    if session.user.role == 'admin':
        return None
    company = membership(connection, session)
    if not company:
        raise CompanyRequired()
    return company['id']


@router.get('/context')
def context(session: SessionInfo = Depends(require_user)):
    if session.user.role != 'user':
        return {'company': None, 'equipment': [], 'can_submit': False}
    with request_database() as connection:
        company = membership(connection, session)
        if not company:
            return {'company': None, 'equipment': [], 'can_submit': False}
        with connection.cursor(row_factory=dict_row) as cursor:
            rows = cursor.execute('''SELECT id, machine FROM service_equipment ORDER BY machine''').fetchall()
        return {'company': company, 'equipment': rows, 'can_submit': bool(rows)}


class ReasonCheck(Input):
    reason: Reason
    message: str = Field(max_length=10000)


@router.post('/reason-check')
def reason_check(body: ReasonCheck, session: SessionInfo = Depends(require_customer_csrf)):
    """A hint shown while filing: the type the message fits better, or null. It never blocks or changes anything."""
    return {'suggested': suggest_reason(body.message, body.reason)}


@router.post('', status_code=201)
def create(body: Intake, background: BackgroundTasks, session: SessionInfo = Depends(require_customer_csrf),
           sender=Depends(get_mail_sender)):
    with request_database() as connection:
        company = membership(connection, session)
        if not company:
            raise CompanyRequired()
        with connection.cursor(row_factory=dict_row) as cursor:
            equipment = cursor.execute('SELECT id,machine FROM service_equipment WHERE id=%s FOR SHARE',
                                       (body.equipment_id,)).fetchone()
            if not equipment:
                raise RequestNotFound()
            snapshot = {'company': company['name'], 'machine': equipment['machine']}
            row = cursor.execute('''INSERT INTO service_request
                (equipment_id,company_id,created_by,title,reason,message,alarm_numbers,equipment_snapshot,
                 serial_number,nc_series,occurrence_conditions)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id''',
                                 (equipment['id'], company['id'], session.user.id, body.message[:80],
                                  body.reason, body.message, Jsonb(body.alarm_numbers), Jsonb(snapshot),
                                  body.serial_number, body.nc_series, body.occurrence_conditions)).fetchone()
        queue_mail(connection, background, sender, row['id'], 'received')
        return views.fetch_items(connection, 'r.id=%s', (row['id'],), staff=False)[0]


@router.get('')
def list_requests(session: SessionInfo = Depends(require_user)):
    with request_database() as connection:
        analysis_flow.recover_orphans(connection)
        company_id = access_company(connection, session)
        items = views.fetch_items(connection, '(%s OR r.company_id=%s)', (session.user.role == 'admin', company_id),
                                  staff=session.user.role == 'admin', order='ORDER BY r.created_at DESC,r.id DESC')
        return {'requests': items}


def queue_mail(connection, background: BackgroundTasks, sender, number: int, kind: str) -> None:
    """Queue a status mail with the change that caused it; it is sent only after that change has committed."""
    if sender is None:  # mail is off: the workflow is unaffected
        return
    mail_outbox.enqueue(connection, number, kind)
    background.add_task(mail_outbox.dispatch, sender)


def request_number(identity: str) -> int:
    if not re.fullmatch(r'CLM-[0-9]{3,19}', identity):
        raise RequestNotFound()
    number = int(identity[4:])
    if number < 1 or number > 9223372036854775807:
        raise RequestNotFound()
    return number


@router.get('/{identity}')
def detail(identity: str, session: SessionInfo = Depends(require_user), sender=Depends(get_mail_sender)):
    number = request_number(identity)
    with request_database() as connection:
        analysis_flow.recover_orphans(connection)
        company_id = access_company(connection, session)
        found = views.fetch_items(connection, 'r.id=%s AND (%s OR r.company_id=%s)',
                                  (number, session.user.role == 'admin', company_id), staff=session.user.role == 'admin',
                                  customer_notifications=sender is not None)
        if not found:
            raise RequestNotFound()
        return found[0]


class NoBody(Input):
    pass


def _write(action, *args) -> None:
    with request_database() as connection:
        action(connection, *args)


async def execute_analysis(analysis_id, request_input, runner) -> None:
    try:
        result = analysis_flow.validate_result(await runner(request_input))
    except asyncio.CancelledError:
        await asyncio.shield(asyncio.to_thread(_write, analysis_flow.finish_failure, analysis_id, 'interrupted'))
        raise
    except Exception as error:
        # Never the message of unknown errors: it may hold secrets. Our own grounding errors are fixed text.
        detail = f': {error}' if isinstance(error, analysis_flow.InvalidAnalysis) else ''
        logger.warning('analysis failed: %s%s', type(error).__name__, detail)
        await asyncio.to_thread(_write, analysis_flow.finish_failure, analysis_id, analysis_flow.error_code_for(error))
        return
    try:
        await asyncio.to_thread(_write, analysis_flow.finish_success, analysis_id, result)
    except Exception as error:
        logger.warning('analysis result could not be stored: %s', type(error).__name__)
        await asyncio.to_thread(_write, analysis_flow.finish_failure, analysis_id, 'storage_error')


@router.post('/{identity}/analysis', status_code=202)
def start_analysis(identity: str, background: BackgroundTasks, body: NoBody | None = None,
                   session: SessionInfo = Depends(require_operator_csrf),
                   runner: analysis_flow.AnalysisRunner = Depends(analysis_flow.get_analysis_runner),
                   sender=Depends(get_mail_sender), ip: str = Depends(client_ip)):
    number = request_number(identity)
    with request_database() as connection, connection.transaction():
        analysis_id, request_input, started = analysis_flow.begin(connection, number, session.user.id)
        consume(connection, ip, 'analysis')
        if started:  # the request just became 처리 중: tell the customer once
            queue_mail(connection, background, sender, number, 'approved')
    background.add_task(execute_analysis, analysis_id, request_input, runner)
    return {'id': identity, 'status': '처리 중'}
