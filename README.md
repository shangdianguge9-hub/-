# RankScope · 微信小游戏日榜

一个基于真实榜单快照的静态网页，展示微信小游戏：

- 人气榜
- 畅销榜
- 畅玩榜

页面支持切换榜单、选择日期、查看 Top 10，以及与前一日的名次变化。

线上地址：<https://shangdianguge9-hub.github.io/-/>

GitHub 仓库：<https://github.com/shangdianguge9-hub/->


## GitHub Actions 自动更新

项目已经包含：

```text
.github/workflows/pages.yml
```

工作流会在每天中国时间 18:00 自动执行：

1. 使用公开页面抓取当天微信小游戏榜单
2. 重新生成 `data.js`
3. 校验数据
4. 提交更新后的 `data/`、`data.js` 和图标
5. 自动部署到 GitHub Pages

当前部署状态（已完成）：

1. GitHub Pages 已启用，Source 为 `GitHub Actions`
2. 工作流已成功完成公开数据抓取、构建、校验和部署
3. 每次更新后自动发布到 <https://shangdianguge9-hub.github.io/-/>

日常更新不需要 `auth.json`，使用公开发布页模式。GitHub 定时任务可能有几分钟延迟，这是正常现象。

## 项目结构

```text
。
├─ index.html               # 网页入口
├─ styles.css               # 页面样式
├─ app.js                   # 日期、榜单、名次变化交互
├─ data.js                  # 网页直接加载的榜单数据
├─ data/
│  ├─ rankings.json         # 合并后的原始快照数据
│  ├─ YYYY-MM-DD_*.json     # 每日标准化数据
│  └─ raw/                  # 原始页面和页面 state
├─ assets/icons/            # 离线游戏图标
├─ scraper.py               # 榜单采集脚本
├─ build_site.py            # 生成 data.js 并下载图标
├─ validate_data.py         # 数据完整性校验
└─ requirements.txt
```

## 直接打开网页

双击 `index.html` 即可打开。

网页使用 `data.js` 加载数据，因此不依赖本地 HTTP 服务，也避免了浏览器在 `file://` 下拦截 `fetch(data.json)` 的问题。

## 安装采集依赖

```powershell
python -m pip install -r requirements.txt
```

脚本默认优先使用本机 Edge。如果本机没有 Edge 或 Chrome：

```powershell
python -m playwright install chromium
```

## 第一次登录

```powershell
python scraper.py login --state auth.json
```

浏览器中手动完成登录，然后回终端按回车。脚本只保存浏览器登录态，不保存账号密码。

`auth.json` 已加入 `.gitignore`，不要提交到公开仓库。

## 采集最近 7 天

```powershell
python scraper.py fetch --platform wechat --period day --last 7 --state auth.json --limit 10 --out data
```

也可以指定日期：

```powershell
python scraper.py fetch --platform wechat --period day --dates 2026-12-06,2026-12-07,2026-12-08,2026-12-09,2026-12-10,2026-12-11,2026-12-12 --state auth.json --limit 10 --out data
```

## 重建网页数据

采集完成后执行：

```powershell
python build_site.py
```

该脚本会：

1. 读取 `data/rankings.json`
2. 清理网页不需要的字段
3. 下载游戏图标到 `assets/icons`
4. 生成网页直接加载的 `data.js`

## 校验数据

```powershell
python validate_data.py --input data/rankings.json --platform wechat --period day --limit 10 --min-lists 2
```

## 每日更新流程

```powershell
python scraper.py fetch --platform wechat --period day --last 1 --state auth.json --limit 10 --out data
python build_site.py
python validate_data.py --input data/rankings.json --platform wechat --period day --limit 10 --min-lists 2
```

## 公开页模式

不加载登录态，只抓当前公开页面：

```powershell
python scraper.py fetch --platform wechat --period day --public --limit 10 --out data
```

公开页通常只展示当前日期的前 20 名。历史日期需要登录态。

## 登录态过期

如果日期选择器变为禁用状态，脚本会返回退出码 `2`，提示重新登录：

```powershell
python scraper.py login --state auth.json
```

建议账号只用于补历史数据；已有的历史快照不会因登录态过期而丢失。

## 数据说明

- 数据来源：引力引擎小游戏排行榜
- 来源地址：<https://rank.gravity-engine.com/wechat/day/>
- 当前数据范围：2026-12-06 至 2026-12-12
- 每个榜单保存 Top 10
- 名次变化以同一榜单前一日 Top 10 为基准
- 首次出现在 Top 10 的游戏标记为“新上榜”
