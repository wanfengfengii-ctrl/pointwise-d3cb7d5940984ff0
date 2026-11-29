def validate_width(width):
    if type(width) is not int or not 0 < width <= 2 ** 63 - 1:
        raise ValueError('纸宽需要正整数毫米')
    return width


def check_paper_position(width, position):
    validate_width(width)
    if position is not None and (type(position) is not int or not 0 <= position <= width):
        raise ValueError(f'落点超出 0–{width} mm 或单位无效')
    return position


def validate_side(side):
    if side not in ('front', 'back'):
        raise ValueError('无法判明纸面')
    return side


def to_view_position(width, side, paper_position):
    validate_side(side)
    check_paper_position(width, paper_position)
    if paper_position is None or side == 'front':
        return paper_position
    return width - paper_position


def to_paper_position(width, side, view_position):
    return to_view_position(width, side, view_position)
