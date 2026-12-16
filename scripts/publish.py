"""把 public/index.html 更新到 HtmlDock 上已有的页面。网址不变，不新建页面，不扣积分。

需要两个环境变量：
  HTMLDOCK_TOKEN  在 HtmlDock「Agent 发布」页复制，只放在仓库的 Secrets 里
  PAGE_URL        网站网址，例如 https://xxxx.htmltoweb.link
"""
import json, os, pathlib, re, sys, time, urllib.error, urllib.request

API = os.environ.get('HTMLDOCK_API', 'https://api.htmldock.cn/api/v1')
ROOT = pathlib.Path(__file__).resolve().parent.parent


def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode('utf8') if body is not None else None
    for i in range(3):
        req = urllib.request.Request(API + path, data=data, method=method, headers={
            'Authorization': 'Bearer ' + os.environ['HTMLDOCK_TOKEN'], 'Content-Type': 'application/json', 'User-Agent': 'nabian-zaizhao/1.0'})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            msg = e.read().decode('utf8', 'replace')[:300]
            if e.code >= 500 and i < 2:
                time.sleep(20)
                continue
            why = {401: 'Token 不对或已重置，去 HtmlDock「Agent 发布」页重新复制', 402: '积分不足', 410: '页面已过期，先去续期', 429: '更新太频繁'}.get(e.code, '')
            sys.exit(f'HtmlDock 返回 {e.code} {why}：{msg}')
        except OSError as e:
            if i == 2:
                sys.exit(f'连不上 HtmlDock：{e}')
            time.sleep(20)


def find(node, host):
    """在返回结果里找网址对得上的那个页面，找不到就停，绝不新建或猜。"""
    if isinstance(node, dict):
        if node.get('pageNo') and host in json.dumps(node, ensure_ascii=False):
            return node['pageNo']
        node = list(node.values())
    if isinstance(node, list):
        for x in node:
            if isinstance(x, (dict, list)) and (r := find(x, host)):
                return r


def main():
    for k in ('HTMLDOCK_TOKEN', 'PAGE_URL'):
        if not os.environ.get(k):
            sys.exit(f'还没设置 {k}')
    page = (ROOT / 'public' / 'index.html').read_text('utf8')
    jobs = len(json.loads((ROOT / 'data' / 'jobs.json').read_text('utf8'))['jobs'])
    if jobs < 50 or len(page) > 2_000_000:
        sys.exit(f'网页不正常（{jobs} 个岗位，{len(page)} 字符），这次不更新')
    host = re.sub(r'^https?://|/.*$', '', os.environ['PAGE_URL'].strip())
    no = find(call('GET', '/pages'), host)
    if not no:
        sys.exit(f'账号里没找到 {host}，没有做任何改动')
    r = call('PATCH', f'/agent/pages/{no}', {'html': page})
    print(f"已更新 {r.get('url') or host}，{jobs} 个岗位，扣积分 {r.get('creditsCharged')}，剩余 {r.get('creditsRemaining')}")


if __name__ == '__main__':
    main()
