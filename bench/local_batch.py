import json

from bench.local_store import append_action, load_action_log, load_open_sample, read_issue_snapshot
from bench.local_store import save_open_sample, store_handoff_result, update_formal


def record_action(db, issue_id, action):
    state = load_open_sample(db, issue_id)
    last = db.execute('SELECT coalesce(max(seq), 0) FROM action_log WHERE issue_id=?', (issue_id,)).fetchone()[0]
    operation = {**action, 'seq': last + 1}
    append_action(db, issue_id, operation)
    state['version'] += 1
    save_open_sample(db, issue_id, state)
    return operation


def pending_actions(db, issue_id):
    state = load_open_sample(db, issue_id)
    return load_action_log(db, issue_id, after=state['acknowledged'])


def prepare_handoff(db, issue_id, station_id):
    existing = db.execute('SELECT payload FROM station_batches WHERE issue_id=? AND receipt IS NULL '
                          'ORDER BY first_seq LIMIT 1', (issue_id,)).fetchone()
    if existing:
        return json.loads(existing[0])
    actions = pending_actions(db, issue_id)
    if not actions:
        return None
    material = read_issue_snapshot(db, issue_id)
    state = load_open_sample(db, issue_id)
    handoff = (state or {}).get('handoff')
    first, last = actions[0]['seq'], actions[-1]['seq']
    payload = {
        'class_id': material['class_id'], 'sheet_id': material['sheet_id'], 'issue_id': issue_id,
        'batch_id': f'batch-{issue_id}-{first}', 'station': station_id, 'operations': actions,
    }
    if handoff:
        payload['transfer_id'] = handoff['transfer_id']
    db.execute('INSERT INTO station_batches VALUES (?, ?, ?, ?, ?, NULL)',
               (payload['batch_id'], issue_id, first, last, json.dumps(payload, ensure_ascii=False)))
    return payload


def record_handoff_result(db, issue_id, receipt):
    batch_id = receipt.get('batch_id')
    batch = db.execute('SELECT last_seq, receipt FROM station_batches WHERE batch_id=? AND issue_id=?',
                       (batch_id, issue_id)).fetchone()
    material = read_issue_snapshot(db, issue_id)
    formal = receipt['formal']
    if batch is None or any(formal[key] != material[key] for key in ('class_id', 'sheet_id', 'width')):
        raise ValueError('原执与待交原纸或批次不符')
    if batch[1] is not None and json.loads(batch[1]) != receipt:
        raise ValueError('原执内容已变')
    store_handoff_result(db, batch_id, receipt)
    update_formal(db, issue_id, formal, acknowledged=batch[0])


def last_local_receipt(db, issue_id):
    row = db.execute('SELECT receipt FROM station_batches WHERE issue_id=? AND receipt IS NOT NULL '
                     'ORDER BY first_seq DESC LIMIT 1', (issue_id,)).fetchone()
    return json.loads(row[0]) if row else None
