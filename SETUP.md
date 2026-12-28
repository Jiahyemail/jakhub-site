# 见山资源站后台数据配置（访问统计 + 点击埋点）

后台页 `admin.html` 顶部显示真实访问数据与点击排行，数据来自两个 Pages Functions：

- `functions/api/stats.js`：调 Cloudflare GraphQL RUM 数据集 `rumPageloadEventsAdaptiveGroups`（Web Analytics），返回今日/近 7 天 visits、pageviews、来源、国家、设备、热门路径。
- `functions/api/click.js`：公开站点击埋点（下载/官方链接/二维码/标签页）写入 KV，后台读近 7 天排行。

未配置时后台只显示配置指引，不显示假数据。以下配置都在 Cloudflare 后台做，配完**重新部署一次**（推一次代码或 Pages 里 Retry deployment）才生效。

## 1. 创建 API Token

Cloudflare 控制台右上角头像 → My Profile → API Tokens → Create Token → Create Custom Token：

- Permissions：`Account` → `Account Analytics` → `Read`（只要这一条）
- Account Resources：Include → 选本站所在账号
- 创建后复制 token（只显示一次），不要写进仓库。

## 2. 拿到 Account ID 与 Site Tag

- **CF_ACCOUNT_ID**：Cloudflare 控制台任意域名 Overview 页右侧，或 Workers & Pages 页右侧的 Account ID。
- **CF_SITE_TAG**：Analytics & Logs → Web Analytics → jakhub.eu.cc → Manage site，页面里的 site tag / beacon token（一串十六进制）。也可以在公开站页面源码里搜 `data-cf-beacon`，里面的 `token` 就是它。

## 3. Pages 环境变量

Workers & Pages → `jakhub-site` → Settings → Environment variables → Production，添加：

| 变量 | 值 |
|---|---|
| `CF_API_TOKEN` | 第 1 步的 token（勾 Encrypt） |
| `CF_ACCOUNT_ID` | Account ID |
| `CF_SITE_TAG` | Web Analytics site tag |
| `ADMIN_KEY` | 后台口令，必须与 `admin.html` 里的 `PASS` 一致（当前 `jakhub-admin-2026`，改口令两边一起改） |

## 4. KV 绑定（点击埋点存储）

1. Workers & Pages → KV → Create a namespace，名字如 `jakhub-clicks`。
2. Pages 项目 `jakhub-site` → Settings → Functions → KV namespace bindings → Add binding：
   - Variable name：`CLICK_KV`（必须这个名字）
   - KV namespace：选上一步建的
3. 环境选 Production。

点击计数 key 为 `click:日期:type:name`，TTL 90 天自动过期。

## 5. 部署与验证

1. 把 `functions/`、`admin.html`、`build.py` 生成的新 `index.html` 推到仓库，Pages 自动部署（Functions 随部署生效）。
2. 打开 https://jakhub.eu.cc/admin.html 输口令：顶部应出现今日/7 天访问人数与浏览量、来源/设备分布、点击排行。
3. 在公开站点一次下载/官方链接，刷新后台，点击排行应 +1。
4. 若顶部显示「未配置」，按提示补环境变量/KV 后重新部署；显示 GraphQL 错误，多半是 token 权限或 siteTag 不对。

## 安全说明

- `CF_API_TOKEN` 只存在 Pages 环境变量里，浏览器拿不到；权限只有 Account Analytics Read，泄露影响有限但仍勿外传。
- `/api/stats` 与 `/api/click` GET 用 `x-admin-key` 校验 `ADMIN_KEY`；不设 `ADMIN_KEY` 时接口无口令保护，后台会提示。
- 点击埋点 POST 是公开的（访客浏览器上报），只接受 download/official/qr/tab 四类、name 截断 120 字；有人刷量只会污染排行，不影响站点。
