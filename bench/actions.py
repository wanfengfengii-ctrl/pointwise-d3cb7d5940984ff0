from bench.local_batch import record_action
from bench.opening import resolve_seen_view
from paper.sides import to_paper_position


def apply_color_action(db, fields):
    sample = resolve_seen_view(db, fields)
    kind, color = fields.get('kind'), fields['color']
    if kind not in ('pin', 'follow'):
        raise ValueError('无法判明办理动作')
    seen = sample['colors'][color]
    paper_mm = None
    if kind == 'pin':
        paper_mm = to_paper_position(sample['width'], sample['side'], seen['view_mm'])
        if paper_mm is None:
            raise ValueError('该色没有可固定落点')
    operation = {key: sample[key] for key in ('class_id', 'sheet_id', 'issue_id')}
    operation.update(color=color, kind=kind, paper_mm=paper_mm, view={
        'version': sample['version'], 'side': sample['side'], 'revision_id': sample['revision_id'],
        'view_mm': seen['view_mm'], 'source_revision': seen['source_revision'], 'pin_ref': seen['pin_ref'],
    })
    return record_action(db, sample['issue_id'], operation)
