from dataclasses import dataclass
import json


@dataclass(frozen=True)
class ColorBinding:
    color: str
    mode: str
    paper_mm: int | None
    source_revision: str
    evidence: dict
    batch_id: str


def init_bindings(db):
    db.execute('''CREATE TABLE IF NOT EXISTS color_bindings (
        class_id TEXT NOT NULL, sheet_id TEXT NOT NULL, color TEXT NOT NULL,
        mode TEXT NOT NULL CHECK(mode IN ('pin', 'follow')), paper_mm INTEGER,
        source_revision TEXT NOT NULL, evidence TEXT NOT NULL, batch_id TEXT NOT NULL,
        PRIMARY KEY (class_id, sheet_id, color),
        FOREIGN KEY (class_id, sheet_id) REFERENCES sheets (class_id, sheet_id)
    )''')


def read_bindings(db, class_id, sheet_id):
    rows = db.execute('SELECT color, mode, paper_mm, source_revision, evidence, batch_id '
                      'FROM color_bindings WHERE class_id=? AND sheet_id=?', (class_id, sheet_id))
    return {color: ColorBinding(color, mode, mm, source, json.loads(evidence), batch)
            for color, mode, mm, source, evidence, batch in rows}


def save_bindings(db, class_id, sheet_id, bindings):
    db.executemany('''INSERT INTO color_bindings VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (class_id, sheet_id, color) DO UPDATE SET mode=excluded.mode,
        paper_mm=excluded.paper_mm, source_revision=excluded.source_revision,
        evidence=excluded.evidence, batch_id=excluded.batch_id''',
        [(class_id, sheet_id, binding.color, binding.mode, binding.paper_mm, binding.source_revision,
          json.dumps(binding.evidence, ensure_ascii=False), binding.batch_id)
         for binding in bindings.values()])
