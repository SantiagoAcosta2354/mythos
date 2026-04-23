# MYTHOS Phase 2 Patch Notes

This package upgrades the bootstrap to address the first real issues observed in live runs:

- RIFT now ranks definitional memories more accurately.
- AION now treats definition/comparison/mechanism questions as memory-first.
- A low-cost memory probe upgrades reflex routes when strong memory exists.
- LATTICE now assembles better responses for:
  - `What is ...?`
  - `difference between X and Y`
  - `How does X help/work?`
- Added phrase-boundary matching to avoid false hits such as `symmetric` matching inside `asymmetric`.
- Added regression tests for:
  - exact definition preference
  - memory-first routing for definition questions
  - catastrophic forgetting retrieval

Recommended quick smoke tests after extracting:

```bash
pip install -r requirements.txt
python -m apps.cli.main ingest --text "Catastrophic forgetting happens when a model learns new information and loses performance on previously learned tasks."
python -m apps.cli.main ingest --text "A routing system in AI decides how much computation to spend depending on the complexity of the task."
python -m apps.cli.main ask --text "What is catastrophic forgetting?"
python -m apps.cli.main ask --text "How does a routing system help an efficient AI?"
```
