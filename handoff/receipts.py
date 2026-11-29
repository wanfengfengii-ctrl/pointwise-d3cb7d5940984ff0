from dataclasses import dataclass
import json


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


@dataclass(frozen=True)
class BatchReceipt:
    number: int
    batch_id: str
    request: str
    formal: dict

    def payload(self):
        return {
            'receipt_id': f'receipt-{self.number}', 'batch_id': self.batch_id,
            'formal': {**self.formal, 'receipt_number': self.number},
        }


def init_receipts(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS receipts (
            number INTEGER PRIMARY KEY, batch_id TEXT NOT NULL UNIQUE, class_id TEXT NOT NULL,
            sheet_id TEXT NOT NULL, issue_id TEXT NOT NULL, request TEXT NOT NULL, formal TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS receipt_sheet ON receipts (class_id, sheet_id, number);
        CREATE INDEX IF NOT EXISTS receipt_issue ON receipts (issue_id, number);
    ''')


def _receipt(row):
    if row is None:
        return None
    number, batch_id, request, formal = row
    return BatchReceipt(number, batch_id, request, json.loads(formal))


def find_receipt(db, batch_id):
    return _receipt(db.execute('SELECT number, batch_id, request, formal FROM receipts WHERE batch_id=?',
                               (batch_id,)).fetchone())


def find_receipt_number(db, number):
    return _receipt(db.execute('SELECT number, batch_id, request, formal FROM receipts WHERE number=?',
                               (number,)).fetchone())


def latest_receipt_number(db, class_id, sheet_id):
    return db.execute('SELECT coalesce(max(number), 0) FROM receipts WHERE class_id=? AND sheet_id=?',
                      (class_id, sheet_id)).fetchone()[0]


def accepted_operations(db, issue_id):
    rows = db.execute('SELECT request FROM receipts WHERE issue_id=? ORDER BY number', (issue_id,))
    return {operation['seq']: operation for (request,) in rows
            for operation in json.loads(request)['operations']}


def first_accepted_issue(db, class_id, sheet_id):
    row = db.execute('SELECT issue_id FROM receipts WHERE class_id=? AND sheet_id=? '
                     'ORDER BY number LIMIT 1', (class_id, sheet_id)).fetchone()
    return row[0] if row else None


def save_receipt(db, batch, formal):
    request = canonical(batch)
    cursor = db.execute('INSERT INTO receipts (batch_id, class_id, sheet_id, issue_id, request, formal) '
                        'VALUES (?, ?, ?, ?, ?, ?)',
                        (batch['batch_id'], batch['class_id'], batch['sheet_id'], batch['issue_id'],
                         request, canonical(formal)))
    return BatchReceipt(cursor.lastrowid, batch['batch_id'], request, formal)
