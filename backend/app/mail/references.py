"""Server-owned references for ordinary department mail. Never take references from model output."""
from __future__ import annotations

import os
import re
from typing import TypedDict
from urllib.parse import urlsplit

FSR_NUMBER = re.compile(r'FSR-[0-9]{1,12}')


class Reference(TypedDict):
    label: str
    text: str
    url: str | None


def build(number: int, result: dict | None) -> list[Reference]:
    refs: list[Reference] = []
    if result and result.get('status') == 'answered':
        ids = dict.fromkeys(e['title'] for e in result.get('evidence', [])
                            if e.get('kind') == 'fsr' and FSR_NUMBER.fullmatch(e.get('title', '')))
        refs.extend({'label': '참고 FSR', 'text': fsr, 'url': None} for fsr in list(ids)[:3])
        if ids:
            refs.append({'label': '안내', 'text': '참고 사례는 기종이 다를 수 있으므로 현장 확인이 필요합니다.',
                         'url': None})
    origin = os.getenv('MAIL_PUBLIC_ORIGIN', '').strip().rstrip('/')
    try:
        url = urlsplit(origin)
        if (url.scheme in ('http', 'https') and url.hostname and url.username is None
                and not (url.path or url.query or url.fragment)
                and not re.search(r'[\s\\]', origin)):
            refs.append({'label': '요청 상세', 'text': '분석·대화 보기', 'url': f'{origin}/#/cases/CLM-{number:03d}'})
    except ValueError:
        pass
    return refs


def fetch(connection, number: int) -> list[Reference]:
    row = connection.execute('''SELECT result FROM service_analysis WHERE request_id=%s AND status='succeeded'
                                ORDER BY created_at DESC, id DESC LIMIT 1''', (number,)).fetchone()
    return build(number, row[0] if row else None)


def render(body: str, refs: list[Reference]) -> str:
    lines = [f"{ref['label']}: {ref['text']}" + (f" ({ref['url']})" if ref['url'] else '') for ref in refs]
    return '\n'.join([body, '', *lines]) if lines else body
