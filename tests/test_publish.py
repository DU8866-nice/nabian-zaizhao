"""更新到 HtmlDock 的测试：用本机的假接口，重点是绝不改错页面。"""
import contextlib, http.server, io, json, os, pathlib, sys, tempfile, threading, unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'scripts'))
import publish as P

HOST = 'abcd.example.link'


class Publish(unittest.TestCase):
    def setUp(self):
        self.calls, self.mine, self.refuse = [], True, False
        case = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def out(self, code, body):
                self.send_response(code), self.end_headers(), self.wfile.write(json.dumps(body, ensure_ascii=False).encode())

            def do_GET(self):
                case.calls.append(('GET', self.path))
                if self.headers['Authorization'] != 'Bearer good':
                    return self.out(401, {'message': '鉴权失败'})
                pages = [{'pageNo': 'OTHER', 'url': 'https://zzz.example.link/'}] + ([{'pageNo': 'MINE', 'url': f'https://{HOST}/'}] if case.mine else [])
                self.out(200, {'content': pages})

            def do_PATCH(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                case.calls.append(('PATCH', self.path, sorted(body)))
                self.out(400, {'message': '内容含违规信息，请修改后重新发布'}) if case.refuse else self.out(200, {'url': f'https://{HOST}/', 'creditsCharged': 0})
        s = http.server.HTTPServer(('127.0.0.1', 0), H)
        self.addCleanup(s.server_close), self.addCleanup(s.shutdown)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / 'data').mkdir(), (self.root / 'public').mkdir()
        self.fill(80)
        for p in (mock.patch.object(P, 'API', f'http://127.0.0.1:{s.server_port}'), mock.patch.object(P, 'ROOT', self.root),
                  mock.patch.dict(os.environ, {'HTMLDOCK_TOKEN': 'good', 'PAGE_URL': f'https://{HOST}/', 'no_proxy': '*'})):
            p.start(), self.addCleanup(p.stop)

    def fill(self, n):
        (self.root / 'data' / 'jobs.json').write_text(json.dumps({'jobs': [{}] * n}), 'utf8')
        (self.root / 'public' / 'index.html').write_text('<!doctype html>', 'utf8')

    def run_it(self):
        with contextlib.redirect_stdout(io.StringIO()):
            P.main()

    def patched(self):
        return [c for c in self.calls if c[0] == 'PATCH']

    def test_updates_only_the_matching_page(self):
        self.run_it()
        self.assertEqual(self.patched(), [('PATCH', '/agent/pages/MINE', ['html'])])

    def test_page_not_found_changes_nothing(self):
        self.mine = False
        with self.assertRaisesRegex(SystemExit, '没有做任何改动'):
            self.run_it()
        self.assertEqual(self.patched(), [])

    def test_too_few_jobs_is_not_published(self):
        self.fill(3)
        with self.assertRaisesRegex(SystemExit, '这次不更新'):
            self.run_it()
        self.assertEqual(self.calls, [])

    def test_bad_token(self):
        with mock.patch.dict(os.environ, {'HTMLDOCK_TOKEN': 'old'}), self.assertRaisesRegex(SystemExit, 'Token 不对') as e:
            self.run_it()
        self.assertNotIn('old', str(e.exception), 'Token 不能出现在日志里')

    def test_refused_content_is_reported(self):
        self.refuse = True
        with self.assertRaisesRegex(SystemExit, '内容含违规信息'):
            self.run_it()


if __name__ == '__main__':
    unittest.main()
