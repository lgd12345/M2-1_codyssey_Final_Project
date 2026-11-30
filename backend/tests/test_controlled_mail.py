"""Controlled confirmation path: isolated DB, real auth/API, recording-only SMTP."""
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.mail import controlled
from app.main import app
from test_service_requests_api import BASE, DSN, body, pytestmark, setup  # noqa: F401


@pytest.fixture
def request_case(setup):
    clients, equipment = setup
    created = clients['alice'].post(BASE, json={**body(equipment[0]), 'message': '과부하 확정, 부품 호환 확정',
                                               'nc_series': '고객입력 NC-확정', 'alarm_numbers': ['0023']})
    assert created.status_code == 201
    identity = created.json()['id']
    return clients, identity, f'{BASE}/{identity}'


def create(staff, url, kind='alarm'):
    response = staff.post(f'{url}/confirmation-mail-drafts', json={'department_key': 'service', 'kind': kind})
    assert response.status_code == 201, response.text
    return response.json()['id'], response.json()['item']['mailDrafts'][-1]


@pytest.mark.parametrize(('kind', 'required'), [('alarm', '실제 알람 번호와 설치된 NC 모델·버전'),
                                                ('part_compatibility', '장착 부품번호')])
def test_confirmation_preview_and_actual_send_omit_untrusted_text_and_keep_required_question(request_case, recorded_mail, kind, required):
    clients, identity, url = request_case
    staff = clients['staff']
    draft_id, preview = create(staff, url, kind)
    assert preview['confirmationKind'] == kind and not recorded_mail.messages
    assert required in preview['body'] and identity in preview['subject'] and identity in preview['body']
    assert clients['alice'].get(url).json().get('mailDrafts') is None
    call = staff.post(f'{url}/confirmation-mail-drafts/{draft_id}/send', json={})
    assert call.status_code == 200 and call.json()['status'] == 'sent'
    [message] = recorded_mail.messages
    assert str(message['Subject']) == preview['subject']
    text = message.get_body().get_content().strip()
    assert text == preview['body']
    assert all(forbidden not in text for forbidden in ('과부하 확정', '호환 확정', '고객입력', '0023'))
    assert staff.post(f'{url}/confirmation-mail-drafts/{draft_id}/send', json={}).status_code == 409
    assert len(recorded_mail.messages) == 1


def test_both_directions_reject_cross_path_and_confirmation_input_cannot_supply_prose(request_case, recorded_mail):
    clients, _, url = request_case
    staff = clients['staff']
    locked, _ = create(staff, url)
    manual = staff.post(f'{url}/mail-drafts', json={'department_key': 'service', 'subject': '수동', 'body': '직접 작성'}).json()['id']
    for prefix, id_ in [('mail-drafts', locked), ('confirmation-mail-drafts', manual)]:
        assert staff.post(f'{url}/{prefix}/{id_}/send', json={}).status_code == 409
    assert staff.post(f'{url}/confirmation-mail-drafts/{locked}/send', json={'body': '고장 원인 확정'}).status_code == 422
    assert staff.post(f'{url}/confirmation-mail-drafts', json={'department_key': 'service', 'kind': 'alarm',
                                                               'body': '고장 원인 확정'}).status_code == 422
    assert not recorded_mail.messages
    assert staff.post(f'{url}/mail-drafts/{manual}/send', json={'body': '기존 수동 편집'}).status_code == 200
    assert recorded_mail.messages[0].get_body().get_content().strip() == '기존 수동 편집'


def test_only_operator_with_csrf_can_draft_or_send(request_case, recorded_mail):
    clients, _, url = request_case
    locked, _ = create(clients['staff'], url)
    paths = [(f'{url}/confirmation-mail-drafts', {'department_key': 'service', 'kind': 'alarm'}),
             (f'{url}/confirmation-mail-drafts/{locked}/send', {})]
    with TestClient(app, cookies=clients['staff'].cookies) as no_csrf:
        for path, payload in paths:
            assert clients['alice'].post(path, json=payload).status_code == 403
            assert no_csrf.post(path, json=payload, headers={'Origin': 'http://testserver'}).status_code == 403
    assert not recorded_mail.messages


def test_db_rejects_old_application_claim_and_manual_conversion(request_case, recorded_mail):
    clients, _, url = request_case
    staff = clients['staff']
    locked, preview = create(staff, url)
    # The pre-guard application performs this UPDATE, then hands the contents to SMTP.
    old_claim = "UPDATE service_mail_draft SET status='sending', subject=%s, body=%s WHERE id=%s"
    with pytest.raises(psycopg.errors.CheckViolation, match='confirmation claim required'), psycopg.connect(DSN) as db:
        db.execute(old_claim, (preview['subject'], preview['body'], locked))
    with pytest.raises(psycopg.errors.CheckViolation, match='content cannot be changed'), psycopg.connect(DSN) as db:
        db.execute(old_claim, (preview['subject'], '편집된 본문', locked))
    with pytest.raises(psycopg.errors.CheckViolation, match='verification path cannot be changed'), psycopg.connect(DSN) as db:
        db.execute('UPDATE service_mail_draft SET verification_kind=NULL, verification_basis=NULL WHERE id=%s', (locked,))
    assert not recorded_mail.messages

    path = f'{url}/confirmation-mail-drafts/{locked}/send'
    recorded_mail.error = RuntimeError('controlled failure')
    assert staff.post(path, json={}).status_code == 502
    with pytest.raises(psycopg.errors.CheckViolation, match='confirmation claim required'), psycopg.connect(DSN) as db:
        db.execute(old_claim, (preview['subject'], preview['body'], locked))
    with psycopg.connect(DSN) as db:
        assert db.execute('SELECT status,confirmation_attempt FROM service_mail_draft WHERE id=%s', (locked,)).fetchone() == ('failed', 1)
    recorded_mail.error = None
    assert staff.post(path, json={}).status_code == 200
    assert len(recorded_mail.messages) == 1
    with psycopg.connect(DSN) as db:
        assert db.execute('SELECT status,confirmation_attempt FROM service_mail_draft WHERE id=%s', (locked,)).fetchone() == ('sent', 2)


def test_unchanged_retry_sends_but_closed_request_cannot_send(request_case, recorded_mail):
    clients, identity, url = request_case
    staff = clients['staff']
    first, _ = create(staff, url)
    send = f'{url}/confirmation-mail-drafts/{first}/send'
    recorded_mail.error = RuntimeError('controlled failure')
    assert staff.post(send, json={}).status_code == 502
    recorded_mail.error = None
    assert staff.post(send, json={}).status_code == 200
    second, _ = create(staff, url)
    with psycopg.connect(DSN) as db:
        db.execute("UPDATE service_request SET status='종결' WHERE id=%s", (int(identity[4:]),))
    assert staff.post(f'{url}/confirmation-mail-drafts/{second}/send', json={}).status_code == 409
    assert staff.post(f'{url}/confirmation-mail-drafts', json={'department_key': 'service', 'kind': 'alarm'}).status_code == 409
    assert len(recorded_mail.messages) == 1


@pytest.mark.parametrize('change', ['request', 'policy', 'recipient'])
def test_identical_send_request_revalidates_after_transport_failure(request_case, recorded_mail, monkeypatch, change):
    clients, identity, url = request_case
    staff = clients['staff']
    locked, _ = create(staff, url)
    send = f'{url}/confirmation-mail-drafts/{locked}/send'
    recorded_mail.error = RuntimeError('controlled failure')
    assert staff.post(send, json={}).status_code == 502
    recorded_mail.error = None
    original_recipients = None
    try:
        with psycopg.connect(DSN) as db:
            if change == 'request':
                db.execute('UPDATE service_request SET nc_series=%s WHERE id=%s', ('다른 NC', int(identity[4:])))
            elif change == 'recipient':
                original_recipients = db.execute("SELECT recipients FROM service_department WHERE key='service'").fetchone()[0]
                db.execute("UPDATE service_department SET recipients=ARRAY['other@example.invalid'] WHERE key='service'")
            else:
                monkeypatch.setattr(controlled, 'POLICY', 'controlled-next-test')
        assert staff.post(send, json={}).status_code == 409
        assert not recorded_mail.messages
        replacement, _ = create(staff, url)
        assert staff.post(f'{url}/confirmation-mail-drafts/{replacement}/send', json={}).status_code == 200
    finally:
        if original_recipients is not None:
            with psycopg.connect(DSN) as db:
                db.execute("UPDATE service_department SET recipients=%s WHERE key='service'", (original_recipients,))
