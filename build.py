#!/usr/bin/env python3
"""生成羊毛+资源合站单文件 index.html。

用法:
  python3 build.py [offers.json] [resources.json] [-o dist/index.html]
  python3 build.py --demo [-o /tmp/demo.html]

数据由主助手/cron 用 artifact 工具导出:
  羊毛: yang-mao-gong-zuo-tai listoffers -> {"offers":[...], "today":"YYYY-MM-DD"}
  资源: zi-yuan-zhan listresources      -> {"resources":[...], "today":...}
也接受裸数组或 {"data": {...}} 包裹。

规则:
  - dismissed 条目不展示
  - expired 条目不在公开站展示（用户2026-12-28要求）
  - 警示/待核（name 含 ⚠ 或 verifiedAt=待直核）单独分区，红色标注
  - 按 discoveredAt 倒序，3 天内标「新发现」
"""
import argparse, html, json, re, sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CATS = [("all", "全部"), ("ai", "AI"), ("server", "服务器"), ("domain", "域名"), ("life", "生活")]
CAT_LABEL = dict(CATS[1:])
CARD = {"no": "免绑卡", "yes": "需绑卡", "unknown": "绑卡未明"}
TZ = timezone(timedelta(hours=8))

def esc(x): return html.escape(str(x or ""), quote=True)
def is_warn(o): return "⚠" in (o.get("name") or "") or (o.get("verifiedAt") or "") == "待直核"

def load(path, key):
    if not path: return [], None
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(d, dict) and "data" in d and isinstance(d["data"], dict): d = d["data"]
    if isinstance(d, list): return d, None
    return d.get(key, []), d.get("today")

def offer_card(o, today):
    disc = o.get("discoveredAt") or ""
    new = ""
    try:
        if today and disc and (date.fromisoformat(today) - date.fromisoformat(disc)).days <= 3:
            new = '<span class="badge new">新发现</span>'
    except ValueError: pass
    warn = is_warn(o)
    exp = o.get("displayStatus") == "expiring"
    badges = new
    if exp: badges += '<span class="badge exp">临期</span>'
    if warn: badges += '<span class="badge warn">待核实</span>'
    if o.get("cardReq") == "yes": badges += '<span class="badge card">需绑卡</span>'
    name = esc((o.get("name") or "").replace("⚠️", "").replace("⚠", "").strip())
    url = o.get("sourceUrl") or ""
    title = f'<a href="{esc(url)}" target="_blank" rel="noopener" data-track="official" data-track-name="{name}">{name}</a>' if url else name
    meta = []
    if o.get("valueLabel"): meta.append(f'<span class="val">{esc(o["valueLabel"])}</span>')
    if o.get("deadlineLabel"): meta.append(f'截止：{esc(o["deadlineLabel"])}')
    rows = ""
    for label, key in [("资格", "eligibility"), ("续费/后续", "renewal"), ("注意", "note")]:
        if o.get(key): rows += f'<p class="row"><span>{label}</span>{esc(o[key])}</p>'
    extra_meta = " · ".join(x for x in [CARD.get(o.get("cardReq"), "绑卡未明"), (f'发现 {disc}' if disc else ""), (f'核实 {o["verifiedAt"]}' if o.get("verifiedAt") else "")] if x)
    if extra_meta: rows = f'<p class="row"><span>信息</span>{esc(extra_meta)}</p>' + rows
    more = f'<div class="more" hidden>{rows}</div><button class="togglebtn" type="button">详情</button>' if rows else ""
    src = ""
    if url:
        src = f'<a class="src" href="{esc(url)}" target="_blank" rel="noopener" data-track="official" data-track-name="{name}">{esc(o.get("sourceName") or "官方链接")} ↗</a>'
    search = esc(" ".join(str(o.get(k) or "") for k in ("name", "provider", "summary", "valueLabel")).lower())
    return f'''<article class="card{' warncard' if warn else ''}" data-cat="{esc(o.get("category"))}" data-search="{search}">
<div class="chead"><span class="cat">{esc(CAT_LABEL.get(o.get("category"), o.get("category")))}</span><span class="prov">{esc(o.get("provider"))}</span>{badges}</div>
<h3>{title}</h3><p class="sum">{esc(o.get("summary"))}</p>
<p class="meta">{" · ".join(meta)}</p>{more}<div class="cardfoot">{src}</div></article>'''

def resource_card(r):
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in (r.get("tags") or []))
    if r.get("driveUrl"):
        dl = f'<a class="dl" href="{esc(r["driveUrl"])}" target="_blank" rel="noopener" data-track="download" data-track-name="{esc(r.get("title"))}">夸克网盘下载</a>'
        if r.get("extractCode"): dl += f'<button class="code" data-code="{esc(r["extractCode"])}" title="点击复制提取码">提取码 {esc(r["extractCode"])}<span class="copyhint">复制</span></button>'
    else:
        dl = '<span class="pending">待上传</span>'
    upd = (r.get("updatedAt") or "")[:10]
    search = esc(" ".join([str(r.get(k) or "") for k in ("title", "category", "tagline")] + list(r.get("tags") or [])).lower())
    feat = '<span class="badge new">精选</span>' if r.get("featured") else ""
    return f'''<article class="card" data-cat="{esc(r.get("category"))}" data-search="{search}">
<div class="chead"><span class="cat">{esc(r.get("category"))}</span>{feat}</div>
<h3>{esc(r.get("title"))}</h3><p class="sum">{esc(r.get("tagline"))}</p>
<div class="more" hidden><p class="meta">{esc(r.get("sizeFormat"))}{" · 更新 " + esc(upd) if upd else ""}{" · " + esc(r.get("license")) if r.get("license") else ""}</p><div class="tags">{tags}</div></div><button class="togglebtn" type="button">详情</button><div class="dlrow">{dl}</div></article>'''

def github_slug(g):
    if g.get("slug"): return re.sub(r"[^a-z0-9-]", "-", str(g["slug"]).lower()).strip("-")
    return re.sub(r"[^a-z0-9]+", "-", (g.get("repo") or "project").lower()).strip("-")

def github_card(g):
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in (g.get("tags") or []))
    url = esc(g.get("repoUrl") or "")
    detail = f"github/{github_slug(g)}.html"
    title = esc(g.get("title"))
    stars = g.get("stars")
    star_s = f"★ {stars:,}" if isinstance(stars,int) else (f"★ {esc(stars)}" if stars else "")
    meta = " · ".join(x for x in [star_s, esc(g.get("language")), esc(g.get("license")), esc(g.get("date"))] if x)
    search = esc(" ".join([str(g.get(k) or "") for k in ("title","summary","language")] + list(g.get("tags") or [])).lower())
    cover = f'<img src="{esc(g["cover"])}" alt="" loading="lazy" style="width:100%;border-radius:12px;margin-bottom:10px;aspect-ratio:16/9;object-fit:cover">' if g.get("cover") else ""
    return f'''<article class="card" data-cat="all" data-search="{search}">{cover}
<div class="chead"><span class="cat">GitHub精选</span><span class="prov">{esc(g.get("repo"))}</span></div>
<h3><a href="{detail}" data-track="github" data-track-name="{title}">{title}</a></h3><p class="sum">{esc(g.get("summary"))}</p>
<p class="meta">{meta}</p><div class="tags">{tags}</div>
<div class="dlrow"><a class="dl" href="{detail}" data-track="github" data-track-name="{title}">看详情</a><a class="src" href="{url}" target="_blank" rel="noopener" data-track="github-official" data-track-name="{title}">GitHub 仓库 ↗</a></div></article>'''


DETAIL_CSS = """
.wrap{max-width:820px;margin:auto;padding:28px 22px 8px}
.crumb{font-size:13.5px;color:var(--mut);margin:0 0 14px}.crumb a{color:var(--blue);text-decoration:none}
article.post{background:var(--card);border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:30px 34px}
article.post h1{font-size:27px;line-height:1.35;margin:10px 0 12px}
.postmeta{color:var(--mut);font-size:13.5px;margin:0 0 18px}
article.post h2{font-size:18px;margin:26px 0 8px;letter-spacing:-.01em}
article.post p{margin:0 0 12px;font-size:15.5px;line-height:1.75}
article.post ul{margin:0 0 12px;padding-left:20px}article.post li{margin:6px 0;font-size:15.5px;line-height:1.7}
.ctarow{display:flex;gap:12px;flex-wrap:wrap;margin:24px 0 6px}
.related{margin-top:22px}.related h2{font-size:18px;margin:0 0 12px}
@media(max-width:640px){article.post{padding:22px 18px}article.post h1{font-size:23px}.wrap{padding:20px 14px 8px}}
"""

def github_detail(g, all_github):
    slug = github_slug(g)
    title = esc(g.get("title")); repo = esc(g.get("repo")); url = esc(g.get("repoUrl") or "")
    desc = esc((g.get("summary") or "")[:150])
    canonical = f"https://jakhub.eu.cc/github/{slug}.html"
    stars = g.get("stars")
    star_s = f"★ {stars:,}" if isinstance(stars, int) else (f"★ {esc(stars)}" if stars else "")
    meta = " · ".join(x for x in [repo, star_s, esc(g.get("language")), esc(g.get("license")), esc(g.get("date"))] if x)
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in (g.get("tags") or []))
    feats = "".join(f"<li>{esc(f)}</li>" for f in (g.get("features") or []))
    pain = esc(g.get("pain") or g.get("summary") or "")
    audience = esc(g.get("audience") or "对 AI 实用开源项目感兴趣的人")
    caution = esc(g.get("caution") or "使用前请核对仓库许可证与最新说明。")
    cover = f'<img src="{esc(g["cover"])}" alt="" style="width:100%;border-radius:14px;margin:6px 0 16px;aspect-ratio:16/9;object-fit:cover">' if g.get("cover") else ""
    related = [x for x in all_github if github_slug(x) != slug][:3]
    rel_html = ""
    if related:
        rel_html = '<div class="related"><h2>更多 GitHub 精选</h2><div class="grid">' + "".join(github_card(x).replace('href="github/', 'href="') for x in related) + "</div></div>"
    ld = json.dumps({"@context":"https://schema.org","@type":"Article","headline":g.get("title") or "","description":g.get("summary") or "","datePublished":g.get("date") or "","inLanguage":"zh-CN","mainEntityOfPage":canonical,"publisher":{"@type":"Organization","name":"见山资源站"}}, ensure_ascii=False)
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · 见山资源站 GitHub精选</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="article"><meta property="og:site_name" content="见山资源站">
<meta property="og:title" content="{title}"><meta property="og:description" content="{desc}">
<meta property="og:url" content="{canonical}"><meta name="twitter:card" content="summary">
<script type="application/ld+json">{ld}</script>
<style>{CSS}{DETAIL_CSS}</style></head><body>
<nav><div class="navin"><span class="logo">见山资源站</span>
<div class="tabs"><a href="../#yangmao">羊毛</a><a href="../#ziyuan">资源</a><a href="../#github" class="on">GitHub精选</a></div></div></nav>
<div class="wrap">
<p class="crumb"><a href="../#github">每日 GitHub 精选</a> / {repo}</p>
<article class="post">
<span class="cat">GitHub精选</span>
<h1>{title}</h1>
<p class="postmeta">{meta}</p>
{cover}
<p>{esc(g.get("summary"))}</p>
<h2>解决什么问题</h2><p>{pain}</p>
<h2>特点清单</h2><ul>{feats or "<li>详见仓库 README</li>"}</ul>
<h2>适合谁</h2><p>{audience}</p>
<h2>许可证与注意</h2><p>许可证：{esc(g.get("license") or "以仓库为准")}。{caution}</p>
<div class="tags">{tags}</div>
<div class="ctarow"><a class="dl" href="{url}" target="_blank" rel="noopener" data-track="github-official" data-track-name="{title}">去 GitHub 官方仓库 ↗</a>
<a class="src" href="../#github" style="align-self:center">← 回精选列表</a></div>
</article>
{rel_html}
</div>
<footer><p>见山资源站每日精选 AI 实用开源项目，stars / 许可证 / 活跃度经核实后上架；项目介绍为站长改写，详情以仓库 README 为准。</p>
<p class="domain">jakhub.eu.cc · 见山资源站</p></footer>
<div id="floatcontact" style="position:fixed;right:18px;top:50%;transform:translateY(-50%);z-index:60;width:224px;background:var(--card,#fff);border:1px solid var(--line);border-radius:18px;box-shadow:0 18px 40px -16px rgba(0,0,0,.28);padding:14px;text-align:center">
<div style="font-weight:700;font-size:17px;margin-bottom:4px">站长 Jak</div>
<div style="font-size:13px;color:var(--mut);line-height:1.55;margin-bottom:10px">免费AI/服务器/域名羊毛与干货资源，每日核实更新。交流与需求扫码加微信</div>
<img data-track="qr" data-track-name="站长微信二维码" src="../wechat-qr.jpg" alt="站长微信二维码" width="196" height="196" style="border-radius:12px;object-fit:cover" loading="lazy">
<button id="floatclose" aria-label="关闭" style="position:absolute;top:6px;right:8px;border:0;background:transparent;color:var(--mut);font-size:16px;cursor:pointer;line-height:1">×</button>
</div>
<style>@media(max-width:900px){{#floatcontact{{top:auto;bottom:16px;right:14px;transform:none;width:118px;padding:10px}}#floatcontact img{{width:98px;height:98px}}}}</style>
<script>document.getElementById('floatclose').onclick=function(){{document.getElementById('floatcontact').style.display='none'}};</script>
</body></html>"""

def sitemap_xml(github, today):
    urls = [("https://jakhub.eu.cc/", today, "daily", "1.0")]
    for g in sorted(github, key=lambda x: x.get("date") or "", reverse=True):
        urls.append((f"https://jakhub.eu.cc/github/{github_slug(g)}.html", g.get("date") or today, "weekly", "0.8"))
    body = "".join(f"<url><loc>{esc(u)}</loc><lastmod>{esc(d)}</lastmod><changefreq>{c}</changefreq><priority>{pr}</priority></url>" for u, d, c, pr in urls)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + body + "</urlset>\n"

CSS = """
:root{--bg:#f5f5f7;--card:#fff;--ink:#1d1d1f;--mut:#6e6e73;--line:rgba(0,0,0,.08);--blue:#0071e3;--blue2:#0060c9;--chip:#fff;--soft:#f2f2f7;--shadow:0 1px 2px rgba(0,0,0,.04),0 8px 24px -12px rgba(0,0,0,.12);--shadow-h:0 2px 4px rgba(0,0,0,.05),0 18px 36px -14px rgba(0,0,0,.20);--nav:rgba(251,251,253,.72);--warnbg:#fff6f5;--radius:20px}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 -apple-system,BlinkMacSystemFont,"SF Pro Text","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
::selection{background:rgba(0,113,227,.18)}
nav{position:sticky;top:0;z-index:50;backdrop-filter:saturate(180%) blur(20px);-webkit-backdrop-filter:saturate(180%) blur(20px);background:var(--nav);border-bottom:1px solid var(--line);transition:box-shadow .3s}
nav.scrolled{box-shadow:0 6px 24px -12px rgba(0,0,0,.18)}
.navin{max-width:1120px;margin:auto;padding:14px 22px;display:flex;align-items:center;gap:20px;transition:padding .3s}
nav.scrolled .navin{padding-top:9px;padding-bottom:9px}
.logo{font-weight:700;font-size:17px;letter-spacing:-.01em;white-space:nowrap}
.tabs{display:flex;gap:2px;background:var(--soft);border:1px solid var(--line);border-radius:999px;padding:3px}
.tabs a{color:var(--mut);text-decoration:none;padding:4px 16px;border-radius:999px;font-size:14px;font-weight:500;transition:all .25s}
.tabs a:hover{color:var(--ink)}.tabs a.on{background:var(--blue);color:#fff;box-shadow:0 4px 12px -4px rgba(0,113,227,.55)}
.hero{position:relative;overflow:hidden;border-bottom:1px solid var(--line)}
.hero::before{content:"";position:absolute;inset:0;background:radial-gradient(560px 300px at 18% -60px,rgba(0,113,227,.13),transparent 65%),radial-gradient(520px 280px at 88% -40px,rgba(0,113,227,.08),transparent 65%)}
.hero::after{content:"";position:absolute;inset:0;background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);background-size:44px 44px;opacity:.35;mask-image:radial-gradient(75% 90% at 50% 0,#000 30%,transparent 100%);-webkit-mask-image:radial-gradient(75% 90% at 50% 0,#000 30%,transparent 100%)}
.heroin{position:relative;z-index:1;max-width:1120px;margin:auto;padding:26px 22px 20px}
.eyebrow{margin:0 0 6px;font-size:13px;font-weight:600;letter-spacing:.08em;color:var(--blue)}
h1{font-size:30px;line-height:1.15;margin:0 0 8px;letter-spacing:-.025em;font-weight:700}
.herosub{margin:0;max-width:640px;color:var(--mut);font-size:15.5px}
.stats{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.stat{display:flex;align-items:baseline;gap:6px;background:var(--card);border:1px solid var(--line);border-radius:999px;padding:6px 14px;box-shadow:var(--shadow)}
.stat b{font-size:17px;line-height:1.1;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.stat span{font-size:13px;color:var(--mut)}
main{max-width:1120px;margin:auto;padding:20px 22px 8px}section.tabpage{display:none}section.tabpage.active{display:block}
section{scroll-margin-top:72px}

.sechead{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;margin-bottom:6px}
.sectitle{font-size:22px;margin:0;letter-spacing:-.02em}
.sub{color:var(--mut);margin:0;font-size:14px}
.subhead{font-size:19px;margin:40px 0 6px;letter-spacing:-.01em}
.controls{position:sticky;top:53px;z-index:40;display:flex;flex-wrap:wrap;gap:8px;margin:12px -6px 14px;padding:8px 6px;align-items:center;background:color-mix(in srgb,var(--bg) 82%,transparent);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-radius:16px}
.chip{border:1px solid var(--line);background:var(--chip);color:var(--ink);border-radius:999px;padding:6px 16px;font-size:14px;font-weight:500;cursor:pointer;transition:all .22s;font-family:inherit}
.chip:hover{border-color:rgba(0,113,227,.45);color:var(--blue);transform:translateY(-1px)}
.chip.on{background:var(--blue);border-color:var(--blue);color:#fff;box-shadow:0 6px 16px -6px rgba(0,113,227,.6)}
.searchwrap{flex:1;min-width:190px;position:relative}
.searchwrap svg{position:absolute;left:14px;top:50%;transform:translateY(-50%);width:15px;height:15px;color:var(--mut);pointer-events:none}
input[type=search]{width:100%;border:1px solid var(--line);border-radius:999px;padding:8px 16px 8px 38px;font-size:14px;background:var(--chip);color:inherit;font-family:inherit;outline:none;transition:all .22s;-webkit-appearance:none;appearance:none}
input[type=search]:focus{border-color:var(--blue);box-shadow:0 0 0 4px rgba(0,113,227,.15)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(300px,100%),1fr));gap:12px}
.card{position:relative;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:14px 16px;box-shadow:var(--shadow);overflow:hidden;transition:transform .28s cubic-bezier(.22,1,.36,1),box-shadow .28s,border-color .28s;display:flex;flex-direction:column}
.card::before{content:"";position:absolute;inset:0;border-radius:inherit;background:radial-gradient(320px circle at var(--mx,50%) var(--my,50%),rgba(0,113,227,.09),transparent 65%);opacity:0;transition:opacity .3s;pointer-events:none}
.card:hover{transform:translateY(-3px);box-shadow:var(--shadow-h);border-color:rgba(0,113,227,.28)}
.card:hover::before{opacity:1}
.card>*{position:relative}
.reveal{opacity:0;transform:translateY(14px)}
.reveal.in{opacity:1;transform:none;transition:opacity .55s ease,transform .55s cubic-bezier(.22,1,.36,1)}
.card.reveal.in:hover{transform:translateY(-3px)}
.warncard{border-color:rgba(215,0,21,.28)}
.chead{display:flex;gap:7px;align-items:center;flex-wrap:wrap;margin-bottom:6px}
.cat{font-size:12px;color:var(--blue);font-weight:700;letter-spacing:.04em;background:rgba(0,113,227,.09);padding:2px 9px;border-radius:999px}
.prov{font-size:13px;color:var(--mut)}
.badge{font-size:12px;font-weight:600;padding:2px 9px;border-radius:999px;background:rgba(0,113,227,.1);color:var(--blue)}
.badge.exp{background:rgba(255,149,0,.14);color:#b25e00}
.badge.warn{background:rgba(215,0,21,.1);color:#d70015}
.badge.card{background:var(--soft);color:var(--mut)}
h3{font-size:15.5px;margin:0 0 4px;line-height:1.42;letter-spacing:-.01em}
h3 a{color:inherit;text-decoration:none;transition:color .2s}h3 a:hover{color:var(--blue)}
.sum{margin:0 0 6px;color:var(--ink);font-size:14px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.meta{color:var(--mut);font-size:13px;margin:0 0 6px;line-height:1.65}
.val{color:var(--blue);font-weight:700}
.row{font-size:13.5px;margin:5px 0;color:var(--ink);opacity:.88}
.row span{display:inline-block;color:var(--mut);font-weight:600;margin-right:7px}
.src{font-size:13.5px;font-size:13.5px;font-weight:600;color:var(--blue);text-decoration:none}
.src:hover{text-decoration:underline;text-underline-offset:3px}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 2px}
.tag{font-size:12px;background:var(--soft);border:1px solid var(--line);border-radius:999px;padding:2px 10px;color:var(--mut)}
.dlrow{margin-top:auto;padding-top:10px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.dl{background:var(--blue);color:#fff;text-decoration:none;border-radius:999px;padding:8px 20px;font-size:14px;font-weight:600;box-shadow:0 8px 18px -8px rgba(0,113,227,.65);transition:all .22s}
.dl:hover{background:var(--blue2);transform:translateY(-1px)}
.code{font-size:13px;color:var(--mut);background:var(--soft);border:1px dashed var(--line);border-radius:999px;padding:6px 13px;cursor:pointer;font-family:inherit;transition:all .2s}
.code:hover{color:var(--blue);border-color:rgba(0,113,227,.4)}
.copyhint{margin-left:6px;font-weight:600;color:var(--blue)}
.pending{font-size:13.5px;font-weight:600;color:#b25e00;background:rgba(255,149,0,.12);padding:5px 13px;border-radius:999px}
details.fold{margin-top:20px;border:1px solid var(--line);border-radius:var(--radius);background:var(--card);box-shadow:var(--shadow);overflow:hidden}
details.fold.warnfold{background:var(--warnbg);border-color:rgba(215,0,21,.25)}
details.fold summary{cursor:pointer;list-style:none;padding:16px 20px;font-size:16px;font-weight:600;display:flex;align-items:center;gap:10px;user-select:none}
details.fold summary::-webkit-details-marker{display:none}
details.fold summary::after{content:"";margin-left:auto;width:9px;height:9px;border-right:2px solid var(--mut);border-bottom:2px solid var(--mut);transform:rotate(45deg);transition:transform .25s}
details.fold[open] summary::after{transform:rotate(225deg)}
details.fold .foldbody{padding:2px 20px 20px}
.foldnote{color:var(--mut);font-size:13.5px;margin:0 0 14px}
.warnhead{color:#d70015}
.empty{color:var(--mut);padding:28px 0;text-align:center}
footer{max-width:1120px;margin:28px auto 0;padding:20px 22px 40px;border-top:1px solid var(--line);color:var(--mut);font-size:13px;line-height:1.75}
footer p{margin:0 0 8px}footer .domain{font-weight:600;color:var(--ink)}
.more{margin-top:6px;border-top:1px dashed var(--line);padding-top:6px}
.togglebtn{align-self:flex-start;border:0;background:none;color:var(--blue);font-size:13px;font-weight:600;cursor:pointer;padding:4px 0 0;font-family:inherit}
.cardfoot{margin-top:auto;padding-top:8px;display:flex;align-items:center;gap:10px}
.pager{display:flex;align-items:center;gap:14px;justify-content:center;margin:20px 0 4px}
.pager .count{color:var(--mut);font-size:13.5px}
.morebtn{border:1px solid var(--line);background:var(--chip);color:var(--blue);border-radius:999px;padding:8px 26px;font-size:14px;font-weight:600;cursor:pointer;font-family:inherit;transition:all .22s}
.morebtn:hover{border-color:rgba(0,113,227,.45);transform:translateY(-1px)}
@media(max-width:640px){h1{font-size:30px}.heroin{padding:22px 16px 16px}h1{font-size:26px}.stat{flex:none}.controls{top:51px}main{padding:16px 14px 8px}.navin{padding-left:16px;padding-right:16px}.card{padding:13px 14px}}
@media(prefers-color-scheme:dark){:root{--bg:#000;--card:#1c1c1e;--ink:#f5f5f7;--mut:#a1a1a6;--line:rgba(255,255,255,.12);--chip:#1c1c1e;--soft:#2c2c2e;--nav:rgba(22,22,23,.72);--warnbg:#241210;--shadow:0 1px 2px rgba(0,0,0,.4);--shadow-h:0 18px 36px -14px rgba(0,0,0,.7)}
.badge.exp{color:#ff9f0a}.badge.warn{color:#ff6961}.pending{color:#ff9f0a}.warnhead{color:#ff6961}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}*,*::before,*::after{transition:none!important;animation:none!important}.reveal{opacity:1;transform:none}.card:hover{transform:none}}
"""

JS = """
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
// spotlight hover (Aceternity-style, native)
document.addEventListener('pointermove',e=>{
 const c=e.target.closest('.card');if(!c)return;
 const r=c.getBoundingClientRect();
 c.style.setProperty('--mx',((e.clientX-r.left)/r.width*100)+'%');
 c.style.setProperty('--my',((e.clientY-r.top)/r.height*100)+'%');},{passive:true});
// scroll reveal + lazy fold rendering
const io=('IntersectionObserver' in window&&!reduced)?new IntersectionObserver(es=>{
 es.forEach(en=>{if(en.isIntersecting){en.target.classList.add('in');io.unobserve(en.target);}});},{rootMargin:'0px 0px -6% 0px',threshold:.05}):null;
function watchReveals(root){(root||document).querySelectorAll('.card:not(.in)').forEach((c,i)=>{
 if(io){c.classList.add('reveal');c.style.transitionDelay=Math.min(i%9,8)*35+'ms';io.observe(c);}
 else c.classList.add('in');});}
watchReveals(document);
document.querySelectorAll('details.fold').forEach(d=>{
 d.addEventListener('toggle',()=>{if(d.open&&!d.dataset.rendered){d.dataset.rendered='1';
  const t=d.querySelector('template');if(t){d.querySelector('.foldbody').appendChild(t.content.cloneNode(true));watchReveals(d);const sec=d.closest('section').id;if(FSTATE[sec])filt(sec);}}});});
// filtering + pagination (12 per batch)
const PAGE=12,FSTATE={yangmao:{cat:'all',q:'',shown:PAGE},ziyuan:{cat:'all',q:'',shown:PAGE},github:{cat:'all',q:'',shown:PAGE}};
function filt(sec){const st=FSTATE[sec];let total=0,vis=0;
 document.querySelectorAll('#grid-'+sec+' .card').forEach(c=>{
  const ok=(st.cat==='all'||c.dataset.cat===st.cat)&&(!st.q||c.dataset.search.includes(st.q));
  if(ok){total++;if(vis<st.shown){c.style.display='';c.classList.add('in');vis++;}else c.style.display='none';}
  else c.style.display='none';});
 document.querySelectorAll('#'+sec+' details.fold .card').forEach(c=>{
  const ok=(st.cat==='all'||c.dataset.cat===st.cat)&&(!st.q||c.dataset.search.includes(st.q));
  c.style.display=ok?'':'none';if(ok)c.classList.add('in');});
 const pager=document.querySelector('.pager[data-sec="'+sec+'"]');
 if(pager){pager.querySelector('.count').textContent='共 '+total+' 条 · 已显示 '+vis+' 条';
  pager.querySelector('.morebtn').style.display=vis<total?'':'none';}}
document.querySelectorAll('.controls').forEach(box=>{
 const sec=box.dataset.sec;const input=box.querySelector('input');
 box.querySelectorAll('.chip').forEach(ch=>ch.onclick=()=>{
  box.querySelectorAll('.chip').forEach(x=>x.classList.remove('on'));ch.classList.add('on');
  FSTATE[sec].cat=ch.dataset.cat;FSTATE[sec].shown=PAGE;filt(sec);});
 input.oninput=()=>{FSTATE[sec].q=input.value.trim().toLowerCase();FSTATE[sec].shown=PAGE;filt(sec);};});
document.querySelectorAll('.morebtn').forEach(b=>b.onclick=()=>{
 const sec=b.closest('.pager').dataset.sec;FSTATE[sec].shown+=PAGE;filt(sec);});
// card detail toggle
document.addEventListener('click',e=>{
 const b=e.target.closest('.togglebtn');if(!b)return;
 const m=b.parentElement.querySelector('.more');if(!m)return;
 m.hidden=!m.hidden;b.textContent=m.hidden?'详情':'收起';});
// tabs (hash synced)
const tabs=document.querySelectorAll('.tabs a');
function showTab(id){if(id!=='ziyuan'&&id!=='github')id='yangmao';
 document.querySelectorAll('section.tabpage').forEach(x=>x.classList.toggle('active',x.id===id));
 tabs.forEach(a=>a.classList.toggle('on',a.getAttribute('href')==='#'+id));}
tabs.forEach(a=>a.addEventListener('click',e=>{e.preventDefault();
 const id=a.getAttribute('href').slice(1);
 if(location.hash==='#'+id)showTab(id);else location.hash=id;}));
addEventListener('hashchange',()=>showTab(location.hash.slice(1)));
showTab(location.hash.slice(1));
filt('yangmao');filt('ziyuan');filt('github');
// copy extract code
document.addEventListener('click',e=>{
 const b=e.target.closest('.code');if(!b)return;
 const done=()=>{const h=b.querySelector('.copyhint');if(h){const old=h.textContent;h.textContent='已复制';setTimeout(()=>h.textContent=old,1400);}};
 if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(b.dataset.code).then(done).catch(()=>{});
 else{const ta=document.createElement('textarea');ta.value=b.dataset.code;document.body.appendChild(ta);ta.select();try{document.execCommand('copy');done();}catch(_){}ta.remove();}});
// nav shrink + scroll spy
const nav=document.querySelector('nav');
function onScroll(){nav.classList.toggle('scrolled',scrollY>24);}
addEventListener('scroll',onScroll,{passive:true});onScroll();
// click tracking (fire-and-forget, never blocks navigation)
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-track]');if(!el)return;
 try{const payload=JSON.stringify({type:el.dataset.track,name:el.dataset.trackName||el.textContent.trim().slice(0,120)});
  if(navigator.sendBeacon)navigator.sendBeacon('/api/click',new Blob([payload],{type:'application/json'}));
  else fetch('/api/click',{method:'POST',headers:{'content-type':'application/json'},body:payload,keepalive:true}).catch(()=>{});
 }catch(_){}},{passive:true});

// count-up stats
document.querySelectorAll('[data-count]').forEach(el=>{
 const target=+el.dataset.count;
 if(reduced||!target){el.textContent=target;return;}
 const t0=performance.now(),dur=900;
 (function tick(t){const p=Math.min((t-t0)/dur,1),e=1-Math.pow(1-p,3);
  el.textContent=Math.round(target*e);if(p<1)requestAnimationFrame(tick);})(t0);});
"""

def build(offers, resources, today, github=None):
    github = github or []
    offers = [o for o in offers if not o.get("dismissed")]
    offers.sort(key=lambda o: (o.get("discoveredAt") or "", o.get("valueScore") or 0), reverse=True)
    live = [o for o in offers if o.get("displayStatus") != "expired"]
    expired = [o for o in offers if o.get("displayStatus") == "expired"]
    good = [o for o in live if not is_warn(o)]
    warn = [o for o in live if is_warn(o)]
    resources = [r for r in resources if r.get("status") in (None, "", "published") and (r.get("driveUrl") or "").strip()]  # 待上传（无下载链接）不对外显示，用户2026-12-28要求
    resources.sort(key=lambda r: (bool(r.get("featured")), r.get("updatedAt") or ""), reverse=True)
    rcats = ["全部"] + sorted({r.get("category") for r in resources if r.get("category")})
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    def _isnew(o):
        try: return bool(today and o.get("discoveredAt") and (date.fromisoformat(today)-date.fromisoformat(o["discoveredAt"])).days<=3)
        except ValueError: return False
    new_count = sum(1 for o in good if _isnew(o))
    dl_count = sum(1 for r in resources if r.get("driveUrl"))
    chips = "".join(f'<button class="chip{" on" if k=="all" else ""}" data-cat="{k}">{v}</button>' for k, v in CATS)
    rchips = "".join(f'<button class="chip{" on" if c=="全部" else ""}" data-cat="{"all" if c=="全部" else esc(c)}">{esc(c)}</button>' for c in rcats)
    warn_html = ""
    if warn:
        warn_html = f'<details class="fold warnfold"><summary><span class="warnhead">警示 / 待核实</span><span class="badge warn">{len(warn)} 条</span></summary><div class="foldbody"><p class="foldnote">以下未核实到官方来源，仅作线索，领取前请自行核对官方页面，谨防过期与骗局。展开后加载。</p></div><template><div class="grid">' + "".join(offer_card(o, today) for o in warn) + "</div></template></details>"
    exp_html = ""
    exp_html = ''
    github_sorted = sorted(github, key=lambda g: g.get("date") or "", reverse=True)
    github = github_sorted
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>见山资源站 · 免费AI额度/服务器/域名羊毛与干货资源</title>
<meta name="description" content="见山资源站：每日核实官方页面的免费AI额度、免费服务器、免费域名与生活类真白嫖活动，过期自动下架；原创干货资源包夸克下载，含0元建站、AI额度防扣费、提示词模板。">
<meta name="keywords" content="免费AI额度,免费服务器,免费域名,羊毛,白嫖,干货资源,提示词模板,0元建站">
<link rel="canonical" href="https://jakhub.eu.cc/">
<meta property="og:type" content="website"><meta property="og:site_name" content="见山资源站">
<meta property="og:title" content="见山资源站 · 真免费，才上架">
<meta property="og:description" content="每日核实的免费AI额度、服务器、域名与生活白嫖活动，过期自动下架；干货资源包下载。">
<meta property="og:url" content="https://jakhub.eu.cc/">
<meta name="twitter:card" content="summary">
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"WebSite","name":"见山资源站","url":"https://jakhub.eu.cc/","description":"每日核实的免费AI额度、服务器、域名与生活白嫖活动，以及干货资源包下载。","inLanguage":"zh-CN"}}</script>
<style>{CSS}</style></head><body>
<nav><div class="navin"><span class="logo">见山资源站</span>
<div class="tabs"><a href="#yangmao" data-track="tab" data-track-name="羊毛">羊毛</a><a href="#ziyuan" data-track="tab" data-track-name="资源">资源</a><a href="#github" data-track="tab" data-track-name="GitHub精选">GitHub精选</a></div></div></nav>
<header class="hero"><div class="heroin">
<p class="eyebrow">见山资源站 · 每日核实 · 自动更新</p>
<h1>真免费，才上架。</h1>
<p class="herosub">免费 AI 额度、服务器、域名与生活白嫖，逐条核实官方页面；干货资源包夸克直下。补贴、满减、随机立减一律不收。</p>
<div class="stats">
<div class="stat"><b data-count="{len(good)}">0</b><span>有效羊毛</span></div>
<div class="stat"><b data-count="{new_count}">0</b><span>近 3 天新发现</span></div>
<div class="stat"><b data-count="{len(resources)}">0</b><span>资源包</span></div>
<div class="stat"><b data-count="{dl_count}">0</b><span>可直接下载</span></div>
</div></div></header>
<main>
<section id="yangmao" class="tabpage active">
<div class="sechead"><h2 class="sectitle">羊毛</h2><p class="sub">最新在前 · 官方链接直达 · 临期与绑卡一眼看清</p></div>
<div class="controls" data-sec="yangmao">{chips}<span class="searchwrap"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/></svg><input type="search" placeholder="搜索活动、厂商…"></span></div>
<div class="grid" id="grid-yangmao">{"".join(offer_card(o, today) for o in good) or '<p class="empty">暂无有效活动。</p>'}</div>
<div class="pager" data-sec="yangmao"><span class="count"></span><button class="morebtn" type="button">加载更多</button></div>
{warn_html}{exp_html}
</section>
<section id="ziyuan" class="tabpage">
<div class="sechead"><h2 class="sectitle">资源</h2><p class="sub">原创与开源 / 官方免费干货包 · 夸克网盘下载 · 提取码点一下复制</p></div>
<div class="controls" data-sec="ziyuan">{rchips}<span class="searchwrap"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/></svg><input type="search" placeholder="搜索资源、标签…"></span></div>
<div class="grid" id="grid-ziyuan">{"".join(resource_card(r) for r in resources) or '<p class="empty">暂无资源。</p>'}</div>
<div class="pager" data-sec="ziyuan"><span class="count"></span><button class="morebtn" type="button">加载更多</button></div>
</section>
<section id="github" class="tabpage">
<div class="sechead"><h2 class="sectitle">每日 GitHub 精选</h2><p class="sub">AI 实用开源项目 · 核实 stars / 许可证 / 活跃度 · 每日更新</p></div>
<div class="controls" data-sec="github"><button class="chip on" data-cat="all">全部</button><span class="searchwrap"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/></svg><input type="search" placeholder="搜索项目、标签…"></span></div>
<div class="grid" id="grid-github">{"".join(github_card(g) for g in github) or '<p class="empty">暂无精选。</p>'}</div>
<div class="pager" data-sec="github"><span class="count"></span><button class="morebtn" type="button">加载更多</button></div>
</section>
</main>
<footer>
<p>更新时间：{now}（Asia/Shanghai），自动更新。活动信息以官方页面为准，领取前请核对截止、绑卡与自动续费条款。</p>
<p>收录标准：正规活动核实官方现行页面才进有效列表，未核实的只进警示区；生活类只收真白嫖（实际支出 0 或 ≤1 元），补贴、满减、随机立减、折扣不收；资源只收原创、开源或官方免费内容。</p>
<p class="domain">jakhub.eu.cc · 见山资源站</p>
</footer>
<script>{JS}</script><div id="floatcontact" style="position:fixed;right:18px;top:50%;transform:translateY(-50%);z-index:60;width:224px;background:var(--card,#fff);border:1px solid var(--line);border-radius:18px;box-shadow:0 18px 40px -16px rgba(0,0,0,.28);padding:14px;text-align:center">
<div style="font-weight:700;font-size:17px;margin-bottom:4px">站长 Jak</div>
<div style="font-size:13px;color:var(--mut);line-height:1.55;margin-bottom:10px">免费AI/服务器/域名羊毛与干货资源，每日核实更新。交流与需求扫码加微信</div>
<img data-track="qr" data-track-name="站长微信二维码" src="wechat-qr.jpg" alt="站长微信二维码" width="196" height="196" style="border-radius:12px;object-fit:cover" loading="lazy">
<button id="floatclose" aria-label="关闭" style="position:absolute;top:6px;right:8px;border:0;background:transparent;color:var(--mut);font-size:16px;cursor:pointer;line-height:1">×</button>
</div>
<style>@media(max-width:900px){{#floatcontact{{top:auto;bottom:16px;right:14px;transform:none;width:118px;padding:10px}}#floatcontact img{{width:98px;height:98px}}}}</style>
<script>document.getElementById('floatclose').onclick=function(){{document.getElementById('floatcontact').style.display='none'}};</script>
</body></html>""", {"good": len(good), "warn": len(warn), "expired": len(expired), "resources": len(resources), "github": len(github)}

def minify(doc):
    # 轻量 minify: 压缩 <style>/<script> 内空白与标签间空白，不动文本内容语义
    def _css(m):
        c = re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S)
        c = re.sub(r"\s+", " ", c)
        c = re.sub(r"\s*([{}:;,>])\s*", r"\1", c).replace(";}", "}")
        return "<style>" + c.strip() + "</style>"
    def _js(m):
        lines = [ln.strip() for ln in m.group(1).splitlines()]
        lines = [ln for ln in lines if ln and not ln.startswith("//")]
        return "<script>" + "\n".join(lines) + "</script>"
    doc = re.sub(r"<style>(.*?)</style>", _css, doc, flags=re.S)
    doc = re.sub(r"<script>(.*?)</script>", _js, doc, flags=re.S)
    doc = re.sub(r">\s+<", "><", doc)
    return doc.strip()

HEADERS = """/*
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
/index.html
  Cache-Control: public, max-age=0, must-revalidate
/
  Cache-Control: public, max-age=0, must-revalidate
"""

DEMO_OFFERS = [{"name": "示例免费额度", "provider": "Example", "category": "ai", "summary": "演示条目", "valueLabel": "100万 token", "deadlineLabel": "2026-12-31", "cardReq": "no", "eligibility": "新用户", "sourceName": "官网", "sourceUrl": "https://example.com", "verifiedAt": "2026-12-28", "discoveredAt": "2026-12-28", "displayStatus": "active", "valueScore": 80},
 {"name": "⚠️ 示例待核活动", "provider": "Example", "category": "life", "summary": "演示警示条目", "valueLabel": "0元", "deadlineLabel": "未公布", "cardReq": "unknown", "sourceName": "第三方转述", "sourceUrl": "https://example.com", "verifiedAt": "待直核", "discoveredAt": "2026-12-27", "displayStatus": "active", "valueScore": 50}]
DEMO_RES = [{"title": "示例资源包", "category": "工具", "tagline": "演示资源", "tags": ["示例"], "driveUrl": "https://pan.quark.cn/s/example", "extractCode": "", "featured": True, "status": "published", "updatedAt": "2026-12-28T00:00:00Z", "sizeFormat": "演示", "license": "原创"}]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("offers", nargs="?", default=str(Path(__file__).parent / "offers.json"))
    ap.add_argument("resources", nargs="?", default=str(Path(__file__).parent / "resources.json"))
    ap.add_argument("-o", "--out", default=str(Path(__file__).parent / "dist" / "index.html"))
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    if a.demo:
        offers, resources, today, github = DEMO_OFFERS, DEMO_RES, "2026-12-28", []
    else:
        offers, t1 = load(a.offers, "offers")
        resources, t2 = load(a.resources, "resources")
        gh_path = Path(__file__).parent / "github.json"
        github, _ = load(str(gh_path), "github") if gh_path.exists() else ([], None)
        today = t1 or t2 or datetime.now(TZ).date().isoformat()
    html_doc, stats = build(offers, resources, today, github)
    html_doc = minify(html_doc)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_doc, encoding="utf-8")
    (out.parent / "_headers").write_text(HEADERS, encoding="utf-8")
    gh_sorted = sorted(github, key=lambda g: g.get("date") or "", reverse=True)
    gh_dir = out.parent / "github"; gh_dir.mkdir(parents=True, exist_ok=True)
    for g in gh_sorted:
        (gh_dir / f"{github_slug(g)}.html").write_text(minify(github_detail(g, gh_sorted)), encoding="utf-8")
    (out.parent / "sitemap.xml").write_text(sitemap_xml(gh_sorted, today), encoding="utf-8")
    print(json.dumps({"out": str(out), "bytes": out.stat().st_size, **stats}, ensure_ascii=False))

if __name__ == "__main__":
    main()
