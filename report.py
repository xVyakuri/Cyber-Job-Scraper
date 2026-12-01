"""
Write the sortable HTML table (+ CSV and JSON copies).
"""
from __future__ import annotations

import csv
import html
import json
import os
from datetime import datetime

COLS = [("company", "Company"), ("title", "Position"), ("posted", "Date Posted"),
        ("salary", "Salary"), ("location", "Location")]


def to_record(job, now):
    note = " (updated)" if job.extra.get("date_fallback") else ""   # Greenhouse updated_at fallback
    if job.posted is None:
        posted, known = "Date unknown", False
    elif job.date_only:
        posted, known = job.posted.strftime("%Y-%m-%d") + note, True
    else:
        posted, known = job.posted.astimezone().strftime("%Y-%m-%d %H:%M") + note, True
    return {"company": job.company, "title": job.title, "posted": posted, "posted_known": known,
            "salary": job.salary or "Not listed", "location": job.location or "Unknown",
            "url": job.url, "source": job.source}


_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Entry-level cybersecurity jobs - {stamp}</title>
<style>
:root{{--bg:#fff;--fg:#1a1a1a;--mut:#666;--line:#e2e2e2;--head:#f4f5f7;--acc:#0b5fff;--warn:#8a5a00;--warnbg:#fff4d6}}
@media (prefers-color-scheme:dark){{:root{{--bg:#16181d;--fg:#e8e8e8;--mut:#9aa0a6;--line:#2c3038;--head:#1f232a;--acc:#6ea0ff;--warn:#ffcf70;--warnbg:#3a2f12}}}}
body{{margin:0;padding:24px;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif}}
h1{{font-size:20px;margin:0 0 4px}} .sub{{color:var(--mut);margin-bottom:14px}}
input{{padding:8px 10px;width:min(420px,100%);border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg)}}
.wrap{{overflow-x:auto;margin-top:12px;border:1px solid var(--line);border-radius:8px}}
table{{border-collapse:collapse;width:100%;min-width:760px}}
th,td{{padding:9px 12px;text-align:left;border-bottom:1px solid var(--line);vertical-align:top}}
th{{background:var(--head);cursor:pointer;user-select:none;position:sticky;top:0;white-space:nowrap}}
th.asc::after{{content:" \\25B2"}} th.desc::after{{content:" \\25BC"}}
a{{color:var(--acc);text-decoration:none}} a:hover{{text-decoration:underline}}
.tag{{background:var(--warnbg);color:var(--warn);border-radius:4px;padding:1px 6px;font-size:12px}}
.mut{{color:var(--mut)}}
</style></head><body>
<h1>Entry-level cybersecurity jobs</h1>
<div class="sub">Generated {stamp} &middot; window: last {hours}h &middot; <span id="count"></span></div>
<input id="q" placeholder="Filter by company, title, location..." aria-label="Filter">
<div class="wrap"><table id="t"><thead><tr>{heads}</tr></thead><tbody></tbody></table></div>
<script>
const DATA={data};
const cols={cols};
let sortKey="posted",dir=-1;
const tb=document.querySelector("#t tbody"),q=document.querySelector("#q");
function esc(s){{return String(s).replace(/[&<>"]/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}}[c]))}}
function render(){{
  const f=q.value.toLowerCase();
  const rows=DATA.filter(r=>!f||cols.some(c=>String(r[c]).toLowerCase().includes(f)));
  rows.sort((a,b)=>{{
    let x=a[sortKey],y=b[sortKey];
    if(sortKey==="posted"){{x=a.posted_known?x:"";y=b.posted_known?y:""}}
    return (x>y?1:x<y?-1:0)*dir}});
  tb.innerHTML=rows.map(r=>"<tr>"+
    "<td>"+esc(r.company)+"</td>"+
    "<td>"+(r.url?'<a href="'+esc(r.url)+'" target="_blank" rel="noopener">'+esc(r.title)+"</a>":esc(r.title))+"</td>"+
    "<td>"+(r.posted_known?esc(r.posted):'<span class="tag">Date unknown</span>')+"</td>"+
    "<td"+(r.salary==="Not listed"?' class="mut"':"")+">"+esc(r.salary)+"</td>"+
    "<td>"+esc(r.location)+"</td></tr>").join("");
  document.querySelector("#count").textContent=rows.length+" of "+DATA.length+" jobs";
  document.querySelectorAll("th").forEach(th=>{{th.className=th.dataset.k===sortKey?(dir>0?"asc":"desc"):""}});
}}
document.querySelectorAll("th").forEach(th=>th.onclick=()=>{{
  const k=th.dataset.k;dir=(k===sortKey)?-dir:1;sortKey=k;render()}});
q.oninput=render;render();
</script></body></html>"""


def write_report(records, outdir, hours, stamp=None):
    os.makedirs(outdir, exist_ok=True)
    stamp = stamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    pretty = datetime.now().strftime("%Y-%m-%d %H:%M")
    heads = "".join(f'<th data-k="{k}">{html.escape(l)}</th>' for k, l in COLS)
    data = json.dumps(records, ensure_ascii=False).replace("</", "<\\/")
    page = _PAGE.format(stamp=pretty, hours=hours, heads=heads, data=data,
                        cols=json.dumps([k for k, _ in COLS]))
    paths = {}
    for ext, content in (("html", page),):
        p = os.path.join(outdir, f"jobs_{stamp}.{ext}")
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        paths[ext] = p
    with open(os.path.join(outdir, "latest.html"), "w", encoding="utf-8") as f:
        f.write(page)
    p = os.path.join(outdir, f"jobs_{stamp}.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[k for k, _ in COLS] + ["url", "source"], extrasaction="ignore")
        w.writeheader()
        w.writerows(records)
    paths["csv"] = p
    p = os.path.join(outdir, f"jobs_{stamp}.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2, ensure_ascii=False)
    paths["json"] = p
    return paths
