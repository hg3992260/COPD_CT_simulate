#!/usr/bin/env python3
"""Embed five independent lobe overlays into the main HTML report."""

from __future__ import annotations

import argparse
import base64
import gzip
from pathlib import Path


LOBES = (
    {
        "key": "RUL",
        "name": "右上叶",
        "color": "#e8972b",
        "range": "9.84–42.08%",
        "values": ("14.34", "42.08", "16.60", "41.48", "9.84", "35.59"),
    },
    {
        "key": "RML",
        "name": "右中叶",
        "color": "#d8c237",
        "range": "8.08–66.21%",
        "values": ("15.08", "28.64", "18.80", "66.21", "8.08", "34.21"),
    },
    {
        "key": "RLL",
        "name": "右下叶",
        "color": "#9162b8",
        "range": "6.48–57.01%",
        "values": ("10.62", "22.38", "12.54", "57.01", "6.48", "31.52"),
    },
    {
        "key": "LUL",
        "name": "左上叶",
        "color": "#377eca",
        "range": "10.06–50.34%",
        "values": ("17.15", "29.05", "19.19", "50.34", "10.06", "39.00"),
    },
    {
        "key": "LLL",
        "name": "左下叶",
        "color": "#30a68f",
        "range": "7.19–49.85%",
        "values": ("12.67", "19.06", "15.40", "49.85", "7.19", "33.46"),
    },
)

AIRWAY_CASES = (
    {"id": "CASE_01", "lumen": "60.27", "wall": "89.54", "components": 304},
    {"id": "CASE_02", "lumen": "89.12", "wall": "111.78", "components": 183},
    {"id": "CASE_03", "lumen": "75.49", "wall": "107.99", "components": 168},
    {"id": "CASE_04", "lumen": "64.79", "wall": "79.34", "components": 164},
    {"id": "CASE_05", "lumen": "72.65", "wall": "93.85", "components": 170},
    {"id": "CASE_06", "lumen": "33.46", "wall": "42.36", "components": 112},
)

PI10_CASES = (
    {"case": "CASE_01", "branches": 156, "sections": 252, "fit": 67, "pi10": 3.9627, "r2": 0.4546, "all": 4.0011},
    {"case": "CASE_02", "branches": 327, "sections": 491, "fit": 171, "pi10": 3.7914, "r2": 0.5230, "all": 3.8836},
    {"case": "CASE_03", "branches": 353, "sections": 528, "fit": 212, "pi10": 3.7951, "r2": 0.3540, "all": 3.8110},
    {"case": "CASE_04", "branches": 140, "sections": 203, "fit": 70, "pi10": 3.7556, "r2": 0.2982, "all": 3.8905},
    {"case": "CASE_05", "branches": 244, "sections": 366, "fit": 122, "pi10": 3.8181, "r2": 0.5937, "all": 3.9909},
    {"case": "CASE_06", "branches": 74, "sections": 117, "fit": 28, "pi10": 3.8796, "r2": 0.4069, "all": 3.9951},
)


EXTRA_STYLE = """
<style id="five-lobe-mask-styles">
.mask-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-bottom: 12px;
}
.mask-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-height: 34px;
  padding: 6px 11px;
  border: 1px solid var(--border, #d8dee5);
  border-radius: 999px;
  background: var(--card, #fff);
  color: var(--foreground, #243342);
  font: inherit;
  font-size: 11px;
  font-weight: 750;
  cursor: pointer;
}
.mask-tab:hover {
  border-color: var(--accent, #1674b6);
  background: var(--accent, #1674b6);
  color: var(--accent-foreground, #fff);
}
.mask-tab[aria-selected="true"] {
  border-color: var(--primary, #0a69aa);
  background: var(--primary, #0a69aa);
  color: var(--primary-foreground, #fff);
}
.mask-tab-swatch {
  width: 8px;
  height: 8px;
  border-radius: 3px;
}
.mask-pane { display: none; }
.mask-pane.active { display: block; }
.mask-pane-meta {
  display: grid;
  grid-template-columns: 1.2fr 1.8fr;
  gap: 14px;
  padding: 0 2px 14px;
  color: var(--muted-foreground, #5b6875);
  font-size: 11px;
}
.mask-values {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 5px;
}
.mask-value {
  padding: 6px 3px;
  border-radius: 7px;
  background: var(--secondary, #eef2f5);
  text-align: center;
}
.mask-value b {
  display: block;
  color: var(--foreground, #243342);
  font-size: 12px;
}
.mask-value span {
  display: block;
  color: var(--muted-foreground, #71808d);
  font-size: 9px;
}
@media (max-width: 720px) {
  .mask-pane-meta { grid-template-columns: 1fr; }
  .mask-values { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
</style>
"""


EXTRA_SCRIPT = """
<script id="five-lobe-mask-script">
(() => {
  const tabs = [...document.querySelectorAll(".mask-tab")];
  const panes = [...document.querySelectorAll(".mask-pane")];
  function activate(key) {
    tabs.forEach(tab => tab.setAttribute("aria-selected", String(tab.dataset.lobe === key)));
    panes.forEach(pane => pane.classList.toggle("active", pane.dataset.lobe === key));
  }
  tabs.forEach(tab => tab.addEventListener("click", () => activate(tab.dataset.lobe)));
  if (tabs.length) activate(tabs[0].dataset.lobe);
})();
</script>
"""

EXTRA_AIRWAY_STYLE = """
<style id="all-case-airway-styles">
.mask-subsection {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--border, #d8dee5);
}
.mask-subsection-head {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 18px;
  margin-bottom: 10px;
}
.mask-subsection-head h3 { margin: 0 0 2px; font-size: 18px; }
.mask-subsection-head p {
  margin: 0;
  color: var(--muted-foreground, #5b6875);
  font-size: 11px;
}
.airway-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  margin-bottom: 12px;
}
.airway-tab {
  min-height: 32px;
  padding: 5px 10px;
  border: 1px solid var(--border, #d8dee5);
  border-radius: 999px;
  background: var(--card, #fff);
  color: var(--foreground, #243342);
  font: inherit;
  font-size: 11px;
  font-weight: 750;
  cursor: pointer;
}
.airway-tab:hover {
  border-color: var(--accent, #1674b6);
  background: var(--accent, #1674b6);
  color: var(--accent-foreground, #fff);
}
.airway-tab[aria-selected="true"] {
  border-color: var(--primary, #0a69aa);
  background: var(--primary, #0a69aa);
  color: var(--primary-foreground, #fff);
}
.airway-pane { display: none; }
.airway-pane.active { display: block; }
.airway-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 7px;
  margin-top: 12px;
}
.airway-metric {
  padding: 9px;
  border-radius: 9px;
  background: var(--secondary, #edf2f5);
}
.airway-metric b {
  display: block;
  color: var(--foreground, #243342);
  font-size: 15px;
}
.airway-metric span {
  color: var(--muted-foreground, #657480);
  font-size: 10px;
}
</style>
"""

EXTRA_AIRWAY_SCRIPT = """
<script id="all-case-airway-script">
(() => {
  const tabs = [...document.querySelectorAll(".airway-tab")];
  const panes = [...document.querySelectorAll(".airway-pane")];
  function activate(key) {
    tabs.forEach(tab => tab.setAttribute("aria-selected", String(tab.dataset.caseId === key)));
    panes.forEach(pane => pane.classList.toggle("active", pane.dataset.caseId === key));
  }
  tabs.forEach(tab => tab.addEventListener("click", () => activate(tab.dataset.caseId)));
  if (tabs.length) activate(tabs[0].dataset.caseId);
})();
</script>
"""

EXTRA_BRANCH_STYLE = """
<style id="branch-metrics-styles">
.branch-head {
  display: flex;
  align-items: end;
  justify-content: space-between;
  gap: 18px;
  margin-bottom: 12px;
}
.branch-head h3 { margin: 0 0 2px; font-size: 18px; }
.branch-head p { margin: 0; color: var(--muted-foreground, #5b6875); font-size: 11px; }
.branch-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 12px;
}
.branch-stat {
  padding: 11px 12px;
  border: 1px solid var(--border, #d8dee5);
  border-radius: 10px;
  background: var(--card, #fff);
}
.branch-stat b { display: block; font-size: 20px; line-height: 1.25; color: var(--foreground, #243342); }
.branch-stat span { color: var(--muted-foreground, #647481); font-size: 10px; }
.branch-two-col {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(280px, .65fr);
  gap: 12px;
}
.branch-two-col > * { min-width: 0; }
.branch-chart-box {
  padding: 13px;
  border: 1px solid var(--border, #d8dee5);
  border-radius: 11px;
  background: var(--card, #fff);
}
.branch-chart-box h4 { margin: 0 0 4px; font-size: 14px; }
.branch-chart-box p { margin: 0 0 8px; color: var(--muted-foreground, #647481); font-size: 10px; }
.branch-chart { display: block; width: 100%; min-width: 500px; height: auto; }
.branch-chart text { fill: var(--muted-foreground, #647481); font-family: var(--font-sans, sans-serif); font-size: 10px; }
.branch-chart .axis { stroke: var(--border, #d8dee5); }
.branch-chart .case { fill: var(--foreground, #243342); font-weight: 750; }
.branch-chart .bar { fill: var(--chart-1, #1473b8); }
.branch-chart .r2 { fill: none; stroke: var(--chart-4, #d86c53); stroke-width: 2; }
.branch-chart .dot { fill: var(--chart-4, #d86c53); }
.wa-gradient {
  width: 100%;
  height: 9px;
  border-radius: 999px;
  background: linear-gradient(90deg, #2c7bb6, #19a88b, #e4d22e, #e87123, #c5221f);
}
.wa-labels {
  display: flex;
  justify-content: space-between;
  margin-top: 3px;
  color: var(--muted-foreground, #687786);
  font-size: 9px;
}
.branch-figure img { width: 100%; display: block; border-radius: 10px; }
.branch-table {
  width: 100%;
  min-width: 650px;
  border-collapse: collapse;
  margin-top: 12px;
}
.branch-table th, .branch-table td {
  padding: 7px 8px;
  border-bottom: 1px solid var(--border, #e1e6eb);
  font-size: 10px;
  text-align: left;
  white-space: nowrap;
}
.branch-table th { background: var(--secondary, #eef2f5); font-weight: 800; }
.branch-download {
  min-height: 32px;
  padding: 5px 10px;
  border: 1px solid var(--primary, #0a69a9);
  border-radius: 8px;
  background: var(--primary, #0a69a9);
  color: var(--primary-foreground, #fff);
  font: inherit;
  font-size: 10px;
  font-weight: 750;
  cursor: pointer;
}
@media (max-width: 760px) {
  .branch-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .branch-two-col { grid-template-columns: 1fr; }
  .branch-head { align-items: start; }
}
</style>
"""

EXTRA_BRANCH_SCRIPT = """
<script id="branch-metrics-script">
(() => {
  const data = [
    {c:"CASE_01",pi10:3.9627,r2:0.4546,n:156},{c:"CASE_02",pi10:3.7914,r2:0.5230,n:327},
    {c:"CASE_03",pi10:3.7951,r2:0.3540,n:353},{c:"CASE_04",pi10:3.7556,r2:0.2982,n:140},
    {c:"CASE_05",pi10:3.8181,r2:0.5937,n:244},{c:"CASE_06",pi10:3.8796,r2:0.4069,n:74}
  ];
  const ns="http://www.w3.org/2000/svg";
  const node=(n,a={})=>{const e=document.createElementNS(ns,n);Object.entries(a).forEach(([k,v])=>e.setAttribute(k,v));return e};
  const svg=document.getElementById("branchPiChart");
  if(!svg)return;
  const w=760,h=270,l=50,r=20,t=20,b=45,pw=w-l-r,ph=h-t-b,min=3.5,max=4.1;
  for(let v=3.5;v<=4.1001;v+=.1){const y=t+ph-(v-min)/(max-min)*ph;svg.appendChild(node("line",{x1:l,x2:w-r,y1:y,y2:y,class:"axis"}));const tx=node("text",{x:l-8,y:y+3,"text-anchor":"end"});tx.textContent=v.toFixed(1);svg.appendChild(tx)}
  const gw=pw/data.length,bw=27,pts=[];
  data.forEach((d,i)=>{const x=l+i*gw+gw/2-bw/2,y=t+ph-(d.pi10-min)/(max-min)*ph;svg.appendChild(node("rect",{x,y,width:bw,height:t+ph-y,rx:3,class:"bar"}));let tx=node("text",{x:x+bw/2,y:y-5,"text-anchor":"middle"});tx.textContent=d.pi10.toFixed(2);svg.appendChild(tx);tx=node("text",{x:x+bw/2,y:h-20,"text-anchor":"middle",class:"case"});tx.textContent=d.c.replace("CASE_","C");svg.appendChild(tx);pts.push([x+bw/2,t+ph-d.r2*ph])});
  svg.appendChild(node("polyline",{points:pts.map(p=>p.join(",")).join(" "),class:"r2"}));
  pts.forEach((p,i)=>{svg.appendChild(node("circle",{cx:p[0],cy:p[1],r:3.5,class:"dot"}));const tx=node("text",{x:p[0],y:p[1]-7,"text-anchor":"middle"});tx.textContent="R² "+data[i].r2.toFixed(2);svg.appendChild(tx)});
  document.getElementById("downloadBranchCsv").addEventListener("click", async()=>{
    const binary=atob(window.__BRANCH_CSV_GZIP_B64__);
    const bytes=Uint8Array.from(binary,c=>c.charCodeAt(0));
    const blob=await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).blob();
    const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="JNDX_airway_branch_metrics.csv";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  });
})();
</script>
"""


def _encode_image(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _metrics_html(values: tuple[str, ...]) -> str:
    return "".join(
        f'<div class="mask-value"><b>{value}%</b><span>CASE_{index:02d}</span></div>'
        for index, value in enumerate(values, start=1)
    )


def _pane_html(lobe: dict, image_data: str, first: bool) -> str:
    active = " active" if first else ""
    return f"""
    <article class="card figure-panel mask-pane{active}" data-lobe="{lobe["key"]}">
      <div class="figure-frame">
        <img src="data:image/jpeg;base64,{image_data}"
             alt="六个病例的{lobe["name"]}彩色掩膜叠加在真实胸部 CT 上">
      </div>
      <div class="figure-caption">
        <div>
          <strong>{lobe["name"]} {lobe["key"]} · 单叶 CT 彩色叠加</strong>
          每张小图只显示该肺叶掩膜；覆盖 CASE_01–CASE_06。
        </div>
        <div class="mask-legend">
          <span><i class="mask-dot" style="background:{lobe["color"]}"></i>{lobe["name"]}</span>
          <span>LAA−950% · {lobe["range"]}</span>
        </div>
      </div>
      <div class="mask-pane-meta">
        <div>彩色覆盖区为该叶真实分割体素；亮线为分割边界。</div>
        <div class="mask-values">{_metrics_html(lobe["values"])}</div>
      </div>
    </article>
    """


def _airway_pane_html(case: dict, image_data: str, first: bool) -> str:
    active = " active" if first else ""
    return f"""
    <article class="card figure-panel airway-pane{active}" data-case-id="{case["id"]}">
      <div class="figure-frame">
        <img src="data:image/jpeg;base64,{image_data}"
             alt="{case["id"]} 冠状位和矢状位气道管腔、管壁分割最大投影">
      </div>
      <div class="figure-caption">
        <div>
          <strong>{case["id"]} · 支气管树</strong>
          冠状位与矢状位最大投影；覆盖范围为模型识别到的可见气道树。
        </div>
        <div class="mask-legend">
          <span><i class="mask-dot lumen"></i>管腔</span>
          <span><i class="mask-dot wall"></i>管壁</span>
        </div>
      </div>
      <div class="airway-metrics">
        <div class="airway-metric"><b>{case["lumen"]} mL</b><span>管腔体积</span></div>
        <div class="airway-metric"><b>{case["wall"]} mL</b><span>管壁体积</span></div>
        <div class="airway-metric"><b>{case["components"]}</b><span>连通碎片</span></div>
      </div>
    </article>
    """


def _branch_section_html(image_dir: Path, branch_csv: Path) -> str:
    image_data = _encode_image(image_dir / "branch_wa_overview.jpg")
    gzip_data = base64.b64encode(gzip.compress(branch_csv.read_bytes(), 9)).decode("ascii")
    table_rows = "".join(
        f"<tr><td class='case-id'>{case['case']}</td><td>{case['branches']}</td>"
        f"<td>{case['sections']}</td><td>{case['fit']}</td><td>{case['pi10']:.3f} mm</td>"
        f"<td>{case['r2']:.3f}</td><td>{case['all']:.3f} mm</td></tr>"
        for case in PI10_CASES
    )
    return f"""
    <div class="mask-subsection">
      <div class="branch-head">
        <div>
          <h3>逐支气管 LA / WA% / Pi10 原型测试</h3>
          <p>中心线骨架 + 正交横断面；全部 6 例共 1,294 个可测分支、1,957 个有效横断面。</p>
        </div>
        <button class="branch-download" id="downloadBranchCsv">下载 1,294 行分支 CSV</button>
      </div>
      <div class="branch-grid">
        <div class="branch-stat"><b>1,294</b><span>可测分支</span></div>
        <div class="branch-stat"><b>1,957</b><span>有效横断面</span></div>
        <div class="branch-stat"><b>3.76–3.96 mm</b><span>Pi10 范围</span></div>
        <div class="branch-stat"><b>95</b><span>高置信分支（≥4 mm）</span></div>
      </div>
      <div class="branch-two-col">
        <div class="branch-chart-box">
          <h4>Pi10 与拟合质量</h4>
          <p>柱形为 Pi10（内部周长 6–20 mm 拟合），橙线为 R²。</p>
          <div class="chart-scroll"><svg id="branchPiChart" class="branch-chart" viewBox="0 0 760 270" role="img" aria-label="逐支气管 Pi10 与 R²"></svg></div>
        </div>
        <div class="branch-chart-box">
          <h4>分支 WA% 着色</h4>
          <p>绿色至红色表示区域 WA% 逐级升高。</p>
          <div class="branch-figure"><img src="data:image/jpeg;base64,{image_data}" alt="六例支气管中心线按 WA% 着色"></div>
          <div class="wa-gradient"></div><div class="wa-labels"><span>20%</span><span>50%</span><span>80%</span></div>
        </div>
      </div>
      <div class="table-wrap">
        <table class="branch-table">
          <thead><tr><th>病例</th><th>可测分支</th><th>横断面</th><th>拟合分支</th><th>Pi10</th><th>R²</th><th>全可见 Pi10</th></tr></thead>
          <tbody>{table_rows}</tbody>
        </table>
      </div>
      <div class="callout" style="margin-top:10px">
        <div class="callout-icon">!</div>
        <div>小管径分支的 WA% 明显升高，主要反映 CT 分辨率与部分容积效应。B 编号为自动拓扑编号，不等同于标准支气管解剖命名。</div>
      </div>
    </div>
    <script id="branch-csv-data">window.__BRANCH_CSV_GZIP_B64__="{gzip_data}";</script>
    """


def build_section(image_dir: Path, branch_csv: Path) -> str:
    web_dir = image_dir / "web"
    buttons = "".join(
        f"""
        <button class="mask-tab" role="tab" data-lobe="{lobe["key"]}"
                aria-selected="{str(index == 0).lower()}">
          <i class="mask-tab-swatch" style="background:{lobe["color"]}"></i>
          {lobe["name"]} {lobe["key"]}
        </button>
        """
        for index, lobe in enumerate(LOBES)
    )
    panes = "".join(
        _pane_html(
            lobe,
            _encode_image(web_dir / f"lobe_{lobe['key']}.jpg"),
            index == 0,
        )
        for index, lobe in enumerate(LOBES)
    )
    airway_buttons = "".join(
        f"""
        <button class="airway-tab" role="tab" data-case-id="{case["id"]}"
                aria-selected="{str(index == 0).lower()}">{case["id"]}</button>
        """
        for index, case in enumerate(AIRWAY_CASES)
    )
    airway_panes = "".join(
        _airway_pane_html(
            case,
            _encode_image(web_dir / f"airway_{case['id']}.jpg"),
            index == 0,
        )
        for index, case in enumerate(AIRWAY_CASES)
    )
    return f"""
  <section class="section" aria-labelledby="masks-title">
    <div class="section-head">
      <div>
        <h2 id="masks-title">真实分割掩膜图像</h2>
        <p>五个肺叶分别展示；每张图只叠加一个肺叶的真实彩色掩膜，覆盖当前全部 6 例 CT。</p>
      </div>
      <span class="status done">真实数据</span>
    </div>
    <div class="mask-tabs" role="tablist" aria-label="选择肺叶掩膜">
      {buttons}
    </div>
    <div class="figure-stack">
      {panes}
    </div>
    <div class="mask-subsection">
      <div class="mask-subsection-head">
        <div>
          <h3>支气管树 · 全部病例</h3>
          <p>6 例均显示冠状位与矢状位气道最大投影；青色为管腔，橙色为管壁。</p>
        </div>
        <span class="status done">6 / 6 完成</span>
      </div>
      <div class="airway-tabs" role="tablist" aria-label="选择病例支气管树">
        {airway_buttons}
      </div>
      <div class="figure-stack">
        {airway_panes}
      </div>
      {_branch_section_html(image_dir, branch_csv)}
    </div>
    <div class="callout" style="margin-top:12px">
      <div class="callout-icon">i</div>
      <div>
        <strong>五肺叶彩色掩膜与 6 例支气管树均已集成。</strong>
        彩色层与 LAA−950 使用同一套肺叶掩膜；气道投影来自每一例的管腔和管壁掩膜。
        图片仅保留匿名病例号，不含姓名、PatientID 或 DICOM 文字。
      </div>
    </div>
  </section>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report_html", type=Path)
    parser.add_argument("image_dir", type=Path)
    parser.add_argument("branch_csv", type=Path)
    args = parser.parse_args()

    html = args.report_html.read_text(encoding="utf-8")
    start_marker = '<section class="section" aria-labelledby="masks-title">'
    end_marker = '<section class="section" aria-labelledby="range-title">'
    start = html.index(start_marker)
    end = html.index(end_marker, start)
    html = html[:start] + build_section(args.image_dir, args.branch_csv) + "\n" + html[end:]

    if 'id="five-lobe-mask-styles"' not in html:
        html = html.replace("</head>", EXTRA_STYLE + "\n</head>", 1)
    if 'id="five-lobe-mask-script"' not in html:
        html = html.replace("</body>", EXTRA_SCRIPT + "\n</body>", 1)
    if 'id="all-case-airway-styles"' not in html:
        html = html.replace("</head>", EXTRA_AIRWAY_STYLE + "\n</head>", 1)
    if 'id="all-case-airway-script"' not in html:
        html = html.replace("</body>", EXTRA_AIRWAY_SCRIPT + "\n</body>", 1)
    if 'id="branch-metrics-styles"' not in html:
        html = html.replace("</head>", EXTRA_BRANCH_STYLE + "\n</head>", 1)
    if 'id="branch-metrics-script"' not in html:
        html = html.replace("</body>", EXTRA_BRANCH_SCRIPT + "\n</body>", 1)

    args.report_html.write_text(html, encoding="utf-8", newline="\n")
    print(f"Wrote {args.report_html} ({args.report_html.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
