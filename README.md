# 那边在招

**国外在招的工作，用中文看。** 从厨师、木工、护理、卡车司机到软件开发，也有毕业生岗和实习，每天自动更新，国内手机直接能打开。

**[打开网站 →](https://r5kmv5sk.htmltoweb.link)**

![网站截图：左边是电脑首屏，按工作方向看岗位数；中间是手机上的岗位列表，标着时薪和“接受境外求职者”；右边是加拿大普通工作的收入](docs/preview.png)

<sub>A daily-updated Chinese-language site that shows people in China which jobs abroad are open to overseas applicants: ~300 Canadian jobs from the government Job Bank, European jobs that explicitly offer visa sponsorship, and graduate roles and internships from 43 companies. Standard-library Python, one self-contained HTML file, GitHub Actions.</sub>

## 为什么做

国内的人很难知道国外在招什么：招聘网站是英文的，有的打不开，打开了也看不出外国人能不能投。我想让在国内读研的朋友，还有想出国工作的普通人，点一个链接就能看到。

所以这个网站做三件事：

- **先看能不能投。** 写明接受境外求职者、或写明帮办工签的岗位会标出来，可以只看这些。
- **用中文看。** 加拿大岗位的职业名对照成中文，薪资、省份也是中文，英文原名留在下面。
- **把差别摆出来。** 加拿大普通工作一年挣多少、同一职业深圳和美国差几倍、工签怎么办、哪些签证不用先有 offer。

## 岗位从哪来

| 来源 | 收什么 | 每天大约 |
| --- | --- | --: |
| [加拿大政府 Job Bank](https://www.jobbank.gc.ca/jobsearch/jobsearch?fglo=1&page=1&sort=M) 官方订阅源 | 标明接受境外求职者的岗位，各行各业 | 300 |
| [Arbeitnow](https://www.arbeitnow.com) 公开接口 | 欧洲岗位，只收正文写明帮办工签的 | 10 |
| 43 家公司的官网（Greenhouse、Lever、Ashby 公开接口） | 毕业生岗和实习，不收只在美国、加拿大的 | 330 |
| 人工整理（[`data/manual.json`](data/manual.json)） | 少量有奖学金或工资的读博岗 | 10 |

每天各来源的数量记在 [`data/history.csv`](data/history.csv)。抓到的岗位本身不放进仓库。

几条规矩：

- 只用官方订阅源和公开接口，不绕过限制。Job Bank 要求间隔 5 秒就等 5 秒，对方说太快就按它说的时间等。
- 只收标题、雇主、地点、薪资和原网页链接，申请都在原网页完成。
- 私人家庭招保姆、护理时，雇主栏是真人姓名，网站上只写“私人家庭”。
- EURAXESS 的 robots.txt 不让程序抓岗位页，jobs.ac.uk 的条款不许转载，所以都没收，只放了链接。

## 怎么运作

```mermaid
flowchart LR
  A[GitHub Actions<br>每天北京时间 6:17] --> B[update.py<br>抓岗位、筛选、去重、对照中文]
  B --> C[index.html<br>一个文件，不依赖外部资源]
  C --> D[publish.py<br>更新到国内的 HtmlDock]
  D --> E[国内手机打开<br>网址不变]
```

- **没有服务器，也没有第三方依赖。** 抓取和发布只用 Python 标准库。
- **一个来源坏了，其他照常。** 坏掉的用上次的岗位，并在网页上写明；全坏了就不动网页。
- **不会改错页面。** 发布时按网址找到自己的那一页再更新，找不到就停，不会新建。
- **网页只有一个 HTML 文件**，字体也在里面，不加载谷歌字体这类国内打不开的东西。

两个容易踩的坑：

1. **“可办工签”的标记不能信。** Arbeitnow 的接口有这个筛选，但筛出来的岗位里，有的正文写着不提供工签。所以程序逐句看正文：要有肯定的说法，并且没有否定的说法。一千八百个岗位筛完，只剩十来个。
2. **`quant` 会匹配到 `quantum`。** 最早的版本把量子物理实习归进了“金融量化”。现在这类例子都写进了测试。

## 自己跑一份

```bash
git clone https://github.com/DU8866-nice/nabian-zaizhao
cd nabian-zaizhao
python scripts/update.py      # 在 Python 3.12 上测过，约两分钟
open public/index.html
```

想每天自动更新到自己的网址：

1. Fork 这个仓库，在 Actions 页面启用工作流。
2. 在 [HtmlDock](https://www.htmldock.cn) 发布一次 `public/index.html`，得到一个网址。
3. 在仓库 Settings → Secrets and variables → Actions 里加 Secret `HTMLDOCK_TOKEN`（HtmlDock“Agent 发布”页的 Token）和 Variable `PAGE_URL`（上一步的网址）。

换别的托管，只要改 `scripts/publish.py`。

可选：加一个 Secret `DEEPSEEK_API_KEY`，公司岗位的英文标题也会翻成中文。

## 常改的地方

| 想做什么 | 改哪里 |
| --- | --- |
| 加一家公司 | [`data/companies.json`](data/companies.json)：`["greenhouse", "招聘页网址里的公司名", "显示的名字"]` |
| 改职业的中文名或归类 | [`data/occupations.tsv`](data/occupations.tsv)：英文关键词、中文、方向 |
| 改网页 | [`site/template.html`](site/template.html)，然后 `python scripts/update.py --build` |

欢迎提 issue 和 PR，尤其是：翻译不对的职业名、收外国人的公司、国内打不开的链接。

## 测试

```bash
python -m unittest discover tests
```

抓取和发布的测试不联网，用编的数据和本机的假接口。排版测试在真浏览器里量手机和电脑的宽度，包括把字体调大到 1.6 倍，检查文字有没有叠在一起（需要 `pip install playwright && playwright install chromium`，没装会跳过）。

## 局限

- **能投不等于能去。** 雇主接受境外求职者，不保证工签能批。
- 普通岗位目前只有加拿大的多。欧洲写明帮办工签的很少，大多是工程和软件岗。
- 公司官网的岗位多数没写能不能办签证，标题大多是英文。
- 薪资对比没有扣税，也没有算物价。

网站内容不是移民或法律建议，以原网页和官方说明为准。

## 许可

代码用 [MIT](LICENSE)。字体和岗位内容另有许可，见 [NOTICE](NOTICE)。
