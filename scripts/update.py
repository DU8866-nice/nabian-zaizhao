"""每天抓一次岗位，合并旧数据，生成 public/index.html。只用 Python 标准库。

来源：
  加拿大 Job Bank  加拿大政府招聘网的官方订阅源，只取“接受境外求职者”的岗位
  Arbeitnow       欧洲招聘网的公开接口，只取正文里写明帮办工签的岗位
  公司官网         Greenhouse / Lever / Ashby 的公开招聘接口，公司名单在 data/companies.json
  人工整理         data/manual.json
某个来源当天抓不到时，保留它上次的岗位，并在网页上写明。
"""
import datetime as dt, html, json, os, pathlib, re, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / 'data' / 'jobs.json'      # 当天的岗位，不进仓库，在 GitHub Actions 的缓存里传给第二天
HISTORY = ROOT / 'data' / 'history.csv'  # 每天各来源的岗位数，进仓库
REPO = os.environ.get('GITHUB_REPOSITORY', 'nabian-zaizhao')
UA = f'Mozilla/5.0 (compatible; nabian-zaizhao/1.0; +https://github.com/{REPO})'
CST = dt.timezone(dt.timedelta(hours=8))
NOW = dt.datetime.now(CST)
TODAY = NOW.date().isoformat()
SOON = (NOW.date() + dt.timedelta(3)).isoformat()  # 离截止不到 3 天的来不及申请，不收


def get(url, data=None, headers=None, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={'User-Agent': UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read().decode('utf8', 'replace')
        except Exception as e:
            if getattr(e, 'code', 0) in (401, 403, 404) or i == tries - 1:
                raise
            wait = 4 * (i + 1)
            if getattr(e, 'code', 0) == 429:  # 对方嫌快，按它说的时间等
                after = e.headers.get('Retry-After') or ''
                wait = min(int(after), 180) if after.isdigit() else 45 * (i + 1)
                print(f'{urllib.parse.urlsplit(url).netloc} 说请求太快，等 {wait} 秒（Retry-After: {after or "没写"}）')
            time.sleep(wait)


def text(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))).strip()


# ---------- 国家、方向、类型 ----------
COUNTRY = [(re.compile(p, re.I), z) for p, z in [
    (r'hong kong', '中国香港'), (r'taiwan|taipei|hsinchu', '中国台湾'), (r'singapore', '新加坡'), (r'japan|tokyo', '日本'), (r'korea|seoul', '韩国'),
    (r'netherlands|amsterdam|eindhoven|rotterdam', '荷兰'), (r'germany|berlin|munich|münchen|hamburg|düsseldorf|dusseldorf|frankfurt|stuttgart|cologne|herne', '德国'),
    (r'united kingdom|\bUK\b|london|england|scotland|wales', '英国'), (r'ireland|dublin', '爱尔兰'), (r'france|paris|bordeaux|aubervilliers', '法国'),
    (r'switzerland|zurich|zürich|geneva|lausanne|st\. gallen', '瑞士'), (r'austria|vienna', '奥地利'), (r'belgium|brussels|leuven|ghent', '比利时'),
    (r'luxembourg', '卢森堡'), (r'sweden|stockholm|gothenburg', '瑞典'), (r'norway|oslo', '挪威'), (r'denmark|copenhagen|aarhus', '丹麦'), (r'finland|helsinki', '芬兰'),
    (r'iceland', '冰岛'), (r'spain|madrid|barcelona', '西班牙'), (r'portugal|lisbon', '葡萄牙'), (r'italy|milan|rome|pisa|trento|turin', '意大利'),
    (r'poland|warsaw|krakow', '波兰'), (r'czech|prague', '捷克'), (r'hungary|budapest', '匈牙利'), (r'romania|bucharest', '罗马尼亚'), (r'greece|athens', '希腊'),
    (r'serbia|belgrade', '塞尔维亚'), (r'slovenia', '斯洛文尼亚'), (r'slovakia', '斯洛伐克'), (r'croatia', '克罗地亚'), (r'bulgaria|sofia', '保加利亚'),
    (r'estonia|tallinn', '爱沙尼亚'), (r'latvia', '拉脱维亚'), (r'lithuania|vilnius', '立陶宛'), (r'cyprus', '塞浦路斯'), (r'malta', '马耳他'),
    (r't(u|ü)rk', '土耳其'), (r'israel|tel aviv', '以色列'), (r'australia|sydney|melbourne', '澳大利亚'), (r'new zealand|auckland', '新西兰'),
    (r'thailand|bangkok', '泰国'), (r'malaysia|kuala lumpur|selangor', '马来西亚'), (r'indonesia|jakarta', '印度尼西亚'), (r'vietnam|ho chi minh|hồ chí minh|hanoi', '越南'),
    (r'philippines|manila|taguig', '菲律宾'), (r'india\b|bangalore|bengaluru|gurgaon|mumbai', '印度'), (r'emirates|dubai|abu dhabi', '阿联酋'), (r'saudi', '沙特'),
    (r'worldwide|home based - emea|home based - apac', '远程'),
]]


def country(loc, default=None):
    for rx, z in COUNTRY:
        if rx.search(loc or ''):
            return z
    return default


FIELD_JOB = [('数理化', r'quantum|\bphysic(s|ist)\b'), ('金融量化', r'\bquant(?!um)|trad(er|ing)\b|invest|financ|account|treasury|risk|portfolio|economist'), ('经济社科', r'econom|antitrust|policy|legal|law\b'),
             ('生物医药', r'\bbio|chemis|medical|clinical|gene\b|protein|pharma'),
             ('工程材料', r'hardware|fpga|structur(es|al)|thermal|composite|valve|electr|mechan|manufactur|process eng|optic|cryo|qubit|nanofab|radiation|propuls|avionic|gnc|robot|field service|equipment|设备|工艺'),
             ('计算机 AI', r'software|develop(er|ment eng)|engineer|data|machine|\bAI\b|\bML\b|cloud|security|deep learning|research|programm|deploy|\bIT\b'), ('商科职能', r'.')]


def field(s, table):
    return next(z for z, p in table if re.search(p, s or '-', re.I))


# ---------- 各来源 ----------
PROVINCE = {'ON': '安大略省', 'BC': '不列颠哥伦比亚省', 'AB': '阿尔伯塔省', 'QC': '魁北克省', 'MB': '曼尼托巴省', 'SK': '萨斯喀彻温省', 'NS': '新斯科舍省', 'NB': '新不伦瑞克省',
            'NL': '纽芬兰与拉布拉多省', 'PE': '爱德华王子岛省', 'YT': '育空地区', 'NT': '西北地区', 'NU': '努纳武特地区'}
OCCUPATION = [(re.compile(p, re.I), z, f) for p, z, f in (r.split('\t') for r in (ROOT / 'data' / 'occupations.tsv').read_text('utf8').splitlines() if r and r[0] != '#')]
AT_HOME = re.compile(r'private home|live-in|home child ?care|home support|caregiver|nanny|housekeeper', re.I)
COMPANY = re.compile(r'\b(inc|ltd|limited|corp|co|llc|ltée|care|home|homes|services?|society|agency|centre|center|health|association|group|daycare|hotel)\b\.?|\d', re.I)


def occupation(title):
    z, f = next(((z, f) for rx, z, f in OCCUPATION if rx.search(title)), ('', '其他工作'))
    boss = re.search(r'supervisor|foreman', title, re.I) and z and not re.search('主管|领班|经理', z)
    return z + '主管' * bool(boss), f


def wage(s):
    """'$25.00 to $30.00 hourly (to be negotiated)' → ('时薪 25 到 30 加元，可谈', 27.5)。第二个值只有按小时算的才有。"""
    m = re.match(r'\$([\d,.]+)(?: to \$([\d,.]+))? (hourly|annually|monthly|weekly|biweekly)', s or '')
    if not m:
        return '', None
    lo, hi = (float(x.replace(',', '')) if x else None for x in m.group(1, 2))
    show = lambda x: f'{x:,.2f}'.rstrip('0').rstrip('.')
    unit = {'hourly': '时薪', 'annually': '年薪', 'monthly': '月薪', 'weekly': '周薪', 'biweekly': '两周'}[m.group(3)]
    return (f'{unit} {show(lo)}' + (f' 到 {show(hi)}' if hi and hi != lo else '') + ' 加元' + ('，可谈' if 'negotiated' in s else ''),
            (lo + (hi or lo)) / 2 if m.group(3) == 'hourly' else None)


def parse_jobbank(feed):
    ns, out = {'a': 'http://www.w3.org/2005/Atom'}, []
    for e in ET.fromstring(feed).findall('a:entry', ns):
        body = e.findtext('a:summary', '', ns)
        part = {k: text(v) for k, v in re.findall(r'<strong>([^<:]+):</strong>([^<]*)', body)}
        title, url = text(e.findtext('a:title', '', ns)), e.find('a:link', ns).get('href')
        if re.search(r'live-in', title, re.I):  # 要求住家的护理岗，加拿大政府不受理工签评估
            continue
        zh, f = occupation(title)
        org, where = part.get('Employer', ''), part.get('Location', '')
        if AT_HOME.search(title) and not COMPANY.search(org):  # 私人家庭招人，雇主栏是真人姓名，不展示
            org = '私人家庭'
        p = re.match(r'(.+?) \(([A-Z]{2})\)', where)
        pay, hourly = wage(part.get('Salary'))
        out.append({'id': 'ca:' + url.rsplit('/', 1)[-1], 't': title[:1].upper() + title[1:], 'z': zh, 'o': org, 'c': '加拿大', 'p': f'{PROVINCE.get(p[2], p[2])} {p[1]}' if p else '', 'f': f, 'k': '社会招聘',
                    'd': None, 's': e.findtext('a:updated', '', ns)[:10], 'm': pay, 'h': hourly, 'v': 1, 'n': '接受境外求职者', 'u': url, 'src': '加拿大 Job Bank'})
    return out


def jobbank():
    out = []
    for i, p in enumerate(PROVINCE):
        if i:
            time.sleep(5)  # robots.txt 要求间隔 5 秒
        out += parse_jobbank(get(f'https://www.jobbank.gc.ca/jobsearch/feed/jobSearchRSSfeed?fage=30&fglo=1&fprov={p}&sort=D&rows=100'))
    return out


# “可办工签”的标记不准，有的正文写着不提供，所以逐句看正文
VISA_YES = re.compile(r'(visa|work permit|blue card)\W+(\w+\W+){0,3}(sponsorship|support|assistance|process|if (needed|required))|(sponsor|support|assist|help|reloc)\w*\W+(\w+\W+){0,6}(visas?|work permit|blue card)\b', re.I)
VISA_NO = re.compile(r"\b(not|no|unable|cannot|without|isn|won|don|can)\b(['’]t)?\W+(\w+\W+){0,9}(sponsor|visa|work permit)|(valid|existing|already have|require[sd]?( to have)? an?)\W+(\w+\W+){0,4}(visa|work permit|right to work)|right to work|EU citizens", re.I)
TOO_SENIOR = re.compile(r'\b(senior|sr|lead|head|director|principal|staff|chief|found(er|ing)|co-founder|vp|vice president)\b', re.I)


def sponsors_visa(body):
    body = text(re.sub(r'</(p|li|div|h\d|ul)>|<br[^>]*>', '. ', html.unescape(body or '')))
    return bool(VISA_YES.search(body)) and not any(VISA_NO.search(s) for s in re.split(r'(?<=[.!?;])\s+', body))


def parse_arbeitnow(page):
    out = []
    for j in json.loads(page)['data']:
        title = re.sub(r'\s*\((?:[mwfdxg]|gn|all genders|div\w*)(?:\s*[/|,*]\s*(?:[mwfdxg]|div\w*))*\)', '', text(j['title']), flags=re.I)
        c = country(j['location']) or country(title)
        if c and not TOO_SENIOR.search(title) and not re.search(r'based in|only', title, re.I) and sponsors_visa(j['description']):
            kind = '实习' if re.search(r'\bintern(ship)?\b|praktik|stage\b', title, re.I) else '毕业生岗' if re.search(r'graduate|junior|entry|trainee', title, re.I) else '社会招聘'
            out.append({'id': 'an:' + j['slug'], 't': title, 'o': text(j['company_name']), 'c': c, 'p': text(j['location'])[:60], 'f': field(title, FIELD_JOB), 'k': kind, 'd': None,
                        's': dt.datetime.fromtimestamp(j['created_at'], CST).date().isoformat(), 'v': 1, 'n': '写明帮办工签', 'u': j['url'], 'src': 'Arbeitnow'})
    return out


def arbeitnow(pages=6):
    out = []
    for i in range(1, pages + 1):
        out += parse_arbeitnow(get(f'https://www.arbeitnow.com/api/job-board-api?page={i}'))
        time.sleep(2)
    return out


WANT = re.compile(r'\b(graduate|new grad|campus|early career|trainee|intern|internship|ph\.?d)\b', re.I)
SKIP = re.compile(r'recruiter|recruiting|recruitment (specialist|manager|coordinator|partner)|talent community|post-?doc|government|clearance|citizen|cooperative internship', re.I)


def job(ats, token, name, jid, title, loc, url, deadline=None, land=None):
    title = re.sub(r'\s+', ' ', title).strip()
    c = country(loc, land)
    if not WANT.search(title) or SKIP.search(title) or not c:  # 没写地点，或只在美国、加拿大、中国大陆
        return None
    return {'id': f'{ats}:{token}:{jid}', 't': title, 'o': name, 'c': c, 'p': re.sub(r'\s+', ' ', loc)[:60], 'f': field(title, FIELD_JOB),
            'k': '实习' if re.search(r'intern', title, re.I) else '毕业生岗', 'd': deadline, 'u': url, 'src': '公司官网'}


def company(row):
    ats, token, name, *land = row
    land = land[0] if land else None
    if ats == 'greenhouse':
        js = json.loads(get(f'https://boards-api.greenhouse.io/v1/boards/{token}/jobs'))['jobs']
        rows = [(j['id'], j['title'], (j.get('location') or {}).get('name') or '', j['absolute_url'], (j.get('application_deadline') or '')[:10] or None) for j in js]
    elif ats == 'lever':
        js = json.loads(get(f'https://api.lever.co/v0/postings/{token}?mode=json'))
        rows = [(j['id'], j['text'], (j.get('categories') or {}).get('location') or '', j['hostedUrl'], None) for j in js]
    else:
        js = json.loads(get(f'https://api.ashbyhq.com/posting-api/job-board/{token}'))['jobs']
        rows = [(j['id'], j['title'], j.get('location') or '', j['jobUrl'], None) for j in js if j.get('isListed', True)]
    return [x for r in rows if (x := job(ats, token, name, *r, land=land))]


# ---------- 标题翻译（可选，设了 DEEPSEEK_API_KEY 才做） ----------
def translate(jobs):
    key = os.environ.get('DEEPSEEK_API_KEY')
    todo = [j for j in jobs if not j.get('z')][:800]
    if not key or not todo:
        return
    for i in range(0, len(todo), 40):
        part, raw = todo[i:i + 40], ''
        ask = ('把下面的招聘标题翻成简短自然的中文，给国内研究生看。意思要准确，不添加原文没有的信息；公司名、缩写、编程语言和没有通用译名的专有名词保留原文。'
               '只输出 JSON 对象，键是编号，值是译文。\n' + json.dumps({str(n): j['t'] for n, j in enumerate(part)}, ensure_ascii=False))
        body = {'model': os.environ.get('DEEPSEEK_MODEL') or 'deepseek-flash', 'temperature': 0.2, 'response_format': {'type': 'json_object'},
                'messages': [{'role': 'user', 'content': ask}]}
        try:
            raw = get('https://api.deepseek.com/chat/completions', json.dumps(body).encode(), {'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
            for n, z in json.loads(json.loads(raw)['choices'][0]['message']['content']).items():
                if isinstance(z, str) and z.strip() and n.isdigit() and int(n) < len(part):
                    part[int(n)]['z'] = z.strip()
        except Exception as e:
            print('::warning::翻译失败，这批先显示英文：', type(e).__name__, e, re.sub(r'\s+', ' ', raw)[:200])
            return


# ---------- 合并、生成 ----------
def merge(old, name, fresh, days):
    """fresh 为 None 表示这次没抓到，用上次的。days：来源只给最近两天的岗位，旧的留几天；0 表示来源每次给全部，不留旧的。"""
    prev = {j['id']: j for j in old if j['src'] == name}
    if fresh is None:
        return list(prev.values())
    out = dict(prev) if days else {}
    for j in fresh:
        out[j['id']] = {**j, 'z': j.get('z') or prev.get(j['id'], {}).get('z', ''), 's': j.get('s') or TODAY}
    return [j for j in out.values() if not days or j['s'] >= (NOW.date() - dt.timedelta(days)).isoformat()]


def thin(jobs, per_title=12, per_org=4):
    """加拿大那边厨师、餐饮领班特别多，同一职业、同一雇主只留最新的几个。"""
    n, out = {}, []
    for j in sorted(jobs, key=lambda j: j['s'], reverse=True):
        a, b = ('t', j['z'] or j['t']), ('o', j['o'])
        if n.get(a, 0) < per_title and (j['o'] == '私人家庭' or n.get(b, 0) < per_org):
            n[a], n[b] = n.get(a, 0) + 1, n.get(b, 0) + 1
            out.append(j)
    return out


def build(store):
    keep = ('id', 't', 'z', 'o', 'a', 'p', 'c', 'f', 'k', 'm', 'h', 'v', 'n', 'u', 'd', 'l', 's')
    slim = {'updated': store['updated'], 'sources': store['sources'], 'jobs': [{k: j[k] for k in keep if j.get(k)} for j in store['jobs']]}
    page = (ROOT / 'site' / 'template.html').read_text('utf8')
    assert page.count('/*DATA*/null') == 1
    page = page.replace('/*DATA*/null', json.dumps(slim, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c'))
    (ROOT / 'public').mkdir(exist_ok=True)
    (ROOT / 'public' / 'index.html').write_text(page, 'utf8')


def record(jobs):
    """在 history.csv 里记下今天的岗位数，同一天重复跑只留最后一次。"""
    head = '日期,总数,加拿大 Job Bank,Arbeitnow,公司官网,人工整理'
    rows = HISTORY.read_text('utf8').splitlines()[1:] if HISTORY.exists() else []
    n = [sum(j['src'] == s for j in jobs) for s in head.split(',')[2:]]
    rows = [r for r in rows if r and not r.startswith(TODAY)] + [','.join(map(str, [TODAY, len(jobs), *n]))]
    HISTORY.write_text('\n'.join([head, *rows]) + '\n', 'utf8')


def main():
    store = json.loads(DATA.read_text('utf8')) if DATA.exists() else {'jobs': [], 'sources': {}}
    if '--build' in sys.argv:
        return build(store)
    old, jobs, src = store['jobs'], [], store.get('sources', {})

    def run(name, fn, days=0):
        try:
            fresh = fn()
            if not fresh:
                raise ValueError('没有解析到岗位，网页结构可能变了')
            src[name] = {'ok': True, 'at': TODAY, 'n': len(fresh)}
        except Exception as e:
            print(f'::warning::{name} 没抓到：{type(e).__name__} {e}')
            fresh, src[name] = None, {**src.get(name, {}), 'ok': False}
        jobs.extend(merge(old, name, fresh, days))

    def companies():
        rows, failed = json.loads((ROOT / 'data' / 'companies.json').read_text('utf8')), []

        def one(r):
            try:
                return company(r)
            except Exception as e:
                failed.append(r[1])
                print(f'::warning::{r[1]} 没抓到：{type(e).__name__} {e}')
                return [j for j in old if j['id'].startswith(f'{r[0]}:{r[1]}:')]
        with ThreadPoolExecutor(4) as ex:
            got = list(ex.map(one, rows))
        if len(failed) > len(rows) / 2:
            raise RuntimeError('一半以上的公司没抓到')
        return [j for g in got for j in g]

    run('加拿大 Job Bank', jobbank, days=10)
    run('Arbeitnow', arbeitnow, days=20)
    run('公司官网', companies)
    src = {k: src[k] for k in ('加拿大 Job Bank', 'Arbeitnow', '公司官网')}
    if not any(v['ok'] for v in src.values()):
        sys.exit('所有来源都没抓到，保留昨天的网页')
    jobs = thin([j for j in jobs if j['src'] == '加拿大 Job Bank']) + [j for j in jobs if j['src'] != '加拿大 Job Bank']
    jobs += [{**j, 'src': '人工整理'} for j in json.loads((ROOT / 'data' / 'manual.json').read_text('utf8'))]
    seen, out = set(), []
    for j in sorted(jobs, key=lambda j: (j['src'] != '人工整理', j.get('d') or '9999', j['id'])):
        key = (re.sub(r'\W+', '', j['t'].lower()), j['o'].lower(), j.get('p', '').lower())
        if (j.get('d') or '9999') >= SOON and key not in seen:
            seen.add(key)
            out.append(j)
    translate(out)
    store = {'updated': NOW.isoformat(timespec='minutes'), 'sources': src, 'jobs': out}
    DATA.write_text(json.dumps(store, ensure_ascii=False, indent=0), 'utf8')
    record(out)
    build(store)
    print(f'共 {len(out)} 个岗位', {k: v.get('n') for k, v in src.items()})


if __name__ == '__main__':
    main()
