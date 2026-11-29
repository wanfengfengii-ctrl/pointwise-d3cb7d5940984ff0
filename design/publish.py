from design.register import check_registration, compare_drafts
from design.revisions import load_current_revision, save_revision, set_current_revision
from paper.sheets import list_class_widths


def preview_revision(db, draft):
    check_registration(draft, list_class_widths(db, draft.class_id))
    try:
        previous = load_current_revision(db, draft.class_id)
    except LookupError:
        previous = None
    return {
        'draft': draft.payload(),
        'previous_revision': previous.revision_id if previous else None,
        'differences': compare_drafts(previous, draft),
    }


def publish_revision(db, draft):
    with db:
        db.execute('BEGIN IMMEDIATE')
        result = preview_revision(db, draft)
        published = save_revision(db, draft)
        set_current_revision(db, published)
        result['draft'] = published.payload()
    return result
