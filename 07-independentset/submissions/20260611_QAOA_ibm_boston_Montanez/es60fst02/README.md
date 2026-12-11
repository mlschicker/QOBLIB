# Submission for es60fst02

This directory contains the submission for the problem **es60fst02**.

| Field | Value 1 |
| --- | --- |
| Problem | es60fst02 |
| Submitter | Alejandro Montanez |
| Affiliation | N/A |
| Date | 2025-11-27 |
| ====== |  |
| Reference |  notebook: https://github.com/alejomonbar/qoblib-solutions/blob/main/experiments/quantum/ibm_qpu/07-independentset/es60fst02/20251127_qdc2025_qaoa_mis_reduction/maximum-independent-set-clean.ipynb |
| Best Objective Value | 80 |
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
| Workflow | Parse QOBLIB graph; apply exact sequential degree-0/1 reductions, degree-2 folding with monotonic fold IDs, and heuristic high-degree pruning; execute QAOA on reduced graph; unfold each sample to the full graph and keep only valid independent sets. |
| Algorithm Type | Stochastic |
| Paradigm | Quantum Hardware |
| # Runs | 1 |
| # Feasible Runs | 1 |
| # Successful Runs | 1 |
| Success Threshold | 0 |
| ====== |  |
| Hardware Specifications | IBM Quantum ibm_boston backend. |
| ====== |  |
| Total Runtime | N/A |
| Time to Solution | N/A |
| CPU Runtime | N/A |
| GPU Runtime | N/A |
| QPU Runtime | 10.0 |
| Other HW Runtime | N/A |
| ====== |  |
| Remarks | Stored job id d8k7s4r2d42s73c9smo0; active solution is the largest valid sampled independent set (221/20000 shots valid, best delta beta=0.7, gamma=0.1); no constraint repair is applied because a uniform-random sampler followed by the same repair matches the repaired result (random sampling alone yields 0 valid samples); best known objective 88, approximation ratio 0.909 |
