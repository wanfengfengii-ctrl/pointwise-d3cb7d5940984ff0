import argparse
from http.server import ThreadingHTTPServer
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from bench.actions import apply_color_action
from bench.local_batch import last_local_receipt, prepare_handoff, record_handoff_result
from bench.local_store import init_station, store_issue_snapshot, update_formal
from bench.opening import open_sample, project_sample, select_side
from bench.view import render_open_error, render_sample, sample_link
from design.drafts import integer, label
from web_support import FormHandler, Problem, database, esc, form, page


def _desk_request(base, route, *, fields=None, body=None):
    url = base.rstrip('/') + route
    if fields is not None:
        url += '?' + urlencode(fields)
    headers = {'Accept': 'application/json'}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    request = Request(url, data=data, headers=headers)
    try:
        try:
            with build_opener(ProxyHandler({})).open(request, timeout=4) as response:
                result = json.load(response)
        except HTTPError as error:
            with error:
                result = json.load(error)
            raise Problem(error.code, result.get('error', '带班台未完成办理')) from error
    except (URLError, OSError) as exc:
        raise Problem(503, '暂时无法连接带班台，待交操作仍在此工位') from exc
    except ValueError as exc:
        raise Problem(502, '带班台响应无法读取') from exc
    return result


def _station_home():
    return page('套印工位', form('issue', '/issue', '联机领取',
                                [('class_id', '班次'), ('sheet_id', '原纸号'), ('width', '纸宽（mm）')])
                + form('open', '/view', '打开已领校样', [('class_id', '班次'), ('issue_id', '领取号')],
                       method='get'))


def make_station_handler(db_path, desk_url):
    with database(db_path) as db:
        init_station(db)

    class StationHandler(FormHandler):
        def error_payload(self, message):
            return render_open_error(message)

        def dispatch(self, method, route, fields):
            if (method, route) == ('GET', '/'):
                return 200, _station_home()
            if (method, route) == ('POST', '/issue'):
                class_id = label(fields.get('class_id'), '班次')
                sheet_id = label(fields.get('sheet_id'), '原纸号')
                material = _desk_request(desk_url, '/issue', body={
                    'class_id': class_id, 'sheet_id': sheet_id, 'width': integer(fields.get('width'), '纸宽'),
                })
                with database(db_path) as db, db:
                    db.execute('BEGIN IMMEDIATE')
                    store_issue_snapshot(db, material)
                issue_id = material['issue_id']
                url = sample_link(class_id, issue_id)
                return 200, page('领取成功', f'<section id="issued" data-issue="{esc(issue_id)}">'
                                 f'<p>领取号 {esc(issue_id)}　原纸 {esc(sheet_id)}　'
                                 f'关联稿 {esc(material["revision_id"])}</p><a href="{esc(url)}">打开校样</a></section>')
            if (method, route) not in {('GET', '/view'), ('POST', '/side'), ('POST', '/action'),
                                       ('POST', '/handoff'), ('POST', '/refresh')}:
                raise LookupError('此工位没有该入口')
            with database(db_path) as db:
                return self._sample_request(db, route, fields)

        def _sample_request(self, db, route, fields):
            issue_id = label(fields.get('issue_id'), '领取号')
            class_id = label(fields.get('class_id'), '班次')
            with db:
                db.execute('BEGIN IMMEDIATE')
                if route == '/view':
                    return 200, render_sample(open_sample(db, issue_id, class_id, fields.get('side')))
                sample = project_sample(db, issue_id, class_id)
                if sample['sheet_id'] != label(fields.get('sheet_id'), '原纸号'):
                    raise ValueError('操作表单与原纸不符')
                if route == '/side':
                    return 200, render_sample(select_side(db, issue_id, class_id, fields.get('side')))
                if route == '/action':
                    apply_color_action(db, fields)
                    return 200, render_sample(project_sample(db, issue_id, class_id))
                if route == '/handoff':
                    batch = prepare_handoff(db, issue_id)
                    if batch is None:
                        receipt = last_local_receipt(db, issue_id)
                        notice = None if receipt else '本张原纸没有待交操作'
                        return 200, render_sample(sample, receipt=receipt, notice=notice)
            return self._exchange(db, route, sample, batch if route == '/handoff' else None)

        def _exchange(self, db, route, sample, batch):
            issue_id, class_id = sample['issue_id'], sample['class_id']
            receipt = None
            try:
                if route == '/handoff':
                    receipt = _desk_request(desk_url, '/handoff', body=batch)
                else:
                    formal = _desk_request(desk_url, '/formal', fields={
                        'class_id': class_id, 'sheet_id': sample['sheet_id'],
                    })
            except Problem as exc:
                with db:
                    db.execute('BEGIN')
                    current = project_sample(db, issue_id, class_id)
                return exc.status, render_sample(current, notice=str(exc))
            with db:
                db.execute('BEGIN IMMEDIATE')
                if receipt is not None:
                    if receipt.get('batch_id') != batch['batch_id']:
                        raise ValueError('返回的原执与所交批次不符')
                    record_handoff_result(db, issue_id, receipt)
                else:
                    update_formal(db, issue_id, formal)
                current = project_sample(db, issue_id, class_id)
            return 200, render_sample(current, receipt=receipt)

    return StationHandler


def main():
    parser = argparse.ArgumentParser(description='本机套印工位')
    parser.add_argument('--db', default='station.sqlite3')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--desk', default='http://127.0.0.1:8765')
    args = parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1', args.port), make_station_handler(args.db, args.desk)) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
