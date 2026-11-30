"""The type hint: a clearly better-fitting type is suggested, an unclear or consistent choice is left alone. No database."""
import pytest

from app.service_requests.reason_check import RULES, suggest_reason

# Messages and types of real demo requests: a correct choice must never be second-guessed.
CONSISTENT = [
    ('공구 교환 이상', '가공 중 알람 1001 및 2045가 표시된 뒤 ATC 매거진 공구 교환 동작이 멈춥니다. 재시작 후에도 동일 증상이 반복됩니다.'),
    ('공구 교환 이상', '[평가 테스트] 가공 중 알람 2023이 표시되면서 ATC 매거진 공구 교환이 중간에 멈춥니다. 매거진 POT DOWN 이후 다음 동작으로 넘어'),
    ('공구 교환 이상', '매거진 TOOL POT의 UP/DOWN 신호가 정상적으로 들어오지 않아 ATC가 작동하지 않습니다. 알람 2023이 함께 발생합니다.'),
    ('공구 교환 이상', '[발표 시연] VMCT-02 공구 교환 중 ATC 암이 중간 위치에서 멈춥니다. 최근에는 매거진에서 공구를 꺼내 스핀들로 이동하는 도중 정지가'),
    ('교육·기술지원', '[평가 테스트] 다음 달 신입 작업자 2명이 들어옵니다. ATC 매거진에 공구를 새로 등록하고 공구 번호를 바꾸는 방법을 교육받고 싶습니다.'),
    ('알람·전장 이상', '전원 투입 직후 서보 관련 알람이 뜨고 비상정지 해제가 되지 않습니다. 알람 번호 4011.'),
    ('이송축 이상', 'X축 이송 후 위치가 0.03mm 정도 어긋나고 저속에서 덜컹거리는 소리가 납니다.'),
    ('유압·공압·윤활 이상', '가공 중 윤활유 압력 저하 경보가 뜨고 30분쯤 지나면 이송이 멈춥니다. 알람 번호 9917이 같이 표시됩니다.'),
    ('가공 정밀도 이상', '소재 가공시 열변위 과다로 인한 소재 치수 오차 과다'),
    ('스핀들 이상', '주축 발열'),
    ('스핀들 이상', '스핀들이 회전할 때 진동과 소음이 발생합니다.'),
]


@pytest.mark.parametrize('reason,message', CONSISTENT)
def test_a_consistent_choice_is_not_second_guessed(reason, message):
    assert suggest_reason(message, reason) is None


def test_the_reported_case_a_spindle_noise_filed_as_tool_change_is_flagged():
    # The user feedback case (CLM-147): "주축 이음" registered as "공구 교환 이상".
    assert suggest_reason('주축 회전시 1000rpm 이상에서 이음 발생', '공구 교환 이상') == '스핀들 이상'
    assert suggest_reason('주축 이음', '공구 교환 이상') == '스핀들 이상'


@pytest.mark.parametrize('message,selected,expected', [
    ('ATC 매거진 공구 교환 중 멈춥니다', '스핀들 이상', '공구 교환 이상'),
    ('X축 이송 중 서보 알람이 뜨고 위치가 어긋납니다', '유압·공압·윤활 이상', '이송축 이상'),
    ('윤활 오일 압력이 떨어집니다', '기타 증상', '유압·공압·윤활 이상'),
    ('가공 치수 오차가 커지고 열변위가 의심됩니다', '공구 교환 이상', '가공 정밀도 이상'),
])
def test_a_clearly_better_fitting_type_is_suggested(message, selected, expected):
    assert suggest_reason(message, selected) == expected


def test_thin_or_ambiguous_evidence_suggests_nothing():
    assert suggest_reason('', '공구 교환 이상') is None
    assert suggest_reason('이상합니다', '공구 교환 이상') is None
    assert suggest_reason('주축이 이상합니다', '공구 교환 이상') is None  # one keyword is not enough
    assert suggest_reason('ATC 매거진 주축 회전', '이송축 이상') is None  # two types fit equally: no guess


def test_every_rule_key_is_a_selectable_reason():
    from app.service_requests.routes import Reason
    from typing import get_args
    assert set(RULES) == set(get_args(Reason))
