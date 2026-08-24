#!/usr/bin/env python3
"""
build_site.py — render README.md into a standalone index.html for GitHub Pages.

Edit README.md, run this, commit. Everything is inlined (CSS + JS), so the site is
index.html plus the downloadable files sitting next to it.

    pip install markdown
    python build_site.py
"""

import html
import os
import re

import markdown

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "README.md")
DST = os.path.join(HERE, "index.html")

REPO_URL = "https://github.com/cuzelac/howto-img-to-model-trellis2"

# Files offered as downloads, grouped into cards.
DOWNLOADS = [
    ("Scripts", "Helper tooling. <code>comfy_workflow.py</code> is stdlib-only; "
                "the other two need <code>opencv-python</code>.", [
        ("scripts/comfy_workflow.py", "Validate API workflows against your live ComfyUI, then run them."),
        ("scripts/extract_frames.py", "Pull cardinal views out of an orbit video."),
        ("scripts/preprocess_views.py", "CLAHE &ldquo;model food&rdquo; preprocessing."),
    ]),
    ("Clean workflows", "API format. Structurally checked, never executed &mdash; "
                        "<strong>run <code>verify</code> before trusting these</strong>.", [
        ("workflows/00_wan22_orbit.json", "Wan 2.2 image-to-video turntable."),
        ("workflows/01_geometry_fast.json", "Multi-view geometry only. For fast iteration."),
        ("workflows/02_generate_and_refine.json", "Full generate + multi-view refine."),
        ("workflows/03_texture_from_glb.json", "Texture an existing GLB with colour views."),
    ]),
    ("Chris&rsquo;s originals", "The files that actually ran and produced the final mesh. "
                                "Cluttered and rig-specific, but known good.", [
        ("workflows/originals-from-chris/I2V Rotate Object - wan2.2_image2video.json",
         "The real orbit workflow (UI format)."),
        ("workflows/originals-from-chris/MR_base.json",
         "Multi-view generation + stock refiner (API format)."),
        ("workflows/originals-from-chris/MR1_A1.json",
         "A refiner parameter-sweep variant (API format)."),
        ("workflows/originals-from-chris/Trellis2_High_Quality.json",
         "Single-view full pipeline (UI format)."),
        ("workflows/originals-from-chris/Trellis2_Master_KitchenSink.json",
         "214-node everything workflow (UI format)."),
    ]),
]

CSS = """
:root{
  --bg:#12100e; --bg-soft:#1a1714; --bg-card:#1f1b17;
  --ink:#e8e2d9; --ink-dim:#a89c8d; --ink-faint:#7a6f62;
  --ember:#e2703a; --ember-soft:#c4552a; --rule:#332c26;
  --ok:#7fa86b;
  --mono:ui-monospace,SFMono-Regular,"SF Mono",Menlo,Consolas,monospace;
  --sans:-apple-system,BlinkMacSystemFont,"Segoe UI",Inter,Roboto,Helvetica,Arial,sans-serif;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{
  margin:0; background:var(--bg); color:var(--ink);
  font-family:var(--sans); font-size:16.5px; line-height:1.68;
  -webkit-font-smoothing:antialiased;
}
a{color:var(--ember); text-decoration:none}
a:hover{text-decoration:underline}

/* ---------- shell ---------- */
.shell{display:grid; grid-template-columns:266px minmax(0,1fr); gap:0; max-width:1240px; margin:0 auto}
.side{
  position:sticky; top:0; height:100vh; overflow-y:auto;
  border-right:1px solid var(--rule); padding:30px 20px 50px; background:var(--bg-soft);
}
.side::-webkit-scrollbar{width:7px}
.side::-webkit-scrollbar-thumb{background:var(--rule); border-radius:4px}
.main{padding:52px 56px 120px; min-width:0}

.brandmark{font-family:var(--mono); font-size:10.5px; letter-spacing:.18em;
  text-transform:uppercase; color:var(--ember); margin-bottom:6px}
.brandsub{font-size:13px; color:var(--ink-faint); margin-bottom:26px; line-height:1.45}

nav a{display:block; padding:5px 10px; margin:1px 0; border-radius:5px;
  color:var(--ink-dim); font-size:13.5px; border-left:2px solid transparent}
nav a:hover{background:rgba(226,112,58,.08); color:var(--ink); text-decoration:none}
nav a.h3{padding-left:22px; font-size:12.8px; color:var(--ink-faint)}
nav a.active{color:var(--ember); border-left-color:var(--ember); background:rgba(226,112,58,.07)}

/* ---------- masthead ---------- */
.masthead{border-bottom:1px solid var(--rule); padding-bottom:26px; margin-bottom:34px}
.masthead h1{margin:0 0 12px; font-size:2.35rem; line-height:1.14; letter-spacing:-.02em}
.standfirst{font-size:1.08rem; color:var(--ink-dim); margin:0; max-width:60ch}
.repo{display:inline-flex; align-items:center; gap:8px; margin-top:16px;
  padding:7px 13px; border:1px solid var(--rule); border-radius:20px;
  background:var(--bg-card); color:var(--ink-dim);
  font-family:var(--mono); font-size:12.4px; transition:border-color .13s,color .13s}
.repo:hover{border-color:var(--ember); color:var(--ember); text-decoration:none}
.repo svg{flex:none}
.side .repo{margin:0 0 22px; font-size:11px; padding:6px 11px; gap:6px}
.side .repo span{overflow:hidden; text-overflow:ellipsis; white-space:nowrap}

/* ---------- type ---------- */
h2{font-size:1.42rem; margin:2.6em 0 .7em; padding-top:.35em; letter-spacing:-.01em;
   border-top:1px solid var(--rule)}
h2:first-of-type{border-top:none}
h3{font-size:1.09rem; margin:2em 0 .55em; color:#f2ece3}
p,li{max-width:74ch}
strong{color:#fff; font-weight:600}
hr{border:none; border-top:1px solid var(--rule); margin:2.6em 0}

code{font-family:var(--mono); font-size:.855em; background:#241f1a;
  border:1px solid var(--rule); border-radius:4px; padding:.1em .38em; color:#f0c9a8}
pre{background:#0d0b09; border:1px solid var(--rule); border-left:3px solid var(--ember-soft);
  border-radius:7px; padding:15px 17px; overflow-x:auto; font-size:13.2px; line-height:1.6}
pre code{background:none; border:none; padding:0; color:#d8d0c4; font-size:inherit}
pre::-webkit-scrollbar{height:8px}
pre::-webkit-scrollbar-thumb{background:var(--rule); border-radius:4px}

blockquote{margin:1.5em 0; padding:14px 20px; background:rgba(226,112,58,.07);
  border-left:3px solid var(--ember); border-radius:0 7px 7px 0}
blockquote p{margin:.4em 0}
blockquote strong:first-child{color:var(--ember)}

table{border-collapse:collapse; width:100%; margin:1.5em 0; font-size:14.2px; display:block; overflow-x:auto}
th,td{border:1px solid var(--rule); padding:9px 13px; text-align:left; vertical-align:top}
th{background:#241f1a; font-weight:600; color:#fff; white-space:nowrap}
tr:nth-child(even) td{background:rgba(255,255,255,.017)}
td code{white-space:nowrap}

ul,ol{padding-left:1.35em}
li{margin:.42em 0}

/* ---------- pipeline diagram ---------- */
.pipe{background:#0d0b09; border:1px solid var(--rule); border-radius:8px;
  padding:18px 20px; font-family:var(--mono); font-size:13px; line-height:1.75;
  color:var(--ink-dim); overflow-x:auto; margin:1.6em 0}
.pipe b{color:var(--ember); font-weight:600}

/* ---------- downloads ---------- */
.dl-group{margin:1.9em 0}
.dl-group > p.dl-note{color:var(--ink-dim); font-size:14.5px; margin:.2em 0 1em}
.dl{display:grid; grid-template-columns:repeat(auto-fill,minmax(310px,1fr)); gap:11px}
.card{display:flex; gap:12px; align-items:flex-start; background:var(--bg-card);
  border:1px solid var(--rule); border-radius:8px; padding:13px 15px;
  transition:border-color .13s, transform .13s}
.card:hover{border-color:var(--ember-soft); transform:translateY(-1px); text-decoration:none}
.card .ic{flex:none; width:30px; height:30px; border-radius:6px; display:grid; place-items:center;
  background:rgba(226,112,58,.12); color:var(--ember); font-family:var(--mono);
  font-size:9.5px; font-weight:700; letter-spacing:.02em}
.card .tx{min-width:0}
.card .nm{font-family:var(--mono); font-size:12.6px; color:#f0c9a8; word-break:break-all; line-height:1.4}
.card .ds{font-size:12.6px; color:var(--ink-faint); margin-top:3px; line-height:1.45}

/* ---------- misc ---------- */
.tag{display:inline-block; font-family:var(--mono); font-size:10px; letter-spacing:.1em;
  text-transform:uppercase; padding:3px 8px; border-radius:20px; vertical-align:middle;
  margin-left:8px; border:1px solid}
.tag.good{color:var(--ok); border-color:rgba(127,168,107,.4); background:rgba(127,168,107,.09)}
.tag.check{color:var(--ember); border-color:rgba(226,112,58,.4); background:rgba(226,112,58,.09)}

.foot{margin-top:70px; padding-top:22px; border-top:1px solid var(--rule);
  color:var(--ink-faint); font-size:13.5px}

.top{position:fixed; right:22px; bottom:22px; width:40px; height:40px; border-radius:50%;
  background:var(--bg-card); border:1px solid var(--rule); color:var(--ink-dim);
  display:grid; place-items:center; cursor:pointer; opacity:0; pointer-events:none;
  transition:opacity .2s; font-size:17px}
.top.on{opacity:1; pointer-events:auto}
.top:hover{border-color:var(--ember); color:var(--ember)}

@media(max-width:960px){
  .shell{grid-template-columns:1fr}
  .side{position:static; height:auto; border-right:none; border-bottom:1px solid var(--rule); padding:22px}
  .side nav{column-count:2; column-gap:16px}
  .main{padding:30px 22px 80px}
  .masthead h1{font-size:1.75rem}
}
"""

JS = """
const heads=[...document.querySelectorAll('.main h2[id],.main h3[id]')];
const links=new Map([...document.querySelectorAll('nav a')].map(a=>[a.getAttribute('href').slice(1),a]));
const obs=new IntersectionObserver(es=>{
  es.forEach(e=>{
    if(!e.isIntersecting)return;
    links.forEach(a=>a.classList.remove('active'));
    const a=links.get(e.target.id); if(a)a.classList.add('active');
  });
},{rootMargin:'-10% 0px -80% 0px'});
heads.forEach(h=>obs.observe(h));

const btn=document.querySelector('.top');
addEventListener('scroll',()=>btn.classList.toggle('on',scrollY>700));
btn.onclick=()=>scrollTo({top:0,behavior:'smooth'});
"""


def slug(text):
    s = re.sub(r"<[^>]+>", "", text)
    s = re.sub(r"[^\w\s-]", "", s).strip().lower()
    return re.sub(r"[\s_]+", "-", s)


def ext_badge(path):
    e = path.rsplit(".", 1)[-1].lower()
    return {"py": "PY", "json": "JSON", "md": "MD"}.get(e, e.upper()[:4])


def build_downloads():
    out = ['<h2 id="downloads">Downloads</h2>']
    out.append('<p>Everything below is a direct download. Right-click &rarr; Save if your '
               'browser tries to render it.</p>')
    for title, note, files in DOWNLOADS:
        tag = ""
        if "originals" in title.lower():
            tag = '<span class="tag good">known good</span>'
        elif "clean" in title.lower():
            tag = '<span class="tag check">verify first</span>'
        out.append(f'<div class="dl-group"><h3>{title}{tag}</h3>')
        out.append(f'<p class="dl-note">{note}</p><div class="dl">')
        for rel, desc in files:
            exists = os.path.exists(os.path.join(HERE, rel))
            name = rel.split("/")[-1]
            size = ""
            if exists:
                kb = os.path.getsize(os.path.join(HERE, rel)) / 1024
                size = f" &middot; {kb:,.0f} KB"
            href = html.escape(rel.replace(" ", "%20"))
            out.append(
                f'<a class="card" href="{href}" download>'
                f'<span class="ic">{ext_badge(rel)}</span>'
                f'<span class="tx"><span class="nm">{html.escape(name)}</span>'
                f'<span class="ds">{desc}{size}</span></span></a>'
            )
        out.append("</div></div>")
    return "\n".join(out)


def main():
    with open(SRC, encoding="utf-8") as f:
        text = f.read()

    # Split off the H1 + standfirst for the masthead.
    lines = text.split("\n")
    title = lines[0].lstrip("# ").strip()
    body_start = 1
    stand = []
    for i, ln in enumerate(lines[1:], 1):
        if ln.strip() == "---":
            body_start = i
            break
        # The repo line is rendered as its own masthead link, not standfirst prose.
        if ln.strip().startswith("**Repo:**"):
            continue
        if ln.strip():
            stand.append(ln.strip())
    standfirst = " ".join(stand)
    body_md = "\n".join(lines[body_start:])

    md = markdown.Markdown(extensions=["tables", "fenced_code", "attr_list", "sane_lists"])
    body = md.convert(body_md)

    # Style the ASCII pipeline block.
    body = re.sub(
        r'<pre><code>(hero image.*?Blender.*?)</code></pre>',
        lambda m: '<div class="pipe">' + re.sub(
            r'←\s*(.+)', r'<b>&larr; \1</b>', m.group(1)) + '</div>',
        body, flags=re.S)

    # Heading ids + TOC.
    toc = []
    def add_id(m):
        lvl, inner = m.group(1), m.group(2)
        sid = slug(inner)
        if lvl in ("2", "3"):
            toc.append((lvl, sid, re.sub(r"<[^>]+>", "", inner)))
        return f'<h{lvl} id="{sid}">{inner}</h{lvl}>'
    body = re.sub(r"<h([23])>(.*?)</h\1>", add_id, body, flags=re.S)

    body += "\n" + build_downloads()
    toc.append(("2", "downloads", "Downloads"))

    nav = "\n".join(
        f'<a class="{"h3" if l=="3" else ""}" href="#{i}">{html.escape(t)}</a>'
        for l, i, t in toc
    )

    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(standfirst[:180])}">
<style>{CSS}</style>
</head>
<body>
<div class="shell">
  <aside class="side">
    <div class="brandmark">One image &rarr; 3D</div>
    <div class="brandsub">ComfyUI &middot; Wan 2.2 &middot; TRELLIS.2</div>
    <a class="repo" href="{REPO_URL}">
      <svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>
      <span>View on GitHub</span>
    </a>
    <nav>{nav}</nav>
  </aside>
  <main class="main">
    <header class="masthead">
      <h1>{html.escape(title)}</h1>
      <p class="standfirst">{html.escape(standfirst)}</p>
      <a class="repo" href="{REPO_URL}">
        <svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>
        <span>github.com/cuzelac/howto-img-to-model-trellis2</span>
      </a>
    </header>
    {body}
    <div class="foot">
      Method developed for the donkey headdress in Pocket Opera&rsquo;s
      <em>A Midsummer Night&rsquo;s Dream</em>, 2026.
    </div>
  </main>
</div>
<div class="top">&uarr;</div>
<script>{JS}</script>
</body>
</html>
"""
    with open(DST, "w", encoding="utf-8") as f:
        f.write(page)

    # GitHub Pages: without this, Jekyll renders README.md instead of index.html.
    open(os.path.join(HERE, ".nojekyll"), "w").close()

    print(f"wrote {DST}  ({len(page)/1024:.0f} KB)")
    print(f"      {len(toc)} nav entries, {sum(len(f) for _,_,f in DOWNLOADS)} downloads")
    print("      .nojekyll created")


if __name__ == "__main__":
    main()
