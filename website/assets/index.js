"use strict";

const {
    esc: qEsc,
    loadIndex: qLoadIndex,
    loadAllSubmissionGroups: qLoadAllSubmissionGroups,
    problemCard: qProblemCard,
    showError: qShowError,
    initCommon: qInitCommon,
    enhanceFigures: qEnhanceFigures,
    attachFigureExpand: qAttachFigureExpand,
    splitAffiliations: qSplitAffiliations,
    instanceCount: qInstanceCount,
} = window.QOBLIB;

// The whole card's content (main scatter + legend + inset sub-plots + caption),
// wrapped for the lightbox so an expanded landscape keeps everything the card
// shows — not just the first SVG.
function landscapeFigureHtml(card) {
    const inner = Array.from(card.children)
        .filter((c) => !c.classList.contains("fig-expand"))
        .map((c) => c.outerHTML)
        .join("");
    return inner ? `<div class="landscape-expanded">${inner}</div>` : "";
}

// Inject the pre-rendered complexity-landscape scatter SVGs (built once by
// misc/ci/site_builder/landscape.py → data/landscape.json) into the two plot cards.
async function renderLandscape() {
    const targets = [
        ["landscape-mip", "mip"],
        ["landscape-qubo", "qubo"],
    ].map(([id, key]) => [document.getElementById(id), key]);
    if (!targets.some(([el]) => el)) return;

    const fill = (el, html) => {
        if (!el) return;
        el.innerHTML = html || '<div class="empty-state" style="padding:2rem">No data available.</div>';
    };
    try {
        const res = await fetch("data/landscape.json");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        targets.forEach(([el, key]) => fill(el, data[key]));
        // Expand to the full card (main scatter + legend + inset sub-plots +
        // caption), not just the first SVG, so nothing is lost when enlarged.
        targets.forEach(([el]) => {
            if (el && el.querySelector("svg")) {
                qAttachFigureExpand(el, { html: () => landscapeFigureHtml(el) });
            }
        });
        qEnhanceFigures(document); // any other figures on the page
    } catch (error) {
        targets.forEach(([el]) => {
            if (el) el.innerHTML = '<div class="empty-state" style="padding:2rem">Could not load the landscape plot.</div>';
        });
    }
}

// Inject the pre-rendered progress plots (built once by
// misc/ci/site_builder/progress.py → data/progress.json): matched instances
// over time, and the largest matched instance per problem class.
async function renderProgress() {
    const targets = [
        ["progress-timeline", "timeline"],
        ["progress-frontier", "frontier"],
    ].map(([id, key]) => [document.getElementById(id), key]);
    if (!targets.some(([el]) => el)) return;

    const message = (text) => `<div class="empty-state" style="padding:2rem">${text}</div>`;
    try {
        const res = await fetch("data/progress.json");
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        targets.forEach(([el, key]) => {
            if (el) el.innerHTML = data[key] || message("No data available.");
        });
        targets.forEach(([el]) => {
            if (el) qAttachFigureExpand(el.closest(".chart-card"));
        });
    } catch (error) {
        targets.forEach(([el]) => {
            if (el) el.innerHTML = message("Could not load the progress plot.");
        });
    }
}

// Collect unique affiliations + per-org instance counts from submission_groups.json.
// Builds two counter-scrolling tracks (row A → left, row B ← right) where each
// chip shows the org name and how many instances they have contributed results for.
// The section heading carries the total number of contributing organizations.
async function renderAffiliations() {
    const trackA = document.getElementById("affil-track-a");
    const trackB = document.getElementById("affil-track-b");
    if (!trackA || !trackB) return;

    const section = trackA.closest("section");

    try {
        const allGroups = await qLoadAllSubmissionGroups();

        // Accumulate instance counts per affiliation.
        // CSV affiliation fields are comma-separated when multi-author;
        // splitAffiliations (common.js) splits them into organisations.
        const counts = new Map(); // affiliation → instance count
        allGroups.forEach((group) => {
            const raw = (group.profile?.affiliation || "").trim();
            if (!raw || raw === "N/A") return;
            const nInst = qInstanceCount(group);

            const healed = qSplitAffiliations(raw);

            // A single package's affiliation string is comma-joined across all its
            // co-authors, so the same org can appear several times (e.g. "JIJ, JIJ,
            // JIJ"). Count each distinct org once per package, or its instance count
            // would be multiplied by the number of authors from that org.
            new Set(healed.filter((a) => a && a !== "N/A")).forEach((a) => {
                counts.set(a, (counts.get(a) || 0) + nInst);
            });
        });

        if (!counts.size) {
            if (section) section.remove();
            return;
        }

        // Sort alphabetically for a consistent, non-hierarchical display.
        const orgs = Array.from(counts.entries()).sort((a, b) =>
            a[0].localeCompare(b[0], undefined, { sensitivity: "base" }),
        );

        // The total is part of the section heading.
        const countEl = document.getElementById("affil-count");
        if (countEl) countEl.textContent = String(orgs.length);

        // Build a stat card: name + instance count below.
        const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
        const card = (name, n, dup = false) =>
            `<span class="affil-chip${dup ? " affil-chip-dup" : ""}">` +
            `<span class="affil-chip-name">${esc(name)}</span>` +
            `<span class="affil-chip-stat">${n} instance${n === 1 ? "" : "s"}</span>` +
            `</span>`;

        // Split orgs across two rows for visual variety.
        // Odd-indexed go on row B so neither row is an exact subset of the other.
        const rowA = orgs.filter((_, i) => i % 2 === 0);
        const rowB = orgs.filter((_, i) => i % 2 === 1);

        // Each track needs two copies of its set for the seamless loop.
        const fill = (track, row, reverse) => {
            const html = (dup) => row.map(([n, c]) => card(n, c, dup)).join("");
            track.innerHTML = html(false) + html(true);
            // Speed proportional to content width (~50 px/s, clamped 24–95 s).
            const estWidth = row.length * 190;
            const duration = Math.min(95, Math.max(24, estWidth / 50));
            track.style.setProperty("--affil-duration", `${duration}s`);
            track.style.setProperty("--affil-shift", "-50%");
            if (reverse) track.classList.add("affil-track-reverse");
            track.classList.add("running");
        };

        fill(trackA, rowA, false);
        fill(trackB, rowB, true);

        // Screen-reader-only static list mirroring the aria-hidden ticker, so the
        // org names are actually available to assistive tech (finding #7).
        const list = document.getElementById("affil-list");
        if (list) {
            list.innerHTML = orgs
                .map(([n, c]) => `<li>${esc(n)} — ${c} instance${c === 1 ? "" : "s"}</li>`)
                .join("");
        }
    } catch {
        if (section) section.remove();
    }
}

// Write one of the live counts in the hero sentence.
function setFact(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = Number(value || 0).toLocaleString();
}

async function initHomePage() {
    qInitCommon();
    renderLandscape();
    renderProgress();
    renderAffiliations();
    try {
        const idx = await qLoadIndex();
        // The counts sit inside the hero sentence, so they are set once rather
        // than counted up: an animated number would re-wrap the paragraph on
        // every tick.
        setFact("s-inst", idx.total_instances);
        setFact("s-subs", idx.total_submissions);
        setFact(
            "s-solved",
            (idx.problems || []).reduce((sum, p) => sum + (p.solved_count || 0), 0),
        );

        const grid = document.getElementById("pgrid");
        grid.innerHTML = (idx.problems || []).map(qProblemCard).join("");
    } catch (error) {
        // Replace the placeholder counts so a failed load reads as an error
        // state rather than as zero instances.
        ["s-inst", "s-subs", "s-solved"].forEach((id) => {
            const el = document.getElementById(id);
            if (el) el.textContent = "—";
        });
        qShowError(document.getElementById("pgrid"), error.message);
    }
}

initHomePage();
