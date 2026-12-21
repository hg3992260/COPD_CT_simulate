#!/usr/bin/env python3
"""Create an all-assets, print-optimized HTML report for PDF export."""

from __future__ import annotations

import argparse
import base64
import re
from pathlib import Path


LOBE_ALTS = {
    "右上叶": "RUL",
    "右中叶": "RML",
    "右下叶": "RLL",
    "左上叶": "LUL",
    "左下叶": "LLL",
}

PRINT_STYLE = """
<style id="all-assets-print-layout">
@page {
  size: A4;
  margin: 11mm 12mm 14mm;
}
.actions, .mask-tabs, .airway-tabs, .branch-download { display: none !important; }
.mask-pane, .airway-pane { display: block !important; }
.mask-pane, .airway-pane {
  margin: 0 0 16px !important;
  break-before: page;
  break-inside: avoid;
  page-break-before: always;
  page-break-inside: avoid;
}
.mask-pane:first-of-type { break-before: auto; page-break-before: auto; }
.airway-pane:first-of-type { break-before: page; page-break-before: always; }
.figure-frame img {
  width: 100%;
  max-height: 158mm;
  object-fit: contain;
}
.figure-panel { padding: 12px !important; }
.figure-caption { margin-top: 8px !important; }
.hero { break-after: page; page-break-after: always; }
section[aria-labelledby="masks-title"] { break-before: page; page-break-before: always; }
.section { margin-top: 18px; }
.report { max-width: none; padding: 0; }
.toc {
  margin: 18px 0 0;
  padding: 14px 17px;
  border: 1px solid var(--border, #d8dee5);
  border-radius: 12px;
  background: var(--secondary, #f2f5f7);
  color: var(--foreground, #243342);
  font-size: 12px;
}
.toc strong { display: block; margin-bottom: 6px; font-size: 14px; }
.toc ol { margin: 0; padding-left: 19px; columns: 2; column-gap: 28px; }
.toc li { margin: 2px 0; }
@media screen {
  body { background: #eef2f5; }
  .report { max-width: 980px; }
}
@media print {
  html, body { background: #fff !important; }
  .report { max-width: none; padding: 0 !important; }
  .hero, .card, .table-wrap, .summary { box-shadow: none !important; }
  footer { display: none !important; }
  .callout { break-inside: avoid; }
  .note-list { grid-template-columns: 1fr 1fr; }
  .table-wrap { overflow: visible !important; }
  table { min-width: 0 !important; }
}
</style>
"""

TOC = """
<nav class="toc" aria-label="汇编目录">
  <strong>全套素材目录</strong>
  <ol>
    <li>队列概览与 LAA−950 对比</li>
    <li>全肺、左右肺及五肺叶统计</li>
    <li>五肺叶 CT 彩色掩膜（逐叶展开）</li>
    <li>支气管树管腔与管壁（6 例逐例展开）</li>
    <li>逐支气管 LA、WA% 与 Pi10 测试</li>
    <li>自定义层段分析</li>
    <li>指标能力、方法与边界</li>
  </ol>
</nav>
"""


def _embed_image(image_path: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(image_path.read_bytes()).decode("ascii")


def _replace_image(tag: str, image_path: Path) -> str:
    src = _embed_image(image_path)
    return re.sub(r'src="[^"]*"', f'src="{src}"', tag, count=1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_html", type=Path)
    parser.add_argument("image_dir", type=Path)
    parser.add_argument("output_html", type=Path)
    args = parser.parse_args()

    html = args.source_html.read_text(encoding="utf-8")
    html = html.replace(
        "<title>JNDX 测试数据 · 肺部 CT 量化分析报告</title>",
        "<title>JNDX 肺部 CT 量化全套素材汇编</title>",
    )
    html = html.replace("肺部 CT 量化<br>可行性汇总", "肺部 CT 量化<br>全套素材汇编")
    html = html.replace("</head>", PRINT_STYLE + "\n</head>", 1)
    html = html.replace("</header>", "</header>\n" + TOC, 1)

    def replace_tag(match: re.Match[str]) -> str:
        tag = match.group(0)
        alt_match = re.search(r'alt="([^"]*)"', tag)
        if not alt_match:
            return tag
        alt = alt_match.group(1)
        for label, key in LOBE_ALTS.items():
            if label in alt:
                return _replace_image(tag, args.image_dir / f"lobe_{key}.jpg")
        airway_match = re.search(r"(CASE_\d{2}).*气道", alt)
        if airway_match:
            return _replace_image(tag, args.image_dir / f"airway_{airway_match.group(1)}.jpg")
        return tag

    html = re.sub(r"<img\b[^>]*>", replace_tag, html)
    args.output_html.write_text(html, encoding="utf-8", newline="\n")
    print(f"Wrote {args.output_html} ({args.output_html.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
