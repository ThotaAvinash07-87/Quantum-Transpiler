import csv
from qiskit import transpile
from qiskit_ibm_runtime.fake_provider import FakeFez
from quantum_core import build_quantum_system, apply_circuit, get_cost, to_qiskit_circuit

# Local snapshot of ibm_fez (156 qubits, heavy-hex topology, native CZ gates)
BACKEND = FakeFez()

BENCHMARKS = {
    "3Q_NAND_Naive": {
        "num_qubits": 3,
        "baseline": ["X0", "X1", "CCX_0_1_2", "X0", "X1", "X2"],
    },
    "3Q_Half_Adder_Naive": {
        "num_qubits": 3,
        "baseline": ["X1", "X1", "CCX_0_1_2", "CX_2_1", "CX_2_1", "CX_0_1"],
    },
    "3Q_Fredkin_MUX": {
        "num_qubits": 3,
        # Controlled-SWAP (2:1 MUX): CX(2,1) -> CCX(0,1,2) -> CX(2,1)
        "baseline": ["CX_2_1", "CCX_0_1_2", "CX_2_1"],
    },
    "4Q_Full_Adder_Standard": {
        "num_qubits": 4,
        "baseline": ["CCX_0_1_3", "CX_0_1", "CCX_1_2_3", "CX_1_2", "CX_0_1"],
    },
    "4Q_Full_Adder_Peres": {
        "num_qubits": 4,
        "baseline": ["CCX_0_1_3", "CX_0_1", "CCX_1_2_3", "CX_1_2"],
    },
}

def evaluate_on_hardware(gate_list, num_qubits, opt_level=3):
    qc = to_qiskit_circuit(gate_list, num_qubits)
    tqc = transpile(qc, backend=BACKEND, optimization_level=opt_level, seed_transpiler=42)
    ops = tqc.count_ops()
    two_q = ops.get("cz", ops.get("ecr", ops.get("cx", 0)))
    return {
        "logical_gates": len(gate_list),
        "logical_cost": sum(get_cost(g) for g in gate_list),
        "phys_2q_gates": two_q,
        "phys_depth": tqc.depth(),
        "phys_total_ops": sum(ops.values()),
    }

def run_benchmarks(output_csv="benchmark_baseline.csv"):
    print(f"Benchmarking against local backend: {BACKEND.name}\n")
    header = f"{'Circuit':<24} | {'LogGates':<8} | {'LogCost':<7} | {'Phys CZ':<7} | {'Depth':<5} | {'TotalOps':<8}"
    print(header)
    print("-" * len(header))

    rows = []
    for name, spec in BENCHMARKS.items():
        metrics = evaluate_on_hardware(spec["baseline"], spec["num_qubits"])
        print(
            f"{name:<24} | {metrics['logical_gates']:<8} | {metrics['logical_cost']:<7} | "
            f"{metrics['phys_2q_gates']:<7} | {metrics['phys_depth']:<5} | {metrics['phys_total_ops']:<8}"
        )
        rows.append({"circuit": name, **metrics})

    with open(output_csv, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"\nSaved baseline metrics to {output_csv}")

if __name__ == "__main__":
    run_benchmarks()