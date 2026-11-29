from dataclasses import asdict, dataclass

from design.drafts import label
from paper.sides import validate_width


@dataclass(frozen=True)
class Sheet:
    class_id: str
    sheet_id: str
    width: int

    def payload(self):
        return asdict(self)


def init_sheets(db):
    db.execute('''CREATE TABLE IF NOT EXISTS sheets (
        class_id TEXT NOT NULL, sheet_id TEXT NOT NULL, width INTEGER NOT NULL CHECK(width > 0),
        PRIMARY KEY (class_id, sheet_id)
    )''')


def register_sheet(db, class_id, sheet_id, width, *, preserve=False):
    sheet = Sheet(label(class_id, '班次'), label(sheet_id, '原纸号'), validate_width(width))
    db.execute('INSERT OR IGNORE INTO sheets VALUES (?, ?, ?)',
               (sheet.class_id, sheet.sheet_id, sheet.width))
    registered = get_sheet(db, sheet.class_id, sheet.sheet_id)
    if registered.width != width and not preserve:
        raise ValueError('该原纸已登记其他纸宽')
    return registered


def get_sheet(db, class_id, sheet_id):
    key = (label(class_id, '班次'), label(sheet_id, '原纸号'))
    row = db.execute('SELECT class_id, sheet_id, width FROM sheets WHERE class_id=? AND sheet_id=?',
                     key).fetchone()
    if row is None:
        raise LookupError('班次内没有该原纸')
    return Sheet(*row)


def list_class_widths(db, class_id):
    return [row[0] for row in db.execute(
        'SELECT DISTINCT width FROM sheets WHERE class_id=? ORDER BY width', (class_id,))]
