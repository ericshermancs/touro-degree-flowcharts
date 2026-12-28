"""Generate Queens College-style SVG and vector PDF flowcharts for LCM programs."""

from __future__ import annotations

import argparse
from pathlib import Path

from pypdf import PdfWriter

from lcm_flowcharts.graph import build_program_graph
from lcm_flowcharts.render_svg import render_svg, write_svg
from lcm_flowcharts.schema import load_all_programs, load_courses

COURSES_PATH = Path("data/courses.yaml")
PROGRAMS_DIR = Path("data/programs")
OUT_SVG_DIR = Path("output/svg")
OUT_PDF_DIR = Path("output/pdf")
BOOKLET_PATH = OUT_PDF_DIR / "lcm_all_flowcharts.pdf"


def svg_to_html(svg_content: str, title: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{title}</title>
<style>
  @page {{ size: letter portrait; margin: 0; }}
  html, body {{
    margin: 0;
    padding: 0;
    width: 8.5in;
    height: 11in;
    background: #fff;
  }}
  svg {{
    display: block;
    width: 8.5in;
    height: 11in;
  }}
</style>
</head>
<body>
{svg_content}
</body>
</html>"""


def export_pdfs_playwright(items: list[tuple[str, str, Path]]) -> None:
    """Render each (title, svg_content, out_pdf_path) to a single-page Letter vector PDF."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 816, "height": 1056})
        for title, svg_content, pdf_path in items:
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            page.set_content(svg_to_html(svg_content, title), wait_until="load")
            page.pdf(
                path=str(pdf_path),
                format="Letter",
                print_background=True,
                margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
            )
            print(f"PDF -> {pdf_path}")
        browser.close()


def merge_booklet(pdf_paths: list[Path], out_path: Path) -> None:
    writer = PdfWriter()
    for p in pdf_paths:
        if p.exists():
            writer.append(str(p))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        writer.write(f)
    print(f"Booklet ({len(pdf_paths)} programs) -> {out_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate LCM degree flowcharts (SVG/PDF).")
    parser.add_argument("--program", help="Generate only the specified program id (e.g. cs-bs)")
    parser.add_argument("--all", action="store_true", help="Generate all programs (default)")
    parser.add_argument("--format", default="svg,pdf", help="Comma-separated formats: svg,pdf")
    parser.add_argument("--booklet", action="store_true", help="Merge all PDFs into one booklet")
    args = parser.parse_args()

    formats = {f.strip().lower() for f in args.format.split(",") if f.strip()}
    courses = load_courses(COURSES_PATH)
    programs = load_all_programs(PROGRAMS_DIR)

    if args.program:
        programs = [p for p in programs if p.id == args.program]
        if not programs:
            print(f"Program '{args.program}' not found in {PROGRAMS_DIR}")
            return 1

    pdf_jobs: list[tuple[str, str, Path]] = []
    pdf_paths: list[Path] = []

    for prog in programs:
        pg = build_program_graph(prog, courses)
        svg = render_svg(pg, courses)
        if "svg" in formats:
            svg_path = OUT_SVG_DIR / f"{prog.id}.svg"
            write_svg(svg, svg_path)
            print(f"SVG -> {svg_path}")
        if "pdf" in formats:
            pdf_path = OUT_PDF_DIR / f"{prog.id}.pdf"
            pdf_jobs.append((prog.title, svg, pdf_path))
            pdf_paths.append(pdf_path)

    if pdf_jobs:
        export_pdfs_playwright(pdf_jobs)

    if args.booklet and pdf_paths:
        merge_booklet(pdf_paths, BOOKLET_PATH)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
