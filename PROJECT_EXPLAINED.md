<div align="center">

# DiskSentinel — Engineering Guide

**Configuration-driven, stateful capacity monitoring**

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB) ![Dependencies](https://img.shields.io/badge/Dependencies-Standard%20library-16803C)

</div>

## 1. Overview
DiskSentinel reads historical daily disk and inode snapshots and emits alerts when configured conditions become active. It is a batch CLI, not a live monitoring service. An inode is filesystem metadata associated with a file or directory; inode exhaustion can prevent new files even when disk space remains.

## 2. Architecture
```mermaid
flowchart TD
    A[Disk usage CSV] --> B[load_data: parse and validate]
    B --> C[Group by host and sort by date]
    D[Rules JSON] --> E[run: read rules and check IDs]
    C --> F[Select matching host history]
    E --> F
    F --> G[evaluate: independent state per rule]
    G --> H[Utilization and hysteresis]
    G --> I[Consecutive growth streak]
    G --> J[Rolling growth forecast]
    G --> K[Inode gap crossing]
    H --> L[Collect fired alerts]
    I --> L
    J --> L
    K --> L
    L --> M[Sort by date and rule ID]
    M --> N[main: print one line per alert]
```
Each rule scans its own host's ordered history. The four branches represent alternative rule types, not parallel threads. `main()` handles CLI arguments and reports supported input errors on stderr.

## 3. What makes the design stronger?
| Naive implementation | DiskSentinel |
|---|---|
| Checks rows in file order | Sorts each host's timeline first |
| Hardcoded thresholds | Reads thresholds from JSON |
| Alerts every day above threshold | Tracks alert state or threshold crossings |
| Mixes histories of different servers | Independent host histories and rule state |
| Uses binary floating-point values | Decimal arithmetic; forecast comparison avoids division |
| Assumes valid input | Rejects duplicate snapshots and invalid capacities |
| Checks only sample output | Nine automated tests plus exact output comparison |

These are engineering choices relative to a naive checker, not claims that other candidates lack them. Hysteresis, forecasting and streaks are mandatory requirements.

## 4. Rule logic — four small algorithms
### Utilization: hysteresis
Disk utilization = used GB / total GB × 100. For threshold 85 and hysteresis 3, reset only below 82.
```mermaid
stateDiagram-v2
    [*] --> Ready
    Ready --> Active: usage >= 85 / emit alert
    Active --> Active: usage >= 82 / no alert
    Active --> Ready: usage below 82
```
Example: 85, 90, 82, 85, 81, 85 → alerts on days 1 and 6. Exactly 82 does not reset.

### Daily growth: streak counter
For minimum 10 GB and streak 2, usage 0 → 10 → 20 → 30 fires only at 20. Each qualifying consecutive transition increments the counter; a gap or insufficient increase resets it. Two transitions require three snapshots.

### Days to full: rolling window
```mermaid
flowchart LR
    A[Day 1: 40 GB] -->|+20| B[Day 2: 60 GB]
    B -->|+20| C[Day 3: 80 GB]
    C --> D[Average growth: 20 GB/day]
    D --> E[Remaining: 20 GB of 100 GB]
    E --> F[Forecast: 1 day]
```
For a two-transition window and one-day threshold, the alert fires on day 3. A bounded deque retains recent changes. The code compares `remaining × window <= threshold × sum_of_growth` instead of dividing. Only positive growth and complete windows qualify; the alert rearms when risk clears or history breaks.

### Inode divergence: crossing detection
Gap = inode percentage − disk utilization percentage. With threshold 25, gaps 24 → 25 → 40 → 24 → 25 fire on days 2 and 5. An initially high gap does not fire because no previous below-threshold day was observed.

## 5. Project structure
```text
DiskSentinel/
├── alerts.py             # CLI, input loading and rule evaluation
├── test_alerts.py        # Automated verification
├── disk_usage.csv        # Extended synthetic sample
├── rules.json            # Configurable rules
├── expected_output.txt   # Expected sample alerts
├── README.md             # Short assessment README
└── PROJECT_EXPLAINED.md  # This study guide
```

## 6. Verification
Run `python -m unittest -v`. The tests check exact reset boundaries, streak reset, missing dates, forecast rearming, zero/negative growth, inode crossing and missing prior day, sample alerts and invalid capacity/duplicate records. The sample test checks dates and IDs; a separate exact text comparison checks messages and ordering.

Try changing the utilization threshold in a copy of `rules.json`, reversing CSV rows, and manually predicting the resulting alerts before running. Record only checks you actually perform in the README.

## 7. Trade-offs and limitations
The program loads all snapshots into memory. Sorting costs at most O(N log N) for N snapshots. Each rule scans its host's records; forecast summation costs O(W) per snapshot for window size W. Collected alerts are sorted at the end. This is not a constant-memory streaming engine. Decimal arithmetic reduces binary floating-point artifacts but still has finite precision. Forecasts assume recent average growth continues; they are estimates, not guarantees. Missing-day and initial-state policies are documented assumptions. Not every malformed JSON shape is explicitly validated.

## 8. Six-minute presentation guide
| Time | Explain |
|---|---|
| 0–1 min | Problem, CSV and JSON inputs, CLI output |
| 1–2 min | Architecture: group, sort, evaluate, output |
| 2–4 min | Four rules using the examples above |
| 4–5 min | Run tests and show a boundary case |
| 5–6 min | AI corrections, assumptions and limitations |

**Suggested explanation to practice:** DiskSentinel is different from a basic row-by-row checker because it remembers historical state. I can change thresholds in JSON without changing the rule logic. The important part is not the number of features but whether alerts fire on the correct day, including boundary cases and unsorted input.

**Likely questions:** Why sort? Why separate host histories? Why does exactly 82 not reset? Why do four transitions need five snapshots? Why is growth required to be positive? Why not alert on the first high inode reading? What happens when a date is missing? Use the examples above to answer in your own words.
