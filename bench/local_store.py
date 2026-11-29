import json


def _dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def init_station(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS issue_snapshots (issue_id TEXT PRIMARY KEY, material TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS open_samples (
            issue_id TEXT PRIMARY KEY REFERENCES issue_snapshots, state TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS action_log (
            issue_id TEXT NOT NULL REFERENCES open_samples, seq INTEGER NOT NULL, operation TEXT NOT NULL,
            PRIMARY KEY (issue_id, seq)
        );
        CREATE TABLE IF NOT EXISTS station_batches (
            batch_id TEXT PRIMARY KEY, issue_id TEXT NOT NULL REFERENCES open_samples,
            first_seq INTEGER NOT NULL, last_seq INTEGER NOT NULL, payload TEXT NOT NULL, receipt TEXT,
            UNIQUE (issue_id, first_seq)
        );
    ''')


def store_issue_snapshot(db, material):
    issue_id = material['issue_id']
    snapshot = _dump(material)
    db.execute('INSERT OR IGNORE INTO issue_snapshots VALUES (?, ?)', (issue_id, snapshot))
    if _dump(read_issue_snapshot(db, issue_id)) != snapshot:
        raise ValueError('同一领取号的材料不一致')


def read_issue_snapshot(db, issue_id):
    row = db.execute('SELECT material FROM issue_snapshots WHERE issue_id=?', (issue_id,)).fetchone()
    if row is None:
        raise LookupError('此工位没有该领取资料')
    return json.loads(row[0])


def load_open_sample(db, issue_id):
    row = db.execute('SELECT state FROM open_samples WHERE issue_id=?', (issue_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save_open_sample(db, issue_id, state):
    db.execute('INSERT INTO open_samples VALUES (?, ?) ON CONFLICT(issue_id) DO UPDATE SET state=excluded.state',
               (issue_id, _dump(state)))


def load_action_log(db, issue_id, *, after=0):
    rows = db.execute('SELECT operation FROM action_log WHERE issue_id=? AND seq>? ORDER BY seq',
                      (issue_id, after))
    return [json.loads(row[0]) for row in rows]


def append_action(db, issue_id, action):
    db.execute('INSERT INTO action_log VALUES (?, ?, ?)', (issue_id, action['seq'], _dump(action)))


def store_handoff_result(db, batch_id, receipt):
    db.execute('UPDATE station_batches SET receipt=? WHERE batch_id=?', (_dump(receipt), batch_id))


def update_formal(db, issue_id, formal, *, acknowledged=None):
    state = load_open_sample(db, issue_id)
    old_formal = state['formal']
    old_ack = state['acknowledged']
    new_ack = max(old_ack, acknowledged) if acknowledged is not None else old_ack
    new_key = (formal['receipt_number'], formal['revision']['edition'])
    old_key = ((old_formal['receipt_number'], old_formal['revision']['edition'])
               if old_formal is not None else (0, 0))
    if new_key > old_key:
        state['formal'] = formal
    if state['formal'] != old_formal or new_ack != old_ack:
        state['acknowledged'] = new_ack
        state['version'] += 1
        save_open_sample(db, issue_id, state)
