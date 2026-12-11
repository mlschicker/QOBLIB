/*
This file is part of QOBLIB - Quantum Optimization Benchmarking Library
Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
*/

/**
Birkhoff Decomposition Solution Checker
Verifies that the given permutation matrices and weights correctly reconstruct
the doubly stochastic matrix.
*/
use clap::Parser;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs;

const VERSION: &str = "1.3";
/// Float weights only (--allow-float-weights): relative slack for the weight sum.
const CONVEXITY_REL_TOL: f64 = 1e-6;
/// Float weights only (--allow-float-weights): an exact reconstruction may differ
/// from the target by floating-point rounding of at most this fraction of the scale
/// per entry (the same bound the site builder uses).
const FLOAT_ENTRY_REL_TOL: f64 = 1e-9;

#[derive(Debug, Deserialize, Serialize)]
struct Instance {
    scaled_doubly_stochastic_matrix: Vec<u32>,
    weights: Vec<u32>,
    id: String,
    permutations: Vec<u32>,
    scale: u32,
    n: usize,
}

#[derive(Debug, Deserialize)]
struct InstanceFile {
    #[serde(skip_serializing_if = "Option::is_none")]
    _license: Option<String>,
    #[serde(flatten)]
    instances: HashMap<String, Instance>,
}

#[derive(Debug, Deserialize)]
struct Solution {
    #[allow(dead_code)]
    #[serde(default)]
    scaled_doubly_stochastic_matrix: Vec<u32>,
    /// Kept as raw JSON numbers so integer weights are checked without going
    /// through floating point.
    weights: Vec<serde_json::Number>,
    permutations: Vec<u32>,
    id: String,
}

#[derive(Debug, Deserialize)]
struct SolutionFile {
    #[serde(flatten)]
    solutions: HashMap<String, Solution>,
}

fn is_valid_permutation(perm: &[u32], n: usize) -> bool {
    // Check that permutation has correct length
    if perm.len() != n {
        return false;
    }

    // Check that all values are in range [1..n]
    for &val in perm {
        if val < 1 || val > n as u32 {
            return false;
        }
    }

    // Check that all values are unique (valid permutation)
    let mut seen = vec![false; n];
    for &val in perm {
        let idx = (val - 1) as usize;
        if seen[idx] {
            return false; // Duplicate value
        }
        seen[idx] = true;
    }

    true
}

/// The weights as exact non-negative integers, or `None` if any weight is fractional.
/// A float literal with an integral value (e.g. `398.0`) counts as an integer.
fn integer_weights(weights: &[serde_json::Number]) -> Result<Option<Vec<u64>>, String> {
    let mut out = Vec::with_capacity(weights.len());
    for (i, w) in weights.iter().enumerate() {
        if let Some(v) = w.as_u64() {
            out.push(v);
            continue;
        }
        let f = w.as_f64().ok_or_else(|| format!("weight {} ({w}) is not a number", i + 1))?;
        if !f.is_finite() || f < 0.0 {
            return Err(format!("weight {} ({w}) is negative or not finite", i + 1));
        }
        if f.fract() != 0.0 || f > (1u64 << 53) as f64 {
            return Ok(None);
        }
        out.push(f as u64);
    }
    Ok(Some(out))
}

/// Permutations of the solution as 0-based column indices, one Vec per permutation.
fn permutations(solution: &Solution, n: usize) -> Result<Vec<Vec<usize>>, String> {
    let k = solution.weights.len();
    if solution.permutations.len() != k * n {
        return Err(format!(
            "Permutation data length {} doesn't match expected {}",
            solution.permutations.len(),
            k * n
        ));
    }
    (0..k)
        .map(|i| {
            let perm = &solution.permutations[i * n..(i + 1) * n];
            if is_valid_permutation(perm, n) {
                Ok(perm.iter().map(|&c| (c - 1) as usize).collect())
            } else {
                Err(format!("Permutation {} is not a valid permutation: {:?}", i + 1, perm))
            }
        })
        .collect()
}

/// Reconstruct the matrix from weights and permutations (row r has its 1 in column perm[r]).
fn reconstruct<T: Copy + Default + std::ops::AddAssign>(weights: &[T], perms: &[Vec<usize>], n: usize) -> Vec<T> {
    let mut m = vec![T::default(); n * n];
    for (w, perm) in weights.iter().zip(perms) {
        for (row, &col) in perm.iter().enumerate() {
            m[row * n + col] += *w;
        }
    }
    m
}

/// Normalised squared Frobenius error (1 / (n² · scale²)) · Σ (target − reconstructed)².
fn normalised_sq_frob(target: &[u32], reconstructed: &[f64], n: usize, scale: f64) -> f64 {
    let sq: f64 = target
        .iter()
        .zip(reconstructed)
        .map(|(&t, &r)| (t as f64 - r).powi(2))
        .sum();
    sq / ((n * n) as f64 * scale * scale)
}

fn check_birkhoff_decomposition(
    instance: &Instance,
    solution: &Solution,
    tolerance: f64,
    allow_float_weights: bool,
) -> Result<bool, String> {
    let n = instance.n;
    let target = &instance.scaled_doubly_stochastic_matrix;
    let scale = instance.scale as u64;

    let perms = match permutations(solution, n) {
        Ok(p) => p,
        Err(msg) => {
            println!("    {msg}");
            return Ok(false);
        }
    };
    let weights = match integer_weights(&solution.weights) {
        Ok(w) => w,
        Err(msg) => {
            println!("    {msg}");
            return Ok(false);
        }
    };

    match weights {
        // Integer weights: exact integer arithmetic.
        Some(w) => {
            let num_nonzero = w.iter().filter(|&&x| x != 0).count();
            let sum: u64 = w.iter().sum();
            if sum != scale {
                println!("    Weight sum {sum} does not equal scale {scale}");
                return Ok(false);
            }
            let rec = reconstruct(&w, &perms, n);
            if tolerance == 0.0 {
                if let Some(i) = (0..n * n).find(|&i| rec[i] != target[i] as u64) {
                    println!(
                        "    Reconstruction mismatch at index {i}: expected {}, got {}",
                        target[i], rec[i]
                    );
                    return Ok(false);
                }
                println!("    Valid decomposition with {num_nonzero} permutation matrices");
            } else {
                let rec_f: Vec<f64> = rec.iter().map(|&x| x as f64).collect();
                let err = normalised_sq_frob(target, &rec_f, n, scale as f64);
                println!(
                    "    {num_nonzero} permutation matrices, normalised Frobenius² = {err:.6e} (tolerance {tolerance:.6e})"
                );
                if err > tolerance {
                    return Ok(false);
                }
            }
            Ok(true)
        }
        // Fractional weights: only with --allow-float-weights.
        None => {
            if !allow_float_weights {
                let i = solution.weights.iter().position(|w| w.as_u64().is_none()
                    && w.as_f64().map_or(true, |f| f.fract() != 0.0)).unwrap_or(0);
                println!(
                    "    Weight {} ({}) is not an integer. Weights are integers on the instance's scale; \
                     fractional weights are only checked with --allow-float-weights.",
                    i + 1,
                    solution.weights[i]
                );
                return Ok(false);
            }
            let w: Vec<f64> = solution.weights.iter().map(|x| x.as_f64().unwrap_or(f64::NAN)).collect();
            let num_nonzero = w.iter().filter(|&&x| x != 0.0).count();
            let scale_f = scale as f64;
            let sum: f64 = w.iter().sum();
            if (sum - scale_f).abs() > CONVEXITY_REL_TOL * scale_f {
                println!(
                    "    Weight sum {sum} does not equal scale {scale} (relative tolerance {CONVEXITY_REL_TOL:.6e})"
                );
                return Ok(false);
            }
            let rec = reconstruct(&w, &perms, n);
            if tolerance == 0.0 {
                let slack = FLOAT_ENTRY_REL_TOL * scale_f;
                if let Some(i) = (0..n * n).find(|&i| (target[i] as f64 - rec[i]).abs() > slack) {
                    println!(
                        "    Reconstruction mismatch at index {i}: expected {}, got {}",
                        target[i], rec[i]
                    );
                    return Ok(false);
                }
                println!(
                    "    Valid decomposition with {num_nonzero} permutation matrices (float weights, \
                     rounding up to {FLOAT_ENTRY_REL_TOL:.0e} of the scale per entry)"
                );
            } else {
                let err = normalised_sq_frob(target, &rec, n, scale_f);
                println!(
                    "    {num_nonzero} permutation matrices, normalised Frobenius² = {err:.6e} (tolerance {tolerance:.6e})"
                );
                if err > tolerance {
                    return Ok(false);
                }
            }
            Ok(true)
        }
    }
}

/// QOBLIB Birkhoff Decomposition Solution Checker
#[derive(Parser)]
#[command(version = VERSION, about, long_about = None)]
struct Cli {
    /// Path to the JSON instance file
    instance_file: String,

    /// Path to the JSON solution file
    solution_file: String,

    /// Maximum allowed normalised squared Frobenius error.
    /// When omitted (or 0), an exact reconstruction is required.
    /// Use a small positive value (e.g. 1e-6) to accept approximate solutions.
    #[arg(long, default_value_t = 0.0, value_parser = parse_tolerance)]
    tolerance: f64,

    /// Also accept fractional weights (opt-in). Without this flag every weight
    /// must be an integer and the check uses exact integer arithmetic. With it,
    /// fractional weights are checked in floating point, allowing rounding of at
    /// most 1e-9 of the scale per entry.
    #[arg(long)]
    allow_float_weights: bool,
}

fn parse_tolerance(s: &str) -> Result<f64, String> {
    let v: f64 = s.parse().map_err(|_| format!("'{s}' is not a valid float"))?;
    if v < 0.0 {
        return Err(format!("tolerance must be non-negative, got {v}"));
    }
    Ok(v)
}

fn main() {
    // Exit-code contract (see misc/ci/CHECKER_CONTRACT.md):
    //   0  VALID        valid file, feasible
    //   21 INFEASIBLE   valid file, one or more instances fail verification
    //   10 INVALID_FILE unparseable solution file (raised via this hook)
    //   2  USAGE        bad arguments
    std::panic::set_hook(Box::new(|info| {
        eprintln!("INVALID_FILE: {info}");
        std::process::exit(10);
    }));

    println!(
        "QOBLIB Birkhoff Decomposition Solution Checker Version {}",
        VERSION
    );

    let cli = Cli::parse();
    let tolerance = cli.tolerance;

    // Load instance file (a support file: read/parse failures are USAGE, not a
    // statement about the solution).
    let instance_data = fs::read_to_string(&cli.instance_file).unwrap_or_else(|err| {
        eprintln!("USAGE: reading instance file {} failed: {err}", cli.instance_file);
        std::process::exit(2);
    });

    let instance_file: InstanceFile = serde_json::from_str(&instance_data)
        .unwrap_or_else(|err| {
            eprintln!("USAGE: parsing instance JSON failed: {err}");
            std::process::exit(2);
        });

    // Load solution file (unreadable file is USAGE/infra; malformed content below
    // is funnelled to INVALID_FILE by the panic hook).
    let solution_data = fs::read_to_string(&cli.solution_file).unwrap_or_else(|err| {
        eprintln!("USAGE: reading solution file {} failed: {err}", cli.solution_file);
        std::process::exit(2);
    });

    let solution_file: SolutionFile = serde_json::from_str(&solution_data)
        .unwrap_or_else(|err| panic!("Parsing solution JSON failed: {err}"));

    // make the ids of instances and solutions their keys
    let instance_map: HashMap<String, &Instance> = instance_file
        .instances
        .iter()
        .map(|(_, instance)| (instance.id.clone(), instance))
        .collect();

    let solution_map: HashMap<String, &Solution> = solution_file
        .solutions
        .iter()
        .map(|(_, solution)| (solution.id.clone(), solution))
        .collect();

    // Check all instances
    let mut all_valid = true;
    let mut passed = 0;
    let mut failed = 0;

    let mut solution_ids: Vec<String> = solution_map.keys().cloned().collect();
    solution_ids.sort();

    for solution_id in solution_ids {
        let solution = &solution_map[&solution_id];

        if let Some(instance) = instance_map.get(&solution_id) {
            print!("  Instance {}: ", solution_id);
            match check_birkhoff_decomposition(instance, solution, tolerance, cli.allow_float_weights) {
                Ok(true) => {
                    passed += 1;
                }
                Ok(false) => {
                    failed += 1;
                    all_valid = false;
                }
                Err(e) => {
                    println!("ERROR: {}", e);
                    failed += 1;
                    all_valid = false;
                }
            }
        } else {
            println!("  Instance {}: MISSING in instance file", solution_id);
            failed += 1;
            all_valid = false;
        }
    }

    println!();
    if all_valid {
        println!("VALID: All {} instances verified successfully", passed);
        std::process::exit(0);
    } else {
        println!(
            "INFEASIBLE: {} of {} instances failed",
            failed,
            passed + failed
        );
        std::process::exit(21);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// n = 2, scale 1000, target [[600, 400], [400, 600]].
    fn instance() -> Instance {
        Instance {
            scaled_doubly_stochastic_matrix: vec![600, 400, 400, 600],
            weights: vec![],
            id: "B2".into(),
            permutations: vec![],
            scale: 1000,
            n: 2,
        }
    }

    fn solution(weights: &str, perms: Vec<u32>) -> Solution {
        Solution {
            scaled_doubly_stochastic_matrix: vec![],
            weights: serde_json::from_str(weights).unwrap(),
            permutations: perms,
            id: "B2".into(),
        }
    }

    fn check(weights: &str, perms: Vec<u32>, tolerance: f64, float: bool) -> bool {
        check_birkhoff_decomposition(&instance(), &solution(weights, perms), tolerance, float).unwrap()
    }

    #[test]
    fn exact_integer_decomposition_passes() {
        assert!(check("[600, 400]", vec![1, 2, 2, 1], 0.0, false));
    }

    #[test]
    fn integral_float_literals_count_as_integers() {
        assert!(check("[600.0, 400.0]", vec![1, 2, 2, 1], 0.0, false));
    }

    #[test]
    fn integer_mismatch_fails() {
        // Weight sum is right, but the second matrix puts 400 on the diagonal.
        assert!(!check("[600, 400]", vec![1, 2, 1, 2], 0.0, false));
        // Weight sum differs from the scale by one unit: no slack for integers.
        assert!(!check("[600, 399]", vec![1, 2, 2, 1], 0.0, false));
    }

    #[test]
    fn fractional_weights_need_the_opt_in() {
        let w = "[599.9999999999999, 400.0000000000001]";
        assert!(!check(w, vec![1, 2, 2, 1], 0.0, false));
        assert!(check(w, vec![1, 2, 2, 1], 0.0, true));
    }

    #[test]
    fn float_mode_rejects_approximations() {
        assert!(!check("[600.5, 399.5]", vec![1, 2, 2, 1], 0.0, true));
    }

    #[test]
    fn approximate_mode_uses_the_tolerance() {
        // Both matrices are the identity: every entry is off by 400, so the
        // normalised Frobenius² is 4 · 400² / (4 · 1000²) = 0.16.
        assert!(check("[600, 400]", vec![1, 2, 1, 2], 0.2, false));
        assert!(!check("[600, 400]", vec![1, 2, 1, 2], 0.1, false));
    }

    #[test]
    fn negative_weights_fail() {
        assert!(!check("[1400, -400]", vec![1, 2, 2, 1], 0.0, false));
        assert!(!check("[1400, -400]", vec![1, 2, 2, 1], 0.0, true));
    }

    #[test]
    fn bad_permutation_fails() {
        assert!(!check("[600, 400]", vec![1, 1, 2, 1], 0.0, false));
        assert!(!check("[600, 400]", vec![1, 2, 2], 0.0, false));
    }
}
