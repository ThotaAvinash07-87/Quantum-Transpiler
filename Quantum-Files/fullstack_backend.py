from collections import deque
from qiskit import QuantumCircuit, transpile
from quantum_core import to_qiskit_circuit
from peephole_opt import peephole_optimize
from benchmark_suite import BACKEND, BENCHMARKS

def shortest_path(adj, start, goal):
    """BFS shortest path between two physical qubits on the coupling map."""
    queue = deque([[start]])
    visited = {start}
    while queue:
        path = queue.popleft()
        node = path[-1]
        if node == goal:
            return path
        for nbr in adj.get(node, []):
            if nbr not in visited:
                visited.add(nbr)
                queue.append(path + [nbr])
    raise ValueError(f"No path between physical qubits {start} and {goal}")

def build_adjacency(backend):
    adj = {}
    for u, v in backend.coupling_map.get_edges():
        adj.setdefault(u, set()).add(v)
        adj.setdefault(v, set()).add(u)
    return adj

def decompose_to_cx(gate_list):
    """Decomposes X, CX, CCX into 1-qubit (X, H, T, Tdg) and 2-qubit (CX) gates."""
    ops = []
    for gate in gate_list:
        if gate.startswith("X"):
            t = int(gate.replace("X_", "").replace("X", ""))
            ops.append(("x", (t,)))
        elif gate.startswith("CX"):
            _, c, t = gate.split("_")
            ops.append(("cx", (int(c), int(t))))
        elif gate.startswith("CCX"):
            _, c1, c2, t = gate.split("_")
            c1, c2, t = int(c1), int(c2), int(t)
            # Standard 6-CNOT Toffoli decomposition
            ops.extend([
                ("h", (t,)),
                ("cx", (c2, t)), ("tdg", (t,)),
                ("cx", (c1, t)), ("t", (t,)),
                ("cx", (c2, t)), ("tdg", (t,)),
                ("cx", (c1, t)), ("t", (c2,)), ("t", (t,)), ("h", (t,)),
                ("cx", (c1, c2)), ("t", (c1,)), ("tdg", (c2,)),
                ("cx", (c1, c2)),
            ])
    return ops

def emit_native_cx(qc, ctrl, tgt):
    """Translates a physical CX into ibm_fez's native CZ + H."""
    qc.h(tgt)
    qc.cz(ctrl, tgt)
    qc.h(tgt)

def emit_native_swap(qc, q1, q2):
    """Translates a physical SWAP into 3 native CX (CZ + H) blocks."""
    emit_native_cx(qc, q1, q2)
    emit_native_cx(qc, q2, q1)
    emit_native_cx(qc, q1, q2)

def custom_fullstack_compile(gate_list, num_qubits, backend=BACKEND):
    """
    Full-stack compiler:
      1. Your Peephole Optimizer
      2. Custom Toffoli -> CX Decomposer
      3. Custom Shortest-Path SWAP Router + Native CZ Translator
    """
    # 1. Optimize logically
    opt_gates = peephole_optimize(gate_list, num_qubits, verify=True)

    # 2. Decompose to {X, H, T, Tdg, CX}
    ops = decompose_to_cx(opt_gates)

    # 3. Route on physical coupling map (initial layout: logical i -> physical i)
    adj = build_adjacency(backend)
    l2p = {i: i for i in range(num_qubits)}
    p2l = {i: i for i in range(num_qubits)}
    swaps_inserted = 0

    qc = QuantumCircuit(num_qubits)

    for name, qubits in ops:
        if name in ("x", "h", "t", "tdg"):
            p = l2p[qubits[0]]
            getattr(qc, name)(p)
        elif name == "cx":
            p_c, p_t = l2p[qubits[0]], l2p[qubits[1]]
            path = shortest_path(adj, p_c, p_t)

            # Route control along shortest path until adjacent to target
            for step in range(len(path) - 2):
                u, v = path[step], path[step + 1]
                emit_native_swap(qc, u, v)
                swaps_inserted += 1
                # Update logical <-> physical tracking
                lu, lv = p2l.get(u), p2l.get(v)
                p2l[u], p2l[v] = lv, lu
                if lu is not None:
                    l2p[lu] = v
                if lv is not None:
                    l2p[lv] = u

            # Now physically adjacent: emit native CZ-based CX
            emit_native_cx(qc, path[-2], path[-1])

    # Pass through Qiskit at optimization_level=0 (ONLY translates H/T/Tdg -> rz/sx, zero routing/2Q opt)
    layout = list(range(num_qubits))
    final_qc = transpile(qc, backend=backend, initial_layout=layout, optimization_level=0)
    return final_qc, swaps_inserted

if __name__ == "__main__":
    print(f"Full-Stack Compiler (Opt Level 0) vs Qiskit (Opt Level 3) on {BACKEND.name}\n")
    header = f"{'Circuit':<24} | {'Yours CZ / Depth (SWAPs)':<24} | {'Qiskit L3 CZ / Depth'}"
    print(header)
    print("-" * len(header))

    for name, spec in BENCHMARKS.items():
        nq = spec["num_qubits"]
        base = spec["baseline"]

        # Your full-stack pipeline
        your_qc, swaps = custom_fullstack_compile(base, nq)
        y_cz = your_qc.count_ops().get("cz", 0)
        y_depth = your_qc.depth()

        # Qiskit's black-box pipeline (Opt Level 3)
        q_qc = transpile(to_qiskit_circuit(base, nq), backend=BACKEND, optimization_level=3, seed_transpiler=42)
        q_cz = q_qc.count_ops().get("cz", 0)
        q_depth = q_qc.depth()

        print(f"{name:<24} | {y_cz:>3} CZ / {y_depth:<4} ({swaps} SWAPs)  | {q_cz:>3} CZ / {q_depth}")