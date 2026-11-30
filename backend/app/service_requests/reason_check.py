"""Rule-based check of the request type a customer chose against what the message describes.

It is a hint, never a decision: the customer may keep the chosen type and an operator confirms or corrects it later.
Plain keyword rules are used on purpose: instant, free, deterministic and testable. When the evidence is thin or
ambiguous nothing is suggested, so a wrong warning is rarer than a missed one.
"""
from __future__ import annotations

import re

# Keywords are compared against the message with whitespace removed and lower-cased.
RULES: dict[str, tuple[str, ...]] = {
    '공구 교환 이상': ('atc', '공구교환', '공구교체', '매거진', 'toolpot', '툴포트', '공구클램프', '공구언클램프',
                  '공구암', 'potdown', 'potup'),
    '스핀들 이상': ('주축', '스핀들', 'spindle', 'rpm', '이음', '소음', '진동', '발열', '베어링', '회전'),
    '이송축 이상': ('이송축', 'x축', 'y축', 'z축', '이송', '서보', '백래시', '볼스크류', '리니어', 'lm가이드', '원점복귀', '어긋'),
    '유압·공압·윤활 이상': ('유압', '공압', '윤활', '오일', '에어', '압력', '그리스', '누유', '누설'),
    '알람·전장 이상': ('알람', '전원', '비상정지', '전장', '제어기', '배터리', '통신', '모니터', '퓨즈', '차단기', '인버터'),
    '가공 정밀도 이상': ('정밀도', '치수', '오차', '열변위', '진원도', '진직도', '표면거칠기', '공차', '가공면', '편차'),
    '부품 교체·문의': ('부품', '재고', '구매', '견적', '납기', '교체', '단가', '주문'),
    '교육·기술지원': ('교육', '사용법', '사용방법', '신입', '가르', '연수', '조작방법', '설정방법'),
    '기타 증상': (),
}
MIN_HITS = 2  # one stray word is not enough to second-guess the customer


def _normalise(message: str) -> str:
    return re.sub(r'\s+', '', message or '').lower()


def reason_scores(message: str) -> dict[str, int]:
    text = _normalise(message)
    return {reason: sum(1 for keyword in keywords if keyword in text) for reason, keywords in RULES.items()}


def suggest_reason(message: str, selected: str) -> str | None:
    """The type the message fits clearly better than the selected one, or None when the choice is not contradicted."""
    scores = reason_scores(message)
    top = max(scores.values())
    leaders = [reason for reason, score in scores.items() if score == top]
    if top < MIN_HITS or len(leaders) != 1:
        return None  # too little evidence, or two types fit equally: do not guess
    best = leaders[0]
    if best == selected or scores.get(selected, 0) >= top:
        return None
    return best
