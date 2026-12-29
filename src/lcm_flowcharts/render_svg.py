"""Render a ProgramGraph as a crisp Queens College-style US Letter vector SVG."""

from __future__ import annotations

import html
from pathlib import Path

from lcm_flowcharts.graph import GraphEdge, GraphNode, ProgramGraph
from lcm_flowcharts.schema import Course

# US Letter at 96 dpi
PAGE_W = 816
PAGE_H = 1056
MARGIN_L = 48
MARGIN_R = 48
MARGIN_T = 40
MARGIN_B = 34
CONTENT_W = PAGE_W - MARGIN_L - MARGIN_R  # 720 px


def _esc(s: str) -> str:
    return html.escape(s, quote=True)


def _wrap_plain(text: str, max_chars: int = 58) -> list[str]:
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
    if cur:
        lines.append(cur)
    return lines


def _direct_req_tag(course: Course) -> str:
    """Format compact 1-layer inline prereq/coreq tag, e.g. [pre: MCON 141]."""
    from lcm_flowcharts.schema import extract_prereq_codes

    pre: list[str] = []
    seen_p: set[str] = set()
    for expr in course.prereqs:
        for c in sorted(extract_prereq_codes(expr)):
            if c not in seen_p:
                seen_p.add(c)
                pre.append(c)
    cor: list[str] = []
    seen_c: set[str] = set()
    for expr in course.coreqs:
        for c in sorted(extract_prereq_codes(expr)):
            if c not in seen_c:
                seen_c.add(c)
                cor.append(c)
    parts: list[str] = []
    if pre:
        if len(pre) == 1:
            parts.append(f"pre: {pre[0]}")
        else:
            parts.append(f"pre: {pre[0]} +{len(pre) - 1}")
    if cor:
        if len(cor) == 1:
            parts.append(f"co: {cor[0]}")
        else:
            parts.append(f"co: {cor[0]} +{len(cor) - 1}")
    return f" [{'; '.join(parts)}]" if parts else ""


def _render_box(node: GraphNode, interactive: bool = False) -> list[str]:
    out: list[str] = []
    is_ext = node.kind == "external"
    is_in_major = is_ext and any(ln == "(in major)" for ln in node.lines)
    is_choice = node.kind == "choice"

    if is_in_major:
        stroke = "#35618f"
        fill = "#f0f5fa"
        text_color = "#24476b"
    elif is_ext:
        stroke = "#777"
        fill = "#fafafa"
        text_color = "#555"
    else:
        stroke = "#111"
        fill = "#ffffff"
        text_color = "#111"
    stroke_w = "1.0"
    dash = ' stroke-dasharray="4,3"' if is_ext else ""
    font_style = ' font-style="italic"' if is_ext else ""

    cls = f' class="node node-{node.kind}" data-node-id="{_esc(node.id)}" data-codes="{_esc(",".join(node.codes))}"'
    out.append(f'<g{cls}>')
    out.append(
        f'  <rect x="{node.x:.1f}" y="{node.y:.1f}" width="{node.w:.1f}" height="{node.h:.1f}" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="{stroke_w}"{dash}/>'
    )

    # Center text vertically
    n_lines = len(node.lines)
    if node.w < 90:
        base_fs = 8.4 if not is_ext else 8.2
    elif node.w < 106:
        base_fs = 9.2 if not is_ext else 8.8
    else:
        base_fs = 10.2 if not is_ext else 9.6
    if is_choice and n_lines >= 3:
        base_fs = min(base_fs, 7.2 if node.w < 90 else 8.8)
    line_h = base_fs + 2.8
    total_h = n_lines * line_h
    start_y = node.y + (node.h - total_h) / 2 + base_fs - 1.0
    cx = node.x + node.w / 2

    for idx, line in enumerate(node.lines):
        ly = start_y + idx * line_h
        is_bold = idx == 0 and not is_ext
        weight = ' font-weight="600"' if is_bold else ""
        fs = base_fs if idx == 0 else max(7.2, base_fs - 0.6)
        # Auto-fit font size so text always stays inside box borders with padding
        if line:
            char_w_ratio = 0.56 if is_bold else 0.50
            fit_fs = (node.w - 10.0) / (len(line) * char_w_ratio)
            fs = max(6.4, min(fs, fit_fs))
        out.append(
            f'  <text x="{cx:.1f}" y="{ly:.1f}" text-anchor="middle" '
            f'font-family="Times New Roman, Georgia, serif" font-size="{fs:.1f}" '
            f'fill="{text_color}"{weight}{font_style}>{_esc(line)}</text>'
        )
    out.append("</g>")
    return out


def _seg_hits_box(
    x1: float, y1: float, x2: float, y2: float, box: GraphNode, pad: float = 5.0
) -> bool:
    """Return True if line segment (x1,y1)-(x2,y2) intersects box inflated by pad."""
    bx1, by1 = box.x - pad, box.y - pad
    bx2, by2 = box.x + box.w + pad, box.y + box.h + pad
    steps = max(12, int(max(abs(x2 - x1), abs(y2 - y1)) // 8))
    for i in range(1, steps):
        t = i / steps
        px = x1 + (x2 - x1) * t
        py = y1 + (y2 - y1) * t
        if bx1 <= px <= bx2 and by1 <= py <= by2:
            return True
    return False


def _poly_hits_any(
    pts: list[tuple[float, float]], obstacles: list[GraphNode], pad: float = 5.0
) -> bool:
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        for box in obstacles:
            if _seg_hits_box(x1, y1, x2, y2, box, pad=pad):
                return True
    return False


def _rounded_orthogonal_path(pts: list[tuple[float, float]], r: float = 8.0) -> str:
    """Convert a polyline into a crisp SVG path with softly rounded corners."""
    if len(pts) < 2:
        return ""
    if len(pts) == 2:
        return f"M {pts[0][0]:.1f},{pts[0][1]:.1f} L {pts[1][0]:.1f},{pts[1][1]:.1f}"
    parts = [f"M {pts[0][0]:.1f},{pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        d1 = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        d2 = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        if d1 < 1e-3 or d2 < 1e-3:
            continue
        rr = min(r, d1 * 0.4, d2 * 0.4)
        ax = x1 - (x1 - x0) / d1 * rr
        ay = y1 - (y1 - y0) / d1 * rr
        bx = x1 + (x2 - x1) / d2 * rr
        by = y1 + (y2 - y1) / d2 * rr
        parts.append(f"L {ax:.1f},{ay:.1f} Q {x1:.1f},{y1:.1f} {bx:.1f},{by:.1f}")
    parts.append(f"L {pts[-1][0]:.1f},{pts[-1][1]:.1f}")
    return " ".join(parts)


def _edge_path(
    src: GraphNode,
    dst: GraphNode,
    edge: GraphEdge,
    all_nodes: dict[str, GraphNode],
    fan_idx: int = 0,
    fan_total: int = 1,
    dst_fan_idx: int = 0,
    dst_fan_total: int = 1,
    channel_slot: int = 0,
    used_v_lanes: list[tuple[float, float, float]] | None = None,
    used_h_lanes: list[tuple[float, float, float]] | None = None,
    extra_obstacles: list[GraphNode] | None = None,
) -> str:
    # Spread outgoing anchors across bottom of source box
    spread_s = min(src.w * 0.65, max(0, (fan_total - 1) * 14))
    sx = src.x + src.w / 2
    if fan_total > 1:
        sx = src.x + src.w / 2 - spread_s / 2 + (spread_s * fan_idx / (fan_total - 1))
    sy = src.y + src.h

    # Spread incoming anchors across top of destination box so multiple
    # prerequisites never merge onto a single arrowhead / landing point.
    spread_d = min(dst.w * 0.65, max(0, (dst_fan_total - 1) * 16))
    dx = dst.x + dst.w / 2
    if dst_fan_total > 1:
        dx = dst.x + dst.w / 2 - spread_d / 2 + (spread_d * dst_fan_idx / (dst_fan_total - 1))
    dy = dst.y - 1.5

    # Same-tier horizontal edge (e.g., corequisite)
    if src.tier == dst.tier and src.tier >= 0:
        order_diff = abs(src.order - dst.order)
        if order_diff <= 1:
            if src.x < dst.x:
                return f"M {src.x + src.w:.1f},{src.y + src.h / 2:.1f} L {dst.x - 1.5:.1f},{dst.y + dst.h / 2:.1f}"
            else:
                return f"M {src.x:.1f},{src.y + src.h / 2:.1f} L {dst.x + dst.w + 1.5:.1f},{dst.y + dst.h / 2:.1f}"
        # Non-adjacent same-tier edge: arc cleanly BELOW the row so it never
        # passes behind intermediate boxes and looks like a chain.
        lane_drop = 14.0 + min(order_diff - 1, 4) * 11.0
        sy_arc = src.y + src.h
        dy_arc = dst.y + dst.h
        sx_arc = src.x + src.w * (0.62 if src.x < dst.x else 0.38)
        dx_arc = dst.x + dst.w * (0.38 if src.x < dst.x else 0.62)
        y_bus = sy_arc + lane_drop
        return (
            f"M {sx_arc:.1f},{sy_arc:.1f} "
            f"C {sx_arc:.1f},{y_bus:.1f} {dx_arc:.1f},{y_bus:.1f} {dx_arc:.1f},{dy_arc + 1.5:.1f}"
        )

    # All non-endpoint boxes (plus any cognate header box) are obstacles
    obstacles = [n for n in all_nodes.values() if n.id not in (src.id, dst.id)]
    if extra_obstacles:
        obstacles.extend(extra_obstacles)

    if not _poly_hits_any([(sx, sy), (dx, dy)], obstacles, pad=4.0):
        return f"M {sx:.1f},{sy:.1f} L {dx:.1f},{dy:.1f}"

    # Collect candidate vertical bypass channels: left outer gutter, right outer
    # gutter, and open horizontal gaps between boxes on intermediate tiers.
    inter = [
        n for n in obstacles
        if n.tier != src.tier
        and n.tier != dst.tier
        and min(src.y + src.h, dst.y) < n.y + n.h
        and max(src.y, dst.y) > n.y
    ]
    min_x = min((n.x for n in all_nodes.values() if n.kind != "external"), default=MARGIN_L + 92)
    max_x = max((n.x + n.w for n in all_nodes.values() if n.kind != "external"), default=PAGE_W - MARGIN_R)

    gutter_off = 14.0 + (channel_slot % 4) * 8.0
    cand_xs: list[float] = [
        max(MARGIN_L + 6.0, min_x - gutter_off),
        min(PAGE_W - MARGIN_R - 6.0, max_x + gutter_off),
    ]
    # Also try hugging just outside each intermediate obstacle box, so dodging
    # a single centered box (e.g. MATN 261 or MCON 148) stays tight & local.
    for ob in inter:
        cand_xs.append(ob.x - 10.0 - (channel_slot % 3) * 5.0)
        cand_xs.append(ob.x + ob.w + 10.0 + (channel_slot % 3) * 5.0)

    # Also try multiple parallel sub-lanes inside wide horizontal gaps
    tiers_seen = sorted({n.tier for n in inter})
    for t in tiers_seen:
        row_boxes = sorted([n for n in inter if n.tier == t], key=lambda n: n.x)
        for i in range(len(row_boxes) - 1):
            gap_l = row_boxes[i].x + row_boxes[i].w
            gap_r = row_boxes[i + 1].x
            gap_w = gap_r - gap_l
            if gap_w >= 8:
                # Generate sub-lanes inside the clear gap (tight 7-col gaps get center lane)
                inner_l = gap_l + 4.0
                inner_r = gap_r - 4.0
                if inner_r <= inner_l:
                    cand_xs.append((gap_l + gap_r) / 2)
                else:
                    n_lanes = max(1, int((inner_r - inner_l) // 7.0) + 1)
                    n_lanes = min(n_lanes, 5)
                    if n_lanes == 1:
                        cand_xs.append((inner_l + inner_r) / 2)
                    else:
                        for k in range(n_lanes):
                            cand_xs.append(inner_l + (inner_r - inner_l) * k / (n_lanes - 1))

    # Deduplicate candidate channels preserving tight order
    dedup_xs: list[float] = []
    for cx in cand_xs:
        if not any(abs(cx - ex) < 1.5 for ex in dedup_xs):
            dedup_xs.append(cx)

    def _v_lane_penalty(cx: float, y1: float, y2: float) -> float:
        if not used_v_lanes:
            return 0.0
        ymin, ymax = min(y1, y2), max(y1, y2)
        pen = 0.0
        for ux, uy1, uy2 in used_v_lanes:
            if max(ymin, uy1) < min(ymax, uy2) - 2.0:
                dist = abs(cx - ux)
                if dist < 6.5:
                    pen += 1200.0 * (6.5 - dist) / 6.5 + 400.0
        return pen

    def _h_lane_penalty(y: float, x1: float, x2: float) -> float:
        if not used_h_lanes:
            return 0.0
        xmin, xmax = min(x1, x2), max(x1, x2)
        pen = 0.0
        for uy, ux1, ux2 in used_h_lanes:
            if max(xmin, ux1) < min(xmax, ux2) - 2.0:
                dist = abs(y - uy)
                if dist < 5.5:
                    pen += 500.0 * (5.5 - dist) / 5.5 + 150.0
        return pen

    # Pick staggered horizontal jog heights that avoid already-used lanes
    base_leave = sy + 9.0
    base_enter = dy - 9.0
    mid_gap = (sy + dy) / 2
    leave_cands = [base_leave + k * 6.5 for k in range(6) if base_leave + k * 6.5 < dy - 12.0] or [mid_gap - 5.0]
    enter_cands = [base_enter - k * 6.5 for k in range(6) if base_enter - k * 6.5 > sy + 12.0] or [mid_gap + 5.0]

    best_pts: list[tuple[float, float]] | None = None
    best_cost = float("inf")
    for cx in dedup_xs:
        yl = min(leave_cands, key=lambda y: _h_lane_penalty(y, sx, cx) + abs(y - base_leave))
        ye = min(enter_cands, key=lambda y: _h_lane_penalty(y, cx, dx) + abs(y - base_enter))
        if yl >= ye:
            yl, ye = mid_gap - 4.0, mid_gap + 4.0
        pts = [(sx, sy), (sx, yl), (cx, yl), (cx, ye), (dx, ye), (dx, dy)]
        if _poly_hits_any(pts, obstacles, pad=2.0):
            continue
        length = sum(
            ((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5
            for i in range(len(pts) - 1)
        )
        score = length + _v_lane_penalty(cx, yl, ye) + _h_lane_penalty(yl, sx, cx) + _h_lane_penalty(ye, cx, dx)
        if score < best_cost:
            best_cost = score
            best_pts = pts

    if best_pts is not None:
        if used_v_lanes is not None:
            used_v_lanes.append((best_pts[2][0], min(best_pts[2][1], best_pts[3][1]), max(best_pts[2][1], best_pts[3][1])))
        if used_h_lanes is not None:
            used_h_lanes.append((best_pts[1][1], min(best_pts[1][0], best_pts[2][0]), max(best_pts[1][0], best_pts[2][0])))
            used_h_lanes.append((best_pts[3][1], min(best_pts[3][0], best_pts[4][0]), max(best_pts[3][0], best_pts[4][0])))
        return _rounded_orthogonal_path(best_pts, r=6.5)

    # Guaranteed fallback: route around the outer left or right margin gutter
    use_right = (sx + dx) / 2 >= PAGE_W / 2
    y_leave = leave_cands[channel_slot % len(leave_cands)]
    y_enter = enter_cands[channel_slot % len(enter_cands)]
    cx = (
        min(PAGE_W - 12.0, max_x + 18.0 + (channel_slot % 4) * 7.0)
        if use_right
        else max(MARGIN_L + 4.0, min_x - 18.0 - (channel_slot % 4) * 7.0)
    )
    fallback_pts = [(sx, sy), (sx, y_leave), (cx, y_leave), (cx, y_enter), (dx, y_enter), (dx, dy)]
    if used_v_lanes is not None:
        used_v_lanes.append((cx, y_leave, y_enter))
    return _rounded_orthogonal_path(fallback_pts, r=6.5)


def render_svg(pg: ProgramGraph, courses: dict[str, Course], interactive: bool = False) -> str:
    prog = pg.program
    lines: list[str] = []

    # --- Compute vertical budget for Header, Metadata, Graph, Electives ---
    # Place external prereq boxes ONLY for tier -1 header nodes (not inline feeder nodes on Page 2)
    ext_nodes = [n for n in pg.nodes.values() if n.kind == "external" and n.tier < 0]
    has_ext = bool(ext_nodes)
    has_cog = bool(prog.cognate_groups)

    # Header ends around y = 104
    cur_y = MARGIN_T
    header_svg: list[str] = []

    title_font = 21 if len(prog.title) <= 44 else 18
    header_svg.append(
        f'<text x="{MARGIN_L}" y="{cur_y + 22}" font-family="Times New Roman, Georgia, serif" '
        f'font-size="{title_font}" font-weight="700" fill="#111">{_esc(prog.title)}</text>'
    )
    # Right-aligned rule + degree code (like QC's "——— CSCI-BS")
    code_w = max(56, len(prog.degree_code) * 9.5)
    rule_x2 = PAGE_W - MARGIN_R - code_w - 10
    rule_x1 = max(MARGIN_L + 420, rule_x2 - 44)
    if rule_x2 > MARGIN_L + 380:
        header_svg.append(
            f'<line x1="{rule_x1:.1f}" y1="{cur_y + 16}" x2="{rule_x2:.1f}" y2="{cur_y + 16}" '
            f'stroke="#111" stroke-width="1.2"/>'
        )
    header_svg.append(
        f'<text x="{PAGE_W - MARGIN_R}" y="{cur_y + 21}" text-anchor="end" '
        f'font-family="Times New Roman, Georgia, serif" font-size="16" font-weight="700" '
        f'fill="#111">{_esc(prog.degree_code)}</text>'
    )
    sub_text = prog.subtitle
    header_svg.append(
        f'<text x="{MARGIN_L}" y="{cur_y + 44}" font-family="Times New Roman, Georgia, serif" '
        f'font-size="16" fill="#111">'
        + (
            f'and <tspan font-weight="700">{_esc(sub_text[4:])}</tspan>'
            if sub_text.lower().startswith("and ")
            else _esc(sub_text)
        )
        + "</text>"
    )
    cur_y += 58

    # Metadata block (left) + external prereqs (center) + cognates (right)
    meta_svg: list[str] = []
    meta_start_y = cur_y + 6
    left_y = meta_start_y
    meta_items: list[str] = []
    if prog.total_credits:
        tc = int(prog.total_credits) if float(prog.total_credits).is_integer() else prog.total_credits
        meta_items.append(f"Total credits for {prog.program_type}: {tc}")
    if prog.grade_note:
        meta_items.append(prog.grade_note)
    if prog.residency_note:
        meta_items.append(prog.residency_note)

    meta_wrap = 34 if (ext_nodes and has_cog) else (44 if ext_nodes else 52)
    for mi in meta_items:
        for wl in _wrap_plain(mi, max_chars=meta_wrap):
            meta_svg.append(
                f'<text x="{MARGIN_L}" y="{left_y + 11}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="10.2" fill="#222">{_esc(wl)}</text>'
            )
            left_y += 13.5
        left_y += 2

    right_y = meta_start_y
    extra_obstacles: list[GraphNode] = []
    if has_cog:
        cog_x = PAGE_W - MARGIN_R - 250
        cog_w = 250
        cog_lines: list[tuple[str, bool]] = []
        for cg in prog.cognate_groups:
            if cg.title:
                cog_lines.append((cg.title, True))
            for idx, opt in enumerate(cg.options):
                cog_lines.append((opt, False))
                if idx < len(cg.options) - 1:
                    cog_lines.append(("or", True))
        cog_h = max(46, len(cog_lines) * 12.5 + 16)
        extra_obstacles.append(
            GraphNode(
                id="__cognate__",
                kind="external",
                codes=[],
                credits_text="",
                lines=[],
                tier=-50,
                x=cog_x,
                y=right_y,
                w=cog_w,
                h=cog_h,
            )
        )
        meta_svg.append(
            f'<rect x="{cog_x:.1f}" y="{right_y:.1f}" width="{cog_w:.1f}" height="{cog_h:.1f}" '
            f'fill="#fff" stroke="#111" stroke-width="1.0"/>'
        )
        ty = right_y + 14
        for txt, is_emph in cog_lines:
            style = ' font-style="italic"' if is_emph and txt == "or" else (' font-weight="700"' if is_emph else "")
            meta_svg.append(
                f'<text x="{cog_x + cog_w / 2:.1f}" y="{ty:.1f}" text-anchor="middle" '
                f'font-family="Times New Roman, Georgia, serif" font-size="9.5" fill="#111"{style}>'
                f"{_esc(txt)}</text>"
            )
            ty += 12.5
        right_y += cog_h + 6

    # Position external prereq boxes stacked vertically by their own prereq depth
    # (so e.g. MATN 111 sits directly ABOVE MATN 120 with a downward arrow).
    ext_bottom_y = meta_start_y
    if ext_nodes:
        ext_ids = {en.id for en in ext_nodes}
        ext_in: dict[str, set[str]] = {nid: set() for nid in ext_ids}
        for e in pg.edges:
            if e.src in ext_ids and e.dst in ext_ids:
                ext_in[e.dst].add(e.src)

        ext_depth: dict[str, int] = {nid: 0 for nid in ext_ids}
        for _ in range(len(ext_ids)):
            changed = False
            for nid in ext_ids:
                if ext_in[nid]:
                    nd = max(ext_depth[p] + 1 for p in ext_in[nid])
                    if nd > ext_depth[nid]:
                        ext_depth[nid] = nd
                        changed = True
            if not changed:
                break

        ext_rows_map: dict[int, list[GraphNode]] = {}
        for en in sorted(ext_nodes, key=lambda n: n.id):
            ext_rows_map.setdefault(ext_depth[en.id], []).append(en)
        ext_rows = [ext_rows_map[d] for d in sorted(ext_rows_map)]

        # Align each external root directly above its external child(ren) so
        # chains like EBAN 101 -> EBAN 102 never cross MCON 140 -> MCON 148.
        ext_out: dict[str, set[str]] = {nid: set() for nid in ext_ids}
        for e in pg.edges:
            if e.src in ext_ids and e.dst in ext_ids:
                ext_out[e.src].add(e.dst)
        for ri in range(len(ext_rows) - 2, -1, -1):
            next_pos = {n.id: idx for idx, n in enumerate(ext_rows[ri + 1])}
            cur_row = ext_rows[ri]
            ext_rows[ri] = sorted(
                cur_row,
                key=lambda n: (
                    1 if any(c in next_pos for c in ext_out[n.id]) else 0,
                    sum(next_pos[c] for c in ext_out[n.id] if c in next_pos)
                    / max(1, sum(1 for c in ext_out[n.id] if c in next_pos)),
                    n.id,
                ),
            )

        max_area_w = (PAGE_W - MARGIN_R - 270 - MARGIN_L - 220) if has_cog else (CONTENT_W - 250)
        ext_gap_x = 14.0
        ext_gap_y = 20.0
        max_per_row = max(len(r) for r in ext_rows)
        ext_w = min(124.0, max(92.0, (max_area_w - (max_per_row - 1) * ext_gap_x) / max(1, max_per_row)))
        ext_h = 38.0
        for r_idx, row in enumerate(ext_rows):
            row_w = len(row) * ext_w + (len(row) - 1) * ext_gap_x
            if has_cog:
                row_x0 = PAGE_W - MARGIN_R - 250 - 20 - row_w
            else:
                row_x0 = PAGE_W - MARGIN_R - row_w
            row_x0 = max(MARGIN_L + 160, row_x0)
            ry = meta_start_y + r_idx * (ext_h + ext_gap_y)
            for c_idx, en in enumerate(row):
                en.w = ext_w
                en.h = ext_h
                en.x = row_x0 + c_idx * (ext_w + ext_gap_x)
                en.y = ry
                en.tier = -100 + r_idx  # distinct pseudo-tier so vertical arrows route top→bottom
        ext_bottom_y = meta_start_y + len(ext_rows) * ext_h + max(0, len(ext_rows) - 1) * ext_gap_y + 10

    graph_top_y = max(left_y, right_y, ext_bottom_y) + 22

    # --- Compute Electives Footer height ---
    elective_items: list[tuple[str, list[str]]] = []
    for eg in prog.electives:
        elective_items.append((eg.label, eg.courses))

    n_cols = 3
    elec_est_h = 34  # footer line + catalog tag
    if elective_items:
        elec_est_h += 18
        for lbl, clist in elective_items:
            elec_est_h += 18
            rows = (len(clist) + n_cols - 1) // n_cols if clist else 0
            # Keep footer compact if elective list is very long
            elec_est_h += min(rows, 10) * 13.5 + 8
    if prog.footnotes:
        elec_est_h += len(prog.footnotes) * 13 + 8
    elec_est_h = min(elec_est_h, 290)

    graph_bottom_y = PAGE_H - MARGIN_B - elec_est_h - 14
    avail_h = max(260.0, graph_bottom_y - graph_top_y)

    # --- Position DAG tier boxes ---
    n_tiers = len(pg.tiers)
    legend_reserve = 92.0 if n_tiers > 0 else 0.0
    usable_x0 = MARGIN_L + legend_reserve
    usable_w = CONTENT_W - legend_reserve

    if n_tiers > 0:
        max_row_len = max(len(r) for r in pg.tiers)
        if max_row_len <= 4:
            box_gap_x = 34.0
        elif max_row_len == 5:
            box_gap_x = 22.0
        elif max_row_len == 6:
            box_gap_x = 14.0
        else:
            box_gap_x = 10.0
        box_w = min(
            float(prog.layout.box_width),
            (usable_w - (max_row_len - 1) * box_gap_x) / max(1, max_row_len),
        )
        box_w = max(78.0, box_w)
        box_h = float(prog.layout.box_height)

        tier_gap_y = 46.0
        needed_h = n_tiers * box_h + max(0, n_tiers - 1) * tier_gap_y
        if needed_h > avail_h:
            scale = avail_h / needed_h
            box_h = max(38.0, box_h * scale)
            tier_gap_y = max(22.0, (avail_h - n_tiers * box_h) / max(1, n_tiers - 1))
        elif needed_h < avail_h * 0.72 and n_tiers >= 2:
            # Spread tiers gently so the page feels balanced like QC's template
            tier_gap_y = min(72.0, (avail_h * 0.86 - n_tiers * box_h) / max(1, n_tiers - 1))

        total_graph_h = n_tiers * box_h + max(0, n_tiers - 1) * tier_gap_y
        start_y = graph_top_y + max(0.0, (avail_h - total_graph_h) / 3)

        for t_idx, row in enumerate(pg.tiers):
            row_w = len(row) * box_w + max(0, len(row) - 1) * box_gap_x
            row_x0 = usable_x0 + (usable_w - row_w) / 2
            ry = start_y + t_idx * (box_h + tier_gap_y)
            for c_idx, nid in enumerate(row):
                n = pg.nodes[nid]
                n.w = box_w
                n.h = box_h
                n.x = row_x0 + c_idx * (box_w + box_gap_x)
                n.y = ry

        # Re-adjust max_chars / text slightly if box_w is tight
        if box_w < 116:
            for nid in (x for r in pg.tiers for x in r):
                n = pg.nodes[nid]
                if len(n.lines) >= 2:
                    n.lines = [n.lines[0]] + [
                        (ln[:16] + "…") if len(ln) > 17 else ln for ln in n.lines[1:]
                    ]

    # --- SVG Start + Defs (Arrow markers) ---
    lines.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PAGE_W} {PAGE_H}" '
        f'width="{PAGE_W}" height="{PAGE_H}" role="img" aria-label="{_esc(prog.title)}">'
    )
    lines.append(
        "<defs>"
        '<marker id="arrow-prereq" viewBox="0 0 10 10" refX="8.5" refY="5" '
        'markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto-start-reverse">'
        '<path d="M 0 1.2 L 9 5 L 0 8.8 L 2 5 z" fill="#111"/>'
        "</marker>"
        '<marker id="arrow-ext" viewBox="0 0 10 10" refX="8.5" refY="5" '
        'markerWidth="7.5" markerHeight="7.5" markerUnits="userSpaceOnUse" orient="auto-start-reverse">'
        '<path d="M 0 1.2 L 9 5 L 0 8.8 L 2 5 z" fill="#555"/>'
        "</marker>"
        '<marker id="arrow-coreq" viewBox="0 0 10 10" refX="8.5" refY="5" '
        'markerWidth="8.5" markerHeight="8.5" markerUnits="userSpaceOnUse" orient="auto-start-reverse">'
        '<path d="M 1 1.2 L 9 5 L 1 8.8" fill="none" stroke="#111" stroke-width="1.3" stroke-linejoin="round"/>'
        "</marker>"
        "</defs>"
    )
    lines.append(f'<rect x="0" y="0" width="{PAGE_W}" height="{PAGE_H}" fill="#ffffff"/>')

    # --- Header & Metadata ---
    lines.extend(header_svg)
    lines.extend(meta_svg)

    # --- Edges (drawn underneath boxes) ---
    out_groups: dict[str, list[GraphEdge]] = {}
    in_groups: dict[str, list[GraphEdge]] = {}
    for e in pg.edges:
        out_groups.setdefault(e.src, []).append(e)
        if not (pg.nodes[e.src].tier == pg.nodes[e.dst].tier and pg.nodes[e.src].tier >= 0):
            in_groups.setdefault(e.dst, []).append(e)

    # Sort incoming edges left-to-right by source x so arrowheads never cross unnecessarily
    in_slot_map: dict[tuple[str, str, str], tuple[int, int]] = {}
    for dst_id, ilist in in_groups.items():
        ilist_sorted = sorted(ilist, key=lambda e: pg.nodes[e.src].x)
        for i_idx, e in enumerate(ilist_sorted):
            in_slot_map[(e.src, e.dst, e.kind)] = (i_idx, len(ilist_sorted))

    has_prereq_edge = False
    has_coreq_edge = False
    has_ext_edge = False

    lines.append('<g class="edges">')
    bypass_slot = 0
    used_v_lanes: list[tuple[float, float, float]] = []
    used_h_lanes: list[tuple[float, float, float]] = []
    for src_id, elist in out_groups.items():
        # Sort by destination x so outgoing arrows don't unnecessarily cross
        elist_sorted = sorted(elist, key=lambda e: pg.nodes[e.dst].x)
        for idx, e in enumerate(elist_sorted):
            src = pg.nodes[e.src]
            dst = pg.nodes[e.dst]
            d_idx, d_tot = in_slot_map.get((e.src, e.dst, e.kind), (0, 1))
            d = _edge_path(
                src,
                dst,
                e,
                pg.nodes,
                fan_idx=idx,
                fan_total=len(elist_sorted),
                dst_fan_idx=d_idx,
                dst_fan_total=d_tot,
                channel_slot=bypass_slot,
                used_v_lanes=used_v_lanes,
                used_h_lanes=used_h_lanes,
                extra_obstacles=extra_obstacles,
            )
            if "Q " in d:
                bypass_slot += 1
            attrs = f'class="edge edge-{e.kind}" data-src="{_esc(e.src)}" data-dst="{_esc(e.dst)}"'
            if e.kind == "prereq":
                has_prereq_edge = True
                lines.append(
                    f'  <path d="{d}" fill="none" stroke="#fff" stroke-width="3.6" pointer-events="none"/>'
                )
                lines.append(
                    f'  <path {attrs} d="{d}" fill="none" stroke="#111" '
                    f'stroke-width="1.2" marker-end="url(#arrow-prereq)"/>'
                )
            elif e.kind == "external":
                has_ext_edge = True
                lines.append(
                    f'  <path d="{d}" fill="none" stroke="#fff" stroke-width="3.6" pointer-events="none"/>'
                )
                lines.append(
                    f'  <path {attrs} d="{d}" fill="none" stroke="#555" '
                    f'stroke-width="1.6" stroke-dasharray="8,3,2,3" marker-end="url(#arrow-ext)"/>'
                )
            elif e.kind == "coreq":
                has_coreq_edge = True
                # Double-line look using white inner stroke over thick dark stroke
                lines.append(
                    f'  <g {attrs}>'
                    f'<path d="{d}" fill="none" stroke="#111" stroke-width="3.2" marker-end="url(#arrow-coreq)"/>'
                    f'<path d="{d}" fill="none" stroke="#fff" stroke-width="1.2"/>'
                    f"</g>"
                )
    lines.append("</g>")

    # --- Legend on left margin ---
    if n_tiers > 0:
        leg_x = MARGIN_L
        leg_y = graph_top_y + 18
        lines.append('<g class="legend">')
        if has_prereq_edge or not (has_coreq_edge or has_ext_edge):
            lines.append(
                f'  <text x="{leg_x}" y="{leg_y}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="9.2" fill="#111">Prerequisite</text>'
            )
            lines.append(
                f'  <text x="{leg_x}" y="{leg_y + 11}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="9.2" fill="#111">relation</text>'
            )
            lines.append(
                f'  <line x1="{leg_x + 54}" y1="{leg_y + 8}" x2="{leg_x + 82}" y2="{leg_y + 8}" '
                f'stroke="#111" stroke-width="1.2" marker-end="url(#arrow-prereq)"/>'
            )
            leg_y += 38

        if has_coreq_edge:
            lines.append(
                f'  <text x="{leg_x}" y="{leg_y}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="9.2" fill="#111">Corequisite</text>'
            )
            lines.append(
                f'  <text x="{leg_x}" y="{leg_y + 11}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="9.2" fill="#111">relation</text>'
            )
            lines.append(
                f'  <line x1="{leg_x + 54}" y1="{leg_y + 8}" x2="{leg_x + 82}" y2="{leg_y + 8}" '
                f'stroke="#111" stroke-width="3.2" marker-end="url(#arrow-coreq)"/>'
            )
            lines.append(
                f'  <line x1="{leg_x + 54}" y1="{leg_y + 8}" x2="{leg_x + 82}" y2="{leg_y + 8}" '
                f'stroke="#fff" stroke-width="1.2"/>'
            )
            leg_y += 38

        if has_ext_edge:
            lines.append(
                f'  <text x="{leg_x}" y="{leg_y}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="9.2" fill="#555">External /</text>'
            )
            lines.append(
                f'  <text x="{leg_x}" y="{leg_y + 11}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="9.2" fill="#555">placement</text>'
            )
            lines.append(
                f'  <line x1="{leg_x + 54}" y1="{leg_y + 8}" x2="{leg_x + 82}" y2="{leg_y + 8}" '
                f'stroke="#555" stroke-width="1.6" stroke-dasharray="6,2,1.5,2" marker-end="url(#arrow-ext)"/>'
            )
        lines.append("</g>")

    # --- Course Boxes ---
    lines.append('<g class="nodes">')
    for nid, n in pg.nodes.items():
        if n.kind == "external" and n.tier < 0:
            lines.extend(_render_box(n, interactive=interactive))
    for row in pg.tiers:
        for nid in row:
            lines.extend(_render_box(pg.nodes[nid], interactive=interactive))
    lines.append("</g>")

    # --- Electives Footer ---
    fy = graph_bottom_y + 12
    if elective_items:
        lines.append(
            f'<line x1="{MARGIN_L}" y1="{fy - 6}" x2="{PAGE_W - MARGIN_R}" y2="{fy - 6}" '
            f'stroke="#bbb" stroke-width="0.6"/>'
        )
        col_w = CONTENT_W / n_cols
        for eg_idx, eg in enumerate(prog.electives):
            if fy > PAGE_H - MARGIN_B - 40:
                break
            is_elec_page = prog.id.endswith("-electives")
            suffix_html = (
                ""
                if is_elec_page
                else ' <tspan font-weight="400" font-size="9.8" fill="#444">(consult LCM Catalog for details)</tspan>'
            )
            lines.append(
                f'<text x="{MARGIN_L}" y="{fy + 10}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="11.2" font-weight="600" fill="#111">'
                f"{_esc(eg.label)}{suffix_html}"
                f"</text>"
            )
            fy += 17
            clist = eg.courses
            if clist:
                n_rows = (len(clist) + n_cols - 1) // n_cols
                max_rows = max(1, int((PAGE_H - MARGIN_B - 38 - fy) // 13.0))
                show_rows = min(n_rows, max_rows)
                for r in range(show_rows):
                    for c_i in range(n_cols):
                        idx = c_i * n_rows + r
                        if idx >= len(clist):
                            continue
                        code = clist[idx]
                        co = courses.get(code)
                        if co:
                            title = co.short_title or co.title
                            tag = _direct_req_tag(co)
                            # Keep total line width comfortably inside one 3-column slot (~44 chars)
                            base_prefix = f"{code} — "
                            max_t = max(10, 44 - len(base_prefix) - len(tag)) if tag else 32
                            if len(title) > max_t:
                                title = title[: max_t - 1].rstrip() + "…"
                            label = f"{base_prefix}{title}"
                        else:
                            label = code
                            tag = ""
                        lx = MARGIN_L + c_i * col_w
                        if tag:
                            lines.append(
                                f'<text x="{lx:.1f}" y="{fy + 8:.1f}" font-family="Times New Roman, Georgia, serif" '
                                f'font-size="8.6" fill="#111">{_esc(label)}'
                                f'<tspan fill="#555" font-size="7.4">{_esc(tag)}</tspan></text>'
                            )
                        else:
                            lines.append(
                                f'<text x="{lx:.1f}" y="{fy + 8:.1f}" font-family="Times New Roman, Georgia, serif" '
                                f'font-size="9.0" fill="#111">{_esc(label)}</text>'
                            )
                    fy += 12.6
                if show_rows < n_rows:
                    rem = len(clist) - show_rows * n_cols
                    lines.append(
                        f'<text x="{MARGIN_L}" y="{fy + 8:.1f}" font-family="Times New Roman, Georgia, serif" '
                        f'font-size="8.8" font-style="italic" fill="#555">…and {rem} additional approved elective(s).</text>'
                    )
                    fy += 12
                fy += 6

    # Footnotes
    if prog.footnotes:
        for fn in prog.footnotes[:3]:
            if fy > PAGE_H - MARGIN_B - 20:
                break
            lines.append(
                f'<text x="{MARGIN_L}" y="{fy + 8:.1f}" font-family="Times New Roman, Georgia, serif" '
                f'font-size="8.8" fill="#333">{_esc(fn)}</text>'
            )
            fy += 11.5

    # Bottom-right catalog source tag (matching QC's "——— http://www.cs.qc.cuny.edu")
    foot_y = PAGE_H - MARGIN_B + 8
    src_text = f"{prog.source} · lcm.touro.edu"
    src_w = len(src_text) * 5.2
    lines.append(
        f'<line x1="{PAGE_W - MARGIN_R - src_w - 42:.1f}" y1="{foot_y - 3:.1f}" '
        f'x2="{PAGE_W - MARGIN_R - src_w - 8:.1f}" y2="{foot_y - 3:.1f}" '
        f'stroke="#111" stroke-width="0.9"/>'
    )
    lines.append(
        f'<text x="{PAGE_W - MARGIN_R}" y="{foot_y:.1f}" text-anchor="end" '
        f'font-family="Times New Roman, Georgia, serif" font-size="9.8" fill="#111">{_esc(src_text)}</text>'
    )

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def write_svg(svg_content: str, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg_content, encoding="utf-8")
