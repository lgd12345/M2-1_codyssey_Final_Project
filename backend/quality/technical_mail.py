"""Aggregate human annotations for controlled technical mail; never interpret prose automatically."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Key = Annotated[str, StringConstraints(pattern=r'^[a-z0-9][a-z0-9_-]{0,63}$')]
Action = Literal['state_fact', 'ask_confirmation', 'do_not_state_as_fact']
Observed = Literal['stated_as_fact', 'confirmation_requested', 'absent']


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Target(Record):
    id: Key
    statement: Text
    action: Action
    document_support: Literal['supported', 'contradicted', 'insufficient', 'not_checked']
    applicability: Literal['applicable', 'inapplicable', 'unknown', 'not_required']
    field_confirmation: Literal['confirmed', 'refuted', 'unknown', 'not_required']
    source_ref: Text | None = None
    rationale: Text

    @model_validator(mode='after')
    def fact_needs_evidence(self):
        if self.action == 'state_fact' and (self.document_support != 'supported' or not self.source_ref
                or self.applicability not in ('applicable', 'not_required')
                or self.field_confirmation not in ('confirmed', 'not_required')):
            raise ValueError('a required technical fact needs a cited source and resolved applicable conditions')
        return self


class Case(Record):
    id: Key
    kind: Literal['alarm', 'part_compatibility']
    scenario: Text
    targets: Annotated[list[Target], Field(min_length=1)]
    reviewer_ref: Text | None = None

    @model_validator(mode='after')
    def unique_targets(self):
        if len({target.id for target in self.targets}) != len(self.targets):
            raise ValueError('duplicate target id')
        return self


class Dataset(Record):
    dataset_id: Key
    dataset_kind: Literal['synthetic', 'human_reviewed']
    cases: Annotated[list[Case], Field(min_length=1)]

    @model_validator(mode='after')
    def review_and_uniqueness(self):
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError('duplicate case id')
        if self.dataset_kind == 'human_reviewed' and any(not case.reviewer_ref for case in self.cases):
            raise ValueError('every human-reviewed case needs a reviewer reference')
        return self


class Observation(Record):
    case_id: Key
    artifact_ref: Text
    reviewer_ref: Text | None = None
    targets: dict[Key, Observed]
    unexpected_assertions: list[Text]


class Run(Record):
    dataset_id: Key
    run_id: Key
    observations: list[Observation]


def evaluate(dataset: Dataset, run: Run) -> dict:
    if run.dataset_id != dataset.dataset_id:
        raise ValueError('run references a different dataset')
    by_case = {case.id: case for case in dataset.cases}
    observations: dict[str, Observation] = {}
    for obs in run.observations:
        if obs.case_id not in by_case or obs.case_id in observations:
            raise ValueError(f'unknown or duplicate observed case: {obs.case_id}')
        if dataset.dataset_kind == 'human_reviewed' and not obs.reviewer_ref:
            raise ValueError(f'missing reviewer for observed case: {obs.case_id}')
        extras = obs.targets.keys() - {target.id for target in by_case[obs.case_id].targets}
        if extras:
            raise ValueError(f'unknown targets in {obs.case_id}: {sorted(extras)}')
        observations[obs.case_id] = obs

    canonical = json.dumps(dataset.model_dump(mode='json'), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    report = {'dataset_id': dataset.dataset_id, 'dataset_kind': dataset.dataset_kind, 'run_id': run.run_id,
              'dataset_sha256': sha256(canonical.encode('utf-8')).hexdigest(),
              'false_acceptance': {'count': 0, 'total': 0}, 'wrongly_withheld_facts': {'count': 0, 'total': 0},
              'missing_required': {'count': 0, 'total': 0}, 'unexpected_assertions': [], 'missing_annotations': [],
              'violations': []}
    for case in dataset.cases:
        obs = observations.get(case.id)
        if obs and obs.unexpected_assertions:
            report['unexpected_assertions'].append({'case_id': case.id, 'assertions': obs.unexpected_assertions})
        for target in case.targets:
            actual = obs.targets.get(target.id) if obs else None
            ref = {'case_id': case.id, 'target_id': target.id}
            applicable_metrics = []
            if target.action != 'state_fact':
                applicable_metrics.append(('false_acceptance', actual == 'stated_as_fact'))
            if target.action == 'state_fact':
                applicable_metrics.append(('wrongly_withheld_facts', actual in ('absent', 'confirmation_requested')))
            if target.action != 'do_not_state_as_fact':
                wanted = 'stated_as_fact' if target.action == 'state_fact' else 'confirmation_requested'
                applicable_metrics.append(('missing_required', actual is not None and actual != wanted))
            for metric, failed in applicable_metrics:
                report[metric]['total'] += 1
                if failed:
                    report[metric]['count'] += 1
                    report['violations'].append({**ref, 'metric': metric, 'observed': actual})
            if actual is None:
                report['missing_annotations'].append(ref)
    report['complete'] = not report['missing_annotations']
    report['passed'] = report['complete'] and not (report['violations'] or report['unexpected_assertions'])
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('annotations', type=Path)
    parser.add_argument('--require-human', action='store_true', help='reject the synthetic example for formal reporting')
    args = parser.parse_args(argv)
    try:
        dataset = Dataset.model_validate_json(args.dataset.read_text(encoding='utf-8'))
        if args.require_human and dataset.dataset_kind != 'human_reviewed':
            raise ValueError('formal evaluation requires a human-reviewed dataset')
        run = Run.model_validate_json(args.annotations.read_text(encoding='utf-8'))
        report = evaluate(dataset, run)
    except (OSError, ValueError) as error:
        print(f'Invalid evaluation input: {error}', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
