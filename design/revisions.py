from design.drafts import Draft, label


def init_revisions(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS revisions (
            edition INTEGER PRIMARY KEY, class_id TEXT NOT NULL, revision_id TEXT NOT NULL,
            red INTEGER, blue INTEGER, source TEXT NOT NULL, UNIQUE (class_id, revision_id)
        );
        CREATE TABLE IF NOT EXISTS current_revisions (
            class_id TEXT PRIMARY KEY, revision_id TEXT NOT NULL,
            FOREIGN KEY (class_id, revision_id) REFERENCES revisions (class_id, revision_id)
        );
    ''')


def load_revision(db, class_id, revision_id):
    key = (label(class_id, '班次'), label(revision_id, '稿号'))
    row = db.execute('SELECT red, blue, source, edition FROM revisions '
                     'WHERE class_id=? AND revision_id=?', key).fetchone()
    if row is None:
        raise LookupError('该班没有指定修订')
    return Draft(*key, {'red': row[0], 'blue': row[1]}, row[2], row[3])


def load_current_revision(db, class_id):
    row = db.execute('SELECT revision_id FROM current_revisions WHERE class_id=?',
                     (label(class_id, '班次'),)).fetchone()
    if row is None:
        raise LookupError('班次没有现行稿')
    return load_revision(db, class_id, row[0])


def save_revision(db, draft):
    exists = db.execute('SELECT 1 FROM revisions WHERE class_id=? AND revision_id=?',
                        (draft.class_id, draft.revision_id)).fetchone()
    if exists:
        raise ValueError('稿号已经使用')
    db.execute('INSERT INTO revisions (class_id, revision_id, red, blue, source) VALUES (?, ?, ?, ?, ?)',
               (draft.class_id, draft.revision_id, draft.positions['red'], draft.positions['blue'], draft.source))
    return load_revision(db, draft.class_id, draft.revision_id)


def set_current_revision(db, draft):
    db.execute('INSERT INTO current_revisions VALUES (?, ?) ON CONFLICT(class_id) '
               'DO UPDATE SET revision_id=excluded.revision_id', (draft.class_id, draft.revision_id))
