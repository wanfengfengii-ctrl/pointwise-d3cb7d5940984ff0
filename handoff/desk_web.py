import argparse
from http.server import ThreadingHTTPServer
import json

from design.drafts import COLORS, integer, label, parse_draft
from design.publish import preview_revision, publish_revision
from design.revisions import init_revisions, load_current_revision, load_revision
from design.seed import install_class_seed, load_class_seed
from handoff.admission import accept_batch, formal_result
from handoff.bindings import init_bindings
from handoff.receipts import find_receipt, init_receipts
from handoff.transfers import create_transfer, find_transfer, init_transfers
from paper.intake import check_issue_scope
from paper.issue import init_issues, issue_material, issue_sample, load_issue
from paper.sheets import init_sheets, register_sheet
from proof.archive import init_proof_archive, read_proof
from proof.layout import render_proof
from proof.seal import seal_proof
from web_support import COLOR_LABELS, MODE_LABELS, FormHandler, database, esc, form, millimetres, page

CLASS = ('class_id', '班次')
SHEET = ('sheet_id', '原纸号')
WIDTH = ('width', '纸宽（mm）')
REVISION = ('revision_id', '稿号')
DRAFT = [CLASS, REVISION, ('red', '红版（mm）'), ('blue', '蓝版（mm）')]


def _home():
    return page('套印带班台', '<section><h2>纸张与样例</h2>'
                '<form action="/seed" method="post"><label>班次样例 <select name="sample">'
                '<option value="class">普通班次</option><option value="sparse">缺色对照</option>'
                '</select></label><button>载入样例</button></form>'
                + form('register', '/register', '登记实纸', [CLASS, SHEET, WIDTH])
                + '</section><section><h2>对位稿</h2>'
                + form('preview', '/preview', '预核逐色差值', DRAFT)
                + form('publish', '/publish', '发行对位稿', DRAFT)
                + form('current', '/current', '查现行稿', [CLASS], method='get')
                + form('revision', '/revision', '查历史稿', [CLASS, REVISION], method='get')
                + '</section><section><h2>回交与签样</h2><p>在工位首页领取校样并保存离线材料。</p>'
                + form('formal', '/formal', '核对正式结果', [CLASS, SHEET], method='get')
                + form('receipt', '/receipt', '查原批回执', [('batch_id', '批次号')], method='get')
                + form('seal', '/seal', '签样', [CLASS, SHEET])
                + form('read', '/read', '按号查件', [('proof_id', '签样号')], method='get')
                + '</section><section><h2>实纸接班</h2>'
                '<form id="transfer" method="post" action="/transfer">'
                '<label>班次 <input name="class_id"></label>'
                '<label>原纸号 <input name="sheet_id"></label>'
                '<label>领取号 <input name="issue_id"></label>'
                '<label>交出工位 <input name="from_station"></label>'
                '<label>接班工位 <input name="to_station"></label>'
                '<label>纸面 <input name="side" value="front"></label>'
                '<button>登记交接</button></form>'
                + form('find-transfer', '/transfer', '按交接号查询', [('transfer_id', '交接号')], method='get')
                + '</section>')


def _draft_rows(draft, differences):
    rows = []
    for color in COLORS:
        delta = differences.get(color)
        change = '' if delta is None else f'{delta:+d} mm'
        rows.append(f'<tr><th>{COLOR_LABELS[color]}</th><td>{millimetres(draft["positions"][color])}</td>'
                    f'<td>{change}</td></tr>')
    return ('<table><thead><tr><th>色版</th><th>纸坐标</th><th>相对上一稿</th></tr></thead>'
            '<tbody>' + ''.join(rows) + '</tbody></table>')


def _render_formal(formal):
    rows = []
    for color in COLORS:
        binding = formal['colors'][color]
        rows.append(f'<tr><th>{COLOR_LABELS[color]}</th><td>{millimetres(binding["paper_mm"])}</td>'
                    f'<td>{MODE_LABELS[binding["mode"]]}</td><td>{esc(binding["source_revision"])}</td></tr>')
    return (f'<p>班次 {esc(formal["class_id"])}　原纸 {esc(formal["sheet_id"])}　'
            f'现行稿 {esc(formal["revision"]["revision_id"])}</p>'
            '<table><thead><tr><th>色版</th><th>纸坐标</th><th>依据</th><th>来源稿</th></tr></thead>'
            '<tbody>' + ''.join(rows) + '</tbody></table>')


def _render_transfer(transfer):
    material = transfer['material']
    formal = transfer['formal']
    rows = []
    if formal:
        for color in COLORS:
            binding = formal['colors'][color]
            rows.append(f'<tr><th>{COLOR_LABELS[color]}</th><td>{millimetres(binding["paper_mm"])}</td>'
                        f'<td>{MODE_LABELS[binding["mode"]]}</td><td>{esc(binding["source_revision"])}</td></tr>')
    operations = ''.join(f'<li>{operation["seq"]} {COLOR_LABELS[operation["color"]]} '
                         f'{MODE_LABELS[operation["kind"]]} {millimetres(operation["paper_mm"])}</li>'
                         for operation in transfer['operations'])
    return (f'<section id="transfer" data-transfer="{esc(transfer["transfer_id"])}">'
            f'<h2>交接 {esc(transfer["transfer_id"])}</h2>'
            f'<p>班次 {esc(transfer["class_id"])}　原纸 {esc(transfer["sheet_id"])}　'
            f'领取 {esc(transfer["issue_id"])}　纸面 {"正面" if transfer["side"] == "front" else "反面"}</p>'
            f'<p>交出工位 {esc(transfer["from_station"])}　接班工位 {esc(transfer["to_station"])}　'
            f'已受理至第 {transfer["acknowledged"]} 项</p>'
            f'<p>交换所见稿 {esc(material["revision"]["revision_id"])}</p>'
            '<table><thead><tr><th>色版</th><th>纸坐标</th><th>依据</th><th>来源稿</th></tr></thead>'
            '<tbody>' + ''.join(rows) + '</tbody></table>'
            f'<p>按原序未受理操作：</p><ul>{operations or "<li>无</li>"}</ul></section>')


def render_desk_result(route, result):
    if route == '/transfer':
        return page('实纸交接', _render_transfer(result))
    if route in ('/read', '/seal') and 'proof_id' in result:
        return render_proof(result)
    if route == '/seal':
        missing = '、'.join(COLOR_LABELS[color] for color in result['missing'])
        return page('待签', f'<p>原纸 {esc(result["sheet_id"])} 缺少正式落点 {missing}。</p>')
    if route in ('/preview', '/publish', '/revision', '/current'):
        draft = result.get('draft', result)
        heading = {'/preview': '候选预览', '/publish': '已发行', '/revision': '历史修订', '/current': '现行修订'}[route]
        prior = result.get('previous_revision')
        text = f'<p>班次 {esc(draft["class_id"])}　稿号 {esc(draft["revision_id"])}　{esc(draft["source"])}</p>'
        if prior:
            text += f'<p>比较稿 {esc(prior)}</p>'
        return page(heading, text + _draft_rows(draft, result.get('differences', {})))
    if route in ('/handoff', '/receipt'):
        return page('受理原执', f'<p>原执 {esc(result["receipt_id"])}　批次 {esc(result["batch_id"])}</p>'
                    + _render_formal(result['formal']))
    if route == '/formal':
        return page('正式逐色结果', _render_formal(result))
    if route == '/seed':
        sheets = ''.join(f'<li>{esc(sheet["sheet_id"])}　{sheet["width"]} mm</li>' for sheet in result['sheets'])
        return page('班次样例已载入', f'<p>班次 {esc(result["class_id"])}　'
                    f'现行稿 {esc(result["current_revision"])}</p><ul>{sheets}</ul>')
    if route == '/register':
        return page('实纸已登记', f'<p>班次 {esc(result["class_id"])}　原纸 {esc(result["sheet_id"])}　'
                    f'纸宽 {result["width"]} mm</p>')
    return page('校样领取资料', f'<p>领取 {esc(result["issue_id"])}　原纸 {esc(result["sheet_id"])}　'
                f'关联稿 {esc(result["revision_id"])}</p>')


def _read(db, route, fields):
    class_id, sheet_id = fields.get('class_id'), fields.get('sheet_id')
    if route == '/current':
        return load_current_revision(db, class_id).payload()
    if route == '/revision':
        return load_revision(db, class_id, fields.get('revision_id')).payload()
    if route == '/issue':
        issue = load_issue(db, fields.get('issue_id'))
        check_issue_scope(issue.payload(), class_id, sheet_id)
        return issue_material(db, issue)
    if route == '/formal':
        return formal_result(db, class_id, sheet_id)
    if route == '/read':
        return read_proof(db, fields.get('proof_id'))
    if route == '/receipt':
        receipt = find_receipt(db, label(fields.get('batch_id'), '批次号'))
        if receipt is None:
            raise LookupError('找不到该批原执')
        return receipt.payload()
    if route == '/transfer':
        transfer = find_transfer(db, fields.get('transfer_id'))
        if transfer is None:
            raise LookupError('找不到该交接号')
        return transfer
    raise LookupError('带班台没有该查询入口')


def _post(db, route, fields):
    class_id, sheet_id = fields.get('class_id'), fields.get('sheet_id')
    if route == '/seed':
        return install_class_seed(db, load_class_seed(label(fields.get('sample', 'class'), '样例')))
    if route == '/register':
        with db:
            db.execute('BEGIN IMMEDIATE')
            return register_sheet(db, class_id, sheet_id, integer(fields.get('width'), '纸宽')).payload()
    if route == '/preview':
        with db:
            db.execute('BEGIN')
            return preview_revision(db, parse_draft(fields))
    if route == '/publish':
        return publish_revision(db, parse_draft(fields))
    if route == '/issue':
        issue = issue_sample(db, class_id, sheet_id, integer(fields.get('width'), '纸宽'))
        return issue_material(db, issue)
    if route == '/handoff':
        return accept_batch(db, fields)
    if route == '/transfer':
        return create_transfer(db, fields)
    if route == '/seal':
        return seal_proof(db, class_id, sheet_id)
    raise LookupError('带班台没有该办理入口')


def make_desk_handler(db_path):
    with database(db_path) as db:
        for initialize in (init_sheets, init_revisions, init_issues, init_bindings, init_receipts,
                           init_transfers, init_proof_archive):
            initialize(db)

    class DeskHandler(FormHandler):
        def dispatch(self, method, route, fields):
            if (method, route) == ('GET', '/'):
                return 200, _home()
            with database(db_path) as db:
                if method == 'GET':
                    with db:
                        db.execute('BEGIN')
                        result = _read(db, route, fields)
                else:
                    result = _post(db, route, fields)
            status = 409 if result.get('status') == 'pending' else 200
            return status, result if self.wants_json() else render_desk_result(route, result)

    return DeskHandler


def main():
    parser = argparse.ArgumentParser(description='本机套印带班台')
    parser.add_argument('--db', default='desk.sqlite3')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1', args.port), make_desk_handler(args.db)) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
