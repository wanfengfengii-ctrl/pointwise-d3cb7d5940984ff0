from urllib.parse import urlencode

from design.drafts import COLORS
from paper.sides import to_view_position
from web_support import COLOR_LABELS, MODE_LABELS, esc, hidden, millimetres, page


def scope_fields(sample):
    return {key: sample[key] for key in ('class_id', 'sheet_id', 'issue_id')}


def sample_link(class_id, issue_id):
    return '/view?' + urlencode({'class_id': class_id, 'issue_id': issue_id})


def _row(prefix, color, result, view_mm, *, working=False):
    mm, mode, source = result['paper_mm'], result['mode'], result['source_revision']
    detail = MODE_LABELS[mode]
    if working and mode == 'unhandled':
        detail = '稿位预览，未办理'
    if working and result['pending']:
        detail += '，待交'
    return (f'<tr id="{prefix}-{color}" data-paper-mm="{esc(mm)}" data-view-mm="{esc(view_mm)}" '
            f'data-mode="{esc(mode)}" data-source="{esc(source)}">'
            f'<th>{COLOR_LABELS[color]}</th><td>{millimetres(mm)}</td><td>{millimetres(view_mm)}</td>'
            f'<td>{esc(detail)}</td><td>{esc(source)}</td></tr>')


def _table(rows):
    return ('<table><thead><tr><th>色版</th><th>纸坐标</th><th>距当前左边</th>'
            '<th>办理依据</th><th>来源稿</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>')


def render_handoff_receipt(receipt):
    formal = receipt['formal']
    rows = ''.join(f'<li>{COLOR_LABELS[color]} {millimetres(formal["colors"][color]["paper_mm"])} '
                   f'{MODE_LABELS[formal["colors"][color]["mode"]]} '
                   f'{esc(formal["colors"][color]["source_revision"])}</li>' for color in COLORS)
    return (f'<section id="receipt" data-receipt="{esc(receipt["receipt_id"])}">'
            f'<h2>受理原执</h2><p>{esc(receipt["receipt_id"])}　{esc(receipt["batch_id"])}'
            f'　原纸 {esc(formal["sheet_id"])}</p><ul>{rows}</ul></section>')


def _render_handoff(sample):
    handoff = sample['handoff']
    if not handoff:
        return ''
    return (f'<p>本张纸由 {esc(handoff["from_station"])} 交接给 {esc(handoff["to_station"])}，'
            f'交接号 {esc(handoff["transfer_id"])}。</p>')


def _render_pending_views(sample):
    actions = sample['pending_views']
    if not actions:
        return '<p>没有待交操作。</p>'
    rows = ''.join(f'<tr id="pending-{item["seq"]}" data-color="{esc(item["color"])}" '
                   f'data-kind="{esc(item["kind"])}" data-paper-mm="{esc(item["paper_mm"])}" '
                   f'data-view-mm="{esc(item["view_mm"])}" data-source="{esc(item["source_revision"])}" '
                   f'data-revision="{esc(item["revision_id"])}" data-side="{esc(item["side"])}">'
                   f'<td>{item["seq"]}</td>'
                   f'<td>{COLOR_LABELS[item["color"]]}</td>'
                   f'<td>{MODE_LABELS[item["kind"]]}</td><td>{millimetres(item["paper_mm"])}</td>'
                   f'<td>{millimetres(item["view_mm"])}</td><td>{"正面" if item["side"] == "front" else "反面"}</td>'
                   f'<td>{esc(item["source_revision"])}</td></tr>' for item in actions)
    return ('<table><thead><tr><th>序</th><th>色版</th><th>动作</th><th>纸坐标</th><th>当时所见</th>'
            '<th>纸面</th><th>来源稿</th></tr></thead><tbody>' + rows + '</tbody></table>')


def render_sample(sample, *, receipt=None, notice=None):
    scope = scope_fields(sample)
    side = sample['side']
    face = '正面' if side == 'front' else '反面'
    target = 'back' if side == 'front' else 'front'
    body = [f'<section id="sample" data-issue="{esc(sample["issue_id"])}" data-side="{side}" '
            f'data-pending="{sample["pending_count"]}" data-revision="{esc(sample["revision_id"])}">'
            f'<p>班次 {esc(sample["class_id"])}　原纸 {esc(sample["sheet_id"])}　纸宽 {sample["width"]} mm　'
            f'{face}　校样稿 {esc(sample["revision_id"])}　待交 {sample["pending_count"]} 项</p>'
            + _render_handoff(sample)]
    if notice:
        body.append(f'<p role="alert">{esc(notice)}</p>')
    body.append(f'<form id="turn" method="post" action="/side">{hidden({**scope, "side": target})}'
                '<button>翻面</button></form>')
    body.append(_table([_row('working', color, sample['colors'][color], sample['colors'][color]['view_mm'],
                             working=True) for color in COLORS]))
    for color in COLORS:
        fields = {**scope, 'color': color, 'version': sample['version']}
        disabled = ' disabled' if sample['colors'][color]['paper_mm'] is None else ''
        body.append(f'<form id="action-{color}" method="post" action="/action">'
                    f'{hidden(fields)}<span>{COLOR_LABELS[color]}</span>'
                    f'<button name="kind" value="pin"{disabled}>固定</button>'
                    '<button name="kind" value="follow">继续跟版</button></form>')
    for route, name in (('handoff', '回交或复领本地原执'), ('refresh', '联机核对正式结果')):
        body.append(f'<form id="{route}" method="post" action="/{route}">{hidden(scope)}'
                    f'<button>{name}</button></form>')
    body.append(f'<form id="transfer" method="post" action="/transfer">'
                f'{hidden({**scope, "side": side})}'
                '<label>接班工位 <input name="to_station"></label>'
                '<button>交出实纸</button></form>')
    body.append('</section><section><h2>按原序待交操作</h2>')
    body.append(_render_pending_views(sample))
    body.append('</section><section><h2>已接收的正式结果</h2>')
    formal = sample['formal']
    if formal:
        body.append(f'<p>核对时现行稿 {esc(formal["revision"]["revision_id"])}</p>')
        rows = []
        for color in COLORS:
            result = formal['colors'][color]
            view_mm = to_view_position(sample['width'], side, result['paper_mm'])
            rows.append(_row('formal', color, result, view_mm))
        body.append(_table(rows))
    else:
        body.append('<p>尚未收到正式结果。</p>')
    body.append('</section>')
    if receipt:
        body.append(render_handoff_receipt(receipt))
    return page('工位校样', ''.join(body))


def render_open_error(message):
    return page('校样未能办理', f'<p role="alert">{esc(message)}</p>')
