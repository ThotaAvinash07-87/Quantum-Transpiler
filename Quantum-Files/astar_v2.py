import heapq
import time
from quantum_core import build_quantum_system, apply_gate, apply_circuit, get_cost
from benchmark_suite import BENCHMARKS

def admissible_heuristic(state, num_qubits):
    """
    Provably admissible lower bound on remaining gate cost to reach IDENTITY_STATE.
    """
    num_states = 1 << num_qubits
    half_states = num_states >> 1
    lower_bound = 0
    needs_toffoli = False

    for q in range(num_qubits):
        mask = 1 << q
        flips = sum(1 for i, v in enumerate(state) if (i ^ v) & mask)
        if flips == 0:
            continue
        elif flips == num_states:
            lower_bound += 1
        else:
            lower_bound += 10
            if flips != half_states:
                needs_toffoli = True

    if needs_toffoli:
        lower_bound += 40

    return lower_bound

def a_star_search(target_state, num_qubits, use_heuristic=True, max_nodes=100000):
    """
    N-qubit A* synthesizer. Set use_heuristic=False to run Dijkstra (h=0) for comparison.
    """
    identity, gate_lib = build_quantum_system(num_qubits)
    gate_items = [(name, swaps, get_cost(name)) for name, swaps in gate_lib.items()]

    h0 = admissible_heuristic(target_state, num_qubits) if use_heuristic else 0
    pq = [(h0, 0, target_state, ())]
    visited = {target_state: 0}

    nodes_explored = 0
    start_time = time.perf_counter()

    while pq and nodes_explored < max_nodes:
        f, g, current_state, path = heapq.heappop(pq)
        if g > visited.get(current_state, float("inf")):
            continue

        nodes_explored += 1

        if current_state == identity:
            elapsed_ms = (time.perf_counter() - start_time) * 1000
            return list(path[::-1]), g, nodes_explored, elapsed_ms

        for gate_name, swaps, cost in gate_items:
            next_state = apply_gate(current_state, swaps)
            new_g = g + cost

            if new_g < visited.get(next_state, float("inf")):
                visited[next_state] = new_g
                h = admissible_heuristic(next_state, num_qubits) if use_heuristic else 0
                heapq.heappush(pq, (new_g + h, new_g, next_state, path + (gate_name,)))

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    return None, None, nodes_explored, elapsed_ms

if __name__ == "__main__":
    test_cases = [
        ("3Q_NAND_Naive", BENCHMARKS["3Q_NAND_Naive"]),
        ("3Q_Half_Adder_Naive", BENCHMARKS["3Q_Half_Adder_Naive"]),
        ("3Q_Fredkin_MUX", BENCHMARKS["3Q_Fredkin_MUX"]),
        ("4Q_Simple_Peres", {"num_qubits": 4, "baseline": ["CCX_0_1_3", "CX_0_1"]}),
    ]

    header = f"{'Circuit':<22} | {'Dijkstra Nodes':<14} | {'A* v2 Nodes':<11} | {'Speedup':<8} | {'Opt Cost':<8} | {'Synthesized'}"
    print(header)
    print("-" * len(header))

    for name, spec in test_cases:
        nq = spec["num_qubits"]
        identity, gate_lib = build_quantum_system(nq)
        target = apply_circuit(identity, gate_lib, spec["baseline"])

        _, _, d_nodes, _ = a_star_search(target, nq, use_heuristic=False, max_nodes=50000)
        opt_circ, opt_cost, a_nodes, _ = a_star_search(target, nq, use_heuristic=True, max_nodes=50000)

        speedup = f"{d_nodes / max(a_nodes, 1):.1f}x" if opt_circ else "TIMEOUT"
        circ_str = str(opt_circ) if opt_circ else "TIMEOUT"
        print(f"{name:<22} | {d_nodes:<14} | {a_nodes:<11} | {speedup:<8} | {str(opt_cost):<8} | {circ_str}")