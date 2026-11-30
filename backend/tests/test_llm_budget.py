"""Daily IP quotas: real transactions and endpoint auth, no live LLM or SMTP."""
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.llm_budget import BudgetReached, client_ip, consume
from app.main import app
from test_service_analysis_api import Runner, use_runner  # noqa: F401
from test_service_chat import (Script, answer_after_tool, bare_env, chat_env, events, send, use_model)  # noqa: F401
from test_service_requests_api import BASE, DSN, body, pytestmark, setup  # noqa: F401

MASTER = '/master/api/llm-usage'
IP = '198.51.100.7'
OTHER = '198.51.100.8'
ORIGIN = {'Origin': 'http://testserver'}


def make(clients, equipment):
    response = clients['alice'].post(BASE, json=body(equipment))
    assert response.status_code == 201
    return f'{BASE}/{response.json()["id"]}'


def rows(view):
    return {(r['ip'], r['feature']): r for r in view['rows']}


def test_proxy_ip_uses_only_the_configured_peer_and_rightmost_forwarded_address(monkeypatch):
    local = FastAPI()
    from app.auth.routes import install_auth
    install_auth(local)

    @local.get('/')
    def show(ip: str = Depends(client_ip)):
        return ip

    monkeypatch.delenv('AI_BUDGET_TRUSTED_PROXY', raising=False)
    spoof = {'X-Forwarded-For': '203.0.113.20'}
    direct = TestClient(local, client=(IP, 10000))
    assert direct.get('/', headers=spoof).json() == IP
    monkeypatch.setenv('AI_BUDGET_TRUSTED_PROXY', '172.18.0.24')
    assert direct.get('/', headers=spoof).status_code == 503
    proxy = TestClient(local, client=('172.18.0.24', 23021))
    assert proxy.get('/').status_code == 503
    assert proxy.get('/', headers={'X-Forwarded-For': '203.0.113.20, ::ffff:198.51.100.7'}).json() == IP
    assert proxy.get('/', headers={'X-Forwarded-For': '203.0.113.20, not-an-address'}).status_code == 503
    assert proxy.get('/', headers=[('X-Forwarded-For', '203.0.113.20'), ('X-Forwarded-For', OTHER)]).json() == OTHER


def test_analysis_reanalysis_and_proposal_share_ip_bucket_and_reset_is_targeted(setup, use_runner, monkeypatch):
    clients, equipment = setup
    staff = clients['staff']
    first, second, third, fourth = [make(clients, equipment[0]) for _ in range(4)]
    runner = Runner()
    use_runner(runner)
    monkeypatch.setitem(app.dependency_overrides, client_ip, lambda: IP)
    assert staff.post(first+'/analysis').status_code == 202
    assert staff.post(first+'/reanalysis').status_code == 429
    with psycopg.connect(DSN) as db:
        proposal = db.execute("INSERT INTO service_chat_proposal(request_id,kind) VALUES (%s,'reanalysis') RETURNING id",
                              (int(first.rsplit('-', 1)[1]),)).fetchone()[0]
        consume(db, IP, 'chat')
        consume(db, OTHER, 'analysis')
    assert staff.post(f'{first}/proposals/{proposal}/confirm').status_code == 429
    assert staff.post(second+'/analysis').status_code == 429
    assert staff.get(second).json()['status'] == '접수됨'
    with TestClient(app) as anonymous:
        response = anonymous.get(MASTER)
        view = response.json()
        assert response.headers['Cache-Control'] == 'no-store'
        assert view['limits'] == {'analysis':1, 'chat':5, 'mail':3}
        assert clients['alice'].get(MASTER).json() == view
        assert anonymous.post(third+'/analysis').status_code == 401
        assert clients['alice'].post(third+'/analysis').status_code == 403
        payload = {'day':view['day'], 'ip':IP, 'feature':'analysis', 'expected_reset_count':0}
        for origin in ({}, {'Origin':'null'}, {'Origin':'https://foreign.invalid'}, {'Origin':'https://testserver'},
                       {**ORIGIN, 'Sec-Fetch-Site':'cross-site'}, {**ORIGIN, 'Content-Type':'text/plain'}):
            assert anonymous.post(MASTER+'/reset', json=payload, headers=origin).status_code == 403
        assert anonymous.post(MASTER+'/reset', json={**payload, 'day':'2025-01-01'}, headers=ORIGIN).status_code == 409
        assert anonymous.post(MASTER+'/reset', json={**payload, 'feature':'chat'}, headers=ORIGIN).status_code == 409
        reset = rows(anonymous.post(MASTER+'/reset', json=payload, headers=ORIGIN).json())
        assert reset[IP,'analysis']['remaining'] == reset[IP,'analysis']['todayTotal'] == 1
        assert reset[IP,'chat']['remaining'] == 4 and reset[OTHER,'analysis']['remaining'] == 0
        assert staff.post(second+'/analysis').status_code == 202
        assert anonymous.post(MASTER+'/reset', json=payload, headers=ORIGIN).status_code == 409
        assert rows(anonymous.get(MASTER).json())[IP,'analysis']['todayTotal'] == 2
    monkeypatch.setitem(app.dependency_overrides, client_ip, lambda: OTHER)
    assert staff.post(third+'/analysis').status_code == 429
    monkeypatch.setitem(app.dependency_overrides, client_ip, lambda: '198.51.100.9')
    assert staff.post(fourth+'/analysis').status_code == 202
    assert len(runner.inputs) == 3


def test_chat_and_mail_have_independent_limits_and_chat_drafts_share_mail_bucket(chat_env, monkeypatch):
    clients, identity = chat_env
    staff = clients['staff']
    path = f'{BASE}/{identity}'
    monkeypatch.setitem(app.dependency_overrides, client_ip, lambda: IP)
    with psycopg.connect(DSN) as db:
        consume(db, IP, 'analysis')
        for _ in range(3):
            consume(db, IP, 'mail')
    script = Script(answer_after_tool('draft_department_mail', {'department_key':'service','subject':'제목','body':'본문'}))
    use_model(script)
    assert staff.post(path+'/mail-template/ai', json={'department_key':'service'}).status_code == 429
    result = send(clients, identity)
    assert result.status_code == 200
    assert 'LLM_DAILY_LIMIT' in result.text
    use_model(Script(lambda _: [('text', '답변')]))
    for _ in range(4):
        assert send(clients, identity).status_code == 200
    assert send(clients, identity).status_code == 429
    assert staff.get(path+'/chat').json()['turns'] == 5
    view = rows(staff.get(MASTER).json())
    assert [(view[IP,k]['todayTotal'], view[IP,k]['remaining']) for k in ('analysis','chat','mail')] == [(1,0),(5,0),(3,0)]
    with psycopg.connect(DSN) as db:
        assert db.execute('SELECT count(*) FROM service_mail_draft WHERE request_id=%s', (int(identity[4:]),)).fetchone()[0] == 0


def test_same_bucket_cannot_overspend_concurrently_and_previous_day_does_not_count(setup):
    clients, _ = setup
    with psycopg.connect(DSN) as db:
        db.execute("INSERT INTO service_llm_ip_usage(day,client_ip,feature,total) SELECT timezone('Asia/Seoul',now())::date-1,%s,'analysis',1", (IP,))
    assert clients['staff'].get(MASTER).json()['rows'] == []

    def attempt(_):
        try:
            with psycopg.connect(DSN) as db:
                consume(db, IP, 'analysis')
        except BudgetReached:
            return 0
        return 1

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(16))) == 1
    assert rows(clients['staff'].get(MASTER).json())[IP,'analysis']['todayTotal'] == 1
