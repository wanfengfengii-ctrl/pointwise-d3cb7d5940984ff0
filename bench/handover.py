from bench.local_store import append_action, load_action_log, load_open_sample, store_issue_snapshot
from bench.local_store import save_open_sample


def _next_version(operations):
    versions = [operation['view']['version'] for operation in operations
                if isinstance(operation.get('view'), dict) and type(operation['view'].get('version')) is int]
    return max(versions, default=0) + 1


def _merge_operations(db, issue_id, operations):
    current = load_action_log(db, issue_id)
    existing = {action['seq']: action for action in current}
    for operation in operations:
        prior = existing.get(operation['seq'])
        if prior is not None and prior != operation:
            raise ValueError('交接操作与此前记录不符')
        if prior is None:
            append_action(db, issue_id, operation)
            existing[operation['seq']] = operation


def adopt_transfer(db, transfer):
    """Make the receiving station hold exactly the transfer's paper and evidence."""
    issue_id = transfer['issue_id']
    store_issue_snapshot(db, transfer['material'])
    state = load_open_sample(db, issue_id)
    operations = transfer['operations']
    handoff = {'transfer_id': transfer['transfer_id'], 'from_station': transfer['from_station'],
               'to_station': transfer['to_station'], 'acknowledged': transfer['acknowledged']}
    version = max(1, _next_version(operations))
    if state is None:
        state = {'side': transfer['side'], 'version': version, 'formal': transfer['formal'],
                 'acknowledged': transfer['acknowledged'], 'handoff': handoff}
        save_open_sample(db, issue_id, state)
    else:
        state['handoff'] = handoff
        state['side'] = transfer['side']
        state['acknowledged'] = max(state['acknowledged'], transfer['acknowledged'])
        local = state['formal']
        if transfer['formal'] is None:
            pass
        elif local is None or transfer['receipt_number'] >= local['receipt_number']:
            state['formal'] = transfer['formal']
        state['version'] = max(state.get('version', 1), version)
        save_open_sample(db, issue_id, state)
    _merge_operations(db, issue_id, operations)
    return state
