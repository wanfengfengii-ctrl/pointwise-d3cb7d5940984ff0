from design.drafts import COLORS, SQLITE_MAX, label
from design.revisions import load_current_revision, load_revision
from handoff.bindings import ColorBinding, read_bindings
from handoff.receipts import accepted_operations, find_receipt_number
from paper.sides import check_paper_position, to_paper_position, to_view_position, validate_side


def _positive_number(value):
    return type(value) is int and 0 < value <= SQLITE_MAX


def _reference_position(db, issue, operation, view, history, draft):
    color = operation['color']
    pin_ref = view.get('pin_ref')
    if pin_ref is None:
        return draft.positions[color], draft.revision_id
    if not isinstance(pin_ref, dict):
        raise ValueError('无法判明原视图的固定依据')
    number = pin_ref.get('number')
    if not _positive_number(number):
        raise ValueError('无法判明原视图的固定记录号')
    if pin_ref.get('kind') == 'operation':
        prior = history.get(number)
        if not prior or prior['color'] != color or prior['kind'] != 'pin':
            raise ValueError('原视图所用的本地固定不可复核')
        return prior['paper_mm'], prior['view']['source_revision']
    if pin_ref.get('kind') == 'receipt':
        receipt = find_receipt_number(db, number)
        if receipt and (receipt.formal['class_id'], receipt.formal['sheet_id']) == (issue.class_id, issue.sheet_id):
            binding = receipt.formal['colors'][color]
            if binding['mode'] == 'pin':
                return binding['paper_mm'], binding['source_revision']
    raise ValueError('原视图所用的正式固定不可复核')


def resolve_operation_evidence(db, issue, operation, history):
    view = operation.get('view')
    if not isinstance(view, dict) or not {'version', 'side', 'revision_id', 'view_mm',
                                         'source_revision', 'pin_ref'} <= view.keys():
        raise ValueError('无法判明原视图')
    version = view['version']
    previous = history.get(operation['seq'] - 1)
    if not _positive_number(version) or (previous and version <= previous['view']['version']):
        raise ValueError('原视图序号与办理顺序冲突')
    side = validate_side(view['side'])
    try:
        draft = load_revision(db, issue.class_id, view['revision_id'])
    except LookupError as exc:
        raise ValueError('原视图修订不存在') from exc
    expected_paper, source = _reference_position(db, issue, operation, view, history, draft)
    observed = check_paper_position(issue.width, view['view_mm'])
    if (to_view_position(issue.width, side, expected_paper) != observed
            or view['source_revision'] != source):
        raise ValueError('无法从原视图核对逐色落点和稿源')
    paper_mm = check_paper_position(issue.width, operation.get('paper_mm'))
    if operation['kind'] == 'pin':
        if paper_mm is None or paper_mm != to_paper_position(issue.width, side, observed):
            raise ValueError('固定实位与原视图不符')
    elif paper_mm is not None:
        raise ValueError('跟版办理携带了固定实位')
    return source


def reconcile_operations(db, issue, batch_id, operations):
    if not isinstance(operations, list) or not operations:
        raise ValueError('回交需要非空有序操作')
    history = accepted_operations(db, issue.issue_id)
    next_sequence = max(history, default=0) + 1
    changes = {}
    for operation in operations:
        if not isinstance(operation, dict):
            raise ValueError('无法判明操作对象')
        scope = (operation.get('issue_id'), operation.get('class_id'), operation.get('sheet_id'))
        if scope != (issue.issue_id, issue.class_id, issue.sheet_id):
            raise ValueError('操作与原领取资料不符')
        color = operation.get('color')
        kind = operation.get('kind')
        seq = operation.get('seq')
        if color not in COLORS or kind not in ('pin', 'follow'):
            raise ValueError('无法判明色版或办理动作')
        if not _positive_number(seq) or seq != next_sequence:
            raise ValueError('回交操作缺失、重复或顺序错误')
        source = resolve_operation_evidence(db, issue, operation, history)
        changes[color] = ColorBinding(color, kind, operation.get('paper_mm'), source,
                                      operation['view'], batch_id)
        history[seq] = operation
        next_sequence += 1
    return changes


def project_bindings(db, sheet):
    current = load_current_revision(db, sheet.class_id)
    bindings = read_bindings(db, sheet.class_id, sheet.sheet_id)
    colors = {}
    for color in COLORS:
        binding = bindings.get(color)
        mode = binding.mode if binding else 'unhandled'
        if mode == 'pin':
            mm, source = binding.paper_mm, binding.source_revision
        elif mode == 'follow':
            mm, source = current.positions[color], current.revision_id
        else:
            mm, source = None, None
        colors[color] = {
            'mode': mode, 'paper_mm': check_paper_position(sheet.width, mm), 'source_revision': source,
            'evidence': binding.evidence if binding else None,
            'batch_id': binding.batch_id if binding else None,
        }
    return {**sheet.payload(), 'revision': current.payload(), 'colors': colors}
