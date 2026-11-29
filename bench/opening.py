from bench.local_batch import pending_actions
from bench.local_store import load_open_sample, read_issue_snapshot, save_open_sample
from design.drafts import COLORS, integer, label
from paper.intake import check_issue_scope
from paper.sides import to_view_position, validate_side


def _read_scope(db, issue_id, class_id, sheet_id=None):
    material = read_issue_snapshot(db, label(issue_id, '领取号'))
    check_issue_scope(material, class_id, sheet_id)
    return material


def open_sample(db, issue_id, class_id, side=None):
    _read_scope(db, issue_id, class_id)
    if side is not None:
        validate_side(side)
    state = load_open_sample(db, issue_id)
    if state is None:
        state = {'side': side or 'front', 'version': 1, 'formal': None, 'acknowledged': 0}
        save_open_sample(db, issue_id, state)
    elif side is not None and side != state['side']:
        return select_side(db, issue_id, class_id, side)
    return project_sample(db, issue_id, class_id)


def select_side(db, issue_id, class_id, side):
    _read_scope(db, issue_id, class_id)
    validate_side(side)
    state = load_open_sample(db, issue_id)
    if state is None:
        raise LookupError('请先开页')
    if state['side'] != side:
        state['side'] = side
        state['version'] += 1
        save_open_sample(db, issue_id, state)
    return project_sample(db, issue_id, class_id)


def project_sample(db, issue_id, class_id):
    material = _read_scope(db, issue_id, class_id)
    state = load_open_sample(db, issue_id)
    if state is None:
        raise LookupError('请先开页')
    formal = state['formal']
    draft = formal['revision'] if formal else material['revision']
    side, width = state['side'], material['width']
    pending = pending_actions(db, issue_id)
    by_color = {action['color']: action for action in pending}
    colors = {}
    for color in COLORS:
        accepted = formal['colors'][color] if formal else None
        action = by_color.get(color)
        mode = action['kind'] if action else accepted['mode'] if accepted else 'unhandled'
        mm, source = draft['positions'][color], draft['revision_id']
        pin_ref = None
        if mode == 'pin' and action:
            mm, source = action['paper_mm'], action['view']['source_revision']
            pin_ref = {'kind': 'operation', 'number': action['seq']}
        elif mode == 'pin':
            mm, source = accepted['paper_mm'], accepted['source_revision']
            pin_ref = {'kind': 'receipt', 'number': formal['receipt_number']}
        colors[color] = {'mode': mode, 'paper_mm': mm, 'view_mm': to_view_position(width, side, mm),
                         'source_revision': source, 'pending': action is not None, 'pin_ref': pin_ref}
    return {
        'class_id': class_id, 'sheet_id': material['sheet_id'], 'issue_id': issue_id, 'width': width,
        'side': side, 'version': state['version'], 'revision_id': draft['revision_id'],
        'colors': colors, 'formal': formal, 'pending_count': len(pending),
        'handoff': state.get('handoff'),
        'pending_views': [{'seq': action['seq'], 'color': action['color'], 'kind': action['kind'],
                           'paper_mm': action['paper_mm'], **action['view']} for action in pending],
    }


def resolve_seen_view(db, fields):
    class_id, sheet_id, issue_id = fields.get('class_id'), fields.get('sheet_id'), fields.get('issue_id')
    _read_scope(db, issue_id, class_id, label(sheet_id, '原纸号'))
    sample = project_sample(db, issue_id, class_id)
    if sample['version'] != integer(fields.get('version'), '原视图号'):
        raise ValueError('原视图已更新，请重新核对网页')
    if fields.get('color') not in COLORS:
        raise ValueError('无法判明色版')
    return sample
