from quantum_core import build_quantum_system, apply_circuit, get_cost
from benchmark_suite import BENCHMARKS, evaluate_on_hardware

def parse_gate(gate_name):
    """Returns (controls_set, target_int) for X, CX, or CCX gates."""
    if gate_name.startswith("CCX"):
        _, c1, c2, tgt = gate_name.split("_")
        return {int(c1), int(c2)}, int(tgt)
    elif gate_name.startswith("CX"):
        _, ctrl, tgt = gate_name.split("_")
        return {int(ctrl)}, int(tgt)
    elif gate_name.startswith("X"):
        tgt = int(gate_name.replace("X_", "").replace("X", ""))
        return set(), tgt
    raise ValueError(f"Unknown gate format: {gate_name}")

def gates_commute(g1, g2):
    """Two Toffoli-family gates commute iff neither target is a control of the other."""
    c1, t1 = parse_gate(g1)
    c2, t2 = parse_gate(g2)
    return (t1 not in c2) and (t2 not in c1)

def apply_window_rules(circuit):
    """Scans 3-gate windows for verified cost-reducing rewrite templates."""
    n = len(circuit)
    for i in range(n - 2):
        g0, g1, g2 = circuit[i], circuit[i + 1], circuit[i + 2]

        # Rule 1: X(c), CX(c, t), X(c) -> CX(c, t), X(t)
        if g0 == g2 and g0.startswith("X") and g1.startswith("CX"):
            _, x_tgt = parse_gate(g0)
            c1, t1 = parse_gate(g1)
            if x_tgt in c1:
                replacement = [g1, f"X{t1}"]
                return circuit[:i] + replacement + circuit[i + 3:], True

        # Rule 2: CX(a, b), CX(b, c), CX(a, b) -> CX(b, c), CX(a, c)
        if g0 == g2 and g0.startswith("CX") and g1.startswith("CX"):
            c0, t0 = parse_gate(g0)
            c1, t1 = parse_gate(g1)
            a = next(iter(c0))
            b = t0
            if next(iter(c1)) == b and t1 != a:
                replacement = [g1, f"CX_{a}_{t1}"]
                return circuit[:i] + replacement + circuit[i + 3:], True

        # Rule 3: CX(c1, c2), CCX(c1, c2, t), CX(c1, c2) -> CCX(c1, c2, t), CX(c1, t)
        if g0 == g2 and g0.startswith("CX") and g1.startswith("CCX"):
            c0, t0 = parse_gate(g0)
            ccx_ctrls, ccx_tgt = parse_gate(g1)
            ctrl_a = next(iter(c0))
            if {ctrl_a, t0} == ccx_ctrls:
                replacement = [g1, f"CX_{ctrl_a}_{ccx_tgt}"]
                return circuit[:i] + replacement + circuit[i + 3:], True

    return circuit, False

def commutation_cancel(circuit):
    """Slides gates past commuting neighbors to cancel hidden duplicates."""
    n = len(circuit)
    for i in range(n):
        for j in range(i + 1, n):
            if circuit[i] == circuit[j]:
                # Remove both matching gates
                return circuit[:i] + circuit[i + 1:j] + circuit[j + 1:], True
            if not gates_commute(circuit[i], circuit[j]):
                break
    return circuit, False

def peephole_optimize(circuit, num_qubits, verify=True):
    """Runs iterative commutation cancellation and template rewrites to a fixed point."""
    current = list(circuit)
    changed = True

    while changed:
        changed = False
        current, c1 = commutation_cancel(current)
        if c1:
            changed = True
            continue
        current, c2 = apply_window_rules(current)
        if c2:
            changed = True

    if verify:
        identity, gate_lib = build_quantum_system(num_qubits)
        orig_state = apply_circuit(identity, gate_lib, circuit)
        opt_state = apply_circuit(identity, gate_lib, current)
        assert orig_state == opt_state, (
            f"VERIFICATION FAILED!\nOriginal: {circuit}\nOptimized: {current}"
        )

    return current

if __name__ == "__main__":
    # Combine standard benchmarks with extra stress tests for the new rules
    test_suite = dict(BENCHMARKS)
    test_suite["3Q_Hidden_Commute"] = {
        "num_qubits": 3,
        "baseline": ["X2", "CCX_0_1_2", "CX_0_2", "X2", "CX_0_2"],
    }
    test_suite["3Q_CNOT_Toffoli_Trap"] = {
        "num_qubits": 3,
        "baseline": ["CX_0_1", "CCX_0_1_2", "CX_0_1", "X0", "CX_0_2", "X0"],
    }
    test_suite["4Q_CNOT_Bridge"] = {
        "num_qubits": 4,
        "baseline": ["CX_0_1", "CX_1_2", "CX_0_1", "CX_2_3", "CX_1_2", "CX_2_3"],
    }

    header = f"{'Circuit':<24} | {'Gates (B->O)':<12} | {'Cost (B->O)':<12} | {'Phys CZ (B->O)':<14} | {'Verified'}"
    print(header)
    print("-" * len(header))

    for name, spec in test_suite.items():
        base = spec["baseline"]
        nq = spec["num_qubits"]
        opt = peephole_optimize(base, nq, verify=True)

        m_base = evaluate_on_hardware(base, nq)
        m_opt = evaluate_on_hardware(opt, nq)

        print(
            f"{name:<24} | "
            f"{m_base['logical_gates']:>4} -> {m_opt['logical_gates']:<4} | "
            f"{m_base['logical_cost']:>4} -> {m_opt['logical_cost']:<4} | "
            f"{m_base['phys_2q_gates']:>5} -> {m_opt['phys_2q_gates']:<5} | "
            f"PASS"
        )