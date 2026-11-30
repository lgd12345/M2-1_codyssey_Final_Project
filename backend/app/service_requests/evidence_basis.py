"""Conservative applicability metadata and cause-level ceiling, based on retrieved records only."""
from __future__ import annotations

import re
import unicodedata
from itertools import combinations

LEVELS = ('낮음', '중간', '높음')
_REVISION = re.compile(r'\bRev(?:ision)?\.?\s*([0-9][0-9A-Za-z]*(?:[._/-][0-9A-Za-z]+)*)', re.I)
_FANUC_SERIES = re.compile(r'\b(0i|(?:16|18|21|30|31|32)i)(?:[- ](?:MODEL\s+)?([A-F])\b)?(?:\s+(PLUS)\b)?\b', re.I)
_SIEMENS_SERIES = re.compile(r'\b(828D|840D)(?:\s+(SL|PL)\b)?\b', re.I)


def _machine_key(value: str | None) -> str:
    return re.sub(r'[\s_-]+', '', unicodedata.normalize('NFKC', value or '').upper())


def model_relation(request_machine: str | None, source_machine: str | None) -> bool | None:
    """True is known different, False is confirmed same; no guessed mapping from F-series to FSR codes."""
    left, right = _machine_key(request_machine), _machine_key(source_machine)
    a, b = (re.fullmatch(r'([A-Z]+)\d+[A-Z0-9]*', value) for value in (left, right))
    if not a or not b or a[1] != b[1]:
        return None
    return left != right


def _nc_signatures(text: str) -> list[tuple[str, str, str]]:
    labels = [('FANUC', f'{match[1][:-1]}i', ('-' + match[2].upper() if match[2] else '')
               + (' Plus' if match[3] else '')) for match in _FANUC_SERIES.finditer(text)]
    labels += [('SIEMENS', match[1].upper(), (' ' + match[2].lower() if match[2] else ''))
               for match in _SIEMENS_SERIES.finditer(text)]
    for brand in ('FANUC', 'SIEMENS'):
        if not any(item[0] == brand for item in labels) and re.search(r'\b' + brand + r'\b', text, re.I):
            labels.append((brand, '', ''))
    return list(dict.fromkeys(labels))


def _clearly_different(a, b) -> bool:
    return a[0] != b[0] or bool(a[1] and b[1] and (a[1] != b[1] or (a[2] and b[2] and a[2] != b[2])))


def evidence_tags(entry: dict, machine: str | None, request_machine: str | None, *, manufacturer: str = '',
                  request_nc: str = '') -> dict:
    tags = {}
    if machine and _machine_key(machine) not in {'UNKNOWN', 'NONE', 'NA'}:
        tags['machine'] = machine
    # Unequal manual aliases do not prove incompatibility: corpus pages can be shared by multiple models.
    relation = model_relation(request_machine, machine)
    if relation is False or (relation is True and entry['kind'] == 'fsr'):
        tags['crossModel'] = relation
    if entry['kind'] == 'manual':
        revision = _REVISION.search(entry['title'])
        labels = _nc_signatures(f"{entry['title']} {manufacturer}")
        if revision:
            tags['manualRevision'] = f'Rev.{revision[1]}'
        if labels:
            tags['manualNc'] = ' / '.join(f'{brand} {series}{version}'.strip() for brand, series, version in labels)
        current = _nc_signatures(request_nc)
        if current and labels and all(_clearly_different(a, b) for a in current for b in labels):
            tags['ncConflict'] = True
    return tags


def level_for(model_level: str, sources: list[tuple[dict, bool, str | None]]) -> tuple[str, str]:
    """Only distinct documents/FSRs with confirmed model applicability can justify a high ceiling."""
    same = [(entry, exact, digest) for entry, exact, digest in sources
            if entry.get('crossModel') is False and not entry.get('ncConflict')]
    # A valid pair needs different records and, where known, different page content.
    # Test pairs rather than taking the first page per PDF: mirrored pages must not make order affect the grade.
    records = [((entry['kind'], entry['ref']['document_sha256'] if entry['kind'] == 'manual' else entry['title']), content)
               for entry, _, content in same]
    independent = any(left != right and (not left_content or left_content != right_content)
                      for (left, left_content), (right, right_content) in combinations(records, 2))
    if any(exact for _, exact, _ in same):
        cap, basis = '높음', '동일 기종 자료에서 접수 식별자가 정확히 일치합니다.'
    elif independent:
        cap, basis = '높음', '동일 기종의 서로 다른 근거가 2건 이상입니다.'
    elif same:
        cap, basis = '중간', '동일 기종 근거가 1건이며 접수 식별자 정확 일치는 확인되지 않았습니다.'
    elif sources and all(entry.get('crossModel') is True or entry.get('ncConflict') for entry, _, _ in sources):
        cap, basis = '낮음', '인용한 근거가 타 기종 사례이거나 요청 NC와 표기가 다릅니다.'
    else:
        cap, basis = '중간', '증상 관련 참고 자료이며 요청 기종에 적용할 수 있는지 확인되지 않았습니다.'
    if LEVELS.index(model_level) < LEVELS.index(cap):
        return model_level, f'{basis} 근거 기준 상한은 {cap}이며 AI가 제안한 더 낮은 등급을 유지했습니다.'
    return cap, basis
