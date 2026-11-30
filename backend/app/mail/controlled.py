"""Controlled mail v1: only ask for confirmation; no approved technical registry yet."""
from hashlib import sha256
import json
from typing import Literal

Kind = Literal['alarm', 'part_compatibility']
POLICY = 'controlled-confirmation-v1'
QUESTIONS = {
    'alarm': '정지 시점의 실제 알람 번호와 설치된 NC 모델·버전을 확인해 주세요. 확인한 설비에 적용되는 제조사 자료로 알람 설명을 검토해 주세요.',
    'part_compatibility': '설비 식별 정보와 장착 부품번호를 확인해 주세요. 해당 설비에 적용되는 승인된 자료로 대체 부품의 호환 여부를 확인해 주세요.',
}


def render(number: int, kind: Kind) -> tuple[str, str]:
    label = '알람' if kind == 'alarm' else '부품 호환'
    identity = f'CLM-{number:03d}'
    return (f'[{identity}] {label} 확인 요청',
            f'요청 번호: {identity}\n\n'
            f'{QUESTIONS[kind]}\n\n'
            '이 메일은 확인 요청이며 알람의 의미, 부품 호환 또는 실제 고장 원인을 확정하지 않습니다.')


def basis(kind: Kind, request: dict, department_key: str, recipients: list[str]) -> str:
    # The token binds the operator's preview to the material inputs, not to technical truth.
    # No source assertions are rendered in v1, so there is no source authority to pretend to check.
    raw = json.dumps([POLICY, kind, request, department_key, recipients, render(request['id'], kind)],
                     ensure_ascii=False, sort_keys=True, default=str)
    return sha256(raw.encode('utf-8')).hexdigest()
