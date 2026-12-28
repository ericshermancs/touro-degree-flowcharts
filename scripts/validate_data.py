"""Validate data/courses.yaml and all data/programs/*.yaml files."""

from __future__ import annotations

import sys
from pathlib import Path

from lcm_flowcharts.schema import (
    ChoiceNode,
    extract_prereq_codes,
    load_all_programs,
    load_courses,
)

COURSES_PATH = Path("data/courses.yaml")
PROGRAMS_DIR = Path("data/programs")


def detect_prereq_cycle(nodes: set[str], edges: dict[str, set[str]]) -> list[str] | None:
    """Return a cycle path if a directed cycle exists among `nodes`."""
    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    stack: list[str] = []

    def dfs(u: str) -> list[str] | None:
        state[u] = 1
        stack.append(u)
        for v in sorted(edges.get(u, ())):
            if v not in nodes:
                continue
            st = state.get(v, 0)
            if st == 1:
                idx = stack.index(v)
                return stack[idx:] + [v]
            if st == 0:
                cyc = dfs(v)
                if cyc:
                    return cyc
        stack.pop()
        state[u] = 2
        return None

    for n in sorted(nodes):
        if state.get(n, 0) == 0:
            cyc = dfs(n)
            if cyc:
                return cyc
    return None


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []

    if not COURSES_PATH.exists():
        print(f"ERROR: Missing {COURSES_PATH}", file=sys.stderr)
        return 1

    courses = load_courses(COURSES_PATH)
    programs = load_all_programs(PROGRAMS_DIR)
    print(f"Loaded {len(courses)} courses and {len(programs)} programs.")

    if not programs:
        warnings.append("No program YAML files found in data/programs/.")

    # Check course prereq references
    for code, course in sorted(courses.items()):
        for expr in course.prereqs:
            for ref in extract_prereq_codes(expr):
                if ref not in courses:
                    warnings.append(f"Course {code}: prereq '{ref}' not found in courses.yaml")
        for expr in course.coreqs:
            for ref in extract_prereq_codes(expr):
                if ref not in courses:
                    warnings.append(f"Course {code}: coreq '{ref}' not found in courses.yaml")

    # Check each program
    seen_ids: set[str] = set()
    for prog in programs:
        if prog.id in seen_ids:
            errors.append(f"Duplicate program id: {prog.id}")
        seen_ids.add(prog.id)

        req_codes: set[str] = set()
        for item in prog.required:
            if isinstance(item, ChoiceNode):
                for c in item.any_of:
                    if c not in courses:
                        warnings.append(f"Program {prog.id}: choice course '{c}' not in courses.yaml")
                    req_codes.add(c)
            else:
                if item not in courses:
                    errors.append(f"Program {prog.id}: required course '{item}' not in courses.yaml")
                req_codes.add(item)

        for ext in prog.external_prereqs:
            if ext not in courses:
                warnings.append(f"Program {prog.id}: external prereq '{ext}' not in courses.yaml")

        for eg in prog.electives:
            for c in eg.courses:
                if c not in courses:
                    warnings.append(f"Program {prog.id}: elective '{c}' not in courses.yaml")

        # Check prereq cycles inside program's required courses
        adj: dict[str, set[str]] = {}
        for c in req_codes:
            if c not in courses:
                continue
            for expr in courses[c].prereqs:
                for pre in extract_prereq_codes(expr):
                    if pre in req_codes and pre != c:
                        adj.setdefault(pre, set()).add(c)
        cyc = detect_prereq_cycle(req_codes, adj)
        if cyc:
            errors.append(f"Program {prog.id}: prerequisite cycle detected: {' -> '.join(cyc)}")

    for w in warnings:
        print(f"WARN: {w}")
    for e in errors:
        print(f"ERROR: {e}", file=sys.stderr)

    print(f"Validation complete: {len(errors)} error(s), {len(warnings)} warning(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
