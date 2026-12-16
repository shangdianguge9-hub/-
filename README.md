# RankScope · 微信小游戏日榜

一个基于真实榜单快照的静态网页，展示微信小游戏：

- 人气榜
- 畅销榜
- 畅玩榜

页面支持切换榜单、选择日期、查看 Top 10，以及与前一日的名次变化。

线上地址：<https://shangdianguge9-hub.github.io/-/>

GitHub 仓库：<https://github.com/shangdianguge9-hub/->


## GitHub Actions 自动更新

项目完全依靠 GitHub Actions 更新，不需要本机开机或手动执行：

```text
.github/workflows/pages.yml            # 抓取、校验、提交并部署 Pages
.github/workflows/cloud-scheduler.yml  # 云端自续期心跳，每天 00:02 起检查数据
.github/workflows/schedule-refresh.yml # GitHub schedule 兜底 + 心跳守护
github_scheduler.py                    # 云端心跳与过期检测脚本
```

工作流程：

1. 每天中国时间 `00:02` 开始检查当天榜单；如果源站尚未发布当天数据，会在后续时间窗口重试。
2. 只有仓库数据落后于当天日期时，才触发公开页面抓取。
3. 重新生成 `data.js`、校验数据、提交更新并自动部署到 GitHub Pages。
4. 页面打开期间每 2 分钟检查一次数据版本；发现云端已更新时自动刷新页面。

GitHub Actions 的 `schedule` 触发可能延迟或漏触发，因此主调度使用 `cloud-scheduler.yml` 自续期心跳；`schedule-refresh.yml` 继续保留为定时兜底和守护入口。日常更新不需要 `auth.json`，使用公开发布页模式。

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
- 当前数据范围：以网页显示的日期范围为准，每日自动追加
- 每个榜单保存 Top 10
- 名次变化以同一榜单前一日 Top 10 为基准
- 首次出现在 Top 10 的游戏标记为“新上榜”
