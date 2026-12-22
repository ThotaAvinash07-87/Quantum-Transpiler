from qiskit import QuantumCircuit

GATE_COSTS = {
    "X": 1,
    "CX": 10,
    "CCX": 50,
}

def build_quantum_system(num_qubits):
    """Generates the identity state and gate swap library for N qubits."""
    num_states = 2 ** num_qubits
    identity = tuple(range(num_states))
    gate_lib = {}

    # X Gates
    for q in range(num_qubits):
        swaps = [(s, s ^ (1 << q)) for s in range(num_states) if s < (s ^ (1 << q))]
        gate_lib[f"X{q}"] = swaps

    # CX Gates
    for ctrl in range(num_qubits):
        for tgt in range(num_qubits):
            if ctrl == tgt:
                continue
            swaps = [
                (s, s ^ (1 << tgt))
                for s in range(num_states)
                if (s & (1 << ctrl)) and s < (s ^ (1 << tgt))
            ]
            gate_lib[f"CX_{ctrl}_{tgt}"] = swaps

    # CCX Gates
    for c1 in range(num_qubits):
        for c2 in range(c1 + 1, num_qubits):
            for tgt in range(num_qubits):
                if tgt in (c1, c2):
                    continue
                swaps = [
                    (s, s ^ (1 << tgt))
                    for s in range(num_states)
                    if (s & (1 << c1)) and (s & (1 << c2)) and s < (s ^ (1 << tgt))
                ]
                gate_lib[f"CCX_{c1}_{c2}_{tgt}"] = swaps

    return identity, gate_lib

def apply_gate(state, gate_swaps):
    state_list = list(state)
    for i, j in gate_swaps:
        state_list[i], state_list[j] = state_list[j], state_list[i]
    return tuple(state_list)

def apply_circuit(identity, gate_lib, gate_list):
    state = identity
    for gate in gate_list:
        state = apply_gate(state, gate_lib[gate])
    return state

def get_cost(gate_name):
    if gate_name.startswith("CCX"):
        return GATE_COSTS["CCX"]
    if gate_name.startswith("CX"):
        return GATE_COSTS["CX"]
    return GATE_COSTS["X"]

def to_qiskit_circuit(gate_list, num_qubits):
    qc = QuantumCircuit(num_qubits)
    for gate in gate_list:
        if gate.startswith("CCX"):
            _, c1, c2, tgt = gate.split("_")
            qc.ccx(int(c1), int(c2), int(tgt))
        elif gate.startswith("CX"):
            _, ctrl, tgt = gate.split("_")
            qc.cx(int(ctrl), int(tgt))
        elif gate.startswith("X"):
            tgt = int(gate.replace("X_", "").replace("X", ""))
            qc.x(tgt)
    return qc