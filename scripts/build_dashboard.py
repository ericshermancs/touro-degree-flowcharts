"""Build static data bundle and copy generated SVG/PDF assets for the interactive dashboard."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from lcm_flowcharts.graph import build_elective_graph, build_program_graph
from lcm_flowcharts.render_svg import render_svg
from lcm_flowcharts.schema import ChoiceNode, extract_prereq_codes, load_all_programs, load_courses

COURSES_PATH = Path("data/courses.yaml")
PROGRAMS_DIR = Path("data/programs")
OUT_SVG_DIR = Path("output/svg")
OUT_PDF_DIR = Path("output/pdf")
DASHBOARD_DIR = Path("dashboard")


def _course_to_dict(c) -> dict:
    prereq_codes: list[str] = []
    for expr in c.prereqs:
        prereq_codes.extend(sorted(extract_prereq_codes(expr)))
    coreq_codes: list[str] = []
    for expr in c.coreqs:
        coreq_codes.extend(sorted(extract_prereq_codes(expr)))
    return {
        "code": c.code,
        "title": c.title,
        "short_title": c.short_title or c.title,
        "credits": c.credits,
        "department": c.department,
        "offering": c.offering,
        "description": c.description,
        "prereq_codes": sorted(set(prereq_codes)),
        "coreq_codes": sorted(set(coreq_codes)),
        "prereq_raw": c.prereq_raw,
        "coreq_raw": c.coreq_raw,
        "catalog_page": c.catalog_page,
    }


def main() -> None:
    courses = load_courses(COURSES_PATH)
    programs = load_all_programs(PROGRAMS_DIR)

    dash_svg = DASHBOARD_DIR / "svg"
    dash_pdf = DASHBOARD_DIR / "pdf"
    dash_svg.mkdir(parents=True, exist_ok=True)
    dash_pdf.mkdir(parents=True, exist_ok=True)

    # Track which programs use each course
    course_programs: dict[str, list[dict[str, str]]] = {}

    prog_list: list[dict] = []
    for prog in programs:
        pg = build_program_graph(prog, courses)
        svg = render_svg(pg, courses, interactive=True)
        svg_file = dash_svg / f"{prog.id}.svg"
        svg_file.write_text(svg, encoding="utf-8")

        eg = build_elective_graph(prog, courses)
        electives_svg_url = None
        if eg is not None:
            esvg = render_svg(eg, courses, interactive=True)
            esvg_file = dash_svg / f"{prog.id}-electives.svg"
            esvg_file.write_text(esvg, encoding="utf-8")
            electives_svg_url = f"svg/{prog.id}-electives.svg"

        pdf_src = OUT_PDF_DIR / f"{prog.id}.pdf"
        has_pdf = False
        if pdf_src.exists():
            shutil.copy2(pdf_src, dash_pdf / f"{prog.id}.pdf")
            has_pdf = True

        req_codes: list[str] = []
        for item in prog.required:
            if isinstance(item, ChoiceNode):
                req_codes.extend(item.any_of)
            else:
                req_codes.append(item)

        elec_codes: list[str] = []
        for eg in prog.electives:
            elec_codes.extend(eg.courses)

        for c in set(req_codes):
            course_programs.setdefault(c, []).append(
                {"id": prog.id, "title": prog.title, "degree_code": prog.degree_code, "role": "required"}
            )
        for c in set(elec_codes):
            if c not in req_codes:
                course_programs.setdefault(c, []).append(
                    {"id": prog.id, "title": prog.title, "degree_code": prog.degree_code, "role": "elective"}
                )

        prog_list.append(
            {
                "id": prog.id,
                "title": prog.title,
                "subtitle": prog.subtitle,
                "degree_code": prog.degree_code,
                "degree_type": prog.degree_type,
                "program_type": prog.program_type,
                "department": prog.department,
                "total_credits": prog.total_credits,
                "required_credits": prog.required_credits,
                "residency_note": prog.residency_note,
                "grade_note": prog.grade_note,
                "source": prog.source,
                "source_url": prog.source_url,
                "required_codes": req_codes,
                "external_prereqs": prog.external_prereqs,
                "elective_groups": [eg.model_dump() for eg in prog.electives],
                "footnotes": prog.footnotes,
                "svg_url": f"svg/{prog.id}.svg",
                "electives_svg_url": electives_svg_url,
                "pdf_url": f"pdf/{prog.id}.pdf" if has_pdf else None,
            }
        )

    # Copy booklet if present
    booklet_src = OUT_PDF_DIR / "lcm_all_flowcharts.pdf"
    booklet_url = None
    if booklet_src.exists():
        shutil.copy2(booklet_src, dash_pdf / "lcm_all_flowcharts.pdf")
        booklet_url = "pdf/lcm_all_flowcharts.pdf"

    courses_dict = {code: _course_to_dict(c) for code, c in sorted(courses.items())}
    for code, plist in course_programs.items():
        if code in courses_dict:
            courses_dict[code]["programs"] = plist

    payload = {
        "meta": {
            "institution": "Touro University",
            "school": "Lander College for Men",
            "catalog": "2025-2026 Lander Colleges Catalog",
            "program_count": len(prog_list),
            "course_count": len(courses_dict),
            "booklet_url": booklet_url,
        },
        "programs": prog_list,
        "courses": courses_dict,
    }
    out_json = DASHBOARD_DIR / "data.json"
    out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Dashboard bundle -> {out_json} ({len(prog_list)} programs, {len(courses_dict)} courses)")


if __name__ == "__main__":
    main()
