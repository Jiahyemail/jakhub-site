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
  - expired 条目放羊毛区底部「已失效」折叠区（不占主列表，避免误领）
  - 警示/待核（name 含 ⚠ 或 verifiedAt=待直核）单独分区，红色标注
  - 按 discoveredAt 倒序，3 天内标「新发现」
"""
import argparse, html, json, sys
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
    title = f'<a href="{esc(url)}" target="_blank" rel="noopener">{name}</a>' if url else name
    meta = []
    if o.get("valueLabel"): meta.append(f'<span class="val">{esc(o["valueLabel"])}</span>')
    if o.get("deadlineLabel"): meta.append(f'截止：{esc(o["deadlineLabel"])}')
    meta.append(CARD.get(o.get("cardReq"), "绑卡未明"))
    if disc: meta.append(f'发现 {esc(disc)}')
    if o.get("verifiedAt"): meta.append(f'核实 {esc(o["verifiedAt"])}')
    rows = ""
    for label, key in [("资格", "eligibility"), ("续费/后续", "renewal"), ("注意", "note")]:
        if o.get(key): rows += f'<p class="row"><span>{label}</span>{esc(o[key])}</p>'
    src = ""
    if url:
        src = f'<a class="src" href="{esc(url)}" target="_blank" rel="noopener">{esc(o.get("sourceName") or "官方链接")} ↗</a>'
    search = esc(" ".join(str(o.get(k) or "") for k in ("name", "provider", "summary", "valueLabel")).lower())
    return f'''<article class="card{' warncard' if warn else ''}" data-cat="{esc(o.get("category"))}" data-search="{search}">
<div class="chead"><span class="cat">{esc(CAT_LABEL.get(o.get("category"), o.get("category")))}</span><span class="prov">{esc(o.get("provider"))}</span>{badges}</div>
<h3>{title}</h3><p class="sum">{esc(o.get("summary"))}</p>
<p class="meta">{" · ".join(meta)}</p>{rows}{src}</article>'''

def resource_card(r):
    tags = "".join(f'<span class="tag">{esc(t)}</span>' for t in (r.get("tags") or []))
    if r.get("driveUrl"):
        dl = f'<a class="dl" href="{esc(r["driveUrl"])}" target="_blank" rel="noopener">夸克网盘下载</a>'
        if r.get("extractCode"): dl += f'<span class="code">提取码 {esc(r["extractCode"])}</span>'
    else:
        dl = '<span class="pending">待上传</span>'
    upd = (r.get("updatedAt") or "")[:10]
    search = esc(" ".join([str(r.get(k) or "") for k in ("title", "category", "tagline")] + list(r.get("tags") or [])).lower())
    feat = '<span class="badge new">精选</span>' if r.get("featured") else ""
    return f'''<article class="card" data-cat="{esc(r.get("category"))}" data-search="{search}">
<div class="chead"><span class="cat">{esc(r.get("category"))}</span>{feat}</div>
<h3>{esc(r.get("title"))}</h3><p class="sum">{esc(r.get("tagline"))}</p>
<p class="meta">{esc(r.get("sizeFormat"))}{" · 更新 " + esc(upd) if upd else ""}{" · " + esc(r.get("license")) if r.get("license") else ""}</p>
<div class="tags">{tags}</div><div class="dlrow">{dl}</div></article>'''

CSS = """
*{box-sizing:border-box}body{margin:0;background:#f5f5f7;color:#1d1d1f;font:15px/1.55 -apple-system,"SF Pro Text","PingFang SC","Microsoft YaHei",sans-serif}
nav{position:sticky;top:0;z-index:10;backdrop-filter:saturate(180%) blur(20px);background:rgba(251,251,253,.8);border-bottom:1px solid rgba(0,0,0,.08)}
.navin{max-width:1080px;margin:auto;padding:10px 20px;display:flex;align-items:center;gap:18px}
.logo{font-weight:600;font-size:17px}.tabs{display:flex;gap:6px}
.tabs a{color:#1d1d1f;text-decoration:none;padding:5px 14px;border-radius:999px;font-size:14px}
.tabs a.on{background:#0071e3;color:#fff}
main{max-width:1080px;margin:auto;padding:28px 20px 40px}
h1{font-size:30px;margin:0 0 6px;letter-spacing:-.02em}.sub{color:#6e6e73;margin:0 0 20px}
h2{font-size:21px;margin:34px 0 14px}
.controls{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 18px;align-items:center}
.chip{border:1px solid rgba(0,0,0,.12);background:#fff;color:#1d1d1f;border-radius:999px;padding:5px 14px;font-size:14px;cursor:pointer}
.chip.on{background:#0071e3;border-color:#0071e3;color:#fff}
input[type=search]{flex:1;min-width:180px;border:1px solid rgba(0,0,0,.12);border-radius:999px;padding:7px 16px;font-size:14px;background:#fff;color:inherit}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}
.card{background:#fff;border-radius:18px;padding:18px;box-shadow:0 1px 3px rgba(0,0,0,.05)}
.warncard{outline:1.5px solid rgba(255,59,48,.55)}
.chead{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px}
.cat{font-size:12px;color:#0071e3;font-weight:600}.prov{font-size:13px;color:#6e6e73}
.badge{font-size:12px;padding:1px 8px;border-radius:999px;background:#e8f2fe;color:#0071e3}
.badge.exp{background:#fff3e0;color:#b25e00}.badge.warn{background:#ffe9e7;color:#d70015}.badge.card{background:#f2f2f7;color:#6e6e73}
h3{font-size:16.5px;margin:0 0 6px;line-height:1.4}h3 a{color:inherit;text-decoration:none}h3 a:hover{color:#0071e3}
.sum{margin:0 0 8px}.meta{color:#6e6e73;font-size:13px;margin:0 0 8px}.val{color:#0071e3;font-weight:600}
.row{font-size:13.5px;margin:4px 0;color:#3a3a3c}.row span{color:#6e6e73;margin-right:6px}
.src{font-size:13.5px;color:#0071e3;text-decoration:none}
.tags{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.tag{font-size:12px;background:#f2f2f7;border-radius:999px;padding:2px 9px;color:#3a3a3c}
.dlrow{margin-top:10px;display:flex;gap:10px;align-items:center}
.dl{background:#0071e3;color:#fff;text-decoration:none;border-radius:999px;padding:6px 16px;font-size:14px}
.code{font-size:13px;color:#6e6e73}.pending{font-size:13.5px;color:#b25e00}
.warnbox{background:#fff5f4;border:1px solid rgba(255,59,48,.35);border-radius:18px;padding:6px 18px 18px}
details{margin-top:26px}summary{cursor:pointer;color:#6e6e73;font-size:15px;padding:8px 0}
footer{max-width:1080px;margin:auto;padding:0 20px 44px;color:#6e6e73;font-size:13px;line-height:1.7}
.empty{color:#6e6e73;padding:24px 0}
@media(prefers-color-scheme:dark){body{background:#000;color:#f5f5f7}nav{background:rgba(22,22,23,.8);border-color:rgba(255,255,255,.14)}
.tabs a{color:#f5f5f7}.card{background:#1c1c1e;box-shadow:none}.chip,input[type=search]{background:#1c1c1e;color:#f5f5f7;border-color:rgba(255,255,255,.18)}
.sub,.meta,.prov,.code,footer,.empty,summary{color:#a1a1a6}.row{color:#d1d1d6}.tag{background:#2c2c2e;color:#d1d1d6}.warnbox{background:#2a1512}}
"""

JS = """
function filt(sec,cat,q){document.querySelectorAll('#'+sec+' .card').forEach(c=>{
 const ok=(cat==='all'||c.dataset.cat===cat)&&(!q||c.dataset.search.includes(q));
 c.style.display=ok?'':'none';});
 document.querySelectorAll('#'+sec+' .grid').forEach(g=>{
  const any=[...g.children].some(c=>c.style.display!=='none');
  g.style.display=any?'':'none';
  const h=g.previousElementSibling; if(h&&h.tagName==='H2')h.style.display=any?'':'none';});}
document.querySelectorAll('.controls').forEach(box=>{
 const sec=box.dataset.sec;let cat='all';
 box.querySelectorAll('.chip').forEach(ch=>ch.onclick=()=>{
  box.querySelectorAll('.chip').forEach(x=>x.classList.remove('on'));ch.classList.add('on');
  cat=ch.dataset.cat;filt(sec,cat,box.querySelector('input').value.trim().toLowerCase());});
 box.querySelector('input').oninput=e=>filt(sec,cat,e.target.value.trim().toLowerCase());});
const tabs=document.querySelectorAll('.tabs a');
function spy(){let cur='yangmao';['yangmao','ziyuan'].forEach(id=>{
 const el=document.getElementById(id);if(el&&el.getBoundingClientRect().top<160)cur=id;});
 tabs.forEach(a=>a.classList.toggle('on',a.getAttribute('href')==='#'+cur));}
addEventListener('scroll',spy,{passive:true});spy();
"""

def build(offers, resources, today):
    offers = [o for o in offers if not o.get("dismissed")]
    offers.sort(key=lambda o: (o.get("discoveredAt") or "", o.get("valueScore") or 0), reverse=True)
    live = [o for o in offers if o.get("displayStatus") != "expired"]
    expired = [o for o in offers if o.get("displayStatus") == "expired"]
    good = [o for o in live if not is_warn(o)]
    warn = [o for o in live if is_warn(o)]
    resources = [r for r in resources if r.get("status") in (None, "", "published")]
    resources.sort(key=lambda r: (bool(r.get("featured")), r.get("updatedAt") or ""), reverse=True)
    rcats = ["全部"] + sorted({r.get("category") for r in resources if r.get("category")})
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    chips = "".join(f'<button class="chip{" on" if k=="all" else ""}" data-cat="{k}">{v}</button>' for k, v in CATS)
    rchips = "".join(f'<button class="chip{" on" if c=="全部" else ""}" data-cat="{"all" if c=="全部" else esc(c)}">{esc(c)}</button>' for c in rcats)
    warn_html = ""
    if warn:
        warn_html = f'<h2>警示 / 待核实（{len(warn)}）</h2><div class="warnbox"><p class="meta" style="padding-top:12px">以下未核实到官方来源，仅作线索，领取前请自行核对官方页面，谨防过期与骗局。</p><div class="grid">' + "".join(offer_card(o, today) for o in warn) + "</div></div>"
    exp_html = ""
    if expired:
        exp_html = f'<details><summary>已失效（{len(expired)}）</summary><div class="grid">' + "".join(offer_card(o, today) for o in expired) + "</div></details>"
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>jakhub · 羊毛与资源</title>
<meta name="description" content="每日核实的免费 AI 额度、服务器、域名与生活白嫖活动，以及干货资源包下载。">
<style>{CSS}</style></head><body>
<nav><div class="navin"><span class="logo">jakhub</span>
<div class="tabs"><a href="#yangmao">羊毛</a><a href="#ziyuan">资源</a></div></div></nav>
<main>
<section id="yangmao">
<h1>羊毛</h1>
<p class="sub">免费 AI 额度 · 服务器 · 域名 · 生活白嫖，每条核实官方页面后上架，最新在前。当前有效 {len(good)} 条。</p>
<div class="controls" data-sec="yangmao">{chips}<input type="search" placeholder="搜索活动、厂商…"></div>
<div class="grid">{"".join(offer_card(o, today) for o in good) or '<p class="empty">暂无有效活动。</p>'}</div>
{warn_html}{exp_html}
</section>
<section id="ziyuan">
<h1 style="margin-top:44px">资源</h1>
<p class="sub">原创与开源/官方免费干货包，夸克网盘下载。共 {len(resources)} 条，{sum(1 for r in resources if r.get("driveUrl"))} 条可下载。</p>
<div class="controls" data-sec="ziyuan">{rchips}<input type="search" placeholder="搜索资源、标签…"></div>
<div class="grid">{"".join(resource_card(r) for r in resources) or '<p class="empty">暂无资源。</p>'}</div>
</section>
</main>
<footer>
<p>更新时间：{now}（Asia/Shanghai），自动更新。活动信息以官方页面为准，领取前请核对截止、绑卡与自动续费条款。</p>
<p>收录标准：正规活动核实官方现行页面才进有效列表，未核实的只进警示区；生活类只收真白嫖（实际支出 0 或 ≤1 元），补贴、满减、随机立减、折扣不收；资源只收原创、开源或官方免费内容。</p>
<p>jakhub.eu.cc</p>
</footer>
<script>{JS}</script></body></html>""", {"good": len(good), "warn": len(warn), "expired": len(expired), "resources": len(resources)}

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
        offers, resources, today = DEMO_OFFERS, DEMO_RES, "2026-12-28"
    else:
        offers, t1 = load(a.offers, "offers")
        resources, t2 = load(a.resources, "resources")
        today = t1 or t2 or datetime.now(TZ).date().isoformat()
    html_doc, stats = build(offers, resources, today)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_doc, encoding="utf-8")
    print(json.dumps({"out": str(out), "bytes": out.stat().st_size, **stats}, ensure_ascii=False))

if __name__ == "__main__":
    main()
