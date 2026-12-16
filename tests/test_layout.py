"""在真浏览器里量手机和电脑上的排版：文字不能叠在一起，页面不能左右滑。需要 pip install playwright && playwright install chromium，没装就跳过。"""
import json, pathlib, re, sys, unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None
import update as U

MEASURE = '''()=>{const T=[...document.querySelectorAll('body *')].filter(e=>e.offsetParent&&!e.closest('select,script,style')&&[...e.childNodes].some(n=>n.nodeType==3&&n.textContent.trim()));
const R=T.map(e=>{const r=document.createRange();r.selectNodeContents(e);return[...r.getClientRects()].filter(q=>q.width>2&&q.height>2)}),hit=[];
for(let i=0;i<T.length;i++)for(let j=i+1;j<Math.min(T.length,i+14);j++){if(T[i].contains(T[j])||T[j].contains(T[i]))continue;
for(const a of R[i])for(const b of R[j])if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>3&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>Math.min(a.height,b.height)*.35)hit.push(T[i].textContent.trim().slice(0,16)+' × '+T[j].textContent.trim().slice(0,16))}
return{overlap:[...new Set(hit)],scroll:document.documentElement.scrollWidth-innerWidth}}'''


def sample():
    """编的岗位，覆盖各种长度和各种日期写法。"""
    far = (U.NOW.date() + U.dt.timedelta(145)).isoformat()
    ca = [{'id': f'ca:{i}', 't': t, 'z': z, 'o': o, 'c': '加拿大', 'p': '纽芬兰与拉布拉多省 Happy Valley-Goose Bay', 'f': f, 'k': '社会招聘', 's': U.TODAY, 'm': '时薪 25.5 到 130.25 加元，可谈', 'h': 25 + i, 'v': 1, 'n': '接受境外求职者', 'u': 'https://example.com'}
          for i, (t, z, o, f) in enumerate([('Cook', '厨师', 'Example Family Restaurant and Catering Services Incorporated', '餐饮酒店'), ('Store manager - retail', '店长、店面主管', 'Ltd', '店员服务'), ('Welder', '焊工', 'Example', '技工建筑')] * 4)]
    return ca + [{'id': 'a', 't': 'Graduate Software Engineer - Distributed Systems and Infrastructure (2027 Start)', 'o': 'Example（例子公司）', 'c': '德国', 'p': 'Frankfurt am Main, Hessen, Germany', 'f': '计算机 AI', 'k': '毕业生岗', 's': U.TODAY, 'u': 'https://example.com'},
                 {'id': 'b', 't': 'PhD position', 'z': '分子影像博士生，做癌症药物研发和治疗优化', 'o': '例子大学医学中心', 'c': '荷兰', 'p': '荷兰 格罗宁根', 'f': '生物医药', 'k': '读博岗', 'd': far, 'u': 'https://example.com'}]


@unittest.skipUnless(sync_playwright, '没装 playwright')
class Layout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store = {'updated': U.NOW.isoformat(timespec='minutes'), 'sources': {'公司官网': {'ok': False}}, 'jobs': sample()}
        cls.page = (ROOT / 'site' / 'template.html').read_text('utf8').replace('/*DATA*/null', json.dumps(store, ensure_ascii=False))
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close(), cls.pw.stop()

    def open(self, width, zoom=1):
        """zoom：很多人手机里把微信字体调大，按比例放大网页里的字来模拟。"""
        html = re.sub(r'(font-size:|font:)([\d.]+)px', lambda m: f'{m[1]}{float(m[2]) * zoom:.1f}px', self.page)
        html = re.sub(r'clamp\(([\d.]+)px,([^,]+),([\d.]+)px\);letter', lambda m: f'clamp({float(m[1]) * zoom}px,{m[2]},{float(m[3]) * zoom}px);letter', html)
        page = self.browser.new_page(viewport={'width': width, 'height': 850})
        self.addCleanup(page.close)
        page.errors = []
        page.on('pageerror', lambda e: page.errors.append(str(e)))
        page.set_content(html)
        return page

    def test_no_overlap(self):
        for zoom in (1, 1.3, 1.6):
            for width in (360, 393, 430) + ((720, 1280) if zoom < 1.5 else ()):
                with self.subTest(width=width, zoom=zoom):
                    page = self.open(width, zoom)
                    self.assertEqual(page.evaluate(MEASURE), {'overlap': [], 'scroll': 0})
                    self.assertEqual(page.errors, [])

    def test_filters(self):
        page = self.open(393)
        count = lambda: page.locator('#cnt').inner_text()
        self.assertEqual(count(), '一共 14 个岗位')
        self.assertNotIn('博士', page.locator('#list li').first.inner_text(), '读博岗排最后')
        page.locator('#pick button', has_text='技工建筑').click()
        page.locator('#read .go').click()
        self.assertEqual(count(), '筛出 4 个岗位')
        page.locator('#chips button', has_text='全部方向').click()
        page.locator('#v').check()
        self.assertEqual(count(), '筛出 12 个岗位')
        page.locator('#q').fill('店长')
        self.assertEqual(count(), '筛出 4 个岗位')


if __name__ == '__main__':
    unittest.main()
