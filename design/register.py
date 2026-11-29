from design.drafts import COLORS
from paper.sides import check_paper_position


def check_registration(draft, widths):
    if not widths:
        raise ValueError('请先登记班次实纸')
    for width in widths:
        for color in COLORS:
            try:
                check_paper_position(width, draft.positions[color])
            except ValueError as exc:
                raise ValueError(f'{color}：{exc}') from exc


def compare_drafts(previous, candidate):
    differences = {}
    for color in COLORS:
        old = previous.positions[color] if previous else None
        new = candidate.positions[color]
        differences[color] = new - old if old is not None and new is not None else None
    return differences
