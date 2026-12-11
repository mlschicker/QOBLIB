# Submission for es60fst02

This directory contains the submission for the problem **es60fst02**.

| Field | Value 1 |
| --- | --- |
| Problem | es60fst02 |
| Submitter | Alejandro Montanez |
| Affiliation | N/A |
| Date | 2026-06-11 |
| ====== |  |
| Reference | Clean notebook: https://github.com/alejomonbar/qoblib-solutions/blob/main/experiments/quantum/ibm_simulator/07-independentset/es60fst02/20260611_qaoa_mis_mps_simulation/maximum-independent-set-mps.ipynb |
| Best Objective Value | 88 |
| Optimality Bound | N/A |
| ====== |  |
| Modeling Approach | Reduced QUBO / Ising model for maximum independent set solved with QAOA |
| # Decision Variables | 55 |
| # Binary Variables | 55 |
| # Integer Variables | 0 |
| # Continuous Variables | 0 |
| # Non-Zero Coefficients | 146 |
| Coefficients Type | Continuous |
| Coefficients Range | -1.0 - 1.0 |
| ====== |  |
| Workflow | Parse QOBLIB graph; apply exact sequential degree-0/1 reductions, degree-2 folding with monotonic fold IDs, and heuristic high-degree pruning; execute QAOA on the reduced graph with Qiskit Aer matrix-product-state simulation; unfold each sample to the full graph and keep only valid independent sets. |
| Algorithm Type | Stochastic |
| Paradigm | Quantum Simulator |
| # Runs | 1 |
| # Feasible Runs | 1 |
| # Successful Runs | 1 |
| Success Threshold | 0 |
| ====== |  |
| Hardware Specifications | Qiskit AerSimulator matrix_product_state backend; max bond dimension 64; truncation threshold 0.001; local CPU hardware not recorded. |
| ====== |  |
| Total Runtime | 61.3 |
| Time to Solution | N/A |
| CPU Runtime | 61.3 |
| GPU Runtime | N/A |
| QPU Runtime | N/A |
| Other HW Runtime | N/A |
| ====== |  |
| Remarks | Local Aer/MPS case es60fst02_qiskit_mps_bd64_p15_grid_20260611; p=15 with 2 deltas and 1000 shots per delta (2000 total); best delta beta=0.7, gamma=0.4; 524/2000 unfolded samples valid overall and 510/1000 valid for the best delta; no constraint repair or archived solution used; best known objective 88, approximation ratio 1.000; timing breakdown: preprocessing 0.05s, simulation execution 58.54s, postprocessing 2.72s. |
