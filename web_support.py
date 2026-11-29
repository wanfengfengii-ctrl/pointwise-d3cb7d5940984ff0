from contextlib import contextmanager
from html import escape
from http.server import BaseHTTPRequestHandler
import json
import sqlite3
from urllib.parse import parse_qsl, urlsplit

COLOR_LABELS = {'red': '红版', 'blue': '蓝版'}
MODE_LABELS = {'pin': '固定', 'follow': '跟版', 'unhandled': '未办理'}


@contextmanager
def database(path):
    db = sqlite3.connect(path, isolation_level=None)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        yield db
    finally:
        db.close()


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def esc(value):
    return escape('' if value is None else str(value), quote=True)


def millimetres(value):
    return '' if value is None else f'{value} mm'


def hidden(fields):
    return ''.join(f'<input type="hidden" name="{esc(key)}" value="{esc(value)}">'
                   for key, value in fields.items())


def form(name, route, title, fields, *, method='post'):
    inputs = ''.join(f'<label>{esc(description)} <input name="{esc(key)}"></label>'
                     for key, description in fields)
    return (f'<form id="{esc(name)}" method="{esc(method)}" action="{esc(route)}">'
            f'{inputs}<button>{esc(title)}</button></form>')


def page(title, body):
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><style>'
            'body{font:1rem/1.5 system-ui,sans-serif;margin:2rem auto;max-width:58rem;padding:0 1rem;color:#241932;background:#fbf8f3}'
            'section{margin:1.4rem 0}form{display:flex;flex-wrap:wrap;align-items:end;gap:.5rem;margin:.7rem 0}'
            'label{display:grid;gap:.15rem}input,button{font:inherit;padding:.25rem .45rem;border:1px solid #82768c;border-radius:.25rem}'
            'button{background:#fff;cursor:pointer}table{border-collapse:collapse;width:100%}th,td{text-align:left;border-bottom:1px solid #c9bfce;padding:.35rem}'
            '</style><body><nav><a href="/">首页</a></nav>'
            f'<main><h1>{esc(title)}</h1>{body}</main></body></html>')


def _form_fields(raw):
    fields = {}
    for key, value in parse_qsl(raw, keep_blank_values=True, max_num_fields=40, errors='strict'):
        if key in fields:
            raise ValueError('请求包含重复字段')
        fields[key] = value
    return fields


class FormHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def _serve(self, method):
        try:
            target = urlsplit(self.path)
            fields = _form_fields(target.query) if method == 'GET' else self._body()
            status, payload = self.dispatch(method, target.path, fields)
        except Problem as exc:
            status, payload = exc.status, self.error_payload(str(exc))
        except ValueError as exc:
            status, payload = 400, self.error_payload(str(exc))
        except LookupError as exc:
            status, payload = 404, self.error_payload(str(exc))
        if isinstance(payload, str):
            body = payload.encode('utf-8')
            content_type = 'text/html; charset=utf-8'
        else:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
            content_type = 'application/json; charset=utf-8'
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as exc:
            raise ValueError('请求长度无效') from exc
        if not 0 <= length <= 4 * 1024 * 1024:
            raise Problem(413, '请求体超出接收范围')
        raw = self.rfile.read(length).decode('utf-8')
        if self.headers.get_content_type() == 'application/json':
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError('请求需要 JSON 对象')
            return data
        if self.headers.get_content_type() == 'application/x-www-form-urlencoded':
            return _form_fields(raw)
        raise Problem(415, '请求需要表单或 JSON 对象')

    def wants_json(self):
        return 'application/json' in self.headers.get('Accept', '')

    def error_payload(self, message):
        if self.wants_json():
            return {'error': message}
        return page('办理未完成', f'<p role="alert">{esc(message)}</p>')
