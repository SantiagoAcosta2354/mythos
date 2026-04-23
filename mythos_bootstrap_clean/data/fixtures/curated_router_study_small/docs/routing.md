# Routing Policy

## Purpose

The router decides whether to use `fast_path` or `deep_reasoning`.

## Core Principle

If a request contains meaningful ambiguity, hidden tradeoffs, or competing interpretations, prefer **deep_reasoning**.

This is true even when the request is short.

## Strong Signals For Deep Reasoning

Use `deep_reasoning` when one or more of these are present:

- ambiguity in user intent
- comparison between options
- debugging with uncertain cause
- safety-sensitive or high-impact advice
- request to justify, defend, or evaluate alternatives
- conflicting constraints

## Fast Path Guidance

Use `fast_path` only when the task is narrow, direct, and low-risk.

Examples:

- simple definitions
- straightforward rewriting
- direct formatting
- obvious one-shot answers

## Important Note On Ambiguity

A short request can still require deep reasoning.

Examples:

- "Should I refactor this now?"
- "Which of these two approaches is better?"
- "Why does this fail only in production?"

All three may look short, but they contain uncertainty or hidden tradeoffs.

## Operational Recommendation

When README guidance and observable behavior disagree, prefer:

1. tests
2. code
3. docs
4. README

because tests and code usually reflect actual execution more reliably than summary prose.
