"use strict";

const {
    esc: qEsc,
    safeHref: qSafeHref,
    fmtNum: qFmtNum,
    loadInstancesList: qLoadInstancesList,
    niceLogAxis: qNiceLogAxis,
    instanceUrl: qInstanceUrl,
    problemUrl: qProblemUrl,
    statusPill: qStatusPill,
    showError: qShowError,
    initCommon: qInitCommon,
    downloadCsv: qDownloadCsv,
    populateProblemFilter: qPopulateProblemFilter,
} = window.QOBLIB;

// ---------------------------------------------------------------------------
// One page, one selection. The filter bar (search, problem class, status,
// quantum result) drives both the table and the instance map; a problem chip in
// the map's legend sets the same problem filter. The map's own switch
// (formulation) only chooses which model of an instance is drawn.
// ---------------------------------------------------------------------------

let allInstances = [];
let allPoints = [];
let problems = [];
const instanceByKey = new Map(); // "<pid>::<name>" -> table row
const state = { q: "", pid: "", status: "", quantum: "", form: "all", sortKey: "", sortDir: "asc" };

const pad = (id) => String(id || "").padStart(2, "0");

const PROBLEM_COLORS = {
    "01": "#2E6F95",
    "02": "#B85C38",
    "03": "#5D8A66",
    "04": "#7A6EA8",
    "05": "#C58A24",
    "06": "#3F8D7E",
    "07": "#A14F7A",
    "08": "#4E7FB9",
    "09": "#B66A46",
    "10": "#6F9E44",
};

function colorForProblem(problemId) {
    return PROBLEM_COLORS[pad(problemId)] || "#1f6f6c";
}

function prettyModelLabel(label) {
    return String(label || "model").replace(/_/g, " ").replace(/\s+/g, " ").trim();
}

// Every model is one of two kinds: a linear (MIP-type) program, drawn as a
// filled dot, or a quadratic (QUBO-type) one, drawn as a ring.
function formulationOf(point) {
    const text = `${point.model_approach || ""} ${point.model_kind || ""}`.toLowerCase();
    return /quadratic|unconstrained|qubo/.test(text) ? "quadratic" : "linear";
}

// A portfolio point is one λ of a data set; the table lists the data set.
function instanceForPoint(point) {
    const pid = pad(point.problem_id);
    return instanceByKey.get(`${pid}::${point.name}`)
        || instanceByKey.get(`${pid}::${String(point.name).replace(/_l[0-9.eE+-]+$/, "")}`)
        || null;
}

function matchesFilters(row) {
    const q = state.q;
    return (!q || row.name.toLowerCase().includes(q) || row.problem_name.toLowerCase().includes(q))
        && (!state.pid || row.problem_id === state.pid)
        && (!state.status || row.status === state.status)
        && (!state.quantum || (state.quantum === "none" ? !row.quantum : row.quantum === state.quantum));
}

function pointInSelection(point) {
    const row = instanceForPoint(point);
    if (row) return matchesFilters(row);
    // A model with no listed instance: only the filters it can answer apply.
    return !state.status && !state.quantum
        && (!state.pid || pad(point.problem_id) === state.pid)
        && (!state.q || String(point.name).toLowerCase().includes(state.q));
}

// ---------------------------------------------------------------------------
// Instance map
// ---------------------------------------------------------------------------

const NARROW = window.matchMedia("(max-width: 640px)");

// The map is drawn for the width it is shown at, not scaled down: a phone gets
// its own taller plot with fewer, larger tick labels.
function mapLayout() {
    return NARROW.matches
        ? { narrow: true, width: 360, height: 350, margin: { top: 24, right: 12, bottom: 40, left: 42 }, r: 3.2, hit: 10, xMajor: 5, yMajor: 5 }
        : { narrow: false, width: 940, height: 440, margin: { top: 16, right: 18, bottom: 50, left: 64 }, r: 4, hit: 12, xMajor: 8, yMajor: 6 };
}

function formatDensity(v) {
    if (!Number.isFinite(v)) return "-";
    if (v === 0) return "0";
    if (Math.abs(v) < 1e-4) return v.toExponential(2);
    return v.toLocaleString(undefined, { maximumSignificantDigits: 5 });
}

function renderLegend() {
    const root = document.getElementById("mip-chart-legend");
    if (!root) return;
    const withPoints = new Set(allPoints.map((p) => pad(p.problem_id)));
    root.innerHTML = problems
        .filter((p) => withPoints.has(pad(p.id)))
        .map((p) => {
            const pid = pad(p.id);
            const on = state.pid === pid;
            const off = state.pid && !on;
            return `<button type="button" class="imap-chip${on ? " on" : ""}${off ? " off" : ""}" data-pid="${qEsc(pid)}" aria-pressed="${on ? "true" : "false"}" title="${on ? "Show all problem classes" : `Show only ${qEsc(p.name)}`}">
                <span class="imap-chip-dot" style="background:${colorForProblem(pid)}"></span>${qEsc(pid)} ${qEsc(p.name)}
            </button>`;
        })
        .join("");
}

function pointDetails(el) {
    const pid = pad(el.dataset.problem);
    const problem = problems.find((p) => pad(p.id) === pid);
    return {
        name: el.dataset.name || "",
        url: el.dataset.url || "",
        rows: [
            ["Problem", problem ? `${pid} ${problem.name}` : pid],
            ["Model", prettyModelLabel(el.dataset.model)],
            ["Variables", qFmtNum(Number(el.dataset.vars || 0))],
            ["Density", formatDensity(Number(el.dataset.density || 0))],
        ],
    };
}

function detailRowsHtml(rows) {
    return rows
        .map(([k, v]) => `<div class="mip-tooltip-row"><span>${qEsc(k)}</span><strong>${qEsc(v)}</strong></div>`)
        .join("");
}

function renderMap() {
    const root = document.getElementById("mip-chart");
    if (!root) return;
    const points = allPoints.filter((p) => p.num_vars > 0 && p.density > 0);
    if (!points.length) {
        root.innerHTML = '<div class="empty-state" style="margin:1rem">No model metrics found for the current dataset.</div>';
        return;
    }

    const L = mapLayout();
    const { width, height, margin } = L;
    const plotW = width - margin.left - margin.right;
    const plotH = height - margin.top - margin.bottom;
    const log10 = (v) => Math.log(v) / Math.log(10);

    // Tight log axes snapped to nice 1-2-5 bounds, padded ~5% so points and
    // ticks sit inset from the frame.
    const xAxis = qNiceLogAxis(Math.min(...points.map((p) => p.num_vars)), Math.max(...points.map((p) => p.num_vars)), { maxMajor: L.xMajor });
    const yAxis = qNiceLogAxis(Math.min(...points.map((p) => p.density)), Math.max(...points.map((p) => p.density)), { maxMajor: L.yMajor });
    const PAD = 0.05;
    const xSpan = Math.max(1e-12, log10(xAxis.hi) - log10(xAxis.lo));
    const ySpan = Math.max(1e-12, log10(yAxis.hi) - log10(yAxis.lo));
    const xLo = log10(xAxis.lo) - xSpan * PAD;
    const yLo = log10(yAxis.lo) - ySpan * PAD;
    const xPos = (v) => margin.left + ((log10(v) - xLo) / (xSpan * (1 + 2 * PAD))) * plotW;
    const yPos = (v) => margin.top + (1 - (log10(v) - yLo) / (ySpan * (1 + 2 * PAD))) * plotH;
    const f1 = (v) => v.toFixed(1);

    const tick = (v) => {
        const p = Math.round(log10(v));
        const plain = L.narrow ? p >= -2 && p <= 3 : p >= -2 && p <= 4;
        return plain ? qFmtNum(v) : `1e${p}`;
    };
    const bottom = height - margin.bottom;
    const right = width - margin.right;
    const vline = (cls) => (v) => `<line class="${cls}" x1="${f1(xPos(v))}" y1="${margin.top}" x2="${f1(xPos(v))}" y2="${bottom}" />`;
    const hline = (cls) => (v) => `<line class="${cls}" x1="${margin.left}" y1="${f1(yPos(v))}" x2="${right}" y2="${f1(yPos(v))}" />`;
    const grid = (L.narrow ? "" : xAxis.minor.map(vline("mip-grid-minor")).join("") + yAxis.minor.map(hline("mip-grid-minor")).join(""))
        + xAxis.major.map(vline("mip-grid-line")).join("")
        + yAxis.major.map(hline("mip-grid-line")).join("");
    const labels = xAxis.major
        .map((v) => `<text class="mip-axis-tick" text-anchor="middle" x="${f1(xPos(v))}" y="${bottom + 15}">${qEsc(tick(v))}</text>`)
        .join("")
        + yAxis.major
            .map((v) => `<text class="mip-axis-tick" text-anchor="end" x="${margin.left - 7}" y="${f1(yPos(v) + 3.5)}">${qEsc(tick(v))}</text>`)
            .join("");
    // On a phone the y title sits above the axis instead of running up its side.
    const titles = L.narrow
        ? `<text class="mip-axis-label" x="2" y="12">Density (log scale)</text>
           <text class="mip-axis-label" text-anchor="end" x="${right}" y="${height - 6}">Variables (log scale)</text>`
        : `<text class="mip-axis-label" text-anchor="middle" x="${margin.left + plotW / 2}" y="${height - 10}">Number of variables (log scale)</text>
           <text class="mip-axis-label" text-anchor="middle" transform="translate(16 ${margin.top + plotH / 2}) rotate(-90)">Density (log scale)</text>`;

    // Each point is a small visible mark (.mip-dot) under a larger transparent
    // hit circle (.mip-point) that carries the data and the interaction.
    const marks = points
        .map((p, idx) => {
            const pid = pad(p.problem_id);
            const form = formulationOf(p);
            const cx = f1(xPos(p.num_vars));
            const cy = f1(yPos(p.density));
            return `<g class="mip-pt" data-idx="${idx}" data-form="${form}">
                <circle class="mip-dot${form === "quadratic" ? " ring" : ""}" cx="${cx}" cy="${cy}" r="${L.r}" style="--p-fill:${colorForProblem(pid)}"></circle>
                <circle class="mip-point" cx="${cx}" cy="${cy}" r="${L.hit}" tabindex="0" role="link"
                    aria-label="${qEsc(p.name)}, ${qEsc(prettyModelLabel(p.model_approach || p.model_kind))}"
                    data-name="${qEsc(p.name)}" data-problem="${qEsc(pid)}" data-vars="${p.num_vars}" data-density="${p.density}"
                    data-model="${qEsc(p.model_approach || p.model_kind || "model")}" data-url="${qEsc(qInstanceUrl(p.problem_id, p.name))}"></circle>
            </g>`;
        })
        .join("");

    root.innerHTML = `
        <svg class="${L.narrow ? "imap-narrow" : "imap-wide"}" viewBox="0 0 ${width} ${height}" role="group" aria-label="Instance map: model size against density">
            ${grid}
            <line class="mip-axis-line" x1="${margin.left}" y1="${bottom}" x2="${right}" y2="${bottom}" />
            <line class="mip-axis-line" x1="${margin.left}" y1="${margin.top}" x2="${margin.left}" y2="${bottom}" />
            ${labels}
            ${titles}
            <g id="imap-points">${marks}</g>
        </svg>
        <div class="mip-tooltip" id="mip-tooltip" hidden></div>`;
    root.dataset.layout = L.narrow ? "narrow" : "wide";
    root._points = points;

    wireMap(root);
    updateMap();
}

function wireMap(root) {
    const tooltip = root.querySelector("#mip-tooltip");
    const svg = root.querySelector("svg");
    const picked = document.getElementById("imap-picked");
    let lastPointer = "mouse";
    root.addEventListener("pointerdown", (ev) => { lastPointer = ev.pointerType || "mouse"; }, true);

    const setActive = (el) => {
        root.querySelectorAll(".mip-dot.active").forEach((d) => d.classList.remove("active"));
        el?.previousElementSibling?.classList.add("active");
    };

    // The tooltip floats next to the point, on whichever side has room.
    const showTooltip = (el) => {
        const d = pointDetails(el);
        tooltip.innerHTML = `<div class="mip-tooltip-title">${qEsc(d.name)}</div>${detailRowsHtml(d.rows)}`;
        tooltip.hidden = false;
        const box = svg.getBoundingClientRect();
        const wrap = root.getBoundingClientRect();
        const vb = svg.viewBox.baseVal;
        const x = box.left - wrap.left + (Number(el.getAttribute("cx")) / vb.width) * box.width;
        const y = box.top - wrap.top + (Number(el.getAttribute("cy")) / vb.height) * box.height;
        const w = tooltip.offsetWidth;
        const h = tooltip.offsetHeight;
        const left = x + 14 + w > wrap.width ? x - 14 - w : x + 14;
        const top = y - 14 - h < 0 ? y + 14 : y - 14 - h;
        tooltip.style.left = `${Math.max(4, left)}px`;
        tooltip.style.top = `${Math.max(4, top)}px`;
    };
    const hideTooltip = () => { tooltip.hidden = true; };

    // A finger has no hover: a tap picks the point and shows it under the map,
    // with a link, instead of leaving the page.
    const pick = (el) => {
        const d = pointDetails(el);
        setActive(el);
        picked.hidden = false;
        picked.innerHTML = `
            <div class="imap-picked-head">
                <span class="mip-tooltip-title">${qEsc(d.name)}</span>
                <a class="btn btn-ghost btn-sm" href="${qSafeHref(d.url)}">Open instance</a>
            </div>
            ${detailRowsHtml(d.rows)}`;
    };

    root.querySelectorAll(".mip-point").forEach((el) => {
        el.addEventListener("mouseenter", () => { setActive(el); showTooltip(el); });
        el.addEventListener("mouseleave", () => { setActive(null); hideTooltip(); });
        el.addEventListener("focus", () => { setActive(el); showTooltip(el); });
        el.addEventListener("blur", hideTooltip);
        el.addEventListener("click", () => {
            if (lastPointer === "touch" || lastPointer === "pen") {
                hideTooltip();
                pick(el);
            } else if (el.dataset.url) {
                window.location.href = el.dataset.url;
            }
        });
        el.addEventListener("keydown", (ev) => {
            if ((ev.key === "Enter" || ev.key === " ") && el.dataset.url) {
                ev.preventDefault();
                window.location.href = el.dataset.url;
            }
        });
    });
}

// Apply the current selection to the drawn points: the formulation switch hides
// the other kind of model, the filters fade everything outside the selection
// (kept as grey context) and bring the selected points to the front.
function updateMap() {
    const root = document.getElementById("mip-chart");
    const layer = root?.querySelector("#imap-points");
    if (!layer) return;
    const points = root._points || [];
    const front = [];
    layer.querySelectorAll(".mip-pt").forEach((g) => {
        const point = points[Number(g.dataset.idx)];
        const hidden = state.form !== "all" && g.dataset.form !== state.form;
        const dim = !hidden && !pointInSelection(point);
        g.classList.toggle("hidden", hidden);
        g.classList.toggle("dim", dim);
        g.querySelector(".mip-point").tabIndex = hidden || dim ? -1 : 0;
        if (!hidden && !dim) front.push(g);
    });
    if (front.length !== layer.childElementCount) layer.append(...front);
}

// ---------------------------------------------------------------------------
// Table
// ---------------------------------------------------------------------------

const STATUS_ORDER = { optimal: 0, solved: 0, best_known: 1, open: 2 };
const QUANTUM_ORDER = { matched: 0, feasible: 1 };
const numOrNull = (v) => (v == null || v === "" || !Number.isFinite(Number(v)) ? null : Number(v));

// The default order: problem class, then model size, then name.
function compareDefault(a, b) {
    if (a.problem_id !== b.problem_id) return a.problem_id < b.problem_id ? -1 : 1;
    const av = numOrNull(a.vars);
    const bv = numOrNull(b.vars);
    if (av !== bv) {
        if (av == null) return 1;
        if (bv == null) return -1;
        return av - bv;
    }
    return a.name.localeCompare(b.name, undefined, { numeric: true });
}

function sortValue(row, key) {
    switch (key) {
        case "name": return row.name;
        case "problem": return row.problem_id;
        case "vars": return numOrNull(row.vars);
        case "best": return numOrNull(row.best_value ?? row.bkv);
        case "status": return STATUS_ORDER[row.status] ?? 9;
        case "quantum": return QUANTUM_ORDER[row.quantum] ?? null;
        default: return null;
    }
}

// The whole filtered list is sorted, not just the rows on screen; a missing
// value goes to the end whichever way the column is sorted.
function getFilteredInstances() {
    const rows = allInstances.filter(matchesFilters);
    const key = state.sortKey;
    const sign = state.sortDir === "desc" ? -1 : 1;
    rows.sort((a, b) => {
        if (key) {
            const av = sortValue(a, key);
            const bv = sortValue(b, key);
            if (av == null || bv == null) {
                if (av != null) return -1;
                if (bv != null) return 1;
            } else if (av !== bv) {
                const cmp = typeof av === "number" ? av - bv : String(av).localeCompare(String(bv), undefined, { numeric: true });
                if (cmp) return sign * cmp;
            }
        }
        return compareDefault(a, b);
    });
    return rows;
}

function downloadInstancesCsv() {
    const headers = ["Problem ID", "Problem", "Instance", "Size", "Parameters", "Best objective", "Optimal", "Status", "Quantum", "Source", "Source URL", "Raw URL"];
    const data = getFilteredInstances().map((r) => [
        pad(r.problem_id),
        r.problem_name,
        r.name,
        r.vars ?? "",
        r.metrics_plain || "",
        r.best_value ?? r.bkv ?? "",
        r.best_is_optimal ? "yes" : "",
        r.status,
        r.quantum || "",
        r.best_source_label || r.best_source_type || "",
        r.best_source_url || "",
        r.raw_url || "",
    ]);
    qDownloadCsv("qoblib_instances.csv", headers, data);
}

// How many rows to render at once. The full list is far more DOM than a
// viewport needs; the rest is revealed on demand. Filtering, sorting and the
// CSV always work over the full set.
const INST_PAGE = 100;
let instShown = INST_PAGE;

function quantumCell(reach) {
    if (reach === "matched") {
        return '<span class="q-reach" title="A quantum submission reached the best-known value"><span class="cat-dot q-dot"></span>matched</span>';
    }
    if (reach === "feasible") {
        return '<span class="q-reach q-reach-part" title="A quantum submission found a feasible solution, worse than the best-known value"><span class="cat-dot q-dot q-ring"></span>feasible</span>';
    }
    return "-";
}

function bestCell(r) {
    const v = qFmtNum(r.best_value ?? r.bkv);
    // A portfolio data set has one objective per λ, so no single best value.
    if (v === "-" && r.lambda_count) return `<span class="muted">${qFmtNum(r.lambda_count)} λ</span>`;
    return r.best_is_optimal && v !== "-" ? `<strong>${v}</strong>` : v;
}

function instanceRowHtml(r) {
    return `
                <tr data-export-key="${qEsc(String(r.problem_id) + "::" + r.name)}">
                    <td><a class="rlink mono" href="${qInstanceUrl(r.problem_id, r.name)}">${qEsc(r.name)}</a></td>
                    <td><a class="badge b-type" href="${qProblemUrl(r.problem_id)}">${pad(r.problem_id)}<span class="pb-name"> ${qEsc(r.problem_name)}</span></a></td>
                    <td class="num"${r.metrics_plain ? ` title="${qEsc(r.metrics_plain)}"` : ""}>${r.vars != null ? qFmtNum(r.vars) : "-"}</td>
                    <td class="num">${bestCell(r)}</td>
                    <td>${qStatusPill(r.status)}</td>
                    <td>${quantumCell(r.quantum)}</td>
                    <td>${r.raw_url ? `<a class="dl" href="${qSafeHref(r.raw_url)}" target="_blank" rel="noopener">${/\/tree\//.test(r.raw_url) ? "folder" : "raw"}</a>` : "-"}</td>
                </tr>`;
}

function renderInstances(resetPage = true) {
    const rows = getFilteredInstances();
    if (resetPage) instShown = INST_PAGE;

    const countEl = document.getElementById("i-count");
    if (countEl) {
        const total = allInstances.length;
        countEl.textContent = rows.length === total
            ? `${total.toLocaleString()} instances`
            : `${rows.length.toLocaleString()} of ${total.toLocaleString()} instances`;
    }

    const tbody = document.getElementById("i-tbody");
    if (!tbody) return;
    const page = rows.slice(0, instShown);
    tbody.innerHTML =
        page.map(instanceRowHtml).join("") ||
        '<tr><td colspan="7" class="text-center padded">No instances match the current filters.</td></tr>';

    const moreWrap = document.getElementById("i-more");
    if (moreWrap) {
        const remaining = rows.length - page.length;
        moreWrap.innerHTML = remaining > 0
            ? `<button class="btn btn-ghost btn-sm" type="button" id="i-more-btn">Show ${Math.min(INST_PAGE, remaining).toLocaleString()} more (${remaining.toLocaleString()} hidden)</button>`
            : "";
        document.getElementById("i-more-btn")?.addEventListener("click", () => {
            instShown += INST_PAGE;
            renderInstances(false);
        });
    }
}

// Column headers sort the whole list (see getFilteredInstances). The shared
// table sorter only reorders the rows on screen, so this table opts out of it
// (data-no-sort on every header) and keeps the same look and keys.
function wireSortHeaders() {
    const headers = Array.from(document.querySelectorAll("#instances-table thead th[data-key]"));
    const paint = () => headers.forEach((th) => {
        const active = th.dataset.key === state.sortKey;
        th.textContent = active ? `${th.dataset.label} ${state.sortDir === "asc" ? "▲" : "▼"}` : th.dataset.label;
        th.setAttribute("aria-sort", active ? (state.sortDir === "asc" ? "ascending" : "descending") : "none");
    });
    headers.forEach((th) => {
        th.dataset.label = th.textContent.trim();
        th.tabIndex = 0;
        th.style.cursor = "pointer";
        if (!th.title) th.title = "Click or press Enter to sort";
        const sort = () => {
            state.sortDir = state.sortKey === th.dataset.key && state.sortDir === "asc" ? "desc" : "asc";
            state.sortKey = th.dataset.key;
            paint();
            renderInstances();
        };
        th.addEventListener("click", sort);
        th.addEventListener("keydown", (ev) => {
            if (ev.key === "Enter" || ev.key === " ") {
                ev.preventDefault();
                sort();
            }
        });
    });
    paint();
}

// ---------------------------------------------------------------------------
// Filters
// ---------------------------------------------------------------------------

const FILTER_PARAMS = [["q", "i-search"], ["pid", "i-prob", "problem"], ["status", "i-status"], ["quantum", "i-quantum"]];

function readFilters() {
    state.q = (document.getElementById("i-search")?.value || "").trim().toLowerCase();
    state.pid = document.getElementById("i-prob")?.value || "";
    state.status = document.getElementById("i-status")?.value || "";
    state.quantum = document.getElementById("i-quantum")?.value || "";
}

// Keep the selection in the address so a filtered view can be linked to.
function writeUrl() {
    const params = new URLSearchParams();
    FILTER_PARAMS.forEach(([key, , name]) => {
        if (state[key]) params.set(name || key, state[key]);
    });
    const query = params.toString();
    history.replaceState(null, "", `${location.pathname}${query ? `?${query}` : ""}${location.hash}`);
}

function applyUrl() {
    const params = new URLSearchParams(location.search);
    FILTER_PARAMS.forEach(([key, id, name]) => {
        const el = document.getElementById(id);
        const value = params.get(name || key);
        if (!el || value == null) return;
        el.value = key === "pid" ? pad(value) : value;
    });
}

function applyFilters() {
    readFilters();
    writeUrl();
    renderLegend();
    updateMap();
    renderInstances();
}

function wireControls() {
    document.getElementById("i-search")?.addEventListener("input", applyFilters);
    ["i-prob", "i-status", "i-quantum"].forEach((id) => document.getElementById(id)?.addEventListener("change", applyFilters));
    document.getElementById("i-download")?.addEventListener("click", downloadInstancesCsv);

    // A legend chip is the problem filter by another name.
    document.getElementById("mip-chart-legend")?.addEventListener("click", (ev) => {
        const chip = ev.target.closest(".imap-chip");
        const select = document.getElementById("i-prob");
        if (!chip || !select) return;
        select.value = select.value === chip.dataset.pid ? "" : chip.dataset.pid;
        applyFilters();
    });

    document.getElementById("imap-form")?.addEventListener("click", (ev) => {
        const btn = ev.target.closest(".seg-btn[data-form]");
        if (!btn) return;
        state.form = btn.dataset.form;
        btn.parentElement.querySelectorAll(".seg-btn").forEach((b) => {
            b.classList.toggle("on", b === btn);
            b.setAttribute("aria-pressed", b === btn ? "true" : "false");
        });
        updateMap();
    });

    // On a phone the map starts folded away behind this button.
    const card = document.getElementById("mip-chart-card");
    const toggle = document.getElementById("imap-toggle");
    toggle?.addEventListener("click", () => {
        const open = card.classList.toggle("is-open");
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
        toggle.textContent = open ? "Hide instance map" : "Show instance map";
    });

    // Crossing the phone breakpoint redraws the map for the new width.
    NARROW.addEventListener("change", () => {
        document.getElementById("imap-picked").hidden = true;
        renderMap();
    });
}

async function initInstancesPage() {
    qInitCommon();
    try {
        // One aggregated, trimmed request (data/instances.json) backs the whole
        // page: instance rows, per-problem column metadata and the map points.
        const agg = await qLoadInstancesList();
        problems = agg.problems || [];

        // Idempotent against the server-pre-rendered options.
        qPopulateProblemFilter(document.getElementById("i-prob"), problems);

        allInstances = problems.flatMap((p) => {
            const cols = Array.isArray(p.columns) ? p.columns : [];
            return (p.instances || []).map((inst) => ({
                ...inst,
                problem_id: p.id,
                problem_name: p.name,
                metrics_plain: cols
                    .filter((c) => inst.metrics && inst.metrics[c.key] != null && inst.metrics[c.key] !== "")
                    .map((c) => `${c.label} ${inst.metrics[c.key]}`)
                    .join(", "),
            }));
        });
        allInstances.forEach((row) => instanceByKey.set(`${pad(row.problem_id)}::${row.name}`, row));
        // Map points are pre-baked per problem at build time (see metrics.py).
        allPoints = problems.flatMap((p) => p.points || []);

        applyUrl();
        readFilters();
        wireSortHeaders();
        wireControls();
        renderLegend();
        renderMap();
        renderInstances();
    } catch (error) {
        qShowError(document.getElementById("instances-table"), error.message);
        qShowError(document.getElementById("mip-chart"), error.message);
    }
}

window.renderInstances = renderInstances;
window.downloadInstancesCsv = downloadInstancesCsv;

initInstancesPage();
