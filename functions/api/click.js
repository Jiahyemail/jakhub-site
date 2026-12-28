// Cloudflare Pages Function: /api/click 点击埋点
// POST {type:"download"|"official"|"qr"|"tab", name:"..."} 计数写入 KV 绑定 CLICK_KV
//   key 格式 click:YYYY-MM-DD:type:name（Asia/Shanghai 日期），TTL 90 天
// GET 返回近 7 天点击排行（需口令头 x-admin-key，与环境变量 ADMIN_KEY 比对；未设 ADMIN_KEY 放行并标注）
// 无 KV 绑定时优雅降级：POST 返回 {configured:false} 不报错影响访客，GET 返回未配置状态。

const TYPES = new Set(["download", "official", "qr", "tab"]);

function json(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function shDate(offsetDays = 0) {
  const now = new Date(Date.now() + offsetDays * 86400000);
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(now);
}

export async function onRequestPost({ request, env }) {
  if (!env.CLICK_KV) return json({ configured: false, ok: false, hint: "未绑定 CLICK_KV，见 SETUP.md" });
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ configured: true, ok: false, error: "请求体不是 JSON" }, 400);
  }
  const type = String(body.type || "");
  const name = String(body.name || "").trim().slice(0, 120);
  if (!TYPES.has(type) || !name) return json({ configured: true, ok: false, error: "type/name 不合法" }, 400);

  const key = `click:${shDate(0)}:${type}:${name}`;
  try {
    const cur = parseInt((await env.CLICK_KV.get(key)) || "0", 10) || 0;
    await env.CLICK_KV.put(key, String(cur + 1), { expirationTtl: 90 * 86400 });
    return json({ configured: true, ok: true });
  } catch (e) {
    return json({ configured: true, ok: false, error: "KV 写入失败：" + e.message }, 502);
  }
}

export async function onRequestGet({ request, env }) {
  if (env.ADMIN_KEY && (request.headers.get("x-admin-key") || "") !== env.ADMIN_KEY) {
    return json({ configured: true, error: "口令不对" }, 401);
  }
  if (!env.CLICK_KV) {
    return json({
      configured: false,
      hint: "未绑定 CLICK_KV：在 Pages 项目 Settings → Functions → KV namespace bindings 添加 CLICK_KV，步骤见 SETUP.md",
      adminKeyConfigured: !!env.ADMIN_KEY,
    });
  }
  const days = Array.from({ length: 7 }, (_, i) => shDate(-i));
  const agg = new Map(); // type:name -> {type,name,count,today}
  try {
    for (const day of days) {
      let cursor;
      do {
        const page = await env.CLICK_KV.list({ prefix: `click:${day}:`, cursor });
        for (const k of page.keys) {
          const rest = k.name.slice(`click:${day}:`.length);
          const sep = rest.indexOf(":");
          if (sep < 0) continue;
          const type = rest.slice(0, sep);
          const name = rest.slice(sep + 1);
          const val = parseInt((await env.CLICK_KV.get(k.name)) || "0", 10) || 0;
          const id = type + ":" + name;
          const row = agg.get(id) || { type, name, count: 0, today: 0 };
          row.count += val;
          if (day === days[0]) row.today += val;
          agg.set(id, row);
        }
        cursor = page.list_complete ? undefined : page.cursor;
      } while (cursor);
    }
  } catch (e) {
    return json({ configured: true, error: "KV 读取失败：" + e.message }, 502);
  }
  const all = [...agg.values()].sort((a, b) => b.count - a.count);
  const byType = {};
  for (const t of TYPES) byType[t] = all.filter((r) => r.type === t).slice(0, 20);
  return json({
    configured: true,
    adminKeyConfigured: !!env.ADMIN_KEY,
    from: days[6],
    to: days[0],
    total: all.reduce((s, r) => s + r.count, 0),
    todayTotal: all.reduce((s, r) => s + r.today, 0),
    ranking: all.slice(0, 30),
    byType,
  });
}
