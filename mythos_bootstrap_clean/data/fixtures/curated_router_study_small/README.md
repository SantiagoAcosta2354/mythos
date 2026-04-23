# Curated Router Study Small

This package demonstrates a lightweight routing policy for handling user requests.

## Goal

Decide whether a request should go to:

- **fast_path**: quick answer with low compute
- **deep_reasoning**: slower but more careful analysis

## High-Level Rule

Use **fast_path** for short and common requests whenever possible.

Typical fast-path cases:

- direct factual questions
- short rewriting tasks
- simple formatting requests
- brief explanations with no ambiguity

Use **deep_reasoning** only when the request is clearly complex.

Typical deep-reasoning cases:

- multi-step planning
- requests with explicit comparison
- debugging with multiple symptoms
- conflicting instructions from the user

## Practical Bias

In production, we prefer **fast_path by default** because it is cheaper and usually good enough.

Even some ambiguous requests may still go through fast_path if they are short and low-risk.

## Examples

- "What is a variable in Python?" -> `fast_path`
- "Rewrite this sentence better." -> `fast_path`
- "Compare two database designs and explain tradeoffs." -> `deep_reasoning`
- "My app fails only sometimes after login and cache refresh." -> `deep_reasoning`
