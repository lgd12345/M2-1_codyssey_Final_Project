from app.mail import references


def test_references_use_stored_fsr_numbers_only_and_deduplicate(monkeypatch):
    monkeypatch.delenv('MAIL_PUBLIC_ORIGIN', raising=False)
    result = {'status': 'answered', 'evidence': [
        {'kind': kind, 'title': label} for kind, label in [
            ('fsr', 'FSR-03982'), ('fsr', 'FSR-03982'), ('manual', 'FSR-99999'),
            ('fsr', 'FSR-01829'), ('fsr', '잘못된 번호'), ('fsr', 'FSR-06102'),
        ]
    ]}
    refs = references.build(148, result)
    text = references.render('점검을 요청드립니다.', refs)
    assert [ref['text'] for ref in refs if ref['label'] == '참고 FSR'] == ['FSR-03982', 'FSR-01829', 'FSR-06102']
    assert '참고 FSR: FSR-03982\n참고 FSR: FSR-01829\n참고 FSR: FSR-06102' in text
    assert 'FSR-99999' not in text and '잘못된 번호' not in text


def test_link_without_fsr_does_not_render_a_missing_evidence_placeholder(monkeypatch):
    monkeypatch.setenv('MAIL_PUBLIC_ORIGIN', 'https://support.example.com/')
    refs = references.build(148, None)
    assert references.render('점검 요청', refs) == (
        '점검 요청\n\n요청 상세: 분석·대화 보기 (https://support.example.com/#/cases/CLM-148)')
    assert references.render('점검 요청', []) == '점검 요청'


def test_render_accepts_new_reference_labels_without_special_cases():
    items = [
        {'label': '관련 매뉴얼', 'text': 'ATC 점검 절차 · 42쪽', 'url': 'https://support.example.com/manual'},
        {'label': '작업 기록', 'text': '교체 일지 2번', 'url': None},
    ]
    assert references.render('점검 요청', items) == (
        '점검 요청\n\n관련 매뉴얼: ATC 점검 절차 · 42쪽 (https://support.example.com/manual)\n작업 기록: 교체 일지 2번')
