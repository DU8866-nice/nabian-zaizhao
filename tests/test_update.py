"""抓取、合并、生成网页的测试。不联网，只用标准库：python -m unittest discover tests"""
import contextlib, datetime as dt, http.server, io, json, pathlib, sys, tempfile, threading, unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / 'scripts'))
import update as U

DAY = lambda n: (U.NOW.date() + dt.timedelta(n)).isoformat()


def entry(jid, title, org='Example Kitchens Ltd.', pay='$20.00 hourly', place='Regina (SK)', day=0):
    """仿 Job Bank 订阅源的一条，内容是编的。"""
    return f'''<entry><title type="html"><![CDATA[{title}]]></title><link rel="alternate" href="https://www.jobbank.gc.ca/jobsearch/jobposting/{jid}"/><updated>{DAY(-day)}T10:00:00Z</updated>
<summary type="html"><![CDATA[<strong>Job number:</strong> 1<br /><strong>Location:</strong> {place}  <br /><strong>Employer:</strong> {org}<br /><strong>Salary:</strong> {pay}]]></summary></entry>'''


def feed(*entries):
    return '<feed xmlns="http://www.w3.org/2005/Atom">' + ''.join(entries) + '</feed>'


def arbeit(*rows):
    """仿 Arbeitnow 接口：每条是（标题，正文）。"""
    return json.dumps({'data': [{'slug': f'x-{i}', 'title': t, 'company_name': 'Beispiel GmbH', 'location': 'Berlin', 'description': d, 'created_at': U.NOW.timestamp(), 'url': 'https://www.arbeitnow.com/x'} for i, (t, d) in enumerate(rows)]})


def quiet(fn, *a):
    with contextlib.redirect_stdout(io.StringIO()) as out:
        fn(*a)
    return out.getvalue()


class Rules(unittest.TestCase):
    def test_country(self):
        for loc, want in [('Amsterdam, North Holland, Netherlands', '荷兰'), ('Hong Kong SAR', '中国香港'), ('London', '英国'), ('New York, NY', None), ('Shanghai', None)]:
            self.assertEqual(U.country(loc), want, loc)

    def test_field_does_not_match_inside_other_words(self):
        for title, want in [('Experimental Quantum Physics Intern', '数理化'), ('Quantitative Trader Intern', '金融量化'), ('Graduate Software Engineer', '计算机 AI')]:
            self.assertEqual(U.field(title, U.FIELD_JOB), want, title)

    def test_occupation_names(self):
        for title, want in [('cook', ('厨师', '餐饮酒店')), ("cook's helper", ('厨房帮工', '餐饮酒店')), ('truck driver helper', ('卡车司机助手', '司机仓储')), ('marketing specialist', ('市场营销', '商科职能')),
                            ('drywall installer supervisor', ('石膏板安装工主管', '技工建筑')), ('food service supervisor', ('餐饮领班', '餐饮酒店')), ('snake charmer', ('', '其他工作'))]:
            self.assertEqual(U.occupation(title), want, title)

    def test_wage(self):
        for raw, want in [('$37.75 hourly', ('时薪 37.75 加元', 37.75)), ('$25.00 to $30.00 hourly (to be negotiated)', ('时薪 25 到 30 加元，可谈', 27.5)),
                          ('$300,000.00 annually', ('年薪 300,000 加元', None)), ('', ('', None))]:
            self.assertEqual(U.wage(raw), want)

    def test_visa_wording(self):
        for body, want in [('Relocation support including flights, shipping and visas', True), ('Blue Card EU Visa sponsorship if required', True), ('We are unable to provide visa sponsorship', False),
                           ('We sponsor visas. You need to have an existing right to work.', False), ('Must have a valid work permit. We offer visa support.', False), ('You will run payroll and the opening of offices', False)]:
            self.assertEqual(U.sponsors_visa(body), want, body)

    def test_company_job_filter(self):
        def keep(title, loc):
            return U.job('lever', 'x', '例子公司', '1', title, loc, 'https://example.com') is not None
        self.assertTrue(keep('Data Intern', 'Singapore'))
        self.assertFalse(keep('Data Intern', 'Chicago'), '只在美国的不收')
        self.assertFalse(keep('Senior Data Engineer', 'Singapore'), '不是给应届生的不收')
        self.assertFalse(keep('Campus Recruiter', 'Singapore'), '招聘岗不收')
        self.assertFalse(keep('Graduate Engineer (EU citizen)', 'Paris'), '限国籍的不收')


class Parse(unittest.TestCase):
    def test_jobbank(self):
        got = U.parse_jobbank(feed(entry(1, 'cook'), entry(2, 'child caregiver - private home', org='Jane Example'), entry(3, 'home support worker', org='Example Care Services Inc.'), entry(4, 'live-in caregiver - seniors')))
        self.assertEqual([j['id'] for j in got], ['ca:1', 'ca:2', 'ca:3'], '要求住家的不收')
        self.assertEqual((got[0]['z'], got[0]['p'], got[0]['m'], got[0]['v']), ('厨师', '萨斯喀彻温省 Regina', '时薪 20 加元', 1))
        self.assertEqual([j['o'] for j in got[1:]], ['私人家庭', 'Example Care Services Inc.'], '私人家庭招人时不展示真人姓名')

    def test_arbeitnow(self):
        yes = '<p>We offer visa sponsorship</p>'
        got = U.parse_arbeitnow(arbeit(('Data Analyst (m/f/d)', yes), ('Head of Data', yes), ('Cook (candidates based in Germany)', yes), ('Data Engineer', '<p>We cannot sponsor visas</p>')))
        self.assertEqual([j['t'] for j in got], ['Data Analyst'])

    def test_three_ats(self):
        reply = {
            'greenhouse': {'jobs': [{'id': 7, 'title': 'Graduate Engineer', 'location': {'name': 'Sydney, Australia'}, 'absolute_url': 'u', 'application_deadline': '2027-02-01T00:00:00Z'}]},
            'lever': [{'id': 'a', 'text': 'Trading Intern', 'categories': {'location': 'Singapore'}, 'hostedUrl': 'u'}],
            'ashby': {'jobs': [{'id': 'b', 'title': 'PhD Intern', 'location': 'Munich', 'jobUrl': 'u'}, {'id': 'c', 'title': 'PhD Intern', 'location': 'Munich', 'jobUrl': 'u', 'isListed': False}]}}
        want = {'greenhouse': ('澳大利亚', '2027-02-01', '毕业生岗'), 'lever': ('新加坡', None, '实习'), 'ashby': ('德国', None, '实习')}
        for ats, body in reply.items():
            with mock.patch.object(U, 'get', lambda *a, **k: json.dumps(body)):
                got = U.company([ats, 'x', '例子公司'])
            self.assertEqual([(j['c'], j['d'], j['k']) for j in got], [want[ats]], ats)


class Run(unittest.TestCase):
    """从抓取到生成网页走一遍，来源换成假的。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)
        (self.root / 'data').mkdir(), (self.root / 'site').mkdir()
        (self.root / 'site' / 'template.html').write_text('<script>const DB=/*DATA*/null;</script>', 'utf8')
        (self.root / 'data' / 'companies.json').write_text(json.dumps([['lever', 'aa', '甲公司'], ['lever', 'bb', '乙公司'], ['lever', 'cc', '丙公司']]), 'utf8')
        (self.root / 'data' / 'manual.json').write_text(json.dumps([{'id': 'hand:1', 't': 'PhD position', 'z': '博士生', 'o': '例子大学', 'c': '荷兰', 'f': '数理化', 'k': '读博岗', 'd': DAY(9), 'u': 'u', 's': DAY(0)}]), 'utf8')
        self.down = set()
        for k, v in {'ROOT': self.root, 'DATA': self.root / 'data' / 'jobs.json', 'HISTORY': self.root / 'data' / 'history.csv', 'get': self.fake}.items():
            p = mock.patch.object(U, k, v)
            p.start(), self.addCleanup(p.stop)
        for p in (mock.patch.object(U.sys, 'argv', ['update.py']), mock.patch.object(U.time, 'sleep'), mock.patch.dict(U.os.environ)):
            p.start(), self.addCleanup(p.stop)
        U.os.environ.pop('DEEPSEEK_API_KEY', None)

    def fake(self, url, *a, **k):
        if any(d in url for d in self.down):
            raise OSError('连不上')
        if 'jobbank' in url:
            return feed(entry(1, 'cook'), entry(2, 'cook'), entry(3, 'welder &lt;/script&gt;'), entry(4, 'painter', org='Old Example Inc.', day=11)) if 'fprov=ON' in url else feed()
        if 'arbeitnow' in url:
            return arbeit(('Data Analyst', 'We offer visa sponsorship')) if url.endswith('page=1') else arbeit()
        return json.dumps([{'id': '1', 'text': 'Graduate Analyst', 'categories': {'location': 'Singapore'}, 'hostedUrl': url}])

    def jobs(self):
        return json.loads(U.DATA.read_text('utf8'))

    def ids(self):
        return {j['id'] for j in self.jobs()['jobs']}

    def test_normal_day(self):
        quiet(U.main)
        self.assertEqual(self.ids(), {'hand:1', 'ca:1', 'ca:3', 'an:x-0', 'lever:aa:1', 'lever:bb:1', 'lever:cc:1'}, '同雇主同地点重复的 2 和发布太久的 4 不收')
        page = (self.root / 'public' / 'index.html').read_text('utf8')
        self.assertEqual(page.count('</script>'), 1, '标题里的 </script> 不能打断网页')
        self.assertEqual(U.HISTORY.read_text('utf8').splitlines(), ['日期,总数,加拿大 Job Bank,Arbeitnow,公司官网,人工整理', f'{U.TODAY},7,2,1,3,1'])

    def test_rerun_same_day_keeps_one_history_row(self):
        quiet(U.main), quiet(U.main)
        self.assertEqual(len(U.HISTORY.read_text('utf8').splitlines()), 2)

    def test_source_down_keeps_last_jobs_and_says_so(self):
        quiet(U.main)
        self.down = {'jobbank'}
        self.assertIn('Job Bank 没抓到', quiet(U.main))
        self.assertIn('ca:1', self.ids())
        self.assertFalse(self.jobs()['sources']['加拿大 Job Bank']['ok'])

    def test_one_company_down_keeps_its_jobs(self):
        quiet(U.main)
        self.down = {'/bb'}
        quiet(U.main)
        self.assertIn('lever:bb:1', self.ids())
        self.assertTrue(self.jobs()['sources']['公司官网']['ok'])

    def test_everything_down_leaves_page_alone(self):
        quiet(U.main)
        before = (self.root / 'public' / 'index.html').read_bytes()
        self.down = {'http'}
        with self.assertRaises(SystemExit):
            quiet(U.main)
        self.assertEqual((self.root / 'public' / 'index.html').read_bytes(), before)

    def test_common_jobs_are_thinned(self):
        many = [{'t': 'Cook', 'z': '厨师', 'o': f'店 {i}', 's': DAY(-i % 9)} for i in range(30)] + [{'t': 'Painter', 'z': '油漆工', 'o': '同一家', 's': DAY(0)} for _ in range(9)]
        got = U.thin(many)
        self.assertEqual((sum(j['z'] == '厨师' for j in got), sum(j['z'] == '油漆工' for j in got)), (12, 4))


class Polite(unittest.TestCase):
    def test_waits_as_long_as_the_site_asks(self):
        hits = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                hits.append(self.headers['User-Agent'])
                self.send_response(429 if len(hits) == 1 else 200)
                if len(hits) == 1:
                    self.send_header('Retry-After', '17')
                self.end_headers()
                self.wfile.write(b'ok')
        s = http.server.HTTPServer(('127.0.0.1', 0), H)
        self.addCleanup(s.server_close), self.addCleanup(s.shutdown)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        with mock.patch.object(U.time, 'sleep') as nap, mock.patch.dict(U.os.environ, {'no_proxy': '*'}):
            quiet(lambda: self.assertEqual(U.get(f'http://127.0.0.1:{s.server_port}/'), 'ok'))
        nap.assert_called_once_with(17)
        self.assertIn('nabian-zaizhao', hits[0], '请求里要写明自己是谁')


if __name__ == '__main__':
    unittest.main()
