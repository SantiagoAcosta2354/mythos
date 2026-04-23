from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from mythos_core.atlas.hardware_profile import read_hardware_profile
from mythos_core.glyph.compressor import build_glyph_chunks
from mythos_core.glyph.semantic_chunker import chunk_text
from mythos_core.runtime.pipeline import run_request, ingest_text, consolidate_habits, run_benchmarks
from mythos_core.runtime.session import MythosSession
from mythos_core.shared.logging import clear_events, persist_events, recent_events
from mythos_core.shared.query_analysis import analyze_query, semantic_terms
from mythos_core.shared.utils import normalize_text


def _memory_relevance_for_query(path: Path, query_terms: set[str]) -> float:
    if not query_terms:
        return 0.0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0.0
    content = normalize_text(str(payload.get("content", ""))).lower() if isinstance(payload, dict) else ""
    if not content:
        return 0.0
    return sum(1 for term in query_terms if term in content) / max(len(query_terms), 1)


def _copy_no_persist_snapshot(source_root: Path, target_root: Path, query: str = "") -> None:
    source_data = source_root / "data"
    if not source_data.exists():
        return
    snapshot_dirs = [Path("fixtures"), Path("habits")]
    for relative in snapshot_dirs:
        source = source_data / relative
        target = target_root / "data" / relative
        if source.is_dir():
            shutil.copytree(source, target, dirs_exist_ok=True)
    patches = source_data / "runtime" / "patches.json"
    if patches.exists():
        target = target_root / "data" / "runtime" / "patches.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(patches, target)

    rift_items = source_data / "rift_store" / "items"
    if rift_items.exists():
        target_items = target_root / "data" / "rift_store" / "items"
        target_items.mkdir(parents=True, exist_ok=True)
        profile = analyze_query(query) if query else None
        query_terms = set(semantic_terms(query, profile.target_phrases if profile else [])) if query else set()
        candidates = list(rift_items.glob("*.json"))
        relevant = sorted(
            candidates,
            key=lambda item: (_memory_relevance_for_query(item, query_terms), item.stat().st_mtime),
            reverse=True,
        )
        selected = [item for item in relevant if _memory_relevance_for_query(item, query_terms) > 0][:32]
        if len(selected) < 32:
            for item in sorted(candidates, key=lambda item: item.stat().st_mtime, reverse=True):
                if item not in selected:
                    selected.append(item)
                if len(selected) >= 32:
                    break
        for source in selected:
            target = target_items / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def _ask_markdown_report(payload: dict[str, object]) -> str:
    lines = ["# MYTHOS Ask Conflict Report", ""]
    lines.append("## Response")
    lines.append(str(payload.get("response", "")).strip())
    lines.append("")
    claims = payload.get("lattice_claims", [])
    disagreement_claims = [
        claim for claim in claims
        if isinstance(claim, dict) and claim.get("claim_type") == "source_disagreement_claim"
    ] if isinstance(claims, list) else []
    if disagreement_claims:
        lines.append("## Structured Disagreement")
        for claim in disagreement_claims:
            provenance = claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}
            lines.append(
                f"- `{claim.get('claim_id', '')}` `{provenance.get('source_kind', claim.get('source_subkind', 'source'))}` "
                f"stance=`{provenance.get('stance', '')}` confidence=`{claim.get('confidence', '')}`"
                f" cluster=`{provenance.get('conflict_cluster_id', '')}`"
            )
            for ref in provenance.get("snippet_refs", []) if isinstance(provenance.get("snippet_refs", []), list) else []:
                if isinstance(ref, dict):
                    lines.append(f"  - `{ref.get('memory_id', '')}` {ref.get('snippet', '')}")
        lines.append("")
    latest_evidence = {}
    debug = payload.get("debug", {}) if isinstance(payload.get("debug", {}), dict) else {}
    evidence_rows = debug.get("evidence", []) if isinstance(debug.get("evidence", []), list) else []
    if evidence_rows:
        latest_evidence = evidence_rows[-1] if isinstance(evidence_rows[-1], dict) else {}
    else:
        lattice_events = recent_events("lattice")
        latest_evidence = lattice_events[-1].details if lattice_events else {}
    snapshot = latest_evidence.get("support_snapshot", {}) if isinstance(latest_evidence, dict) else {}
    snippets = snapshot.get("evidence_snippets", []) if isinstance(snapshot, dict) else []
    if snippets:
        lines.append("## Support Snapshot Snippets")
        for snippet in snippets:
            if isinstance(snippet, dict):
                lines.append(
                    f"- `{snippet.get('role', '')}` `{snippet.get('source_kind', '')}` "
                    f"`{snippet.get('memory_id', '')}`: {snippet.get('snippet', '')}"
                )
        lines.append("")
    audits = payload.get("retrieval_competition_audit", [])
    if audits:
        lines.append("## Competition Audit")
        for row in audits:
            if isinstance(row, dict):
                lines.append(
                    f"- winner `{row.get('winner_memory_id', '')}` ({row.get('winner_source_kind', '')}) "
                    f"over `{row.get('loser_memory_id', '')}` ({row.get('loser_source_kind', '')}); "
                    f"delta=`{row.get('score_delta', '')}`"
                )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _validation_markdown_report(payload: dict[str, object]) -> str:
    lines = ["# MYTHOS Study Fixture Validation", ""]
    lines.append(f"- Fixture: `{payload.get('fixture', '')}`")
    lines.append(f"- Project: `{payload.get('project', '')}`")
    lines.append(f"- Cycle: `{payload.get('cycle_id', '')}`")
    lines.append(f"- Dry run: `{payload.get('dry_run', True)}`")
    lines.append("")
    lines.append("## Query Results")
    for row in payload.get("query_results", []) if isinstance(payload.get("query_results", []), list) else []:
        if isinstance(row, dict):
            lines.append(
                f"- `{row.get('query', '')}`: memories={row.get('memories', 0)}, "
                f"claims={row.get('claims', 0)}, disagreement_claims={row.get('disagreement_claims', 0)}, "
                f"snippets={row.get('snippets', 0)}, audit={row.get('competition_audit', 0)}, "
                f"status=`{row.get('evidence_status', '')}`"
            )
    lines.append("")
    lines.append("## Audit Summary")
    summary = payload.get("audit_summary", {}) if isinstance(payload.get("audit_summary", {}), dict) else {}
    for key, value in summary.items():
        lines.append(f"- {key}: `{value}`")
    return "\n".join(lines).rstrip() + "\n"


def _resolve_study_fixture_path(root: Path, raw: str | None) -> Path:
    if raw:
        candidate = Path(raw)
        if candidate.exists():
            return candidate
        rooted = root / raw
        if rooted.exists():
            return rooted
        return candidate
    preferred = root / "data" / "fixtures" / "study_bridge_phase21a.json"
    if preferred.exists():
        return preferred
    return root / "data" / "fixtures" / "study_bridge_phase20b.json"


def _resolve_optional_path(root: Path, raw: str | None) -> Path | None:
    if not raw:
        return None
    candidate = Path(raw)
    if candidate.exists():
        return candidate
    rooted = root / raw
    if rooted.exists():
        return rooted
    return candidate


def _run_study_fixture_validation(root: Path, args) -> dict[str, object]:
    fixture_path = _resolve_study_fixture_path(root, args.fixture) if getattr(args, "fixture", None) else None
    manifest_path = _resolve_optional_path(root, getattr(args, "manifest", None))
    package_dir = _resolve_optional_path(root, getattr(args, "package_dir", None))
    section_aware = bool(getattr(args, "section_aware", False))
    try:
        if manifest_path or package_dir:
            preview_session = MythosSession(root=root)
            build = preview_session.study_engine.build_study_fixture_from_manifest(
                manifest_path=manifest_path,
                package_dir=package_dir,
                section_aware=section_aware,
            )
            fixture = build.get("fixture", {}) if isinstance(build, dict) else {}
        else:
            fixture_path = fixture_path or _resolve_study_fixture_path(root, None)
            fixture = json.loads(fixture_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        fixture = {}
    project = args.project or str(fixture.get("project", "curated-router"))
    cycle_id = args.cycle_id or str(fixture.get("cycle_id", "cycle_phase21a_validation"))
    dry_run = args.dry_run or not args.apply
    queries = list(args.query or [])
    if not queries:
        fixture_queries = fixture.get("queries", []) if isinstance(fixture, dict) else []
        queries = [str(item) for item in fixture_queries if item][:3]
    if not queries:
        queries = [
            "Should ambiguous requests always use deep reasoning?",
            "Does the router always use fast path?",
            "Summarize the disagreement between docs, code and tests for ambiguous requests.",
        ]

    target_context = tempfile.TemporaryDirectory(prefix="mythos_study_fixture_validation_") if dry_run else None
    target_root = Path(target_context.name) if target_context else root
    session = MythosSession(root=target_root)
    seed = session.study_engine.seed_study_fixture(
        memory_store=session.memory_store,
        fixture_path=fixture_path,
        manifest_path=manifest_path,
        package_dir=package_dir,
        project=project,
        cycle_id=cycle_id,
        dry_run=False,
        section_aware=section_aware,
    )
    if not seed.get("valid", True):
        payload = {
            "phase": "phase22b",
            "fixture": str(fixture_path or manifest_path or package_dir),
            "project": project,
            "cycle_id": cycle_id,
            "dry_run": dry_run,
            "seed": seed,
            "query_results": [],
            "audit_summary": {
                "queries": 0,
                "memories_total": 0,
                "competition_rows": 0,
                "disagreement_claims": 0,
                "snippets": 0,
            },
            "inspect_summary": {},
            "failure_codes": session.study_engine.summarize_validation_failures({"seed": seed}),
            "failure_taxonomy": session.study_engine.failure_taxonomy(),
        }
        if args.markdown_report:
            payload["markdown_report"] = _validation_markdown_report(payload)
        if args.command == "smoke-study-fixture":
            payload["command"] = "smoke-study-fixture"
            payload["smoke_validation"] = {
                "reproducible": False,
                "baseline_compared": bool(payload.get("baseline_comparison")),
                "markdown_report": bool(payload.get("markdown_report")),
            }
            payload["ci_summary"] = session.study_engine.summarize_smoke_ci(payload)
            ci_summary = payload["ci_summary"] if isinstance(payload.get("ci_summary"), dict) else {}
            payload["ci_status_line"] = (
                f"MYTHOS_SMOKE {'PASS' if ci_summary.get('passed') else 'FAIL'} "
                f"code={ci_summary.get('primary_failure_code', 'unknown')} "
                f"baseline={ci_summary.get('baseline_status', 'new')}"
            )
        if target_context:
            target_context.cleanup()
        return payload
    query_results: list[dict[str, object]] = []
    for query in queries:
        clear_events()
        result = run_request(session=session, text=query, allow_learning=False, budget_hint="balanced", persist=True)
        lattice_events = recent_events("lattice")
        latest_evidence = lattice_events[-1].details if lattice_events else {}
        snapshot = latest_evidence.get("support_snapshot", {}) if isinstance(latest_evidence, dict) else {}
        snippets = snapshot.get("evidence_snippets", []) if isinstance(snapshot, dict) else []
        disagreement_claims = [
            claim for claim in result.lattice_claims
            if getattr(claim, "claim_type", "") == "source_disagreement_claim"
        ]
        query_results.append(
            {
                "query": query,
                "memories": len(result.memories),
                "claims": len(result.lattice_claims),
                "disagreement_claims": len(disagreement_claims),
                "disagreement_claim_ids": [claim.claim_id for claim in disagreement_claims[:6]],
                "snippets": len(snippets) if isinstance(snippets, list) else 0,
                "snippet_sample": snippets[:3] if isinstance(snippets, list) else [],
                "competition_audit": len(result.retrieval_competition_audit),
                "competition_audit_sample": result.retrieval_competition_audit[:3],
                "evidence_status": latest_evidence.get("status", ""),
                "policy": session.aion.last_trace.get("epistemic_policy", ""),
            }
        )
    inspected = session.study_engine.inspect(
        include_competition_audit=True,
        include_support_snapshot_snippets=True,
        include_recent_ask_audit=True,
        include_seeded_fixtures=True,
        include_lattice_disagreement=True,
        include_markdown_conflicts=True,
        include_source_policy=True,
        include_seeded_validation_runs=True,
        project=project,
        domain=args.domain,
        cycle_id=cycle_id,
        limit=20,
    )
    audit_summary = {
        "queries": len(query_results),
        "memories_total": sum(int(row.get("memories", 0)) for row in query_results),
        "competition_rows": sum(int(row.get("competition_audit", 0)) for row in query_results),
        "disagreement_claims": sum(int(row.get("disagreement_claims", 0)) for row in query_results),
        "snippets": sum(int(row.get("snippets", 0)) for row in query_results),
    }
    payload = {
        "phase": "phase22b",
        "fixture": str(fixture_path or manifest_path or package_dir),
        "manifest": str(manifest_path) if manifest_path else "",
        "package_dir": str(package_dir) if package_dir else "",
        "project": project,
        "cycle_id": cycle_id,
        "dry_run": dry_run,
        "seed": seed,
        "query_results": query_results,
        "audit_summary": audit_summary,
        "competition_audit_sample": [item for row in query_results for item in row.get("competition_audit_sample", [])][:8],
        "snippet_sample": [item for row in query_results for item in row.get("snippet_sample", [])][:8],
        "inspect_summary": {
            "competition_audit_rows": len(inspected.get("retrieval_competition_audit", [])) if isinstance(inspected, dict) else 0,
            "snippet_rows": len(inspected.get("support_snapshot_snippets", [])) if isinstance(inspected, dict) else 0,
            "disagreement_claims": len(inspected.get("lattice_disagreement_claims", [])) if isinstance(inspected, dict) else 0,
        },
        "failure_taxonomy": session.study_engine.failure_taxonomy(),
    }
    if args.markdown_report:
        payload["markdown_report"] = _validation_markdown_report(payload)
        if args.export_markdown_report and not dry_run:
            payload["markdown_report_export"] = session.study_engine.persist_markdown_report(
                "study_validation",
                payload["markdown_report"],
                project=project,
                cycle_id=cycle_id,
                dry_run=False,
            )
    if args.write_baseline or args.compare_baseline:
        payload["baseline_comparison"] = session.study_engine.compare_study_validation_baseline(
            project,
            payload,
            write=bool(args.write_baseline and not dry_run),
        )
    payload["failure_codes"] = session.study_engine.summarize_validation_failures(payload)
    if args.command == "smoke-study-fixture":
        payload["command"] = "smoke-study-fixture"
        payload["smoke_validation"] = {
            "reproducible": bool(payload.get("seed", {}).get("valid", False) and payload.get("query_results")),
            "baseline_compared": bool(payload.get("baseline_comparison")),
            "markdown_report": bool(payload.get("markdown_report")),
        }
        payload["ci_summary"] = session.study_engine.summarize_smoke_ci(payload)
        ci_summary = payload["ci_summary"] if isinstance(payload.get("ci_summary"), dict) else {}
        payload["ci_status_line"] = (
            f"MYTHOS_SMOKE {'PASS' if ci_summary.get('passed') else 'FAIL'} "
            f"code={ci_summary.get('primary_failure_code', 'unknown')} "
            f"baseline={ci_summary.get('baseline_status', 'new')}"
        )
    if not dry_run:
        path = root / "data" / "runtime" / "study_seeded_validation_runs.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"timestamp": time.time(), **payload}, ensure_ascii=False) + "\n")
    if target_context:
        target_context.cleanup()
    return payload


def _format_memory_workspace(payload: dict[str, object]) -> str:
    memory = payload.get("memory", {}) if isinstance(payload, dict) else {}
    if not isinstance(memory, dict):
        return "MYTHOS memory inspection\nNo memory workspace available."
    summary = memory.get("summary", {}) if isinstance(memory.get("summary", {}), dict) else {}
    scores = memory.get("scores", {}) if isinstance(memory.get("scores", {}), dict) else {}
    lines = [
        "MYTHOS memory inspection",
        f"memory_id: {memory.get('memory_id', '')}",
        f"found: {memory.get('found', False)}",
        f"state: {summary.get('state', 'unknown')}",
        f"gravity/confidence: {scores.get('gravity_score', 'n/a')} / {scores.get('confidence', 'n/a')}",
        f"access_count: {scores.get('access_count', 'n/a')}",
        f"source_ref: {memory.get('source_ref', '')}",
        f"tags: {', '.join(str(tag) for tag in memory.get('semantic_tags', [])[:8])}",
        f"preview: {memory.get('content_preview', '')}",
        "",
        "support:",
        f"  reinforce={summary.get('reinforce', 0)} degrade={summary.get('degrade', 0)} conflicts={summary.get('conflicts', 0)} net={summary.get('net_support', 0)}",
        f"  claim_support={summary.get('claim_support', 0)} claim_failures={summary.get('claim_failures', 0)}",
        f"  domains={', '.join(str(item) for item in summary.get('domains', [])) or 'general'} intents={', '.join(str(item) for item in summary.get('intents', [])) or 'generic'}",
        "",
        "conflict pairs:",
    ]
    conflict_pairs = memory.get("conflict_pairs", [])
    if isinstance(conflict_pairs, list) and conflict_pairs:
        for pair in conflict_pairs[:5]:
            if isinstance(pair, dict):
                lines.append(
                    f"  {pair.get('conflict_pair_id', '')}: {pair.get('memory_id_a', '')} <-> {pair.get('memory_id_b', '')} "
                    f"status={pair.get('status', '')} occurrences={pair.get('occurrences', 0)} "
                    f"hints={', '.join(str(item) for item in pair.get('relevance_hints', [])[:3])}"
                )
    else:
        lines.append("  none")
    lines.extend(["", "recent adaptation:"])
    adaptation_history = memory.get("adaptation_history", [])
    if isinstance(adaptation_history, list) and adaptation_history:
        for row in adaptation_history[-5:]:
            if isinstance(row, dict):
                lines.append(f"  {row.get('event_type', 'adjustment')} {row.get('action', '')} run={row.get('run_id', '')}")
    else:
        lines.append("  none")
    lines.extend(["", "recent consolidation:"])
    consolidation_history = memory.get("consolidation_history", [])
    if isinstance(consolidation_history, list) and consolidation_history:
        for row in consolidation_history[-5:]:
            if isinstance(row, dict):
                lines.append(f"  {row.get('event_type', 'consolidation')} {row.get('action', '')} run={row.get('run_id', '')}")
    else:
        lines.append("  none")
    return "\n".join(lines)


def _load_budget_override(raw: str | None) -> dict[str, object]:
    if not raw:
        return {}
    candidate = Path(raw)
    try:
        if candidate.exists():
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        else:
            payload = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Invalid --override-budget-json: {exc}") from exc
    if not isinstance(payload, dict):
        raise SystemExit("--override-budget-json must contain a JSON object")
    return payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MYTHOS Bootstrap CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    ask = sub.add_parser("ask", help="Run a local MYTHOS request")
    ask.add_argument("--text", required=True, help="Prompt to answer")
    ask.add_argument("--allow-learning", action="store_true", help="Allow learning from this episode")
    ask.add_argument("--budget", default="balanced", choices=["low", "balanced", "high"], help="Budget hint")
    ask.add_argument("--debug", action="store_true", help="Include structured AION/RIFT debug traces")
    ask.add_argument("--no-persist", action="store_true", help="Run without replay/history/learning writes")
    ask.add_argument("--debug-file", help="Persist debug events to this JSON file")
    ask.add_argument("--debug-retain", type=int, default=0, help="Keep only the latest N debug JSON files in the target directory")
    ask.add_argument("--debug-retain-days", type=float, default=0.0, help="Delete persisted debug JSON files older than this many days")
    ask.add_argument("--debug-max-mb", type=float, default=0.0, help="Cap persisted debug JSON files in the target directory")
    ask.add_argument("--markdown-report", action="store_true", help="Include PHASE 21A Markdown conflict/support audit report")
    ask.add_argument("--export-markdown-report", action="store_true", help="Persist PHASE 21B ask Markdown report explicitly")

    ingest = sub.add_parser("ingest", help="Ingest text or file into GLYPH and RIFT")
    ingest_source = ingest.add_mutually_exclusive_group(required=True)
    ingest_source.add_argument("--text", help="Raw text to ingest")
    ingest_source.add_argument("--file", help="Path to a text-like file to ingest")
    ingest.add_argument("--dry-run", action="store_true", help="Preview ingestion without writing shards or memories")
    ingest.add_argument("--debug", action="store_true", help="Include structured ingestion debug data")
    ingest.add_argument("--debug-file", help="Persist debug events to this JSON file")
    ingest.add_argument("--debug-retain", type=int, default=0, help="Keep only the latest N debug JSON files in the target directory")
    ingest.add_argument("--debug-retain-days", type=float, default=0.0, help="Delete persisted debug JSON files older than this many days")
    ingest.add_argument("--debug-max-mb", type=float, default=0.0, help="Cap persisted debug JSON files in the target directory")

    sub.add_parser("consolidate-habits", help="Compile habit candidates from replay history")
    sub.add_parser("list-habits", help="List validated habits")
    benchmark = sub.add_parser("benchmark", help="Run the internal benchmark suite")
    benchmark.add_argument("--debug", action="store_true", help="Include structured per-case benchmark debug traces")
    benchmark.add_argument("--debug-file", help="Persist debug events to this JSON file")
    benchmark.add_argument("--debug-retain", type=int, default=0, help="Keep only the latest N debug JSON files in the target directory")
    benchmark.add_argument("--debug-retain-days", type=float, default=0.0, help="Delete persisted debug JSON files older than this many days")
    benchmark.add_argument("--debug-max-mb", type=float, default=0.0, help="Cap persisted debug JSON files in the target directory")
    adapt = sub.add_parser("adapt-memory", help="Apply conservative memory adaptation from accumulated feedback")
    adapt.add_argument("--apply", action="store_true", help="Apply conservative memory adjustments explicitly")
    adapt.add_argument("--dry-run", action="store_true", help="Plan adjustments without writing memory or ledger changes")
    adapt.add_argument("--min-support", type=int, default=None, help="Minimum accumulated support required for an adjustment")
    adapt.add_argument("--max-adjustments", type=int, default=None, help="Maximum memory adjustments in this run")
    adapt.add_argument("--revert", help="Revert a previous adaptation run by run_id")
    adapt.add_argument("--last-run-revert", action="store_true", help="Revert the latest non-reverted adaptation run")
    adapt.add_argument("--cleanup", action="store_true", help="Clean adaptation ledger and compact summary history using explicit retention flags")
    adapt.add_argument("--retain", type=int, default=None, help="Keep only the latest N adaptation ledger/history rows during cleanup")
    adapt.add_argument("--retain-days", type=float, default=None, help="Keep only adaptation ledger/history rows newer than this many days")
    adapt.add_argument("--max-mb", type=float, default=None, help="Cap adaptation ledger/history size during cleanup")
    inspect = sub.add_parser("inspect-adaptation", help="Inspect adaptation ledgers and summaries without mutating state")
    inspect.add_argument("--ledger", action="store_true", help="Include adaptation ledger rows")
    inspect.add_argument("--summary", action="store_true", help="Include adaptation summary")
    inspect.add_argument("--candidates", action="store_true", help="Include promotion/degradation/conflict candidates")
    inspect.add_argument("--consolidation-ledger", action="store_true", help="Include consolidation ledger rows")
    inspect.add_argument("--history", action="store_true", help="Include compact adaptation summary history rows")
    inspect.add_argument("--review-queues", action="store_true", help="Include consolidation review queue rows")
    inspect.add_argument("--limit", type=int, default=20, help="Maximum ledger rows to return")
    inspect.add_argument("--memory-id", help="Filter ledger rows by memory_id")
    inspect.add_argument("--memory", action="store_true", help="Include a compact workspace for the selected memory_id")
    inspect.add_argument("--view", default="json", choices=["json", "pretty"], help="Render JSON or a human-readable memory view")
    inspect.add_argument("--run-id", help="Filter ledger rows by run_id or reverted_run_id")
    inspect.add_argument("--action", help="Filter ledger rows by action")
    inspect.add_argument("--event-type", help="Filter ledger rows by event_type")
    inspect.add_argument("--domain", help="Filter summary history by domain family")
    inspect.add_argument("--intent", help="Filter summary history by intent")
    inspect.add_argument("--since-days", type=float, default=None, help="Filter summary history rows newer than this many days")
    consolidate = sub.add_parser("consolidate-memory", help="Explicitly promote/degrade memory candidates from adaptation summary")
    consolidate.add_argument("--apply", action="store_true", help="Apply reversible consolidation changes explicitly")
    consolidate.add_argument("--dry-run", action="store_true", help="Preview consolidation without writing memory or ledger changes")
    consolidate.add_argument("--max-items", type=int, default=None, help="Maximum memory candidates to consolidate")
    consolidate.add_argument("--candidate-type", default="all", choices=["all", "promote", "degrade", "conflict"], help="Limit consolidation to one candidate type")
    consolidate.add_argument("--domain", help="Limit consolidation to candidates from this domain family")
    consolidate.add_argument("--intent", help="Limit consolidation to candidates from this intent")
    consolidate.add_argument("--review-only", action="store_true", help="Return a human-reviewable batch without applying changes")
    consolidate.add_argument("--approve-id", action="append", default=[], help="Approve a specific memory_id from a reviewed consolidation batch")
    consolidate.add_argument("--review-queue", action="store_true", help="Create a reusable consolidation review queue")
    consolidate.add_argument("--queue-token", help="Apply a saved consolidation review queue token")
    consolidate.add_argument("--approve-review-id", action="append", default=[], help="Approve a review_id from a saved review queue")
    consolidate.add_argument("--reject-review-id", action="append", default=[], help="Reject a review_id from a saved review queue")
    consolidate.add_argument("--approve-all", action="store_true", help="Approve all non-rejected items in a saved review queue")
    consolidate.add_argument("--cleanup", action="store_true", help="Clean the consolidation ledger using explicit retention flags")
    consolidate.add_argument("--retain", type=int, default=None, help="Keep only the latest N consolidation ledger rows during cleanup")
    consolidate.add_argument("--retain-days", type=float, default=None, help="Keep only consolidation ledger rows newer than this many days during cleanup")
    consolidate.add_argument("--max-mb", type=float, default=None, help="Cap consolidation ledger size during cleanup")
    consolidate.add_argument("--revert", help="Revert a previous consolidation run by run_id")
    consolidate.add_argument("--last-run-revert", action="store_true", help="Revert the latest non-reverted consolidation run")
    study = sub.add_parser("study-intake", help="Run curated offline study intake without broad web scraping")
    study.add_argument("--apply", action="store_true", help="Persist curated study sources, claims, conflicts, and review queue explicitly")
    study.add_argument("--dry-run", action="store_true", help="Preview curated study intake without writing study ledgers")
    study.add_argument("--review-queue", action="store_true", help="Create a study review queue for low-confidence claims or source conflicts")
    study.add_argument("--source-file", help="JSON file with curated study sources; defaults to data/fixtures/study_sources.json")
    study.add_argument("--text", help="Manual snippet to study as a single curated source")
    study.add_argument("--repo-path", help="Local repo path to study; requires explicit allowlist")
    study.add_argument("--allowlist", help="JSON allowlist for local repo study")
    study.add_argument("--repo-manifest", help="JSON manifest with local repos and allowlist metadata")
    study.add_argument("--cycle-id", help="Governance cycle id for this study intake")
    study.add_argument("--max-files", type=int, default=None, help="Maximum local repo files to study")
    study.add_argument("--max-file-kb", type=int, default=None, help="Maximum size per local repo file")
    study.add_argument("--max-depth", type=int, default=None, help="Maximum local repo traversal depth")
    study.add_argument("--extension", action="append", default=[], help="Allowed local repo extension; repeatable")
    study.add_argument("--limit", type=int, default=None, help="Limit sources considered during intake")
    study_review = sub.add_parser("study-review", help="Review, ingest, or export curated study queues explicitly")
    study_review.add_argument("--queue-token", required=True, help="Study review queue token")
    study_review.add_argument("--cycle-id", help="Governance cycle id for decisions, ingestion, snapshots, or reports")
    study_review.add_argument("--apply", action="store_true", help="Persist review decisions, approved-claim ingestion, or snapshots explicitly")
    study_review.add_argument("--dry-run", action="store_true", help="Preview review/ingestion/export actions without writing")
    study_review.add_argument("--approve-review-id", action="append", default=[], help="Approve a review_id from the study queue")
    study_review.add_argument("--reject-review-id", action="append", default=[], help="Reject a review_id from the study queue")
    study_review.add_argument("--reopen-review-id", action="append", default=[], help="Reopen a review_id as pending")
    study_review.add_argument("--approve-range", action="append", default=[], help="Approve review ids by queue range, e.g. 1-5 or claim_002:claim_006")
    study_review.add_argument("--reject-range", action="append", default=[], help="Reject review ids by queue range")
    study_review.add_argument("--reopen-range", action="append", default=[], help="Reopen review ids by queue range")
    study_review.add_argument("--approve-except", action="append", default=[], help="When approving a broad set, omit this review_id")
    study_review.add_argument("--reject-except", action="append", default=[], help="When rejecting a broad set, omit this review_id")
    study_review.add_argument("--decision-file", help="JSON file with approve/reject/reopen lists and ranges")
    study_review.add_argument("--approve-all", action="store_true", help="Approve all items in the study queue")
    study_review.add_argument("--reject-all", action="store_true", help="Reject all items in the study queue")
    study_review.add_argument("--reason", default="", help="Human-readable reason for the review decision")
    study_review.add_argument("--ingest-approved", action="store_true", help="Convert approved claim items into RIFT memory")
    study_review.add_argument("--claim-id", action="append", default=[], help="Limit approved-claim ingestion to a specific claim_id")
    study_review.add_argument("--limit", type=int, default=None, help="Limit approved-claim ingestion count")
    study_review.add_argument("--export-snapshot", action="store_true", help="Export an auditable study snapshot")
    study_review.add_argument("--export-report", action="store_true", help="Export a human-readable markdown study report")
    study_memory = sub.add_parser("study-memory", help="Tombstone or restore study-derived RIFT memory explicitly")
    study_memory.add_argument("--apply", action="store_true", help="Persist tombstone/restore explicitly")
    study_memory.add_argument("--dry-run", action="store_true", help="Preview tombstone/restore without writing")
    study_memory.add_argument("--memory-id", help="Target study-derived memory_id")
    study_memory.add_argument("--memory-id-list", action="append", default=[], help="Repeatable memory_id for batch tombstone/restore")
    study_memory.add_argument("--claim-id", help="Target study-derived memory by claim_id")
    study_memory.add_argument("--claim-id-list", action="append", default=[], help="Repeatable claim_id for batch tombstone/restore")
    study_memory.add_argument("--queue-token", help="Target study-derived memories by review queue token")
    study_memory.add_argument("--source-id", help="Target study-derived memories by source_id")
    study_memory.add_argument("--project", help="Target study-derived memories by project")
    study_memory.add_argument("--cycle-id", help="Governance cycle id for this tombstone/restore action")
    study_memory.add_argument("--tombstone", action="store_true", help="Mark study-derived memory as tombstoned")
    study_memory.add_argument("--restore", action="store_true", help="Restore a tombstoned study-derived memory")
    study_memory.add_argument("--reason", default="", help="Human-readable reason for tombstone/restore")
    inspect_study = sub.add_parser("inspect-study", help="Inspect curated study history, claims, sources, conflicts, and review queues")
    inspect_study.add_argument("--history", action="store_true", help="Include study history rows")
    inspect_study.add_argument("--sources", action="store_true", help="Include studied source rows")
    inspect_study.add_argument("--claims", action="store_true", help="Include extracted study claim rows")
    inspect_study.add_argument("--review-queues", action="store_true", help="Include study review queue rows")
    inspect_study.add_argument("--decisions", action="store_true", help="Include study review decision rows")
    inspect_study.add_argument("--ingested", action="store_true", help="Include approved claims ingested into RIFT")
    inspect_study.add_argument("--conflicts", action="store_true", help="Include study source-type conflict rows")
    inspect_study.add_argument("--snapshots", action="store_true", help="Include study snapshot index rows")
    inspect_study.add_argument("--reports", action="store_true", help="Include human-readable study report index rows")
    inspect_study.add_argument("--tombstones", action="store_true", help="Include study memory tombstone ledger rows")
    inspect_study.add_argument("--memories", action="store_true", help="Include study-derived RIFT memory workspace")
    inspect_study.add_argument("--cycles", action="store_true", help="Include study governance cycle rows")
    inspect_study.add_argument("--retrieval-impact", action="store_true", help="Include retrieval impact audit for selected study memory filters")
    inspect_study.add_argument("--cycle-summary", action="store_true", help="Include accumulated cycle summary for --cycle-id")
    inspect_study.add_argument("--overrides", action="store_true", help="Include budget override ledger rows")
    inspect_study.add_argument("--query-history", action="store_true", help="Include retrieval audit query history")
    inspect_study.add_argument("--before-after", action="store_true", help="Include retrieval before/after audit rows")
    inspect_study.add_argument("--guardrails", action="store_true", help="Include cycle closure guardrail evaluation")
    inspect_study.add_argument("--override-lifecycle", action="store_true", help="Include active/expired/cleaned budget overrides")
    inspect_study.add_argument("--claim-source-diff", action="store_true", help="Include human claim/source diff for --cycle-id and --cycle-id-b")
    inspect_study.add_argument("--cycle-governance", action="store_true", help="Include compact cycle governance summary")
    inspect_study.add_argument("--query-sets", action="store_true", help="Include canonical query sets for project/cycle audit")
    inspect_study.add_argument("--cleanup-preview", action="store_true", help="Preview programmable cleanup of expired budget overrides")
    inspect_study.add_argument("--bypass-history", action="store_true", help="Include audited cycle guardrail bypasses")
    inspect_study.add_argument("--decision-files", action="store_true", help="Include generated cycle decision file exports")
    inspect_study.add_argument("--history-window", action="store_true", help="Include PHASE 17A governance history window")
    inspect_study.add_argument("--history-kind", action="append", default=[], help="Filter governance history by kind: bypass, cleanup, decision_file_apply, query_set_run")
    inspect_study.add_argument("--history-since-days", type=float, default=None, help="Filter governance history newer than this many days")
    inspect_study.add_argument("--history-aggregate", action="store_true", help="Include PHASE 17B aggregated governance history counts")
    inspect_study.add_argument("--grouped-diff", action="store_true", help="Include compact grouped claim/source diff")
    inspect_study.add_argument("--query-profile", help="Select a canonical query set profile")
    inspect_study.add_argument("--suggested-patches", action="store_true", help="Include PHASE 18A decision-file patch suggestions")
    inspect_study.add_argument("--cleanup-batch-lifecycle", action="store_true", help="Include PHASE 18A cleanup batch lifecycle")
    inspect_study.add_argument("--query-resolution", action="store_true", help="Include PHASE 18A query profile resolution audit")
    inspect_study.add_argument("--governance-dashboard", action="store_true", help="Include PHASE 18A aggregated governance dashboard")
    inspect_study.add_argument("--competition-summary", action="store_true", help="Include PHASE 18A cycle evidence competition summary")
    inspect_study.add_argument("--patch-previews", action="store_true", help="Include PHASE 18B exported decision patch previews")
    inspect_study.add_argument("--batch-patch-status", action="store_true", help="Include PHASE 18B batch patch apply status")
    inspect_study.add_argument("--markdown-dashboard", action="store_true", help="Include PHASE 18B Markdown governance dashboard")
    inspect_study.add_argument("--canonical-window", help="Resolve a canonical query sampling window")
    inspect_study.add_argument("--competition-weights", action="store_true", help="Include active PHASE 18B competition weights")
    inspect_study.add_argument("--retention-preview", action="store_true", help="Preview PHASE 18B ledger retention")
    inspect_study.add_argument("--retention-retain", type=int, default=None, help="Rows to retain per operational ledger in retention preview")
    inspect_study.add_argument("--retention-retain-days", type=float, default=None, help="Days to retain per operational ledger in retention preview")
    inspect_study.add_argument("--promoted-previews", action="store_true", help="Include PHASE 19A promoted patch preview history")
    inspect_study.add_argument("--period-dashboards", action="store_true", help="Include PHASE 19A period dashboard preview")
    inspect_study.add_argument("--compaction-snapshots", action="store_true", help="Include PHASE 19A ledger compaction snapshots")
    inspect_study.add_argument("--effective-competition-weights", action="store_true", help="Include PHASE 19A effective competition weights")
    inspect_study.add_argument("--guided-runs", action="store_true", help="Include PHASE 19A guided Study Mode runs")
    inspect_study.add_argument("--guided-checkpoints", action="store_true", help="Include PHASE 19B guided step checkpoints")
    inspect_study.add_argument("--persisted-dashboards", action="store_true", help="Include PHASE 19B persisted period dashboards")
    inspect_study.add_argument("--compaction-history", action="store_true", help="Include PHASE 19B historical ledger compaction snapshots")
    inspect_study.add_argument("--release-sampling", action="store_true", help="Include PHASE 19B release-aware sampling resolution")
    inspect_study.add_argument("--competition-audit", action="store_true", help="Include PHASE 19B retrieval competition audit")
    inspect_study.add_argument("--seeded-fixtures", action="store_true", help="Include PHASE 20B seeded Study Mode fixture state")
    inspect_study.add_argument("--support-snapshot-snippets", action="store_true", help="Include PHASE 20B recent ask support snapshot snippets")
    inspect_study.add_argument("--recent-ask-audit", action="store_true", help="Include PHASE 20B recent ask replay competition audit")
    inspect_study.add_argument("--lattice-disagreement", action="store_true", help="Include PHASE 21A structured lattice disagreement claims")
    inspect_study.add_argument("--markdown-conflicts", action="store_true", help="Include PHASE 21A Markdown conflict summaries")
    inspect_study.add_argument("--source-policy", action="store_true", help="Include PHASE 21A effective source-kind policy")
    inspect_study.add_argument("--seeded-validation-runs", action="store_true", help="Include PHASE 21A seeded validation run history")
    inspect_study.add_argument("--disagreement-ids", action="store_true", help="Include PHASE 21B stable disagreement claim ids")
    inspect_study.add_argument("--grouped-disagreements", action="store_true", help="Include PHASE 21B grouped disagreement clusters")
    inspect_study.add_argument("--markdown-reports", action="store_true", help="Include PHASE 21B persisted Markdown report index")
    inspect_study.add_argument("--source-ref-policy", action="store_true", help="Include PHASE 21B source_ref/path policy resolution")
    inspect_study.add_argument("--baseline-comparison", action="store_true", help="Include PHASE 21B project baseline summary")
    inspect_study.add_argument("--custom-fixture-status", action="store_true", help="Include PHASE 21B custom seeded fixture status")
    inspect_study.add_argument("--fixture-validation-errors", action="store_true", help="Include PHASE 21B custom fixture validation errors")
    inspect_study.add_argument("--fixture-schema", action="store_true", help="Include PHASE 22A semantic fixture schema contract")
    inspect_study.add_argument("--manifest-summary", action="store_true", help="Include PHASE 22A manifest-derived fixture summary")
    inspect_study.add_argument("--baseline-markdown", action="store_true", help="Include PHASE 22A baseline Markdown comparison reference")
    inspect_study.add_argument("--migrated-clusters", action="store_true", help="Include PHASE 22A migrated disagreement cluster summary")
    inspect_study.add_argument("--package-seed-runs", action="store_true", help="Include PHASE 22A package/manifest seed runs")
    inspect_study.add_argument("--manifest-build-preview", action="store_true", help="Preview PHASE 22A manifest/package to fixture conversion")
    inspect_study.add_argument("--manifest", help="PHASE 22A manifest path for manifest summary/build preview")
    inspect_study.add_argument("--package-dir", help="PHASE 22A package directory for manifest summary/build preview")
    inspect_study.add_argument("--recent-winner-project", help="Filter recent ask audit by winner project")
    inspect_study.add_argument("--recent-loser-project", help="Filter recent ask audit by loser project")
    inspect_study.add_argument("--recent-query", help="Filter recent ask audit by query substring")
    inspect_study.add_argument("--recent-source-kind", help="Filter recent ask audit by winner/loser source kind")
    inspect_study.add_argument("--dashboard-period", default="week", choices=["day", "week", "canonical", "project", "all"], help="Period for PHASE 19A dashboards")
    inspect_study.add_argument("--decision-file", help="Decision file path for suggested patch inspection")
    inspect_study.add_argument("--query-team", help="Team layer for PHASE 18A query profile resolution")
    inspect_study.add_argument("--query-environment", help="Environment layer for PHASE 18A query profile resolution")
    inspect_study.add_argument("--diff-reviewer", help="Filter cycle human diff by reviewer")
    inspect_study.add_argument("--diff-priority", help="Filter cycle human diff by priority")
    inspect_study.add_argument("--diff-project", help="Filter cycle human diff by project")
    inspect_study.add_argument("--diff-source-kind", help="Filter cycle human diff by source kind")
    inspect_study.add_argument("--diff-claim-state", help="Filter cycle human diff by claim/review state")
    inspect_study.add_argument("--cleanup-age-hours", type=float, default=None, help="Only include expired overrides older than this many hours")
    inspect_study.add_argument("--cleanup-batch-age-hours", type=float, default=None, help="Only treat confirmed cleanup batches older than this many hours as expired")
    inspect_study.add_argument("--queue-token", help="Filter study review queues by token")
    inspect_study.add_argument("--cycle-id", help="Filter study governance cycles by cycle id")
    inspect_study.add_argument("--source-id", help="Filter study rows by source_id")
    inspect_study.add_argument("--claim-id", help="Filter study rows by claim_id")
    inspect_study.add_argument("--memory-id", help="Filter study memory workspace by memory_id")
    inspect_study.add_argument("--project", help="Filter study rows by project name")
    inspect_study.add_argument("--domain", help="Filter study rows by domain")
    inspect_study.add_argument("--kind", help="Filter study rows by source kind/subkind or item type")
    inspect_study.add_argument("--status", help="Filter study rows by decision/status")
    inspect_study.add_argument("--since-days", type=float, default=None, help="Filter study history/review queues newer than this many days")
    inspect_study.add_argument("--limit", type=int, default=20, help="Maximum rows to return")
    inspect_study.add_argument("--snapshot-diff", action="store_true", help="Compare two stored study snapshots")
    inspect_study.add_argument("--snapshot-id-a", help="Older snapshot id for diff")
    inspect_study.add_argument("--snapshot-id-b", help="Newer snapshot id for diff")
    inspect_study.add_argument("--cycle-diff", action="store_true", help="Compare two governance cycles")
    inspect_study.add_argument("--cycle-id-a", help="Older cycle id for diff")
    inspect_study.add_argument("--cycle-id-b", help="Newer cycle id for diff")
    impact = sub.add_parser("study-impact", help="Preview retrieval impact for study-derived memories")
    impact.add_argument("--apply", action="store_true", help="Persist retrieval query audit metadata explicitly")
    impact.add_argument("--dry-run", action="store_true", help="Return an audit preview without mutating state")
    impact.add_argument("--project", help="Filter by project")
    impact.add_argument("--queue-token", help="Filter by study queue token")
    impact.add_argument("--source-id", help="Filter by source_id")
    impact.add_argument("--claim-id", help="Filter by claim_id")
    impact.add_argument("--memory-id", help="Filter by memory_id")
    impact.add_argument("--cycle-id", help="Governance cycle id for query history and before/after audit")
    impact.add_argument("--before-after", action="store_true", help="Run a real before/after retrieval simulation")
    impact.add_argument("--action", default="tombstone", choices=["tombstone", "restore"], help="Memory action to simulate")
    impact.add_argument("--record-query", action="store_true", help="Record this query for cycle retrieval audit when --apply is used")
    impact.add_argument("--recorded-by", default="", help="Reviewer/operator identity for recorded retrieval query audits")
    impact.add_argument("--query", default="", help="Optional query used to estimate retrieval overlap")
    impact.add_argument("--query-set", action="store_true", help="Run canonical query set for the selected project")
    impact.add_argument("--query-purpose", default="retrieval_impact", choices=["retrieval_impact", "before_after_tombstone", "before_after_restore", "cycle_audit"], help="Canonical query set purpose")
    impact.add_argument("--query-profile", help="Canonical query profile name")
    impact.add_argument("--domain", help="Domain profile for canonical query selection")
    impact.add_argument("--query-team", help="Team layer for PHASE 18A query profile resolution")
    impact.add_argument("--query-environment", help="Environment layer for PHASE 18A query profile resolution")
    impact.add_argument("--max-per-domain", type=int, default=None, help="PHASE 18A query quota per domain")
    impact.add_argument("--max-per-project", type=int, default=None, help="PHASE 18A query quota per project")
    impact.add_argument("--max-per-team", type=int, default=None, help="PHASE 18A query quota per team")
    impact.add_argument("--max-per-environment", type=int, default=None, help="PHASE 18B query quota per environment")
    impact.add_argument("--max-per-window", type=int, default=None, help="PHASE 18B query quota per canonical window")
    impact.add_argument("--max-recent", type=int, default=None, help="PHASE 18A query quota for recent sampled queries")
    impact.add_argument("--max-historical", type=int, default=None, help="PHASE 18A query quota for historical sampled queries")
    impact.add_argument("--canonical-window", help="Canonical sampling window such as last_7d, last_30d, release_window or audit_window")
    impact.add_argument("--release-window", help="Release-oriented canonical window alias for PHASE 19A sampling")
    impact.add_argument("--sample-history", action="store_true", help="Sample explicit retrieval queries from history into this query-set run")
    impact.add_argument("--sample-limit", type=int, default=5, help="Maximum historical queries to sample")
    impact.add_argument("--sample-since-days", type=float, default=None, help="Sample only historical queries newer than this many days")
    impact.add_argument("--balance-history", action="store_true", help="Balance sampled historical queries by explicit buckets")
    impact.add_argument("--balance-by", action="append", default=[], help="Balance history by purpose, project, age or row field")
    impact.add_argument("--history-max-per-bucket", type=int, default=2, help="Maximum sampled history queries per balance bucket")
    impact.add_argument("--history-recent-ratio", type=float, default=0.6, help="Recent/historical split ratio for age-balanced sampling")
    cycle = sub.add_parser("study-cycle", help="Inspect or export project governance cycle reports")
    cycle.add_argument("--cycle-id", required=True, help="Governance cycle id")
    cycle.add_argument("--cycle-id-b", help="Second cycle id for --diff")
    cycle.add_argument("--diff", action="store_true", help="Compare this cycle with --cycle-id-b")
    cycle.add_argument("--summary", action="store_true", help="Return accumulated cycle summary")
    cycle.add_argument("--open", action="store_true", help="Open a governance cycle explicitly")
    cycle.add_argument("--mark-reviewed", action="store_true", help="Mark a governance cycle reviewed")
    cycle.add_argument("--close", action="store_true", help="Close a governance cycle explicitly")
    cycle.add_argument("--reopen", action="store_true", help="Reopen a closed/reviewed/archived governance cycle")
    cycle.add_argument("--archive", action="store_true", help="Archive a governance cycle")
    cycle.add_argument("--bypass-guardrails", action="store_true", help="Explicitly bypass close guardrails with audit trail")
    cycle.add_argument("--guardrail-reason", default="", help="Human-readable reason for bypassing close guardrails")
    cycle.add_argument("--reason", default="", help="Human-readable reason for transition, review, or override")
    cycle.add_argument("--reviewer", default="", help="Reviewer/requester identity for audited cycle actions")
    cycle.add_argument("--review-pending", action="store_true", help="List or review pending queues for this cycle")
    cycle.add_argument("--approve-review-id", action="append", default=[], help="Approve a study review_id within this cycle")
    cycle.add_argument("--reject-review-id", action="append", default=[], help="Reject a study review_id within this cycle")
    cycle.add_argument("--approve-all", action="store_true", help="Approve all pending cycle review items")
    cycle.add_argument("--project", help="Project for a temporary budget override")
    cycle.add_argument("--override-budget-json", help="JSON object or file containing budget override fields")
    cycle.add_argument("--override-max-sources", type=int, default=None, help="Temporary max_sources_per_cycle override")
    cycle.add_argument("--override-max-claims", type=int, default=None, help="Temporary max_claims_per_cycle override")
    cycle.add_argument("--override-max-ingestions", type=int, default=None, help="Temporary max_ingestions_per_cycle override")
    cycle.add_argument("--override-max-tombstones", type=int, default=None, help="Temporary max_tombstones_per_cycle override")
    cycle.add_argument("--override-hours", type=float, default=None, help="Override lifetime in hours")
    cycle.add_argument("--cleanup-overrides", action="store_true", help="Clean up expired budget overrides for this cycle")
    cycle.add_argument("--cleanup-age-hours", type=float, default=None, help="Only clean expired overrides older than this many hours")
    cycle.add_argument("--export-report", action="store_true", help="Export a human-readable cycle report")
    cycle.add_argument("--export-decision-file", action="store_true", help="Export an editable decision file for review items in this cycle")
    cycle.add_argument("--decision-file", help="Decision file path for PHASE 17A validate/apply")
    cycle.add_argument("--validate-decision-file", action="store_true", help="Validate a generated or edited decision file without applying it")
    cycle.add_argument("--apply-decision-file", action="store_true", help="Apply a validated decision file to queues in this cycle")
    cycle.add_argument("--suggest-decision-patch", action="store_true", help="Suggest JSON patch-style fixes for an invalid decision file")
    cycle.add_argument("--revalidate-suggested-patch", action="store_true", help="Revalidate a temporary patched preview after suggesting fixes")
    cycle.add_argument("--export-patch-preview", action="store_true", help="Export a separate PHASE 18B patch-preview decision file")
    cycle.add_argument("--patch-preview-file", help="Optional explicit output path for --export-patch-preview")
    cycle.add_argument("--apply-suggested-patches", action="store_true", help="Revalidate/apply suggested patches through a generated preview file")
    cycle.add_argument("--promote-patch-preview", action="store_true", help="Promote a reviewed PHASE 18B patch preview to an official decision file")
    cycle.add_argument("--patch-preview-path", help="Patch preview JSON path for PHASE 19A promotion")
    cycle.add_argument("--promoted-decision-file", help="Optional explicit output path for promoted decision file")
    cycle.add_argument("--validate-block-size", type=int, default=None, help="Incremental validation block size for large decision files")
    cycle.add_argument("--validate-block", type=int, default=None, help="1-based block index for incremental decision-file validation")
    cycle.add_argument("--validate-range", action="append", default=[], help="1-based range or id:id range for incremental decision-file validation")
    cycle.add_argument("--validate-review-id", action="append", default=[], help="Explicit review_id to validate/apply from a decision file")
    cycle.add_argument("--validate-max-items", type=int, default=None, help="Maximum decision-file items to validate/apply")
    cycle.add_argument("--decision-default", default="pending", choices=["pending", "approved", "rejected"], help="Default decision state in exported decision file")
    cycle.add_argument("--grouped-diff", action="store_true", help="Add compact grouped claim/source diff to --diff")
    cycle.add_argument("--export-grouped-diff", action="store_true", help="Export grouped claim/source diff markdown when used with --diff")
    cycle.add_argument("--compact-markdown", action="store_true", help="Use PHASE 17B compact Markdown for grouped diff exports")
    cycle.add_argument("--confirm-cleanup", action="store_true", help="Create an auditable cleanup confirmation batch instead of cleaning immediately")
    cycle.add_argument("--cleanup-batch-id", help="Apply a previously confirmed cleanup batch")
    cycle.add_argument("--cleanup-confirm-token", default="", help="Confirmation token for applying a cleanup batch")
    cycle.add_argument("--cleanup-max-items", type=int, default=None, help="Maximum overrides to include in cleanup preview/confirm batch")
    cycle.add_argument("--expire-cleanup-batches", action="store_true", help="Preview/apply expiration of pending cleanup batches")
    cycle.add_argument("--clean-expired-cleanup-batches", action="store_true", help="Mark expired cleanup batches cleaned in append-only lifecycle")
    cycle.add_argument("--cleanup-batch-age-hours", type=float, default=None, help="Age threshold for pending cleanup batch expiry")
    cycle.add_argument("--dashboard-markdown", action="store_true", help="Generate PHASE 18B Markdown dashboard preview")
    cycle.add_argument("--export-dashboard-markdown", action="store_true", help="Export PHASE 18B Markdown dashboard when --apply is used")
    cycle.add_argument("--period-dashboard", action="store_true", help="Generate PHASE 19A period dashboard")
    cycle.add_argument("--dashboard-period", default="week", choices=["day", "week", "canonical", "project", "all"], help="Period for PHASE 19A dashboard")
    cycle.add_argument("--retention-cleanup", action="store_true", help="Preview/apply PHASE 18B operational ledger retention")
    cycle.add_argument("--retention-ledger", action="append", default=[], help="Operational ledger to retain: patch_suggestions, patch_previews, batch_patch, cleanup_batch_lifecycle, dashboards")
    cycle.add_argument("--retention-retain", type=int, default=None, help="Rows to retain per selected operational ledger")
    cycle.add_argument("--retention-retain-days", type=float, default=None, help="Days to retain per selected operational ledger")
    cycle.add_argument("--compact-ledgers", action="store_true", help="Preview/apply PHASE 19A ledger compaction with snapshots")
    cycle.add_argument("--compact-ledger", action="append", default=[], help="PHASE 19A ledger to compact: patch_previews, cleanup_batch_lifecycle, dashboards")
    cycle.add_argument("--compact-retain", type=int, default=None, help="Rows to retain during PHASE 19A compaction")
    cycle.add_argument("--compact-retain-days", type=float, default=None, help="Days to retain during PHASE 19A compaction")
    cycle.add_argument("--diff-reviewer", help="Filter --diff by reviewer")
    cycle.add_argument("--diff-priority", help="Filter --diff by priority")
    cycle.add_argument("--diff-project", help="Filter --diff by project")
    cycle.add_argument("--diff-source-kind", help="Filter --diff by source kind")
    cycle.add_argument("--diff-claim-state", help="Filter --diff by claim/review state")
    cycle.add_argument("--dry-run", action="store_true", help="Preview cycle report without writing")
    cycle.add_argument("--apply", action="store_true", help="Persist cycle report explicitly")
    study_mode = sub.add_parser("study-mode", help="Run guided Study Mode end-to-end preview")
    study_mode.add_argument("--cycle-id", required=True, help="Governance cycle id for guided Study Mode")
    study_mode.add_argument("--project", help="Project for guided query audit and cleanup preview")
    study_mode.add_argument("--repo-manifest", help="Optional repo manifest for intake preview")
    study_mode.add_argument("--allowlist", help="Optional allowlist for repo intake preview")
    study_mode.add_argument("--decision-file", help="Optional decision file to patch-preview during the guided flow")
    study_mode.add_argument("--query-profile", help="Query profile for guided audit")
    study_mode.add_argument("--canonical-window", help="Canonical window for guided audit")
    study_mode.add_argument("--domain", help="Domain for guided query profile resolution")
    study_mode.add_argument("--query-team", help="Team for guided query profile resolution")
    study_mode.add_argument("--query-environment", help="Environment for guided query profile resolution")
    study_mode.add_argument("--reviewer", default="", help="Reviewer/operator identity")
    study_mode.add_argument("--reason", default="", help="Human-readable reason for guided run")
    study_mode.add_argument("--checkpoint-step", help="Focus the guided preview on a specific PHASE 19B checkpoint step")
    study_mode.add_argument("--apply-step", help="Audit a specific guided step as explicitly reviewed/applied")
    study_mode.add_argument("--review-batch-size", type=int, default=None, help="Cap PHASE 19B reviewable batch previews inside study-mode")
    study_mode.add_argument("--dry-run", action="store_true", help="Preview guided Study Mode without writing")
    study_mode.add_argument("--apply", action="store_true", help="Persist only the guided-run audit row explicitly")
    seed_study = sub.add_parser("seed-study-fixture", help="Seed curated Study Mode fixture memories explicitly")
    seed_study.add_argument("--fixture", help="Study fixture JSON; defaults to data/fixtures/study_bridge_phase20b.json")
    seed_study.add_argument("--manifest", help="PHASE 22A study manifest JSON for package/directory seeding")
    seed_study.add_argument("--package-dir", help="PHASE 22A package/directory to auto-build a study fixture")
    seed_study.add_argument("--project", help="Override project name for seeded memories")
    seed_study.add_argument("--cycle-id", help="Override cycle id for seeded memories")
    seed_study.add_argument("--section-aware", action="store_true", help="Split long manifest/package sources into section-derived memories")
    seed_study.add_argument("--dry-run", action="store_true", help="Preview seeded study fixture without writing memories")
    seed_study.add_argument("--apply", action="store_true", help="Persist seeded study fixture memories explicitly")
    validate_study = sub.add_parser("validate-study-fixture", help="Seed a Study Mode fixture, run conflict queries, and emit a compact validation report")
    validate_study.add_argument("--fixture", help="Study fixture JSON; defaults to data/fixtures/study_bridge_phase21a.json")
    validate_study.add_argument("--manifest", help="PHASE 22A study manifest JSON for package/directory validation")
    validate_study.add_argument("--package-dir", help="PHASE 22A package/directory to auto-build a study fixture")
    validate_study.add_argument("--query", action="append", default=[], help="Validation query to run; repeatable")
    validate_study.add_argument("--project", help="Override project name for seeded memories")
    validate_study.add_argument("--domain", default="systems", help="Domain used for source policy inspection")
    validate_study.add_argument("--cycle-id", help="Override cycle id for seeded memories")
    validate_study.add_argument("--section-aware", action="store_true", help="Build section-derived memories from manifest/package sources")
    validate_study.add_argument("--markdown-report", action="store_true", help="Include a compact Markdown validation report")
    validate_study.add_argument("--export-markdown-report", action="store_true", help="Persist the validation Markdown report when --apply is used")
    validate_study.add_argument("--write-baseline", action="store_true", help="Write/update the project validation baseline when --apply is used")
    validate_study.add_argument("--compare-baseline", action="store_true", help="Compare current validation summary with the project baseline")
    validate_study.add_argument("--dry-run", action="store_true", help="Run the validation in a temporary root")
    validate_study.add_argument("--apply", action="store_true", help="Persist seeded validation artifacts explicitly")
    smoke_study = sub.add_parser("smoke-study-fixture", help="Run PHASE 22A reproducible Study Mode smoke validation")
    smoke_study.add_argument("--fixture", help="Study fixture JSON")
    smoke_study.add_argument("--manifest", help="Study manifest JSON")
    smoke_study.add_argument("--package-dir", help="Package/directory to auto-build a study fixture")
    smoke_study.add_argument("--query", action="append", default=[], help="Smoke query to run; repeatable")
    smoke_study.add_argument("--project", help="Override project name")
    smoke_study.add_argument("--domain", default="systems", help="Domain used for source policy inspection")
    smoke_study.add_argument("--cycle-id", help="Override cycle id")
    smoke_study.add_argument("--section-aware", action="store_true", help="Build section-derived memories from manifest/package sources")
    smoke_study.add_argument("--markdown-report", action="store_true", default=True, help="Include a compact Markdown smoke report")
    smoke_study.add_argument("--export-markdown-report", action="store_true", help="Persist the smoke Markdown report when --apply is used")
    smoke_study.add_argument("--write-baseline", action="store_true", help="Write/update the project validation baseline when --apply is used")
    smoke_study.add_argument("--compare-baseline", action="store_true", default=True, help="Compare current smoke summary with the project baseline")
    smoke_study.add_argument("--ci-output", action="store_true", help="Emit a compact PHASE 22B CI-style smoke summary")
    smoke_study.add_argument("--dry-run", action="store_true", help="Run the smoke in a temporary root")
    smoke_study.add_argument("--apply", action="store_true", help="Persist smoke artifacts explicitly")
    inspect_study.add_argument("--schema-migrations", action="store_true", help="Include PHASE 22B schema migration summary")
    inspect_study.add_argument("--section-memories", action="store_true", help="Include PHASE 22B section-derived memories")
    inspect_study.add_argument("--smoke-summary", action="store_true", help="Include PHASE 22B CI-style smoke summary")
    inspect_study.add_argument("--baseline-markdown-v2", action="store_true", help="Include PHASE 22B baseline Markdown v2 reference")
    inspect_study.add_argument("--fixture-compatibility", action="store_true", help="Include PHASE 22B fixture/manifest compatibility summary")
    inspect_study.add_argument("--migration-warnings", action="store_true", help="Include PHASE 22B schema migration warnings")
    sub.add_parser("hardware", help="Show hardware profile")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    root_override = os.environ.get("MYTHOS_ROOT")
    root = Path(root_override) if root_override else Path(__file__).resolve().parents[2]

    if args.command == "hardware":
        print(json.dumps(read_hardware_profile(str(root)).to_dict(), ensure_ascii=False, indent=2))
        return

    if args.command == "benchmark":
        if args.debug:
            clear_events()
        summary = run_benchmarks(session=SimpleNamespace(root=root), debug=args.debug)
        if args.debug_file:
            summary["debug_events_file"] = persist_events(
                args.debug_file,
                keep_latest=args.debug_retain,
                max_age_seconds=args.debug_retain_days * 86400,
                max_total_bytes=int(args.debug_max_mb * 1024 * 1024),
            )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "ask":
        if args.debug:
            clear_events()
        temp_context = tempfile.TemporaryDirectory(prefix="mythos_ask_nopersist_") if args.no_persist else None
        if temp_context:
            session_root = Path(temp_context.name)
            _copy_no_persist_snapshot(root, session_root, query=args.text)
        else:
            session_root = root
        session = MythosSession(root=session_root)
        result = run_request(
            session=session,
            text=args.text,
            allow_learning=args.allow_learning,
            budget_hint=args.budget,
            persist=not args.no_persist,
        )
        payload = {
            "response": result.response_text,
            "plan": result.plan.to_dict(),
            "report": result.report.to_dict(),
            "memories_used": [item.memory_id for item in result.memories],
            "habits_used": [habit.habit_id for habit in result.habits],
            "lattice_claims": [claim.to_dict() for claim in result.lattice_claims],
            "retrieval_competition_audit": result.retrieval_competition_audit,
            "persisted": not args.no_persist,
        }
        if args.debug:
            payload["debug"] = {
                "aion": session.aion.last_trace,
                "rift": [event.details for event in recent_events("rift")],
                "evidence": [event.details for event in recent_events("lattice")],
            }
        if args.markdown_report:
            payload["markdown_report"] = _ask_markdown_report(payload)
            if args.export_markdown_report and not args.no_persist:
                payload["markdown_report_export"] = session.study_engine.persist_markdown_report(
                    "ask_conflict",
                    payload["markdown_report"],
                    project="",
                    cycle_id="",
                    dry_run=False,
                )
        if args.debug_file:
            payload["debug_events_file"] = persist_events(
                args.debug_file,
                keep_latest=args.debug_retain,
                max_age_seconds=args.debug_retain_days * 86400,
                max_total_bytes=int(args.debug_max_mb * 1024 * 1024),
            )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        if temp_context:
            temp_context.cleanup()
        return

    if args.command == "ingest":
        if args.debug:
            clear_events()
        if args.text:
            text = args.text
            source_name = "cli_text"
        else:
            file_path = Path(args.file)
            text = file_path.read_text(encoding="utf-8")
            source_name = str(file_path)
        if args.dry_run:
            with tempfile.TemporaryDirectory(prefix="mythos_ingest_dryrun_") as tmp:
                session = MythosSession(root=Path(tmp))
                max_sentences = session.settings.max_chunk_sentences
                compression_level = session.quantization_policy.compression_level
            chunks = chunk_text(text, max_sentences=max_sentences)
            glyph_chunks = build_glyph_chunks(
                text_chunks=chunks,
                source_ref=source_name,
                compression_level=compression_level,
            )
            summary = {
                "source": source_name,
                "dry_run": True,
                "chunk_count": len(glyph_chunks),
                "memory_items_created": 0,
                "manifest": None,
                "semantic_signatures": [chunk.semantic_signature for chunk in glyph_chunks],
            }
        else:
            session = MythosSession(root=root)
            summary = ingest_text(session=session, text=text, source_name=source_name)
            summary["dry_run"] = False
        if args.debug:
            summary["debug"] = {"events": [event.to_dict() for event in recent_events()]}
        if args.debug_file:
            summary["debug_events_file"] = persist_events(
                args.debug_file,
                keep_latest=args.debug_retain,
                max_age_seconds=args.debug_retain_days * 86400,
                max_total_bytes=int(args.debug_max_mb * 1024 * 1024),
            )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "adapt-memory":
        session = MythosSession(root=root)
        if args.cleanup:
            summary = session.adaptation_log.cleanup_adaptation_history(
                keep_latest=args.retain,
                max_age_seconds=args.retain_days * 86400 if args.retain_days is not None else None,
                max_bytes=int(args.max_mb * 1024 * 1024) if args.max_mb is not None else None,
                dry_run=not args.apply,
            )
        elif args.revert or args.last_run_revert:
            summary = session.adaptation_log.revert_memory_adaptation(
                run_id=args.revert,
                last_run=args.last_run_revert,
                dry_run=args.dry_run,
            )
        else:
            summary = session.adaptation_log.apply_memory_adaptation(
                dry_run=args.dry_run or not args.apply,
                min_support=args.min_support,
                max_adjustments=args.max_adjustments,
            )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "inspect-adaptation":
        session = MythosSession(root=root)
        payload = session.adaptation_log.inspect(
            include_ledger=args.ledger,
            include_summary=args.summary,
            include_candidates=args.candidates,
            include_consolidation=args.consolidation_ledger,
            include_history=args.history,
            include_review_queues=args.review_queues,
            limit=args.limit,
            memory_id=args.memory_id,
            run_id=args.run_id,
            action=args.action,
            event_type=args.event_type,
            include_memory=args.memory,
            domain=args.domain,
            intent=args.intent,
            since_seconds=args.since_days * 86400 if args.since_days is not None else None,
        )
        if args.view == "pretty":
            print(_format_memory_workspace(payload))
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "consolidate-memory":
        session = MythosSession(root=root)
        if args.cleanup:
            summary = session.adaptation_log.cleanup_consolidation_ledger(
                keep_latest=args.retain,
                max_age_seconds=args.retain_days * 86400 if args.retain_days is not None else None,
                max_bytes=int(args.max_mb * 1024 * 1024) if args.max_mb is not None else None,
                dry_run=not args.apply,
            )
        elif args.revert or args.last_run_revert:
            summary = session.adaptation_log.revert_consolidation(
                run_id=args.revert,
                last_run=args.last_run_revert,
                dry_run=args.dry_run,
            )
        elif args.review_queue:
            summary = session.adaptation_log.create_consolidation_review_queue(
                dry_run=args.dry_run,
                max_items=args.max_items,
                candidate_type=args.candidate_type,
                domain=args.domain,
                intent=args.intent,
            )
        elif args.queue_token:
            summary = session.adaptation_log.apply_review_queue(
                queue_token=args.queue_token,
                approve_review_ids=args.approve_review_id,
                reject_review_ids=args.reject_review_id,
                approve_all=args.approve_all,
                dry_run=not args.apply or args.dry_run,
                max_items=args.max_items,
            )
        else:
            summary = session.adaptation_log.consolidate_memory(
                dry_run=args.dry_run or not args.apply,
                max_items=args.max_items,
                candidate_type=args.candidate_type,
                domain=args.domain,
                intent=args.intent,
                review_only=args.review_only,
                approved_ids=args.approve_id,
            )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "study-intake":
        session = MythosSession(root=root)
        summary = session.study_engine.intake(
            source_file=Path(args.source_file) if args.source_file else None,
            text=args.text,
            repo_path=Path(args.repo_path) if args.repo_path else None,
            allowlist_file=Path(args.allowlist) if args.allowlist else None,
            repo_manifest=Path(args.repo_manifest) if args.repo_manifest else None,
            cycle_id=args.cycle_id,
            max_files=args.max_files,
            max_file_kb=args.max_file_kb,
            max_depth=args.max_depth,
            extensions=args.extension or None,
            dry_run=args.dry_run or not args.apply,
            review_queue=args.review_queue,
            limit=args.limit,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "study-review":
        session = MythosSession(root=root)
        dry_run = args.dry_run or not args.apply
        if args.ingest_approved:
            summary = session.study_engine.ingest_approved_claims(
                memory_store=session.memory_store,
                queue_token=args.queue_token,
                dry_run=dry_run,
                claim_ids=args.claim_id,
                limit=args.limit,
                cycle_id=args.cycle_id,
            )
        elif args.export_report:
            summary = session.study_engine.export_report(
                queue_token=args.queue_token,
                dry_run=dry_run,
            )
        elif args.export_snapshot:
            summary = session.study_engine.export_snapshot(
                queue_token=args.queue_token,
                dry_run=dry_run,
                cycle_id=args.cycle_id,
            )
        else:
            summary = session.study_engine.decide_review_queue(
                queue_token=args.queue_token,
                approve_review_ids=args.approve_review_id,
                reject_review_ids=args.reject_review_id,
                reopen_review_ids=args.reopen_review_id,
                approve_ranges=args.approve_range,
                reject_ranges=args.reject_range,
                reopen_ranges=args.reopen_range,
                approve_except=args.approve_except,
                reject_except=args.reject_except,
                decision_file=Path(args.decision_file) if args.decision_file else None,
                approve_all=args.approve_all,
                reject_all=args.reject_all,
                reason=args.reason,
                dry_run=dry_run,
                cycle_id=args.cycle_id,
            )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "study-memory":
        session = MythosSession(root=root)
        summary = session.study_engine.tombstone_study_memory(
            memory_store=session.memory_store,
            memory_id=args.memory_id,
            claim_id=args.claim_id,
            queue_token=args.queue_token,
            source_id=args.source_id,
            project=args.project,
            memory_ids=args.memory_id_list,
            claim_ids=args.claim_id_list,
            restore=args.restore,
            reason=args.reason,
            dry_run=args.dry_run or not args.apply,
            cycle_id=args.cycle_id,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "inspect-study":
        session = MythosSession(root=root)
        if args.snapshot_diff and args.snapshot_id_a and args.snapshot_id_b:
            payload = session.study_engine.compare_snapshots(args.snapshot_id_a, args.snapshot_id_b)
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return
        if args.cycle_diff and args.cycle_id_a and args.cycle_id_b:
            payload = session.study_engine.compare_cycles(
                args.cycle_id_a,
                args.cycle_id_b,
                reviewer=args.diff_reviewer,
                priority=args.diff_priority,
                project=args.diff_project or args.project,
                source_kind=args.diff_source_kind,
                claim_state=args.diff_claim_state,
                grouped=args.grouped_diff,
            )
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return
        payload = session.study_engine.inspect(
            include_history=args.history,
            include_sources=args.sources,
            include_claims=args.claims,
            include_review_queues=args.review_queues,
            include_decisions=args.decisions,
            include_ingested=args.ingested,
            include_conflicts=args.conflicts,
            include_snapshots=args.snapshots,
            include_reports=args.reports,
            include_tombstones=args.tombstones,
            include_memories=args.memories,
            include_cycles=args.cycles,
            include_retrieval_impact=args.retrieval_impact,
            include_cycle_summary=args.cycle_summary,
            include_overrides=args.overrides,
            include_query_history=args.query_history,
            include_before_after=args.before_after,
            include_guardrails=args.guardrails,
            include_override_lifecycle=args.override_lifecycle,
            include_claim_source_diff=args.claim_source_diff,
            include_cycle_governance=args.cycle_governance,
            include_query_sets=args.query_sets,
            include_cleanup_preview=args.cleanup_preview,
            include_bypass_history=args.bypass_history,
            include_decision_files=args.decision_files,
            include_history_window=args.history_window,
            include_suggested_patches=args.suggested_patches,
            include_cleanup_batch_lifecycle=args.cleanup_batch_lifecycle,
            include_query_resolution=args.query_resolution,
            include_governance_dashboard=args.governance_dashboard,
            include_competition_summary=args.competition_summary,
            include_patch_previews=args.patch_previews,
            include_batch_patch_status=args.batch_patch_status,
            include_markdown_dashboard=args.markdown_dashboard,
            include_canonical_window=bool(args.canonical_window),
            include_competition_weights=args.competition_weights,
            include_retention_preview=args.retention_preview,
            include_promoted_previews=args.promoted_previews,
            include_period_dashboards=args.period_dashboards,
            include_compaction_snapshots=args.compaction_snapshots,
            include_effective_competition_weights=args.effective_competition_weights,
            include_guided_runs=args.guided_runs,
            include_guided_checkpoints=args.guided_checkpoints,
            include_persisted_dashboards=args.persisted_dashboards,
            include_compaction_history=args.compaction_history,
            include_release_sampling=bool(args.release_sampling),
            include_competition_audit=args.competition_audit,
            include_seeded_fixtures=args.seeded_fixtures,
            include_support_snapshot_snippets=args.support_snapshot_snippets,
            include_recent_ask_audit=args.recent_ask_audit,
            include_lattice_disagreement=args.lattice_disagreement,
            include_markdown_conflicts=args.markdown_conflicts,
            include_source_policy=args.source_policy,
            include_seeded_validation_runs=args.seeded_validation_runs,
            include_disagreement_ids=args.disagreement_ids,
            include_grouped_disagreements=args.grouped_disagreements,
            include_markdown_reports=args.markdown_reports,
            include_source_ref_policy=args.source_ref_policy,
            include_baseline_comparison=args.baseline_comparison,
            include_custom_fixture_status=args.custom_fixture_status,
            include_fixture_validation_errors=args.fixture_validation_errors,
            include_fixture_schema=args.fixture_schema,
            include_manifest_summary=args.manifest_summary,
            include_baseline_markdown=args.baseline_markdown,
            include_migrated_clusters=args.migrated_clusters,
            include_package_seed_runs=args.package_seed_runs,
            include_manifest_build_preview=args.manifest_build_preview,
            include_schema_migrations=args.schema_migrations,
            include_section_memories=args.section_memories,
            include_smoke_summary=args.smoke_summary,
            include_baseline_markdown_v2=args.baseline_markdown_v2,
            include_fixture_compatibility=args.fixture_compatibility,
            include_migration_warnings=args.migration_warnings,
            recent_winner_project=args.recent_winner_project,
            recent_loser_project=args.recent_loser_project,
            recent_query=args.recent_query,
            recent_source_kind=args.recent_source_kind,
            manifest_path=Path(args.manifest) if args.manifest else None,
            package_dir=Path(args.package_dir) if args.package_dir else None,
            dashboard_period=args.dashboard_period,
            history_kinds=args.history_kind,
            history_since_seconds=args.history_since_days * 86400 if args.history_since_days is not None else None,
            history_aggregate=args.history_aggregate,
            query_profile=args.query_profile,
            query_team=args.query_team,
            query_environment=args.query_environment,
            grouped_diff=args.grouped_diff,
            diff_reviewer=args.diff_reviewer,
            diff_priority=args.diff_priority,
            diff_project=args.diff_project,
            diff_source_kind=args.diff_source_kind,
            diff_claim_state=args.diff_claim_state,
            cleanup_min_age_hours=args.cleanup_age_hours,
            cleanup_batch_age_hours=args.cleanup_batch_age_hours,
            decision_file=args.decision_file,
            canonical_window=args.canonical_window,
            retention_retain=args.retention_retain,
            retention_retain_days=args.retention_retain_days,
            memory_store=session.memory_store,
            queue_token=args.queue_token,
            source_id=args.source_id,
            claim_id=args.claim_id,
            memory_id=args.memory_id,
            project=args.project,
            domain=args.domain,
            kind=args.kind,
            status=args.status,
            since_seconds=args.since_days * 86400 if args.since_days is not None else None,
            limit=args.limit,
            cycle_id=args.cycle_id,
            cycle_id_b=args.cycle_id_b,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "seed-study-fixture":
        session = MythosSession(root=root)
        payload = session.study_engine.seed_study_fixture(
            memory_store=session.memory_store,
            fixture_path=Path(args.fixture) if args.fixture else None,
            manifest_path=Path(args.manifest) if args.manifest else None,
            package_dir=Path(args.package_dir) if args.package_dir else None,
            project=args.project,
            cycle_id=args.cycle_id,
            dry_run=args.dry_run or not args.apply,
            section_aware=args.section_aware,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command in {"validate-study-fixture", "smoke-study-fixture"}:
        payload = _run_study_fixture_validation(root, args)
        if args.command == "smoke-study-fixture" and getattr(args, "ci_output", False):
            print(json.dumps(payload.get("ci_summary", {}), ensure_ascii=False, indent=2))
        else:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "study-impact":
        session = MythosSession(root=root)
        query_quotas = {
            key: value
            for key, value in {
                "max_per_domain": args.max_per_domain,
                "max_per_project": args.max_per_project,
                "max_per_team": args.max_per_team,
                "max_per_environment": args.max_per_environment,
                "max_per_window": args.max_per_window,
                "max_recent": args.max_recent,
                "max_historical": args.max_historical,
            }.items()
            if value is not None
        }
        payload = session.study_engine.retrieval_impact_audit(
            memory_store=session.memory_store,
            project=args.project,
            queue_token=args.queue_token,
            source_id=args.source_id,
            claim_id=args.claim_id,
            memory_id=args.memory_id,
            query=args.query,
            cycle_id=args.cycle_id,
            before_after=args.before_after,
            action=args.action,
            record_query=args.record_query,
            recorded_by=args.recorded_by,
            dry_run=args.dry_run or not args.apply,
            query_set=args.query_set,
            query_purpose=args.query_purpose,
            query_profile=args.query_profile,
            domain=args.domain,
            team=args.query_team,
            environment=args.query_environment,
            query_quotas=query_quotas,
            canonical_window=args.canonical_window or args.release_window,
            release_window=args.release_window,
            sample_history=args.sample_history,
            sample_limit=args.sample_limit,
            sample_since_seconds=args.sample_since_days * 86400 if args.sample_since_days is not None else None,
            balance_history=args.balance_history,
            balance_by=args.balance_by,
            history_max_per_bucket=args.history_max_per_bucket,
            history_recent_ratio=args.history_recent_ratio,
        )
        payload["dry_run"] = args.dry_run or not args.apply
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "study-mode":
        session = MythosSession(root=root)
        payload = session.study_engine.guided_study_mode(
            cycle_id=args.cycle_id,
            project=args.project,
            repo_manifest=Path(args.repo_manifest) if args.repo_manifest else None,
            allowlist_file=Path(args.allowlist) if args.allowlist else None,
            decision_file=Path(args.decision_file) if args.decision_file else None,
            query_profile=args.query_profile,
            canonical_window=args.canonical_window,
            domain=args.domain,
            team=args.query_team,
            environment=args.query_environment,
            reviewer=args.reviewer,
            reason=args.reason,
            memory_store=session.memory_store,
            checkpoint_step=args.checkpoint_step,
            apply_step=args.apply_step,
            review_batch_size=args.review_batch_size,
            dry_run=args.dry_run or not args.apply,
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "study-cycle":
        session = MythosSession(root=root)
        dry_run = args.dry_run or not args.apply
        if args.promote_patch_preview:
            if not args.patch_preview_path:
                raise SystemExit("--promote-patch-preview requires --patch-preview-path")
            payload = session.study_engine.promote_patch_preview(
                Path(args.patch_preview_path),
                cycle_id=args.cycle_id,
                output_path=Path(args.promoted_decision_file) if args.promoted_decision_file else None,
                reviewer=args.reviewer,
                reason=args.reason,
                dry_run=dry_run,
            )
        elif args.export_patch_preview:
            if not args.decision_file:
                raise SystemExit("--export-patch-preview requires --decision-file")
            payload = session.study_engine.export_decision_patch_preview(
                Path(args.decision_file),
                cycle_id=args.cycle_id,
                block_size=args.validate_block_size,
                block_index=args.validate_block,
                ranges=args.validate_range,
                review_ids=args.validate_review_id,
                max_items=args.validate_max_items,
                preview_path=Path(args.patch_preview_file) if args.patch_preview_file else None,
                dry_run=dry_run,
                reviewer=args.reviewer,
            )
        elif args.apply_suggested_patches:
            if not args.decision_file:
                raise SystemExit("--apply-suggested-patches requires --decision-file")
            payload = session.study_engine.apply_suggested_decision_patches(
                Path(args.decision_file),
                cycle_id=args.cycle_id,
                reason=args.reason,
                reviewer=args.reviewer,
                dry_run=dry_run,
                block_size=args.validate_block_size,
                block_index=args.validate_block,
                ranges=args.validate_range,
                review_ids=args.validate_review_id,
                max_items=args.validate_max_items,
            )
        elif args.suggest_decision_patch:
            if not args.decision_file:
                raise SystemExit("--suggest-decision-patch requires --decision-file")
            payload = session.study_engine.suggest_decision_file_patches(
                Path(args.decision_file),
                cycle_id=args.cycle_id,
                block_size=args.validate_block_size,
                block_index=args.validate_block,
                ranges=args.validate_range,
                review_ids=args.validate_review_id,
                max_items=args.validate_max_items,
                revalidate=args.revalidate_suggested_patch,
                dry_run=dry_run,
                reviewer=args.reviewer,
            )
        elif args.validate_decision_file or args.apply_decision_file:
            if not args.decision_file:
                raise SystemExit("--validate-decision-file/--apply-decision-file requires --decision-file")
            if args.validate_decision_file and not args.apply_decision_file:
                payload = session.study_engine.validate_decision_file(
                    Path(args.decision_file),
                    cycle_id=args.cycle_id,
                    block_size=args.validate_block_size,
                    block_index=args.validate_block,
                    ranges=args.validate_range,
                    review_ids=args.validate_review_id,
                    max_items=args.validate_max_items,
                )
            else:
                payload = session.study_engine.apply_decision_file(
                    Path(args.decision_file),
                    cycle_id=args.cycle_id,
                    reason=args.reason,
                    reviewer=args.reviewer,
                    dry_run=dry_run,
                    block_size=args.validate_block_size,
                    block_index=args.validate_block,
                    ranges=args.validate_range,
                    review_ids=args.validate_review_id,
                    max_items=args.validate_max_items,
                )
        elif args.diff:
            if not args.cycle_id_b:
                raise SystemExit("--diff requires --cycle-id-b")
            payload = session.study_engine.compare_cycles(
                args.cycle_id,
                args.cycle_id_b,
                reviewer=args.diff_reviewer,
                priority=args.diff_priority,
                project=args.diff_project or args.project,
                source_kind=args.diff_source_kind,
                claim_state=args.diff_claim_state,
                grouped=args.grouped_diff,
                export_markdown=args.export_grouped_diff,
                dry_run=dry_run,
                compact_markdown=args.compact_markdown or args.grouped_diff or args.export_grouped_diff,
            )
        elif args.period_dashboard:
            payload = session.study_engine.period_dashboard(
                period=args.dashboard_period,
                cycle_id=args.cycle_id,
                project=args.project,
                dry_run=dry_run,
                markdown=True,
                export_markdown=args.export_dashboard_markdown and not dry_run,
            )
        elif args.dashboard_markdown or args.export_dashboard_markdown:
            payload = session.study_engine.governance_dashboard(
                cycle_id=args.cycle_id,
                project=args.project,
                markdown=True,
                export_markdown=args.export_dashboard_markdown,
                dry_run=dry_run,
            )
        elif args.compact_ledgers:
            payload = session.study_engine.compact_operational_ledgers(
                ledgers=args.compact_ledger or None,
                retain=args.compact_retain,
                retain_days=args.compact_retain_days,
                dry_run=dry_run,
                requester=args.reviewer,
                reason=args.reason,
            )
        elif args.retention_cleanup:
            payload = session.study_engine.cleanup_operational_ledgers(
                ledgers=args.retention_ledger or None,
                retain=args.retention_retain,
                retain_days=args.retention_retain_days,
                dry_run=dry_run,
                requester=args.reviewer,
                reason=args.reason,
            )
        elif args.cleanup_overrides or args.expire_cleanup_batches or args.clean_expired_cleanup_batches:
            payload = session.study_engine.cleanup_budget_overrides(
                cycle_id=args.cycle_id,
                project_name=args.project,
                reason=args.reason,
                requester=args.reviewer,
                dry_run=dry_run,
                min_age_hours=args.cleanup_age_hours,
                confirm_batch=args.confirm_cleanup,
                cleanup_batch_id=args.cleanup_batch_id,
                confirm_token=args.cleanup_confirm_token,
                max_items=args.cleanup_max_items,
                expire_batches=args.expire_cleanup_batches,
                cleanup_batch_age_hours=args.cleanup_batch_age_hours,
                clean_expired_batches=args.clean_expired_cleanup_batches,
            )
        elif args.override_budget_json or any(
            value is not None
            for value in [
                args.override_max_sources,
                args.override_max_claims,
                args.override_max_ingestions,
                args.override_max_tombstones,
            ]
        ):
            if not args.project:
                raise SystemExit("budget override requires --project")
            overrides = _load_budget_override(args.override_budget_json)
            if args.override_max_sources is not None:
                overrides["max_sources_per_cycle"] = args.override_max_sources
            if args.override_max_claims is not None:
                overrides["max_claims_per_cycle"] = args.override_max_claims
            if args.override_max_ingestions is not None:
                overrides["max_ingestions_per_cycle"] = args.override_max_ingestions
            if args.override_max_tombstones is not None:
                overrides["max_tombstones_per_cycle"] = args.override_max_tombstones
            payload = session.study_engine.apply_budget_override(
                cycle_id=args.cycle_id,
                project_name=args.project,
                overrides=overrides,
                reason=args.reason,
                requester=args.reviewer,
                ttl_hours=args.override_hours,
                dry_run=dry_run,
            )
        elif args.open or args.mark_reviewed or args.close or args.reopen or args.archive:
            target = "open"
            if args.mark_reviewed:
                target = "reviewed"
            elif args.close:
                target = "closed"
            elif args.archive:
                target = "archived"
            payload = session.study_engine.cycle_transition(
                cycle_id=args.cycle_id,
                target_state=target,
                reason=args.reason,
                reviewer=args.reviewer,
                dry_run=dry_run,
                bypass_guardrails=args.bypass_guardrails,
                guardrail_reason=args.guardrail_reason,
            )
        elif args.review_pending or args.approve_review_id or args.reject_review_id or args.approve_all:
            payload = session.study_engine.review_cycle(
                cycle_id=args.cycle_id,
                approve_review_ids=args.approve_review_id,
                reject_review_ids=args.reject_review_id,
                approve_all=args.approve_all,
                reason=args.reason,
                dry_run=dry_run,
            )
        elif args.export_report:
            payload = session.study_engine.export_cycle_report(
                cycle_id=args.cycle_id,
                dry_run=dry_run,
            )
        elif args.export_decision_file:
            payload = session.study_engine.export_cycle_decision_file(
                cycle_id=args.cycle_id,
                reviewer=args.reviewer,
                reason=args.reason,
                default_decision=args.decision_default,
                dry_run=dry_run,
            )
        else:
            payload = session.study_engine.cycle_summary(args.cycle_id, memory_store=session.memory_store)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    if args.command == "consolidate-habits":
        session = MythosSession(root=root)
        summary = consolidate_habits(session=session)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.command == "list-habits":
        session = MythosSession(root=root)
        habits = [habit.to_dict() for habit in session.habit_registry.all()]
        print(json.dumps({"habits": habits, "count": len(habits)}, ensure_ascii=False, indent=2))
        return


if __name__ == "__main__":
    main()
