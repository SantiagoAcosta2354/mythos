# CHANGELOG — Phase 5 v5

## Focus
Phase 5 turns HABIT-Ω from a passive registry into a reusable response stabilizer.

## Main changes
- Added intent-driven habit signatures in `shared/query_analysis.py`.
- Improved candidate collection in `habit/detector.py`.
- Added template selection by intent in `habit/compiler.py`.
- Deduplicated habit registration and improved matching in `habit/executor.py`.
- Applied validated habits inside `lattice/pattern_assembler.py`.
- Added `list-habits` CLI command.
- Added phase 5 tests for habit consolidation and reuse.

## Expected effect
After repeating a family of prompts and running `consolidate-habits`, future answers in that family should become more structurally consistent and include a compact takeaway when appropriate.
