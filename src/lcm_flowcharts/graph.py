"""DAG construction, transitive reduction, and layered layout for degree flowcharts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from lcm_flowcharts.schema import (
    AnyOfExpr,
    ChoiceNode,
    Course,
    Program,
    extract_prereq_codes,
)

EdgeKind = Literal["prereq", "coreq", "external"]
NodeKind = Literal["required", "choice", "external"]


@dataclass
class GraphNode:
    id: str
    kind: NodeKind
    codes: list[str]
    credits_text: str
    lines: list[str]  # Display text lines inside the box (line 0 = code header)
    tier: int = 0
    order: int = 0
    x: float = 0.0
    y: float = 0.0
    w: float = 136.0
    h: float = 52.0


@dataclass
class GraphEdge:
    src: str
    dst: str
    kind: EdgeKind


@dataclass
class ProgramGraph:
    program: Program
    nodes: dict[str, GraphNode] = field(default_factory=dict)
    edges: list[GraphEdge] = field(default_factory=list)
    tiers: list[list[str]] = field(default_factory=list)


def _format_credits(cr: float) -> str:
    v = int(cr) if float(cr).is_integer() else cr
    return f"{v} cr"


def _wrap_text(text: str, max_chars: int = 20, max_lines: int = 2) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        if len(cand) <= max_chars:
            cur = cand
        else:
            if cur:
                lines.append(cur)
                cur = w
            else:
                lines.append(w[: max_chars - 1] + "…")
                cur = ""
            if len(lines) == max_lines - 1:
                break
    if cur and len(lines) < max_lines:
        # Check if remaining words were truncated
        lines.append(cur)
    if not lines:
        return [""]
    # Append remaining words softly onto last line if space allows, else ellipsis
    joined = " ".join(lines)
    if len(joined) < len(" ".join(words)) and not lines[-1].endswith("…"):
        if len(lines[-1]) >= max_chars:
            lines[-1] = lines[-1][: max_chars - 1].rstrip() + "…"
        else:
            # Fit what remains
            used_count = len(joined.split())
            rest = " ".join(words[used_count:])
            cand = f"{lines[-1]} {rest}".strip()
            lines[-1] = cand if len(cand) <= max_chars + 2 else (lines[-1][: max_chars - 1].rstrip() + "…")
    return lines


def _build_node_display(
    item: str | ChoiceNode,
    courses: dict[str, Course],
    kind: NodeKind,
) -> GraphNode:
    if isinstance(item, ChoiceNode):
        codes = item.any_of
        node_id = "CHOICE:" + "|".join(codes)
        if len(codes) == 2:
            c0 = courses.get(codes[0])
            c1 = courses.get(codes[1])
            cr0 = _format_credits(c0.credits) if c0 else ""
            cr1 = _format_credits(c1.credits) if c1 else ""
            if cr0 and cr0 == cr1:
                header = f"{codes[0]} or {codes[1]}"
                sub = [f"({cr0})", item.label or (c0.short_title if c0 else "")]
                sub = [s for s in sub if s]
            else:
                header = f"{codes[0]} ({cr0})" if cr0 else codes[0]
                sub = ["or", f"{codes[1]} ({cr1})" if cr1 else codes[1]]
            if item.label:
                lines = [header, *_wrap_text(item.label, max_chars=24, max_lines=2)]
            else:
                lines = [header, *sub[:2]]
            cr_txt = _format_credits(item.credits_override) if item.credits_override is not None else cr0
        else:
            header = f"One of ({len(codes)} options):"
            lines = [header, " / ".join(codes[:3])]
            if len(codes) > 3:
                lines.append(" / ".join(codes[3:6]))
            cr_txt = _format_credits(item.credits_override) if item.credits_override is not None else ""
        return GraphNode(id=node_id, kind="choice", codes=codes, credits_text=cr_txt, lines=lines)

    code = item
    course = courses.get(code)
    if course:
        cr_txt = _format_credits(course.credits)
        header = f"{code} ({cr_txt})"
        title_lines = _wrap_text(course.short_title or course.title, max_chars=20, max_lines=2)
        lines = [header, *title_lines]
    else:
        cr_txt = ""
        lines = [code]
    return GraphNode(id=code, kind=kind, codes=[code], credits_text=cr_txt, lines=lines)


def _transitive_reduction(nodes: set[str], edges: list[GraphEdge]) -> list[GraphEdge]:
    """Remove redundant prereq edges A -> C when A -> B -> ... -> C already exists."""
    prereq_edges = [(e.src, e.dst) for e in edges if e.kind == "prereq" and e.src in nodes and e.dst in nodes]
    adj: dict[str, set[str]] = {n: set() for n in nodes}
    for u, v in prereq_edges:
        adj[u].add(v)

    def reachable_without(start: str, target: str) -> bool:
        stack = [n for n in adj[start] if n != target]
        seen = set(stack)
        while stack:
            cur = stack.pop()
            if cur == target:
                return True
            for nxt in adj.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        return False

    kept_prereqs: set[tuple[str, str]] = set()
    for u, v in prereq_edges:
        if not reachable_without(u, v):
            kept_prereqs.add((u, v))

    out: list[GraphEdge] = []
    for e in edges:
        if e.kind == "prereq" and e.src in nodes and e.dst in nodes:
            if (e.src, e.dst) in kept_prereqs:
                out.append(e)
        else:
            out.append(e)
    return out


def build_program_graph(program: Program, courses: dict[str, Course]) -> ProgramGraph:
    pg = ProgramGraph(program=program)

    # Map every course code to the graph node id that represents it
    code_to_node: dict[str, str] = {}

    for item in program.required:
        node = _build_node_display(item, courses, kind="required")
        pg.nodes[node.id] = node
        for c in node.codes:
            code_to_node[c] = node.id

    for ext_code in program.external_prereqs:
        if ext_code in code_to_node:
            continue
        node = _build_node_display(ext_code, courses, kind="external")
        pg.nodes[node.id] = node
        code_to_node[ext_code] = node.id

    # Auto-discover any remaining transitive upstream prereqs/coreqs from courses.yaml
    # so Page 1 stays in sync with Page 2 without needing manual external_prereqs lists.
    queue = list(code_to_node.keys())
    while queue:
        cur = queue.pop()
        course = courses.get(cur)
        if not course:
            continue
        for expr in course.prereqs + course.coreqs:
            for dep in extract_prereq_codes(expr):
                if dep in courses and dep not in code_to_node:
                    node = _build_node_display(dep, courses, kind="external")
                    pg.nodes[node.id] = node
                    code_to_node[dep] = node.id
                    queue.append(dep)

    # Build edges (deduplicated)
    seen_edges: set[tuple[str, str, EdgeKind]] = set()

    def add_edge(src_id: str, dst_id: str, kind: EdgeKind) -> None:
        if src_id == dst_id or src_id not in pg.nodes or dst_id not in pg.nodes:
            return
        key = (src_id, dst_id, kind)
        if key not in seen_edges:
            seen_edges.add(key)
            pg.edges.append(GraphEdge(src=src_id, dst=dst_id, kind=kind))

    for node_id, node in list(pg.nodes.items()):
        for c in node.codes:
            course = courses.get(c)
            if not course:
                continue
            for expr in course.prereqs:
                for pre_code in extract_prereq_codes(expr):
                    src_id = code_to_node.get(pre_code)
                    if not src_id:
                        continue
                    kind: EdgeKind = "external" if pg.nodes[src_id].kind == "external" else "prereq"
                    add_edge(src_id, node_id, kind)
            for expr in course.coreqs:
                for co_code in extract_prereq_codes(expr):
                    src_id = code_to_node.get(co_code)
                    if not src_id:
                        continue
                    # Avoid duplicating an already-present prereq edge with a coreq edge
                    if (src_id, node_id, "prereq") not in seen_edges:
                        kind = "external" if pg.nodes[src_id].kind == "external" else "coreq"
                        add_edge(src_id, node_id, kind)

    # Optional transitive reduction on required-to-required prereq edges
    req_ids = {nid for nid, n in pg.nodes.items() if n.kind != "external"}
    if program.layout.transitive_reduction:
        pg.edges = _transitive_reduction(req_ids, pg.edges)

    # Only root external nodes (with NO required-course ancestors) stay in the
    # header zone (tier -1). Intermediate external "bridge" courses that depend
    # on a required course (e.g. MCON 141 -> MCON 232 -> 264 -> 357 -> 452 in
    # Cybersecurity) join the main layered DAG so arrows always flow downward.
    req_base = {nid for nid, n in pg.nodes.items() if n.kind != "external"}
    ext_base = {nid for nid, n in pg.nodes.items() if n.kind == "external"}
    reachable_from_req: set[str] = set()
    fwd: dict[str, set[str]] = {}
    for e in pg.edges:
        fwd.setdefault(e.src, set()).add(e.dst)
    stk = list(req_base)
    while stk:
        cur = stk.pop()
        for nxt in fwd.get(cur, ()):
            if nxt not in reachable_from_req:
                reachable_from_req.add(nxt)
                stk.append(nxt)

    bridge_ext_ids = ext_base & reachable_from_req
    dag_ids = req_base | bridge_ext_ids
    header_ext_ids = ext_base - bridge_ext_ids

    for nid in header_ext_ids:
        pg.nodes[nid].tier = -1

    in_edges: dict[str, set[str]] = {nid: set() for nid in dag_ids}
    out_edges: dict[str, set[str]] = {nid: set() for nid in dag_ids}
    for e in pg.edges:
        if e.src in dag_ids and e.dst in dag_ids and e.kind in ("prereq", "external"):
            in_edges[e.dst].add(e.src)
            out_edges[e.src].add(e.dst)

    # Longest-path layering (Kahn's algorithm)
    tier_map: dict[str, int] = {}
    indeg = {nid: len(in_edges[nid]) for nid in dag_ids}
    ready = sorted([nid for nid, d in indeg.items() if d == 0])
    while ready:
        u = ready.pop(0)
        base_tier = max((tier_map.get(p, 0) + 1 for p in in_edges[u]), default=0)
        tier_map[u] = base_tier
        for v in sorted(out_edges[u]):
            indeg[v] -= 1
            if indeg[v] == 0:
                ready.append(v)

    # Fallback for any remaining nodes (e.g. only connected by coreqs)
    for nid in sorted(dag_ids):
        if nid not in tier_map:
            tier_map[nid] = 0

    # Align corequisite-dependent nodes (no prereq inputs of their own) onto
    # the same tier as their corequisite source (e.g. MCON 368 beside MCON 364).
    for _ in range(len(dag_ids)):
        changed = False
        for e in pg.edges:
            if e.kind == "coreq" and e.src in dag_ids and e.dst in dag_ids:
                if not in_edges[e.dst] and tier_map[e.dst] < tier_map[e.src]:
                    tier_map[e.dst] = tier_map[e.src]
                    changed = True
        if not changed:
            break

    # Pull-down (ALAP-lite) pass: shorten long prerequisite arrows by pulling
    # nodes closer to the earliest tier that consumes them, without breaking
    # corequisite proximity or prerequisite ordering.
    coreq_neighbors: dict[str, set[str]] = {nid: set() for nid in dag_ids}
    for e in pg.edges:
        if e.kind == "coreq" and e.src in dag_ids and e.dst in dag_ids:
            coreq_neighbors[e.src].add(e.dst)
            coreq_neighbors[e.dst].add(e.src)

    for _ in range(len(dag_ids)):
        changed = False
        for nid in sorted(dag_ids):
            if not out_edges[nid]:
                continue
            # Do not pull a node if it has a coreq neighbor pinned at a higher tier
            if coreq_neighbors[nid]:
                continue
            min_consumer_tier = min(tier_map[v] for v in out_edges[nid])
            target_tier = min_consumer_tier - 1
            if target_tier > tier_map[nid]:
                tier_map[nid] = target_tier
                changed = True
        if not changed:
            break

    # Apply manual tier overrides if specified in YAML
    for code_or_id, forced_tier in program.layout.tiers.items():
        target_id = code_to_node.get(code_or_id, code_or_id)
        if target_id in dag_ids:
            tier_map[target_id] = forced_tier

    # Wrap overly wide tiers so nothing overflows horizontally
    max_cols = max(3, program.layout.max_cols)
    raw_tiers: dict[int, list[str]] = {}
    for nid in sorted(dag_ids):
        raw_tiers.setdefault(tier_map[nid], []).append(nid)

    # Re-index tiers densely & split wide tiers without splitting corequisite pairs
    tiers: list[list[str]] = []
    for t_key in sorted(raw_tiers.keys()):
        group = sorted(raw_tiers[t_key])
        if len(group) <= max_cols:
            if group:
                tiers.append(group)
            continue
        # Cluster nodes connected by same-tier coreq edges so they never split across rows
        seen_c: set[str] = set()
        clusters: list[list[str]] = []
        group_set = set(group)
        for nid in group:
            if nid in seen_c:
                continue
            comp: list[str] = []
            stack = [nid]
            seen_c.add(nid)
            while stack:
                cur = stack.pop()
                comp.append(cur)
                for nb in sorted(coreq_neighbors.get(cur, ())):
                    if nb in group_set and nb not in seen_c:
                        seen_c.add(nb)
                        stack.append(nb)
            clusters.append(sorted(comp))
        # Pack singletons first, keeping coreq clusters intact on the same row
        clusters.sort(key=lambda c: (len(c), c[0]))
        cur_row: list[str] = []
        for cl in clusters:
            if cur_row and len(cur_row) + len(cl) > max_cols:
                tiers.append(cur_row)
                cur_row = []
            cur_row.extend(cl)
        if cur_row:
            tiers.append(cur_row)

    # Barycenter ordering sweep + local adjacent-swap refinement to minimize
    # edge crossings and total horizontal arrow length.
    def _norm_pos(row: list[str], nid: str) -> float:
        if len(row) <= 1:
            return 0.5
        return row.index(nid) / (len(row) - 1)

    for _ in range(5):
        # Forward sweep (include prereq parents + coreq neighbors)
        for i in range(1, len(tiers)):
            prev_pos = {nid: idx / max(1, len(tiers[i - 1]) - 1) for idx, nid in enumerate(tiers[i - 1])}
            cur_pos = {nid: idx / max(1, len(tiers[i]) - 1) for idx, nid in enumerate(tiers[i])}

            def b_prev(nid: str, _pp=prev_pos, _cp=cur_pos) -> tuple[float, str]:
                vals = [_pp[p] for p in in_edges.get(nid, ()) if p in _pp]
                vals += [_cp[c] for c in coreq_neighbors.get(nid, ()) if c in _cp]
                if not vals:
                    return (_cp[nid], nid)
                return (sum(vals) / len(vals), nid)

            tiers[i].sort(key=b_prev)

        # Backward sweep (include prereq children + coreq neighbors)
        for i in range(len(tiers) - 2, -1, -1):
            next_pos = {nid: idx / max(1, len(tiers[i + 1]) - 1) for idx, nid in enumerate(tiers[i + 1])}
            cur_pos = {nid: idx / max(1, len(tiers[i]) - 1) for idx, nid in enumerate(tiers[i])}

            def b_next(nid: str, _np=next_pos, _cp=cur_pos) -> tuple[float, str]:
                vals = [_np[s] for s in out_edges.get(nid, ()) if s in _np]
                vals += [_cp[c] for c in coreq_neighbors.get(nid, ()) if c in _cp]
                if not vals:
                    return (_cp[nid], nid)
                return (sum(vals) / len(vals), nid)

            tiers[i].sort(key=b_next)

        # Adjacent-swap pass to minimize edge crossings, keep coreqs adjacent,
        # and minimize squared horizontal wire length.
        for i in range(len(tiers)):
            row = tiers[i]
            if len(row) < 2:
                continue

            def _count_crossings(row_a: list[str], row_b: list[str]) -> int:
                pos_a = {nid: idx for idx, nid in enumerate(row_a)}
                pos_b = {nid: idx for idx, nid in enumerate(row_b)}
                # Collect edges strictly from row_a down to row_b
                pairs: list[tuple[int, int]] = []
                for u in row_a:
                    for v in out_edges.get(u, ()):
                        if v in pos_b:
                            pairs.append((pos_a[u], pos_b[v]))
                cross = 0
                for p1 in range(len(pairs)):
                    u1, v1 = pairs[p1]
                    for p2 in range(p1 + 1, len(pairs)):
                        u2, v2 = pairs[p2]
                        if (u1 < u2 and v1 > v2) or (u1 > u2 and v1 < v2):
                            cross += 1
                return cross

            for _swap_pass in range(10):
                improved = False
                for j in range(len(row) - 1):
                    def _row_cost(cur_row: list[str]) -> float:
                        pos_in_row = {nid: idx / max(1, len(cur_row) - 1) for idx, nid in enumerate(cur_row)}
                        total = 0.0
                        # Heavy penalty for true edge crossings with adjacent tiers
                        if i > 0:
                            total += 3.5 * _count_crossings(tiers[i - 1], cur_row)
                        if i < len(tiers) - 1:
                            total += 3.5 * _count_crossings(cur_row, tiers[i + 1])
                        for nid in cur_row:
                            p = pos_in_row[nid]
                            for pr in in_edges.get(nid, ()):
                                for ti, tr in enumerate(tiers):
                                    if pr in tr and ti != i:
                                        q = tr.index(pr) / max(1, len(tr) - 1)
                                        total += (p - q) ** 2
                            for su in out_edges.get(nid, ()):
                                for ti, tr in enumerate(tiers):
                                    if su in tr and ti != i:
                                        q = tr.index(su) / max(1, len(tr) - 1)
                                        total += (p - q) ** 2
                            for co in coreq_neighbors.get(nid, ()):
                                if co in pos_in_row:
                                    idx_a = cur_row.index(nid)
                                    idx_b = cur_row.index(co)
                                    total += 4.0 * ((p - pos_in_row[co]) ** 2)
                                    if abs(idx_a - idx_b) > 1:
                                        total += 3.0 * (abs(idx_a - idx_b) - 1)
                        return total

                    before = _row_cost(row)
                    row[j], row[j + 1] = row[j + 1], row[j]
                    after = _row_cost(row)
                    if after + 1e-4 < before:
                        improved = True
                    else:
                        row[j], row[j + 1] = row[j + 1], row[j]
                if not improved:
                    break

    for t_idx, row in enumerate(tiers):
        for o_idx, nid in enumerate(row):
            pg.nodes[nid].tier = t_idx
            pg.nodes[nid].order = o_idx

    pg.tiers = tiers
    return pg


def build_elective_graph(program: Program, courses: dict[str, Course]) -> ProgramGraph | None:
    """Build a clean, readable multi-layer dependency graph for a program's electives.

    - Multi-layer elective chains and multi-dependency electives appear in the main DAG.
    - Zero-prereq standalone electives and high-fanout single-prereq leaf electives
      (when one feeder unlocks ≥4 leaves with no further dependents) are neatly
      grouped in the Page 2 footer so the graph stays crisp and readable.
    - Non-elective feeder courses are clearly marked `(in major)` or `(external)`.
    """
    from lcm_flowcharts.schema import ElectiveGroup

    elec_codes: list[str] = []
    seen_e: set[str] = set()
    for eg in program.electives:
        for c in eg.courses:
            if c in courses and c not in seen_e:
                seen_e.add(c)
                elec_codes.append(c)

    if not elec_codes:
        return None

    # Identify courses already required by the major/minor
    major_req_codes: set[str] = set()
    for item in program.required:
        if isinstance(item, ChoiceNode):
            major_req_codes.update(item.any_of)
        else:
            major_req_codes.add(item)

    # Check if at least one elective has a prerequisite or corequisite
    has_any_dep = any(
        any(extract_prereq_codes(e) for e in courses[c].prereqs + courses[c].coreqs)
        for c in elec_codes
    )
    if not has_any_dep:
        return None

    # Walk full transitive closure of prerequisites & corequisites
    closure: set[str] = set(elec_codes)
    stack = list(elec_codes)
    while stack:
        cur = stack.pop()
        co = courses.get(cur)
        if not co:
            continue
        for expr in co.prereqs + co.coreqs:
            for dep in extract_prereq_codes(expr):
                if dep in courses and dep not in closure:
                    closure.add(dep)
                    stack.append(dep)

    # Build direct dep maps inside closure
    deps_of: dict[str, set[str]] = {}
    used_by: dict[str, set[str]] = {c: set() for c in closure}
    for c in closure:
        co = courses.get(c)
        ds: set[str] = set()
        if co:
            for expr in co.prereqs + co.coreqs:
                for d in extract_prereq_codes(expr):
                    if d in closure and d != c:
                        ds.add(d)
                        used_by[d].add(c)
        deps_of[c] = ds

    elec_set = set(elec_codes)
    footer_groups: list[ElectiveGroup] = []
    excluded: set[str] = set()

    # 1. Move standalone zero-prereq leaf electives into the Page 2 footer
    no_prereq_leaves = sorted(c for c in elec_set if not deps_of[c] and not used_by[c])
    if no_prereq_leaves:
        footer_groups.append(
            ElectiveGroup(
                label="Electives with no additional prerequisites:",
                courses=no_prereq_leaves,
            )
        )
        excluded.update(no_prereq_leaves)

    # 2. Group high-fanout single-dependency leaf electives (≥4 leaves sharing the
    #    exact same single prerequisite/corequisite) into clean footer lists
    by_single_dep: dict[str, list[str]] = {}
    for c in sorted(elec_set - excluded):
        if not used_by[c] and len(deps_of[c]) == 1:
            only_dep = next(iter(deps_of[c]))
            by_single_dep.setdefault(only_dep, []).append(c)

    for feeder, leaves in sorted(by_single_dep.items()):
        if len(leaves) >= 4:
            role_tag = " (in major)" if feeder in major_req_codes else " (external)"
            footer_groups.append(
                ElectiveGroup(
                    label=f"Direct electives requiring {feeder}{role_tag}:",
                    courses=leaves,
                )
            )
            excluded.update(leaves)

    # Recompute which feeder courses are still actually needed by remaining graph nodes
    keep_in_graph: set[str] = set()
    q = [c for c in elec_set if c not in excluded]
    while q:
        cur = q.pop()
        if cur in keep_in_graph:
            continue
        keep_in_graph.add(cur)
        for d in deps_of.get(cur, ()):
            if d not in keep_in_graph:
                q.append(d)

    # If everything collapsed to footer groups, keep the full closure in the graph
    if not keep_in_graph:
        keep_in_graph = closure
        footer_groups = []

    # Build a synthetic Program where all remaining closure nodes sit in the DAG
    elec_prog = Program(
        id=f"{program.id}-electives",
        title=f"{program.title.replace(' Departmental Requirements', '').replace(' Requirements', '')} — Electives",
        subtitle="and Full Prerequisite / Corequisite Structure",
        degree_code=f"{program.degree_code} (ELEC)",
        degree_type=program.degree_type,
        program_type=program.program_type,
        department=program.department,
        total_credits=program.total_credits,
        grade_note="Solid = elective. Blue dashed = already in major. Gray dashed = external prereq.",
        residency_note="Shows full multi-layer dependency chains (leaf groups listed below).",
        source=program.source,
        source_url=program.source_url,
        required=sorted(keep_in_graph),
        electives=footer_groups,
        footnotes=[
            "Page 2 of 2 — Consult the LCM Catalog and Class Schedule for current semester offerings."
        ],
        layout=program.layout.model_copy(
            update={"max_cols": max(7, program.layout.max_cols), "tiers": {}}
        ),
    )
    pg = build_program_graph(elec_prog, courses)

    # Mark non-elective feeder courses with clear `(in major)` vs `(external)` styling & badge
    for nid, node in pg.nodes.items():
        if nid not in elec_set:
            node.kind = "external"
            if nid in major_req_codes:
                node.lines = [node.lines[0], *node.lines[1:2], "(in major)"]
            else:
                node.lines = [node.lines[0], *node.lines[1:2], "(external)"]

    return pg
