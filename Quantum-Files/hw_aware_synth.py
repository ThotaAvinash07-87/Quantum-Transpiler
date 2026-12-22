import heapq
import time
from qiskit import transpile
from quantum_core import build_quantum_system, apply_gate, apply_circuit, to_qiskit_circuit
from astar_v2 import admissible_heuristic
from benchmark_suite import BACKEND, BENCHMARKS

DIST_MATRIX = BACKEND.coupling_map.distance_matrix

def get_hardware_cost(gate_name, layout):
    """Computes gate cost including physical SWAP routing overhead on FakeFez."""
    if gate_name.startswith("X"):
        return 1
    elif gate_name.startswith("CX"):
        _, c, t = gate_name.split("_")
        d = int(DIST_MATRIX[layout[int(c)]][layout[int(t)]])
        return 10 + 30 * max(0, d - 1)
    elif gate_name.startswith("CCX"):
        _, c1, c2, t = gate_name.split("_")
        d1 = int(DIST_MATRIX[layout[int(c1)]][layout[int(t)]])
        d2 = int(DIST_MATRIX[layout[int(c2)]][layout[int(t)]])
        return 50 + 30 * (max(0, d1 - 1) + max(0, d2 - 1))
    raise ValueError(f"Unknown gate: {gate_name}")

def hw_aware_a_star(target_state, num_qubits, layout=None, hw_aware=True, max_nodes=100000):
    """A* synthesizer with optional IBM hardware topology awareness."""
    identity, gate_lib = build_quantum_system(num_qubits)
    if layout is None:
        layout = list(range(num_qubits))

    gate_items = []
    for name, swaps in gate_lib.items():
        if hw_aware:
            cost = get_hardware_cost(name, layout)
        else:
            cost = 50 if name.startswith("CCX") else (10 if name.startswith("CX") else 1)
        gate_items.append((name, swaps, cost))

    h0 = admissible_heuristic(target_state, num_qubits)
    pq = [(h0, 0, target_state, ())]
    visited = {target_state: 0}
    nodes_explored = 0

    while pq and nodes_explored < max_nodes:
        f, g, current_state, path = heapq.heappop(pq)
        if g > visited.get(current_state, float("inf")):
            continue

        nodes_explored += 1
        if current_state == identity:
            return list(path[::-1]), g, nodes_explored

        for gate_name, swaps, cost in gate_items:
            next_state = apply_gate(current_state, swaps)
            new_g = g + cost
            if new_g < visited.get(next_state, float("inf")):
                visited[next_state] = new_g
                h = admissible_heuristic(next_state, num_qubits)
                heapq.heappush(pq, (new_g + h, new_g, next_state, path + (gate_name,)))

    return None, None, nodes_explored

def eval_fixed_layout(gate_list, num_qubits, layout):
    """Evaluates physical CZ count and depth on FakeFez with a fixed qubit layout."""
    qc = to_qiskit_circuit(gate_list, num_qubits)
    tqc = transpile(qc, backend=BACKEND, initial_layout=layout, optimization_level=1, seed_transpiler=42)
    ops = tqc.count_ops()
    return ops.get("cz", 0), tqc.depth()

if __name__ == "__main__":
    # Test on physical qubits [0, 1, 2, 3] of FakeFez (a linear chain: 0-1-2-3)
    test_cases = [
        ("3Q_LongRange_CX", {"num_qubits": 3, "baseline": ["CX_0_2", "CX_0_1"]}),
        ("3Q_Half_Adder", BENCHMARKS["3Q_Half_Adder_Naive"]),
        ("3Q_Fredkin_MUX", BENCHMARKS["3Q_Fredkin_MUX"]),
        ("4Q_Simple_Peres", {"num_qubits": 4, "baseline": ["CCX_0_1_3", "CX_0_1"]}),
    ]

    print(f"Hardware-Aware A* on {BACKEND.name} (Fixed Linear Layout [0..N-1])\n")
    header = f"{'Circuit':<18} | {'Blind CZ / Depth':<17} | {'HW-Aware CZ / Depth':<20} | {'HW-Aware Circuit'}"
    print(header)
    print("-" * len(header))

    for name, spec in test_cases:
        nq = spec["num_qubits"]
        layout = list(range(nq))
        identity, gate_lib = build_quantum_system(nq)
        target = apply_circuit(identity, gate_lib, spec["baseline"])

        blind_circ, _, _ = hw_aware_a_star(target, nq, layout=layout, hw_aware=False)
        hw_circ, _, _ = hw_aware_a_star(target, nq, layout=layout, hw_aware=True)

        b_cz, b_depth = eval_fixed_layout(blind_circ, nq, layout)
        h_cz, h_depth = eval_fixed_layout(hw_circ, nq, layout)

        print(f"{name:<18} | {b_cz:>3} CZ / {b_depth:<7} | {h_cz:>3} CZ / {h_depth:<10} | {hw_circ}")