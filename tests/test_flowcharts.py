"""Unit tests for LCM flowchart schema, DAG layout, and SVG rendering."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from lcm_flowcharts.graph import build_program_graph
from lcm_flowcharts.render_svg import PAGE_H, PAGE_W, render_svg
from lcm_flowcharts.schema import ChoiceNode, Course, Program, load_all_programs, load_courses


def test_build_graph_and_transitive_reduction():
    courses = {
        "CS 101": Course(code="CS 101", title="Intro", credits=3, department="CS"),
        "CS 102": Course(code="CS 102", title="Interm", credits=3, department="CS", prereqs=["CS 101"]),
        "CS 201": Course(code="CS 201", title="Adv", credits=3, department="CS", prereqs=["CS 101", "CS 102"]),
    }
    prog = Program(
        id="test-cs",
        title="Test CS",
        degree_code="TCS-BS",
        program_type="major",
        department="CS",
        required=["CS 101", "CS 102", "CS 201"],
    )
    pg = build_program_graph(prog, courses)
    prereq_pairs = {(e.src, e.dst) for e in pg.edges if e.kind == "prereq"}
    assert prereq_pairs == {("CS 101", "CS 102"), ("CS 102", "CS 201")}
    assert len(pg.tiers) == 3


def test_choice_node_collapsing_and_coreq():
    courses = {
        "MCON 104": Course(code="MCON 104", title="Theory", credits=4, department="MCON"),
        "MCON 141": Course(code="MCON 141", title="Prog I", credits=3, department="MCON", coreqs=["MCON 104"]),
        "MCON 142": Course(code="MCON 142", title="Prog I Alt", credits=3, department="MCON", coreqs=["MCON 104"]),
    }
    prog = Program(
        id="test-choice",
        title="Test Choice",
        degree_code="TCH",
        program_type="minor",
        department="MCON",
        required=["MCON 104", ChoiceNode(label="Intro Prog", any_of=["MCON 141", "MCON 142"])],
    )
    pg = build_program_graph(prog, courses)
    assert any(e.kind == "coreq" for e in pg.edges)
    svg = render_svg(pg, courses)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")


def test_all_lcm_programs_render_valid_svg_within_bounds():
    courses = load_courses(Path("data/courses.yaml"))
    programs = load_all_programs(Path("data/programs"))
    assert len(programs) >= 20

    for prog in programs:
        pg = build_program_graph(prog, courses)
        svg = render_svg(pg, courses)
        root = ET.fromstring(svg)
        assert root.tag.endswith("svg"), f"{prog.id} did not produce an <svg> root"
        for nid, n in pg.nodes.items():
            assert 0 <= n.x and n.x + n.w <= PAGE_W, f"{prog.id}: node {nid} overflows X ({n.x}..{n.x+n.w})"
            assert 0 <= n.y and n.y + n.h <= PAGE_H, f"{prog.id}: node {nid} overflows Y ({n.y}..{n.y+n.h})"
