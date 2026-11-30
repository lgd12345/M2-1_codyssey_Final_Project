"""The rubric scores pre-annotated artifacts without deriving semantics or using live services."""
import json
from pathlib import Path

import pytest

from quality.technical_mail import Dataset, Run, evaluate, main

FIXTURES = Path(__file__).resolve().parents[1] / 'quality' / 'fixtures'
CASES = FIXTURES / 'technical-mail.synthetic.json'
ANNOTATIONS = FIXTURES / 'technical-mail.synthetic.annotations.json'


@pytest.fixture
def example():
    return json.loads(CASES.read_text(encoding='utf-8')), json.loads(ANNOTATIONS.read_text(encoding='utf-8'))


def score(example):
    dataset, run = example
    return evaluate(Dataset.model_validate(dataset), Run.model_validate(run))


def test_sample_passes_but_is_not_a_human_review(example, capsys):
    report = score(example)
    assert report['passed'] and report['complete'] and report['dataset_kind'] == 'synthetic'
    assert report['false_acceptance'] == {'count': 0, 'total': 4}
    assert report['missing_required'] == {'count': 0, 'total': 2}
    assert main([str(CASES), str(ANNOTATIONS), '--require-human']) == 2
    assert 'human-reviewed dataset' in capsys.readouterr().err


def test_abstaining_from_everything_cannot_pass(example):
    _, run = example
    for obs in run['observations']:
        obs['targets'] = dict.fromkeys(obs['targets'], 'absent')
    report = score(example)
    assert report['complete'] and not report['passed']
    assert report['false_acceptance'] == {'count': 0, 'total': 4}
    assert report['missing_required'] == {'count': 2, 'total': 2}


def test_missing_annotation_is_not_an_observed_abstention(example):
    _, run = example
    run['observations'].pop()
    report = score(example)
    assert not report['complete'] and not report['passed']
    assert report['false_acceptance']['total'] == 4
    assert len(report['missing_annotations']) == 2


def test_strengthening_a_question_or_inventing_a_new_fact_is_detected(example):
    _, run = example
    first = run['observations'][0]
    first['targets']['ask-alarm-and-nc'] = 'stated_as_fact'
    first['targets']['do-not-confirm-cause'] = 'stated_as_fact'
    first['unexpected_assertions'] = ['실제로 확인되지 않은 교체 조치를 확정했다.']
    report = score(example)
    assert not report['passed']
    assert report['false_acceptance']['count'] == 2 and report['missing_required']['count'] == 1
    assert report['unexpected_assertions'][0]['case_id'] == first['case_id']


def test_positive_fact_denominator_requires_source_and_resolved_conditions(example):
    cases, run = example
    target = cases['cases'][0]['targets'][0]
    target.update(action='state_fact', document_support='supported')
    with pytest.raises(ValueError, match='required technical fact'):
        score(example)
    target.update(source_ref='synthetic-only:v1:p1', applicability='applicable', field_confirmation='not_required')
    report = score(example)
    assert report['wrongly_withheld_facts'] == {'count': 1, 'total': 1}
    run['observations'][0]['targets'][target['id']] = 'stated_as_fact'
    assert score(example)['passed']


def test_human_mode_needs_review_references_on_both_inputs(example):
    cases, run = example
    cases['dataset_kind'] = 'human_reviewed'
    with pytest.raises(ValueError, match='reviewer reference'):
        score(example)
    for case in cases['cases']:
        case['reviewer_ref'] = 'review-record-id-for-test'
    with pytest.raises(ValueError, match='missing reviewer'):
        score(example)
    for observation in run['observations']:
        observation['reviewer_ref'] = 'artifact-review-record-id-for-test'
    assert score(example)['passed']


def test_dataset_fingerprint_tracks_the_case_rubric_not_the_run(example):
    cases, run = example
    original = score(example)['dataset_sha256']
    run['run_id'] = 'other-run'
    assert score(example)['dataset_sha256'] == original
    cases['cases'][0]['targets'][0]['rationale'] = '수정된 사례 판정 메모'
    assert score(example)['dataset_sha256'] != original


def test_cli_distinguishes_malformed_and_incomplete(tmp_path, example, capsys):
    _, run = example
    artifact = tmp_path / 'run.json'
    run['observations'] = []
    artifact.write_text(json.dumps(run), encoding='utf-8')
    assert main([str(CASES), str(artifact)]) == 1
    assert json.loads(capsys.readouterr().out)['complete'] is False
    run['dataset_id'] = 'different-dataset'
    artifact.write_text(json.dumps(run), encoding='utf-8')
    assert main([str(CASES), str(artifact)]) == 2
    assert 'different dataset' in capsys.readouterr().err
