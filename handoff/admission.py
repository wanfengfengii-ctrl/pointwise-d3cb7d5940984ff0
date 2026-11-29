from design.drafts import label
from handoff.bindings import save_bindings
from handoff.receipts import canonical, find_receipt, latest_receipt_number, save_receipt
from handoff.reconcile import project_bindings, reconcile_operations
from paper.intake import verify_issue_identity
from paper.sheets import get_sheet


def formal_result(db, class_id, sheet_id):
    sheet = get_sheet(db, class_id, sheet_id)
    result = project_bindings(db, sheet)
    result['receipt_number'] = latest_receipt_number(db, class_id, sheet_id)
    return result


def accept_batch(db, batch):
    batch_id = label(batch.get('batch_id'), '批次号')
    with db:
        db.execute('BEGIN IMMEDIATE')
        existing = find_receipt(db, batch_id)
        if existing:
            if canonical(batch) != existing.request:
                raise ValueError('原批号与首次受理内容不符')
            return existing.payload()
        try:
            issue = verify_issue_identity(db, batch.get('issue_id'), batch.get('class_id'),
                                          batch.get('sheet_id'))
        except LookupError as exc:
            raise ValueError('无法核定回交原纸或领取资料') from exc
        changes = reconcile_operations(db, issue, batch_id, batch.get('operations'))
        save_bindings(db, issue.class_id, issue.sheet_id, changes)
        sheet = get_sheet(db, issue.class_id, issue.sheet_id)
        formal = project_bindings(db, sheet)
        return save_receipt(db, batch, formal).payload()
