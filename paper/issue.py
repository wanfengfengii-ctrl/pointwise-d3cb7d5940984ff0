from dataclasses import asdict, dataclass

from design.drafts import label
from design.register import check_registration
from design.revisions import load_current_revision, load_revision
from paper.sheets import get_sheet
from paper.sides import validate_width


@dataclass(frozen=True)
class Issue:
    issue_id: str
    class_id: str
    sheet_id: str
    width: int
    revision_id: str

    def payload(self):
        return asdict(self)


def init_issues(db):
    db.execute('''CREATE TABLE IF NOT EXISTS issues (
        number INTEGER PRIMARY KEY, class_id TEXT NOT NULL, sheet_id TEXT NOT NULL,
        width INTEGER NOT NULL, revision_id TEXT NOT NULL,
        FOREIGN KEY (class_id, sheet_id) REFERENCES sheets (class_id, sheet_id),
        FOREIGN KEY (class_id, revision_id) REFERENCES revisions (class_id, revision_id)
    )''')


def issue_sample(db, class_id, sheet_id, width):
    validate_width(width)
    with db:
        db.execute('BEGIN IMMEDIATE')
        sheet = get_sheet(db, class_id, sheet_id)
        if sheet.width != width:
            raise ValueError('领取纸宽与登记不符')
        current = load_current_revision(db, class_id)
        check_registration(current, [width])
        cursor = db.execute('INSERT INTO issues (class_id, sheet_id, width, revision_id) VALUES (?, ?, ?, ?)',
                            (class_id, sheet_id, width, current.revision_id))
        issue = Issue(f'issue-{cursor.lastrowid}', class_id, sheet_id, width, current.revision_id)
    return issue


def load_issue(db, issue_id):
    row = db.execute("SELECT class_id, sheet_id, width, revision_id FROM issues WHERE 'issue-' || number=?",
                     (label(issue_id, '领取号'),)).fetchone()
    if row is None:
        raise LookupError('找不到领取号')
    return Issue(issue_id, *row)


def issue_material(db, issue):
    material = issue.payload()
    material['revision'] = load_revision(db, issue.class_id, issue.revision_id).payload()
    return material
