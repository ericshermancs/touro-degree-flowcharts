(() => {
  const STORAGE_KEY = "lcm_completed_courses_v1";
  let DATA = null;
  let currentProgram = null;
  let currentPage = "required"; // "required" | "electives"
  let selectedNodeId = null;
  let currentDetailCode = null;
  let detailHistory = [];
  let activeFilter = "all";
  let zoom = 1;
  let completed = new Set(JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]"));

  const $ = (id) => document.getElementById(id);

  const saveCompleted = () => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify([...completed]));
  };

  function shortTitle(t) {
    return t.replace(" Departmental Requirements", "").replace(" Requirements", "");
  }

  function renderProgramList() {
    const q = $("search-input").value.trim().toLowerCase();
    const list = $("program-list");
    list.innerHTML = "";

    const groups = [
      { key: "core", label: "Core Requirements" },
      { key: "major", label: "Majors" },
      { key: "honors", label: "Honors Tracks" },
      { key: "minor", label: "Minors" },
    ];

    for (const g of groups) {
      if (activeFilter !== "all" && activeFilter !== g.key) continue;
      const items = DATA.programs.filter((p) => {
        if (p.program_type !== g.key) return false;
        if (!q) return true;
        return (
          p.title.toLowerCase().includes(q) ||
          p.degree_code.toLowerCase().includes(q) ||
          p.department.toLowerCase().includes(q)
        );
      });
      if (!items.length) continue;

      const label = document.createElement("div");
      label.className = "group-label";
      label.textContent = `${g.label} (${items.length})`;
      list.appendChild(label);

      for (const p of items) {
        const btn = document.createElement("button");
        btn.className = "prog-item" + (currentProgram?.id === p.id ? " active" : "");
        btn.innerHTML = `
          <div class="prog-item-top">
            <span class="prog-name">${shortTitle(p.title)}</span>
            <span class="prog-code">${p.degree_code}</span>
          </div>
          <div class="prog-meta">${p.department}${p.total_credits ? ` · ${p.total_credits} cr` : ""}</div>
        `;
        btn.addEventListener("click", () => selectProgram(p.id));
        list.appendChild(btn);
      }
    }
  }

  function updateProgressBar() {
    if (!currentProgram) return;
    const reqSet = new Set(currentProgram.required_codes || []);
    if (reqSet.size === 0) {
      $("progress-wrap").hidden = true;
      return;
    }
    const doneCount = [...reqSet].filter((c) => completed.has(c)).length;
    const pct = Math.round((doneCount / reqSet.size) * 100);
    $("progress-wrap").hidden = false;
    $("progress-label").textContent = `Completed: ${doneCount} / ${reqSet.size} required courses (${pct}%)`;
    $("progress-fill").style.width = `${pct}%`;
  }

  function applyInteractiveStyles() {
    const svg = $("svg-stage").querySelector("svg");
    if (!svg) return;
    const on = $("color-mode-toggle").checked;
    svg.classList.toggle("interactive-on", on);

    const nodes = [...svg.querySelectorAll(".node")];
    const edges = [...svg.querySelectorAll(".edge")];

    nodes.forEach((n) => n.classList.remove("is-done", "is-selected", "is-prereq", "is-unlock", "is-coreq", "is-dimmed"));
    edges.forEach((e) => e.classList.remove("is-prereq", "is-unlock", "is-coreq", "is-dimmed"));

    if (!on) return;

    // Mark completed courses
    nodes.forEach((n) => {
      const codes = (n.dataset.codes || "").split(",").filter(Boolean);
      if (codes.some((c) => completed.has(c))) n.classList.add("is-done");
    });

    if (!selectedNodeId) return;

    // Build adjacency from rendered edges
    const parents = {};
    const children = {};
    const coreqs = {};
    edges.forEach((e) => {
      const s = e.dataset.src;
      const d = e.dataset.dst;
      if (e.classList.contains("edge-coreq")) {
        (coreqs[s] ||= new Set()).add(d);
        (coreqs[d] ||= new Set()).add(s);
      } else {
        (parents[d] ||= new Set()).add(s);
        (children[s] ||= new Set()).add(d);
      }
    });

    const walk = (start, map) => {
      const seen = new Set();
      const stack = [...(map[start] || [])];
      while (stack.length) {
        const cur = stack.pop();
        if (seen.has(cur) || cur === start) continue;
        seen.add(cur);
        for (const nxt of map[cur] || []) stack.push(nxt);
      }
      return seen;
    };

    const up = walk(selectedNodeId, parents);
    const down = walk(selectedNodeId, children);
    const co = coreqs[selectedNodeId] || new Set();
    const active = new Set([selectedNodeId, ...up, ...down, ...co]);

    nodes.forEach((n) => {
      const id = n.dataset.nodeId;
      if (id === selectedNodeId) n.classList.add("is-selected");
      else if (up.has(id)) n.classList.add("is-prereq");
      else if (down.has(id)) n.classList.add("is-unlock");
      else if (co.has(id)) n.classList.add("is-coreq");
      else n.classList.add("is-dimmed");
    });

    edges.forEach((e) => {
      const s = e.dataset.src;
      const d = e.dataset.dst;
      if ((s === selectedNodeId || up.has(s)) && (d === selectedNodeId || up.has(d)) && !e.classList.contains("edge-coreq")) {
        e.classList.add("is-prereq");
      } else if ((s === selectedNodeId || down.has(s)) && down.has(d) && !e.classList.contains("edge-coreq")) {
        e.classList.add("is-unlock");
      } else if (e.classList.contains("edge-coreq") && (s === selectedNodeId || d === selectedNodeId)) {
        e.classList.add("is-coreq");
      } else if (!active.has(s) || !active.has(d)) {
        e.classList.add("is-dimmed");
      }
    });
  }

  const setSidebarOpen = (open) => {
    const sb = $("sidebar");
    const bd = $("sidebar-backdrop");
    if (!sb || !bd) return;
    sb.classList.toggle("is-open", open);
    bd.hidden = !open;
  };

  const setDetailOpen = (open) => {
    const dd = $("detail-drawer");
    if (!dd) return;
    dd.classList.toggle("is-open", open);
    dd.style.transform = "";
    if (!open) dd.style.height = "";
  };

  function renderReqLinks(container, rawText, codes) {
    container.innerHTML = "";
    const valid = (codes || []).filter((c) => DATA.courses[c]);
    if (!valid.length) {
      container.textContent = rawText || "None";
      return;
    }
    const chipWrap = document.createElement("div");
    chipWrap.className = "chip-list";
    for (const code of valid) {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "chip" + (completed.has(code) ? " is-done" : "");
      chip.dataset.code = code;
      chip.textContent = code;
      chip.title = DATA.courses[code].title;
      chip.addEventListener("click", () => showCourseDetail(code, { pushHistory: true }));
      chipWrap.appendChild(chip);
    }
    container.appendChild(chipWrap);
    if (rawText && rawText !== valid.join(", ")) {
      const note = document.createElement("div");
      note.className = "detail-meta";
      note.style.marginTop = "4px";
      note.style.marginBottom = "0";
      note.textContent = rawText;
      container.appendChild(note);
    }
  }

  function showCourseDetail(code, { pushHistory = false, fromBack = false } = {}) {
    const c = DATA.courses[code];
    if (!c) return;
    if (pushHistory && currentDetailCode && currentDetailCode !== code) {
      detailHistory.push(currentDetailCode);
    } else if (!fromBack && !pushHistory) {
      detailHistory = [];
    }
    currentDetailCode = code;

    const backBtn = $("detail-back");
    if (backBtn) backBtn.hidden = detailHistory.length === 0;

    // Sync highlight in the currently visible SVG when clicking a chip or prereq link
    const matchNodeId = findNodeIdForCode(code);
    if (matchNodeId) {
      selectedNodeId = matchNodeId;
      const nodeEl = $("svg-stage").querySelector(`.node[data-node-id="${CSS.escape(matchNodeId)}"]`);
      nodeEl?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
    } else {
      selectedNodeId = null;
    }
    applyInteractiveStyles();
    updateElectiveChipStates();

    $("detail-empty").hidden = true;
    $("detail-content").hidden = false;
    setDetailOpen(true);
    $("detail-code").textContent = c.code;
    $("detail-offering").textContent = c.offering || "Varies";
    $("detail-title").textContent = c.title;
    $("detail-credits").textContent = `${c.credits} credit${c.credits === 1 ? "" : "s"} · ${c.department}${c.catalog_page ? ` · Catalog p.${c.catalog_page}` : ""}`;
    $("detail-desc").textContent = c.description || "No description available.";
    renderReqLinks($("detail-prereqs"), c.prereq_raw, c.prereq_codes);
    renderReqLinks($("detail-coreqs"), c.coreq_raw, c.coreq_codes);

    const cb = $("detail-completed");
    cb.checked = completed.has(code);
    cb.onchange = () => {
      if (cb.checked) completed.add(code);
      else completed.delete(code);
      saveCompleted();
      updateProgressBar();
      updateElectiveChipStates();
      applyInteractiveStyles();
      document.querySelectorAll("#detail-prereqs .chip, #detail-coreqs .chip").forEach((ch) => {
        ch.classList.toggle("is-done", completed.has(ch.dataset.code));
      });
    };

    const wrap = $("detail-programs");
    wrap.innerHTML = "";
    const progs = c.programs || [];
    $("detail-programs-wrap").hidden = progs.length === 0;
    for (const pr of progs) {
      const chip = document.createElement("button");
      chip.className = "chip";
      chip.textContent = `${pr.degree_code} (${pr.role})`;
      chip.onclick = () => selectProgram(pr.id);
      wrap.appendChild(chip);
    }
  }

  function findNodeIdForCode(code) {
    const svg = $("svg-stage").querySelector("svg");
    if (!svg || !code) return null;
    for (const n of svg.querySelectorAll(".node")) {
      const codes = (n.dataset.codes || "").split(",").filter(Boolean);
      if (codes.includes(code)) return n.dataset.nodeId;
    }
    return null;
  }

  function updateElectiveChipStates() {
    const activeCodes = new Set();
    if (selectedNodeId) {
      const svg = $("svg-stage").querySelector("svg");
      const node = svg?.querySelector(`.node[data-node-id="${CSS.escape(selectedNodeId)}"]`);
      if (node) {
        (node.dataset.codes || "").split(",").filter(Boolean).forEach((c) => activeCodes.add(c));
      }
    }
    document.querySelectorAll("#elective-chips .chip").forEach((chip) => {
      const code = chip.dataset.code;
      chip.classList.toggle("is-done", Boolean(code && completed.has(code)));
      chip.classList.toggle("is-selected", Boolean(code && (activeCodes.has(code) || currentDetailCode === code)));
    });
  }

  function renderElectiveChips(prog) {
    const bar = $("elective-chips-bar");
    const wrap = $("elective-chips");
    if (!bar || !wrap) return;
    wrap.innerHTML = "";
    const codes = [];
    const seen = new Set();
    for (const eg of prog.elective_groups || []) {
      for (const c of eg.courses || []) {
        if (!seen.has(c)) {
          seen.add(c);
          codes.push(c);
        }
      }
    }
    if (!codes.length) {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    for (const code of codes) {
      const co = DATA.courses[code];
      const chip = document.createElement("button");
      chip.className = "chip" + (completed.has(code) ? " is-done" : "");
      chip.dataset.code = code;
      chip.type = "button";
      const tag = co && (co.prereq_codes.length || co.coreq_codes.length)
        ? ` (${[...co.prereq_codes.slice(0, 1)].join("")}${co.prereq_codes.length > 1 ? "+" : ""})`
        : "";
      chip.textContent = `${code}${tag}`;
      chip.title = co ? `${co.title} — click for prereqs/coreqs` : code;
      chip.addEventListener("click", () => {
        if (currentDetailCode === code && $("detail-drawer")?.classList.contains("is-open")) {
          selectedNodeId = null;
          currentDetailCode = null;
          detailHistory = [];
          $("detail-empty").hidden = false;
          $("detail-content").hidden = true;
          setDetailOpen(false);
          applyInteractiveStyles();
          updateElectiveChipStates();
        } else {
          showCourseDetail(code);
        }
      });
      wrap.appendChild(chip);
    }
  }

  async function loadCurrentSvg() {
    if (!currentProgram) return;
    selectedNodeId = null;
    const useElec = currentPage === "electives" && currentProgram.electives_svg_url;
    const url = useElec ? currentProgram.electives_svg_url : currentProgram.svg_url;
    $("download-svg").href = url;
    $("download-svg").download = useElec ? `${currentProgram.id}-electives.svg` : `${currentProgram.id}.svg`;
    $("view-required")?.classList.toggle("active", !useElec);
    $("view-electives")?.classList.toggle("active", Boolean(useElec));

    const stage = $("svg-stage");
    stage.innerHTML = `<div class="loading">Loading flowchart…</div>`;
    const resp = await fetch(url);
    const svgText = await resp.text();
    stage.innerHTML = svgText;

    const svg = stage.querySelector("svg");
    if (svg) {
      applyZoom();
      svg.querySelectorAll(".node").forEach((n) => {
        n.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const nid = n.dataset.nodeId;
          selectedNodeId = selectedNodeId === nid ? null : nid;
          const codes = (n.dataset.codes || "").split(",").filter(Boolean);
          if (selectedNodeId && codes.length) showCourseDetail(codes[0]);
          else {
            $("detail-empty").hidden = false;
            $("detail-content").hidden = true;
            setDetailOpen(false);
          }
          applyInteractiveStyles();
        });
      });
      svg.addEventListener("click", () => {
        selectedNodeId = null;
        currentDetailCode = null;
        detailHistory = [];
        setDetailOpen(false);
        applyInteractiveStyles();
        updateElectiveChipStates();
      });
    }
    applyInteractiveStyles();
  }

  async function selectProgram(id) {
    const prog = DATA.programs.find((p) => p.id === id);
    if (!prog) return;
    currentProgram = prog;
    currentPage = "required";
    selectedNodeId = null;
    location.hash = id;

    $("current-code").textContent = prog.degree_code;
    $("current-title").textContent = shortTitle(prog.title);
    $("download-pdf").href = prog.pdf_url || "#";
    $("download-pdf").style.display = prog.pdf_url ? "" : "none";

    const sw = $("page-switch");
    if (sw) sw.hidden = !prog.electives_svg_url;

    $("detail-empty").hidden = false;
    $("detail-content").hidden = true;
    currentDetailCode = null;
    detailHistory = [];
    setDetailOpen(false);
    setSidebarOpen(false);

    renderProgramList();
    updateProgressBar();
    renderElectiveChips(prog);
    await loadCurrentSvg();
  }

  function getBaseSvgWidth() {
    const stage = $("svg-stage");
    if (!stage) return 816;
    return Math.max(280, Math.min(816, stage.clientWidth - 24));
  }

  function applyZoom() {
    const stage = $("svg-stage");
    const svg = stage?.querySelector("svg");
    if (!svg) return;
    const w = Math.round(getBaseSvgWidth() * zoom);
    svg.style.width = `${w}px`;
    svg.style.height = "auto";
    svg.style.transform = "";
    // Left-align when wider than viewport so left edge is always scrollable
    stage.style.justifyContent = w > stage.clientWidth - 20 ? "flex-start" : "center";
  }

  function setZoom(val, clientX = null, clientY = null) {
    const stage = $("svg-stage");
    const svg = stage?.querySelector("svg");
    const oldZoom = zoom;
    const nextZoom = Math.max(0.5, Math.min(3.0, Math.round(val * 100) / 100));
    if (!stage || !svg || nextZoom === oldZoom) {
      zoom = nextZoom;
      applyZoom();
      $("zoom-reset").textContent = `${Math.round(zoom * 100)}%`;
      return;
    }

    // Anchor around the pinch midpoint (or viewport center for +/- buttons)
    const stageRect = stage.getBoundingClientRect();
    const svgRectBefore = svg.getBoundingClientRect();
    const anchorX = clientX !== null ? clientX : stageRect.left + stageRect.width / 2;
    const anchorY = clientY !== null ? clientY : stageRect.top + stageRect.height / 2;

    // Fractional position inside the SVG under the anchor point before zooming
    const fracX = (anchorX - svgRectBefore.left) / Math.max(1, svgRectBefore.width);
    const fracY = (anchorY - svgRectBefore.top) / Math.max(1, svgRectBefore.height);

    zoom = nextZoom;
    applyZoom();
    $("zoom-reset").textContent = `${Math.round(zoom * 100)}%`;

    // Reposition scroll so that exact fractional SVG point stays under the anchor
    const svgRectAfter = svg.getBoundingClientRect();
    const targetScreenX = svgRectAfter.left + fracX * svgRectAfter.width;
    const targetScreenY = svgRectAfter.top + fracY * svgRectAfter.height;
    stage.scrollLeft += targetScreenX - anchorX;
    stage.scrollTop += targetScreenY - anchorY;
  }

  function setupPinchZoom() {
    const stage = $("svg-stage");
    if (!stage) return;
    const pointers = new Map();
    let pinchStartDist = 0;
    let pinchStartZoom = 1;

    const getPinchMetrics = () => {
      const [a, b] = [...pointers.values()];
      return {
        dist: Math.hypot(a.x - b.x, a.y - b.y),
        midX: (a.x + b.x) / 2,
        midY: (a.y + b.y) / 2,
      };
    };

    stage.addEventListener("pointerdown", (ev) => {
      if (ev.pointerType !== "touch") return;
      pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (pointers.size === 2) {
        pinchStartDist = getPinchMetrics().dist;
        pinchStartZoom = zoom;
      }
    });

    stage.addEventListener("pointermove", (ev) => {
      if (!pointers.has(ev.pointerId)) return;
      pointers.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
      if (pointers.size === 2 && pinchStartDist > 0) {
        ev.preventDefault();
        const { dist, midX, midY } = getPinchMetrics();
        setZoom(pinchStartZoom * (dist / pinchStartDist), midX, midY);
      }
    }, { passive: false });

    const endPtr = (ev) => {
      pointers.delete(ev.pointerId);
      if (pointers.size < 2) pinchStartDist = 0;
    };
    stage.addEventListener("pointerup", endPtr);
    stage.addEventListener("pointercancel", endPtr);

    window.addEventListener("resize", () => applyZoom());
  }

  async function init() {
    const resp = await fetch("data.json");
    DATA = await resp.json();
    $("meta-summary").textContent = `${DATA.meta.school ? DATA.meta.school + " · " : ""}${DATA.meta.program_count} programs · ${DATA.meta.course_count} courses`;

    if (DATA.meta.booklet_url) {
      $("booklet-link").href = DATA.meta.booklet_url;
      $("booklet-link").hidden = false;
    }

    $("search-input").addEventListener("input", renderProgramList);
    document.querySelectorAll(".tab").forEach((t) => {
      t.addEventListener("click", () => {
        document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
        t.classList.add("active");
        activeFilter = t.dataset.filter;
        renderProgramList();
      });
    });

    $("color-mode-toggle").addEventListener("change", applyInteractiveStyles);
    $("menu-toggle")?.addEventListener("click", () => setSidebarOpen(true));
    $("sidebar-close")?.addEventListener("click", () => setSidebarOpen(false));
    $("sidebar-backdrop")?.addEventListener("click", () => setSidebarOpen(false));
    $("detail-close")?.addEventListener("click", () => {
      selectedNodeId = null;
      currentDetailCode = null;
      detailHistory = [];
      setDetailOpen(false);
      applyInteractiveStyles();
    });
    $("detail-back")?.addEventListener("click", () => {
      const prev = detailHistory.pop();
      if (prev) showCourseDetail(prev, { fromBack: true });
    });

    // Mobile drag handle: drag up to expand, down to shrink; dismiss only when
    // the "Mark course as completed" button drops below the viewport OR on a fast downward flick.
    const handle = $("detail-handle");
    const drawer = $("detail-drawer");
    if (handle && drawer) {
      let dragging = false;
      let startY = 0;
      let startH = 0;
      let lastY = 0;
      let prevY = 0;
      let prevT = 0;
      let velocityY = 0; // positive = moving downward (px/ms)

      handle.addEventListener("pointerdown", (ev) => {
        if (!drawer.classList.contains("is-open")) return;
        dragging = true;
        startY = ev.clientY;
        lastY = ev.clientY;
        prevY = ev.clientY;
        prevT = performance.now();
        velocityY = 0;
        startH = drawer.getBoundingClientRect().height;
        drawer.classList.add("is-dragging");
        handle.setPointerCapture(ev.pointerId);
      });

      handle.addEventListener("pointermove", (ev) => {
        if (!dragging) return;
        const now = performance.now();
        const dt = now - prevT;
        if (dt > 0) {
          // Smooth instantaneous downward velocity (px/ms)
          const instV = (ev.clientY - prevY) / dt;
          velocityY = velocityY * 0.4 + instV * 0.6;
          prevY = ev.clientY;
          prevT = now;
        }
        lastY = ev.clientY;
        const delta = startY - ev.clientY; // positive = drag up (taller)
        const vh = window.innerHeight;
        const nextH = startH + delta;
        if (nextH < 96) {
          drawer.style.height = "96px";
          drawer.style.transform = `translateY(${Math.max(0, 96 - nextH)}px)`;
        } else {
          drawer.style.transform = "";
          drawer.style.height = `${Math.min(vh * 0.9, nextH)}px`;
        }
      });

      const endDrag = () => {
        if (!dragging) return;
        dragging = false;
        drawer.classList.remove("is-dragging");
        const delta = startY - lastY;
        const finalH = startH + delta;
        const vh = window.innerHeight;
        const completeBtn = drawer.querySelector(".complete-toggle");
        const btnBelowScreen = completeBtn ? completeBtn.getBoundingClientRect().top >= vh : finalH < 72;
        const fastSwipeDown = delta < -25 && velocityY > 0.75;
        drawer.style.transform = "";
        if (btnBelowScreen || fastSwipeDown) {
          selectedNodeId = null;
          setDetailOpen(false);
          applyInteractiveStyles();
        } else {
          drawer.style.height = `${Math.max(96, Math.min(vh * 0.9, finalH))}px`;
        }
      };

      handle.addEventListener("pointerup", endDrag);
      handle.addEventListener("pointercancel", endDrag);
    }
    $("zoom-in").addEventListener("click", () => setZoom(zoom + 0.15));
    $("zoom-out").addEventListener("click", () => setZoom(zoom - 0.15));
    $("zoom-reset").addEventListener("click", () => setZoom(1));
    $("view-required")?.addEventListener("click", () => {
      if (currentPage !== "required") {
        currentPage = "required";
        loadCurrentSvg();
      }
    });
    $("view-electives")?.addEventListener("click", () => {
      if (currentPage !== "electives" && currentProgram?.electives_svg_url) {
        currentPage = "electives";
        loadCurrentSvg();
      }
    });
    setupPinchZoom();
    $("clear-progress").addEventListener("click", () => {
      completed.clear();
      saveCompleted();
      updateProgressBar();
      updateElectiveChipStates();
      applyInteractiveStyles();
    });

    const hashId = location.hash.replace("#", "");
    const initial = DATA.programs.find((p) => p.id === hashId) || DATA.programs.find((p) => p.id === "cs-bs") || DATA.programs[0];
    if (initial) await selectProgram(initial.id);
    else renderProgramList();
  }

  init();
})();
