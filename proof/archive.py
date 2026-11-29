import json

from design.drafts import label


def init_proof_archive(db):
    db.execute('CREATE TABLE IF NOT EXISTS sealed_proofs (number INTEGER PRIMARY KEY, layout TEXT NOT NULL)')


def save_sealed_proof(db, layout):
    cursor = db.execute('INSERT INTO sealed_proofs (layout) VALUES (?)',
                        (json.dumps(layout, ensure_ascii=False),))
    return {**layout, 'proof_id': f'proof-{cursor.lastrowid}'}


def read_proof(db, proof_id):
    row = db.execute("SELECT layout FROM sealed_proofs WHERE 'proof-' || number=?",
                     (label(proof_id, '签样号'),)).fetchone()
    if row is None:
        raise LookupError('找不到签样号')
    return {**json.loads(row[0]), 'proof_id': proof_id}
