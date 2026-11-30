"""Applicability and grade ceilings: only server-observed source metadata can raise the ceiling."""
import asyncio
from itertools import permutations

import pytest
from pydantic_ai.models.test import TestModel

from app.service_requests.analysis import analysis_view
from app.service_requests.analyzer import run_analysis
from app.service_requests.evidence_basis import evidence_tags, level_for, model_relation
from test_service_analyzer import DIGEST, REQUEST, excerpts, output, settings, tools


def manual(digest=DIGEST, **fields):
    return {'kind': 'manual', 'ref': {'document_sha256': digest}, 'crossModel': False, **fields}


def test_cross_model_requires_comparable_codes_and_does_not_guess_fsr_aliases():
    assert model_relation('VMCT-02', 'vmct 02') is False
    assert model_relation('VMCT-02', 'VMCT-11') is True
    assert model_relation('F400', 'VMCT-11') is None
    assert model_relation('F400', 'unknown') is None
    assert 'crossModel' not in evidence_tags({'kind': 'manual', 'title': 'F500 매뉴얼'}, 'F500', 'F400')


def test_manual_title_and_corpus_metadata_expose_only_labelled_nc_and_revision():
    doc = {'kind': 'manual', 'title': 'Troubleshooting FANUC 0i-F Plus (K) Rev.160426'}
    tags = evidence_tags(doc, 'F400', 'F400', request_nc='FANUC 0i-D')
    assert tags == {'manualNc': 'FANUC 0i-F Plus', 'manualRevision': 'Rev.160426', 'crossModel': False,
                    'machine': 'F400', 'ncConflict': True}
    assert 'ncConflict' not in evidence_tags(doc, 'F400', 'F400', request_nc='FANUC 0i')
    generic = evidence_tags({'kind': 'manual', 'title': 'Maintenance'}, None, 'F400', manufacturer='FANUC')
    assert generic == {'manualNc': 'FANUC'}


def test_ceiling_counts_distinct_documents_without_mirrored_text_and_never_raises_the_model():
    one = (manual(), False, 'same content')
    mirror = (manual('b' * 64), False, 'same content')
    other = ({'kind': 'fsr', 'title': 'FSR-00003', 'crossModel': False}, False, None)
    assert level_for('높음', [one, one, mirror])[0] == '중간'
    assert level_for('높음', [one, other])[0] == '높음'
    assert level_for('높음', [(manual(ncConflict=True), True, None)])[0] == '낮음'
    final, basis = level_for('낮음', [one, other])
    assert final == '낮음' and '상한은 높음' in basis


def test_ceiling_is_independent_of_citation_order_with_mirrored_pages():
    shared_a = (manual(), False, 'shared')
    shared_b = (manual('b' * 64), False, 'shared')
    unique_b = (manual('b' * 64), False, 'unique')
    assert {level_for('높음', list(order))[0] for order in permutations((shared_a, shared_b, unique_b))} == {'높음'}
    assert level_for('높음', [shared_a, shared_b])[0] == '중간'


def test_exact_lookup_preserves_page_content_identity_for_deduplication():
    registry = tools()
    title = 'F400 매뉴얼'
    for digest in (DIGEST, 'b' * 64):
        registry._remember({'document_sha256': digest, 'page': 45, 'title': title, 'machine': 'F400',
                            'kind': 'alarm_number', 'normalized': '2023', 'content': '동일 본문'})
    first = registry.available_citations[(DIGEST, 45)]
    second = registry.available_citations[('b' * 64, 45)]
    assert first['content_hash'] == second['content_hash']


@pytest.mark.parametrize('mode,level', [
    ('other model only', '낮음'), ('known model', '중간'), ('unverified group match', '중간'),
    ('exact other code', '중간'), ('exact requested code', '높음'), ('unknown applicability', '중간'),
])
def test_model_output_is_capped_using_only_that_causes_retrieved_sources(monkeypatch, mode, level):
    registry = tools()
    request = {**REQUEST, 'machine': 'VMCT-02'}
    monkeypatch.setattr('app.agent_rag.tools.lookup_identifier', lambda *a, **k: {'matches': []})
    manual_source = {'kind': 'manual', 'document_sha256': DIGEST, 'page': 45}
    fsr_source = {'kind': 'fsr', 'fsr_no': 'FSR-00001'}
    page = {'document_sha256': DIGEST, 'page': 45, 'title': 'FANUC MAINTENANCE Rev.160426',
            'machine': 'VMCT-02' if mode != 'unknown applicability' else 'F400'}
    if mode.startswith('exact'):
        page.update(kind='alarm_number', normalized='2023' if mode == 'exact requested code' else '9999')
    group = [{'kind': 'alarm_number', 'value': '2023'}] if mode == 'unverified group match' else []
    registry._remember(page, matched_identifiers=group)
    registry._remember({'document_sha256': DIGEST, 'page': 45, 'title': page['title']})  # opening doesn't erase metadata
    cited = [fsr_source] if mode == 'other model only' else [manual_source, fsr_source]
    causes = [{'title': '원인', 'level': '높음', 'detail': '설명', 'sources': cited}]
    model = TestModel(call_tools=[], custom_output_args=output(causes=causes, parts=[]))
    result = asyncio.run(run_analysis(request, settings=settings(), tools=registry, model=model, excerpts=excerpts))
    assert result['causes'][0]['level'] == level and result['causes'][0]['levelBasis']
    assert next(e for e in result['evidence'] if e['kind'] == 'fsr')['crossModel'] is True
    if mode == 'unverified group match':
        assert '자동 확인된 것은 아닙니다' in result['evidence'][0]['note']


def test_old_analysis_gets_display_badges_without_mutating_saved_grade():
    old = {'summary': '요약', 'causes': [{'level': '높음'}], 'steps': [], 'questions': [], 'parts': [], 'status': 'answered',
           'case_search': 'ok', 'evidence': [{'kind': 'fsr', 'title': 'FSR-01143', 'source': 'FSR-01143 · VMCT-11'},
                                            {'kind': 'manual', 'title': 'Maintenance Rev.160426', 'source': 'p.8'}]}
    view = analysis_view(old, 'VMCT-02')
    assert view['evidence'][0]['crossModel'] is True
    assert view['evidence'][1]['manualRevision'] == 'Rev.160426'
    assert view['causes'] == [{'level': '높음'}] and 'crossModel' not in old['evidence'][0]
