# Hardware-Aware Quantum Circuit Synthesis (Quantum-Compiler v2.0)

An end-to-end quantum transpiler and synthesis framework designed to minimize two-qubit gate overhead, circuit depth, and routing penalties on NISQ superconducting processors. The pipeline combines an admissible N-qubit A* synthesizer, a hardware-aware cost model tied to IBM Quantum coupling maps (`ibm_fez` / `FakeFez`), a Genetic Algorithm (GA) fallback, a truth-table-verified peephole optimizer, and a custom full-stack native-gate back-end.

---

## System Architecture

```text
Logical Specification / Target Truth Table (N Qubits)
                         |
                         v
         +-------------------------------+
         |      quantum_core.py          |  N-Qubit State Space & Gate Library (X, CX, CCX)
         +---------------+---------------+
                         |
          +--------------+--------------+
          v                             v
+-------------------+         +-------------------+
|  astar_v2.py &    |         |   quantum_ga.py   |  Evolutionary Search (DEAP)
| hw_aware_synth.py |         |  (4+ Qubit Space) |  for Large State Spaces
+---------+---------+         +---------+---------+
          +--------------+--------------+
                         v
         +-------------------------------+
         |       peephole_opt.py         |  Commutation Cancellation + Verified 3-Gate Rewrites
         +---------------+---------------+
                         |
          +--------------+--------------+
          v                             v
+-------------------+         +-------------------+
|fullstack_backend  |         | arduino_bridge.py |  Physical Pulse-Width Demo
| (Decomposer + BFS |         |  (Arduino Uno)    |  via PySerial (COM10)
|  Router + Native  |         +-------------------+
|   CZ @ Qiskit L0) |
+-------------------+
```

---

## Repository Structure

* **Core Engine & Benchmarking**
  * `quantum_core.py`: Unified N-qubit permutation generator, gate application engine, cost model, and Qiskit circuit exporter.
  * `benchmark_suite.py`: Automated evaluation runner benchmarking 5 reference circuits (NAND, Half-Adder, Fredkin MUX, Standard Full Adder, and Peres Full Adder) against `FakeFez` and exporting `benchmark_baseline.csv`.
* **Synthesis & Optimization Passes**
  * `astar_v2.py`: N-qubit A* synthesizer using a provably admissible per-qubit lower-bound heuristic (with nonlinearity detection for Toffoli gates).
  * `hw_aware_synth.py`: Coupling-map-aware A* synthesizer incorporating physical qubit distance and SWAP penalties from `FakeFez.coupling_map.distance_matrix`.
  * `peephole_opt.py`: Iterative peephole optimizer featuring commutation-aware gate cancellation, verified 3-gate rewrite templates (`X-CNOT`, `CNOT Bridge`, `CNOT-Toffoli`), and automated $2^N$ truth-table equivalence verification.
  * `quantum_ga.py`: DEAP-based Genetic Algorithm synthesizer for scaling beyond exact search budgets.
  * `quantum_synth.py`: Original 3-qubit A* baseline implementation.
* **Full-Stack Back-End & Hardware Experiments**
  * `fullstack_backend.py`: Custom Toffoli-to-CNOT decomposer, BFS shortest-path SWAP router, and native `CZ` + `H` translator evaluated at Qiskit `optimization_level=0`.
  * `peres_exp.py`: Direct IBM Quantum hardware comparison of Standard vs. Reversible Peres Full Adders.
  * `/hardware_demo/`: Embedded C pulse controller (`Pulse_Controller.cpp`) and serial bridge (`arduino_bridge.py`) for physical GPIO timing validation on an Arduino Uno.
  * `/Resources Files/`: Matplotlib scripts for generating circuit diagrams and algorithmic flowcharts.

---

## Benchmark Results (`FakeFez` — 156-Qubit Heavy-Hex Topology)

### 1. A* Search Heuristic Speedup (`astar_v2.py`)
Replacing the zero heuristic (Dijkstra's algorithm) with the admissible per-qubit lower bound yields an **81x–475x reduction** in explored nodes while preserving exact optimality:

| Circuit | Dijkstra Nodes ($h=0$) | A* v2 Nodes | Speedup | Optimal Cost | Synthesized Circuit |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **3Q_NAND_Naive** | 1,422 | 16 | **88.9x** | 55 | `['X0', 'X1', 'CCX_0_1_2', 'X1', 'X0', 'X2']` |
| **3Q_Half_Adder_Naive** | 1,425 | 3 | **475.0x** | 60 | `['CCX_0_1_2', 'CX_0_1']` |
| **3Q_Fredkin_MUX** | 2,017 | 15 | **134.5x** | 70 | `['CX_2_1', 'CCX_0_1_2', 'CX_2_1']` |
| **4Q_Simple_Peres** | 50,000 *(Timeout)* | 611 | **>81.8x** | 60 | `['CCX_0_1_3', 'CX_0_1']` |

### 2. Verified Peephole Optimization (`peephole_opt.py`)
All optimized circuits are automatically verified over all $2^N$ input states:

| Circuit | Logical Gates (Base -> Opt) | Logical Cost (Base -> Opt) | Physical `CZ` (Base -> Opt) | Truth-Table Check |
| :--- | :---: | :---: | :---: | :---: |
| **3Q_Half_Adder_Naive** | 6 -> 2 | 82 -> 60 | 8 -> 8 | PASS |
| **3Q_Hidden_Commute** | 5 -> 1 | 72 -> 50 | 9 -> 9 | PASS |
| **3Q_CNOT_Toffoli_Trap** | 6 -> 2 | 82 -> 51 | 11 -> 9 | PASS |
| **4Q_CNOT_Bridge** | 6 -> 5 | 60 -> 50 | 6 -> 5 | PASS |

### 3. Hardware-Aware A* vs. Topology-Blind A* (`hw_aware_synth.py`)
Evaluated on `FakeFez` with a fixed linear physical layout `[0, 1, 2]`:

| Circuit | Blind A* (`CZ` / Depth) | HW-Aware A* (`CZ` / Depth) | HW-Aware Synthesized Circuit |
| :--- | :---: | :---: | :--- |
| **3Q_LongRange_CX** | 5 CZ / 19 | **3 CZ / 15** | `['CX_1_2', 'CX_0_1', 'CX_1_2']` |
| **3Q_Half_Adder** | 11 CZ / 38 | 11 CZ / 38 | `['CCX_0_1_2', 'CX_0_1']` |
| **3Q_Fredkin_MUX** | 14 CZ / 52 | **11 CZ / 47** | `['CX_1_2', 'CCX_0_2_1', 'CX_1_2']` |

### 4. Full-Stack Custom Back-End vs. Qiskit L3 (`fullstack_backend.py`)
Comparing our custom decomposer + BFS router (Qiskit `optimization_level=0`) against Qiskit's full `optimization_level=3` transpiler:

| Circuit | Custom Back-End (`CZ` / Depth / SWAPs) | Qiskit L3 (`CZ` / Depth) |
| :--- | :---: | :---: |
| **3Q_NAND_Naive** | 15 CZ / 68 (3 SWAPs) | 9 CZ / 31 |
| **3Q_Half_Adder_Naive** | 16 CZ / 74 (3 SWAPs) | 8 CZ / 29 |
| **3Q_Fredkin_MUX** | 20 CZ / 87 (4 SWAPs) | 10 CZ / 35 |
| **4Q_Full_Adder_Standard** | 51 CZ / 213 (12 SWAPs) | 17 CZ / 55 |
| **4Q_Full_Adder_Peres** | 47 CZ / 194 (11 SWAPs) | 14 CZ / 46 |

### 5. Physical Arduino Pulse Validation (`arduino_bridge.py`)
* **Unoptimized Half-Adder Execution Time:** `8.31 seconds`
* **Optimized Half-Adder Execution Time:** `6.06 seconds` (**27% reduction**)

---

## Setup & Reproducing Results

### 1. Install Dependencies
```bash
pip install qiskit qiskit-ibm-runtime deap numpy pyserial
```
*(On Windows, replace `python` with `py` if using the Python Launcher outside an active Conda environment.)*

### 2. Run the Verification Pipeline Step-by-Step

1. **Generate the `FakeFez` Baseline Scoreboard (`benchmark_baseline.csv`):**
   ```bash
   python benchmark_suite.py
   ```
2. **Verify Peephole Rewrites & Commutation Cancellation:**
   ```bash
   python peephole_opt.py
   ```
3. **Compare Dijkstra ($h=0$) vs. Admissible A* v2:**
   ```bash
   python astar_v2.py
   ```
4. **Compare Topology-Blind vs. Hardware-Aware A*:**
   ```bash
   python hw_aware_synth.py
   ```
5. **Run the Full-Stack Custom Back-End vs. Qiskit L3:**
   ```bash
   python fullstack_backend.py
   ```
6. **Run the 4-Qubit Genetic Algorithm Synthesizer:**
   ```bash
   python quantum_ga.py
   ```
7. **Optional — Physical Arduino Pulse Execution:**
   Update `arduino_port` in `arduino_bridge.py` to match your COM port, flash `Pulse_Controller.cpp` to the Arduino Uno, and run:
   ```bash
   python arduino_bridge.py
   ```

---

## Limitations & Future Work

* **4+ Qubit Hardware-Aware A* Scaling:** While `astar_v2.py` solves 4-qubit logical synthesis rapidly, adding large physical SWAP penalties to `hw_aware_synth.py` widens the gap between the base logical heuristic $h(n)$ and true hardware path cost $g(n)$, causing 4-qubit circuits with long-range Toffolis (e.g., `4Q_Simple_Peres` on a linear chain) to hit the 100,000-node budget. Incorporating distance-weighted terms into $h(n)$ will tighten this bound.
* **Greedy Routing vs. Lookahead Routing:** `fullstack_backend.py` currently uses a fixed initial layout `[0..N-1]` and a greedy BFS shortest-path SWAP router without lookahead. Adding a SABRE-style lookahead heuristic and connectivity-aware initial layout selection will significantly reduce inserted SWAPs.
* **Post-Decomposition Native Cancellation:** Expanding `CCX` and `SWAP` gates into `H` and `CZ` creates adjacent `H-H` and `CZ-CZ` pairs that currently remain uncollapsed at Qiskit `optimization_level=0`. Adding a native-level peephole pass after routing will close much of the remaining gap with Qiskit L3.
* **Reversible Classical Gate Set:** Exact synthesis currently targets the classical reversible Toffoli family (`X`, `CX`, `CCX`). Extending the IR to native Clifford+T synthesis is left for future versions.

---

## Academic Context

* **Author:** Thota Venkata Avinash Naidu
* **Affiliation:** Department of Electronics and Communication Engineering, Andhra University College of Engineering, Visakhapatnam
* **Conference Presentation:** QUEST-AI 2026