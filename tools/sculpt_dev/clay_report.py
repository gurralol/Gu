# SPDX-License-Identifier: GPL-2.0-or-later
"""Write a local, dependency-free viewer for the Gu clay benchmark."""

import json

import numpy as np


def write_report(folder, baseline):
    # Keep only the viewer's inputs. Embed them so opening a local file needs no fetch.
    fields = ("brush", "case", "surface", "image", "profile", "metrics", "milliseconds")
    data = {key: baseline[key] for key in ("build", "n", "radius", "spacing", "repeats")}
    data["runs"] = []
    mid = data["n"] // 2
    bases = {}
    for row in baseline["runs"]:
        run = {key: row[key] for key in fields}
        surface = run["surface"]
        if surface not in bases:
            path = folder / "fixtures" / f"{surface}.obj"
            vertices = np.loadtxt(path, max_rows=data["n"] ** 2, usecols=(1, 2, 3), dtype=np.float32)
            bases[surface] = vertices.reshape(data["n"], data["n"], 3)[mid]
        with np.load(folder / row["geometry"]) as file:
            run["along"] = (file["result"][mid, :, 2] - bases[surface][:, 2]).tolist()
        if surface == 'uneven':
            run["x"] = bases[surface][:, 0].tolist()
        data["runs"].append(run)
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    (folder / "index.html").write_text(_PAGE.replace("__DATA__", payload), encoding="utf-8")


_PAGE = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Gu · Clay stroke comparison</title>
<style>
*{box-sizing:border-box}
:root{color-scheme:dark;--a:#f2b080;--b:#68daca;--muted:#aab7bf;--line:#364047}
body{margin:auto;max-width:1180px;padding:3vw;background:#13171b;color:#f5f5f3;
     font:15px/1.5 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header,.row{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
h1,h2,p{margin:0}h1{font-size:clamp(28px,4vw,44px);line-height:1.2;letter-spacing:-.04em}
h2{font-size:19px;letter-spacing:-.02em}p{color:var(--muted);margin:6px 0}
a{color:var(--b)}small{font-size:13px;color:var(--muted)}
nav{display:flex;margin:24px 0 16px;align-items:center;gap:8px;flex-wrap:wrap}
button,select{font:inherit;background:#242c32;color:inherit;padding:7px 10px;
              border-radius:6px;border:1px solid #49545d;cursor:pointer}
button:hover,select:hover{border-color:currentColor}nav small{margin-left:auto}
.grid{display:grid;grid-template-columns:1fr 1fr 2fr;gap:16px}
article{min-width:0;background:#1d2329;border:1px solid var(--line);border-radius:12px;padding:16px}
img{display:block;width:100%;margin-top:12px;border-radius:6px}
article select{width:100%}.a,td:nth-child(2),th:nth-child(2){color:var(--a)}
.b,td:nth-child(3),th:nth-child(3){color:var(--b)}
svg{display:block;width:100%;margin-top:12px;overflow:visible}
#plot{display:flex;flex-direction:column;justify-content:space-between}
.tables{grid-template-columns:1fr 1fr;margin:16px 0}
table{width:100%;border-collapse:collapse;font-size:14px;margin:10px 0}
th,td{text-align:right;border-bottom:1px solid var(--line);padding:6px 0 6px 8px}
th:first-child,td:first-child{padding-left:0;text-align:left;width:39%}
td:first-child{color:#d8dfe3}th{font-weight:550;vertical-align:bottom}
@media(max-width:940px){.grid{grid-template-columns:1fr 1fr}#plot{grid-column:span 2}
  .tables{grid-template-columns:1fr}img,svg{max-width:460px;margin:12px auto 0}}
@media(max-width:520px){.grid{gap:8px}article{padding:10px}select,table,nav{font-size:13px}
  select{padding:6px 2px}nav small{margin-left:0}td,th{padding-left:3px}}
</style>
<header><h1>Clay stroke comparison</h1><div><a href="capture-kit.zip">Capture kit</a> ·
  <a href="geometry.csv">CSV</a> · <a href="baseline.json">Baseline JSON</a></div></header>
<p id="info"></p>
<small>Simulated strokes in Gu. ZBrush and Nomad Sculpt reference measurements are pending.</small>
<nav aria-label="Stroke selection">
  <button id="prev" aria-label="Previous case">←</button>
  <select id="gesture" aria-label="Test case"></select>
  <button id="next" aria-label="Next case">→</button>
  <small id="surface"></small>
</nav>
<main class="grid">
  <article class="a"><select id="left" aria-label="First brush"></select><img id="first"></article>
  <article class="b"><select id="right" aria-label="Second brush"></select><img id="second"></article>
  <article id="plot">
    <div class="row"><h2>Height profile</h2><select id="axis" aria-label="Profile direction" style="width:auto">
      <option value="profile">Across · X = 0</option><option value="along">Along · Y = 0</option></select></div>
    <small>Signed Z displacement in object units</small>
    <svg viewBox="0 0 472 200" role="img" aria-label="Displacement profiles"></svg>
    <div class="row"><span class="a">━ <span data-brush="0"></span></span>
      <span class="b">┄ <span data-brush="1"></span></span></div>
  </article>
</main>
<div class="grid tables">
  <article><h2>Selected stroke</h2>
    <table><thead><tr><th>Measurement</th><th data-brush="0"></th><th data-brush="1"></th></tr></thead>
      <tbody id="metrics"></tbody></table>
    <small>Widths sum the spans above each fraction of the largest absolute displacement at X = 0.
    Volume integrates signed height over the starting XY grid.
    Replay timing excludes viewport redraw and device input.</small>
  </article>
  <article><h2>Pressure and buildup</h2>
    <p>Center height relative to one full-pressure pass on the flat surface.</p>
    <table><thead><tr><th>Flat test</th><th data-brush="0"></th><th data-brush="1"></th></tr></thead>
      <tbody id="response"></tbody></table>
    <p id="widths"></p>
    <small>The return pass and scrub keep the pen down. Separate passes lift the pen between strokes.</small>
  </article>
</div>
<script>
const data = __DATA__;
const get = id => document.getElementById(id);
const names = [...new Set(data.runs.map(r => r.brush))];
const cases = [...new Set(data.runs.map(r => r.case))];
const gesture = get('gesture');
const brushes = [get('left'),get('right')];
const labels = {single:'Single pass', light:'25% pressure', medium:'50% pressure',
  ramp_up:'Rising pressure', ramp_down:'Falling pressure', swell:'Light → heavy → light',
  s_curve:'S-curve', reverse:'Return pass', scrub:'Three-pass scrub', repeat:'Three separate passes',
  cross:'Perpendicular crossing', relief:'Ridge and valley', thin:'Two nearby sheets'};
const label = key => labels[key] || key[0].toUpperCase()+key.slice(1).replaceAll('_',' ');
get('info').textContent = 'Gu '+data.build+'   ·   '+data.n+' × '+data.n+' grid   ·   Radius '+data.radius+
  '   ·   '+names.length+' presets   ·   '+cases.length+' cases   ·   '+data.spacing+'% spacing   ·   '+
  data.repeats+' trial'+(data.repeats===1?'':'s')+' per case';
for (const key of cases) gesture.add(new Option(label(key),key));
if (cases.includes('single')) gesture.value = 'single';
brushes.forEach((select,i) => {
  for (const name of names) select.add(new Option(name,name));
  const preferred = ['Gu Clay','Gu Clay Buildup'][i];
  select.value = names.includes(preferred) ? preferred : names[i % names.length];
});
function plot(runs) {
  const field = get('axis').value;
  const along = field === 'along';
  const values = runs.flatMap(r => r[field]);
  const extent = along && runs[0].x ? Math.max(...runs[0].x) : 2;
  const low = Math.min(0,...values), high = Math.max(0,...values);
  const span = high-low || .001;
  const x = t => 62+t*398, y = z => 154-(z-low)*140/span;
  const parts = [];
  function tick(a,b,c,d,tx,ty,caption,anchor) {
    parts.push(`<path d="M${a} ${b}L${c} ${d}" stroke="#414c55"/>
      <text x="${tx}" y="${ty}" font-size="12" fill="#b9c6cf" text-anchor="${anchor}">${caption}</text>`);
  }
  for (let i=0;i<=4;i++) {
    const z = low+span*i/4, t = i/4;
    tick(x(0),y(z),x(1),y(z),54,y(z)+4,z.toFixed(4),'end');
    tick(x(t),14,x(t),154,x(t),173,Number(((2*t-1)*extent).toFixed(2)),'middle');
  }
  parts.push(`<text x="260" y="196" text-anchor="middle" fill="#b9c6cf" font-size="12">${along?'X':'Y'} position</text>
    <path d="M62 ${y(0)}H460" stroke="#85929b"/>`);
  runs.forEach((r,i) => {
    const points = r[field].map((v,j) => x(along && r.x ? (r.x[j]/extent+1)/2 : j/(r[field].length-1))+','+y(v)).join(' ');
    parts.push(`<polyline fill="none" stroke="var(--${i?'b':'a'})" stroke-width="2.5"
      stroke-dasharray="${i?'6 4':'none'}" points="${points}"/>`);
  });
  document.querySelector('svg').innerHTML = parts.join('');
}
function row(table,items) {
  const tr = table.insertRow();
  for (const value of items) tr.insertCell().textContent = value;
}
function render() {
  const find = (brush,key) => data.runs.find(r => r.brush === brush && r.case === key);
  const runs = brushes.map(b => find(b.value,gesture.value));
  get('surface').textContent = 'Surface · '+runs[0].surface;
  runs.forEach((r,i) => {
    const img = get(i ? 'second' : 'first');
    img.src = r.image;
    img.alt = r.brush+' · '+label(r.case);
    document.querySelectorAll('[data-brush="'+i+'"]').forEach(el => el.textContent = r.brush);
  });
  plot(runs);
  const metrics = get('metrics'), response = get('response');
  metrics.replaceChildren(); response.replaceChildren();
  const fields = {center:'Center height',peak:'Peak',trough:'Trough',width_half:'Width at 50%',
    width_75:'Width at 75%',shoulder_slope:'Shoulder slope',volume:'Volume (units³)',
    roughness:'Roughness'};
  if (runs[0].surface === 'relief') Object.assign(fields,{ridge:'Ridge',valley:'Valley'});
  if (runs[0].surface === 'thin') fields.back_max='Max rear movement';
  for (const [k,v] of Object.entries(fields))
    row(metrics,[v,...runs.map(r => r.metrics[k].toFixed(k==='roughness'?6:4))]);
  row(metrics,['Replay (ms)',...runs.map(r => r.milliseconds.toFixed(2))]);
  for (const key of ['light','medium','single','reverse','scrub','repeat']) {
    if (!cases.includes(key) || !cases.includes('single')) continue;
    row(response,[key==='single'?'100% pressure':label(key),...runs.map(r => {
      const base = find(r.brush,'single').metrics.center;
      return base ? (find(r.brush,key).metrics.center/base).toFixed(2)+'×' : '—';
    })]);
  }
  if (cases.includes('single') && cases.includes('light')) {
    const widths = runs.map(r => [find(r.brush,'light'),find(r.brush,'single')].map(t => t.metrics.width_half));
    if (widths.every(([light,full]) => full > 0)) {
      const ratios = widths.map(([light,full]) => Math.round(100*light/full)+'%');
      get('widths').textContent = 'At 25% pressure, the brushes retain '+ratios.join(' and ')+
        ' of their full-pressure width at half height.';
    } else get('widths').textContent = '';
  }
}
function step(n) {
  gesture.selectedIndex = (gesture.selectedIndex + n + cases.length) % cases.length;
  render();
}
get('prev').onclick = () => step(-1);
get('next').onclick = () => step(1);
for (const control of [...brushes,gesture,get('axis')]) control.onchange = render;
render();
</script>
</html>
"""
