import json

from design.drafts import label
from handoff.receipts import accepted_operations, canonical, latest_receipt_number
from handoff.reconcile import project_bindings, reconcile_operations
from paper.intake import verify_issue_identity
from paper.issue import issue_material
from paper.sheets import get_sheet
from paper.sides import validate_side

_COLUMNS = ('transfer_id, class_id, sheet_id, issue_id, from_station, to_station, side, '
            'acknowledged, receipt_number, material, operations, formal')


def init_transfers(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS transfers (
            number INTEGER PRIMARY KEY, transfer_id TEXT NOT NULL UNIQUE,
            class_id TEXT NOT NULL, sheet_id TEXT NOT NULL, issue_id TEXT NOT NULL,
            from_station TEXT NOT NULL, to_station TEXT NOT NULL, side TEXT NOT NULL,
            acknowledged INTEGER NOT NULL, receipt_number INTEGER NOT NULL,
            material TEXT NOT NULL, operations TEXT NOT NULL, formal TEXT NOT NULL,
            UNIQUE (class_id, sheet_id)
        );
    ''')


def _payload(row):
    (transfer_id, class_id, sheet_id, issue_id, from_station, to_station, side,
     acknowledged, receipt_number, material, operations, formal) = row
    return {
        'transfer_id': transfer_id, 'class_id': class_id, 'sheet_id': sheet_id,
        'issue_id': issue_id, 'from_station': from_station, 'to_station': to_station,
        'side': side, 'acknowledged': acknowledged, 'receipt_number': receipt_number,
        'material': json.loads(material), 'operations': json.loads(operations),
        'formal': json.loads(formal),
    }


def find_transfer(db, transfer_id):
    row = db.execute('SELECT ' + _COLUMNS + ' FROM transfers WHERE transfer_id=?',
                     (label(transfer_id, '交接号'),)).fetchone()
    return _payload(row) if row else None


def find_transfer_by_sheet(db, class_id, sheet_id):
    row = db.execute('SELECT ' + _COLUMNS + ' FROM transfers WHERE class_id=? AND sheet_id=?',
                     (label(class_id, '班次'), label(sheet_id, '原纸号'))).fetchone()
    return _payload(row) if row else None


def _unaccepted_operations(db, issue, operations):
    if operations is None:
        operations = []
    if not isinstance(operations, list):
        raise ValueError('交接需要有序操作列表')
    accepted = accepted_operations(db, issue.issue_id)
    remaining = []
    for operation in operations:
        if not isinstance(operation, dict):
            raise ValueError('无法判明交接操作对象')
        scope = (operation.get('issue_id'), operation.get('class_id'), operation.get('sheet_id'))
        if scope != (issue.issue_id, issue.class_id, issue.sheet_id):
            raise ValueError('交接操作与原领取资料不符')
        seq = operation.get('seq')
        if type(seq) is not int or seq <= 0:
            raise ValueError('交接操作缺少明确序号')
        if seq in accepted:
            if canonical(operation) != canonical(accepted[seq]):
                raise ValueError('交接操作与已受理记录不符')
            continue
        remaining.append(operation)
    sequences = [operation['seq'] for operation in remaining]
    if sequences != list(range(min(sequences, default=1), min(sequences, default=1) + len(sequences))):
        raise ValueError('交接操作缺失、重复或顺序错误')
    return remaining


def create_transfer(db, fields):
    class_id = label(fields.get('class_id'), '班次')
    sheet_id = label(fields.get('sheet_id'), '原纸号')
    issue_id = label(fields.get('issue_id'), '领取号')
    from_station = label(fields.get('from_station'), '交出工位')
    to_station = label(fields.get('to_station'), '接班工位')
    if from_station == to_station:
        raise ValueError('交接需要另一位工位')
    side = validate_side(fields.get('side'))
    with db:
        db.execute('BEGIN IMMEDIATE')
        try:
            issue = verify_issue_identity(db, issue_id, class_id, sheet_id)
        except LookupError as exc:
            raise ValueError('无法核定交接原纸或领取资料') from exc
        existing = find_transfer_by_sheet(db, issue.class_id, issue.sheet_id)
        if existing is not None:
            retried = _unaccepted_operations(db, issue, fields.get('operations'))
            if (existing['to_station'] == to_station and existing['issue_id'] == issue.issue_id
                    and canonical(retried) == canonical(existing['operations'])):
                return existing
            raise ValueError('该原纸已经交接')
        operations = _unaccepted_operations(db, issue, fields.get('operations'))
        if operations:
            reconcile_operations(db, issue, 'transfer-check', operations)
        material = issue_material(db, issue)
        sheet = get_sheet(db, issue.class_id, issue.sheet_id)
        formal = project_bindings(db, sheet)
        receipt_number = latest_receipt_number(db, issue.class_id, issue.sheet_id)
        if receipt_number == 0:
            formal = None
        else:
            formal['receipt_number'] = receipt_number
        acknowledged = max(accepted_operations(db, issue.issue_id), default=0)
        cursor = db.execute('INSERT INTO transfers (transfer_id, class_id, sheet_id, issue_id, '
                            'from_station, to_station, side, acknowledged, receipt_number, '
                            'material, operations, formal) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                            ('pending', issue.class_id, issue.sheet_id, issue.issue_id, from_station,
                             to_station, side, acknowledged, receipt_number,
                             json.dumps(material, ensure_ascii=False),
                             json.dumps(operations, ensure_ascii=False),
                             json.dumps(formal, ensure_ascii=False)))
        number = cursor.lastrowid
        transfer_id = f'transfer-{number}'
        db.execute('UPDATE transfers SET transfer_id=? WHERE number=?', (transfer_id, number))
        return find_transfer(db, transfer_id)
