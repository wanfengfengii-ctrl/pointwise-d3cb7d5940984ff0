from dataclasses import dataclass

from design.drafts import COLORS
from handoff.reconcile import project_bindings
from paper.sheets import get_sheet
from paper.sides import check_paper_position


@dataclass(frozen=True)
class SealAssessment:
    formal: dict
    missing: tuple


def assess_seal(db, class_id, sheet_id):
    sheet = get_sheet(db, class_id, sheet_id)
    formal = project_bindings(db, sheet)
    missing = tuple(color for color in COLORS
                    if check_paper_position(sheet.width, formal['colors'][color]['paper_mm']) is None)
    return SealAssessment(formal, missing)
