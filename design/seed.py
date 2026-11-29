import json
from pathlib import Path

from design.drafts import integer, parse_draft
from design.revisions import load_current_revision, load_revision, save_revision, set_current_revision
from design.register import check_registration
from paper.sheets import list_class_widths, register_sheet

SAMPLE_FILES = {'class': 'class.json', 'sparse': 'sparse.json'}


def load_class_seed(name='class'):
    if name not in SAMPLE_FILES:
        raise ValueError('未知班次样例')
    path = Path(__file__).resolve().parents[1] / 'samples' / SAMPLE_FILES[name]
    with path.open(encoding='utf-8') as stream:
        return json.load(stream)


def install_class_seed(db, seed):
    draft = parse_draft({**seed['draft'], 'class_id': seed['class_id']}, source='班次样例')
    with db:
        db.execute('BEGIN IMMEDIATE')
        sheets = [register_sheet(db, draft.class_id, item['sheet_id'],
                                 integer(item['width'], '纸宽'), preserve=True).payload()
                  for item in seed['sheets']]
        try:
            initial = load_revision(db, draft.class_id, draft.revision_id)
        except LookupError:
            check_registration(draft, list_class_widths(db, draft.class_id))
            initial = save_revision(db, draft)
        try:
            current = load_current_revision(db, draft.class_id)
        except LookupError:
            check_registration(initial, list_class_widths(db, draft.class_id))
            set_current_revision(db, initial)
            current = initial
    return {'class_id': draft.class_id, 'current_revision': current.revision_id, 'sheets': sheets}
