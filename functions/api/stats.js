// Cloudflare Pages Function: GET /api/stats
// 真实访问数据来自 Cloudflare Web Analytics RUM 数据集
// rumPageloadEventsAdaptiveGroups（account 级，siteTag 过滤，bot:0 排除机器人）。
// 环境变量（Pages 项目 Settings → Environment variables，Production）：
//   CF_API_TOKEN  - API Token，权限 Account → Account Analytics → Read
//   CF_ACCOUNT_ID - Cloudflare Account ID
//   CF_SITE_TAG   - Web Analytics siteTag（beacon token）
//   ADMIN_KEY     - 可选，后台口令；设置后请求头 x-admin-key 必须一致
// 未配置时返回 {configured:false,...}，绝不返回假数据。

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function checkKey(request, env) {
  if (!env.ADMIN_KEY) return { ok: true, keyConfigured: false };
  const given = request.headers.get("x-admin-key") || "";
  return { ok: given === env.ADMIN_KEY, keyConfigured: true };
}

// Asia/Shanghai 日期 YYYY-MM-DD，offsetDays 为相对今天的天数（负数往前）
function shDate(offsetDays = 0) {
  const now = new Date(Date.now() + offsetDays * 86400000);
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(now);
}

const QUERY = `
query ($account: String!, $siteTag: String!, $today: Date!, $weekStart: Date!) {
  viewer {
    accounts(filter: { accountTag: $account }) {
      today: rumPageloadEventsAdaptiveGroups(
        limit: 1
        filter: { siteTag: $siteTag, bot: 0, date_geq: $today, date_leq: $today }
      ) { count sum { visits } }
      week: rumPageloadEventsAdaptiveGroups(
        limit: 1
        filter: { siteTag: $siteTag, bot: 0, date_geq: $weekStart, date_leq: $today }
      ) { count sum { visits } }
      daily: rumPageloadEventsAdaptiveGroups(
        limit: 10
        orderBy: [date_ASC]
        filter: { siteTag: $siteTag, bot: 0, date_geq: $weekStart, date_leq: $today }
      ) { count sum { visits } dimensions { date } }
      referrers: rumPageloadEventsAdaptiveGroups(
        limit: 10
        orderBy: [count_DESC]
        filter: { siteTag: $siteTag, bot: 0, date_geq: $weekStart, date_leq: $today }
      ) { count sum { visits } dimensions { refererHost } }
      countries: rumPageloadEventsAdaptiveGroups(
        limit: 10
        orderBy: [count_DESC]
        filter: { siteTag: $siteTag, bot: 0, date_geq: $weekStart, date_leq: $today }
      ) { count sum { visits } dimensions { countryName } }
      devices: rumPageloadEventsAdaptiveGroups(
        limit: 10
        orderBy: [count_DESC]
        filter: { siteTag: $siteTag, bot: 0, date_geq: $weekStart, date_leq: $today }
      ) { count sum { visits } dimensions { deviceType } }
      paths: rumPageloadEventsAdaptiveGroups(
        limit: 15
        orderBy: [count_DESC]
        filter: { siteTag: $siteTag, bot: 0, date_geq: $weekStart, date_leq: $today }
      ) { count sum { visits } dimensions { requestPath } }
    }
  }
}`;

function totals(rows) {
  const r = (rows || [])[0] || {};
  return { visits: r.sum?.visits ?? 0, pageviews: r.count ?? 0 };
}
function breakdown(rows, dim, emptyLabel) {
  return (rows || []).map((r) => ({
    name: (r.dimensions?.[dim] || "").trim() || emptyLabel,
    visits: r.sum?.visits ?? 0,
    pageviews: r.count ?? 0,
  }));
}

export async function onRequestGet({ request, env }) {
  const key = checkKey(request, env);
  if (!key.ok) return json({ configured: true, error: "口令不对" }, 401);

  const missing = ["CF_API_TOKEN", "CF_ACCOUNT_ID", "CF_SITE_TAG"].filter((k) => !env[k]);
  if (missing.length) {
    return json({
      configured: false,
      missing,
      hint: "在 Cloudflare Pages 项目 jakhub-site → Settings → Environment variables 配置后重新部署，步骤见 SETUP.md",
      adminKeyConfigured: key.keyConfigured,
    });
  }

  const today = shDate(0);
  const weekStart = shDate(-6);
  let res;
  try {
    res = await fetch("https://api.cloudflare.com/client/v4/graphql", {
      method: "POST",
      headers: {
        authorization: `Bearer ${env.CF_API_TOKEN}`,
        "content-type": "application/json",
      },
      body: JSON.stringify({
        query: QUERY,
        variables: { account: env.CF_ACCOUNT_ID, siteTag: env.CF_SITE_TAG, today, weekStart },
      }),
    });
  } catch (e) {
    return json({ configured: true, error: "请求 Cloudflare GraphQL 失败：" + e.message }, 502);
  }
  const data = await res.json().catch(() => null);
  if (!res.ok || !data || data.errors?.length) {
    const msg = data?.errors?.map((e) => e.message).join("；") || `HTTP ${res.status}`;
    return json({ configured: true, error: "Cloudflare GraphQL 返回错误：" + msg }, 502);
  }
  const acct = data.data?.viewer?.accounts?.[0];
  if (!acct) return json({ configured: true, error: "账号下查不到数据，检查 CF_ACCOUNT_ID / CF_SITE_TAG" }, 502);

  return json({
    configured: true,
    adminKeyConfigured: key.keyConfigured,
    timezone: "Asia/Shanghai",
    today: { date: today, ...totals(acct.today) },
    week: { from: weekStart, to: today, ...totals(acct.week) },
    daily: (acct.daily || []).map((r) => ({
      date: r.dimensions?.date, visits: r.sum?.visits ?? 0, pageviews: r.count ?? 0,
    })),
    referrers: breakdown(acct.referrers, "refererHost", "直接访问"),
    countries: breakdown(acct.countries, "countryName", "未知"),
    devices: breakdown(acct.devices, "deviceType", "未知"),
    paths: breakdown(acct.paths, "requestPath", "/"),
  });
}
