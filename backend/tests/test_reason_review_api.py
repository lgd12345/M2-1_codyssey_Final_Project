"""Intake type hint and operator correction, on durable requests.

Real sessions/CSRF/authorization/DB; only the model runner is a controlled double.
Run ONLY through scripts/test_isolated.py (disposable DB).
"""
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app
from test_service_analysis_api import Runner, use_runner, start  # noqa: F401
from test_service_requests_api import setup, body, BASE, DSN, pytestmark  # noqa: F401

NOISE = '주축 회전시 1000rpm 이상에서 이음 발생'  # the reported case: spindle noise filed as a tool-change problem


def file_noise(clients, equipment, reason='공구 교환 이상', message=NOISE):
    created = clients['alice'].post(BASE, json={**body(equipment[0]), 'reason': reason, 'message': message, 'alarm_numbers': []})
    assert created.status_code == 201
    return created.json()['id']


def view(clients, who, identity):
    return clients[who].get(f'{BASE}/{identity}').json()


def reclassify(clients, who, identity, reason, note='내용상 스핀들 이상'):
    return clients[who].post(f'{BASE}/{identity}/reclassification', json={'reason': reason, 'note': note})


# ---------- the hint while filing ----------

def test_the_hint_names_the_better_fitting_type_and_changes_nothing(setup):
    clients, equipment = setup
    ok = clients['alice'].post(f'{BASE}/reason-check', json={'reason': '공구 교환 이상', 'message': NOISE})
    assert ok.status_code == 200 and ok.json() == {'suggested': '스핀들 이상'}
    fine = clients['alice'].post(f'{BASE}/reason-check', json={'reason': '스핀들 이상', 'message': NOISE})
    assert fine.json() == {'suggested': None}
    assert clients['alice'].post(f'{BASE}/reason-check', json={'reason': '없는 유형', 'message': NOISE}).status_code == 422
    assert clients['alice'].get(BASE).json() == {'requests': []}  # a hint never files anything


def test_the_hint_is_for_signed_in_customers_with_csrf_only(setup):
    clients, _ = setup
    payload = {'reason': '공구 교환 이상', 'message': NOISE}
    url = f'{BASE}/reason-check'
    assert TestClient(app).post(url, json=payload).status_code == 401
    assert clients['staff'].post(url, json=payload).status_code == 403
    with TestClient(app, cookies=clients['alice'].cookies) as no_csrf:
        assert no_csrf.post(url, json=payload, headers={'Origin': 'http://testserver'}).status_code == 403


# ---------- operators see the flag, customers do not ----------

def test_a_contradicted_type_is_flagged_for_operators_only_and_filing_is_not_blocked(setup):
    clients, equipment = setup
    identity = file_noise(clients, equipment)  # the customer kept the type after the hint: filing still works
    review = view(clients, 'staff', identity)['reasonReview']
    assert review == {'suggested': '스핀들 이상', 'original': None, 'reviewed': False, 'changedAt': None}
    assert 'reasonReview' not in view(clients, 'alice', identity)
    consistent = file_noise(clients, equipment, reason='스핀들 이상')
    assert view(clients, 'staff', consistent)['reasonReview']['suggested'] is None


# ---------- operator correction ----------

def test_only_an_operator_with_session_and_csrf_can_correct_the_type(setup):
    clients, equipment = setup
    identity = file_noise(clients, equipment)
    url = f'{BASE}/{identity}/reclassification'
    payload = {'reason': '스핀들 이상', 'note': '확인'}
    assert TestClient(app).post(url, json=payload).status_code == 401
    assert clients['alice'].post(url, json=payload).status_code == 403
    assert clients['colleague'].post(url, json=payload).status_code == 403
    with TestClient(app, cookies=clients['staff'].cookies) as no_csrf:
        assert no_csrf.post(url, json=payload, headers={'Origin': 'http://testserver'}).status_code == 403
    assert clients['staff'].post(url, json=payload, headers={'Origin': 'https://evil.example'}).status_code == 403
    assert view(clients, 'staff', identity)['intake']['type'] == '공구 교환 이상'


def test_a_correction_keeps_the_original_type_and_the_reason_in_the_internal_history(setup):
    clients, equipment = setup
    identity = file_noise(clients, equipment)
    response = reclassify(clients, 'staff', identity, '스핀들 이상')
    assert response.status_code == 200
    staff = response.json()
    assert staff['intake']['type'] == '스핀들 이상'
    assert staff['reasonReview']['original'] == '공구 교환 이상'
    assert staff['reasonReview']['reviewed'] is True and staff['reasonReview']['suggested'] is None
    assert staff['reasonReview']['changedAt']
    assert any('유형 정정: 공구 교환 이상 → 스핀들 이상' in h['text'] and '내용상 스핀들 이상' in h['text'] for h in staff['history'])
    customer = view(clients, 'alice', identity)
    assert customer['intake']['type'] == '스핀들 이상'  # the customer list shows the corrected type
    assert 'reasonReview' not in customer
    assert all('정정' not in h['text'] for h in customer['history'])  # internal only


def test_a_second_correction_still_remembers_the_customers_first_choice(setup):
    clients, equipment = setup
    identity = file_noise(clients, equipment)
    assert reclassify(clients, 'staff', identity, '스핀들 이상').status_code == 200
    again = reclassify(clients, 'staff', identity, '기타 증상', note='재확인').json()
    assert again['intake']['type'] == '기타 증상' and again['reasonReview']['original'] == '공구 교환 이상'


def test_confirming_the_customers_choice_keeps_the_type_and_clears_the_flag(setup):
    clients, equipment = setup
    identity = file_noise(clients, equipment)
    confirmed = reclassify(clients, 'staff', identity, '공구 교환 이상', note='고객과 통화해 확인').json()
    assert confirmed['intake']['type'] == '공구 교환 이상'
    assert confirmed['reasonReview'] == {'suggested': None, 'original': None, 'reviewed': True, 'changedAt': None}
    assert any('유형 확인: 공구 교환 이상 유지' in h['text'] for h in confirmed['history'])


@pytest.mark.parametrize('payload', [
    {'reason': '없는 유형', 'note': '확인'}, {'reason': '스핀들 이상', 'note': ''}, {'reason': '스핀들 이상', 'note': '   '},
    {'reason': '스핀들 이상'}, {'note': '확인'}, {'reason': '스핀들 이상', 'note': 'x' * 501},
    {'reason': '스핀들 이상', 'note': '확인', 'status': '종결'}])
def test_an_invalid_correction_changes_nothing(setup, payload):
    clients, equipment = setup
    identity = file_noise(clients, equipment)
    assert clients['staff'].post(f'{BASE}/{identity}/reclassification', json=payload).status_code in (400, 422)
    after = view(clients, 'staff', identity)
    assert after['intake']['type'] == '공구 교환 이상' and after['reasonReview']['reviewed'] is False


def test_an_unknown_request_cannot_be_corrected(setup):
    clients, _ = setup
    assert reclassify(clients, 'staff', 'CLM-999999999', '스핀들 이상').status_code == 404
    assert reclassify(clients, 'staff', 'not-an-id', '스핀들 이상').status_code == 404


def test_a_closed_request_can_still_be_corrected_without_changing_its_status(setup, use_runner):
    clients, equipment = setup
    use_runner(Runner())
    identity = file_noise(clients, equipment)
    assert start(clients, identity).status_code == 202
    assert clients['staff'].post(f'{BASE}/{identity}/resolution', json={'note': '점검 완료'}).status_code == 200
    response = reclassify(clients, 'staff', identity, '스핀들 이상')
    assert response.status_code == 200
    assert response.json()['status'] == '종결' and response.json()['intake']['type'] == '스핀들 이상'
    assert view(clients, 'alice', identity)['resolution'] == {'note': '점검 완료'}


def test_the_corrected_type_is_what_the_next_analysis_uses(setup, use_runner):
    clients, equipment = setup
    runner = use_runner(Runner())
    identity = file_noise(clients, equipment)
    assert reclassify(clients, 'staff', identity, '스핀들 이상').status_code == 200
    assert start(clients, identity).status_code == 202
    assert runner.inputs[-1]['reason'] == '스핀들 이상'


def test_the_screen_can_tell_an_analysis_that_predates_the_correction(setup, use_runner):
    clients, equipment = setup
    use_runner(Runner())
    identity = file_noise(clients, equipment)
    assert start(clients, identity).status_code == 202
    corrected = reclassify(clients, 'staff', identity, '스핀들 이상').json()
    assert corrected['reasonReview']['changedAt'] > corrected['analysisHistory'][-1]['at']


def test_the_correction_is_one_transaction_with_its_history(setup, monkeypatch):
    clients, equipment = setup
    identity = file_noise(clients, equipment)
    from app.service_requests import workflow

    def fail_history(*args, **kwargs):
        raise RuntimeError('history storage failed')

    real_history = workflow.add_history
    monkeypatch.setattr(workflow, 'add_history', fail_history)
    with TestClient(app, cookies=clients['staff'].cookies, raise_server_exceptions=False,
                    headers=dict(clients['staff'].headers)) as client:
        assert client.post(f'{BASE}/{identity}/reclassification', json={'reason': '스핀들 이상', 'note': '확인'}).status_code == 500
    monkeypatch.setattr(workflow, 'add_history', real_history)
    with psycopg.connect(DSN) as db:
        assert db.execute('SELECT reason, original_reason, reason_reviewed FROM service_request WHERE id=%s',
                          (int(identity[4:]),)).fetchone() == ('공구 교환 이상', None, False)
