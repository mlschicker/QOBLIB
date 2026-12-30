"use strict";

const {
    loadIndex: qLoadIndex,
    problemCard: qProblemCard,
    showError: qShowError,
    initCommon: qInitCommon,
} = window.QOBLIB;

async function initProblemsPage() {
    qInitCommon();
    try {
        const idx = await qLoadIndex();
        const problems = idx.problems || [];

        const grid = document.getElementById("pgrid");
        grid.innerHTML = problems.map(qProblemCard).join("");
    } catch (error) {
        qShowError(document.getElementById("pgrid"), error.message);
    }
}

initProblemsPage();
