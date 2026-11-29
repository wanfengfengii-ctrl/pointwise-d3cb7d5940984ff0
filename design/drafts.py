from dataclasses import asdict, dataclass
import re

COLORS = ('red', 'blue')
SQLITE_MAX = 2 ** 63 - 1


def label(value, name):
    if (not isinstance(value, str) or not value or len(value) > 120
            or value.strip() != value or not value.isprintable()):
        raise ValueError(f'{name} 需要明确标识')
    return value


def integer(value, name):
    if isinstance(value, str) and re.fullmatch(r'[+-]?[0-9]{1,19}', value):
        value = int(value)
    if type(value) is not int or not -SQLITE_MAX <= value <= SQLITE_MAX:
        raise ValueError(f'{name} 需要整数')
    return value


@dataclass(frozen=True)
class Draft:
    class_id: str
    revision_id: str
    positions: dict
    source: str
    edition: int = 0

    def payload(self):
        return asdict(self)


def parse_draft(fields, *, source='带班发行'):
    positions = {}
    for color in COLORS:
        value = fields.get(color)
        positions[color] = None if value is None or value == '' else integer(value, color)
    return Draft(label(fields.get('class_id'), '班次'),
                 label(fields.get('revision_id'), '稿号'), positions, source)
