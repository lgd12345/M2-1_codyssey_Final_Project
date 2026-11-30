"""Optional intake fields through real sessions and storage (scripts/test_isolated.py only)."""
import pytest

from app.service_requests.analyzer import build_prompt
from test_service_analysis_api import Runner, start, use_runner  # noqa: F401
from test_service_requests_api import BASE, body, pytestmark, setup  # noqa: F401


def test_optional_details_persist_and_only_diagnostic_values_reach_analysis(setup, use_runner):
    clients, equipment = setup
    runner = use_runner(Runner())
    created = clients['alice'].post(BASE, json={
        **body(equipment[0]), 'serial_number': ' SN-001 ', 'nc_series': ' 다른 NC-1 ',
        'alarm_numbers': [' 0023 ', 'SV0401', ' '], 'occurrence_conditions': ' 예열 후\n첫 공구 교환에서만 발생 ',
    })
    assert created.status_code == 201
    identity = created.json()['id']
    expected = {'serialNumber': 'SN-001', 'ncSeries': '다른 NC-1', 'alarm': '0023, SV0401',
                'occurrenceConditions': '예열 후\n첫 공구 교환에서만 발생'}
    for who in ('alice', 'colleague', 'staff'):
        view = clients[who].get(f'{BASE}/{identity}').json()['intake']
        assert {key: view[key] for key in expected} == expected
    assert clients['bob'].get(f'{BASE}/{identity}').status_code == 404

    assert start(clients, identity).status_code == 202
    request = runner.inputs[0]
    assert request['alarm_numbers'] == ['0023', 'SV0401']
    assert request['nc_series'] == expected['ncSeries']
    assert request['occurrence_conditions'] == expected['occurrenceConditions']
    assert 'serial_number' not in request
    prompt = build_prompt(request)
    assert 'Customer reference info (unverified)' in prompt
    assert '다른 NC-1' in prompt and '첫 공구 교환에서만 발생' in prompt and 'SN-001' not in prompt


@pytest.mark.parametrize('extra', [{}, {'serial_number': ' ', 'nc_series': '', 'occurrence_conditions': None}])
def test_optional_fields_do_not_change_required_intake(setup, extra):
    clients, equipment = setup
    minimal = body(equipment[0])
    minimal.pop('alarm_numbers')
    response = clients['alice'].post(BASE, json={**minimal, **extra})
    assert response.status_code == 201
    intake = response.json()['intake']
    assert intake['serialNumber'] is intake['ncSeries'] is intake['occurrenceConditions'] is None
    assert intake['alarm'] == ''


def test_invalid_optional_details_are_rejected_without_creating_requests(setup):
    clients, equipment = setup
    invalid_inputs = [
        {'serial_number': 'X' * 81}, {'nc_series': 'N' * 81}, {'occurrence_conditions': 'A' * 1001},
        {'alarm_numbers': ['A'] * 21}, {'alarm_numbers': ['0' * 81]}, {'alarm_numbers': '2023'},
        {'serial_number': 'S\x00N'}, {'alarm_numbers': ['2\x003']},
    ]
    for invalid in invalid_inputs:
        response = clients['alice'].post(BASE, json={**body(equipment[0]), **invalid})
        assert response.status_code == 422, (invalid, response.text)
    assert clients['alice'].get(BASE).json() == {'requests': []}
