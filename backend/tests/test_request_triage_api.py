"""Operator triage through real sessions and database. Run only via scripts/test_isolated.py."""
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app
from test_service_requests_api import BASE, DSN, body, setup, pytestmark  # noqa: F401


def submit(clients, equipment):
    created = clients['alice'].post(BASE, json=body(equipment[0]))
    assert created.status_code == 201
    return created.json()['id']


def test_triage_is_optional_durable_and_internal(setup):
    clients, equipment = setup
    identity = submit(clients, equipment)
    staff = clients['staff']
    url = f'{BASE}/{identity}'
    unset = {'urgency': None, 'lineDown': None, 'assignee': None, 'dueAt': None}
    assert staff.get(url).json()['triage'] == unset
    assignees = staff.get(f'{BASE}/triage/assignees').json()['assignees']
    name = staff.get('/api/v1/auth/me').json()['user']['login_id']
    assignee = next(operator for operator in assignees if operator['name'] == name)
    saved = staff.patch(f'{url}/triage', json={'urgency': '높음', 'line_down': False, 'assignee_id': assignee['id'], 'due_at': '2027-02-28'})
    assert saved.status_code == 200
    expected = {'urgency': '높음', 'lineDown': False, 'assignee': assignee, 'dueAt': '2027-02-28'}
    assert saved.json()['triage'] == expected and saved.json()['status'] == '접수됨'
    assert next(item for item in staff.get(BASE).json()['requests'] if item['id'] == identity)['triage'] == expected
    assert '처리 정보 변경' in saved.json()['history'][-1]['text']
    same = staff.patch(f'{url}/triage', json={'line_down': False}).json()
    assert same['history'] == saved.json()['history']
    changed = staff.patch(f'{url}/triage', json={'line_down': True}).json()
    assert changed['triage'] == {**expected, 'lineDown': True}
    customer = clients['alice'].get(url).json()
    assert 'triage' not in customer and all('처리 정보 변경' not in h['text'] for h in customer['history'])
    assert all('triage' not in item for item in clients['alice'].get(BASE).json()['requests'])
    cleared = staff.patch(f'{url}/triage', json=dict.fromkeys(('urgency', 'line_down', 'assignee_id', 'due_at')))
    assert cleared.json()['triage'] == unset
    assert staff.get(url).json()['triage'] == unset


def test_only_active_operators_can_be_assigned_and_updates_are_atomic(setup):
    clients, equipment = setup
    identity = submit(clients, equipment)
    staff = clients['staff']
    alice = clients['alice'].get('/api/v1/auth/me').json()['user']['id']
    with psycopg.connect(DSN) as db:
        inactive = db.execute("INSERT INTO app_user(login_id,password_hash,role,is_active) VALUES (%s,'unused','admin',FALSE) RETURNING id", (f'inactive-{uuid4().hex}',)).fetchone()[0]
    try:
        candidates = staff.get(f'{BASE}/triage/assignees').json()['assignees']
        assert {alice, str(inactive)}.isdisjoint({user['id'] for user in candidates})
        for identity_to_assign in (alice, str(inactive), str(uuid4())):
            response = staff.patch(f'{BASE}/{identity}/triage', json={'urgency': '높음', 'assignee_id': identity_to_assign})
            assert response.status_code == 422 and response.json()['code'] == 'INVALID_ASSIGNEE'
        view = staff.get(f'{BASE}/{identity}').json()
        assert view['triage']['urgency'] is None and view['triage']['assignee'] is None
        assert not any('처리 정보 변경' in h['text'] for h in view['history'])
    finally:
        with psycopg.connect(DSN) as db:
            db.execute('DELETE FROM app_user WHERE id=%s', (inactive,))


def test_triage_enforces_role_csrf_validation_and_exists(setup):
    clients, equipment = setup
    identity = submit(clients, equipment)
    url = f'{BASE}/{identity}/triage'
    staff = clients['staff']
    payload = {'urgency': '높음'}
    with TestClient(app) as guest:
        assert guest.get(f'{BASE}/triage/assignees').status_code == 401
        assert guest.patch(url, json=payload).status_code == 401
    assert clients['alice'].get(f'{BASE}/triage/assignees').status_code == 403
    assert clients['alice'].patch(url, json=payload).status_code == 403
    with TestClient(app, cookies=staff.cookies) as no_csrf:
        assert no_csrf.patch(url, json=payload, headers={'Origin': 'http://testserver'}).status_code == 403
    for invalid in ({'urgency': '긴급'}, {'line_down': 'false'}, {'due_at': '2027-02-29'}, {'due_at': 0}, {'status': '종결'}):
        assert staff.patch(url, json=invalid).status_code == 422
    assert staff.patch(f'{BASE}/CLM-999999999/triage', json=payload).status_code == 404
