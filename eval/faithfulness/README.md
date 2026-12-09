# PRAGYA Claim-Level Faithfulness Evaluation (Dev Harness)

> **Important:** Metrics produced on `dev.jsonl` (50 pairs, ~5 per category) are strictly for **debugging and regression checking**, NOT generalization evidence. Final generalization must be measured by the project owner on `eval/heldout/` (which coding agents never read or generate).

## Audit & Reproduction Notes (Stage 0)
- **R11 retracted:** `MIN_SEMANTIC_SCORE` (`0.50`) and `MIN_HYBRID_SCORE` (`0.40`) were already set in commit `9fdae9b` and were **not** changed in `4765711`. However, the `0.90` cross-script boost (`non_latin_ratio >= 0.25`) and multi-doc reservation were added in `4765711` alongside `eval/retrieval_eval_dataset.json`. Treat the reported 100% HI/TA retrieval recall as **in-sample**.
- **R3 status:** Validator behavior on Hindi/Tamil claims against English chunks is verified (`UNSUPPORTED/LOW` due to cross-script lexical mismatch). Live Hindi/Tamil **generation** via `qwen3:4b` is **not yet verified** (timed out at 120s during Stage 0; diagnosed in Stage 2.5).

## Dataset (`dev.jsonl`)
50 claim-passage pairs across 10 categories (5 pairs each):
1. `direct_entailment`
2. `valid_paraphrase`
3. `negation` (English, Hindi, Tamil agglutinative, Telugu agglutinative)
4. `number_unit_change` (percentages, crore/lakh)
5. `temporal_entity_swap` (bag-of-numbers traps)
6. `quantifier_scope_escalation` (`some`/`several` -> `all`/`every`/`only`, including Hindi)
7. `reversed_relation` (active & passive)
8. `unrelated_different_year` (unrelated topic sharing a year)
9. `cross_document_contradiction` (2 conflicting passages per claim)
10. `absent_fact` (unmentioned policy claims)

Each entry explicitly labels `passage_origin` as `"real-indexed"` (taken verbatim from the active indexed documents) or `"written"` (constructed for multilingual/unit/cross-doc coverage).

## Usage
```bash
python eval/faithfulness/run_faithfulness_eval.py --output eval/faithfulness/baseline_before.json
```
- `--use-llm`: Enable span-verified LLM entailment judge (measurement only).
- `--use-embeddings`: Enable embedding cosine similarity upgrade (`UNSUPPORTED -> PARTIALLY_SUPPORTED` only).

## Artifacts
- `baseline_before.json`: Baseline dev evaluation on commit `4765711` validator before Stage 2 fixes.
- `nta_census.json`: Read-only C1–C3 NTA garbled-character census.
