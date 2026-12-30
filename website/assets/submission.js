"use strict";

const {
    esc: qEsc,
    fmtNum: qFmtNum,
    fmtDate: qFmtDate,
    submissionDate: qSubmissionDate,
    loadProblemData: qLoadProblemData,
    loadProblemSubmissionGroups: qLoadProblemSubmissionGroups,
    instanceUrl: qInstanceUrl,
    problemUrl: qProblemUrl,
    safeHref: qSafeHref,
    catBadge: qCatBadge,
    showError: qShowError,
    initCommon: qInitCommon,
    setPageMeta: qSetPageMeta,
    setFooterDataLink: qSetFooterDataLink,
    fmtSeconds: qFmtSeconds,
} = window.QOBLIB;

function fmtMaybeNum(v) {
    if (v == null || v === "") return "-";
    const num = Number(v);
    return Number.isFinite(num) ? qFmtNum(num) : qEsc(String(v));
}

// Parse a runtime cell to a finite number, or null (blank / "N/A" / non-numeric).
function runtimeNum(v) {
    if (v == null || v === "") return null;
    const n = Number(String(v).replace(/,/g, "").trim());
    return Number.isFinite(n) ? n : null;
}

// A runtime field is "present" for a submission if any row reports a value that
// is strictly non-zero — a reported 0 s (or blank / N/A) carries no information,
// so those breakdown columns are dropped rather than shown as a column of zeros.
function hasNonZeroRuntime(rows, key) {
    return rows.some((r) => {
        const n = runtimeNum(r[key]);
        return n != null && n !== 0;
    });
}

// The optional per-hardware runtime breakdown columns, in display order. Total
// Runtime and Time to Solution are always shown; these appear only when used.
const RUNTIME_BREAKDOWN = [
    { key: "runtime_cpu", label: "CPU (s)" },
    { key: "runtime_gpu", label: "GPU (s)" },
    { key: "runtime_qpu", label: "QPU (s)" },
    { key: "runtime_other", label: "Other HW (s)" },
];

// The package's shared metadata, in display order, with a fixed place for
// each field so every submission page reads the same way: who (one line each),
// then the short facts three to a row, then the free-text fields as prose.
// Paradigm is not listed: it is the badge under the title.
const PROFILE_FIELDS = [
    ["Submitter", "submitter", "line"],
    ["Affiliation", "affiliation", "line"],
    ["Date", "date", "fact"],
    ["Algorithm type", "algorithm_type", "fact"],
    ["Success threshold", "success_threshold", "fact"],
    ["Modeling approach", "modeling_approach", "prose"],
    ["Hardware", "hardware", "prose"],
    ["Workflow", "workflow", "prose"],
    ["Reference", "reference", "prose"],
    ["Remarks", "remarks", "prose"],
];

// "N/A" is the CSV template's placeholder for "not reported": nothing to show.
function isBlank(v) {
    const text = v == null ? "" : String(v).trim();
    return text === "" || /^n\/?a$/i.test(text);
}

function profileEntries(profile) {
    return PROFILE_FIELDS
        .map(([label, key, kind]) => [label, key === "date" ? normalizeDate(profile?.[key]) : profile?.[key], kind])
        .filter(([, val]) => !isBlank(val));
}

// Render the date in the canonical YYYY-MM-DD form, but leave empty values
// empty so the entry is filtered out rather than shown as a placeholder.
function normalizeDate(v) {
    return v == null || String(v).trim() === "" ? v : qFmtDate(v);
}

// Escape free text and turn the http(s) URLs in it into links (references are
// mostly a URL, often inside a sentence). Trailing punctuation stays outside.
function linkify(text) {
    return String(text)
        .split(/(https?:\/\/[^\s<>"')\]]+)/g)
        .map((part, i) => {
            if (i % 2 === 0) return qEsc(part);
            const tail = (part.match(/[.,;:]+$/) || [""])[0];
            const url = tail ? part.slice(0, -tail.length) : part;
            return `<a href="${qSafeHref(url)}" target="_blank" rel="noopener">${qEsc(url)}</a>${qEsc(tail)}`;
        })
        .join("");
}

// One fact sheet for the whole package. A field's place depends on what it is
// (see PROFILE_FIELDS), never on how long its value happens to be.
function renderFactSheet(entries) {
    if (!entries.length) {
        return '<div class="empty-state">No metadata provided for this submission.</div>';
    }
    const row = ([label, val, kind]) => {
        if (kind === "prose") {
            return `<div class="mr mr-wide"><span class="mk">${qEsc(label)}</span><span class="mv mv-prose">${linkify(val)}</span></div>`;
        }
        const wide = kind === "line" ? " mr-wide" : "";
        return `<div class="mr${wide}"><span class="mk">${qEsc(label)}</span><span class="mv">${qEsc(String(val))}</span></div>`;
    };
    return `<div class="d-meta d-facts">${entries.map(row).join("")}</div>`;
}

function packageFolderUrl(group, sourceDir) {
    const fileUrl = (group.source_urls || [])[0];
    const marker = `/${sourceDir}/`;
    const cut = fileUrl ? fileUrl.indexOf(marker) : -1;
    return cut < 0 ? "" : fileUrl.slice(0, cut + marker.length - 1).replace("/blob/", "/tree/");
}

async function initSubmissionPage() {
    qInitCommon();
    const params = new URLSearchParams(window.location.search);
    const problemId = params.get("problem") || "";
    const submissionId = params.get("id") || "";
    const container = document.getElementById("submission-detail");

    if (!problemId || !submissionId) {
        qShowError(container, "Missing problem or submission id in URL.");
        return;
    }

    try {
        const [problem, groups] = await Promise.all([
            qLoadProblemData(problemId),
            qLoadProblemSubmissionGroups(problemId),
        ]);

        const group = (groups || []).find((g) => g.id === submissionId);
        if (!group) {
            throw new Error(`Submission \"${submissionId}\" was not found in problem ${problemId}.`);
        }

        // Fill the date from the package name when the submission's own date is
        // missing/unparseable (see submissionDate), so the detail page shows it.
        const entries = profileEntries({ ...(group.profile || {}), date: qSubmissionDate(group) });
        const sourceDir = group.source_dir || submissionId;
        qSetPageMeta({ title: `${sourceDir} · ${problem.name} — QOBLIB` });

        const instances = [...(group.instances || [])].sort((a, b) =>
            String(a.instance || "").localeCompare(String(b.instance || "")) || Number(a.value) - Number(b.value));
        // A package may report one instance more than once (a short and a long
        // run, say), so keep every CSV row per instance and hand each table row
        // the one with its objective value, not just the first.
        const csvRowsByInstance = new Map();
        Object.values(problem.instance_submissions || {}).flat().forEach((row) => {
            if ((row?._source_dir || "") !== sourceDir || !row.instance) return;
            if (!csvRowsByInstance.has(row.instance)) csvRowsByInstance.set(row.instance, []);
            csvRowsByInstance.get(row.instance).push(row);
        });
        const takeCsvRow = (row) => {
            const pool = csvRowsByInstance.get(row.instance) || [];
            const at = pool.findIndex((c) => Number(c.value) === Number(row.value));
            return pool.splice(at < 0 ? 0 : at, 1)[0] || {};
        };
        const rowsPerInstance = new Map();
        instances.forEach((row) => rowsPerInstance.set(row.instance, (rowsPerInstance.get(row.instance) || 0) + 1));
        const distinctInstances = rowsPerInstance.size;
        const repeated = [...rowsPerInstance.values()].filter((n) => n > 1).length;

        const folderUrl = packageFolderUrl(group, sourceDir);
        // The package's own files are the data behind this page.
        qSetFooterDataLink(folderUrl, "This submission's files on GitHub", { external: true });

        container.innerHTML = `
            <a class="back" href="submissions.html">← Back to Submissions</a>
            <div class="dh">
                <div>
                    <h1 class="d-title">${qEsc(submissionId)}</h1>
                    <div class="d-sub"><a href="${qProblemUrl(problem.id)}">${qEsc(problem.name)}</a></div>
                    <div class="pcard-foot">
                        ${group.category ? qCatBadge(group.category) : ""}
                    </div>
                </div>
            </div>

            ${renderFactSheet(entries)}

            ${folderUrl ? `<div class="hero-actions" style="margin:1rem 0 1.5rem">
                <a class="btn btn-ghost" href="${qSafeHref(folderUrl)}" target="_blank" rel="noopener">View files on GitHub</a>
            </div>` : ""}

            <div class="ss-title">Submitted instances (${distinctInstances})</div>
            ${repeated > 0 ? `<p class="table-legend" style="margin:-0.4rem 0 0.8rem">${instances.length} result rows: ${repeated === 1 ? "one instance was" : `${repeated} instances were`} run in more than one setting and ${repeated === 1 ? "has" : "have"} a row for each.</p>` : ""}
            ${instances.length ? (() => {
                // Pair each instance with its CSV row once, then keep only the
                // per-hardware runtime columns that carry a non-zero value in this
                // submission. Total Runtime and Time to Solution are always shown;
                // CPU/GPU/QPU/Other appear only when actually used, so a submission
                // never shows columns of zeros for hardware it did not touch.
                const csvRows = instances.map(takeCsvRow);
                const activeCols = RUNTIME_BREAKDOWN.filter((c) => hasNonZeroRuntime(csvRows, c.key));
                // Likewise a column that says the same on every row is noise: the
                // bound appears only when some row reports one, and the hardware
                // only when it differs between rows (otherwise it is in the fact
                // sheet above).
                const showBound = instances.some((row) => !isBlank(row.optimality_bound));
                const showHardware = new Set(csvRows.map((r) => String(r.hardware || "").trim())).size > 1;
                return `<div class="tw"><table>
                <thead>
                    <tr>
                        <th data-sort-default="asc">Instance</th>
                        <th style="text-align:right">Vars</th>
                        <th style="text-align:right">Objective</th>
                        ${showBound ? '<th style="text-align:right">Optimality bound</th>' : ""}
                        <th style="text-align:right" title="Time to solution: the time a run needs to reach its best objective, as reported (mean over runs)">TTS (s)</th>
                        <th style="text-align:right" title="Total runtime as reported (mean over runs)">Runtime (s)</th>
                        ${activeCols.map((c) => `<th style="text-align:right">${qEsc(c.label)}</th>`).join("")}
                        ${showHardware ? "<th>Hardware</th>" : ""}
                    </tr>
                </thead>
                <tbody>
                    ${instances
                        .map(
                            (row, i) => {
                                const csvRow = csvRows[i];
                                return `
                                <tr>
                                    <td class="mono"><a class="rlink mono" href="${qInstanceUrl(problem.id, row.instance)}">${qEsc(row.instance)}</a></td>
                                    <td class="num">${fmtMaybeNum(csvRow.n_vars)}</td>
                                    <td class="num" style="font-weight:600">${fmtMaybeNum(row.value)}</td>
                                    ${showBound ? `<td class="num">${fmtMaybeNum(row.optimality_bound)}</td>` : ""}
                                    <td class="num">${qFmtSeconds(csvRow.time_to_solution)}</td>
                                    <td class="num">${qFmtSeconds(csvRow.runtime_total)}</td>
                                    ${activeCols.map((c) => `<td class="num">${qFmtSeconds(csvRow[c.key])}</td>`).join("")}
                                    ${showHardware ? `<td><div class="sub-clamp" title="${qEsc(csvRow.hardware || "")}">${qEsc(csvRow.hardware || "")}</div></td>` : ""}
                                </tr>`;
                            }
                        )
                        .join("")}
                </tbody>
            </table></div>`;
            })() : '<div class="empty-state">No instances were found for this submission.</div>'}
        `;
    } catch (error) {
        qShowError(container, error.message);
    }
}

initSubmissionPage();
