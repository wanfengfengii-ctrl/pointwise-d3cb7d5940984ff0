from design.drafts import label
from paper.issue import load_issue
from paper.sheets import get_sheet


def check_issue_scope(material, class_id, sheet_id=None):
    label(class_id, '班次')
    if material['class_id'] != class_id:
        raise ValueError('领取号与班次不符')
    if sheet_id is not None and material['sheet_id'] != label(sheet_id, '原纸号'):
        raise ValueError('领取号与原纸不符')


def verify_issue_identity(db, issue_id, class_id, sheet_id):
    issue = load_issue(db, issue_id)
    check_issue_scope(issue.payload(), class_id, label(sheet_id, '原纸号'))
    sheet = get_sheet(db, class_id, sheet_id)
    if issue.width != sheet.width:
        raise ValueError('领取资料与登记纸宽不符')
    return issue
