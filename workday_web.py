import argparse
from contextlib import ExitStack, contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from bench.web import make_station_handler
from handoff.desk_web import make_desk_handler
from web_support import FormHandler, esc, page


@contextmanager
def serve_background(host, handler):
    with ThreadingHTTPServer((host, 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            yield f'http://{host}:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


def make_home(links):
    class WorkdayHome(FormHandler):
        def dispatch(self, method, route, fields):
            if (method, route) != ('GET', '/'):
                raise LookupError('没有此入口')
            items = ''.join(f'<li><a href="{esc(url)}/">{esc(label)}</a></li>'
                            for label, url in links.items())
            return 200, page('社区套印校样台', f'<ul>{items}</ul>')

    return WorkdayHome


def main():
    parser = argparse.ArgumentParser(description='启动带班台和两个独立工位')
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8764)
    parser.add_argument('--data-dir', type=Path, default=Path('.printing-workday'))
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)

    with ExitStack() as active:
        desk = active.enter_context(serve_background(
            args.host, make_desk_handler(args.data_dir / 'desk.sqlite3')))
        links = {'带班台': desk}
        for name, label in (('old', '甲工位'), ('next', '乙工位')):
            station = make_station_handler(args.data_dir / f'{name}.sqlite3', desk, name)
            links[label] = active.enter_context(serve_background(args.host, station))
        with ThreadingHTTPServer((args.host, args.port), make_home(links)) as server:
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
