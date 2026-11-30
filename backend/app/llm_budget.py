"""IP-based daily budget for user-triggered AI actions, not model calls."""
import os
from datetime import date, timedelta
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress

from app.auth.deps import cookie_secure
from app.auth.service import AuthError, BadOrigin

Feature = Literal['analysis', 'chat', 'mail']
LIMITS = {'analysis': 1, 'chat': 5, 'mail': 3}
LABELS = {'analysis': '분석·재분석', 'chat': 'AI 대화', 'mail': 'AI 메일 초안'}
router = APIRouter(prefix='/master/api', include_in_schema=False)


class BudgetReached(AuthError):
    status_code, code = 429, 'LLM_DAILY_LIMIT'

    def __init__(self, feature: Feature, ip: str):
        self.message = (f'이 IP의 오늘 {LABELS[feature]} 한도({LIMITS[feature]}회)를 모두 사용했습니다. '
                        f'긴급하면 관리자에게 접속 IP({ip})와 함께 초기화를 요청하거나 한국시간 자정 이후 다시 이용해 주세요.')


class ClientIPUnavailable(AuthError):
    status_code, code = 503, 'LLM_CLIENT_IP_UNAVAILABLE'
    message = '접속 IP를 확인할 수 없습니다. 관리자에게 문의해 주세요.'


class ResetUnavailable(AuthError):
    status_code, code = 409, 'LLM_RESET_UNAVAILABLE'
    message = '이미 초기화됐거나 아직 사용 횟수가 남아 있습니다. 새로고침한 후 다시 확인해 주세요.'


class ResetIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    day: date
    ip: IPvAnyAddress
    feature: Feature
    expected_reset_count: int = Field(strict=True, ge=0)


def _canonical(address: IPv4Address | IPv6Address) -> str:
    if isinstance(address, IPv6Address):
        if address.scope_id is not None:
            raise ValueError('Scoped address is not supported')
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
    return str(address)


def client_ip(request: Request) -> str:
    # The ASGI server must expose the unmodified peer. The single trusted Traefik hop
    # appends its TCP client as the rightmost XFF item; earlier items are never used.
    try:
        peer = _canonical(ip_address(request.client.host if request.client else ''))
        proxy = os.getenv('AI_BUDGET_TRUSTED_PROXY', '').strip()
        if not proxy:
            return peer
        if peer != _canonical(ip_address(proxy)):
            raise ValueError('Request did not arrive through the configured Traefik peer')
        forwarded = request.headers.getlist('x-forwarded-for')
        return _canonical(ip_address(forwarded[-1].rsplit(',', 1)[-1].strip()))
    except (ValueError, IndexError):
        raise ClientIPUnavailable() from None


def _day(connection):
    return connection.execute("SELECT timezone('Asia/Seoul', clock_timestamp())::date").fetchone()[0]


def consume(connection, ip: str, feature: Feature) -> None:
    # A single row per IP/feature/day serializes competing admissions without a global lock.
    while True:
        day = _day(connection)
        connection.execute('''INSERT INTO service_llm_ip_usage(day,client_ip,feature) VALUES (%s,%s,%s)
                              ON CONFLICT DO NOTHING''', (day, ip, feature))
        total, covered = connection.execute('''SELECT total,covered FROM service_llm_ip_usage
                                              WHERE day=%s AND client_ip=%s AND feature=%s FOR UPDATE''',
                                            (day, ip, feature)).fetchone()
        if day == _day(connection):
            break
    if total - covered >= LIMITS[feature]:
        raise BudgetReached(feature, ip)
    connection.execute('''UPDATE service_llm_ip_usage SET total=total+1
                          WHERE day=%s AND client_ip=%s AND feature=%s''', (day, ip, feature))


def snapshot(connection, day):
    rows = connection.execute('''SELECT host(client_ip),feature,total,covered,reset_count,reset_at
                                 FROM service_llm_ip_usage WHERE day=%s AND total>0
                                 ORDER BY client_ip, feature''', (day,)).fetchall()
    return {'day': day.isoformat(), 'resetAt': (day + timedelta(days=1)).isoformat() + 'T00:00:00+09:00',
            'limits': LIMITS, 'rows': [
                {'ip': ip, 'feature': feature, 'todayTotal': total, 'used': total - covered,
                 'remaining': max(0, LIMITS[feature] - (total - covered)), 'resetCount': reset_count,
                 'lastManualResetAt': reset_at.isoformat() if reset_at else None}
                for ip, feature, total, covered, reset_count, reset_at in rows]}


def require_master_origin(request: Request) -> None:
    hosts = request.headers.getlist('host')
    origins = request.headers.getlist('origin')
    scheme = 'https' if cookie_secure() else request.url.scheme
    site = request.headers.get('sec-fetch-site')
    media_type = request.headers.get('content-type', '').split(';', 1)[0].strip().lower()
    if (len(hosts) != 1 or len(origins) != 1 or origins[0].lower() != f'{scheme}://{hosts[0].lower()}'
            or site not in (None, 'same-origin') or media_type != 'application/json'):
        raise BadOrigin()


@router.get('/llm-usage')
def read_usage(response: Response):
    from app.service_requests.routes import request_database
    response.headers['Cache-Control'] = 'no-store'
    with request_database() as connection:
        return snapshot(connection, _day(connection))


@router.post('/llm-usage/reset', dependencies=[Depends(require_master_origin)])
def reset_usage(body: ResetIn, response: Response):
    from app.service_requests.routes import request_database
    response.headers['Cache-Control'] = 'no-store'
    try:
        ip = _canonical(body.ip)
    except ValueError:
        raise ResetUnavailable() from None
    with request_database() as connection:
        row = connection.execute('''SELECT reset_count,total-covered FROM service_llm_ip_usage
                                    WHERE day=%s AND client_ip=%s AND feature=%s FOR UPDATE''',
                                 (body.day, ip, body.feature)).fetchone()
        if body.day != _day(connection) or not row or row[0] != body.expected_reset_count or row[1] < LIMITS[body.feature]:
            raise ResetUnavailable()
        connection.execute('''UPDATE service_llm_ip_usage SET covered=total,reset_count=reset_count+1,reset_at=clock_timestamp()
                              WHERE day=%s AND client_ip=%s AND feature=%s''', (body.day, ip, body.feature))
        return snapshot(connection, body.day)
