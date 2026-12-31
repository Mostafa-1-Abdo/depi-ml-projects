# Egyptian localization: data intake and evaluation plan

**Status:** no Egyptian dataset is included or validated yet. The V2 foundation is designed to test a new source without prematurely changing trained models.

## Minimum viable data

Seek permission to receive anonymized records from a delivery operation or a public source. A small, well-defined pilot is preferable to a large number of invented records.

| Grain | Fields | Why |
| --- | --- | --- |
| Depot | stable anonymous depot ID, coordinates, operating region | route origin and model applicability |
| Route | anonymized route ID, depot ID, departure timestamp with timezone, acquisition source, date/split | evaluation, grouping, traffic context |
| Stop | anonymized stop ID, coordinates, package count, aggregate and max package volume where available | manifest and model features |
| Directed leg | origin ID, destination ID, elapsed driving seconds, measurement/source metadata | Tier 1 regression targets and routing cost validation |
| Service | per-stop planned duration if available and/or separately observed arrival/departure dwell | two different possible supervised targets |
| Sequence | actual visited stop order, if independently recorded | human-driver comparator, never inferred from CSV ordering |
| Constraints | delivery window, vehicle capacity, cancellation/retry status if legitimately available | future operational features |

Separate **actual observed travel time**, **provided benchmark cost**, **road-network estimate**, and **simulation**. Do not treat them as interchangeable labels. A GPS trace often covers only the edges actually traversed; the staging adapter supports sparse directed labels. A route optimizer needs a full reachable matrix or a future algorithm explicitly designed for missing edges. That matrix may come from an approved routing engine, but predicted/estimated costs must be labeled as such and tested independently.

## Data protection and rights

- Request a data-sharing agreement and source usage/redistribution rights; obtain privacy review before using real customer coordinates or driver traces.
- Do not request names, phone numbers, addresses, order descriptions, or customer identifiers. Use purpose-specific anonymized IDs; coordinate-level records can still be sensitive even when names are removed.
- Keep raw pilot data, exact coordinates, trained weights and access tokens in authorized storage (not public Git). Only publish samples/aggregates after permission and disclosure review.
- Preserve license/provenance for each public or simulated source. Commercial use of data from the Amazon challenge is subject to its own CC BY-NC terms; use appropriately licensed or company-approved data for commercial product development.

## Evaluation gates

1. **Source audit:** validate units, location bounds, missing fields, label semantics, route identity, duplicates, and matrix coverage. Maintain a human-reviewed source ledger (provider, collection period, region, terms, measurement method).
2. **Classical baseline:** compare input order, nearest neighbor, exact small-instance oracle and OR-Tools/local search on a fixed cost matrix. Evaluate actual driver order only if available.
3. **Domain-transfer study:** test the existing PPO policy from V1 on permitted external matrices without passing unknown depot categories into V1 supervised models. Document missing structural features and any deliberate representation of unknowns. If the original model is inapplicable, report that instead of forcing predictions.
4. **Supervised learning:** choose the target definitions; establish route-level temporal and, where feasible, spatial/group holdouts. Fit encoders/history aggregates exclusively on training data. Keep original test and evaluation sets untouched. Compare simple baselines before re-training richer models.
5. **Integrated reference test:** optimize the same held-out routes on predicted and independent reference matrices. Score both sequences on the reference matrix; report gap distribution, mean/median, sample count, and human baseline if known. Report estimates separately from actually observed fleet outcomes.
6. **Operational pilot:** start with single-vehicle routes; test latency, reliability, routing validity, privacy and model drift. Add dynamic traffic, time windows and fleet assignment only after agreed constraints and data are established.

## If real records are sparse

Build a simulation only after identifying defensible real sources for street topology, travel speeds by relevant conditions, stop distributions, package characteristics and departure patterns. Record the source, date, license, units, assumptions and calibration method for each input distribution. Validate simulation against public or partner aggregates and held-out measurements where possible. Use a separate provenance label and distinguish simulated performance from real results.

This plan does not claim that a particular Egyptian city, company, source, road network or traffic distribution has been validated. Choosing Tanta, Cairo or another city is a data-access and pilot-design decision.
