"""Run the original workday demo and the paper hand-off checks as one demo entry."""

import json

from tests import support
from transfer_fixture import check_lost_transfer_reply, check_transfer_arrivals, check_v1_transport


def main():
    support.demo()
    check_v1_transport()
    for intake_first, result in check_transfer_arrivals().items():
        print('TRANSFER_ARRIVAL ' + ('intake_first' if intake_first else 'transfer_first') + ' '
              + json.dumps(result, ensure_ascii=False))
    print('TRANSFER_LOST_REPLY ' + json.dumps(check_lost_transfer_reply(), ensure_ascii=False))


if __name__ == '__main__':
    main()
