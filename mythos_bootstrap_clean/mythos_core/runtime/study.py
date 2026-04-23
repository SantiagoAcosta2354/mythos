from __future__ import annotations

import hashlib
import json
import re
import tempfile
import time
from pathlib import Path

from mythos_core.shared.json_io import iter_jsonl, read_json
from mythos_core.shared.logging import record_event, recent_events
from mythos_core.shared.types import StudyClaim, StudyConflictRecord, StudyIngestionRecord, StudyReviewDecision, StudySource
from mythos_core.shared.utils import normalize_text, sentence_split, tokenize


STUDY_POLICY_FILE = "study_policy.json"

DEFAULT_STUDY_POLICY = {
    "version": "fallback-phase14a",
    "source_weights": {
        "doc": 0.82,
        "repo": 0.72,
        "file": 0.62,
        "snippet": 0.45,
        "example": 0.42,
    },
    "subkind_weights": {
        "docs": 0.86,
        "readme": 0.62,
        "code": 0.68,
        "test": 0.78,
        "example": 0.44,
        "issue": 0.35,
    },
    "review_required": {
        "max_auto_accept_weight": 0.64,
        "marketing_readme": True,
        "unknown_license": True,
        "conflict": True,
    },
    "intake_limits": {
        "max_sources": 24,
        "max_claims_per_source": 5,
    },
    "local_repo": {
        "require_allowlist": True,
        "max_files": 32,
        "max_file_kb": 64,
        "max_depth": 5,
        "allowed_extensions": [".md", ".py", ".js", ".ts", ".json", ".yaml", ".yml"],
        "excluded_dirs": [".git", "__pycache__", ".pytest_cache", ".mypy_cache", "node_modules", "dist", "build"],
        "excluded_file_globs": ["*.pyc", "*.pyo", "*.png", "*.jpg", "*.jpeg", "*.gif", "*.zip", "*.exe", "*.dll"],
    },
    "license_governance": {
        "known_licenses": ["MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "GPL-3.0"],
        "review_unknown": True,
        "warn_missing": True,
    },
    "conflict_rules": {
        "min_shared_focus_tokens": 2,
        "doc_code_conflict_review": True,
        "example_test_conflict_review": True,
    },
    "default_profile": "general_balanced",
    "domain_profiles": {
        "cryptography": "crypto_strict",
        "systems": "framework_docs_first",
    },
    "project_profiles": {},
    "profiles": {
        "general_balanced": {},
        "crypto_strict": {
            "review_required": {"max_auto_accept_weight": 0.72},
            "source_weights": {"doc": 0.86, "file": 0.66, "example": 0.34},
            "subkind_weights": {"docs": 0.90, "test": 0.82, "example": 0.32},
        },
        "framework_docs_first": {
            "review_required": {"max_auto_accept_weight": 0.66},
            "source_weights": {"doc": 0.88, "repo": 0.66, "file": 0.64, "example": 0.38},
            "subkind_weights": {"docs": 0.92, "readme": 0.58, "code": 0.70, "test": 0.82, "example": 0.38},
        },
    },
    "ingestion": {
        "gravity_score": 0.58,
        "confidence": 0.84,
        "require_approval": True,
    },
    "tombstone": {
        "confidence_floor": 0.05,
        "gravity_floor": 0.0,
    },
    "cycle_governance": {
        "states": ["open", "reviewed", "closed", "archived"],
        "require_reason_for_close": True,
        "allow_reopen": True,
        "record_retrieval_queries": True,
        "before_after_audit": True,
        "budget_overrides": {
            "scope": "cycle",
            "require_reason": True,
            "require_requester": True,
        },
        "guardrails": {
            "block_close_pending_reviews": True,
            "block_close_high_risk": True,
            "active_conflict_threshold": 1,
            "allow_bypass": True,
            "require_bypass_if_pending_reviews": True,
            "require_bypass_if_active_conflicts": True,
            "require_bypass_if_high_risk": True,
            "require_reason_min_length": 1,
        },
    },
}

NEGATION_MARKERS = [" not ", " does not ", " never ", " no ", " cannot ", " sin "]
POSITIVE_MARKERS = [" is ", " uses ", " supports ", " returns ", " ensures ", " can ", " debe ", " es "]
MARKETING_TERMS = {"best", "fastest", "magical", "revolutionary", "ultimate", "marketing"}


def load_study_policy(path: Path | None = None) -> dict[str, object]:
    candidate = path or Path(__file__).resolve().parents[2] / "data" / "fixtures" / STUDY_POLICY_FILE
    if candidate.exists():
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return _merge_policy(payload)
        except (OSError, json.JSONDecodeError):
            pass
    return _merge_policy({})


def _merge_policy(payload: dict[str, object]) -> dict[str, object]:
    policy = json.loads(json.dumps(DEFAULT_STUDY_POLICY))
    for key, value in payload.items():
        if isinstance(value, dict) and isinstance(policy.get(key), dict):
            policy[key] = _deep_merge(dict(policy[key]), value)
        else:
            policy[key] = value
    return policy


def _deep_merge(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _deep_merge(dict(base[key]), value)
        else:
            base[key] = value
    return base


class StudyEngine:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.data = root / "data"
        self.runtime = self.data / "runtime"
        self.fixtures = self.data / "fixtures"
        self.sources_path = self.runtime / "study_sources.jsonl"
        self.claims_path = self.runtime / "study_claims.jsonl"
        self.history_path = self.runtime / "study_history.jsonl"
        self.review_queue_path = self.runtime / "study_review_queue.jsonl"
        self.review_decisions_path = self.runtime / "study_review_decisions.jsonl"
        self.ingested_claims_path = self.runtime / "study_ingested_claims.jsonl"
        self.memory_tombstones_path = self.runtime / "study_memory_tombstones.jsonl"
        self.conflicts_path = self.runtime / "study_conflicts.jsonl"
        self.snapshots_dir = self.runtime / "study_snapshots"
        self.snapshot_index_path = self.runtime / "study_snapshot_index.jsonl"
        self.reports_dir = self.runtime / "study_reports"
        self.report_index_path = self.runtime / "study_report_index.jsonl"
        self.policy_path = self.fixtures / STUDY_POLICY_FILE
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        for path in [
            self.sources_path,
            self.claims_path,
            self.history_path,
            self.review_queue_path,
            self.review_decisions_path,
            self.ingested_claims_path,
            self.memory_tombstones_path,
            self.conflicts_path,
            self.snapshot_index_path,
            self.report_index_path,
        ]:
            if not path.exists():
                path.write_text("", encoding="utf-8")

    def policy(self) -> dict[str, object]:
        return load_study_policy(self.policy_path)

    def intake(
        self,
        sources: list[StudySource] | None = None,
        source_file: Path | None = None,
        text: str | None = None,
        repo_path: Path | None = None,
        allowlist_file: Path | None = None,
        repo_manifest: Path | None = None,
        max_files: int | None = None,
        max_file_kb: int | None = None,
        max_depth: int | None = None,
        extensions: list[str] | None = None,
        dry_run: bool = True,
        review_queue: bool = False,
        limit: int | None = None,
    ) -> dict[str, object]:
        policy = self.policy()
        local_repo_summary: dict[str, object] = {}
        if repo_path or repo_manifest:
            local_repo_summary = self.load_local_repo_sources(
                repo_path=repo_path,
                allowlist_file=allowlist_file,
                repo_manifest=repo_manifest,
                policy=policy,
                max_files=max_files,
                max_file_kb=max_file_kb,
                max_depth=max_depth,
                extensions=extensions,
            )
            loaded_sources = [
                source_from_dict(item)
                for item in local_repo_summary.get("sources", [])
                if isinstance(item, dict)
            ]
        else:
            loaded_sources = sources if sources is not None else self.load_sources(source_file=source_file, text=text)
        max_sources = int(policy.get("intake_limits", {}).get("max_sources", 24)) if isinstance(policy.get("intake_limits"), dict) else 24
        if limit is not None:
            max_sources = min(max_sources, limit)
        selected_sources = loaded_sources[:max_sources]
        claims: list[StudyClaim] = []
        for source in selected_sources:
            claims.extend(self.extract_claims(source, policy=policy_for_source(policy, source)))
        conflicts = detect_source_conflicts(claims, policy=policy)
        _mark_claim_conflicts(claims, conflicts)
        queue = self._build_review_queue(
            sources=selected_sources,
            claims=claims,
            conflicts=conflicts,
            policy=policy,
        ) if review_queue else {}
        summary = {
            "event_type": "study_intake",
            "run_id": f"study_{int(time.time() * 1000)}",
            "timestamp": time.time(),
            "dry_run": dry_run,
            "policy": {
                "version": policy.get("version", "fallback"),
                "default_profile": policy.get("default_profile", "general_balanced"),
                "profiles": sorted((policy.get("profiles", {}) or {}).keys()) if isinstance(policy.get("profiles", {}), dict) else [],
                "source_weights": policy.get("source_weights", {}),
                "subkind_weights": policy.get("subkind_weights", {}),
            },
            "sources_seen": len(loaded_sources),
            "sources_selected": len(selected_sources),
            "claims_extracted": len(claims),
            "conflicts_detected": len(conflicts),
            "review_required": sum(1 for claim in claims if claim.review_required),
            "source_quality": round(_average([claim.source_quality for claim in claims]), 4),
            "local_repo": local_repo_summary,
            "license_warnings": _license_warnings(selected_sources),
            "sources": [source.to_dict() for source in selected_sources],
            "claims": [claim.to_dict() for claim in claims],
            "conflicts": [conflict.to_dict() for conflict in conflicts],
            "review_queue": queue,
        }
        if not dry_run:
            for source in selected_sources:
                _append_jsonl(self.sources_path, source.to_dict())
            for claim in claims:
                _append_jsonl(self.claims_path, claim.to_dict())
            for conflict in conflicts:
                _append_jsonl(self.conflicts_path, conflict.to_dict())
            _append_jsonl(self.history_path, _history_row(summary))
            if queue:
                _append_jsonl(self.review_queue_path, queue)
        record_event("study", "Processed curated study intake", **summary)
        return summary

    def load_sources(self, source_file: Path | None = None, text: str | None = None) -> list[StudySource]:
        if text:
            return [
                source_from_dict(
                    {
                        "source_id": stable_source_id("cli_text", text),
                        "source_kind": "snippet",
                        "source_subkind": "manual",
                        "project_name": "cli",
                        "path_ref": "cli:text",
                        "content": text,
                    }
                )
            ]
        path = source_file or self.fixtures / "study_sources.json"
        payload = read_json(path, default=[])
        if isinstance(payload, dict):
            payload = payload.get("sources", [])
        if not isinstance(payload, list):
            return []
        return [source_from_dict(item) for item in payload if isinstance(item, dict)]

    def load_local_repo_sources(
        self,
        repo_path: Path | None = None,
        allowlist_file: Path | None = None,
        repo_manifest: Path | None = None,
        policy: dict[str, object] | None = None,
        max_files: int | None = None,
        max_file_kb: int | None = None,
        max_depth: int | None = None,
        extensions: list[str] | None = None,
    ) -> dict[str, object]:
        policy = policy or self.policy()
        local_policy = policy.get("local_repo", {}) if isinstance(policy.get("local_repo", {}), dict) else {}
        license_policy = policy.get("license_governance", {}) if isinstance(policy.get("license_governance", {}), dict) else {}
        allowed_extensions = set(extensions or local_policy.get("allowed_extensions", []))
        if not allowed_extensions:
            allowed_extensions = {".md", ".py", ".js", ".ts", ".json", ".yaml", ".yml"}
        allowed_extensions = {ext if ext.startswith(".") else f".{ext}" for ext in allowed_extensions}
        max_files = max_files if max_files is not None else int(local_policy.get("max_files", 32))
        max_file_kb = max_file_kb if max_file_kb is not None else int(local_policy.get("max_file_kb", 64))
        max_depth = max_depth if max_depth is not None else int(local_policy.get("max_depth", 5))
        excluded_dirs = set(local_policy.get("excluded_dirs", [])) if isinstance(local_policy.get("excluded_dirs", []), list) else set()
        excluded_globs = list(local_policy.get("excluded_file_globs", [])) if isinstance(local_policy.get("excluded_file_globs", []), list) else []
        allowlist = _load_repo_allowlist(allowlist_file, repo_manifest)
        requested = _requested_repo_paths(repo_path, repo_manifest)
        warnings: list[dict[str, object]] = []
        sources: list[dict[str, object]] = []
        denied: list[dict[str, object]] = []
        if not allowlist:
            return {
                "mode": "local_repo",
                "allowed": False,
                "sources": [],
                "warnings": [{"reason": "missing_allowlist", "detail": "Local repo study requires explicit allowlist"}],
                "denied": [{"path": str(path), "reason": "missing_allowlist"} for path in requested],
                "limits": _local_repo_limits(max_files, max_file_kb, max_depth, allowed_extensions),
            }
        for requested_path in requested:
            resolved = requested_path.resolve()
            allowed_entry = _allowlist_entry_for(resolved, allowlist)
            if not allowed_entry:
                denied.append({"path": str(resolved), "reason": "repo_not_allowlisted"})
                continue
            if not resolved.exists() or not resolved.is_dir():
                denied.append({"path": str(resolved), "reason": "repo_path_not_found"})
                continue
            detected_license = detect_repo_license(resolved)
            declared_license = str(allowed_entry.get("license", "") or detected_license.get("license", ""))
            license_status = "known" if declared_license and declared_license != "UNKNOWN" else "unknown"
            if license_status == "unknown" and license_policy.get("warn_missing", True):
                warnings.append({"path": str(resolved), "reason": "missing_or_unknown_license"})
            project_name = str(allowed_entry.get("project_name", resolved.name))
            domain = str(allowed_entry.get("domain", "general"))
            count = 0
            for file_path in _iter_repo_files(resolved, max_depth=max_depth, excluded_dirs=excluded_dirs):
                if count >= max_files:
                    warnings.append({"path": str(resolved), "reason": "max_files_reached", "max_files": max_files})
                    break
                if file_path.suffix.lower() not in allowed_extensions:
                    continue
                if _glob_excluded(file_path.name, excluded_globs):
                    continue
                try:
                    size = file_path.stat().st_size
                except OSError:
                    warnings.append({"path": str(file_path), "reason": "stat_failed"})
                    continue
                if size > max_file_kb * 1024:
                    warnings.append({"path": str(file_path), "reason": "file_too_large", "bytes": size})
                    continue
                raw = file_path.read_bytes()
                if b"\x00" in raw:
                    warnings.append({"path": str(file_path), "reason": "binary_skipped"})
                    continue
                try:
                    content = raw.decode("utf-8")
                except UnicodeDecodeError:
                    warnings.append({"path": str(file_path), "reason": "decode_failed"})
                    continue
                rel = file_path.relative_to(resolved).as_posix()
                source_subkind = _subkind_for_file(file_path)
                source_kind = "doc" if source_subkind in {"docs", "readme"} else "file"
                if source_subkind == "example":
                    source_kind = "example"
                source = StudySource(
                    source_id=stable_source_id(f"{project_name}:{rel}", content),
                    source_kind=source_kind,
                    source_subkind=source_subkind,
                    project_name=project_name,
                    path_ref=rel,
                    section_ref="local_repo",
                    language=_language_for_file(file_path),
                    domain=domain,
                    trust_hints=_trust_hints_for_subkind(source_subkind),
                    license=declared_license,
                    freshness_hints=["local"],
                    content=content[: max_file_kb * 1024],
                    metadata={
                        "local_repo_path": str(resolved),
                        "allowlist": True,
                        "license_status": license_status,
                        "license_source": detected_license.get("source", ""),
                        "policy_profile": str(allowed_entry.get("policy_profile", "")),
                    },
                )
                sources.append(source.to_dict())
                count += 1
        return {
            "mode": "local_repo",
            "allowed": bool(sources),
            "sources": sources,
            "warnings": warnings,
            "denied": denied,
            "limits": _local_repo_limits(max_files, max_file_kb, max_depth, allowed_extensions),
            "allowlist_entries": len(allowlist),
        }

    def extract_claims(self, source: StudySource, policy: dict[str, object] | None = None) -> list[StudyClaim]:
        policy = policy or self.policy()
        sentences = candidate_claim_texts(source)
        max_claims = int(policy.get("intake_limits", {}).get("max_claims_per_source", 5)) if isinstance(policy.get("intake_limits"), dict) else 5
        claims: list[StudyClaim] = []
        quality = source_quality(source, policy=policy)
        policy_profile = str(policy.get("active_profile", policy.get("default_profile", "general_balanced")))
        for index, sentence in enumerate(sentences[:max_claims], start=1):
            claim_type = claim_type_for_source(source)
            claim_id = stable_claim_id(source, claim_type, index, sentence)
            reliability = reliability_for_source(source, quality)
            review_required = review_required_for_source(source, quality, policy=policy)
            claims.append(
                StudyClaim(
                    claim_id=claim_id,
                    claim_type=claim_type,
                    text=normalize_text(sentence),
                    source_id=source.source_id,
                    source_kind=source.source_kind,
                    source_subkind=source.source_subkind,
                    project_name=source.project_name,
                    path_ref=source.path_ref,
                    section_ref=source.section_ref,
                    language=source.language,
                    domain=source.domain,
                    trust_score=round(quality, 4),
                    reliability=reliability,
                    review_required=review_required,
                    evidence_role="available",
                    source_quality=round(quality, 4),
                    provenance={
                        "source_id": source.source_id,
                        "source_kind": source.source_kind,
                        "source_subkind": source.source_subkind,
                        "project_name": source.project_name,
                        "path_ref": source.path_ref,
                        "section_ref": source.section_ref,
                        "license": source.license,
                        "license_status": source.metadata.get("license_status", "known" if source.license else "unknown"),
                        "local_repo_path": source.metadata.get("local_repo_path", ""),
                        "policy_profile": policy_profile,
                    },
                )
            )
        return claims

    def inspect(
        self,
        include_history: bool = False,
        include_sources: bool = False,
        include_claims: bool = False,
        include_review_queues: bool = False,
        include_decisions: bool = False,
        include_ingested: bool = False,
        include_conflicts: bool = False,
        include_snapshots: bool = False,
        include_reports: bool = False,
        include_tombstones: bool = False,
        include_memories: bool = False,
        memory_store=None,
        queue_token: str | None = None,
        source_id: str | None = None,
        claim_id: str | None = None,
        memory_id: str | None = None,
        project: str | None = None,
        domain: str | None = None,
        kind: str | None = None,
        status: str | None = None,
        since_seconds: float | None = None,
        limit: int = 20,
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "filters": {
                "queue_token": queue_token,
                "source_id": source_id,
                "claim_id": claim_id,
                "memory_id": memory_id,
                "project": project,
                "domain": domain,
                "kind": kind,
                "status": status,
                "since_seconds": since_seconds,
                "limit": limit,
            }
        }
        if include_history or not any([include_sources, include_claims, include_review_queues, include_decisions, include_ingested, include_conflicts, include_snapshots, include_reports, include_tombstones, include_memories]):
            payload["history"] = _filter_study_rows(
                list(iter_jsonl(self.history_path)),
                queue_token=queue_token,
                source_id=source_id,
                claim_id=claim_id,
                memory_id=memory_id,
                project=project,
                domain=domain,
                kind=kind,
                status=status,
                since_seconds=since_seconds,
                limit=limit,
            )
        if include_sources:
            payload["sources"] = _filter_study_rows(list(iter_jsonl(self.sources_path)), source_id=source_id, claim_id=claim_id, project=project, domain=domain, kind=kind, status=status, limit=limit)
        if include_claims:
            payload["claims"] = _filter_study_rows(list(iter_jsonl(self.claims_path)), source_id=source_id, claim_id=claim_id, project=project, domain=domain, kind=kind, status=status, limit=limit)
        if include_review_queues:
            payload["review_queues"] = _filter_study_rows(
                list(iter_jsonl(self.review_queue_path)),
                queue_token=queue_token,
                source_id=source_id,
                claim_id=claim_id,
                memory_id=memory_id,
                project=project,
                domain=domain,
                kind=kind,
                status=status,
                since_seconds=since_seconds,
                limit=limit,
            )
        if include_decisions:
            payload["decisions"] = _filter_study_rows(
                list(iter_jsonl(self.review_decisions_path)),
                queue_token=queue_token,
                source_id=source_id,
                claim_id=claim_id,
                memory_id=memory_id,
                project=project,
                domain=domain,
                kind=kind,
                status=status,
                since_seconds=since_seconds,
                limit=limit,
            )
        if include_ingested:
            payload["ingested_claims"] = _filter_study_rows(
                list(iter_jsonl(self.ingested_claims_path)),
                queue_token=queue_token,
                source_id=source_id,
                claim_id=claim_id,
                memory_id=memory_id,
                project=project,
                domain=domain,
                kind=kind,
                status=status,
                since_seconds=since_seconds,
                limit=limit,
            )
        if include_conflicts:
            payload["conflicts"] = _filter_study_rows(list(iter_jsonl(self.conflicts_path)), source_id=source_id, claim_id=claim_id, project=project, domain=domain, kind=kind, status=status, limit=limit)
        if include_snapshots:
            payload["snapshots"] = _filter_study_rows(
                list(iter_jsonl(self.snapshot_index_path)),
                queue_token=queue_token,
                source_id=source_id,
                claim_id=claim_id,
                memory_id=memory_id,
                project=project,
                domain=domain,
                kind=kind,
                status=status,
                since_seconds=since_seconds,
                limit=limit,
            )
        if include_reports:
            payload["reports"] = _filter_study_rows(
                list(iter_jsonl(self.report_index_path)),
                queue_token=queue_token,
                source_id=source_id,
                claim_id=claim_id,
                memory_id=memory_id,
                project=project,
                domain=domain,
                kind=kind,
                status=status,
                since_seconds=since_seconds,
                limit=limit,
            )
        if include_tombstones:
            payload["tombstones"] = _filter_study_rows(
                list(iter_jsonl(self.memory_tombstones_path)),
                queue_token=queue_token,
                source_id=source_id,
                claim_id=claim_id,
                project=project,
                domain=domain,
                kind=kind,
                status=status,
                since_seconds=since_seconds,
                limit=limit,
            )
        if include_memories and memory_store is not None:
            payload["study_memories"] = self.study_memory_workspace(
                memory_store=memory_store,
                memory_id=memory_id,
                claim_id=claim_id,
                queue_token=queue_token,
                source_id=source_id,
                status=status,
                limit=limit,
            )
        return payload

    def decide_review_queue(
        self,
        queue_token: str,
        approve_review_ids: list[str] | None = None,
        reject_review_ids: list[str] | None = None,
        reopen_review_ids: list[str] | None = None,
        approve_ranges: list[str] | None = None,
        reject_ranges: list[str] | None = None,
        reopen_ranges: list[str] | None = None,
        approve_except: list[str] | None = None,
        reject_except: list[str] | None = None,
        decision_file: Path | None = None,
        approve_all: bool = False,
        reject_all: bool = False,
        reason: str = "",
        dry_run: bool = True,
    ) -> dict[str, object]:
        queue = self._latest_queue(queue_token)
        run_id = f"study_decide_{int(time.time() * 1000)}"
        if not queue:
            return {"run_id": run_id, "queue_token": queue_token, "dry_run": dry_run, "found": False, "decisions": []}
        items = [item for item in queue.get("items", []) if isinstance(item, dict)]
        approve_ids = set(approve_review_ids or [])
        reject_ids = set(reject_review_ids or [])
        reopen_ids = set(reopen_review_ids or [])
        file_decisions = _load_decision_file(decision_file)
        approve_ids.update(file_decisions.get("approve", set()))
        reject_ids.update(file_decisions.get("reject", set()))
        reopen_ids.update(file_decisions.get("reopen", set()))
        approve_ranges = list(approve_ranges or []) + list(file_decisions.get("approve_ranges", set()))
        reject_ranges = list(reject_ranges or []) + list(file_decisions.get("reject_ranges", set()))
        reopen_ranges = list(reopen_ranges or []) + list(file_decisions.get("reopen_ranges", set()))
        approve_ids.update(_expand_review_ranges(items, approve_ranges))
        reject_ids.update(_expand_review_ranges(items, reject_ranges))
        reopen_ids.update(_expand_review_ranges(items, reopen_ranges))
        if not reason and file_decisions.get("reason"):
            reason = str(file_decisions.get("reason", ""))
        if approve_all:
            approve_ids.update(str(item.get("review_id", "")) for item in items)
        if reject_all:
            reject_ids.update(str(item.get("review_id", "")) for item in items)
        approve_ids.difference_update(set(approve_except or []))
        reject_ids.difference_update(set(reject_except or []))
        approve_ids.difference_update(set(file_decisions.get("approve_except", set())))
        reject_ids.difference_update(set(file_decisions.get("reject_except", set())))
        decisions: list[StudyReviewDecision] = []
        now = time.time()
        for item in items:
            review_id = str(item.get("review_id", ""))
            decision = ""
            if review_id in reopen_ids:
                decision = "pending"
            elif review_id in reject_ids:
                decision = "rejected"
            elif review_id in approve_ids:
                decision = "approved"
            if not decision:
                continue
            decisions.append(
                StudyReviewDecision(
                    queue_token=queue_token,
                    review_id=review_id,
                    item_type=str(item.get("item_type", "")),
                    decision=decision,
                    reason=reason or f"study_review_{decision}",
                    run_id=run_id,
                    timestamp=now,
                    source_id=str(item.get("source_id", "")),
                    claim_id=str(item.get("claim_id", "")),
                    conflict_id=str(item.get("conflict_id", "")),
                )
            )
        existing = _decisions_for_queue(list(iter_jsonl(self.review_decisions_path)), queue_token)
        projected = existing + [decision.to_dict() for decision in decisions]
        queue_view = _queue_with_decisions(queue, projected)
        if not dry_run:
            for decision in decisions:
                _append_jsonl(self.review_decisions_path, decision.to_dict())
            _append_jsonl(
                self.history_path,
                {
                    "event_type": "study_review_decision",
                    "run_id": run_id,
                    "queue_token": queue_token,
                    "timestamp": now,
                    "decisions": [decision.to_dict() for decision in decisions],
                    "approved": queue_view["approved"],
                    "rejected": queue_view["rejected"],
                    "pending": queue_view["pending"],
                },
            )
        return {
            "run_id": run_id,
            "queue_token": queue_token,
            "dry_run": dry_run,
            "found": True,
            "decisions": [decision.to_dict() for decision in decisions],
            "queue": queue_view,
        }

    def ingest_approved_claims(
        self,
        memory_store,
        queue_token: str,
        dry_run: bool = True,
        claim_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> dict[str, object]:
        queue = self._latest_queue(queue_token)
        run_id = f"study_ingest_{int(time.time() * 1000)}"
        if not queue:
            return {"run_id": run_id, "queue_token": queue_token, "dry_run": dry_run, "found": False, "planned": 0, "ingested": 0}
        decisions = _decisions_for_queue(list(iter_jsonl(self.review_decisions_path)), queue_token)
        queue_view = _queue_with_decisions(queue, decisions)
        approved_claim_items = [
            item for item in queue_view.get("items", [])
            if isinstance(item, dict)
            and item.get("item_type") == "claim"
            and item.get("status") == "approved"
        ]
        if claim_ids:
            wanted = set(claim_ids)
            approved_claim_items = [item for item in approved_claim_items if str(item.get("claim_id", "")) in wanted]
        if limit is not None:
            approved_claim_items = approved_claim_items[:limit]
        claim_map = {str(row.get("claim_id", "")): row for row in iter_jsonl(self.claims_path)}
        already_ingested = {
            str(row.get("claim_id", ""))
            for row in iter_jsonl(self.ingested_claims_path)
            if str(row.get("status", "")) == "ingested"
        }
        records: list[StudyIngestionRecord] = []
        omitted: list[dict[str, object]] = []
        now = time.time()
        for item in approved_claim_items:
            claim_id = str(item.get("claim_id", ""))
            claim = claim_map.get(claim_id)
            if not claim:
                omitted.append({"claim_id": claim_id, "reason": "claim_not_found"})
                continue
            if claim_id in already_ingested:
                omitted.append({"claim_id": claim_id, "reason": "already_ingested"})
                continue
            source_ref = _study_source_ref(claim)
            memory_id = f"dry_run:{claim_id}"
            if not dry_run:
                memory = memory_store.store(
                    content=str(claim.get("text", "")),
                    memory_type="study_claim",
                    source_ref=source_ref,
                    confidence=float(_ingestion_policy(self.policy()).get("confidence", 0.84)),
                    gravity_score=float(_ingestion_policy(self.policy()).get("gravity_score", 0.58)),
                )
                tags = set(memory.semantic_tags)
                tags.update(_study_memory_tags(claim))
                memory.semantic_tags = sorted(tags)[:24]
                memory_store.update(memory)
                memory_id = memory.memory_id
            record = StudyIngestionRecord(
                run_id=run_id,
                queue_token=queue_token,
                review_id=str(item.get("review_id", "")),
                claim_id=claim_id,
                memory_id=memory_id,
                source_id=str(claim.get("source_id", "")),
                source_kind=str(claim.get("source_kind", "")),
                source_subkind=str(claim.get("source_subkind", "")),
                project_name=str(claim.get("project_name", "")),
                path_ref=str(claim.get("path_ref", "")),
                section_ref=str(claim.get("section_ref", "")),
                timestamp=now,
                provenance=claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {},
            )
            records.append(record)
            if not dry_run:
                _append_jsonl(self.ingested_claims_path, record.to_dict())
        if not dry_run:
            _append_jsonl(
                self.history_path,
                {
                    "event_type": "study_claim_ingestion",
                    "run_id": run_id,
                    "queue_token": queue_token,
                    "timestamp": now,
                    "ingested": len(records),
                    "omitted": omitted,
                    "records": [record.to_dict() for record in records],
                },
            )
        return {
            "run_id": run_id,
            "queue_token": queue_token,
            "dry_run": dry_run,
            "found": True,
            "planned": len(records),
            "ingested": 0 if dry_run else len(records),
            "records": [record.to_dict() for record in records],
            "omitted": omitted,
        }

    def tombstone_study_memory(
        self,
        memory_store,
        memory_id: str | None = None,
        claim_id: str | None = None,
        queue_token: str | None = None,
        restore: bool = False,
        reason: str = "",
        dry_run: bool = True,
    ) -> dict[str, object]:
        run_id = f"study_tombstone_{int(time.time() * 1000)}"
        targets = self._study_memory_targets(memory_store, memory_id=memory_id, claim_id=claim_id, queue_token=queue_token)
        records: list[dict[str, object]] = []
        now = time.time()
        for memory, record in targets:
            before = memory.to_dict()
            tags = set(memory.semantic_tags)
            action = "restore" if restore else "tombstone"
            if restore:
                tags.discard("study:tombstoned")
                tags.add("study:restored")
                status = "restored"
            else:
                tags.add("study:tombstoned")
                status = "tombstoned"
                tombstone_policy = self.policy().get("tombstone", {}) if isinstance(self.policy().get("tombstone", {}), dict) else {}
                memory.confidence = min(memory.confidence, float(tombstone_policy.get("confidence_floor", 0.05)))
                memory.gravity_score = min(memory.gravity_score, float(tombstone_policy.get("gravity_floor", 0.0)))
            memory.semantic_tags = sorted(tags)[:28]
            after = memory.to_dict()
            row = {
                "event_type": "study_memory_tombstone",
                "run_id": run_id,
                "timestamp": now,
                "dry_run": dry_run,
                "action": action,
                "status": status,
                "memory_id": memory.memory_id,
                "claim_id": record.get("claim_id", ""),
                "queue_token": record.get("queue_token", queue_token or ""),
                "source_id": record.get("source_id", ""),
                "source_kind": record.get("source_kind", ""),
                "source_subkind": record.get("source_subkind", ""),
                "project_name": record.get("project_name", ""),
                "reason": reason or f"study_memory_{action}",
                "before": before,
                "after": after,
            }
            records.append(row)
            if not dry_run:
                memory_store.update(memory)
                _append_jsonl(self.memory_tombstones_path, row)
        if not dry_run:
            _append_jsonl(
                self.history_path,
                {
                    "event_type": "study_memory_tombstone",
                    "run_id": run_id,
                    "timestamp": now,
                    "action": "restore" if restore else "tombstone",
                    "queue_token": queue_token or "",
                    "claim_id": claim_id or "",
                    "memory_id": memory_id or "",
                    "records": records,
                },
            )
        return {
            "run_id": run_id,
            "dry_run": dry_run,
            "action": "restore" if restore else "tombstone",
            "planned": len(records),
            "applied": 0 if dry_run else len(records),
            "records": records,
        }

    def export_snapshot(self, queue_token: str | None = None, dry_run: bool = True) -> dict[str, object]:
        run_id = f"study_export_{int(time.time() * 1000)}"
        queue = self._latest_queue(queue_token) if queue_token else {}
        queue_claim_ids = _row_claim_ids(queue) if queue else set()
        claims = list(iter_jsonl(self.claims_path))
        if queue_claim_ids:
            claims = [claim for claim in claims if str(claim.get("claim_id", "")) in queue_claim_ids]
        snapshot = {
            "event_type": "study_snapshot",
            "snapshot_id": run_id,
            "timestamp": time.time(),
            "queue_token": queue_token or "",
            "policy": {
                "version": self.policy().get("version", "fallback"),
                "default_profile": self.policy().get("default_profile", "general_balanced"),
            },
            "sources": _filter_study_rows(list(iter_jsonl(self.sources_path)), limit=0),
            "claims": claims,
            "decisions": _filter_study_rows(list(iter_jsonl(self.review_decisions_path)), queue_token=queue_token, limit=0),
            "conflicts": _filter_study_rows(list(iter_jsonl(self.conflicts_path)), limit=0),
            "ingested_claims": _filter_study_rows(list(iter_jsonl(self.ingested_claims_path)), queue_token=queue_token, limit=0),
        }
        path = self.snapshots_dir / f"{run_id}.json"
        index_row = {
            "event_type": "study_snapshot",
            "snapshot_id": run_id,
            "timestamp": snapshot["timestamp"],
            "queue_token": queue_token or "",
            "path": str(path),
            "claims": len(snapshot["claims"]),
            "decisions": len(snapshot["decisions"]),
            "ingested_claims": len(snapshot["ingested_claims"]),
        }
        if not dry_run:
            path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
            _append_jsonl(self.snapshot_index_path, index_row)
        return {"dry_run": dry_run, "snapshot": snapshot, "index": index_row}

    def export_report(self, queue_token: str | None = None, dry_run: bool = True) -> dict[str, object]:
        run_id = f"study_report_{int(time.time() * 1000)}"
        snapshot = self.export_snapshot(queue_token=queue_token, dry_run=True)["snapshot"]
        text = _format_study_report(snapshot)
        path = self.reports_dir / f"{run_id}.md"
        index_row = {
            "event_type": "study_report",
            "report_id": run_id,
            "timestamp": time.time(),
            "queue_token": queue_token or "",
            "path": str(path),
            "sources": len(snapshot.get("sources", [])),
            "claims": len(snapshot.get("claims", [])),
            "conflicts": len(snapshot.get("conflicts", [])),
            "decisions": len(snapshot.get("decisions", [])),
            "ingested_claims": len(snapshot.get("ingested_claims", [])),
            "status": "generated",
        }
        if not dry_run:
            path.write_text(text, encoding="utf-8")
            _append_jsonl(self.report_index_path, index_row)
        return {"dry_run": dry_run, "report": text, "index": index_row}

    def study_memory_workspace(
        self,
        memory_store,
        memory_id: str | None = None,
        claim_id: str | None = None,
        queue_token: str | None = None,
        source_id: str | None = None,
        status: str | None = None,
        limit: int = 20,
    ) -> list[dict[str, object]]:
        ingested = list(iter_jsonl(self.ingested_claims_path))
        claim_rows = {str(row.get("claim_id", "")): row for row in iter_jsonl(self.claims_path)}
        source_rows = {str(row.get("source_id", "")): row for row in iter_jsonl(self.sources_path)}
        decision_rows = _decisions_for_queue(list(iter_jsonl(self.review_decisions_path)), queue_token) if queue_token else list(iter_jsonl(self.review_decisions_path))
        tombstones = list(iter_jsonl(self.memory_tombstones_path))
        rows: list[dict[str, object]] = []
        for memory in memory_store.all_items():
            if memory.memory_type != "study_claim" and not any(str(tag).startswith("study:") for tag in memory.semantic_tags):
                continue
            linked = _ingestion_record_for_memory(ingested, memory.memory_id, memory.source_ref)
            row_claim_id = str(linked.get("claim_id", "")) or _claim_id_from_source_ref(memory.source_ref)
            row_source_id = str(linked.get("source_id", "")) or _source_id_from_source_ref(memory.source_ref)
            if memory_id and memory.memory_id != memory_id:
                continue
            if claim_id and row_claim_id != claim_id:
                continue
            if queue_token and str(linked.get("queue_token", "")) != queue_token:
                continue
            if source_id and row_source_id != source_id:
                continue
            memory_status = "tombstoned" if "study:tombstoned" in memory.semantic_tags else "active"
            if status and status != memory_status:
                continue
            claim = claim_rows.get(row_claim_id, {})
            source = source_rows.get(row_source_id, {})
            rows.append(
                {
                    "memory_id": memory.memory_id,
                    "status": memory_status,
                    "claim_id": row_claim_id,
                    "source_id": row_source_id,
                    "queue_token": linked.get("queue_token", ""),
                    "review_id": linked.get("review_id", ""),
                    "review_decision": _latest_decision_for_review(decision_rows, str(linked.get("review_id", ""))),
                    "source_ref": memory.source_ref,
                    "gravity_score": memory.gravity_score,
                    "confidence": memory.confidence,
                    "semantic_tags": [tag for tag in memory.semantic_tags if str(tag).startswith("study:")],
                    "license": source.get("license", claim.get("provenance", {}).get("license", "")) if isinstance(claim.get("provenance", {}), dict) else source.get("license", ""),
                    "source_kind": source.get("source_kind", linked.get("source_kind", "")),
                    "source_subkind": source.get("source_subkind", linked.get("source_subkind", "")),
                    "project_name": source.get("project_name", linked.get("project_name", "")),
                    "path_ref": source.get("path_ref", linked.get("path_ref", "")),
                    "conflict_ids": [tag.split("study:conflict:", 1)[1] for tag in memory.semantic_tags if str(tag).startswith("study:conflict:")],
                    "recent_tombstones": [row for row in tombstones if row.get("memory_id") == memory.memory_id][-3:],
                }
            )
        return rows[-limit:] if limit > 0 else rows

    def _study_memory_targets(self, memory_store, memory_id: str | None = None, claim_id: str | None = None, queue_token: str | None = None):
        ingested = list(iter_jsonl(self.ingested_claims_path))
        wanted_memory_ids = {memory_id} if memory_id else set()
        for record in ingested:
            if claim_id and str(record.get("claim_id", "")) != claim_id:
                continue
            if queue_token and str(record.get("queue_token", "")) != queue_token:
                continue
            if not claim_id and not queue_token:
                continue
            if record.get("memory_id"):
                wanted_memory_ids.add(str(record["memory_id"]))
        records_by_memory = {str(row.get("memory_id", "")): row for row in ingested}
        targets = []
        for memory in memory_store.all_items():
            if memory.memory_id in wanted_memory_ids or (claim_id and f"study:claim:{claim_id}" in memory.semantic_tags):
                targets.append((memory, records_by_memory.get(memory.memory_id, {})))
        return targets

    def _latest_queue(self, queue_token: str) -> dict[str, object]:
        rows = [
            row for row in iter_jsonl(self.review_queue_path)
            if str(row.get("queue_token", "")) == queue_token
        ]
        return rows[-1] if rows else {}

    def _build_review_queue(
        self,
        sources: list[StudySource],
        claims: list[StudyClaim],
        conflicts: list[StudyConflictRecord],
        policy: dict[str, object],
    ) -> dict[str, object]:
        token = f"study_review_{int(time.time() * 1000)}"
        conflict_claims = {conflict.claim_id_a for conflict in conflicts} | {conflict.claim_id_b for conflict in conflicts}
        items: list[dict[str, object]] = []
        for source in sources:
            if review_required_for_source(source, source_quality(source, policy), policy=policy):
                items.append(
                    {
                        "review_id": f"src_{len(items) + 1:03d}",
                        "item_type": "source",
                        "source_id": source.source_id,
                        "source_kind": source.source_kind,
                        "source_subkind": source.source_subkind,
                        "project_name": source.project_name,
                        "path_ref": source.path_ref,
                        "license": source.license,
                        "license_status": source.metadata.get("license_status", "unknown"),
                        "warnings": _source_warnings(source),
                        "reason": "source_quality_or_policy_review",
                        "status": "suggested",
                    }
                )
        for claim in claims:
            if claim.review_required or claim.claim_id in conflict_claims:
                items.append(
                    {
                        "review_id": f"claim_{len(items) + 1:03d}",
                        "item_type": "claim",
                        "claim_id": claim.claim_id,
                        "source_id": claim.source_id,
                    "source_kind": claim.source_kind,
                    "source_subkind": claim.source_subkind,
                    "license": claim.provenance.get("license", ""),
                    "conflict_flags": claim.conflict_flags,
                    "text_preview": claim.text[:180],
                    "reason": "claim_review_required" if claim.review_required else "claim_conflict",
                    "status": "suggested",
                    }
                )
        for conflict in conflicts:
            items.append(
                {
                    "review_id": f"conflict_{len(items) + 1:03d}",
                    "item_type": "conflict",
                    "conflict_id": conflict.conflict_id,
                    "claim_id_a": conflict.claim_id_a,
                    "claim_id_b": conflict.claim_id_b,
                    "source_types": conflict.source_types,
                    "reason": conflict.reason,
                    "severity": conflict.severity,
                    "confidence_hint": conflict.confidence_hint,
                    "preferred_source_hint": conflict.preferred_source_hint,
                    "affected_claim_ids": conflict.affected_claim_ids,
                    "status": "suggested",
                }
            )
        return {
            "event_type": "study_review_queue",
            "queue_token": token,
            "timestamp": time.time(),
            "policy_version": policy.get("version", "fallback"),
            "policy_profile": policy.get("default_profile", "general_balanced"),
            "suggested": len(items),
            "approved": 0,
            "rejected": 0,
            "pending": len(items),
            "items": items,
            "status": "pending_review",
        }


def source_from_dict(payload: dict[str, object]) -> StudySource:
    content = str(payload.get("content", ""))
    source_id = str(payload.get("source_id", "")) or stable_source_id(str(payload.get("path_ref", "source")), content)
    return StudySource(
        source_id=source_id,
        source_kind=str(payload.get("source_kind", "snippet")),
        source_subkind=str(payload.get("source_subkind", "")),
        project_name=str(payload.get("project_name", "")),
        path_ref=str(payload.get("path_ref", "")),
        section_ref=str(payload.get("section_ref", "")),
        language=str(payload.get("language", "")),
        domain=str(payload.get("domain", "general")),
        trust_hints=list(payload.get("trust_hints", [])) if isinstance(payload.get("trust_hints", []), list) else [],
        license=str(payload.get("license", "")),
        freshness_hints=list(payload.get("freshness_hints", [])) if isinstance(payload.get("freshness_hints", []), list) else [],
        content=content,
        metadata=payload.get("metadata", {}) if isinstance(payload.get("metadata", {}), dict) else {},
    )


def _requested_repo_paths(repo_path: Path | None, repo_manifest: Path | None) -> list[Path]:
    paths: list[Path] = []
    if repo_path:
        paths.append(repo_path)
    if repo_manifest:
        payload = read_json(repo_manifest, default={})
        repos = payload.get("repos", []) if isinstance(payload, dict) else payload
        if isinstance(repos, list):
            for item in repos:
                if isinstance(item, str):
                    paths.append(Path(item))
                elif isinstance(item, dict) and item.get("path"):
                    paths.append(Path(str(item["path"])))
    return paths


def _load_repo_allowlist(allowlist_file: Path | None, repo_manifest: Path | None) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    for path in [allowlist_file, repo_manifest]:
        if not path:
            continue
        payload = read_json(path, default={})
        if isinstance(payload, list):
            rows = payload
        elif isinstance(payload, dict):
            rows = payload.get("allowed_repos", payload.get("repos", []))
        else:
            rows = []
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, str):
                entries.append({"path": row})
            elif isinstance(row, dict) and row.get("path"):
                entries.append(dict(row))
    return entries


def _allowlist_entry_for(repo_path: Path, allowlist: list[dict[str, object]]) -> dict[str, object]:
    resolved = str(repo_path.resolve())
    for entry in allowlist:
        entry_path = Path(str(entry.get("path", ""))).resolve()
        if str(entry_path) == resolved:
            return entry
    return {}


def _local_repo_limits(max_files: int, max_file_kb: int, max_depth: int, extensions: set[str]) -> dict[str, object]:
    return {
        "max_files": max_files,
        "max_file_kb": max_file_kb,
        "max_depth": max_depth,
        "allowed_extensions": sorted(extensions),
    }


def _iter_repo_files(repo_path: Path, max_depth: int, excluded_dirs: set[str]):
    for path in sorted(repo_path.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(repo_path)
        if len(rel.parts) - 1 > max_depth:
            continue
        if any(part in excluded_dirs for part in rel.parts):
            continue
        yield path


def _glob_excluded(name: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if pattern.startswith("*") and name.endswith(pattern[1:]):
            return True
        if name == pattern:
            return True
    return False


def detect_repo_license(repo_path: Path) -> dict[str, str]:
    for candidate in list(repo_path.glob("LICENSE*")) + list(repo_path.glob("COPYING*")):
        if not candidate.is_file():
            continue
        try:
            text = candidate.read_text(encoding="utf-8", errors="ignore")[:6000].lower()
        except OSError:
            continue
        if "mit license" in text:
            return {"license": "MIT", "source": candidate.name}
        if "apache license" in text:
            return {"license": "Apache-2.0", "source": candidate.name}
        if "bsd" in text:
            return {"license": "BSD-3-Clause", "source": candidate.name}
        if "gnu general public license" in text:
            return {"license": "GPL-3.0", "source": candidate.name}
        return {"license": "UNKNOWN", "source": candidate.name}
    return {"license": "", "source": ""}


def _subkind_for_file(path: Path) -> str:
    lowered = path.as_posix().lower()
    name = path.name.lower()
    if name.startswith("readme"):
        return "readme"
    if "test" in lowered or lowered.endswith(".spec.js") or lowered.endswith(".test.ts"):
        return "test"
    if "/docs/" in f"/{lowered}" or lowered.endswith(".md"):
        return "docs"
    if "/examples/" in f"/{lowered}" or "/example/" in f"/{lowered}":
        return "example"
    if path.suffix.lower() in {".json", ".yaml", ".yml"}:
        return "config"
    if path.suffix.lower() in {".py", ".js", ".ts"}:
        return "code"
    return "file"


def _language_for_file(path: Path) -> str:
    return {
        ".py": "python",
        ".js": "javascript",
        ".ts": "typescript",
        ".json": "json",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".md": "markdown",
    }.get(path.suffix.lower(), "")


def _trust_hints_for_subkind(subkind: str) -> list[str]:
    if subkind in {"docs", "readme"}:
        return ["local_docs"]
    if subkind == "test":
        return ["behavior"]
    if subkind == "code":
        return ["implementation"]
    if subkind == "config":
        return ["configuration"]
    return ["local"]


def _license_warnings(sources: list[StudySource]) -> list[dict[str, object]]:
    warnings = []
    for source in sources:
        status = source.metadata.get("license_status", "known" if source.license else "unknown")
        if status == "unknown":
            warnings.append({"source_id": source.source_id, "path_ref": source.path_ref, "reason": "unknown_license"})
    return warnings


def _source_warnings(source: StudySource) -> list[str]:
    warnings: list[str] = []
    if source.metadata.get("license_status") == "unknown" or not source.license:
        warnings.append("unknown_license")
    if source.metadata.get("local_repo_path"):
        warnings.append("local_repo_source")
    return warnings


def policy_for_source(policy: dict[str, object], source: StudySource) -> dict[str, object]:
    profile_name = _profile_name_for_source(policy, source)
    profiles = policy.get("profiles", {})
    profile = profiles.get(profile_name, {}) if isinstance(profiles, dict) else {}
    merged = _deep_merge(json.loads(json.dumps(policy)), profile if isinstance(profile, dict) else {})
    merged["active_profile"] = profile_name
    return merged


def _profile_name_for_source(policy: dict[str, object], source: StudySource) -> str:
    project_profiles = policy.get("project_profiles", {})
    if isinstance(project_profiles, dict) and source.project_name in project_profiles:
        return str(project_profiles[source.project_name])
    domain_profiles = policy.get("domain_profiles", {})
    if isinstance(domain_profiles, dict) and source.domain in domain_profiles:
        return str(domain_profiles[source.domain])
    return str(policy.get("default_profile", "general_balanced"))


def stable_source_id(name: str, content: str) -> str:
    raw = f"{name}|{normalize_text(content)[:200]}"
    return "src_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def stable_claim_id(source: StudySource, claim_type: str, index: int, text: str) -> str:
    digest = hashlib.sha1(f"{source.source_id}|{claim_type}|{index}|{normalize_text(text)}".encode("utf-8")).hexdigest()[:8]
    return f"{source.source_id}_{claim_type}_{index}_{digest}"


def candidate_claim_texts(source: StudySource) -> list[str]:
    subkind = source.source_subkind or source.source_kind
    language = (source.language or "").lower()
    if subkind == "test":
        candidates = _test_claim_candidates(source.content, language=language)
    elif subkind == "code":
        candidates = _code_claim_candidates(source.content, language=language)
    elif subkind == "config":
        candidates = _config_claim_candidates(source.content, source.path_ref)
    else:
        candidates = [
            sentence for sentence in sentence_split(source.content)
            if len(tokenize(sentence)) >= 4
        ]
    if not candidates and source.content.strip():
        candidates = [source.content.strip()]
    seen: set[str] = set()
    result: list[str] = []
    for candidate in candidates:
        normalized = normalize_text(candidate)
        if len(tokenize(normalized)) < 4:
            continue
        key = normalized.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(normalized)
    return result


def _test_claim_candidates(content: str, language: str = "") -> list[str]:
    candidates: list[str] = []
    current_test = ""
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        match = re.match(r"def\s+(test_[A-Za-z0-9_]+)\s*\(", stripped)
        js_match = re.match(r"(?:it|test)\s*\(\s*['\"]([^'\"]+)['\"]", stripped)
        if match:
            current_test = match.group(1)
            candidates.append(f"Test {current_test} covers {' '.join(current_test.replace('test_', '').split('_'))}.")
            continue
        if js_match:
            current_test = normalize_text(js_match.group(1)).replace(" ", "_")
            candidates.append(f"Test {js_match.group(1)} covers expected behavior.")
            if "expect" not in stripped and "assert" not in stripped:
                continue
        if stripped.startswith("#"):
            candidates.append(stripped.lstrip("# "))
            continue
        if stripped.startswith("//"):
            candidates.append(stripped.lstrip("/ "))
            continue
        if "assert" in stripped or "expect" in stripped or "should" in stripped or "asserts that" in stripped:
            candidates.append(_assertion_claim(stripped, current_test))
    candidates.extend(sentence for sentence in sentence_split(content) if len(tokenize(sentence)) >= 4)
    return candidates


def _code_claim_candidates(content: str, language: str = "") -> list[str]:
    candidates: list[str] = []
    current_function = ""
    pending_condition = ""
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        match = re.match(r"def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", stripped)
        js_match = re.match(r"(?:export\s+)?(?:function\s+([A-Za-z_$][A-Za-z0-9_$]*)|const\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*=>)", stripped)
        if match:
            current_function = match.group(1)
            candidates.append(f"Function {current_function} is implemented in the curated source.")
            continue
        if js_match:
            current_function = js_match.group(1) or js_match.group(2) or ""
            candidates.append(f"Function {current_function} is implemented in the curated source.")
            continue
        if stripped.startswith("#"):
            candidates.append(stripped.lstrip("# "))
            continue
        if stripped.startswith("//"):
            candidates.append(stripped.lstrip("/ "))
            continue
        if stripped.startswith(('"""', "'''")):
            candidates.append(stripped.strip("\"' "))
            continue
        if stripped.startswith("if ") or stripped.startswith("if ("):
            pending_condition = stripped.replace("if", "", 1).strip().strip("(){}: ")
            continue
        if "return " in stripped:
            value = stripped.split("return ", 1)[1].strip().strip("\"'")
            value = value.rstrip(";")
            if pending_condition:
                subject = f"Function {current_function}" if current_function else "The code"
                candidates.append(f"{subject} returns {value} when {pending_condition}.")
                pending_condition = ""
            else:
                subject = f"Function {current_function}" if current_function else "The code"
                candidates.append(f"{subject} returns {value}.")
    candidates.extend(sentence for sentence in sentence_split(content) if len(tokenize(sentence)) >= 4)
    return candidates


def _assertion_claim(line: str, current_test: str = "") -> str:
    normalized = normalize_text(line)
    expect_match = re.search(r"expect\((.*?)\)\.(?:toBe|toEqual|toStrictEqual)\((.*?)\)", line)
    if expect_match:
        left = normalize_text(expect_match.group(1))
        right = normalize_text(expect_match.group(2)).strip("\"'")
        context = f" in {current_test}" if current_test else ""
        return f"Test{context} expects {left} to be {right}."
    if "==" in normalized and "assert" in normalized:
        left, right = normalized.split("==", 1)
        left = left.replace("assert", "").strip()
        right = right.strip().strip("\"'")
        context = f" in {current_test}" if current_test else ""
        return f"Test{context} asserts {left} returns {right}."
    if "asserts that" in normalized:
        return normalized
    context = f" {current_test}" if current_test else ""
    return f"Test{context} records assertion: {normalized}."


def _flatten_config(payload: dict[str, object], prefix: str = "") -> list[tuple[str, object]]:
    rows: list[tuple[str, object]] = []
    for key, value in payload.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, dict):
            rows.extend(_flatten_config(value, path))
        elif isinstance(value, (str, int, float, bool)):
            rows.append((path, value))
    return rows


def _config_claim_candidates(content: str, path_ref: str = "") -> list[str]:
    candidates: list[str] = []
    parsed = None
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        for key, value in _flatten_config(parsed)[:8]:
            candidates.append(f"Config {path_ref or 'source'} sets {key} to {value}.")
        return candidates
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" in stripped and len(tokenize(stripped)) >= 2:
            key, value = stripped.split(":", 1)
            candidates.append(f"Config {path_ref or 'source'} sets {key.strip()} to {value.strip()}.")
    return candidates


def claim_type_for_source(source: StudySource) -> str:
    subkind = source.source_subkind or source.source_kind
    if subkind in {"docs", "readme"}:
        return "documentation_claim"
    if subkind == "code":
        return "code_claim"
    if subkind == "test":
        return "test_claim"
    if subkind == "example":
        return "example_claim"
    return f"{subkind}_claim" if subkind else "study_claim"


def source_quality(source: StudySource, policy: dict[str, object]) -> float:
    source_weights = policy.get("source_weights", {})
    subkind_weights = policy.get("subkind_weights", {})
    base = 0.45
    if isinstance(source_weights, dict):
        base = max(base, float(source_weights.get(source.source_kind, base)))
    if isinstance(subkind_weights, dict):
        base = max(base, float(subkind_weights.get(source.source_subkind, base)))
    hints = set(source.trust_hints)
    if "official" in hints:
        base += 0.08
    if "maintained" in source.freshness_hints:
        base += 0.04
    if not source.license:
        base -= 0.05
    if source.source_subkind == "readme" and any(term in normalize_text(source.content).lower() for term in MARKETING_TERMS):
        base -= 0.14
    if source.source_subkind == "code" and len(source.content.splitlines()) < 3:
        base -= 0.08
    if source.source_subkind == "test" and any(term in normalize_text(source.content).lower() for term in ["assert", "expect", "should", "return"]):
        base += 0.04
    return max(min(base, 0.98), 0.05)


def reliability_for_source(source: StudySource, quality: float) -> str:
    if quality >= 0.78:
        return "high"
    if quality >= 0.58:
        return "medium"
    return "low"


def review_required_for_source(source: StudySource, quality: float, policy: dict[str, object]) -> bool:
    review_policy = policy.get("review_required", {})
    max_auto = float(review_policy.get("max_auto_accept_weight", 0.64)) if isinstance(review_policy, dict) else 0.64
    if quality <= max_auto:
        return True
    if isinstance(review_policy, dict) and review_policy.get("unknown_license", True) and not source.license:
        return True
    if (
        isinstance(review_policy, dict)
        and review_policy.get("marketing_readme", True)
        and source.source_subkind == "readme"
        and any(term in normalize_text(source.content).lower() for term in MARKETING_TERMS)
    ):
        return True
    return False


def detect_source_conflicts(claims: list[StudyClaim], policy: dict[str, object]) -> list[StudyConflictRecord]:
    conflicts: list[StudyConflictRecord] = []
    min_shared = 2
    rules = policy.get("conflict_rules", {})
    if isinstance(rules, dict):
        min_shared = int(rules.get("min_shared_focus_tokens", min_shared))
    for left_index, left in enumerate(claims):
        left_polarity = _polarity(left.text)
        if left_polarity == "neutral":
            continue
        for right in claims[left_index + 1:]:
            right_polarity = _polarity(right.text)
            if right_polarity == "neutral" or right_polarity == left_polarity:
                continue
            shared = _focus_tokens(left.text) & _focus_tokens(right.text)
            if len(shared) < min_shared:
                continue
            conflict_type = f"{left.source_subkind or left.source_kind}_vs_{right.source_subkind or right.source_kind}"
            preferred = _preferred_source_hint(left, right, policy)
            conflicts.append(
                StudyConflictRecord(
                    conflict_id=_conflict_id(left.claim_id, right.claim_id),
                    claim_id_a=left.claim_id,
                    claim_id_b=right.claim_id,
                    source_id_a=left.source_id,
                    source_id_b=right.source_id,
                    conflict_type=conflict_type,
                    source_types=[left.source_subkind or left.source_kind, right.source_subkind or right.source_kind],
                    reason="opposite_polarity_shared_focus:" + ",".join(sorted(shared)[:5]),
                    status="watch",
                    domain=left.domain or right.domain,
                    severity=_conflict_severity(left, right),
                    active=True,
                    confidence_hint=round(min(0.95, 0.45 + (0.10 * len(shared))), 4),
                    preferred_source_hint=preferred,
                    affected_claim_ids=[left.claim_id, right.claim_id],
                    policy_hint=f"prefer_{preferred}" if preferred else "human_review_required",
                )
            )
    return conflicts


def _mark_claim_conflicts(claims: list[StudyClaim], conflicts: list[StudyConflictRecord]) -> None:
    by_id = {claim.claim_id: claim for claim in claims}
    for conflict in conflicts:
        for claim_id in [conflict.claim_id_a, conflict.claim_id_b]:
            claim = by_id.get(claim_id)
            if claim:
                claim.conflict_flags.append(conflict.conflict_id)
                claim.review_required = True


def _polarity(text: str) -> str:
    lowered = f" {normalize_text(text).lower()} "
    if any(marker in lowered for marker in NEGATION_MARKERS):
        return "negative"
    if any(marker in lowered for marker in POSITIVE_MARKERS):
        return "positive"
    return "neutral"


def _focus_tokens(text: str) -> set[str]:
    ignored = {"this", "that", "with", "from", "into", "source", "claim", "code", "docs", "readme", "test"}
    return {token for token in tokenize(normalize_text(text).lower()) if len(token) > 4 and token not in ignored}


def _conflict_id(left: str, right: str) -> str:
    return "study_conflict_" + hashlib.sha1("|".join(sorted([left, right])).encode("utf-8")).hexdigest()[:12]


def _conflict_severity(left: StudyClaim, right: StudyClaim) -> str:
    types = {left.source_subkind or left.source_kind, right.source_subkind or right.source_kind}
    if "test" in types and ("code" in types or "docs" in types):
        return "high"
    if "example" in types and ("test" in types or "code" in types):
        return "medium"
    return "low"


def _preferred_source_hint(left: StudyClaim, right: StudyClaim, policy: dict[str, object]) -> str:
    subkind_weights = policy.get("subkind_weights", {}) if isinstance(policy.get("subkind_weights", {}), dict) else {}
    left_type = left.source_subkind or left.source_kind
    right_type = right.source_subkind or right.source_kind
    left_weight = float(subkind_weights.get(left_type, left.trust_score or 0.5))
    right_weight = float(subkind_weights.get(right_type, right.trust_score or 0.5))
    if abs(left_weight - right_weight) < 0.03:
        return "review"
    return left_type if left_weight > right_weight else right_type


def _filter_study_rows(
    rows: list[dict[str, object]],
    queue_token: str | None = None,
    source_id: str | None = None,
    claim_id: str | None = None,
    memory_id: str | None = None,
    project: str | None = None,
    domain: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    since_seconds: float | None = None,
    limit: int = 20,
) -> list[dict[str, object]]:
    cutoff = time.time() - since_seconds if since_seconds and since_seconds > 0 else None
    result: list[dict[str, object]] = []
    for row in rows:
        if cutoff is not None and float(row.get("timestamp", 0.0) or 0.0) < cutoff:
            continue
        if queue_token and str(row.get("queue_token", "")) != queue_token:
            continue
        if source_id and source_id not in _row_source_ids(row):
            continue
        if claim_id and claim_id not in _row_claim_ids(row):
            continue
        if memory_id and memory_id not in _row_memory_ids(row):
            continue
        if project and project not in _row_projects(row):
            continue
        if domain and str(row.get("domain", row.get("filters", {}).get("domain", ""))) != domain and domain not in _row_domains(row):
            continue
        if kind and kind not in _row_kinds(row):
            continue
        if status and status not in _row_statuses(row):
            continue
        result.append(row)
    return result[-limit:] if limit > 0 else result


def _row_source_ids(row: dict[str, object]) -> set[str]:
    ids = {str(row.get("source_id", ""))} if row.get("source_id") else set()
    for key in ["sources", "claims", "items"]:
        for item in row.get(key, []) if isinstance(row.get(key, []), list) else []:
            if isinstance(item, dict) and item.get("source_id"):
                ids.add(str(item["source_id"]))
    return ids


def _row_claim_ids(row: dict[str, object]) -> set[str]:
    ids = {str(row.get("claim_id", ""))} if row.get("claim_id") else set()
    for key in ["claims", "items", "decisions", "records"]:
        for item in row.get(key, []) if isinstance(row.get(key, []), list) else []:
            if isinstance(item, dict) and item.get("claim_id"):
                ids.add(str(item["claim_id"]))
    return ids


def _row_memory_ids(row: dict[str, object]) -> set[str]:
    ids = {str(row.get("memory_id", ""))} if row.get("memory_id") else set()
    for key in ["records", "ingested_claims", "items"]:
        for item in row.get(key, []) if isinstance(row.get(key, []), list) else []:
            if isinstance(item, dict) and item.get("memory_id"):
                ids.add(str(item["memory_id"]))
    return ids


def _row_projects(row: dict[str, object]) -> set[str]:
    projects = {str(row.get("project_name", ""))} if row.get("project_name") else set()
    if isinstance(row.get("projects", []), list):
        projects.update(str(item) for item in row.get("projects", []) if item)
    for key in ["sources", "claims", "items", "records"]:
        for item in row.get(key, []) if isinstance(row.get(key, []), list) else []:
            if isinstance(item, dict) and item.get("project_name"):
                projects.add(str(item["project_name"]))
    return projects


def _row_domains(row: dict[str, object]) -> set[str]:
    domains = {str(row.get("domain", ""))} if row.get("domain") else set()
    for key in ["sources", "claims"]:
        for item in row.get(key, []) if isinstance(row.get(key, []), list) else []:
            if isinstance(item, dict) and item.get("domain"):
                domains.add(str(item["domain"]))
    return domains


def _row_kinds(row: dict[str, object]) -> set[str]:
    kinds = {str(row.get("source_kind", "")), str(row.get("source_subkind", ""))}
    for key in ["sources", "claims", "items"]:
        for item in row.get(key, []) if isinstance(row.get(key, []), list) else []:
            if isinstance(item, dict):
                kinds.add(str(item.get("source_kind", "")))
                kinds.add(str(item.get("source_subkind", "")))
                kinds.add(str(item.get("item_type", "")))
    return {kind for kind in kinds if kind}


def _row_statuses(row: dict[str, object]) -> set[str]:
    statuses = {str(row.get("status", "")), str(row.get("decision", ""))}
    for key in ["items", "decisions", "records"]:
        for item in row.get(key, []) if isinstance(row.get(key, []), list) else []:
            if isinstance(item, dict):
                statuses.add(str(item.get("status", "")))
                statuses.add(str(item.get("decision", "")))
    return {status for status in statuses if status}


def _decisions_for_queue(rows: list[dict[str, object]], queue_token: str) -> list[dict[str, object]]:
    return [row for row in rows if str(row.get("queue_token", "")) == queue_token]


def _queue_with_decisions(queue: dict[str, object], decisions: list[dict[str, object]]) -> dict[str, object]:
    latest: dict[str, dict[str, object]] = {}
    for decision in decisions:
        review_id = str(decision.get("review_id", ""))
        if review_id:
            latest[review_id] = decision
    items: list[dict[str, object]] = []
    approved = rejected = pending = 0
    for item in queue.get("items", []) if isinstance(queue.get("items", []), list) else []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        decision = latest.get(str(row.get("review_id", "")))
        if decision:
            row["status"] = str(decision.get("decision", row.get("status", "suggested")))
            row["decision_reason"] = str(decision.get("reason", ""))
            row["decision_run_id"] = str(decision.get("run_id", ""))
            row["decision_timestamp"] = float(decision.get("timestamp", 0.0) or 0.0)
        status = str(row.get("status", "suggested"))
        if status == "approved":
            approved += 1
        elif status == "rejected":
            rejected += 1
        else:
            pending += 1
        items.append(row)
    result = dict(queue)
    result["items"] = items
    result["approved"] = approved
    result["rejected"] = rejected
    result["pending"] = pending
    result["status"] = "reviewed" if pending == 0 and items else "pending_review"
    return result


def _load_decision_file(path: Path | None) -> dict[str, object]:
    if not path:
        return {}
    payload = read_json(path, default={})
    if not isinstance(payload, dict):
        return {}
    return {
        "approve": set(str(item) for item in payload.get("approve", []) if item),
        "reject": set(str(item) for item in payload.get("reject", []) if item),
        "reopen": set(str(item) for item in payload.get("reopen", []) if item),
        "approve_ranges": set(str(item) for item in payload.get("approve_ranges", []) if item),
        "reject_ranges": set(str(item) for item in payload.get("reject_ranges", []) if item),
        "reopen_ranges": set(str(item) for item in payload.get("reopen_ranges", []) if item),
        "approve_except": set(str(item) for item in payload.get("approve_except", []) if item),
        "reject_except": set(str(item) for item in payload.get("reject_except", []) if item),
        "reason": str(payload.get("reason", "")),
    }


def _expand_review_ranges(items: list[dict[str, object]], ranges: list[str] | None) -> set[str]:
    if not ranges:
        return set()
    review_ids = [str(item.get("review_id", "")) for item in items if item.get("review_id")]
    by_id = set(review_ids)
    expanded: set[str] = set()
    for raw in ranges:
        value = str(raw).strip()
        if not value:
            continue
        if "-" in value and all(part.strip().isdigit() for part in value.split("-", 1)):
            start, end = [int(part.strip()) for part in value.split("-", 1)]
            for index in range(max(start, 1) - 1, min(end, len(review_ids))):
                expanded.add(review_ids[index])
            continue
        separator = ":" if ":" in value else ".." if ".." in value else ""
        if separator:
            start_id, end_id = [part.strip() for part in value.split(separator, 1)]
            if start_id in by_id and end_id in by_id:
                start_index = review_ids.index(start_id)
                end_index = review_ids.index(end_id)
                if start_index > end_index:
                    start_index, end_index = end_index, start_index
                expanded.update(review_ids[start_index:end_index + 1])
            continue
        if value in by_id:
            expanded.add(value)
    return expanded


def _ingestion_policy(policy: dict[str, object]) -> dict[str, object]:
    ingestion = policy.get("ingestion", {})
    return ingestion if isinstance(ingestion, dict) else {}


def _study_source_ref(claim: dict[str, object]) -> str:
    source_id = str(claim.get("source_id", ""))
    source_kind = str(claim.get("source_kind", ""))
    source_subkind = str(claim.get("source_subkind", ""))
    path_ref = str(claim.get("path_ref", ""))
    claim_id = str(claim.get("claim_id", ""))
    return f"study:{source_id}:{source_kind}:{source_subkind}:{path_ref}#claim={claim_id}"


def _study_memory_tags(claim: dict[str, object]) -> list[str]:
    tags = [
        "study:approved",
        f"study:claim:{claim.get('claim_id', '')}",
        f"study:source:{claim.get('source_id', '')}",
        f"study:source_kind:{claim.get('source_kind', '')}",
        f"study:source_subkind:{claim.get('source_subkind', '')}",
    ]
    project = str(claim.get("project_name", ""))
    domain = str(claim.get("domain", ""))
    provenance = claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}
    if project:
        tags.append(f"study:project:{project}")
    if domain:
        tags.append(f"study:domain:{domain}")
    if provenance.get("license_status") == "unknown" or not provenance.get("license"):
        tags.append("study:license:unknown")
    for conflict_id in claim.get("conflict_flags", []) if isinstance(claim.get("conflict_flags", []), list) else []:
        tags.append("study:source_conflict")
        tags.append(f"study:conflict:{conflict_id}")
    for global_conflict_id in provenance.get("global_conflict_ids", []) if isinstance(provenance.get("global_conflict_ids", []), list) else []:
        tags.append(f"study:global_conflict:{global_conflict_id}")
    return [tag for tag in tags if tag and not tag.endswith(":")]


def _format_study_report(snapshot: dict[str, object]) -> str:
    lines = [
        "# MYTHOS Study Report",
        "",
        f"- Queue token: `{snapshot.get('queue_token', '') or 'n/a'}`",
        f"- Policy: `{snapshot.get('policy', {}).get('version', 'fallback') if isinstance(snapshot.get('policy', {}), dict) else 'fallback'}`",
        f"- Sources: {len(snapshot.get('sources', []))}",
        f"- Claims: {len(snapshot.get('claims', []))}",
        f"- Conflicts: {len(snapshot.get('conflicts', []))}",
        f"- Decisions: {len(snapshot.get('decisions', []))}",
        f"- Ingested claims: {len(snapshot.get('ingested_claims', []))}",
        "",
        "## Sources",
    ]
    for source in snapshot.get("sources", [])[:20] if isinstance(snapshot.get("sources", []), list) else []:
        if not isinstance(source, dict):
            continue
        license_label = source.get("license", "") or "UNKNOWN"
        lines.append(f"- `{source.get('source_id', '')}` {source.get('source_subkind', source.get('source_kind', ''))} `{source.get('path_ref', '')}` license={license_label}")
    lines.extend(["", "## Claims"])
    for claim in snapshot.get("claims", [])[:30] if isinstance(snapshot.get("claims", []), list) else []:
        if not isinstance(claim, dict):
            continue
        lines.append(f"- `{claim.get('claim_id', '')}` [{claim.get('source_subkind', claim.get('source_kind', ''))}] {claim.get('text', '')[:180]}")
    lines.extend(["", "## Conflicts"])
    for conflict in snapshot.get("conflicts", [])[:20] if isinstance(snapshot.get("conflicts", []), list) else []:
        if not isinstance(conflict, dict):
            continue
        lines.append(f"- `{conflict.get('conflict_id', '')}` severity={conflict.get('severity', 'medium')} preferred={conflict.get('preferred_source_hint', '')} reason={conflict.get('reason', '')}")
    lines.extend(["", "## Decisions"])
    for decision in snapshot.get("decisions", [])[:30] if isinstance(snapshot.get("decisions", []), list) else []:
        if not isinstance(decision, dict):
            continue
        lines.append(f"- `{decision.get('review_id', '')}` {decision.get('decision', '')}: {decision.get('reason', '')}")
    lines.extend(["", "## Ingested Claims"])
    for record in snapshot.get("ingested_claims", [])[:30] if isinstance(snapshot.get("ingested_claims", []), list) else []:
        if not isinstance(record, dict):
            continue
        lines.append(f"- `{record.get('claim_id', '')}` -> `{record.get('memory_id', '')}` source={record.get('source_id', '')}")
    return "\n".join(lines).strip() + "\n"


def _ingestion_record_for_memory(records: list[dict[str, object]], memory_id: str, source_ref: str | None) -> dict[str, object]:
    for record in records:
        if str(record.get("memory_id", "")) == memory_id:
            return record
    claim_id = _claim_id_from_source_ref(source_ref)
    for record in records:
        if claim_id and str(record.get("claim_id", "")) == claim_id:
            return record
    return {}


def _claim_id_from_source_ref(source_ref: str | None) -> str:
    if not source_ref or "#claim=" not in source_ref:
        return ""
    return source_ref.split("#claim=", 1)[1]


def _source_id_from_source_ref(source_ref: str | None) -> str:
    if not source_ref or not source_ref.startswith("study:"):
        return ""
    parts = source_ref.split(":", 4)
    return parts[1] if len(parts) > 1 else ""


def _latest_decision_for_review(decisions: list[dict[str, object]], review_id: str) -> dict[str, object]:
    matches = [row for row in decisions if str(row.get("review_id", "")) == review_id]
    return matches[-1] if matches else {}


def _history_row(summary: dict[str, object]) -> dict[str, object]:
    return {
        "event_type": "study_history",
        "run_id": summary.get("run_id", ""),
        "timestamp": summary.get("timestamp", time.time()),
        "policy_version": summary.get("policy", {}).get("version", "fallback") if isinstance(summary.get("policy", {}), dict) else "fallback",
        "sources_selected": summary.get("sources_selected", 0),
        "claims_extracted": summary.get("claims_extracted", 0),
        "conflicts_detected": summary.get("conflicts_detected", 0),
        "review_required": summary.get("review_required", 0),
        "source_quality": summary.get("source_quality", 0.0),
        "sources": [
            {
                "source_id": source.get("source_id", ""),
                "source_kind": source.get("source_kind", ""),
                "source_subkind": source.get("source_subkind", ""),
                "domain": source.get("domain", "general"),
                "project_name": source.get("project_name", ""),
                "path_ref": source.get("path_ref", ""),
            }
            for source in summary.get("sources", [])
            if isinstance(source, dict)
        ],
        "claims": [
            {
                "claim_id": claim.get("claim_id", ""),
                "source_id": claim.get("source_id", ""),
                "source_kind": claim.get("source_kind", ""),
                "source_subkind": claim.get("source_subkind", ""),
                "review_required": claim.get("review_required", False),
            }
            for claim in summary.get("claims", [])
            if isinstance(claim, dict)
        ],
        "review_queue_token": summary.get("review_queue", {}).get("queue_token", "") if isinstance(summary.get("review_queue", {}), dict) else "",
    }


def _average(values: list[float]) -> float:
    return sum(values) / max(len(values), 1)


def _append_jsonl(path: Path, row: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


# --- PHASE 14B extensions -------------------------------------------------
_ORIGINAL_LOAD_LOCAL_REPO_SOURCES = StudyEngine.load_local_repo_sources
_ORIGINAL_STUDY_MEMORY_WORKSPACE = StudyEngine.study_memory_workspace
_ORIGINAL_EXPORT_REPORT = StudyEngine.export_report


def _phase14b_load_decision_file(path: Path | None) -> dict[str, object]:
    payload = _load_decision_file(path)
    if not path:
        return payload
    raw = read_json(path, default={})
    if not isinstance(raw, dict):
        return payload
    payload["comment"] = str(raw.get("comment", ""))
    payload["reviewer"] = str(raw.get("reviewer", ""))
    payload["priority"] = str(raw.get("priority", ""))
    payload["comments"] = {str(k): str(v) for k, v in raw.get("comments", {}).items()} if isinstance(raw.get("comments", {}), dict) else {}
    payload["reviewers"] = {str(k): str(v) for k, v in raw.get("reviewers", {}).items()} if isinstance(raw.get("reviewers", {}), dict) else {}
    payload["priorities"] = {str(k): str(v) for k, v in raw.get("priorities", {}).items()} if isinstance(raw.get("priorities", {}), dict) else {}
    return payload


def _phase14b_load_local_repo_sources(self, repo_path=None, allowlist_file=None, repo_manifest=None, policy=None, max_files=None, max_file_kb=None, max_depth=None, extensions=None):
    policy = policy or self.policy()
    requested = _requested_repo_paths(repo_path, repo_manifest)
    allowlist = _load_repo_allowlist(allowlist_file, repo_manifest)
    if len(requested) <= 1:
        result = _ORIGINAL_LOAD_LOCAL_REPO_SOURCES(
            self,
            repo_path=repo_path,
            allowlist_file=allowlist_file,
            repo_manifest=repo_manifest,
            policy=policy,
            max_files=max_files,
            max_file_kb=max_file_kb,
            max_depth=max_depth,
            extensions=extensions,
        )
        result.setdefault("accepted_repos", [])
        result.setdefault("omitted_repos", result.get("denied", []))
        if result.get("allowed") and requested:
            resolved = requested[0].resolve()
            entry = _allowlist_entry_for(resolved, allowlist) if allowlist else {}
            result["accepted_repos"] = [{
                "path": str(resolved),
                "project_name": str(entry.get("project_name", resolved.name)),
                "domain": str(entry.get("domain", "general")),
                "policy_profile": str(entry.get("policy_profile", "")),
            }]
        return result
    merged = {
        "mode": "local_repo",
        "allowed": False,
        "sources": [],
        "warnings": [],
        "denied": [],
        "accepted_repos": [],
        "omitted_repos": [],
        "limits": {},
        "allowlist_entries": len(allowlist),
    }
    for requested_path in requested:
        resolved = requested_path.resolve()
        entry = _allowlist_entry_for(resolved, allowlist)
        if not entry:
            row = {"path": str(resolved), "reason": "repo_not_allowlisted"}
            merged["denied"].append(row)
            merged["omitted_repos"].append(row)
            continue
        item_result = _ORIGINAL_LOAD_LOCAL_REPO_SOURCES(
            self,
            repo_path=resolved,
            allowlist_file=allowlist_file,
            policy=policy,
            max_files=int(entry.get("max_files", max_files)) if entry.get("max_files") is not None else max_files,
            max_file_kb=int(entry.get("max_file_kb", max_file_kb)) if entry.get("max_file_kb") is not None else max_file_kb,
            max_depth=int(entry.get("max_depth", max_depth)) if entry.get("max_depth") is not None else max_depth,
            extensions=extensions,
        )
        merged["sources"].extend(item_result.get("sources", []))
        merged["warnings"].extend(item_result.get("warnings", []))
        merged["denied"].extend(item_result.get("denied", []))
        if item_result.get("allowed"):
            merged["accepted_repos"].append({
                "path": str(resolved),
                "project_name": str(entry.get("project_name", resolved.name)),
                "domain": str(entry.get("domain", "general")),
                "policy_profile": str(entry.get("policy_profile", "")),
            })
        else:
            merged["omitted_repos"].append({"path": str(resolved), "reason": "repo_not_processed"})
        merged["limits"] = item_result.get("limits", merged["limits"])
    merged["allowed"] = bool(merged["sources"])
    return merged


def _phase14b_decide_review_queue(self, queue_token: str, approve_review_ids=None, reject_review_ids=None, reopen_review_ids=None, approve_ranges=None, reject_ranges=None, reopen_ranges=None, approve_except=None, reject_except=None, decision_file=None, approve_all=False, reject_all=False, reason: str = "", dry_run: bool = True):
    queue = self._latest_queue(queue_token)
    run_id = f"study_decide_{int(time.time() * 1000)}"
    if not queue:
        return {"run_id": run_id, "queue_token": queue_token, "dry_run": dry_run, "found": False, "decisions": []}
    items = [item for item in queue.get("items", []) if isinstance(item, dict)]
    approve_ids = set(approve_review_ids or [])
    reject_ids = set(reject_review_ids or [])
    reopen_ids = set(reopen_review_ids or [])
    file_decisions = _phase14b_load_decision_file(decision_file)
    approve_ids.update(file_decisions.get("approve", set()))
    reject_ids.update(file_decisions.get("reject", set()))
    reopen_ids.update(file_decisions.get("reopen", set()))
    approve_ranges = list(approve_ranges or []) + list(file_decisions.get("approve_ranges", set()))
    reject_ranges = list(reject_ranges or []) + list(file_decisions.get("reject_ranges", set()))
    reopen_ranges = list(reopen_ranges or []) + list(file_decisions.get("reopen_ranges", set()))
    approve_ids.update(_expand_review_ranges(items, approve_ranges))
    reject_ids.update(_expand_review_ranges(items, reject_ranges))
    reopen_ids.update(_expand_review_ranges(items, reopen_ranges))
    if not reason and file_decisions.get("reason"):
        reason = str(file_decisions.get("reason", ""))
    if approve_all:
        approve_ids.update(str(item.get("review_id", "")) for item in items)
    if reject_all:
        reject_ids.update(str(item.get("review_id", "")) for item in items)
    approve_ids.difference_update(set(approve_except or []))
    reject_ids.difference_update(set(reject_except or []))
    approve_ids.difference_update(set(file_decisions.get("approve_except", set())))
    reject_ids.difference_update(set(file_decisions.get("reject_except", set())))
    default_comment = str(file_decisions.get("comment", ""))
    default_reviewer = str(file_decisions.get("reviewer", ""))
    default_priority = str(file_decisions.get("priority", ""))
    decisions = []
    now = time.time()
    for item in items:
        review_id = str(item.get("review_id", ""))
        decision = ""
        if review_id in reopen_ids:
            decision = "pending"
        elif review_id in reject_ids:
            decision = "rejected"
        elif review_id in approve_ids:
            decision = "approved"
        if not decision:
            continue
        decisions.append(
            StudyReviewDecision(
                queue_token=queue_token,
                review_id=review_id,
                item_type=str(item.get("item_type", "")),
                decision=decision,
                reason=reason or f"study_review_{decision}",
                run_id=run_id,
                timestamp=now,
                source_id=str(item.get("source_id", "")),
                claim_id=str(item.get("claim_id", "")),
                conflict_id=str(item.get("conflict_id", "")),
                comment=str(file_decisions.get("comments", {}).get(review_id, default_comment)),
                reviewer=str(file_decisions.get("reviewers", {}).get(review_id, default_reviewer)),
                priority=str(file_decisions.get("priorities", {}).get(review_id, default_priority)),
            )
        )
    existing = _decisions_for_queue(list(iter_jsonl(self.review_decisions_path)), queue_token)
    projected = existing + [decision.to_dict() for decision in decisions]
    queue_view = _queue_with_decisions(queue, projected)
    if not dry_run:
        for decision in decisions:
            _append_jsonl(self.review_decisions_path, decision.to_dict())
        _append_jsonl(
            self.history_path,
            {
                "event_type": "study_review_decision",
                "run_id": run_id,
                "queue_token": queue_token,
                "timestamp": now,
                "decisions": [decision.to_dict() for decision in decisions],
                "approved": queue_view["approved"],
                "rejected": queue_view["rejected"],
                "pending": queue_view["pending"],
            },
        )
    return {
        "run_id": run_id,
        "queue_token": queue_token,
        "dry_run": dry_run,
        "found": True,
        "decisions": [decision.to_dict() for decision in decisions],
        "queue": queue_view,
    }


def _phase14b_tombstone_study_memory(self, memory_store, memory_id=None, claim_id=None, queue_token=None, source_id=None, project=None, memory_ids=None, claim_ids=None, restore=False, reason: str = "", dry_run: bool = True):
    run_id = f"study_tombstone_{int(time.time() * 1000)}"
    targets = self._study_memory_targets(memory_store, memory_id=memory_id, claim_id=claim_id, queue_token=queue_token)
    ingested = list(iter_jsonl(self.ingested_claims_path))
    target_memory_ids = set(memory_ids or [])
    target_claim_ids = set(claim_ids or [])
    for record in ingested:
        if source_id and str(record.get("source_id", "")) != source_id:
            continue
        if project and str(record.get("project_name", "")) != project:
            continue
        if target_claim_ids and str(record.get("claim_id", "")) not in target_claim_ids:
            continue
        if record.get("memory_id"):
            target_memory_ids.add(str(record.get("memory_id")))
    if source_id or project or target_memory_ids or target_claim_ids:
        for memory in memory_store.all_items():
            if memory.memory_id in target_memory_ids or (
                target_claim_ids and any(f"study:claim:{claim}" in memory.semantic_tags for claim in target_claim_ids)
            ) or (project and f"study:project:{project}" in memory.semantic_tags):
                targets.append((memory, _ingestion_record_for_memory(ingested, memory.memory_id, memory.source_ref)))
    dedup = {memory.memory_id: (memory, record) for memory, record in targets}
    targets = list(dedup.values())
    records = []
    now = time.time()
    impacted_projects = set()
    impacted_sources = set()
    impacted_conflicts = set()
    for memory, record in targets:
        before = memory.to_dict()
        tags = set(memory.semantic_tags)
        action = "restore" if restore else "tombstone"
        if restore:
            tags.discard("study:tombstoned")
            tags.add("study:restored")
            status = "active"
        else:
            tags.add("study:tombstoned")
            status = "tombstoned"
            tombstone_policy = self.policy().get("tombstone", {}) if isinstance(self.policy().get("tombstone", {}), dict) else {}
            memory.confidence = min(memory.confidence, float(tombstone_policy.get("confidence_floor", 0.05)))
            memory.gravity_score = min(memory.gravity_score, float(tombstone_policy.get("gravity_floor", 0.0)))
        impacted_projects.update([str(record.get("project_name", ""))] if record.get("project_name") else [])
        impacted_sources.update([str(record.get("source_id", ""))] if record.get("source_id") else [])
        impacted_conflicts.update(
            tag.split("study:conflict:", 1)[1]
            for tag in tags
            if str(tag).startswith("study:conflict:")
        )
        memory.semantic_tags = sorted(tags)[:32]
        after = memory.to_dict()
        row = {
            "event_type": "study_memory_tombstone",
            "run_id": run_id,
            "timestamp": now,
            "dry_run": dry_run,
            "action": action,
            "status": status,
            "memory_id": memory.memory_id,
            "claim_id": record.get("claim_id", ""),
            "queue_token": record.get("queue_token", queue_token or ""),
            "source_id": record.get("source_id", source_id or ""),
            "source_kind": record.get("source_kind", ""),
            "source_subkind": record.get("source_subkind", ""),
            "project_name": record.get("project_name", project or ""),
            "reason": reason or f"study_memory_{action}",
            "before": before,
            "after": after,
        }
        records.append(row)
        if not dry_run:
            memory_store.update(memory)
            _append_jsonl(self.memory_tombstones_path, row)
    impact = {
        "memory_count": len(records),
        "projects": sorted(impacted_projects),
        "sources": sorted(impacted_sources),
        "conflicts": sorted(impacted_conflicts),
        "promotable_or_relevant": 0,
    }
    if not dry_run:
        _append_jsonl(
            self.history_path,
            {
                "event_type": "study_memory_tombstone",
                "run_id": run_id,
                "timestamp": now,
                "action": "restore" if restore else "tombstone",
                "records": records,
                "impact": impact,
            },
        )
    return {
        "run_id": run_id,
        "dry_run": dry_run,
        "action": "restore" if restore else "tombstone",
        "planned": len(records),
        "applied": 0 if dry_run else len(records),
        "impact": impact,
        "records": records,
    }


def _phase14b_compare_snapshots(self, snapshot_id_a: str, snapshot_id_b: str) -> dict[str, object]:
    rows = {str(row.get("snapshot_id", "")): row for row in iter_jsonl(self.snapshot_index_path)}
    row_a = rows.get(snapshot_id_a, {})
    row_b = rows.get(snapshot_id_b, {})
    if not row_a or not row_b:
        return {"found": False, "snapshot_id_a": snapshot_id_a, "snapshot_id_b": snapshot_id_b, "diff": {}}
    snap_a = read_json(Path(str(row_a.get("path", ""))), default={})
    snap_b = read_json(Path(str(row_b.get("path", ""))), default={})
    sources_a = {str(item.get("source_id", "")) for item in snap_a.get("sources", []) if isinstance(item, dict)}
    sources_b = {str(item.get("source_id", "")) for item in snap_b.get("sources", []) if isinstance(item, dict)}
    claims_a = {str(item.get("claim_id", "")) for item in snap_a.get("claims", []) if isinstance(item, dict)}
    claims_b = {str(item.get("claim_id", "")) for item in snap_b.get("claims", []) if isinstance(item, dict)}
    conflicts_a = {str(item.get("conflict_id", "")) for item in snap_a.get("conflicts", []) if isinstance(item, dict)}
    conflicts_b = {str(item.get("conflict_id", "")) for item in snap_b.get("conflicts", []) if isinstance(item, dict)}
    ingested_a = {str(item.get("claim_id", "")) for item in snap_a.get("ingested_claims", []) if isinstance(item, dict)}
    ingested_b = {str(item.get("claim_id", "")) for item in snap_b.get("ingested_claims", []) if isinstance(item, dict)}
    return {
        "found": True,
        "snapshot_id_a": snapshot_id_a,
        "snapshot_id_b": snapshot_id_b,
        "diff": {
            "sources_added": sorted(sources_b - sources_a),
            "sources_removed": sorted(sources_a - sources_b),
            "claims_added": sorted(claims_b - claims_a),
            "claims_removed": sorted(claims_a - claims_b),
            "conflicts_added": sorted(conflicts_b - conflicts_a),
            "conflicts_resolved": sorted(conflicts_a - conflicts_b),
            "ingested_added": sorted(ingested_b - ingested_a),
            "ingested_removed": sorted(ingested_a - ingested_b),
        },
    }


def _phase14b_export_report(self, queue_token: str | None = None, dry_run: bool = True):
    result = _ORIGINAL_EXPORT_REPORT(self, queue_token=queue_token, dry_run=True)
    snapshot = self.export_snapshot(queue_token=queue_token, dry_run=True)["snapshot"]
    warnings = []
    for source in snapshot.get("sources", []):
        if isinstance(source, dict):
            meta = source.get("metadata", {}) if isinstance(source.get("metadata", {}), dict) else {}
            if not source.get("license") or meta.get("license_status") == "unknown":
                warnings.append(f"- Unknown license: {source.get('source_id', '')} {source.get('path_ref', '')}")
    extra = [
        "",
        "## Executive Summary",
        f"- Queue token: `{queue_token or 'n/a'}`",
        f"- Sources processed: {len(snapshot.get('sources', []))}",
        f"- Claims processed: {len(snapshot.get('claims', []))}",
    ]
    if warnings:
        extra.extend(["", "## License Warnings", *warnings])
    result["report"] = result["report"].rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    return result


def _phase14b_study_memory_workspace(self, memory_store, memory_id=None, claim_id=None, queue_token=None, source_id=None, status=None, limit: int = 20):
    rows = _ORIGINAL_STUDY_MEMORY_WORKSPACE(
        self,
        memory_store=memory_store,
        memory_id=memory_id,
        claim_id=claim_id,
        queue_token=queue_token,
        source_id=source_id,
        status=status,
        limit=limit,
    )
    for row in rows:
        state = row.get("status", "active")
        row["state"] = state
        row["status"] = state
        tags = row.get("semantic_tags", []) if isinstance(row.get("semantic_tags", []), list) else []
        row["license_unknown"] = "study:license:unknown" in tags
        row["global_conflict_ids"] = [str(tag).split("study:global_conflict:", 1)[1] for tag in tags if str(tag).startswith("study:global_conflict:")]
    return rows


StudyEngine.load_local_repo_sources = _phase14b_load_local_repo_sources
StudyEngine.decide_review_queue = _phase14b_decide_review_queue
StudyEngine.tombstone_study_memory = _phase14b_tombstone_study_memory
StudyEngine.compare_snapshots = _phase14b_compare_snapshots
StudyEngine.export_report = _phase14b_export_report
StudyEngine.study_memory_workspace = _phase14b_study_memory_workspace


# --- PHASE 15A extensions -------------------------------------------------
PROJECT_BUDGETS_FILE = "project_budgets.json"

DEFAULT_PROJECT_BUDGETS = {
    "version": "fallback-phase15a",
    "default": {
        "project_name": "default",
        "domain": "general",
        "risk_level": "medium",
        "preferred_policy_profile": "general_balanced",
        "max_sources_per_cycle": 8,
        "max_claims_per_cycle": 12,
        "max_ingestions_per_cycle": 4,
        "max_tombstones_per_cycle": 4,
        "allowed_license_status": [],
        "allowed_domains": [],
    },
    "projects": {},
}

_ORIGINAL_PHASE15A_INTAKE = StudyEngine.intake
_ORIGINAL_PHASE15A_DECIDE_REVIEW_QUEUE = StudyEngine.decide_review_queue
_ORIGINAL_PHASE15A_INGEST_APPROVED_CLAIMS = StudyEngine.ingest_approved_claims
_ORIGINAL_PHASE15A_TOMBSTONE_STUDY_MEMORY = StudyEngine.tombstone_study_memory
_ORIGINAL_PHASE15A_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE15A_EXPORT_SNAPSHOT = StudyEngine.export_snapshot
_ORIGINAL_PHASE15A_COMPARE_SNAPSHOTS = StudyEngine.compare_snapshots
_ORIGINAL_PHASE15A_STUDY_MEMORY_WORKSPACE = StudyEngine.study_memory_workspace


def _phase15a_budget_path(self) -> Path:
    return self.fixtures / PROJECT_BUDGETS_FILE


def _phase15a_cycles_path(self) -> Path:
    path = self.runtime / "study_cycles.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase15a_load_project_budgets(self) -> dict[str, object]:
    payload = read_json(_phase15a_budget_path(self), default={})
    if not isinstance(payload, dict):
        payload = {}
    return _deep_merge(json.loads(json.dumps(DEFAULT_PROJECT_BUDGETS)), payload)


def _phase15a_cycle_id(cycle_id: str | None = None) -> str:
    return cycle_id or f"study_cycle_{int(time.time() * 1000)}"


def _phase15a_project_budget(budgets: dict[str, object], project_name: str, domain: str = "") -> dict[str, object]:
    default = budgets.get("default", {}) if isinstance(budgets.get("default", {}), dict) else {}
    projects = budgets.get("projects", {}) if isinstance(budgets.get("projects", {}), dict) else {}
    budget = _deep_merge(dict(default), projects.get(project_name, {}) if isinstance(projects.get(project_name, {}), dict) else {})
    if project_name and not budget.get("project_name"):
        budget["project_name"] = project_name
    if domain and not budget.get("domain"):
        budget["domain"] = domain
    return budget


def _phase15a_license_status(row: dict[str, object]) -> str:
    metadata = row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}
    provenance = row.get("provenance", {}) if isinstance(row.get("provenance", {}), dict) else {}
    return str(metadata.get("license_status", provenance.get("license_status", "known" if row.get("license") or provenance.get("license") else "unknown")))


def _phase15a_project(row: dict[str, object]) -> str:
    provenance = row.get("provenance", {}) if isinstance(row.get("provenance", {}), dict) else {}
    return str(row.get("project_name", provenance.get("project_name", "")))


def _phase15a_domain(row: dict[str, object]) -> str:
    return str(row.get("domain", "general") or "general")


def _phase15a_budget_allows(row: dict[str, object], budget: dict[str, object]) -> tuple[bool, str]:
    allowed_licenses = budget.get("allowed_license_status", [])
    if isinstance(allowed_licenses, list) and allowed_licenses:
        status = _phase15a_license_status(row)
        if status not in {str(item) for item in allowed_licenses}:
            return False, f"license_status_not_allowed:{status}"
    allowed_domains = budget.get("allowed_domains", [])
    if isinstance(allowed_domains, list) and allowed_domains:
        domain = _phase15a_domain(row)
        if domain not in {str(item) for item in allowed_domains}:
            return False, f"domain_not_allowed:{domain}"
    return True, ""


def _phase15a_apply_intake_budget(
    sources: list[dict[str, object]],
    claims: list[dict[str, object]],
    budgets: dict[str, object],
    cycle_id: str,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
    source_usage: dict[str, int] = {}
    claim_usage: dict[str, int] = {}
    selected_sources: list[dict[str, object]] = []
    selected_claims: list[dict[str, object]] = []
    omitted: list[dict[str, object]] = []

    for source in sources:
        project = _phase15a_project(source) or "default"
        budget = _phase15a_project_budget(budgets, project, _phase15a_domain(source))
        allowed, reason = _phase15a_budget_allows(source, budget)
        max_sources = int(budget.get("max_sources_per_cycle", 8))
        if not allowed:
            omitted.append({"item_type": "source", "source_id": source.get("source_id", ""), "project_name": project, "reason": reason})
            continue
        if source_usage.get(project, 0) >= max_sources:
            omitted.append({"item_type": "source", "source_id": source.get("source_id", ""), "project_name": project, "reason": "max_sources_per_cycle"})
            continue
        source = dict(source)
        metadata = source.get("metadata", {}) if isinstance(source.get("metadata", {}), dict) else {}
        metadata["cycle_id"] = cycle_id
        metadata["project_budget"] = _phase15a_budget_summary_row(budget)
        source["metadata"] = metadata
        source_usage[project] = source_usage.get(project, 0) + 1
        selected_sources.append(source)

    selected_source_ids = {str(source.get("source_id", "")) for source in selected_sources}
    for claim in claims:
        if str(claim.get("source_id", "")) not in selected_source_ids:
            continue
        project = _phase15a_project(claim) or "default"
        budget = _phase15a_project_budget(budgets, project, _phase15a_domain(claim))
        allowed, reason = _phase15a_budget_allows(claim, budget)
        max_claims = int(budget.get("max_claims_per_cycle", 12))
        if not allowed:
            omitted.append({"item_type": "claim", "claim_id": claim.get("claim_id", ""), "project_name": project, "reason": reason})
            continue
        if claim_usage.get(project, 0) >= max_claims:
            omitted.append({"item_type": "claim", "claim_id": claim.get("claim_id", ""), "project_name": project, "reason": "max_claims_per_cycle"})
            continue
        claim = dict(claim)
        provenance = claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}
        provenance["cycle_id"] = cycle_id
        provenance["project_budget"] = _phase15a_budget_summary_row(budget)
        claim["provenance"] = provenance
        claim_usage[project] = claim_usage.get(project, 0) + 1
        selected_claims.append(claim)

    project_names = sorted({*_phase15a_count_keys(source_usage), *_phase15a_count_keys(claim_usage)})
    project_rows: dict[str, object] = {}
    for project in project_names:
        budget = _phase15a_project_budget(budgets, project)
        project_rows[project] = {
            "budget": _phase15a_budget_summary_row(budget),
            "usage": {
                "sources": source_usage.get(project, 0),
                "claims": claim_usage.get(project, 0),
            },
            "omitted": [row for row in omitted if row.get("project_name") == project],
        }
    return selected_sources, selected_claims, {
        "version": budgets.get("version", "fallback-phase15a"),
        "cycle_id": cycle_id,
        "projects": project_rows,
        "omitted": omitted,
    }


def _phase15a_count_keys(counts: dict[str, int]) -> set[str]:
    return {key for key, value in counts.items() if value > 0}


def _phase15a_budget_summary_row(budget: dict[str, object]) -> dict[str, object]:
    keys = [
        "project_name",
        "domain",
        "risk_level",
        "preferred_policy_profile",
        "max_sources_per_cycle",
        "max_claims_per_cycle",
        "max_ingestions_per_cycle",
        "max_tombstones_per_cycle",
        "allowed_license_status",
        "allowed_domains",
    ]
    return {key: budget.get(key) for key in keys if key in budget}


def _phase15a_append_cycle_event(self, row: dict[str, object]) -> None:
    _append_jsonl(_phase15a_cycles_path(self), row)


def _phase15a_cycle_row(cycle_id: str, event_type: str, run_id: str, payload: dict[str, object]) -> dict[str, object]:
    return {
        "event_type": "study_cycle",
        "cycle_id": cycle_id,
        "cycle_event": event_type,
        "run_id": run_id,
        "timestamp": time.time(),
        "queue_token": payload.get("queue_token", ""),
        "projects": sorted(_row_projects(payload)),
        "summary": payload,
    }


def _phase15a_intake(
    self,
    sources: list[StudySource] | None = None,
    source_file: Path | None = None,
    text: str | None = None,
    repo_path: Path | None = None,
    allowlist_file: Path | None = None,
    repo_manifest: Path | None = None,
    max_files: int | None = None,
    max_file_kb: int | None = None,
    max_depth: int | None = None,
    extensions: list[str] | None = None,
    dry_run: bool = True,
    review_queue: bool = False,
    limit: int | None = None,
    cycle_id: str | None = None,
) -> dict[str, object]:
    active_cycle_id = _phase15a_cycle_id(cycle_id)
    preview = _ORIGINAL_PHASE15A_INTAKE(
        self,
        sources=sources,
        source_file=source_file,
        text=text,
        repo_path=repo_path,
        allowlist_file=allowlist_file,
        repo_manifest=repo_manifest,
        max_files=max_files,
        max_file_kb=max_file_kb,
        max_depth=max_depth,
        extensions=extensions,
        dry_run=True,
        review_queue=False,
        limit=limit,
    )
    budgets = _phase15a_load_project_budgets(self)
    selected_sources, selected_claims, budget_summary = _phase15a_apply_intake_budget(
        [row for row in preview.get("sources", []) if isinstance(row, dict)],
        [row for row in preview.get("claims", []) if isinstance(row, dict)],
        budgets,
        active_cycle_id,
    )
    policy = self.policy()
    claim_objs = [StudyClaim(**claim) for claim in selected_claims]
    conflicts = detect_source_conflicts(claim_objs, policy=policy)
    for conflict in conflicts:
        conflict.global_conflict_ids = [f"global_{conflict.conflict_id}"]
    _mark_claim_conflicts(claim_objs, conflicts)
    for claim in claim_objs:
        if claim.conflict_flags:
            claim.provenance.setdefault("global_conflict_ids", [])
            existing = set(str(item) for item in claim.provenance.get("global_conflict_ids", []))
            existing.update(f"global_{conflict_id}" for conflict_id in claim.conflict_flags)
            claim.provenance["global_conflict_ids"] = sorted(existing)
    selected_claims = [claim.to_dict() for claim in claim_objs]
    source_objs = [source_from_dict(source) for source in selected_sources]
    queue = self._build_review_queue(
        sources=source_objs,
        claims=claim_objs,
        conflicts=conflicts,
        policy=policy,
    ) if review_queue else {}
    if queue:
        queue["cycle_id"] = active_cycle_id
        queue["budget_summary"] = budget_summary
        _phase15a_annotate_queue_items(queue, selected_claims, selected_sources)

    summary = dict(preview)
    summary.update(
        {
            "dry_run": dry_run,
            "cycle": {
                "cycle_id": active_cycle_id,
                "budget_version": budgets.get("version", "fallback-phase15a"),
                "phase": "intake",
            },
            "budget_summary": budget_summary,
            "sources_selected": len(selected_sources),
            "claims_extracted": len(selected_claims),
            "conflicts_detected": len(conflicts),
            "review_required": sum(1 for claim in selected_claims if claim.get("review_required")),
            "source_quality": round(_average([float(claim.get("source_quality", 0.0) or 0.0) for claim in selected_claims]), 4),
            "sources": selected_sources,
            "claims": selected_claims,
            "conflicts": [conflict.to_dict() for conflict in conflicts],
            "review_queue": queue,
            "prechange_risk_preview": _phase15a_prechange_risk_from_budget(budget_summary),
        }
    )
    if not dry_run:
        for source in source_objs:
            _append_jsonl(self.sources_path, source.to_dict())
        for claim in selected_claims:
            _append_jsonl(self.claims_path, claim)
        for conflict in conflicts:
            _append_jsonl(self.conflicts_path, conflict.to_dict())
        history = _history_row(summary)
        history["cycle_id"] = active_cycle_id
        history["budget_summary"] = budget_summary
        _append_jsonl(self.history_path, history)
        if queue:
            _append_jsonl(self.review_queue_path, queue)
        _phase15a_append_cycle_event(self, _phase15a_cycle_row(active_cycle_id, "intake", str(summary.get("run_id", "")), summary))
    record_event("study", "Processed project-budgeted study intake", **summary)
    return summary


def _phase15a_annotate_queue_items(queue: dict[str, object], claims: list[dict[str, object]], sources: list[dict[str, object]]) -> None:
    claims_by_id = {str(claim.get("claim_id", "")): claim for claim in claims}
    sources_by_id = {str(source.get("source_id", "")): source for source in sources}
    for item in queue.get("items", []) if isinstance(queue.get("items", []), list) else []:
        if not isinstance(item, dict):
            continue
        claim = claims_by_id.get(str(item.get("claim_id", "")), {})
        source = sources_by_id.get(str(item.get("source_id", "")), {})
        project = _phase15a_project(claim) or _phase15a_project(source)
        if project:
            item["project_name"] = project
        if claim:
            item["cycle_id"] = claim.get("provenance", {}).get("cycle_id", "") if isinstance(claim.get("provenance", {}), dict) else ""
        elif source:
            item["cycle_id"] = source.get("metadata", {}).get("cycle_id", "") if isinstance(source.get("metadata", {}), dict) else ""


def _phase15a_prechange_risk_from_budget(budget_summary: dict[str, object]) -> dict[str, object]:
    omitted = budget_summary.get("omitted", []) if isinstance(budget_summary.get("omitted", []), list) else []
    high_risk = [
        row for row in omitted
        if isinstance(row, dict) and (
            "license" in str(row.get("reason", ""))
            or "domain" in str(row.get("reason", ""))
        )
    ]
    return {
        "risk_level": "high" if high_risk else "medium" if omitted else "low",
        "omitted_items": len(omitted),
        "license_or_domain_warnings": len(high_risk),
    }


def _phase15a_decide_review_queue(self, *args, cycle_id: str | None = None, **kwargs):
    queue_token = kwargs.get("queue_token") if "queue_token" in kwargs else args[0] if args else ""
    result = _ORIGINAL_PHASE15A_DECIDE_REVIEW_QUEUE(self, *args, **kwargs)
    queue = self._latest_queue(str(queue_token))
    parent_cycle_id = str(queue.get("cycle_id", "")) if isinstance(queue, dict) else ""
    active_cycle_id = cycle_id or _phase15a_cycle_id()
    result["cycle_id"] = active_cycle_id
    result["budget_summary"] = queue.get("budget_summary", {}) if isinstance(queue, dict) else {}
    for decision in result.get("decisions", []) if isinstance(result.get("decisions", []), list) else []:
        if isinstance(decision, dict):
            decision["cycle_id"] = active_cycle_id
    dry_run = bool(kwargs.get("dry_run", True))
    if not dry_run and result.get("found"):
        _phase15a_append_cycle_event(
            self,
            _phase15a_cycle_row(active_cycle_id, "review_decision", str(result.get("run_id", "")), result),
        )
    return result


def _phase15a_ingest_approved_claims(
    self,
    memory_store,
    queue_token: str,
    dry_run: bool = True,
    claim_ids: list[str] | None = None,
    limit: int | None = None,
    cycle_id: str | None = None,
) -> dict[str, object]:
    queue = self._latest_queue(queue_token)
    parent_cycle_id = str(queue.get("cycle_id", "")) if isinstance(queue, dict) else ""
    active_cycle_id = cycle_id or _phase15a_cycle_id()
    preview = _ORIGINAL_PHASE15A_INGEST_APPROVED_CLAIMS(
        self,
        memory_store=memory_store,
        queue_token=queue_token,
        dry_run=True,
        claim_ids=claim_ids,
        limit=limit,
    )
    if not preview.get("found", True):
        preview["cycle_id"] = active_cycle_id
        return preview
    budgets = _phase15a_load_project_budgets(self)
    claim_map = {str(row.get("claim_id", "")): row for row in iter_jsonl(self.claims_path)}
    project_usage: dict[str, int] = {}
    filtered: list[dict[str, object]] = []
    omitted = list(preview.get("omitted", [])) if isinstance(preview.get("omitted", []), list) else []
    for record in preview.get("records", []) if isinstance(preview.get("records", []), list) else []:
        if not isinstance(record, dict):
            continue
        claim = claim_map.get(str(record.get("claim_id", "")), {})
        project = str(record.get("project_name", "")) or _phase15a_project(claim) or "default"
        budget = _phase15a_project_budget(budgets, project, _phase15a_domain(claim))
        allowed, reason = _phase15a_budget_allows(claim, budget)
        max_ingestions = int(budget.get("max_ingestions_per_cycle", 4))
        if not allowed:
            omitted.append({"claim_id": record.get("claim_id", ""), "project_name": project, "reason": reason})
            continue
        if project_usage.get(project, 0) >= max_ingestions:
            omitted.append({"claim_id": record.get("claim_id", ""), "project_name": project, "reason": "max_ingestions_per_cycle"})
            continue
        project_usage[project] = project_usage.get(project, 0) + 1
        filtered.append(record)

    run_id = f"study_ingest_{int(time.time() * 1000)}"
    records: list[dict[str, object]] = []
    now = time.time()
    for record in filtered:
        claim = claim_map.get(str(record.get("claim_id", "")), {})
        if not claim:
            continue
        provenance = claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}
        provenance = dict(provenance)
        provenance["cycle_id"] = active_cycle_id
        if parent_cycle_id:
            provenance["parent_cycle_id"] = parent_cycle_id
        provenance["project_budget"] = _phase15a_budget_summary_row(
            _phase15a_project_budget(budgets, str(record.get("project_name", "")) or _phase15a_project(claim), _phase15a_domain(claim))
        )
        provenance["risk_preview"] = {"risk_level": "low", "operation": "ingest_approved_claim"}
        memory_id = f"dry_run:{record.get('claim_id', '')}"
        if not dry_run:
            memory = memory_store.store(
                content=str(claim.get("text", "")),
                memory_type="study_claim",
                source_ref=_study_source_ref(claim),
                confidence=float(_ingestion_policy(self.policy()).get("confidence", 0.84)),
                gravity_score=float(_ingestion_policy(self.policy()).get("gravity_score", 0.58)),
            )
            tags = set(memory.semantic_tags)
            tags.update(_study_memory_tags({**claim, "provenance": provenance}))
            tags.add(f"study:cycle:{active_cycle_id}")
            memory.semantic_tags = sorted(tags)[:32]
            memory_store.update(memory)
            memory_id = memory.memory_id
        row = dict(record)
        row.update(
            {
                "run_id": run_id,
                "cycle_id": active_cycle_id,
                "memory_id": memory_id,
                "timestamp": now,
                "provenance": provenance,
                "status": "ingested",
            }
        )
        records.append(row)
        if not dry_run:
            _append_jsonl(self.ingested_claims_path, row)
    result = {
        "run_id": run_id,
        "queue_token": queue_token,
        "cycle_id": active_cycle_id,
        "parent_cycle_id": parent_cycle_id,
        "dry_run": dry_run,
        "found": True,
        "planned": len(records),
        "ingested": 0 if dry_run else len(records),
        "records": records,
        "omitted": omitted,
        "project_usage": project_usage,
        "risk_preview": {"risk_level": "low" if records else "medium", "operation": "ingest_approved_claims"},
    }
    if not dry_run:
        _append_jsonl(self.history_path, {"event_type": "study_claim_ingestion", **result, "timestamp": now})
        _phase15a_append_cycle_event(self, _phase15a_cycle_row(active_cycle_id, "ingestion", run_id, result))
    return result


def _phase15a_tombstone_study_memory(self, memory_store, memory_id=None, claim_id=None, queue_token=None, source_id=None, project=None, memory_ids=None, claim_ids=None, restore=False, reason: str = "", dry_run: bool = True, cycle_id: str | None = None):
    active_cycle_id = _phase15a_cycle_id(cycle_id)
    preview = _ORIGINAL_PHASE15A_TOMBSTONE_STUDY_MEMORY(
        self,
        memory_store,
        memory_id=memory_id,
        claim_id=claim_id,
        queue_token=queue_token,
        source_id=source_id,
        project=project,
        memory_ids=memory_ids,
        claim_ids=claim_ids,
        restore=restore,
        reason=reason,
        dry_run=True,
    )
    budgets = _phase15a_load_project_budgets(self)
    usage: dict[str, int] = {}
    filtered_records: list[dict[str, object]] = []
    omitted: list[dict[str, object]] = []
    for row in preview.get("records", []) if isinstance(preview.get("records", []), list) else []:
        if not isinstance(row, dict):
            continue
        project_name = str(row.get("project_name", "")) or "default"
        budget = _phase15a_project_budget(budgets, project_name)
        max_tombstones = int(budget.get("max_tombstones_per_cycle", 4))
        if usage.get(project_name, 0) >= max_tombstones:
            omitted.append({"memory_id": row.get("memory_id", ""), "project_name": project_name, "reason": "max_tombstones_per_cycle"})
            continue
        usage[project_name] = usage.get(project_name, 0) + 1
        row["cycle_id"] = active_cycle_id
        filtered_records.append(row)
    target_ids = [str(row.get("memory_id", "")) for row in filtered_records if row.get("memory_id")]
    if dry_run:
        result = dict(preview)
        result["records"] = filtered_records
        result["planned"] = len(filtered_records)
        result["applied"] = 0
    else:
        result = _ORIGINAL_PHASE15A_TOMBSTONE_STUDY_MEMORY(
            self,
            memory_store,
            memory_ids=target_ids,
            restore=restore,
            reason=reason,
            dry_run=False,
        )
        for row in result.get("records", []) if isinstance(result.get("records", []), list) else []:
            if isinstance(row, dict):
                row["cycle_id"] = active_cycle_id
    risk_preview = _phase15a_risk_preview(filtered_records)
    result["cycle_id"] = active_cycle_id
    result["risk_preview"] = risk_preview
    result["omitted"] = omitted
    result["retrieval_impact"] = _phase15a_retrieval_impact_from_records(filtered_records)
    if not dry_run:
        _phase15a_append_cycle_event(
            self,
            _phase15a_cycle_row(active_cycle_id, "restore" if restore else "tombstone", str(result.get("run_id", "")), result),
        )
    return result


def _phase15a_risk_preview(records: list[dict[str, object]]) -> dict[str, object]:
    conflicts = {
        conflict for row in records
        for conflict in (row.get("impact", {}).get("conflicts", []) if isinstance(row.get("impact", {}), dict) else [])
    }
    projects = {str(row.get("project_name", "")) for row in records if row.get("project_name")}
    count = len(records)
    return {
        "risk_level": "high" if conflicts or count > 3 else "medium" if count else "low",
        "memories_affected": count,
        "projects_affected": sorted(projects),
        "conflicts_affected": sorted(conflicts),
    }


def _phase15a_retrieval_impact_from_records(records: list[dict[str, object]]) -> dict[str, object]:
    projects = sorted({str(row.get("project_name", "")) for row in records if row.get("project_name")})
    sources = sorted({str(row.get("source_id", "")) for row in records if row.get("source_id")})
    return {
        "memories_affected": len(records),
        "projects": projects,
        "sources": sources,
        "impact_level": "medium" if records else "low",
    }


def _phase15a_inspect(self, include_history=False, include_sources=False, include_claims=False, include_review_queues=False, include_decisions=False, include_ingested=False, include_conflicts=False, include_snapshots=False, include_reports=False, include_tombstones=False, include_memories=False, include_cycles=False, include_retrieval_impact=False, memory_store=None, queue_token=None, source_id=None, claim_id=None, memory_id=None, project=None, domain=None, kind=None, status=None, since_seconds=None, limit=20, cycle_id=None):
    payload = _ORIGINAL_PHASE15A_INSPECT(
        self,
        include_history=include_history,
        include_sources=include_sources,
        include_claims=include_claims,
        include_review_queues=include_review_queues,
        include_decisions=include_decisions,
        include_ingested=include_ingested,
        include_conflicts=include_conflicts,
        include_snapshots=include_snapshots,
        include_reports=include_reports,
        include_tombstones=include_tombstones,
        include_memories=include_memories,
        memory_store=memory_store,
        queue_token=queue_token,
        source_id=source_id,
        claim_id=claim_id,
        memory_id=memory_id,
        project=project,
        domain=domain,
        kind=kind,
        status=status,
        since_seconds=since_seconds,
        limit=limit,
    )
    if include_memories and project and isinstance(payload.get("study_memories"), list):
        payload["study_memories"] = [
            row for row in payload["study_memories"]
            if isinstance(row, dict) and (
                row.get("project_name") == project
                or f"study:project:{project}" in row.get("semantic_tags", [])
            )
        ][:limit if limit > 0 else None]
    if include_cycles:
        cycles = _filter_study_rows(
            list(iter_jsonl(_phase15a_cycles_path(self))),
            queue_token=queue_token,
            source_id=source_id,
            claim_id=claim_id,
            memory_id=memory_id,
            project=project,
            domain=domain,
            kind=kind,
            status=status,
            since_seconds=since_seconds,
            limit=limit,
        )
        if cycle_id:
            cycles = [row for row in cycles if str(row.get("cycle_id", "")) == cycle_id]
        payload["cycles"] = cycles
    if project:
        payload["project_summary"] = _phase15a_project_summary(self, project, memory_store=memory_store)
    if include_retrieval_impact:
        payload["retrieval_impact"] = self.retrieval_impact_audit(
            memory_store=memory_store,
            project=project,
            queue_token=queue_token,
            source_id=source_id,
            claim_id=claim_id,
            memory_id=memory_id,
        )
    if include_memories and isinstance(payload.get("study_memories"), list):
        active = sum(1 for row in payload["study_memories"] if isinstance(row, dict) and row.get("status") == "active")
        tombstoned = sum(1 for row in payload["study_memories"] if isinstance(row, dict) and row.get("status") == "tombstoned")
        payload["summary"] = {"active": active, "tombstoned": tombstoned, "total": len(payload["study_memories"])}
    return payload


def _phase15a_project_summary(self, project: str, memory_store=None) -> dict[str, object]:
    cycles = [row for row in iter_jsonl(_phase15a_cycles_path(self)) if project in _row_projects(row)]
    sources = [row for row in iter_jsonl(self.sources_path) if _phase15a_project(row) == project]
    claims = [row for row in iter_jsonl(self.claims_path) if _phase15a_project(row) == project]
    memories = self.study_memory_workspace(memory_store=memory_store, limit=0) if memory_store is not None else []
    project_memories = [
        row for row in memories
        if isinstance(row, dict)
        and (row.get("project_name") == project or f"study:project:{project}" in row.get("semantic_tags", []))
    ]
    budget = _phase15a_project_budget(_phase15a_load_project_budgets(self), project)
    return {
        "project_name": project,
        "budget": _phase15a_budget_summary_row(budget),
        "sources": len(sources),
        "claims": len(claims),
        "study_memories": len(project_memories),
        "last_cycle_id": str(cycles[-1].get("cycle_id", "")) if cycles else "",
        "cycles": len(cycles),
    }


def _phase15a_retrieval_impact_audit(self, memory_store=None, project=None, queue_token=None, source_id=None, claim_id=None, memory_id=None, query: str = "") -> dict[str, object]:
    if memory_store is None:
        return {"event_type": "study_retrieval_impact_audit", "available": False, "risk_preview": {"risk_level": "low", "memories_affected": 0}}
    rows = self.study_memory_workspace(
        memory_store=memory_store,
        memory_id=memory_id,
        claim_id=claim_id,
        queue_token=queue_token,
        source_id=source_id,
        limit=0,
    )
    if project:
        rows = [row for row in rows if isinstance(row, dict) and (row.get("project_name") == project or f"study:project:{project}" in row.get("semantic_tags", []))]
    items = {item.memory_id: item for item in memory_store.all_items()}
    query_terms = set(tokenize(normalize_text(query).lower())) if query else set()
    top: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        item = items.get(str(row.get("memory_id", "")))
        content = normalize_text(item.content).lower() if item else ""
        overlap = len(query_terms & set(tokenize(content))) / max(len(query_terms), 1) if query_terms else 0.0
        top.append(
            {
                "memory_id": row.get("memory_id", ""),
                "status": row.get("status", ""),
                "project_name": row.get("project_name", ""),
                "source_id": row.get("source_id", ""),
                "gravity_score": row.get("gravity_score", 0.0),
                "confidence": row.get("confidence", 0.0),
                "query_overlap": round(overlap, 4),
                "conflict_ids": row.get("conflict_ids", []),
            }
        )
    top.sort(key=lambda row: (float(row.get("query_overlap", 0.0)), float(row.get("gravity_score", 0.0))), reverse=True)
    active = sum(1 for row in top if row.get("status") == "active")
    tombstoned = sum(1 for row in top if row.get("status") == "tombstoned")
    conflicts = sorted({conflict for row in top for conflict in row.get("conflict_ids", []) if conflict})
    return {
        "event_type": "study_retrieval_impact_audit",
        "available": True,
        "filters": {
            "project": project,
            "queue_token": queue_token,
            "source_id": source_id,
            "claim_id": claim_id,
            "memory_id": memory_id,
            "query": query,
        },
        "summary": {
            "memories": len(top),
            "active": active,
            "tombstoned": tombstoned,
            "conflicts": len(conflicts),
        },
        "risk_preview": {
            "risk_level": "high" if conflicts and active else "medium" if active else "low",
            "memories_affected": len(top),
            "active_memories_affected": active,
            "conflicts_affected": conflicts,
        },
        "top_impacted": top[:10],
    }


def _phase15a_export_snapshot(self, queue_token: str | None = None, dry_run: bool = True, cycle_id: str | None = None) -> dict[str, object]:
    result = _ORIGINAL_PHASE15A_EXPORT_SNAPSHOT(self, queue_token=queue_token, dry_run=True)
    snapshot = result["snapshot"]
    active_cycle_id = cycle_id or str((self._latest_queue(queue_token) if queue_token else {}).get("cycle_id", "")) or ""
    if active_cycle_id:
        snapshot["cycle_id"] = active_cycle_id
    snapshot["tombstones"] = _filter_study_rows(list(iter_jsonl(self.memory_tombstones_path)), queue_token=queue_token, limit=0)
    snapshot["cycles"] = [
        row for row in iter_jsonl(_phase15a_cycles_path(self))
        if (not active_cycle_id or str(row.get("cycle_id", "")) == active_cycle_id)
    ]
    result["index"]["cycle_id"] = active_cycle_id
    result["index"]["tombstones"] = len(snapshot["tombstones"])
    if not dry_run:
        path = Path(str(result["index"]["path"]))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_jsonl(self.snapshot_index_path, result["index"])
    result["dry_run"] = dry_run
    return result


def _phase15a_compare_snapshots(self, snapshot_id_a: str, snapshot_id_b: str) -> dict[str, object]:
    result = _ORIGINAL_PHASE15A_COMPARE_SNAPSHOTS(self, snapshot_id_a, snapshot_id_b)
    rows = {str(row.get("snapshot_id", "")): row for row in iter_jsonl(self.snapshot_index_path)}
    row_a = rows.get(snapshot_id_a, {})
    row_b = rows.get(snapshot_id_b, {})
    if not row_a or not row_b:
        return result
    snap_a = read_json(Path(str(row_a.get("path", ""))), default={})
    snap_b = read_json(Path(str(row_b.get("path", ""))), default={})
    decisions_a = {str(item.get("review_id", "")): str(item.get("decision", "")) for item in snap_a.get("decisions", []) if isinstance(item, dict)}
    decisions_b = {str(item.get("review_id", "")): str(item.get("decision", "")) for item in snap_b.get("decisions", []) if isinstance(item, dict)}
    tombstones_a = {str(item.get("memory_id", "")) for item in snap_a.get("tombstones", []) if isinstance(item, dict) and item.get("action") == "tombstone"}
    tombstones_b = {str(item.get("memory_id", "")) for item in snap_b.get("tombstones", []) if isinstance(item, dict) and item.get("action") == "tombstone"}
    restored_a = {str(item.get("memory_id", "")) for item in snap_a.get("tombstones", []) if isinstance(item, dict) and item.get("action") == "restore"}
    restored_b = {str(item.get("memory_id", "")) for item in snap_b.get("tombstones", []) if isinstance(item, dict) and item.get("action") == "restore"}
    diff = result.setdefault("diff", {})
    diff["decisions_changed"] = sorted(
        review_id for review_id, decision in decisions_b.items()
        if decisions_a.get(review_id) and decisions_a.get(review_id) != decision
    )
    diff["tombstoned_added"] = sorted(tombstones_b - tombstones_a)
    diff["restored_added"] = sorted(restored_b - restored_a)
    diff["cycle_id_a"] = snap_a.get("cycle_id", "")
    diff["cycle_id_b"] = snap_b.get("cycle_id", "")
    result["auditability"] = {
        "has_cycle_context": bool(snap_a.get("cycle_id") or snap_b.get("cycle_id")),
        "has_tombstone_context": bool(tombstones_a or tombstones_b or restored_a or restored_b),
    }
    return result


def _phase15a_compare_cycles(self, cycle_id_a: str, cycle_id_b: str) -> dict[str, object]:
    rows = list(iter_jsonl(_phase15a_cycles_path(self)))
    a = [row for row in rows if str(row.get("cycle_id", "")) == cycle_id_a]
    b = [row for row in rows if str(row.get("cycle_id", "")) == cycle_id_b]
    projects_a = {project for row in a for project in _row_projects(row)}
    projects_b = {project for row in b for project in _row_projects(row)}
    events_a = {str(row.get("cycle_event", "")) for row in a}
    events_b = {str(row.get("cycle_event", "")) for row in b}
    return {
        "found": bool(a and b),
        "cycle_id_a": cycle_id_a,
        "cycle_id_b": cycle_id_b,
        "diff": {
            "projects_added": sorted(projects_b - projects_a),
            "projects_removed": sorted(projects_a - projects_b),
            "events_added": sorted(events_b - events_a),
            "events_removed": sorted(events_a - events_b),
            "event_count_delta": len(b) - len(a),
        },
    }


def _phase15a_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    rows = [row for row in iter_jsonl(_phase15a_cycles_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    projects = sorted({project for row in rows for project in _row_projects(row)})
    budgets = _phase15a_load_project_budgets(self)
    lines = [
        "# MYTHOS Study Cycle Report",
        "",
        f"- Cycle id: `{cycle_id}`",
        f"- Events: {len(rows)}",
        f"- Budget version: `{budgets.get('version', 'fallback-phase15a')}`",
        f"- Projects: {', '.join(projects) if projects else 'n/a'}",
        "",
        "## Executive Summary",
        f"- Intake/review/ingestion/tombstone events tracked: {len(rows)}",
        f"- Risk posture: {'medium' if rows else 'low'}",
        "",
        "## Projects",
    ]
    for project in projects:
        budget = _phase15a_budget_summary_row(_phase15a_project_budget(budgets, project))
        lines.append(f"- `{project}` max_claims={budget.get('max_claims_per_cycle', 'n/a')} max_ingestions={budget.get('max_ingestions_per_cycle', 'n/a')} licenses={budget.get('allowed_license_status', [])}")
    lines.extend(["", "## Cycle Events"])
    for row in rows[-20:]:
        lines.append(f"- `{row.get('cycle_event', '')}` run=`{row.get('run_id', '')}` queue=`{row.get('queue_token', '')}`")
    report = "\n".join(lines).strip() + "\n"
    run_id = f"study_cycle_report_{int(time.time() * 1000)}"
    path = self.reports_dir / f"{run_id}.md"
    index = {
        "event_type": "study_cycle_report",
        "report_id": run_id,
        "cycle_id": cycle_id,
        "timestamp": time.time(),
        "path": str(path),
        "projects": projects,
        "events": len(rows),
    }
    if not dry_run:
        path.write_text(report, encoding="utf-8")
        _append_jsonl(self.report_index_path, index)
    return {"dry_run": dry_run, "cycle_id": cycle_id, "report": report, "index": index}


def _phase15a_study_memory_workspace(self, memory_store, memory_id=None, claim_id=None, queue_token=None, source_id=None, status=None, limit: int = 20):
    rows = _ORIGINAL_PHASE15A_STUDY_MEMORY_WORKSPACE(
        self,
        memory_store=memory_store,
        memory_id=memory_id,
        claim_id=claim_id,
        queue_token=queue_token,
        source_id=source_id,
        status=status,
        limit=limit,
    )
    for row in rows:
        if not isinstance(row, dict):
            continue
        tags = row.get("semantic_tags", []) if isinstance(row.get("semantic_tags", []), list) else []
        row["cycle_ids"] = [str(tag).split("study:cycle:", 1)[1] for tag in tags if str(tag).startswith("study:cycle:")]
        row["governance_state"] = {
            "active": row.get("status") == "active",
            "tombstoned": row.get("status") == "tombstoned",
            "restored": "study:restored" in tags,
            "claim_conflict": "study:source_conflict" in tags,
            "unknown_license": "study:license:unknown" in tags,
            "source_watch": bool(row.get("conflict_ids") or row.get("global_conflict_ids")),
        }
    return rows


StudyEngine.project_budgets = _phase15a_load_project_budgets
StudyEngine.intake = _phase15a_intake
StudyEngine.decide_review_queue = _phase15a_decide_review_queue
StudyEngine.ingest_approved_claims = _phase15a_ingest_approved_claims
StudyEngine.tombstone_study_memory = _phase15a_tombstone_study_memory
StudyEngine.inspect = _phase15a_inspect
StudyEngine.retrieval_impact_audit = _phase15a_retrieval_impact_audit
StudyEngine.export_snapshot = _phase15a_export_snapshot
StudyEngine.compare_snapshots = _phase15a_compare_snapshots
StudyEngine.compare_cycles = _phase15a_compare_cycles
StudyEngine.export_cycle_report = _phase15a_export_cycle_report
StudyEngine.study_memory_workspace = _phase15a_study_memory_workspace


# --- PHASE 15B extensions -------------------------------------------------
_ORIGINAL_PHASE15B_INTAKE = StudyEngine.intake
_ORIGINAL_PHASE15B_DECIDE_REVIEW_QUEUE = StudyEngine.decide_review_queue
_ORIGINAL_PHASE15B_INGEST_APPROVED_CLAIMS = StudyEngine.ingest_approved_claims
_ORIGINAL_PHASE15B_TOMBSTONE_STUDY_MEMORY = StudyEngine.tombstone_study_memory
_ORIGINAL_PHASE15B_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE15B_EXPORT_SNAPSHOT = StudyEngine.export_snapshot
_ORIGINAL_PHASE15B_COMPARE_CYCLES = StudyEngine.compare_cycles
_ORIGINAL_PHASE15B_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE15B_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE15B_LOAD_PROJECT_BUDGETS = _phase15a_load_project_budgets

_PHASE15B_ACTIVE_CYCLE_ID = ""


def _phase15b_overrides_path(self) -> Path:
    path = self.runtime / "study_budget_overrides.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase15b_query_history_path(self) -> Path:
    path = self.runtime / "study_retrieval_queries.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase15b_before_after_path(self) -> Path:
    path = self.runtime / "study_retrieval_before_after.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase15b_active_overrides(self, cycle_id: str) -> list[dict[str, object]]:
    now = time.time()
    rows = []
    for row in iter_jsonl(_phase15b_overrides_path(self)):
        if str(row.get("status", "active")) != "active":
            continue
        row_cycle = str(row.get("cycle_id", ""))
        if row_cycle and (not cycle_id or row_cycle != cycle_id):
            continue
        expires_at = float(row.get("expires_at", 0.0) or 0.0)
        if expires_at and expires_at < now:
            continue
        rows.append(row)
    return rows


def _phase15b_load_project_budgets(self) -> dict[str, object]:
    budgets = _ORIGINAL_PHASE15B_LOAD_PROJECT_BUDGETS(self)
    cycle_id = _PHASE15B_ACTIVE_CYCLE_ID
    active = _phase15b_active_overrides(self, cycle_id)
    if not active:
        return budgets
    projects = budgets.setdefault("projects", {})
    if not isinstance(projects, dict):
        projects = {}
        budgets["projects"] = projects
    applied: list[dict[str, object]] = []
    for row in active:
        project_name = str(row.get("project_name", ""))
        overrides = row.get("overrides", {}) if isinstance(row.get("overrides", {}), dict) else {}
        if not project_name or not overrides:
            continue
        base = projects.get(project_name, {})
        if not isinstance(base, dict):
            base = {}
        projects[project_name] = _deep_merge(dict(base), dict(overrides))
        applied.append(
            {
                "override_id": row.get("override_id", ""),
                "project_name": project_name,
                "cycle_id": row.get("cycle_id", ""),
                "overrides": overrides,
                "reason": row.get("reason", ""),
                "requester": row.get("requester", ""),
            }
        )
    budgets["_active_overrides"] = applied
    return budgets


_phase15a_load_project_budgets = _phase15b_load_project_budgets


def _phase15b_with_cycle(self, cycle_id: str | None, func):
    global _PHASE15B_ACTIVE_CYCLE_ID
    previous = _PHASE15B_ACTIVE_CYCLE_ID
    _PHASE15B_ACTIVE_CYCLE_ID = cycle_id or ""
    try:
        return func()
    finally:
        _PHASE15B_ACTIVE_CYCLE_ID = previous


def _phase15b_latest_cycle_state(self, cycle_id: str) -> str:
    state = ""
    for row in iter_jsonl(_phase15a_cycles_path(self)):
        if str(row.get("cycle_id", "")) != cycle_id:
            continue
        if str(row.get("cycle_event", "")) == "state_transition":
            state = str(row.get("state_to", ""))
    if state:
        return state
    return "open" if any(str(row.get("cycle_id", "")) == cycle_id for row in iter_jsonl(_phase15a_cycles_path(self))) else "unknown"


def _phase15b_cycle_transition(
    self,
    cycle_id: str,
    target_state: str,
    reason: str = "",
    reviewer: str = "",
    dry_run: bool = True,
) -> dict[str, object]:
    allowed = {
        "unknown": {"open"},
        "open": {"reviewed", "closed", "archived"},
        "reviewed": {"open", "closed", "archived"},
        "closed": {"open", "archived"},
        "archived": {"open"},
    }
    current = _phase15b_latest_cycle_state(self, cycle_id)
    valid = target_state in allowed.get(current, set())
    run_id = f"study_cycle_state_{int(time.time() * 1000)}"
    row = {
        "event_type": "study_cycle",
        "cycle_id": cycle_id,
        "cycle_event": "state_transition",
        "run_id": run_id,
        "timestamp": time.time(),
        "state_from": current,
        "state_to": target_state,
        "reason": reason or f"cycle_{target_state}",
        "reviewer": reviewer,
        "valid_transition": valid,
        "reversible": target_state in {"reviewed", "closed", "archived"},
        "projects": _phase15b_cycle_summary(self, cycle_id).get("projects", []),
    }
    if not dry_run and valid:
        _append_jsonl(_phase15a_cycles_path(self), row)
    return {
        "run_id": run_id,
        "dry_run": dry_run,
        "cycle_id": cycle_id,
        "state_from": current,
        "state_to": target_state,
        "valid_transition": valid,
        "applied": bool(not dry_run and valid),
        "event": row,
        "summary": _phase15b_cycle_summary(self, cycle_id),
    }


def _phase15b_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    rows = [row for row in iter_jsonl(_phase15a_cycles_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    events: dict[str, int] = {}
    projects: set[str] = set()
    counters = {
        "intake": 0,
        "review_decisions": 0,
        "ingestions": 0,
        "tombstones": 0,
        "restores": 0,
        "snapshots": 0,
        "reports": 0,
        "warnings": 0,
        "retrieval_audits": 0,
        "state_transitions": 0,
        "budget_overrides": 0,
    }
    budget_usage: dict[str, dict[str, int]] = {}
    for row in rows:
        event = str(row.get("cycle_event", ""))
        events[event] = events.get(event, 0) + 1
        projects.update(_row_projects(row))
        summary = row.get("summary", {}) if isinstance(row.get("summary", {}), dict) else {}
        if event == "intake":
            counters["intake"] += 1
            counters["warnings"] += len(summary.get("license_warnings", [])) if isinstance(summary.get("license_warnings", []), list) else 0
            budget_summary = summary.get("budget_summary", {}) if isinstance(summary.get("budget_summary", {}), dict) else {}
            for project, data in (budget_summary.get("projects", {}) if isinstance(budget_summary.get("projects", {}), dict) else {}).items():
                usage = data.get("usage", {}) if isinstance(data, dict) and isinstance(data.get("usage", {}), dict) else {}
                row_usage = budget_usage.setdefault(str(project), {"sources": 0, "claims": 0, "ingestions": 0, "tombstones": 0, "restores": 0})
                row_usage["sources"] += int(usage.get("sources", 0) or 0)
                row_usage["claims"] += int(usage.get("claims", 0) or 0)
        elif event == "review_decision":
            counters["review_decisions"] += len(summary.get("decisions", [])) if isinstance(summary.get("decisions", []), list) else 0
        elif event == "ingestion":
            counters["ingestions"] += int(summary.get("ingested", 0) or 0)
            for project, count in (summary.get("project_usage", {}) if isinstance(summary.get("project_usage", {}), dict) else {}).items():
                row_usage = budget_usage.setdefault(str(project), {"sources": 0, "claims": 0, "ingestions": 0, "tombstones": 0, "restores": 0})
                row_usage["ingestions"] += int(count or 0)
        elif event in {"tombstone", "restore"}:
            records = summary.get("records", []) if isinstance(summary.get("records", []), list) else []
            counters["tombstones" if event == "tombstone" else "restores"] += len(records)
            for record in records:
                if not isinstance(record, dict):
                    continue
                project = str(record.get("project_name", "default") or "default")
                row_usage = budget_usage.setdefault(project, {"sources": 0, "claims": 0, "ingestions": 0, "tombstones": 0, "restores": 0})
                row_usage["tombstones" if event == "tombstone" else "restores"] += 1
        elif event == "snapshot":
            counters["snapshots"] += 1
        elif event == "report":
            counters["reports"] += 1
        elif event == "retrieval_audit":
            counters["retrieval_audits"] += 1
        elif event == "state_transition":
            counters["state_transitions"] += 1
        elif event == "budget_override":
            counters["budget_overrides"] += 1
    overrides = [row for row in iter_jsonl(_phase15b_overrides_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    queries = [row for row in iter_jsonl(_phase15b_query_history_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    before_after = [row for row in iter_jsonl(_phase15b_before_after_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    return {
        "cycle_id": cycle_id,
        "state": _phase15b_latest_cycle_state(self, cycle_id),
        "events": events,
        "counters": counters,
        "projects": sorted(projects),
        "budget_usage": budget_usage,
        "overrides": overrides,
        "query_history": queries,
        "before_after_audits": before_after,
        "risk": _phase15b_cycle_risk(counters, overrides),
        "rows": rows,
    }


def _phase15b_cycle_risk(counters: dict[str, int], overrides: list[dict[str, object]]) -> dict[str, object]:
    score = counters.get("tombstones", 0) + counters.get("warnings", 0) + len(overrides)
    return {
        "risk_level": "high" if score >= 3 else "medium" if score else "low",
        "risk_score": score,
    }


def _phase15b_apply_budget_override(
    self,
    cycle_id: str,
    project_name: str,
    overrides: dict[str, object],
    reason: str = "",
    requester: str = "",
    ttl_hours: float | None = None,
    dry_run: bool = True,
) -> dict[str, object]:
    run_id = f"study_budget_override_{int(time.time() * 1000)}"
    now = time.time()
    row = {
        "event_type": "study_budget_override",
        "override_id": "override_" + hashlib.sha1(f"{cycle_id}|{project_name}|{now}".encode("utf-8")).hexdigest()[:10],
        "run_id": run_id,
        "timestamp": now,
        "cycle_id": cycle_id,
        "project_name": project_name,
        "overrides": overrides,
        "reason": reason or "temporary_budget_override",
        "requester": requester or "cli",
        "scope": "cycle",
        "expires_at": now + (ttl_hours * 3600) if ttl_hours else 0.0,
        "status": "active",
        "dry_run": dry_run,
    }
    if not dry_run:
        _append_jsonl(_phase15b_overrides_path(self), row)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "budget_override",
                "run_id": run_id,
                "timestamp": now,
                "projects": [project_name],
                "summary": row,
            },
        )
    return {"run_id": run_id, "dry_run": dry_run, "applied": not dry_run, "override": row}


def _phase15b_review_cycle(
    self,
    cycle_id: str,
    approve_review_ids: list[str] | None = None,
    reject_review_ids: list[str] | None = None,
    approve_all: bool = False,
    reason: str = "",
    dry_run: bool = True,
) -> dict[str, object]:
    queues = [
        row for row in iter_jsonl(self.review_queue_path)
        if str(row.get("cycle_id", "")) == cycle_id
    ]
    reviewed = []
    for queue in queues:
        token = str(queue.get("queue_token", ""))
        if approve_review_ids or reject_review_ids or approve_all:
            reviewed.append(
                self.decide_review_queue(
                    queue_token=token,
                    approve_review_ids=approve_review_ids or [],
                    reject_review_ids=reject_review_ids or [],
                    approve_all=approve_all,
                    reason=reason or "cycle_review",
                    dry_run=dry_run,
                    cycle_id=cycle_id,
                )
            )
        else:
            decisions = _decisions_for_queue(list(iter_jsonl(self.review_decisions_path)), token)
            reviewed.append(_queue_with_decisions(queue, decisions))
    pending = sum(int(row.get("queue", row).get("pending", 0) if isinstance(row.get("queue", row), dict) else 0) for row in reviewed)
    return {
        "cycle_id": cycle_id,
        "dry_run": dry_run,
        "queues": reviewed,
        "pending": pending,
        "queue_count": len(queues),
        "risk": _phase15b_cycle_summary(self, cycle_id).get("risk", {}),
    }


def _phase15b_rank_rows(rows: list[dict[str, object]], items: dict[str, object], query: str) -> list[dict[str, object]]:
    terms = set(tokenize(normalize_text(query).lower())) if query else set()
    ranked = []
    for row in rows:
        if not isinstance(row, dict) or row.get("status") == "tombstoned":
            continue
        item = items.get(str(row.get("memory_id", "")))
        content = normalize_text(getattr(item, "content", "")).lower() if item else ""
        overlap = len(terms & set(tokenize(content))) / max(len(terms), 1) if terms else 0.0
        score = float(row.get("gravity_score", 0.0) or 0.0) + overlap
        ranked.append({"memory_id": row.get("memory_id", ""), "score": round(score, 4), "status": row.get("status", ""), "project_name": row.get("project_name", "")})
    ranked.sort(key=lambda row: float(row.get("score", 0.0)), reverse=True)
    return ranked[:10]


def _phase15b_retrieval_before_after_audit(
    self,
    memory_store,
    action: str = "tombstone",
    project: str | None = None,
    queue_token: str | None = None,
    source_id: str | None = None,
    claim_id: str | None = None,
    memory_id: str | None = None,
    query: str = "",
    cycle_id: str | None = None,
    record_query: bool = False,
    dry_run: bool = True,
) -> dict[str, object]:
    rows = self.study_memory_workspace(
        memory_store=memory_store,
        memory_id=memory_id,
        claim_id=claim_id,
        queue_token=queue_token,
        source_id=source_id,
        limit=0,
    )
    if project:
        rows = [row for row in rows if isinstance(row, dict) and (row.get("project_name") == project or f"study:project:{project}" in row.get("semantic_tags", []))]
    items = {item.memory_id: item for item in memory_store.all_items()}
    before = _phase15b_rank_rows(rows, items, query)
    after_rows = [dict(row) for row in rows]
    for row in after_rows:
        if action == "restore":
            row["status"] = "active"
        elif action == "tombstone":
            row["status"] = "tombstoned"
    after = _phase15b_rank_rows(after_rows, items, query)
    before_ids = {str(row.get("memory_id", "")) for row in before}
    after_ids = {str(row.get("memory_id", "")) for row in after}
    run_id = f"study_retrieval_before_after_{int(time.time() * 1000)}"
    query_row = {
        "event_type": "study_retrieval_query",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": cycle_id or "",
        "project_name": project or "",
        "query": query,
        "action": action,
        "filters": {
            "queue_token": queue_token,
            "source_id": source_id,
            "claim_id": claim_id,
            "memory_id": memory_id,
        },
    }
    if record_query and not dry_run:
        delta = {
            "removed_from_top": sorted(before_ids - after_ids),
            "added_to_top": sorted(after_ids - before_ids),
            "active_count_delta": len(after) - len(before),
        }
        _append_jsonl(_phase15b_query_history_path(self), query_row)
        _append_jsonl(
            _phase15b_before_after_path(self),
            {
                "event_type": "study_retrieval_before_after",
                "run_id": run_id,
                "timestamp": query_row["timestamp"],
                "cycle_id": cycle_id or "",
                "project_name": project or "",
                "query": query,
                "action": action,
                "before_top": before,
                "after_top": after,
                "delta": delta,
                "risk_level": "high" if before_ids and not after_ids and action == "tombstone" else "medium" if before_ids != after_ids else "low",
                "filters": query_row["filters"],
            },
        )
        if cycle_id:
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle_id,
                    "cycle_event": "retrieval_audit",
                    "run_id": run_id,
                    "timestamp": query_row["timestamp"],
                    "projects": [project] if project else [],
                    "summary": query_row,
                },
            )
    return {
        "run_id": run_id,
        "dry_run": dry_run,
        "cycle_id": cycle_id or "",
        "action": action,
        "query": query,
        "before": {"top": before, "active_count": len(before)},
        "after": {"top": after, "active_count": len(after)},
        "delta": {
            "removed_from_top": sorted(before_ids - after_ids),
            "added_to_top": sorted(after_ids - before_ids),
            "active_count_delta": len(after) - len(before),
        },
        "risk_preview": {
            "risk_level": "high" if before_ids and not after_ids and action == "tombstone" else "medium" if before_ids != after_ids else "low",
            "memories_affected": len(rows),
        },
        "query_record": query_row,
    }


def _phase15b_intake(self, *args, cycle_id: str | None = None, **kwargs):
    result = _phase15b_with_cycle(self, cycle_id, lambda: _ORIGINAL_PHASE15B_INTAKE(self, *args, cycle_id=cycle_id, **kwargs))
    active_cycle = str(result.get("cycle", {}).get("cycle_id", cycle_id or "")) if isinstance(result.get("cycle", {}), dict) else cycle_id or ""
    has_state_event = any(
        str(row.get("cycle_id", "")) == active_cycle and str(row.get("cycle_event", "")) == "state_transition"
        for row in iter_jsonl(_phase15a_cycles_path(self))
    )
    if active_cycle and not bool(result.get("dry_run", True)) and not has_state_event:
        _append_jsonl(
            _phase15a_cycles_path(self),
            {
                "event_type": "study_cycle",
                "cycle_id": active_cycle,
                "cycle_event": "state_transition",
                "run_id": f"study_cycle_open_{int(time.time() * 1000)}",
                "timestamp": time.time(),
                "state_from": "unknown",
                "state_to": "open",
                "reason": "cycle_created_by_intake",
                "projects": sorted(_row_projects(result)),
                "summary": {"source": "intake"},
            },
        )
    return result


def _phase15b_decide_review_queue(self, *args, cycle_id: str | None = None, **kwargs):
    return _phase15b_with_cycle(self, cycle_id, lambda: _ORIGINAL_PHASE15B_DECIDE_REVIEW_QUEUE(self, *args, cycle_id=cycle_id, **kwargs))


def _phase15b_ingest_approved_claims(self, *args, cycle_id: str | None = None, **kwargs):
    return _phase15b_with_cycle(self, cycle_id, lambda: _ORIGINAL_PHASE15B_INGEST_APPROVED_CLAIMS(self, *args, cycle_id=cycle_id, **kwargs))


def _phase15b_tombstone_study_memory(self, *args, cycle_id: str | None = None, **kwargs):
    return _phase15b_with_cycle(self, cycle_id, lambda: _ORIGINAL_PHASE15B_TOMBSTONE_STUDY_MEMORY(self, *args, cycle_id=cycle_id, **kwargs))


def _phase15b_inspect(self, *args, include_overrides=False, include_query_history=False, include_cycle_summary=False, include_before_after=False, cycle_id=None, **kwargs):
    payload = _ORIGINAL_PHASE15B_INSPECT(self, *args, cycle_id=cycle_id, **kwargs)
    if include_overrides:
        rows = list(iter_jsonl(_phase15b_overrides_path(self)))
        payload["budget_overrides"] = [row for row in rows if not cycle_id or str(row.get("cycle_id", "")) == cycle_id]
    if include_query_history:
        rows = list(iter_jsonl(_phase15b_query_history_path(self)))
        payload["query_history"] = [row for row in rows if not cycle_id or str(row.get("cycle_id", "")) == cycle_id]
    if include_before_after:
        rows = list(iter_jsonl(_phase15b_before_after_path(self)))
        payload["before_after_audits"] = [row for row in rows if not cycle_id or str(row.get("cycle_id", "")) == cycle_id]
    if include_cycle_summary and cycle_id:
        payload["cycle_summary"] = _phase15b_cycle_summary(self, cycle_id, memory_store=kwargs.get("memory_store"))
    return payload


def _phase15b_export_snapshot(self, *args, cycle_id: str | None = None, dry_run: bool = True, **kwargs):
    result = _ORIGINAL_PHASE15B_EXPORT_SNAPSHOT(self, *args, cycle_id=cycle_id, dry_run=dry_run, **kwargs)
    active_cycle = str(result.get("snapshot", {}).get("cycle_id", cycle_id or "")) if isinstance(result.get("snapshot", {}), dict) else cycle_id or ""
    if active_cycle and not dry_run:
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": active_cycle,
                "cycle_event": "snapshot",
                "run_id": str(result.get("index", {}).get("snapshot_id", "")) if isinstance(result.get("index", {}), dict) else "",
                "timestamp": time.time(),
                "projects": sorted(_row_projects(result.get("snapshot", {}))) if isinstance(result.get("snapshot", {}), dict) else [],
                "summary": result.get("index", {}),
            },
        )
    return result


def _phase15b_compare_cycles(self, cycle_id_a: str, cycle_id_b: str) -> dict[str, object]:
    summary_a = _phase15b_cycle_summary(self, cycle_id_a)
    summary_b = _phase15b_cycle_summary(self, cycle_id_b)
    base = _ORIGINAL_PHASE15B_COMPARE_CYCLES(self, cycle_id_a, cycle_id_b)
    budget_a = summary_a.get("budget_usage", {}) if isinstance(summary_a.get("budget_usage", {}), dict) else {}
    budget_b = summary_b.get("budget_usage", {}) if isinstance(summary_b.get("budget_usage", {}), dict) else {}
    counters_a = summary_a.get("counters", {}) if isinstance(summary_a.get("counters", {}), dict) else {}
    counters_b = summary_b.get("counters", {}) if isinstance(summary_b.get("counters", {}), dict) else {}
    base["cycle_a"] = {key: summary_a.get(key) for key in ["cycle_id", "state", "counters", "budget_usage", "risk"]}
    base["cycle_b"] = {key: summary_b.get(key) for key in ["cycle_id", "state", "counters", "budget_usage", "risk"]}
    base["diff"]["budget_usage_delta"] = _phase15b_budget_delta(budget_a, budget_b)
    base["diff"]["counter_delta"] = {key: int(counters_b.get(key, 0) or 0) - int(counters_a.get(key, 0) or 0) for key in sorted(set(counters_a) | set(counters_b))}
    base["diff"]["risk_delta"] = int(summary_b.get("risk", {}).get("risk_score", 0) if isinstance(summary_b.get("risk", {}), dict) else 0) - int(summary_a.get("risk", {}).get("risk_score", 0) if isinstance(summary_a.get("risk", {}), dict) else 0)
    base["report"] = _phase15b_format_cycle_diff_report(base)
    return base


def _phase15b_budget_delta(left: dict[str, object], right: dict[str, object]) -> dict[str, object]:
    result: dict[str, object] = {}
    for project in sorted(set(left) | set(right)):
        lrow = left.get(project, {}) if isinstance(left.get(project, {}), dict) else {}
        rrow = right.get(project, {}) if isinstance(right.get(project, {}), dict) else {}
        result[project] = {key: int(rrow.get(key, 0) or 0) - int(lrow.get(key, 0) or 0) for key in sorted(set(lrow) | set(rrow))}
    return result


def _phase15b_format_cycle_diff_report(payload: dict[str, object]) -> str:
    diff = payload.get("diff", {}) if isinstance(payload.get("diff", {}), dict) else {}
    lines = [
        "# MYTHOS Study Cycle Diff",
        "",
        f"- Cycle A: `{payload.get('cycle_id_a', '')}` state={payload.get('cycle_a', {}).get('state', '') if isinstance(payload.get('cycle_a', {}), dict) else ''}",
        f"- Cycle B: `{payload.get('cycle_id_b', '')}` state={payload.get('cycle_b', {}).get('state', '') if isinstance(payload.get('cycle_b', {}), dict) else ''}",
        f"- Net risk delta: {diff.get('risk_delta', 0)}",
        "",
        "## Budget Usage Delta",
    ]
    budget_delta = diff.get("budget_usage_delta", {}) if isinstance(diff.get("budget_usage_delta", {}), dict) else {}
    if budget_delta:
        for project, row in budget_delta.items():
            lines.append(f"- `{project}` {row}")
    else:
        lines.append("- No budget usage changes.")
    lines.extend(["", "## Event Delta"])
    counter_delta = diff.get("counter_delta", {}) if isinstance(diff.get("counter_delta", {}), dict) else {}
    for key, value in counter_delta.items():
        if value:
            lines.append(f"- {key}: {value:+d}")
    if not counter_delta or not any(counter_delta.values()):
        lines.append("- No event count changes.")
    lines.extend(["", "## Structural Changes"])
    lines.append(f"- Projects added: {', '.join(diff.get('projects_added', [])) if isinstance(diff.get('projects_added', []), list) and diff.get('projects_added') else 'none'}")
    lines.append(f"- Projects removed: {', '.join(diff.get('projects_removed', [])) if isinstance(diff.get('projects_removed', []), list) and diff.get('projects_removed') else 'none'}")
    lines.append(f"- Events added: {', '.join(diff.get('events_added', [])) if isinstance(diff.get('events_added', []), list) and diff.get('events_added') else 'none'}")
    lines.extend(["", "## Memory And Review Changes"])
    lines.append(f"- Ingestions delta: {counter_delta.get('ingestions', 0):+d}")
    lines.append(f"- Tombstones delta: {counter_delta.get('tombstones', 0):+d}")
    lines.append(f"- Restores delta: {counter_delta.get('restores', 0):+d}")
    lines.append(f"- Review decisions delta: {counter_delta.get('review_decisions', 0):+d}")
    lines.append(f"- Warning delta: {counter_delta.get('warnings', 0):+d}")
    return "\n".join(lines).strip() + "\n"


def _phase15b_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE15B_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    summary = _phase15b_cycle_summary(self, cycle_id)
    extra = [
        "",
        "## Cycle State",
        f"- State: `{summary.get('state', 'unknown')}`",
        f"- Risk: `{summary.get('risk', {}).get('risk_level', 'low') if isinstance(summary.get('risk', {}), dict) else 'low'}`",
        "",
        "## Accumulated Counters",
    ]
    for key, value in (summary.get("counters", {}) if isinstance(summary.get("counters", {}), dict) else {}).items():
        extra.append(f"- {key}: {value}")
    extra.extend(["", "## Budget Overrides"])
    overrides = summary.get("overrides", []) if isinstance(summary.get("overrides", []), list) else []
    if overrides:
        for row in overrides:
            extra.append(f"- `{row.get('project_name', '')}` {row.get('overrides', {})} reason={row.get('reason', '')}")
    else:
        extra.append("- none")
    extra.extend(["", "## Retrieval Before/After Audits"])
    audits = summary.get("before_after_audits", []) if isinstance(summary.get("before_after_audits", []), list) else []
    if audits:
        for row in audits[:5]:
            delta = row.get("delta", {}) if isinstance(row.get("delta", {}), dict) else {}
            extra.append(
                f"- `{row.get('action', '')}` query=\"{row.get('query', '')}\" "
                f"risk={row.get('risk_level', '')} active_delta={delta.get('active_count_delta', 0)}"
            )
    else:
        extra.append("- none")
    base["report"] = base["report"].rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["cycle_state"] = summary.get("state", "unknown")
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": summary.get("projects", []),
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    base["summary"] = summary
    return base


def _phase15b_retrieval_impact_audit(self, memory_store=None, project=None, queue_token=None, source_id=None, claim_id=None, memory_id=None, query: str = "", cycle_id: str | None = None, before_after: bool = False, action: str = "tombstone", record_query: bool = False, dry_run: bool = True):
    if before_after and memory_store is not None:
        return _phase15b_retrieval_before_after_audit(
            self,
            memory_store=memory_store,
            action=action,
            project=project,
            queue_token=queue_token,
            source_id=source_id,
            claim_id=claim_id,
            memory_id=memory_id,
            query=query,
            cycle_id=cycle_id,
            record_query=record_query,
            dry_run=dry_run,
        )
    return _ORIGINAL_PHASE15B_RETRIEVAL_IMPACT(
        self,
        memory_store=memory_store,
        project=project,
        queue_token=queue_token,
        source_id=source_id,
        claim_id=claim_id,
        memory_id=memory_id,
        query=query,
    )


StudyEngine.intake = _phase15b_intake
StudyEngine.project_budgets = _phase15b_load_project_budgets
StudyEngine.decide_review_queue = _phase15b_decide_review_queue
StudyEngine.ingest_approved_claims = _phase15b_ingest_approved_claims
StudyEngine.tombstone_study_memory = _phase15b_tombstone_study_memory
StudyEngine.inspect = _phase15b_inspect
StudyEngine.cycle_transition = _phase15b_cycle_transition
StudyEngine.cycle_summary = _phase15b_cycle_summary
StudyEngine.apply_budget_override = _phase15b_apply_budget_override
StudyEngine.review_cycle = _phase15b_review_cycle
StudyEngine.retrieval_before_after_audit = _phase15b_retrieval_before_after_audit
StudyEngine.retrieval_impact_audit = _phase15b_retrieval_impact_audit
StudyEngine.export_snapshot = _phase15b_export_snapshot
StudyEngine.compare_cycles = _phase15b_compare_cycles
StudyEngine.export_cycle_report = _phase15b_export_cycle_report


# --- PHASE 16A extensions -------------------------------------------------

_ORIGINAL_PHASE16A_PROJECT_BUDGETS = StudyEngine.project_budgets
_ORIGINAL_PHASE16A_CYCLE_TRANSITION = StudyEngine.cycle_transition
_ORIGINAL_PHASE16A_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE16A_APPLY_BUDGET_OVERRIDE = StudyEngine.apply_budget_override
_ORIGINAL_PHASE16A_RETRIEVAL_BEFORE_AFTER = StudyEngine.retrieval_before_after_audit
_ORIGINAL_PHASE16A_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE16A_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE16A_COMPARE_CYCLES = StudyEngine.compare_cycles
_ORIGINAL_PHASE16A_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE16A_STUDY_MEMORY_WORKSPACE = StudyEngine.study_memory_workspace


def _phase16a_project_query_history_path(self) -> Path:
    path = self.runtime / "study_project_query_history.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase16a_guardrail_path(self) -> Path:
    path = self.runtime / "study_cycle_guardrails.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase16a_guardrail_policy(self) -> dict[str, object]:
    governance = self.policy().get("cycle_governance", {})
    if not isinstance(governance, dict):
        governance = {}
    guardrails = governance.get("guardrails", {})
    if not isinstance(guardrails, dict):
        guardrails = {}
    return {
        "block_close_pending_reviews": bool(guardrails.get("block_close_pending_reviews", True)),
        "block_close_high_risk": bool(guardrails.get("block_close_high_risk", True)),
        "active_conflict_threshold": int(guardrails.get("active_conflict_threshold", 1) or 1),
        "allow_bypass": bool(guardrails.get("allow_bypass", True)),
        "require_reason_for_close": bool(governance.get("require_reason_for_close", True)),
    }


def _phase16a_cleanup_targets(self, cycle_id: str | None = None, project_name: str | None = None) -> set[str]:
    targets: set[str] = set()
    for row in iter_jsonl(_phase15b_overrides_path(self)):
        if str(row.get("status", "")) != "cleaned":
            continue
        if cycle_id and str(row.get("cycle_id", "")) != cycle_id:
            continue
        if project_name and str(row.get("project_name", "")) != project_name:
            continue
        target = str(row.get("cleaned_override_id", row.get("override_id", "")))
        if target:
            targets.add(target)
    return targets


def _phase16a_override_lifecycle(self, cycle_id: str | None = None, project_name: str | None = None) -> list[dict[str, object]]:
    now = time.time()
    cleaned_targets = _phase16a_cleanup_targets(self, cycle_id=cycle_id, project_name=project_name)
    rows: list[dict[str, object]] = []
    for row in iter_jsonl(_phase15b_overrides_path(self)):
        if cycle_id and str(row.get("cycle_id", "")) != cycle_id:
            continue
        if project_name and str(row.get("project_name", "")) != project_name:
            continue
        item = dict(row)
        override_id = str(item.get("override_id", ""))
        status = str(item.get("status", "active") or "active")
        expires_at = float(item.get("expires_at", 0.0) or 0.0)
        if status == "cleaned":
            lifecycle = "cleaned"
        elif override_id in cleaned_targets:
            lifecycle = "cleaned"
        elif expires_at and expires_at < now:
            lifecycle = "expired"
        else:
            lifecycle = "active"
        item["lifecycle_status"] = lifecycle
        item["expired"] = lifecycle == "expired"
        item["active"] = lifecycle == "active"
        rows.append(item)
    return rows


def _phase16a_active_overrides(self, cycle_id: str | None) -> list[dict[str, object]]:
    return [
        row for row in _phase16a_override_lifecycle(self, cycle_id=cycle_id)
        if row.get("lifecycle_status") == "active"
    ]


def _phase16a_load_project_budgets(self) -> dict[str, object]:
    payload = read_json(_phase15a_budget_path(self), default={})
    if not isinstance(payload, dict):
        payload = {}
    budgets = _deep_merge(json.loads(json.dumps(DEFAULT_PROJECT_BUDGETS)), payload)
    cycle_id = str(_PHASE15B_ACTIVE_CYCLE_ID or "")
    overrides = _phase16a_active_overrides(self, cycle_id=cycle_id or None)
    projects = budgets.setdefault("projects", {})
    if not isinstance(projects, dict):
        projects = {}
        budgets["projects"] = projects
    for row in overrides:
        project = str(row.get("project_name", ""))
        override_values = row.get("overrides", {})
        if not project or not isinstance(override_values, dict):
            continue
        current = projects.get(project, {}) if isinstance(projects.get(project, {}), dict) else {}
        projects[project] = _deep_merge(dict(current), override_values)
    if overrides:
        budgets["version"] = f"{budgets.get('version', 'fallback-phase15a')}_active_overrides"
        budgets["active_overrides"] = [
            {
                "override_id": row.get("override_id", ""),
                "cycle_id": row.get("cycle_id", ""),
                "project_name": row.get("project_name", ""),
                "expires_at": row.get("expires_at", 0.0),
            }
            for row in overrides
        ]
    return budgets


def _phase16a_pending_reviews(self, cycle_id: str) -> dict[str, object]:
    queues = [
        row for row in iter_jsonl(self.review_queue_path)
        if str(row.get("cycle_id", "")) == cycle_id
    ]
    decisions = list(iter_jsonl(self.review_decisions_path))
    queue_rows = [_queue_with_decisions(queue, _decisions_for_queue(decisions, str(queue.get("queue_token", "")))) for queue in queues]
    pending_items: list[dict[str, object]] = []
    for queue in queue_rows:
        for item in queue.get("items", []) if isinstance(queue.get("items", []), list) else []:
            if isinstance(item, dict) and str(item.get("status", "suggested")) not in {"approved", "rejected"}:
                pending_items.append(item)
    return {
        "queue_count": len(queue_rows),
        "pending_review_count": len(pending_items),
        "pending_review_ids": [str(item.get("review_id", "")) for item in pending_items if item.get("review_id")][:12],
    }


def _phase16a_active_conflicts(self, cycle_id: str) -> dict[str, object]:
    cycle_claim_ids = {
        str(row.get("claim_id", ""))
        for row in iter_jsonl(self.claims_path)
        if isinstance(row.get("provenance", {}), dict)
        and str(row.get("provenance", {}).get("cycle_id", "")) == cycle_id
    }
    conflicts: list[dict[str, object]] = []
    for row in iter_jsonl(self.conflicts_path):
        if not bool(row.get("active", True)):
            continue
        affected = {str(row.get("claim_id_a", "")), str(row.get("claim_id_b", ""))}
        affected.update(str(item) for item in row.get("affected_claim_ids", []) if item)
        if cycle_claim_ids and affected & cycle_claim_ids:
            conflicts.append(row)
    return {
        "active_conflict_count": len(conflicts),
        "active_conflict_ids": [str(row.get("conflict_id", "")) for row in conflicts if row.get("conflict_id")][:12],
        "severity_counts": {
            severity: sum(1 for row in conflicts if str(row.get("severity", "medium")) == severity)
            for severity in sorted({str(row.get("severity", "medium")) for row in conflicts} or {"medium"})
        },
    }


def _phase16a_evaluate_closure_guardrails(
    self,
    cycle_id: str,
    bypass_guardrails: bool = False,
    reason: str = "",
    memory_store=None,
) -> dict[str, object]:
    policy = _phase16a_guardrail_policy(self)
    summary = _ORIGINAL_PHASE16A_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    pending = _phase16a_pending_reviews(self, cycle_id)
    conflicts = _phase16a_active_conflicts(self, cycle_id)
    risk = summary.get("risk", {}) if isinstance(summary.get("risk", {}), dict) else {}
    risk_level = str(risk.get("risk_level", "low"))
    checks: list[dict[str, object]] = []

    checks.append(
        {
            "name": "pending_reviews",
            "passed": pending["pending_review_count"] == 0 or not policy["block_close_pending_reviews"],
            "value": pending["pending_review_count"],
            "blocking": bool(policy["block_close_pending_reviews"]),
        }
    )
    checks.append(
        {
            "name": "risk_level",
            "passed": risk_level != "high" or not policy["block_close_high_risk"],
            "value": risk_level,
            "blocking": bool(policy["block_close_high_risk"]),
        }
    )
    checks.append(
        {
            "name": "active_conflicts",
            "passed": int(conflicts["active_conflict_count"]) < int(policy["active_conflict_threshold"]),
            "value": conflicts["active_conflict_count"],
            "threshold": policy["active_conflict_threshold"],
            "blocking": True,
        }
    )
    checks.append(
        {
            "name": "close_reason",
            "passed": bool(reason) or not policy["require_reason_for_close"],
            "value": bool(reason),
            "blocking": bool(policy["require_reason_for_close"]),
        }
    )
    blocked = [check for check in checks if check.get("blocking") and not check.get("passed")]
    bypass_allowed = bool(policy["allow_bypass"]) and bool(bypass_guardrails)
    return {
        "cycle_id": cycle_id,
        "passed": not blocked or bypass_allowed,
        "blocked": bool(blocked) and not bypass_allowed,
        "bypassed": bool(blocked) and bypass_allowed,
        "checks": checks,
        "blocked_checks": [str(check.get("name", "")) for check in blocked],
        "policy": policy,
        "pending_reviews": pending,
        "active_conflicts": conflicts,
        "risk": risk,
    }


def _phase16a_cycle_transition(
    self,
    cycle_id: str,
    target_state: str,
    reason: str = "",
    reviewer: str = "",
    dry_run: bool = True,
    bypass_guardrails: bool = False,
    guardrail_reason: str = "",
):
    guardrails: dict[str, object] = {}
    if target_state == "closed":
        guardrails = _phase16a_evaluate_closure_guardrails(
            self,
            cycle_id,
            bypass_guardrails=bypass_guardrails,
            reason=reason or guardrail_reason,
        )
        if guardrails.get("blocked"):
            run_id = f"study_cycle_guardrail_block_{int(time.time() * 1000)}"
            row = {
                "event_type": "study_cycle_guardrail",
                "cycle_id": cycle_id,
                "run_id": run_id,
                "timestamp": time.time(),
                "target_state": target_state,
                "reason": reason,
                "reviewer": reviewer,
                "guardrails": guardrails,
                "dry_run": dry_run,
                "applied": False,
            }
            if not dry_run:
                _append_jsonl(_phase16a_guardrail_path(self), row)
                _phase15a_append_cycle_event(
                    self,
                    {
                        "event_type": "study_cycle",
                        "cycle_id": cycle_id,
                        "cycle_event": "guardrail_block",
                        "run_id": run_id,
                        "timestamp": row["timestamp"],
                        "projects": _ORIGINAL_PHASE16A_CYCLE_SUMMARY(self, cycle_id).get("projects", []),
                        "summary": row,
                    },
                )
            return {
                "run_id": run_id,
                "cycle_id": cycle_id,
                "state_from": _phase15b_latest_cycle_state(self, cycle_id),
                "state_to": target_state,
                "valid_transition": False,
                "blocked_by_guardrails": True,
                "guardrails": guardrails,
                "dry_run": dry_run,
                "applied": False,
                "summary": _ORIGINAL_PHASE16A_CYCLE_SUMMARY(self, cycle_id),
            }
    result = _ORIGINAL_PHASE16A_CYCLE_TRANSITION(
        self,
        cycle_id=cycle_id,
        target_state=target_state,
        reason=reason,
        reviewer=reviewer,
        dry_run=dry_run,
    )
    if target_state == "closed":
        result["guardrails"] = guardrails
        result["blocked_by_guardrails"] = False
        run_id = str(result.get("run_id", f"study_cycle_guardrail_{int(time.time() * 1000)}"))
        if not dry_run:
            row = {
                "event_type": "study_cycle_guardrail",
                "cycle_id": cycle_id,
                "run_id": run_id,
                "timestamp": time.time(),
                "target_state": target_state,
                "reason": reason,
                "reviewer": reviewer,
                "guardrails": guardrails,
                "bypass_reason": guardrail_reason if guardrails.get("bypassed") else "",
                "dry_run": dry_run,
                "applied": bool(result.get("applied", False)),
            }
            _append_jsonl(_phase16a_guardrail_path(self), row)
            if guardrails.get("bypassed"):
                _phase15a_append_cycle_event(
                    self,
                    {
                        "event_type": "study_cycle",
                        "cycle_id": cycle_id,
                        "cycle_event": "guardrail_bypass",
                        "run_id": run_id,
                        "timestamp": row["timestamp"],
                        "projects": result.get("projects", []),
                        "summary": row,
                    },
                )
    return result


def _phase16a_cleanup_budget_overrides(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    reason: str = "",
    requester: str = "",
    dry_run: bool = True,
) -> dict[str, object]:
    rows = _phase16a_override_lifecycle(self, cycle_id=cycle_id, project_name=project_name)
    targets = [
        row for row in rows
        if row.get("lifecycle_status") == "expired" and row.get("override_id")
    ]
    run_id = f"study_override_cleanup_{int(time.time() * 1000)}"
    now = time.time()
    cleanup_rows = []
    for row in targets:
        cleanup = {
            "event_type": "study_budget_override_cleanup",
            "run_id": run_id,
            "override_id": f"cleanup_{row.get('override_id', '')}",
            "cleaned_override_id": row.get("override_id", ""),
            "cycle_id": row.get("cycle_id", ""),
            "project_name": row.get("project_name", ""),
            "status": "cleaned",
            "timestamp": now,
            "reason": reason,
            "requester": requester,
            "original_expires_at": row.get("expires_at", 0.0),
        }
        cleanup_rows.append(cleanup)
        if not dry_run:
            _append_jsonl(_phase15b_overrides_path(self), cleanup)
    if cleanup_rows and not dry_run:
        for cycle in sorted({str(row.get("cycle_id", "")) for row in cleanup_rows if row.get("cycle_id")}):
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle,
                    "cycle_event": "override_cleanup",
                    "run_id": run_id,
                    "timestamp": now,
                    "projects": sorted({str(row.get("project_name", "")) for row in cleanup_rows if str(row.get("cycle_id", "")) == cycle and row.get("project_name")}),
                    "summary": {"cleaned": [row for row in cleanup_rows if str(row.get("cycle_id", "")) == cycle]},
                },
            )
    return {
        "run_id": run_id,
        "dry_run": dry_run,
        "planned": len(cleanup_rows),
        "applied": 0 if dry_run else len(cleanup_rows),
        "cleaned": cleanup_rows,
        "active": [row for row in rows if row.get("lifecycle_status") == "active"],
        "expired": targets,
    }


def _phase16a_apply_budget_override(self, *args, **kwargs):
    result = _ORIGINAL_PHASE16A_APPLY_BUDGET_OVERRIDE(self, *args, **kwargs)
    if isinstance(result.get("override", {}), dict):
        override = dict(result["override"])
        expires_at = float(override.get("expires_at", 0.0) or 0.0)
        override["lifecycle_status"] = "expired" if expires_at and expires_at < time.time() else "active"
        result["override"] = override
    return result


def _phase16a_retrieval_before_after_audit(
    self,
    memory_store,
    action: str = "tombstone",
    project: str | None = None,
    queue_token: str | None = None,
    source_id: str | None = None,
    claim_id: str | None = None,
    memory_id: str | None = None,
    query: str = "",
    cycle_id: str | None = None,
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
) -> dict[str, object]:
    rows = self.study_memory_workspace(
        memory_store=memory_store,
        memory_id=memory_id,
        claim_id=claim_id,
        queue_token=queue_token,
        source_id=source_id,
        limit=0,
    )
    if project:
        rows = [row for row in rows if isinstance(row, dict) and (row.get("project_name") == project or f"study:project:{project}" in row.get("semantic_tags", []))]
    items = {item.memory_id: item for item in memory_store.all_items()}
    before = _phase15b_rank_rows(rows, items, query)
    after_rows = [dict(row) for row in rows]
    for row in after_rows:
        row["status"] = "active" if action == "restore" else "tombstoned"
    after = _phase15b_rank_rows(after_rows, items, query)
    before_ids = {str(row.get("memory_id", "")) for row in before}
    after_ids = {str(row.get("memory_id", "")) for row in after}
    delta = {
        "removed_from_top": sorted(before_ids - after_ids),
        "added_to_top": sorted(after_ids - before_ids),
        "active_count_delta": len(after) - len(before),
    }
    risk_level = "high" if before_ids and not after_ids and action == "tombstone" else "medium" if before_ids != after_ids else "low"
    run_id = f"study_retrieval_before_after_{int(time.time() * 1000)}"
    now = time.time()
    query_row = {
        "event_type": "study_project_retrieval_query",
        "run_id": run_id,
        "timestamp": now,
        "cycle_id": cycle_id or "",
        "project_name": project or "",
        "query": query,
        "action": action,
        "action_type": "retrieval_before_after",
        "recorded_by": recorded_by,
        "filters": {
            "queue_token": queue_token,
            "source_id": source_id,
            "claim_id": claim_id,
            "memory_id": memory_id,
        },
        "risk_preview": {"risk_level": risk_level, "memories_affected": len(rows)},
    }
    audit_row = {
        "event_type": "study_retrieval_before_after",
        "run_id": run_id,
        "timestamp": now,
        "cycle_id": cycle_id or "",
        "project_name": project or "",
        "query": query,
        "action": action,
        "before_top": before,
        "after_top": after,
        "delta": delta,
        "risk_level": risk_level,
        "recorded_by": recorded_by,
        "filters": query_row["filters"],
    }
    if record_query and not dry_run:
        _append_jsonl(_phase15b_query_history_path(self), query_row)
        _append_jsonl(_phase16a_project_query_history_path(self), query_row)
        _append_jsonl(_phase15b_before_after_path(self), audit_row)
        if cycle_id:
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle_id,
                    "cycle_event": "retrieval_audit",
                    "run_id": run_id,
                    "timestamp": now,
                    "projects": [project] if project else [],
                    "summary": query_row,
                },
            )
    return {
        "run_id": run_id,
        "dry_run": dry_run,
        "cycle_id": cycle_id or "",
        "action": action,
        "query": query,
        "before": {"top": before, "active_count": len(before)},
        "after": {"top": after, "active_count": len(after)},
        "delta": delta,
        "risk_preview": {"risk_level": risk_level, "memories_affected": len(rows)},
        "query_record": query_row,
    }


def _phase16a_retrieval_impact_audit(
    self,
    memory_store=None,
    project=None,
    queue_token=None,
    source_id=None,
    claim_id=None,
    memory_id=None,
    query: str = "",
    cycle_id: str | None = None,
    before_after: bool = False,
    action: str = "tombstone",
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
):
    if before_after and memory_store is not None:
        return _phase16a_retrieval_before_after_audit(
            self,
            memory_store=memory_store,
            action=action,
            project=project,
            queue_token=queue_token,
            source_id=source_id,
            claim_id=claim_id,
            memory_id=memory_id,
            query=query,
            cycle_id=cycle_id,
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
        )
    return _ORIGINAL_PHASE16A_RETRIEVAL_IMPACT(
        self,
        memory_store=memory_store,
        project=project,
        queue_token=queue_token,
        source_id=source_id,
        claim_id=claim_id,
        memory_id=memory_id,
        query=query,
        cycle_id=cycle_id,
        before_after=before_after,
        action=action,
        record_query=record_query,
        dry_run=dry_run,
    )


def _phase16a_cycle_entities(self, cycle_id: str) -> dict[str, object]:
    queues = [row for row in iter_jsonl(self.review_queue_path) if str(row.get("cycle_id", "")) == cycle_id]
    queue_tokens = {str(row.get("queue_token", "")) for row in queues if row.get("queue_token")}
    sources = [
        row for row in iter_jsonl(self.sources_path)
        if isinstance(row.get("metadata", {}), dict) and str(row.get("metadata", {}).get("cycle_id", "")) == cycle_id
    ]
    claims = [
        row for row in iter_jsonl(self.claims_path)
        if isinstance(row.get("provenance", {}), dict) and str(row.get("provenance", {}).get("cycle_id", "")) == cycle_id
    ]
    decisions = [
        row for row in iter_jsonl(self.review_decisions_path)
        if str(row.get("cycle_id", "")) == cycle_id or str(row.get("queue_token", "")) in queue_tokens
    ]
    ingestions = [row for row in iter_jsonl(self.ingested_claims_path) if str(row.get("cycle_id", "")) == cycle_id]
    tombstones = [row for row in iter_jsonl(self.memory_tombstones_path) if str(row.get("cycle_id", "")) == cycle_id]
    return {
        "sources": {str(row.get("source_id", "")): row for row in sources if row.get("source_id")},
        "claims": {str(row.get("claim_id", "")): row for row in claims if row.get("claim_id")},
        "decisions": {str(row.get("review_id", "")): row for row in decisions if row.get("review_id")},
        "ingested_memories": {str(row.get("memory_id", "")): row for row in ingestions if row.get("memory_id")},
        "tombstones": {str(row.get("memory_id", "")): row for row in tombstones if row.get("memory_id") and row.get("action") == "tombstone"},
        "restores": {str(row.get("memory_id", "")): row for row in tombstones if row.get("memory_id") and row.get("action") == "restore"},
    }


def _phase16a_human_claim_source_diff(self, cycle_id_a: str, cycle_id_b: str) -> dict[str, object]:
    left = _phase16a_cycle_entities(self, cycle_id_a)
    right = _phase16a_cycle_entities(self, cycle_id_b)

    def diff_ids(key: str) -> tuple[list[str], list[str]]:
        left_ids = set((left.get(key, {}) if isinstance(left.get(key, {}), dict) else {}).keys())
        right_ids = set((right.get(key, {}) if isinstance(right.get(key, {}), dict) else {}).keys())
        return sorted(right_ids - left_ids), sorted(left_ids - right_ids)

    sources_added, sources_removed = diff_ids("sources")
    claims_added, claims_removed = diff_ids("claims")
    ingested_added, ingested_removed = diff_ids("ingested_memories")
    tombstoned_added, tombstoned_removed = diff_ids("tombstones")
    restored_added, restored_removed = diff_ids("restores")
    left_decisions = left.get("decisions", {}) if isinstance(left.get("decisions", {}), dict) else {}
    right_decisions = right.get("decisions", {}) if isinstance(right.get("decisions", {}), dict) else {}
    decisions_changed = []
    for review_id in sorted(set(left_decisions) & set(right_decisions)):
        a = left_decisions[review_id]
        b = right_decisions[review_id]
        if a.get("decision") != b.get("decision") or a.get("comment") != b.get("comment"):
            decisions_changed.append(
                {
                    "review_id": review_id,
                    "decision_a": a.get("decision", ""),
                    "decision_b": b.get("decision", ""),
                    "comment_a": a.get("comment", a.get("reason", "")),
                    "comment_b": b.get("comment", b.get("reason", "")),
                    "reviewer_a": a.get("reviewer", ""),
                    "reviewer_b": b.get("reviewer", ""),
                }
            )
    return {
        "cycle_id_a": cycle_id_a,
        "cycle_id_b": cycle_id_b,
        "sources_added": sources_added,
        "sources_removed": sources_removed,
        "claims_added": claims_added,
        "claims_removed": claims_removed,
        "decisions_changed": decisions_changed,
        "memory_changes": {
            "ingested_added": ingested_added,
            "ingested_removed": ingested_removed,
            "tombstoned_added": tombstoned_added,
            "tombstoned_removed": tombstoned_removed,
            "restored_added": restored_added,
            "restored_removed": restored_removed,
        },
        "comments_side_by_side": decisions_changed,
        "summary": {
            "source_delta": len(sources_added) - len(sources_removed),
            "claim_delta": len(claims_added) - len(claims_removed),
            "decision_changes": len(decisions_changed),
            "memory_change_count": len(ingested_added) + len(tombstoned_added) + len(restored_added),
        },
    }


def _phase16a_format_human_diff(diff: dict[str, object]) -> str:
    memory = diff.get("memory_changes", {}) if isinstance(diff.get("memory_changes", {}), dict) else {}
    lines = [
        "## Claim And Source Human Diff",
        f"- Sources added: {', '.join(diff.get('sources_added', [])) if diff.get('sources_added') else 'none'}",
        f"- Sources removed: {', '.join(diff.get('sources_removed', [])) if diff.get('sources_removed') else 'none'}",
        f"- Claims added: {', '.join(diff.get('claims_added', [])) if diff.get('claims_added') else 'none'}",
        f"- Claims removed: {', '.join(diff.get('claims_removed', [])) if diff.get('claims_removed') else 'none'}",
        f"- Memories ingested: {', '.join(memory.get('ingested_added', [])) if memory.get('ingested_added') else 'none'}",
        f"- Memories tombstoned: {', '.join(memory.get('tombstoned_added', [])) if memory.get('tombstoned_added') else 'none'}",
        f"- Memories restored: {', '.join(memory.get('restored_added', [])) if memory.get('restored_added') else 'none'}",
        "",
        "### Decision Comment Changes",
    ]
    changed = diff.get("decisions_changed", []) if isinstance(diff.get("decisions_changed", []), list) else []
    if changed:
        for row in changed[:12]:
            lines.append(
                f"- `{row.get('review_id', '')}` {row.get('decision_a', '')}->{row.get('decision_b', '')}; "
                f"A: {row.get('comment_a', '') or 'no comment'} | B: {row.get('comment_b', '') or 'no comment'}"
            )
    else:
        lines.append("- No decision comment changes.")
    return "\n".join(lines).strip()


def _phase16a_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE16A_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    lifecycle = _phase16a_override_lifecycle(self, cycle_id=cycle_id)
    project_queries = [row for row in iter_jsonl(_phase16a_project_query_history_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    guardrail_rows = [row for row in iter_jsonl(_phase16a_guardrail_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    pending = _phase16a_pending_reviews(self, cycle_id)
    active_conflicts = _phase16a_active_conflicts(self, cycle_id)
    counters = dict(base.get("counters", {}) if isinstance(base.get("counters", {}), dict) else {})
    counters["override_cleanup"] = sum(1 for row in lifecycle if row.get("lifecycle_status") == "cleaned")
    counters["project_query_history"] = len(project_queries)
    counters["guardrail_events"] = len(guardrail_rows)
    base["counters"] = counters
    base["override_lifecycle"] = lifecycle
    base["project_query_history"] = project_queries
    base["guardrails"] = _phase16a_evaluate_closure_guardrails(self, cycle_id, reason="summary", memory_store=memory_store)
    base["guardrail_events"] = guardrail_rows
    base["cycle_governance"] = {
        "state": base.get("state", "unknown"),
        "pending_review_count": pending["pending_review_count"],
        "risk_level": base.get("risk", {}).get("risk_level", "low") if isinstance(base.get("risk", {}), dict) else "low",
        "override_active": any(row.get("lifecycle_status") == "active" for row in lifecycle),
        "override_expired": sum(1 for row in lifecycle if row.get("lifecycle_status") == "expired"),
        "override_cleaned": sum(1 for row in lifecycle if row.get("lifecycle_status") == "cleaned"),
        "active_conflict_count": active_conflicts["active_conflict_count"],
    }
    return base


def _phase16a_study_memory_workspace(self, *args, **kwargs):
    rows = _ORIGINAL_PHASE16A_STUDY_MEMORY_WORKSPACE(self, *args, **kwargs)
    for row in rows:
        if not isinstance(row, dict):
            continue
        cycle_ids = row.get("cycle_ids", [])
        if not isinstance(cycle_ids, list) or not cycle_ids:
            tags = row.get("semantic_tags", []) if isinstance(row.get("semantic_tags", []), list) else []
            cycle_ids = [str(tag).split("study:cycle:", 1)[1] for tag in tags if str(tag).startswith("study:cycle:")]
        cycle_id = str(cycle_ids[-1]) if cycle_ids else ""
        if not cycle_id:
            continue
        summary = _phase16a_cycle_summary(self, cycle_id)
        governance = summary.get("cycle_governance", {}) if isinstance(summary.get("cycle_governance", {}), dict) else {}
        row["cycle_state"] = governance.get("state", "unknown")
        row["cycle_risk_level"] = governance.get("risk_level", "low")
        row["pending_review_count"] = governance.get("pending_review_count", 0)
        row["override_active"] = governance.get("override_active", False)
        if row["cycle_state"] == "closed":
            row["governance_status"] = "active_closed_cycle"
        elif int(row["pending_review_count"] or 0) > 0 or row["cycle_risk_level"] == "high":
            row["governance_status"] = "active_needs_caution"
        else:
            row["governance_status"] = "active_cycle_governed"
    return rows


def _phase16a_inspect(
    self,
    *args,
    include_guardrails=False,
    include_override_lifecycle=False,
    include_claim_source_diff=False,
    include_cycle_governance=False,
    cycle_id_b=None,
    **kwargs,
):
    cycle_id = kwargs.get("cycle_id")
    payload = _ORIGINAL_PHASE16A_INSPECT(self, *args, **kwargs)
    if kwargs.get("include_cycle_summary") and cycle_id:
        payload["cycle_summary"] = _phase16a_cycle_summary(self, str(cycle_id), memory_store=kwargs.get("memory_store"))
    if include_override_lifecycle:
        payload["override_lifecycle"] = _phase16a_override_lifecycle(self, cycle_id=cycle_id, project_name=kwargs.get("project"))
    if include_guardrails and cycle_id:
        payload["closure_guardrails"] = _phase16a_evaluate_closure_guardrails(self, str(cycle_id), reason="inspect", memory_store=kwargs.get("memory_store"))
    if include_cycle_governance and cycle_id:
        payload["cycle_governance_summary"] = _phase16a_cycle_summary(self, str(cycle_id), memory_store=kwargs.get("memory_store")).get("cycle_governance", {})
    if kwargs.get("include_query_history") and cycle_id:
        payload["project_query_history"] = [
            row for row in iter_jsonl(_phase16a_project_query_history_path(self))
            if str(row.get("cycle_id", "")) == str(cycle_id)
        ]
    if include_claim_source_diff and cycle_id and cycle_id_b:
        payload["claim_source_human_diff"] = _phase16a_human_claim_source_diff(self, str(cycle_id), str(cycle_id_b))
    return payload


def _phase16a_compare_cycles(self, cycle_id_a: str, cycle_id_b: str) -> dict[str, object]:
    base = _ORIGINAL_PHASE16A_COMPARE_CYCLES(self, cycle_id_a, cycle_id_b)
    human_diff = _phase16a_human_claim_source_diff(self, cycle_id_a, cycle_id_b)
    base["human_diff"] = human_diff
    if isinstance(base.get("diff", {}), dict):
        base["diff"]["claim_source_human_diff"] = human_diff.get("summary", {})
    base["report"] = str(base.get("report", "")).rstrip() + "\n\n" + _phase16a_format_human_diff(human_diff) + "\n"
    return base


def _phase16a_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE16A_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    summary = _phase16a_cycle_summary(self, cycle_id)
    lifecycle = summary.get("override_lifecycle", []) if isinstance(summary.get("override_lifecycle", []), list) else []
    guardrails = summary.get("guardrails", {}) if isinstance(summary.get("guardrails", {}), dict) else {}
    queries = summary.get("project_query_history", []) if isinstance(summary.get("project_query_history", []), list) else []
    extra = [
        "",
        "## Closure Guardrails",
        f"- Passed: `{guardrails.get('passed', False)}`",
        f"- Blocked checks: {', '.join(guardrails.get('blocked_checks', [])) if guardrails.get('blocked_checks') else 'none'}",
        "",
        "## Override Lifecycle",
    ]
    if lifecycle:
        for row in lifecycle[:12]:
            extra.append(f"- `{row.get('project_name', '')}` {row.get('lifecycle_status', '')} reason={row.get('reason', '')}")
    else:
        extra.append("- none")
    extra.extend(["", "## Project Query History"])
    if queries:
        for row in queries[:8]:
            extra.append(
                f"- `{row.get('project_name', '')}` {row.get('action', '')} by={row.get('recorded_by', '') or 'unknown'} "
                f"query=\"{row.get('query', '')}\" risk={row.get('risk_preview', {}).get('risk_level', '') if isinstance(row.get('risk_preview', {}), dict) else ''}"
            )
    else:
        extra.append("- none")
    entities = _phase16a_cycle_entities(self, cycle_id)
    extra.extend(
        [
            "",
            "## Claim And Source Changes",
            f"- Sources in cycle: {len(entities.get('sources', {})) if isinstance(entities.get('sources', {}), dict) else 0}",
            f"- Claims in cycle: {len(entities.get('claims', {})) if isinstance(entities.get('claims', {}), dict) else 0}",
            f"- Decisions in cycle: {len(entities.get('decisions', {})) if isinstance(entities.get('decisions', {}), dict) else 0}",
            f"- Memories ingested: {len(entities.get('ingested_memories', {})) if isinstance(entities.get('ingested_memories', {}), dict) else 0}",
            f"- Memories tombstoned: {len(entities.get('tombstones', {})) if isinstance(entities.get('tombstones', {}), dict) else 0}",
            f"- Memories restored: {len(entities.get('restores', {})) if isinstance(entities.get('restores', {}), dict) else 0}",
        ]
    )
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["summary"] = summary
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["cycle_state"] = summary.get("state", "unknown")
        index["phase"] = "phase16a"
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": summary.get("projects", []),
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    return base


StudyEngine.project_budgets = _phase16a_load_project_budgets
StudyEngine.cycle_transition = _phase16a_cycle_transition
StudyEngine.cycle_summary = _phase16a_cycle_summary
StudyEngine.apply_budget_override = _phase16a_apply_budget_override
StudyEngine.cleanup_budget_overrides = _phase16a_cleanup_budget_overrides
StudyEngine.retrieval_before_after_audit = _phase16a_retrieval_before_after_audit
StudyEngine.retrieval_impact_audit = _phase16a_retrieval_impact_audit
StudyEngine.inspect = _phase16a_inspect
StudyEngine.compare_cycles = _phase16a_compare_cycles
StudyEngine.export_cycle_report = _phase16a_export_cycle_report
StudyEngine.study_memory_workspace = _phase16a_study_memory_workspace
_phase15a_load_project_budgets = _phase16a_load_project_budgets


# --- PHASE 16B extensions -------------------------------------------------

_ORIGINAL_PHASE16B_CYCLE_TRANSITION = StudyEngine.cycle_transition
_ORIGINAL_PHASE16B_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE16B_CLEANUP_BUDGET_OVERRIDES = StudyEngine.cleanup_budget_overrides
_ORIGINAL_PHASE16B_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE16B_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE16B_COMPARE_CYCLES = StudyEngine.compare_cycles
_ORIGINAL_PHASE16B_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report


def _phase16b_query_sets_path(self) -> Path:
    return self.fixtures / "study_query_sets.json"


def _phase16b_decision_files_dir(self) -> Path:
    path = self.runtime / "study_decision_files"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _phase16b_decision_file_index_path(self) -> Path:
    path = self.runtime / "study_decision_file_index.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase16b_guardrail_policy(self) -> dict[str, object]:
    policy = dict(_phase16a_guardrail_policy(self))
    governance = self.policy().get("cycle_governance", {})
    if not isinstance(governance, dict):
        governance = {}
    guardrails = governance.get("guardrails", {})
    if not isinstance(guardrails, dict):
        guardrails = {}
    policy.update(
        {
            "require_bypass_if_pending_reviews": bool(guardrails.get("require_bypass_if_pending_reviews", True)),
            "require_bypass_if_active_conflicts": bool(guardrails.get("require_bypass_if_active_conflicts", True)),
            "require_bypass_if_high_risk": bool(guardrails.get("require_bypass_if_high_risk", True)),
            "require_reason_min_length": int(guardrails.get("require_reason_min_length", 8) or 0),
        }
    )
    return policy


def _phase16b_evaluate_closure_guardrails(
    self,
    cycle_id: str,
    bypass_guardrails: bool = False,
    reason: str = "",
    memory_store=None,
) -> dict[str, object]:
    policy = _phase16b_guardrail_policy(self)
    summary = _ORIGINAL_PHASE16B_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    pending = _phase16a_pending_reviews(self, cycle_id)
    conflicts = _phase16a_active_conflicts(self, cycle_id)
    risk = summary.get("risk", {}) if isinstance(summary.get("risk", {}), dict) else {}
    risk_level = str(risk.get("risk_level", "low"))
    reason_text = str(reason or "").strip()
    min_length = int(policy.get("require_reason_min_length", 0) or 0)
    checks = [
        {
            "name": "pending_reviews",
            "passed": int(pending.get("pending_review_count", 0) or 0) == 0,
            "value": pending.get("pending_review_count", 0),
            "blocking": bool(policy.get("require_bypass_if_pending_reviews", True)),
            "requires_bypass": bool(policy.get("require_bypass_if_pending_reviews", True)),
        },
        {
            "name": "risk_level",
            "passed": risk_level != "high",
            "value": risk_level,
            "blocking": bool(policy.get("require_bypass_if_high_risk", True)),
            "requires_bypass": bool(policy.get("require_bypass_if_high_risk", True)),
        },
        {
            "name": "active_conflicts",
            "passed": int(conflicts.get("active_conflict_count", 0) or 0) < int(policy.get("active_conflict_threshold", 1) or 1),
            "value": conflicts.get("active_conflict_count", 0),
            "threshold": policy.get("active_conflict_threshold", 1),
            "blocking": bool(policy.get("require_bypass_if_active_conflicts", True)),
            "requires_bypass": bool(policy.get("require_bypass_if_active_conflicts", True)),
        },
        {
            "name": "close_reason",
            "passed": bool(reason_text) or not bool(policy.get("require_reason_for_close", True)),
            "value": bool(reason_text),
            "blocking": bool(policy.get("require_reason_for_close", True)),
            "requires_bypass": False,
        },
        {
            "name": "close_reason_min_length",
            "passed": len(reason_text) >= min_length,
            "value": len(reason_text),
            "threshold": min_length,
            "blocking": min_length > 0,
            "requires_bypass": False,
        },
    ]
    blocked = [check for check in checks if check.get("blocking") and not check.get("passed")]
    bypass_required = [check for check in blocked if check.get("requires_bypass")]
    bypass_allowed = bool(policy.get("allow_bypass", True)) and bool(bypass_guardrails) and bool(bypass_required)
    return {
        "cycle_id": cycle_id,
        "passed": not blocked or bypass_allowed,
        "blocked": bool(blocked) and not bypass_allowed,
        "bypassed": bool(blocked) and bypass_allowed,
        "checks": checks,
        "blocked_checks": [str(check.get("name", "")) for check in blocked],
        "requires_bypass_checks": [str(check.get("name", "")) for check in bypass_required],
        "policy": policy,
        "pending_reviews": pending,
        "active_conflicts": conflicts,
        "risk": risk,
        "effective_policy_version": self.policy().get("version", "fallback"),
    }


def _phase16b_cycle_transition(
    self,
    cycle_id: str,
    target_state: str,
    reason: str = "",
    reviewer: str = "",
    dry_run: bool = True,
    bypass_guardrails: bool = False,
    guardrail_reason: str = "",
):
    if target_state != "closed":
        return _ORIGINAL_PHASE16B_CYCLE_TRANSITION(
            self,
            cycle_id=cycle_id,
            target_state=target_state,
            reason=reason,
            reviewer=reviewer,
            dry_run=dry_run,
            bypass_guardrails=bypass_guardrails,
            guardrail_reason=guardrail_reason,
        )
    guardrails = _phase16b_evaluate_closure_guardrails(
        self,
        cycle_id,
        bypass_guardrails=bypass_guardrails,
        reason=reason or guardrail_reason,
    )
    if guardrails.get("blocked"):
        run_id = f"study_cycle_guardrail_block_{int(time.time() * 1000)}"
        row = {
            "event_type": "study_cycle_guardrail",
            "phase": "phase16b",
            "cycle_id": cycle_id,
            "run_id": run_id,
            "timestamp": time.time(),
            "target_state": target_state,
            "reason": reason,
            "reviewer": reviewer,
            "guardrails": guardrails,
            "dry_run": dry_run,
            "applied": False,
        }
        if not dry_run:
            _append_jsonl(_phase16a_guardrail_path(self), row)
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle_id,
                    "cycle_event": "guardrail_block",
                    "run_id": run_id,
                    "timestamp": row["timestamp"],
                    "projects": _ORIGINAL_PHASE16B_CYCLE_SUMMARY(self, cycle_id).get("projects", []),
                    "summary": row,
                },
            )
        return {
            "run_id": run_id,
            "cycle_id": cycle_id,
            "state_from": _phase15b_latest_cycle_state(self, cycle_id),
            "state_to": target_state,
            "valid_transition": False,
            "blocked_by_guardrails": True,
            "guardrails": guardrails,
            "dry_run": dry_run,
            "applied": False,
            "summary": _ORIGINAL_PHASE16B_CYCLE_SUMMARY(self, cycle_id),
        }
    result = _ORIGINAL_PHASE16A_CYCLE_TRANSITION(
        self,
        cycle_id=cycle_id,
        target_state=target_state,
        reason=reason,
        reviewer=reviewer,
        dry_run=dry_run,
    )
    result["guardrails"] = guardrails
    result["blocked_by_guardrails"] = False
    run_id = str(result.get("run_id", f"study_cycle_guardrail_{int(time.time() * 1000)}"))
    if not dry_run:
        row = {
            "event_type": "study_cycle_guardrail",
            "phase": "phase16b",
            "cycle_id": cycle_id,
            "run_id": run_id,
            "timestamp": time.time(),
            "target_state": target_state,
            "reason": reason,
            "reviewer": reviewer,
            "guardrails": guardrails,
            "bypass_reason": guardrail_reason if guardrails.get("bypassed") else "",
            "dry_run": dry_run,
            "applied": bool(result.get("applied", False)),
        }
        _append_jsonl(_phase16a_guardrail_path(self), row)
        if guardrails.get("bypassed"):
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle_id,
                    "cycle_event": "guardrail_bypass",
                    "run_id": run_id,
                    "timestamp": row["timestamp"],
                    "projects": result.get("projects", []),
                    "summary": row,
                },
            )
    return result


def _phase16b_cleanup_budget_overrides(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    reason: str = "",
    requester: str = "",
    dry_run: bool = True,
    min_age_hours: float | None = None,
) -> dict[str, object]:
    rows = _phase16a_override_lifecycle(self, cycle_id=cycle_id, project_name=project_name)
    now = time.time()
    targets = []
    for row in rows:
        if row.get("lifecycle_status") != "expired" or not row.get("override_id"):
            continue
        expires_at = float(row.get("expires_at", 0.0) or 0.0)
        expired_age_hours = max((now - expires_at) / 3600.0, 0.0) if expires_at else 0.0
        item = dict(row)
        item["expired_age_hours"] = round(expired_age_hours, 4)
        if min_age_hours is not None and expired_age_hours < float(min_age_hours):
            item["skip_reason"] = "expired_age_below_filter"
            continue
        targets.append(item)
    run_id = f"study_override_cleanup_{int(time.time() * 1000)}"
    cleanup_rows = []
    for row in targets:
        cleanup = {
            "event_type": "study_budget_override_cleanup",
            "phase": "phase16b",
            "run_id": run_id,
            "override_id": f"cleanup_{row.get('override_id', '')}",
            "cleaned_override_id": row.get("override_id", ""),
            "cycle_id": row.get("cycle_id", ""),
            "project_name": row.get("project_name", ""),
            "status": "cleaned",
            "timestamp": now,
            "reason": reason or "scheduled_override_cleanup",
            "requester": requester or "cli",
            "original_expires_at": row.get("expires_at", 0.0),
            "expired_age_hours": row.get("expired_age_hours", 0.0),
            "filters": {
                "cycle_id": cycle_id or "",
                "project_name": project_name or "",
                "min_age_hours": min_age_hours,
            },
        }
        cleanup_rows.append(cleanup)
        if not dry_run:
            _append_jsonl(_phase15b_overrides_path(self), cleanup)
    if cleanup_rows and not dry_run:
        for cycle in sorted({str(row.get("cycle_id", "")) for row in cleanup_rows if row.get("cycle_id")}):
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle,
                    "cycle_event": "override_cleanup",
                    "run_id": run_id,
                    "timestamp": now,
                    "projects": sorted({str(row.get("project_name", "")) for row in cleanup_rows if str(row.get("cycle_id", "")) == cycle and row.get("project_name")}),
                    "summary": {"cleaned": [row for row in cleanup_rows if str(row.get("cycle_id", "")) == cycle], "phase": "phase16b"},
                },
            )
    return {
        "run_id": run_id,
        "dry_run": dry_run,
        "mode": "programmable_override_cleanup",
        "planned": len(cleanup_rows),
        "applied": 0 if dry_run else len(cleanup_rows),
        "cleaned": cleanup_rows,
        "active": [row for row in rows if row.get("lifecycle_status") == "active"],
        "expired": targets,
        "filters": {"cycle_id": cycle_id or "", "project_name": project_name or "", "min_age_hours": min_age_hours},
    }


def _phase16b_load_query_sets(self, project: str | None = None, purpose: str | None = None) -> dict[str, object]:
    payload = read_json(_phase16b_query_sets_path(self), default={})
    if not isinstance(payload, dict):
        payload = {}
    projects = payload.get("projects", {}) if isinstance(payload.get("projects", {}), dict) else {}
    if not project:
        return {
            "version": payload.get("version", "fallback"),
            "projects": projects,
            "project_count": len(projects),
        }
    project_sets = projects.get(project, {}) if isinstance(projects.get(project, {}), dict) else {}
    if purpose:
        queries = project_sets.get(purpose, []) if isinstance(project_sets.get(purpose, []), list) else []
        return {
            "version": payload.get("version", "fallback"),
            "project": project,
            "purpose": purpose,
            "queries": queries,
            "query_count": len(queries),
        }
    return {
        "version": payload.get("version", "fallback"),
        "project": project,
        "sets": project_sets,
        "purposes": sorted(project_sets.keys()),
    }


def _phase16b_run_query_set(
    self,
    memory_store=None,
    project: str | None = None,
    purpose: str = "retrieval_impact",
    cycle_id: str | None = None,
    action: str | None = None,
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
) -> dict[str, object]:
    query_set = _phase16b_load_query_sets(self, project=project, purpose=purpose)
    queries = query_set.get("queries", []) if isinstance(query_set.get("queries", []), list) else []
    results = []
    for query in queries:
        if not isinstance(query, dict):
            continue
        query_text = str(query.get("query", ""))
        query_action = action or str(query.get("action", "")) or ("restore" if purpose == "before_after_restore" else "tombstone")
        before_after = bool(query.get("before_after", False)) or purpose in {"before_after_tombstone", "before_after_restore", "cycle_audit"}
        audit = _ORIGINAL_PHASE16B_RETRIEVAL_IMPACT(
            self,
            memory_store=memory_store,
            project=project,
            query=query_text,
            cycle_id=cycle_id,
            before_after=before_after,
            action=query_action,
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
        )
        results.append(
            {
                "query_id": query.get("query_id", ""),
                "purpose": purpose,
                "action": query_action,
                "query": query_text,
                "risk_preview": audit.get("risk_preview", {}),
                "delta": audit.get("delta", {}),
                "audit": audit,
            }
        )
    return {
        "version": query_set.get("version", "fallback"),
        "project": project or "",
        "purpose": purpose,
        "cycle_id": cycle_id or "",
        "dry_run": dry_run,
        "query_count": len(results),
        "results": results,
        "summary": {
            "high_risk": sum(1 for row in results if isinstance(row.get("risk_preview", {}), dict) and row.get("risk_preview", {}).get("risk_level") == "high"),
            "recorded": bool(record_query and not dry_run),
        },
    }


def _phase16b_retrieval_impact_audit(
    self,
    memory_store=None,
    project=None,
    queue_token=None,
    source_id=None,
    claim_id=None,
    memory_id=None,
    query: str = "",
    cycle_id: str | None = None,
    before_after: bool = False,
    action: str = "tombstone",
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
    query_set: bool = False,
    query_purpose: str = "retrieval_impact",
):
    if query_set:
        return _phase16b_run_query_set(
            self,
            memory_store=memory_store,
            project=project,
            purpose=query_purpose,
            cycle_id=cycle_id,
            action=action,
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
        )
    return _ORIGINAL_PHASE16B_RETRIEVAL_IMPACT(
        self,
        memory_store=memory_store,
        project=project,
        queue_token=queue_token,
        source_id=source_id,
        claim_id=claim_id,
        memory_id=memory_id,
        query=query,
        cycle_id=cycle_id,
        before_after=before_after,
        action=action,
        record_query=record_query,
        recorded_by=recorded_by,
        dry_run=dry_run,
    )


def _phase16b_project_for_row(row: dict[str, object], entities: dict[str, object]) -> str:
    if row.get("project_name"):
        return str(row.get("project_name", ""))
    claims = entities.get("claims", {}) if isinstance(entities.get("claims", {}), dict) else {}
    sources = entities.get("sources", {}) if isinstance(entities.get("sources", {}), dict) else {}
    claim = claims.get(str(row.get("claim_id", "")), {}) if isinstance(claims.get(str(row.get("claim_id", "")), {}), dict) else {}
    source = sources.get(str(row.get("source_id", claim.get("source_id", ""))), {}) if isinstance(sources.get(str(row.get("source_id", claim.get("source_id", ""))), {}), dict) else {}
    return str(claim.get("project_name", source.get("project_name", "")))


def _phase16b_source_kind_for_row(row: dict[str, object], entities: dict[str, object]) -> str:
    if row.get("source_kind"):
        return str(row.get("source_kind", ""))
    claims = entities.get("claims", {}) if isinstance(entities.get("claims", {}), dict) else {}
    sources = entities.get("sources", {}) if isinstance(entities.get("sources", {}), dict) else {}
    claim = claims.get(str(row.get("claim_id", "")), {}) if isinstance(claims.get(str(row.get("claim_id", "")), {}), dict) else {}
    source = sources.get(str(row.get("source_id", claim.get("source_id", ""))), {}) if isinstance(sources.get(str(row.get("source_id", claim.get("source_id", ""))), {}), dict) else {}
    return str(claim.get("source_kind", source.get("source_kind", "")))


def _phase16b_claim_state(row: dict[str, object]) -> str:
    return str(row.get("review_status", row.get("decision", row.get("status", ""))) or "")


def _phase16b_filter_entity_dict(
    rows: dict[str, object],
    entities: dict[str, object],
    project: str | None = None,
    source_kind: str | None = None,
    claim_state: str | None = None,
) -> dict[str, object]:
    filtered: dict[str, object] = {}
    for key, value in rows.items():
        if not isinstance(value, dict):
            continue
        if project and _phase16b_project_for_row(value, entities) != project:
            continue
        if source_kind and _phase16b_source_kind_for_row(value, entities) != source_kind:
            continue
        if claim_state and _phase16b_claim_state(value) != claim_state:
            continue
        filtered[str(key)] = value
    return filtered


def _phase16b_human_claim_source_diff(
    self,
    cycle_id_a: str,
    cycle_id_b: str,
    reviewer: str | None = None,
    priority: str | None = None,
    project: str | None = None,
    source_kind: str | None = None,
    claim_state: str | None = None,
) -> dict[str, object]:
    left = _phase16a_cycle_entities(self, cycle_id_a)
    right = _phase16a_cycle_entities(self, cycle_id_b)
    for key in ["sources", "claims", "ingested_memories", "tombstones", "restores"]:
        left[key] = _phase16b_filter_entity_dict(left.get(key, {}) if isinstance(left.get(key, {}), dict) else {}, left, project=project, source_kind=source_kind, claim_state=claim_state if key == "claims" else None)
        right[key] = _phase16b_filter_entity_dict(right.get(key, {}) if isinstance(right.get(key, {}), dict) else {}, right, project=project, source_kind=source_kind, claim_state=claim_state if key == "claims" else None)

    def diff_ids(key: str) -> tuple[list[str], list[str]]:
        left_ids = set((left.get(key, {}) if isinstance(left.get(key, {}), dict) else {}).keys())
        right_ids = set((right.get(key, {}) if isinstance(right.get(key, {}), dict) else {}).keys())
        return sorted(right_ids - left_ids), sorted(left_ids - right_ids)

    sources_added, sources_removed = diff_ids("sources")
    claims_added, claims_removed = diff_ids("claims")
    ingested_added, ingested_removed = diff_ids("ingested_memories")
    tombstoned_added, tombstoned_removed = diff_ids("tombstones")
    restored_added, restored_removed = diff_ids("restores")
    left_decisions = left.get("decisions", {}) if isinstance(left.get("decisions", {}), dict) else {}
    right_decisions = right.get("decisions", {}) if isinstance(right.get("decisions", {}), dict) else {}
    decisions_changed = []
    for review_id in sorted(set(left_decisions) | set(right_decisions)):
        a = left_decisions.get(review_id, {}) if isinstance(left_decisions.get(review_id, {}), dict) else {}
        b = right_decisions.get(review_id, {}) if isinstance(right_decisions.get(review_id, {}), dict) else {}
        if not a and not b:
            continue
        if reviewer and reviewer not in {str(a.get("reviewer", "")), str(b.get("reviewer", ""))}:
            continue
        if priority and priority not in {str(a.get("priority", "")), str(b.get("priority", ""))}:
            continue
        row_for_filter = b or a
        if project and _phase16b_project_for_row(row_for_filter, right if b else left) != project:
            continue
        if source_kind and _phase16b_source_kind_for_row(row_for_filter, right if b else left) != source_kind:
            continue
        if claim_state and claim_state not in {str(a.get("decision", a.get("status", ""))), str(b.get("decision", b.get("status", "")))}:
            continue
        if a.get("decision") != b.get("decision") or a.get("comment") != b.get("comment") or not a or not b:
            decisions_changed.append(
                {
                    "review_id": review_id,
                    "decision_a": a.get("decision", ""),
                    "decision_b": b.get("decision", ""),
                    "comment_a": a.get("comment", a.get("reason", "")),
                    "comment_b": b.get("comment", b.get("reason", "")),
                    "reviewer_a": a.get("reviewer", ""),
                    "reviewer_b": b.get("reviewer", ""),
                    "priority_a": a.get("priority", ""),
                    "priority_b": b.get("priority", ""),
                }
            )
    filters = {
        "reviewer": reviewer or "",
        "priority": priority or "",
        "project": project or "",
        "source_kind": source_kind or "",
        "claim_state": claim_state or "",
    }
    return {
        "cycle_id_a": cycle_id_a,
        "cycle_id_b": cycle_id_b,
        "filters": filters,
        "sources_added": sources_added,
        "sources_removed": sources_removed,
        "claims_added": claims_added,
        "claims_removed": claims_removed,
        "decisions_changed": decisions_changed,
        "memory_changes": {
            "ingested_added": ingested_added,
            "ingested_removed": ingested_removed,
            "tombstoned_added": tombstoned_added,
            "tombstoned_removed": tombstoned_removed,
            "restored_added": restored_added,
            "restored_removed": restored_removed,
        },
        "comments_side_by_side": decisions_changed,
        "summary": {
            "source_delta": len(sources_added) - len(sources_removed),
            "claim_delta": len(claims_added) - len(claims_removed),
            "decision_changes": len(decisions_changed),
            "memory_change_count": len(ingested_added) + len(tombstoned_added) + len(restored_added),
        },
        "compact_summary": {
            "sources_added": sources_added[:6],
            "claims_added": claims_added[:6],
            "decision_changes": len(decisions_changed),
            "filtered": any(filters.values()),
        },
    }


def _phase16b_format_human_diff(diff: dict[str, object]) -> str:
    filters = diff.get("filters", {}) if isinstance(diff.get("filters", {}), dict) else {}
    body = _phase16a_format_human_diff(diff)
    if any(filters.values()):
        body = body.replace("## Claim And Source Human Diff", "## Filtered Claim And Source Human Diff", 1)
    lines = [body]
    if any(filters.values()):
        lines.extend(
            [
                "",
                "### Active Filters",
                f"- Reviewer: `{filters.get('reviewer', '') or 'any'}`",
                f"- Priority: `{filters.get('priority', '') or 'any'}`",
                f"- Project: `{filters.get('project', '') or 'any'}`",
                f"- Source kind: `{filters.get('source_kind', '') or 'any'}`",
                f"- Claim state: `{filters.get('claim_state', '') or 'any'}`",
            ]
        )
    return "\n".join(lines).strip()


def _phase16b_export_cycle_decision_file(
    self,
    cycle_id: str,
    queue_token: str | None = None,
    reviewer: str = "",
    reason: str = "",
    default_decision: str = "pending",
    dry_run: bool = True,
) -> dict[str, object]:
    queues = [
        row for row in iter_jsonl(self.review_queue_path)
        if str(row.get("cycle_id", "")) == cycle_id and (not queue_token or str(row.get("queue_token", "")) == queue_token)
    ]
    items: list[dict[str, object]] = []
    approve: list[str] = []
    reject: list[str] = []
    reopen: list[str] = []
    comments: dict[str, str] = {}
    reviewers: dict[str, str] = {}
    priorities: dict[str, str] = {}
    for queue in queues:
        token = str(queue.get("queue_token", ""))
        for item in queue.get("items", []) if isinstance(queue.get("items", []), list) else []:
            if not isinstance(item, dict):
                continue
            review_id = str(item.get("review_id", ""))
            if not review_id:
                continue
            if default_decision == "approved":
                approve.append(review_id)
            elif default_decision == "rejected":
                reject.append(review_id)
            elif default_decision == "pending":
                reopen.append(review_id)
            comments[review_id] = ""
            reviewers[review_id] = reviewer
            priorities[review_id] = str(item.get("priority", "normal") or "normal")
            row = dict(item)
            row["queue_token"] = token
            row["suggested_decision"] = default_decision
            row["comment"] = ""
            row["reviewer"] = reviewer
            row["priority"] = priorities[review_id]
            items.append(row)
    run_id = f"study_decision_file_{int(time.time() * 1000)}"
    payload = {
        "version": "phase16b-1",
        "run_id": run_id,
        "cycle_id": cycle_id,
        "queue_tokens": [str(queue.get("queue_token", "")) for queue in queues if queue.get("queue_token")],
        "reason": reason or "cycle_report_decision_file",
        "reviewer": reviewer,
        "approve": approve,
        "reject": reject,
        "reopen": reopen,
        "comments": comments,
        "reviewers": reviewers,
        "priorities": priorities,
        "items": items,
        "instructions": "Edit approve/reject/reopen lists and comments, then pass this file to study-review --decision-file.",
    }
    path = _phase16b_decision_files_dir(self) / f"study_decisions_{cycle_id}_{int(time.time() * 1000)}.json"
    index = {
        "event_type": "study_decision_file_export",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": cycle_id,
        "queue_token": queue_token or "",
        "path": str(path),
        "item_count": len(items),
        "reviewer": reviewer,
        "dry_run": dry_run,
    }
    if not dry_run:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_jsonl(_phase16b_decision_file_index_path(self), index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "decision_file_export",
                "run_id": run_id,
                "timestamp": index["timestamp"],
                "projects": _ORIGINAL_PHASE16B_CYCLE_SUMMARY(self, cycle_id).get("projects", []),
                "summary": index,
            },
        )
    return {"run_id": run_id, "dry_run": dry_run, "applied": not dry_run, "path": str(path), "index": index, "decision_file": payload}


def _phase16b_decision_file_index(self, cycle_id: str | None = None) -> list[dict[str, object]]:
    return [
        row for row in iter_jsonl(_phase16b_decision_file_index_path(self))
        if not cycle_id or str(row.get("cycle_id", "")) == cycle_id
    ]


def _phase16b_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE16B_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    base["guardrail_policy"] = _phase16b_guardrail_policy(self)
    base["guardrails"] = _phase16b_evaluate_closure_guardrails(self, cycle_id, reason="summary", memory_store=memory_store)
    guardrail_events = [row for row in iter_jsonl(_phase16a_guardrail_path(self)) if str(row.get("cycle_id", "")) == cycle_id]
    base["bypass_history"] = [row for row in guardrail_events if isinstance(row.get("guardrails", {}), dict) and row.get("guardrails", {}).get("bypassed")]
    base["override_cleanup_preview"] = _phase16b_cleanup_budget_overrides(self, cycle_id=cycle_id, dry_run=True)
    projects = base.get("projects", []) if isinstance(base.get("projects", []), list) else []
    base["canonical_query_sets"] = {
        project: _phase16b_load_query_sets(self, project=str(project)).get("purposes", [])
        for project in projects
    }
    base["decision_file_exports"] = _phase16b_decision_file_index(self, cycle_id=cycle_id)
    return base


def _phase16b_inspect(
    self,
    *args,
    include_query_sets=False,
    include_cleanup_preview=False,
    include_bypass_history=False,
    include_decision_files=False,
    diff_reviewer=None,
    diff_priority=None,
    diff_project=None,
    diff_source_kind=None,
    diff_claim_state=None,
    cleanup_min_age_hours=None,
    **kwargs,
):
    cycle_id = kwargs.get("cycle_id")
    cycle_id_b = kwargs.get("cycle_id_b")
    payload = _ORIGINAL_PHASE16B_INSPECT(self, *args, **kwargs)
    if kwargs.get("include_cycle_summary") and cycle_id:
        payload["cycle_summary"] = _phase16b_cycle_summary(self, str(cycle_id), memory_store=kwargs.get("memory_store"))
    if kwargs.get("include_guardrails") and cycle_id:
        payload["closure_guardrails"] = _phase16b_evaluate_closure_guardrails(self, str(cycle_id), reason="inspect", memory_store=kwargs.get("memory_store"))
    if kwargs.get("include_cycle_governance") and cycle_id:
        payload["cycle_governance_summary"] = _phase16b_cycle_summary(self, str(cycle_id), memory_store=kwargs.get("memory_store")).get("cycle_governance", {})
    if include_query_sets:
        payload["canonical_query_sets"] = _phase16b_load_query_sets(self, project=kwargs.get("project"))
    if include_cleanup_preview:
        payload["override_cleanup_preview"] = _phase16b_cleanup_budget_overrides(
            self,
            cycle_id=str(cycle_id) if cycle_id else None,
            project_name=kwargs.get("project"),
            dry_run=True,
            min_age_hours=cleanup_min_age_hours,
        )
    if include_bypass_history:
        payload["bypass_history"] = [
            row for row in iter_jsonl(_phase16a_guardrail_path(self))
            if (not cycle_id or str(row.get("cycle_id", "")) == str(cycle_id))
            and isinstance(row.get("guardrails", {}), dict)
            and row.get("guardrails", {}).get("bypassed")
        ]
    if include_decision_files:
        payload["generated_decision_files"] = _phase16b_decision_file_index(self, cycle_id=str(cycle_id) if cycle_id else None)
        if cycle_id:
            payload["decision_file_preview"] = _phase16b_export_cycle_decision_file(self, str(cycle_id), dry_run=True)
    if kwargs.get("include_claim_source_diff") and cycle_id and cycle_id_b:
        payload["claim_source_human_diff"] = _phase16b_human_claim_source_diff(
            self,
            str(cycle_id),
            str(cycle_id_b),
            reviewer=diff_reviewer,
            priority=diff_priority,
            project=diff_project or kwargs.get("project"),
            source_kind=diff_source_kind,
            claim_state=diff_claim_state,
        )
    return payload


def _phase16b_compare_cycles(
    self,
    cycle_id_a: str,
    cycle_id_b: str,
    reviewer: str | None = None,
    priority: str | None = None,
    project: str | None = None,
    source_kind: str | None = None,
    claim_state: str | None = None,
) -> dict[str, object]:
    base = _ORIGINAL_PHASE16B_COMPARE_CYCLES(self, cycle_id_a, cycle_id_b)
    human_diff = _phase16b_human_claim_source_diff(
        self,
        cycle_id_a,
        cycle_id_b,
        reviewer=reviewer,
        priority=priority,
        project=project,
        source_kind=source_kind,
        claim_state=claim_state,
    )
    base["human_diff"] = human_diff
    if isinstance(base.get("diff", {}), dict):
        base["diff"]["claim_source_human_diff"] = human_diff.get("summary", {})
        base["diff"]["filters"] = human_diff.get("filters", {})
    base["report"] = str(base.get("report", "")).rstrip() + "\n\n" + _phase16b_format_human_diff(human_diff) + "\n"
    return base


def _phase16b_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE16B_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    summary = _phase16b_cycle_summary(self, cycle_id)
    bypasses = summary.get("bypass_history", []) if isinstance(summary.get("bypass_history", []), list) else []
    cleanup = summary.get("override_cleanup_preview", {}) if isinstance(summary.get("override_cleanup_preview", {}), dict) else {}
    query_sets = summary.get("canonical_query_sets", {}) if isinstance(summary.get("canonical_query_sets", {}), dict) else {}
    decision_files = summary.get("decision_file_exports", []) if isinstance(summary.get("decision_file_exports", []), list) else []
    policy = summary.get("guardrail_policy", {}) if isinstance(summary.get("guardrail_policy", {}), dict) else {}
    extra = [
        "",
        "## PHASE 16B Operational Governance",
        "### Effective Guardrail Policy",
        f"- Require bypass if pending reviews: `{policy.get('require_bypass_if_pending_reviews', False)}`",
        f"- Require bypass if active conflicts: `{policy.get('require_bypass_if_active_conflicts', False)}`",
        f"- Require bypass if high risk: `{policy.get('require_bypass_if_high_risk', False)}`",
        f"- Reason minimum length: `{policy.get('require_reason_min_length', 0)}`",
        "",
        "### Bypasses Used",
    ]
    if bypasses:
        for row in bypasses[:8]:
            extra.append(f"- `{row.get('run_id', '')}` by={row.get('reviewer', '') or 'unknown'} reason={row.get('bypass_reason', '') or row.get('reason', '')}")
    else:
        extra.append("- none")
    extra.extend(["", "### Override Cleanup Candidates"])
    for row in cleanup.get("expired", [])[:8] if isinstance(cleanup.get("expired", []), list) else []:
        extra.append(f"- `{row.get('override_id', '')}` project={row.get('project_name', '')} age_h={row.get('expired_age_hours', 0)}")
    if not cleanup.get("expired"):
        extra.append("- none")
    extra.extend(["", "### Canonical Query Sets"])
    if query_sets:
        for project, purposes in query_sets.items():
            extra.append(f"- `{project}`: {', '.join(purposes) if isinstance(purposes, list) else purposes}")
    else:
        extra.append("- none")
    extra.extend(["", "### Decision File Exports"])
    if decision_files:
        for row in decision_files[:8]:
            extra.append(f"- `{row.get('run_id', '')}` {row.get('path', '')}")
    else:
        extra.append("- none")
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["summary"] = summary
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["cycle_state"] = summary.get("state", "unknown")
        index["phase"] = "phase16b"
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": summary.get("projects", []),
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    return base


StudyEngine.cycle_transition = _phase16b_cycle_transition
StudyEngine.cycle_summary = _phase16b_cycle_summary
StudyEngine.cleanup_budget_overrides = _phase16b_cleanup_budget_overrides
StudyEngine.retrieval_impact_audit = _phase16b_retrieval_impact_audit
StudyEngine.inspect = _phase16b_inspect
StudyEngine.compare_cycles = _phase16b_compare_cycles
StudyEngine.export_cycle_report = _phase16b_export_cycle_report
StudyEngine.load_query_sets = _phase16b_load_query_sets
StudyEngine.run_query_set = _phase16b_run_query_set
StudyEngine.export_cycle_decision_file = _phase16b_export_cycle_decision_file


# --- PHASE 17A extensions -------------------------------------------------

_ORIGINAL_PHASE17A_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE17A_CLEANUP_BUDGET_OVERRIDES = StudyEngine.cleanup_budget_overrides
_ORIGINAL_PHASE17A_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE17A_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE17A_COMPARE_CYCLES = StudyEngine.compare_cycles
_ORIGINAL_PHASE17A_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE17A_LOAD_QUERY_SETS = StudyEngine.load_query_sets
_ORIGINAL_PHASE17A_EXPORT_DECISION_FILE = StudyEngine.export_cycle_decision_file


def _phase17a_decision_apply_index_path(self) -> Path:
    path = self.runtime / "study_decision_file_apply.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase17a_query_set_run_path(self) -> Path:
    path = self.runtime / "study_query_set_runs.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase17a_grouped_diff_dir(self) -> Path:
    path = self.runtime / "study_grouped_diffs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _phase17a_grouped_diff_index_path(self) -> Path:
    path = self.runtime / "study_grouped_diff_index.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase17a_decision_policy(self) -> dict[str, object]:
    governance = self.policy().get("cycle_governance", {})
    if not isinstance(governance, dict):
        governance = {}
    decision_files = governance.get("decision_files", {})
    if not isinstance(decision_files, dict):
        decision_files = {}
    return {
        "require_reviewer": bool(decision_files.get("require_reviewer", True)),
        "require_comment_for_reject": bool(decision_files.get("require_comment_for_reject", True)),
        "require_comment_for_apply": bool(decision_files.get("require_comment_for_apply", False)),
        "allowed_states": decision_files.get("allowed_states", ["approved", "rejected", "pending"]),
    }


def _phase17a_normalize_decision(value: object) -> str:
    raw = str(value or "").strip().lower()
    aliases = {
        "approve": "approved",
        "approved": "approved",
        "accept": "approved",
        "reject": "rejected",
        "rejected": "rejected",
        "deny": "rejected",
        "reopen": "pending",
        "pending": "pending",
        "open": "pending",
    }
    return aliases.get(raw, raw)


def _phase17a_string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _phase17a_cycle_queues(self, cycle_id: str = "", queue_tokens: list[str] | None = None) -> list[dict[str, object]]:
    wanted_tokens = {str(token) for token in (queue_tokens or []) if str(token)}
    queues = []
    for row in iter_jsonl(self.review_queue_path):
        token = str(row.get("queue_token", ""))
        if cycle_id and str(row.get("cycle_id", "")) != cycle_id:
            continue
        if wanted_tokens and token not in wanted_tokens:
            continue
        queues.append(row)
    return queues


def _phase17a_queue_item_index(queues: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    index: dict[str, dict[str, object]] = {}
    for queue in queues:
        token = str(queue.get("queue_token", ""))
        for item in queue.get("items", []) if isinstance(queue.get("items", []), list) else []:
            if not isinstance(item, dict):
                continue
            review_id = str(item.get("review_id", ""))
            if not review_id:
                continue
            indexed = dict(item)
            indexed["queue_token"] = token
            indexed["cycle_id"] = str(queue.get("cycle_id", ""))
            index[review_id] = indexed
    return index


def _phase17a_collect_decision_actions(payload: dict[str, object]) -> tuple[list[dict[str, str]], list[dict[str, object]]]:
    actions: list[dict[str, str]] = []
    errors: list[dict[str, object]] = []
    for key, decision in [("approve", "approved"), ("reject", "rejected"), ("reopen", "pending")]:
        seen: set[str] = set()
        for review_id in _phase17a_string_list(payload.get(key, [])):
            if review_id in seen:
                errors.append({"review_id": review_id, "error": "duplicate_review_id", "source": key})
            seen.add(review_id)
            actions.append({"review_id": review_id, "decision": decision, "source": key})
    for item in payload.get("items", []) if isinstance(payload.get("items", []), list) else []:
        if not isinstance(item, dict):
            continue
        review_id = str(item.get("review_id", "")).strip()
        if not review_id:
            continue
        if "decision" not in item and "state" not in item:
            continue
        decision = _phase17a_normalize_decision(item.get("decision", item.get("state", "")))
        actions.append({"review_id": review_id, "decision": decision, "source": "items"})
    return actions, errors


def _phase17a_decision_metadata(payload: dict[str, object], item: dict[str, object], review_id: str) -> dict[str, str]:
    comments = payload.get("comments", {}) if isinstance(payload.get("comments", {}), dict) else {}
    reviewers = payload.get("reviewers", {}) if isinstance(payload.get("reviewers", {}), dict) else {}
    priorities = payload.get("priorities", {}) if isinstance(payload.get("priorities", {}), dict) else {}
    return {
        "comment": str(comments.get(review_id, item.get("comment", payload.get("comment", ""))) or ""),
        "reviewer": str(reviewers.get(review_id, item.get("reviewer", payload.get("reviewer", ""))) or ""),
        "priority": str(priorities.get(review_id, item.get("priority", payload.get("priority", "normal"))) or "normal"),
    }


def _phase17a_validate_decision_file(self, decision_file: Path | str, cycle_id: str | None = None) -> dict[str, object]:
    path = Path(decision_file)
    run_id = f"study_decision_file_validate_{int(time.time() * 1000)}"
    payload = read_json(path, default={})
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    if not isinstance(payload, dict):
        return {
            "run_id": run_id,
            "event_type": "study_decision_file_validation",
            "valid": False,
            "decision_file": str(path),
            "errors": [{"review_id": "", "error": "invalid_json_payload"}],
            "warnings": [],
            "planned_decisions": [],
        }
    active_cycle_id = str(cycle_id or payload.get("cycle_id", "") or "")
    queue_tokens = _phase17a_string_list(payload.get("queue_tokens", []))
    queues = _phase17a_cycle_queues(self, cycle_id=active_cycle_id, queue_tokens=queue_tokens)
    items = _phase17a_queue_item_index(queues)
    actions, action_errors = _phase17a_collect_decision_actions(payload)
    errors.extend(action_errors)
    policy = _phase17a_decision_policy(self)
    allowed_states = {str(item) for item in policy.get("allowed_states", ["approved", "rejected", "pending"]) if str(item)}
    by_review: dict[str, list[dict[str, str]]] = {}
    for action in actions:
        by_review.setdefault(action["review_id"], []).append(action)
    planned: list[dict[str, object]] = []
    for review_id, review_actions in sorted(by_review.items()):
        decisions = {row["decision"] for row in review_actions}
        if any(decision not in allowed_states for decision in decisions):
            errors.append({"review_id": review_id, "error": "invalid_state", "states": sorted(decisions)})
            continue
        if len(decisions) > 1:
            errors.append({"review_id": review_id, "error": "conflicting_decisions", "states": sorted(decisions)})
            continue
        if len(review_actions) > 1:
            errors.append({"review_id": review_id, "error": "duplicate_review_id", "sources": [row["source"] for row in review_actions]})
        if review_id not in items:
            errors.append({"review_id": review_id, "error": "unknown_review_id"})
            continue
        decision = next(iter(decisions)) if decisions else ""
        item = items[review_id]
        metadata = _phase17a_decision_metadata(payload, item, review_id)
        if policy.get("require_reviewer") and not metadata["reviewer"]:
            errors.append({"review_id": review_id, "error": "missing_reviewer"})
        if policy.get("require_comment_for_apply") and not metadata["comment"]:
            errors.append({"review_id": review_id, "error": "missing_comment"})
        if decision == "rejected" and policy.get("require_comment_for_reject") and not metadata["comment"]:
            errors.append({"review_id": review_id, "error": "missing_reject_comment"})
        planned.append(
            {
                "review_id": review_id,
                "queue_token": item.get("queue_token", ""),
                "cycle_id": item.get("cycle_id", active_cycle_id),
                "item_type": item.get("item_type", ""),
                "source_id": item.get("source_id", ""),
                "claim_id": item.get("claim_id", ""),
                "conflict_id": item.get("conflict_id", ""),
                "decision": decision,
                "comment": metadata["comment"],
                "reviewer": metadata["reviewer"],
                "priority": metadata["priority"],
            }
        )
    if not queues:
        warnings.append({"warning": "no_matching_review_queues", "cycle_id": active_cycle_id, "queue_tokens": queue_tokens})
    return {
        "run_id": run_id,
        "event_type": "study_decision_file_validation",
        "valid": not errors,
        "decision_file": str(path),
        "cycle_id": active_cycle_id,
        "queue_tokens": queue_tokens or sorted({str(queue.get("queue_token", "")) for queue in queues if queue.get("queue_token")}),
        "policy": policy,
        "item_count": len(planned),
        "planned_decisions": planned,
        "errors": errors,
        "warnings": warnings,
    }


def _phase17a_apply_decision_file(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    reason: str = "",
    reviewer: str = "",
    dry_run: bool = True,
) -> dict[str, object]:
    validation = _phase17a_validate_decision_file(self, decision_file, cycle_id=cycle_id)
    run_id = f"study_decision_file_apply_{int(time.time() * 1000)}"
    if not validation.get("valid"):
        return {
            "run_id": run_id,
            "event_type": "study_decision_file_apply",
            "dry_run": dry_run,
            "applied": 0,
            "valid": False,
            "validation": validation,
            "errors": validation.get("errors", []),
            "queue_results": [],
        }
    by_queue: dict[str, list[dict[str, object]]] = {}
    for row in validation.get("planned_decisions", []) if isinstance(validation.get("planned_decisions", []), list) else []:
        if not isinstance(row, dict):
            continue
        by_queue.setdefault(str(row.get("queue_token", "")), []).append(row)
    queue_results = []
    applied = 0
    for token, rows in sorted(by_queue.items()):
        approve_ids = [str(row.get("review_id", "")) for row in rows if row.get("decision") == "approved"]
        reject_ids = [str(row.get("review_id", "")) for row in rows if row.get("decision") == "rejected"]
        reopen_ids = [str(row.get("review_id", "")) for row in rows if row.get("decision") == "pending"]
        result = self.decide_review_queue(
            queue_token=token,
            approve_review_ids=approve_ids,
            reject_review_ids=reject_ids,
            reopen_review_ids=reopen_ids,
            decision_file=Path(decision_file),
            reason=reason or str(validation.get("reason", "")) or "phase17a_decision_file_apply",
            dry_run=dry_run,
            cycle_id=str(cycle_id or validation.get("cycle_id", "")) or None,
        )
        queue_results.append(result)
        applied += len(result.get("decisions", [])) if isinstance(result.get("decisions", []), list) else 0
    row = {
        "event_type": "study_decision_file_apply",
        "phase": "phase17a",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": str(cycle_id or validation.get("cycle_id", "")),
        "decision_file": str(decision_file),
        "reviewer": reviewer or str((validation.get("planned_decisions", [{}]) or [{}])[0].get("reviewer", "")) if isinstance(validation.get("planned_decisions", []), list) and validation.get("planned_decisions") else reviewer,
        "reason": reason,
        "planned": int(validation.get("item_count", 0) or 0),
        "applied": 0 if dry_run else applied,
        "dry_run": dry_run,
        "validation_run_id": validation.get("run_id", ""),
        "queue_tokens": sorted(by_queue.keys()),
        "errors": [],
    }
    if not dry_run:
        _append_jsonl(_phase17a_decision_apply_index_path(self), row)
        if row["cycle_id"]:
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": str(row["cycle_id"]),
                    "cycle_event": "decision_file_apply",
                    "run_id": run_id,
                    "timestamp": row["timestamp"],
                    "projects": _ORIGINAL_PHASE17A_CYCLE_SUMMARY(self, str(row["cycle_id"])).get("projects", []),
                    "summary": row,
                },
            )
    return {
        "run_id": run_id,
        "event_type": "study_decision_file_apply",
        "dry_run": dry_run,
        "valid": True,
        "planned": int(validation.get("item_count", 0) or 0),
        "applied": 0 if dry_run else applied,
        "validation": validation,
        "queue_results": queue_results,
        "audit": row,
    }


def _phase17a_export_cycle_decision_file(
    self,
    cycle_id: str,
    queue_token: str | None = None,
    reviewer: str = "",
    reason: str = "",
    default_decision: str = "pending",
    dry_run: bool = True,
) -> dict[str, object]:
    base = _ORIGINAL_PHASE17A_EXPORT_DECISION_FILE(
        self,
        cycle_id=cycle_id,
        queue_token=queue_token,
        reviewer=reviewer,
        reason=reason,
        default_decision=default_decision,
        dry_run=True,
    )
    payload = dict(base.get("decision_file", {}) if isinstance(base.get("decision_file", {}), dict) else {})
    payload["version"] = "phase17a-1"
    payload["validation_policy"] = _phase17a_decision_policy(self)
    payload["instructions"] = (
        "Edit approve/reject/reopen lists, comments, reviewers and priorities. "
        "Validate with study-cycle --validate-decision-file before applying with --apply-decision-file --apply."
    )
    run_id = f"study_decision_file_{int(time.time() * 1000)}"
    payload["run_id"] = run_id
    path = _phase16b_decision_files_dir(self) / f"study_decisions_{cycle_id}_phase17a_{int(time.time() * 1000)}.json"
    index = {
        "event_type": "study_decision_file_export",
        "phase": "phase17a",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": cycle_id,
        "queue_token": queue_token or "",
        "path": str(path),
        "item_count": len(payload.get("items", [])) if isinstance(payload.get("items", []), list) else 0,
        "reviewer": reviewer,
        "dry_run": dry_run,
    }
    if not dry_run:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_jsonl(_phase16b_decision_file_index_path(self), index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "decision_file_export",
                "run_id": run_id,
                "timestamp": index["timestamp"],
                "projects": _ORIGINAL_PHASE17A_CYCLE_SUMMARY(self, cycle_id).get("projects", []),
                "summary": index,
            },
        )
    return {"run_id": run_id, "dry_run": dry_run, "applied": not dry_run, "path": str(path), "index": index, "decision_file": payload}


def _phase17a_merge_queries(*groups: list[dict[str, object]]) -> list[dict[str, object]]:
    merged: list[dict[str, object]] = []
    seen: set[str] = set()
    for group in groups:
        for query in group:
            if not isinstance(query, dict):
                continue
            key = str(query.get("query_id", "")) or str(query.get("query", ""))
            if not key or key in seen:
                continue
            seen.add(key)
            merged.append(query)
    return merged


def _phase17a_query_list_from_container(container: dict[str, object], project: str | None, domain: str | None, purpose: str) -> list[dict[str, object]]:
    queries: list[dict[str, object]] = []
    projects = container.get("projects", {}) if isinstance(container.get("projects", {}), dict) else {}
    domains = container.get("domains", {}) if isinstance(container.get("domains", {}), dict) else {}
    purposes = container.get("purposes", {}) if isinstance(container.get("purposes", {}), dict) else {}
    if project and isinstance(projects.get(project), dict):
        values = projects.get(project, {}).get(purpose, [])
        if isinstance(values, list):
            queries.extend(values)
    if domain and isinstance(domains.get(domain), dict):
        values = domains.get(domain, {}).get(purpose, [])
        if isinstance(values, list):
            queries.extend(values)
    values = purposes.get(purpose, [])
    if isinstance(values, list):
        queries.extend(values)
    return [query for query in queries if isinstance(query, dict)]


def _phase17a_load_query_sets(
    self,
    project: str | None = None,
    purpose: str | None = None,
    profile: str | None = None,
    domain: str | None = None,
) -> dict[str, object]:
    payload = read_json(_phase16b_query_sets_path(self), default={})
    if not isinstance(payload, dict):
        payload = {}
    if not purpose:
        base = _ORIGINAL_PHASE17A_LOAD_QUERY_SETS(self, project=project)
        base["profiles"] = sorted((payload.get("profiles", {}) if isinstance(payload.get("profiles", {}), dict) else {}).keys())
        base["domains"] = sorted((payload.get("domains", {}) if isinstance(payload.get("domains", {}), dict) else {}).keys())
        base["version"] = payload.get("version", base.get("version", "fallback"))
        return base
    base_queries = []
    if project:
        base = _ORIGINAL_PHASE17A_LOAD_QUERY_SETS(self, project=project, purpose=purpose)
        base_queries = base.get("queries", []) if isinstance(base.get("queries", []), list) else []
    domains = payload.get("domains", {}) if isinstance(payload.get("domains", {}), dict) else {}
    domain_queries = []
    if domain and isinstance(domains.get(domain), dict):
        values = domains.get(domain, {}).get(purpose, [])
        if isinstance(values, list):
            domain_queries = [query for query in values if isinstance(query, dict)]
    profiles = payload.get("profiles", {}) if isinstance(payload.get("profiles", {}), dict) else {}
    profile_queries = []
    if profile and isinstance(profiles.get(profile), dict):
        profile_queries = _phase17a_query_list_from_container(profiles.get(profile, {}), project, domain, purpose)
    queries = _phase17a_merge_queries(base_queries, domain_queries, profile_queries)
    return {
        "version": payload.get("version", "fallback"),
        "project": project or "",
        "domain": domain or "",
        "profile": profile or "",
        "purpose": purpose,
        "queries": queries,
        "query_count": len(queries),
        "sources": {
            "project": bool(base_queries),
            "domain": bool(domain_queries),
            "profile": bool(profile_queries),
        },
    }


def _phase17a_sample_query_history(
    self,
    project: str | None = None,
    purpose: str | None = None,
    since_seconds: float | None = None,
    max_queries: int = 5,
) -> list[dict[str, object]]:
    now = time.time()
    rows = list(iter_jsonl(_phase16a_project_query_history_path(self))) + list(iter_jsonl(_phase15b_query_history_path(self)))
    wanted_action = {
        "before_after_tombstone": "tombstone",
        "before_after_restore": "restore",
    }.get(str(purpose or ""), "")
    filtered = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if project and str(row.get("project_name", "")) != project:
            continue
        if wanted_action and str(row.get("action", "")) != wanted_action:
            continue
        if purpose == "retrieval_impact" and str(row.get("action_type", "")).startswith("retrieval_before_after"):
            continue
        timestamp = float(row.get("timestamp", 0.0) or 0.0)
        if since_seconds is not None and timestamp < now - float(since_seconds):
            continue
        query = str(row.get("query", "")).strip()
        if not query:
            continue
        filtered.append(row)
    filtered.sort(key=lambda row: float(row.get("timestamp", 0.0) or 0.0), reverse=True)
    sampled = []
    seen: set[str] = set()
    for row in filtered:
        query = str(row.get("query", ""))
        if query in seen:
            continue
        seen.add(query)
        sampled.append(
            {
                "query_id": f"history_{len(sampled) + 1}",
                "query": query,
                "action": row.get("action", "impact"),
                "before_after": str(row.get("action_type", "")).startswith("retrieval_before_after"),
                "sampled_from_history": True,
                "source_run_id": row.get("run_id", ""),
                "timestamp": row.get("timestamp", 0.0),
                "recorded_by": row.get("recorded_by", ""),
            }
        )
        if len(sampled) >= max(int(max_queries), 0):
            break
    return sampled


def _phase17a_run_query_set(
    self,
    memory_store=None,
    project: str | None = None,
    purpose: str = "retrieval_impact",
    cycle_id: str | None = None,
    action: str | None = None,
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
    profile: str | None = None,
    domain: str | None = None,
    sample_history: bool = False,
    sample_limit: int = 5,
    sample_since_seconds: float | None = None,
) -> dict[str, object]:
    query_set = _phase17a_load_query_sets(self, project=project, purpose=purpose, profile=profile, domain=domain)
    queries = list(query_set.get("queries", []) if isinstance(query_set.get("queries", []), list) else [])
    sampled_queries = _phase17a_sample_query_history(
        self,
        project=project,
        purpose=purpose,
        since_seconds=sample_since_seconds,
        max_queries=sample_limit,
    ) if sample_history else []
    queries = _phase17a_merge_queries(queries, sampled_queries)
    results = []
    for query in queries:
        query_text = str(query.get("query", ""))
        query_action = action or str(query.get("action", "")) or ("restore" if purpose == "before_after_restore" else "tombstone")
        before_after = bool(query.get("before_after", False)) or purpose in {"before_after_tombstone", "before_after_restore", "cycle_audit"}
        audit = _ORIGINAL_PHASE17A_RETRIEVAL_IMPACT(
            self,
            memory_store=memory_store,
            project=project,
            query=query_text,
            cycle_id=cycle_id,
            before_after=before_after,
            action=query_action,
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
        )
        results.append(
            {
                "query_id": query.get("query_id", ""),
                "purpose": purpose,
                "profile": profile or "",
                "domain": domain or "",
                "action": query_action,
                "query": query_text,
                "sampled_from_history": bool(query.get("sampled_from_history", False)),
                "risk_preview": audit.get("risk_preview", {}),
                "delta": audit.get("delta", {}),
                "audit": audit,
            }
        )
    run_id = f"study_query_set_run_{int(time.time() * 1000)}"
    row = {
        "event_type": "study_query_set_run",
        "phase": "phase17a",
        "run_id": run_id,
        "timestamp": time.time(),
        "project_name": project or "",
        "domain": domain or "",
        "profile": profile or "",
        "purpose": purpose,
        "cycle_id": cycle_id or "",
        "query_count": len(results),
        "sampled_query_count": len([result for result in results if result.get("sampled_from_history")]),
        "recorded_by": recorded_by,
        "dry_run": dry_run,
    }
    if not dry_run:
        _append_jsonl(_phase17a_query_set_run_path(self), row)
        if cycle_id:
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle_id,
                    "cycle_event": "query_set_run",
                    "run_id": run_id,
                    "timestamp": row["timestamp"],
                    "projects": [project] if project else [],
                    "summary": row,
                },
            )
    return {
        "version": query_set.get("version", "fallback"),
        "run_id": run_id,
        "project": project or "",
        "domain": domain or "",
        "profile": profile or "",
        "purpose": purpose,
        "cycle_id": cycle_id or "",
        "dry_run": dry_run,
        "query_count": len(results),
        "sampled_queries": sampled_queries,
        "results": results,
        "query_set": query_set,
        "summary": {
            "high_risk": sum(1 for row_result in results if isinstance(row_result.get("risk_preview", {}), dict) and row_result.get("risk_preview", {}).get("risk_level") == "high"),
            "recorded": bool(record_query and not dry_run),
            "sampled_query_count": len(sampled_queries),
        },
        "audit": row,
    }


def _phase17a_retrieval_impact_audit(
    self,
    memory_store=None,
    project=None,
    queue_token=None,
    source_id=None,
    claim_id=None,
    memory_id=None,
    query: str = "",
    cycle_id: str | None = None,
    before_after: bool = False,
    action: str = "tombstone",
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
    query_set: bool = False,
    query_purpose: str = "retrieval_impact",
    query_profile: str | None = None,
    domain: str | None = None,
    sample_history: bool = False,
    sample_limit: int = 5,
    sample_since_seconds: float | None = None,
):
    if query_set:
        return _phase17a_run_query_set(
            self,
            memory_store=memory_store,
            project=project,
            purpose=query_purpose,
            cycle_id=cycle_id,
            action=action,
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
            profile=query_profile,
            domain=domain,
            sample_history=sample_history,
            sample_limit=sample_limit,
            sample_since_seconds=sample_since_seconds,
        )
    return _ORIGINAL_PHASE17A_RETRIEVAL_IMPACT(
        self,
        memory_store=memory_store,
        project=project,
        queue_token=queue_token,
        source_id=source_id,
        claim_id=claim_id,
        memory_id=memory_id,
        query=query,
        cycle_id=cycle_id,
        before_after=before_after,
        action=action,
        record_query=record_query,
        recorded_by=recorded_by,
        dry_run=dry_run,
    )


def _phase17a_cleanup_impact_preview(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    min_age_hours: float | None = None,
) -> dict[str, object]:
    preview = _ORIGINAL_PHASE17A_CLEANUP_BUDGET_OVERRIDES(
        self,
        cycle_id=cycle_id,
        project_name=project_name,
        dry_run=True,
        min_age_hours=min_age_hours,
    )
    targets = preview.get("cleaned", []) if isinstance(preview.get("cleaned", []), list) else []
    projects = sorted({str(row.get("project_name", "")) for row in targets if row.get("project_name")})
    cycles = sorted({str(row.get("cycle_id", "")) for row in targets if row.get("cycle_id")})
    planned = len(targets)
    return {
        "planned_cleaned": planned,
        "affected_projects": projects,
        "affected_cycles": cycles,
        "override_ids": [row.get("cleaned_override_id", row.get("override_id", "")) for row in targets],
        "operational_risk": "high" if planned > 5 or len(cycles) > 2 else "medium" if planned else "low",
        "filters": {"cycle_id": cycle_id or "", "project_name": project_name or "", "min_age_hours": min_age_hours},
    }


def _phase17a_cleanup_budget_overrides(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    reason: str = "",
    requester: str = "",
    dry_run: bool = True,
    min_age_hours: float | None = None,
) -> dict[str, object]:
    impact = _phase17a_cleanup_impact_preview(self, cycle_id=cycle_id, project_name=project_name, min_age_hours=min_age_hours)
    result = _ORIGINAL_PHASE17A_CLEANUP_BUDGET_OVERRIDES(
        self,
        cycle_id=cycle_id,
        project_name=project_name,
        reason=reason,
        requester=requester,
        dry_run=dry_run,
        min_age_hours=min_age_hours,
    )
    result["impact_preview"] = impact
    result["assisted_cleanup"] = True
    return result


def _phase17a_grouped_diff(diff: dict[str, object]) -> dict[str, object]:
    decisions = diff.get("decisions_changed", []) if isinstance(diff.get("decisions_changed", []), list) else []
    grouped = {
        "by_source": {},
        "by_reviewer": {},
        "by_priority": {},
        "by_state": {},
    }
    for source_id in diff.get("sources_added", []) if isinstance(diff.get("sources_added", []), list) else []:
        grouped["by_source"].setdefault(str(source_id), {"sources_added": 0, "claims_added": 0, "decision_changes": 0})
        grouped["by_source"][str(source_id)]["sources_added"] += 1
    for claim_id in diff.get("claims_added", []) if isinstance(diff.get("claims_added", []), list) else []:
        grouped["by_source"].setdefault("unknown", {"sources_added": 0, "claims_added": 0, "decision_changes": 0})
        grouped["by_source"]["unknown"]["claims_added"] += 1
    for row in decisions:
        if not isinstance(row, dict):
            continue
        reviewer = str(row.get("reviewer_b", row.get("reviewer_a", "")) or "unknown")
        priority = str(row.get("priority_b", row.get("priority_a", "")) or "normal")
        state = str(row.get("decision_b", row.get("decision_a", "")) or "unknown")
        source = str(row.get("source_id", "") or "unknown")
        grouped["by_reviewer"][reviewer] = int(grouped["by_reviewer"].get(reviewer, 0)) + 1
        grouped["by_priority"][priority] = int(grouped["by_priority"].get(priority, 0)) + 1
        grouped["by_state"][state] = int(grouped["by_state"].get(state, 0)) + 1
        grouped["by_source"].setdefault(source, {"sources_added": 0, "claims_added": 0, "decision_changes": 0})
        grouped["by_source"][source]["decision_changes"] += 1
    return grouped


def _phase17a_format_grouped_diff(diff: dict[str, object], grouped: dict[str, object]) -> str:
    lines = [
        "## Grouped Claim/Source Diff",
        f"- Cycles: `{diff.get('cycle_id_a', '')}` -> `{diff.get('cycle_id_b', '')}`",
        f"- Sources added/removed: `{len(diff.get('sources_added', []) if isinstance(diff.get('sources_added', []), list) else [])}` / `{len(diff.get('sources_removed', []) if isinstance(diff.get('sources_removed', []), list) else [])}`",
        f"- Claims added/removed: `{len(diff.get('claims_added', []) if isinstance(diff.get('claims_added', []), list) else [])}` / `{len(diff.get('claims_removed', []) if isinstance(diff.get('claims_removed', []), list) else [])}`",
        f"- Decision changes: `{len(diff.get('decisions_changed', []) if isinstance(diff.get('decisions_changed', []), list) else [])}`",
        "",
        "### By Reviewer",
    ]
    reviewers = grouped.get("by_reviewer", {}) if isinstance(grouped.get("by_reviewer", {}), dict) else {}
    lines.extend([f"- `{key}`: {value}" for key, value in sorted(reviewers.items())] or ["- none"])
    lines.append("")
    lines.append("### By Priority")
    priorities = grouped.get("by_priority", {}) if isinstance(grouped.get("by_priority", {}), dict) else {}
    lines.extend([f"- `{key}`: {value}" for key, value in sorted(priorities.items())] or ["- none"])
    lines.append("")
    lines.append("### By State")
    states = grouped.get("by_state", {}) if isinstance(grouped.get("by_state", {}), dict) else {}
    lines.extend([f"- `{key}`: {value}" for key, value in sorted(states.items())] or ["- none"])
    return "\n".join(lines).strip()


def _phase17a_compare_cycles(
    self,
    cycle_id_a: str,
    cycle_id_b: str,
    reviewer: str | None = None,
    priority: str | None = None,
    project: str | None = None,
    source_kind: str | None = None,
    claim_state: str | None = None,
    grouped: bool = False,
    export_markdown: bool = False,
    dry_run: bool = True,
) -> dict[str, object]:
    base = _ORIGINAL_PHASE17A_COMPARE_CYCLES(
        self,
        cycle_id_a,
        cycle_id_b,
        reviewer=reviewer,
        priority=priority,
        project=project,
        source_kind=source_kind,
        claim_state=claim_state,
    )
    human_diff = base.get("human_diff", {}) if isinstance(base.get("human_diff", {}), dict) else {}
    grouped_diff = _phase17a_grouped_diff(human_diff)
    markdown = _phase17a_format_grouped_diff(human_diff, grouped_diff)
    base["grouped_human_diff"] = {"grouped": grouped_diff, "markdown": markdown}
    if grouped:
        base["report"] = str(base.get("report", "")).rstrip() + "\n\n" + markdown + "\n"
    if export_markdown:
        run_id = f"study_grouped_diff_{int(time.time() * 1000)}"
        path = _phase17a_grouped_diff_dir(self) / f"grouped_diff_{cycle_id_a}_to_{cycle_id_b}_{int(time.time() * 1000)}.md"
        index = {
            "event_type": "study_grouped_diff_export",
            "phase": "phase17a",
            "run_id": run_id,
            "timestamp": time.time(),
            "cycle_id_a": cycle_id_a,
            "cycle_id_b": cycle_id_b,
            "path": str(path),
            "filters": human_diff.get("filters", {}),
            "dry_run": dry_run,
        }
        if not dry_run:
            path.write_text(markdown, encoding="utf-8")
            _append_jsonl(_phase17a_grouped_diff_index_path(self), index)
        base["grouped_human_diff"]["export"] = {"path": str(path), "index": index, "applied": not dry_run}
    return base


def _phase17a_history_window(
    self,
    kinds: list[str] | None = None,
    cycle_id: str | None = None,
    project: str | None = None,
    reviewer: str | None = None,
    since_seconds: float | None = None,
    limit: int = 20,
) -> dict[str, object]:
    wanted = {str(kind) for kind in (kinds or []) if str(kind)}
    now = time.time()
    sources = [
        ("bypass", _phase16a_guardrail_path(self)),
        ("cleanup", _phase15b_overrides_path(self)),
        ("decision_file_apply", _phase17a_decision_apply_index_path(self)),
        ("query_set_run", _phase17a_query_set_run_path(self)),
    ]
    rows = []
    for kind, path in sources:
        if wanted and kind not in wanted:
            continue
        for row in iter_jsonl(path):
            if kind == "cleanup" and row.get("event_type") != "study_budget_override_cleanup":
                continue
            if cycle_id and str(row.get("cycle_id", "")) != cycle_id:
                continue
            projects = {str(row.get("project_name", ""))}
            projects.update(str(item) for item in row.get("projects", []) if isinstance(row.get("projects", []), list))
            if project and project not in projects:
                continue
            actors = {str(row.get("reviewer", "")), str(row.get("requester", "")), str(row.get("recorded_by", ""))}
            if reviewer and reviewer not in actors:
                continue
            timestamp = float(row.get("timestamp", 0.0) or 0.0)
            if since_seconds is not None and timestamp < now - float(since_seconds):
                continue
            item = dict(row)
            item["history_kind"] = kind
            rows.append(item)
    rows.sort(key=lambda row: float(row.get("timestamp", 0.0) or 0.0), reverse=True)
    return {
        "event_type": "study_governance_history_window",
        "filters": {
            "kinds": sorted(wanted),
            "cycle_id": cycle_id or "",
            "project": project or "",
            "reviewer": reviewer or "",
            "since_seconds": since_seconds,
        },
        "count": len(rows[:limit]),
        "rows": rows[:limit],
    }


def _phase17a_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE17A_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    base["decision_file_applications"] = [
        row for row in iter_jsonl(_phase17a_decision_apply_index_path(self))
        if str(row.get("cycle_id", "")) == cycle_id
    ]
    base["query_set_runs"] = [
        row for row in iter_jsonl(_phase17a_query_set_run_path(self))
        if str(row.get("cycle_id", "")) == cycle_id
    ]
    base["cleanup_impact_preview"] = _phase17a_cleanup_impact_preview(self, cycle_id=cycle_id)
    base["history_window_preview"] = _phase17a_history_window(self, cycle_id=cycle_id, limit=8)
    return base


def _phase17a_inspect(
    self,
    *args,
    include_history_window=False,
    history_kinds=None,
    history_since_seconds=None,
    query_profile=None,
    grouped_diff=False,
    **kwargs,
):
    payload = _ORIGINAL_PHASE17A_INSPECT(self, *args, **kwargs)
    cycle_id = kwargs.get("cycle_id")
    cycle_id_b = kwargs.get("cycle_id_b")
    project = kwargs.get("project")
    if kwargs.get("include_cycle_summary") and cycle_id:
        payload["cycle_summary"] = _phase17a_cycle_summary(self, str(cycle_id), memory_store=kwargs.get("memory_store"))
    if payload.get("canonical_query_sets") is not None:
        payload["canonical_query_sets"] = _phase17a_load_query_sets(self, project=project, profile=query_profile)
    if payload.get("override_cleanup_preview") is not None:
        payload["override_cleanup_preview"]["impact_preview"] = _phase17a_cleanup_impact_preview(
            self,
            cycle_id=str(cycle_id) if cycle_id else None,
            project_name=project,
            min_age_hours=kwargs.get("cleanup_min_age_hours"),
        )
    if kwargs.get("include_claim_source_diff") and cycle_id and cycle_id_b and grouped_diff:
        human = payload.get("claim_source_human_diff", {}) if isinstance(payload.get("claim_source_human_diff", {}), dict) else {}
        grouped = _phase17a_grouped_diff(human)
        payload["grouped_claim_source_diff"] = {"grouped": grouped, "markdown": _phase17a_format_grouped_diff(human, grouped)}
    if include_history_window:
        payload["governance_history_window"] = _phase17a_history_window(
            self,
            kinds=history_kinds,
            cycle_id=str(cycle_id) if cycle_id else None,
            project=project,
            reviewer=kwargs.get("diff_reviewer"),
            since_seconds=history_since_seconds,
            limit=int(kwargs.get("limit", 20) or 20),
        )
    return payload


def _phase17a_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE17A_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    summary = _phase17a_cycle_summary(self, cycle_id)
    cleanup = summary.get("cleanup_impact_preview", {}) if isinstance(summary.get("cleanup_impact_preview", {}), dict) else {}
    query_runs = summary.get("query_set_runs", []) if isinstance(summary.get("query_set_runs", []), list) else []
    decision_apps = summary.get("decision_file_applications", []) if isinstance(summary.get("decision_file_applications", []), list) else []
    extra = [
        "",
        "## PHASE 17A Round-Trip Governance",
        "### Decision File Applications",
    ]
    if decision_apps:
        for row in decision_apps[:8]:
            extra.append(f"- `{row.get('run_id', '')}` planned={row.get('planned', 0)} applied={row.get('applied', 0)} reviewer={row.get('reviewer', '')}")
    else:
        extra.append("- none")
    extra.extend(["", "### Cleanup Impact Preview"])
    extra.append(f"- Planned cleaned: `{cleanup.get('planned_cleaned', 0)}`")
    extra.append(f"- Operational risk: `{cleanup.get('operational_risk', 'low')}`")
    extra.extend(["", "### Query Set Runs"])
    if query_runs:
        for row in query_runs[:8]:
            extra.append(f"- `{row.get('run_id', '')}` profile={row.get('profile', '') or 'default'} purpose={row.get('purpose', '')} queries={row.get('query_count', 0)}")
    else:
        extra.append("- none")
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["summary"] = summary
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["phase"] = "phase17a"
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": summary.get("projects", []),
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    return base


StudyEngine.cycle_summary = _phase17a_cycle_summary
StudyEngine.cleanup_budget_overrides = _phase17a_cleanup_budget_overrides
StudyEngine.retrieval_impact_audit = _phase17a_retrieval_impact_audit
StudyEngine.inspect = _phase17a_inspect
StudyEngine.compare_cycles = _phase17a_compare_cycles
StudyEngine.export_cycle_report = _phase17a_export_cycle_report
StudyEngine.load_query_sets = _phase17a_load_query_sets
StudyEngine.run_query_set = _phase17a_run_query_set
StudyEngine.export_cycle_decision_file = _phase17a_export_cycle_decision_file
StudyEngine.validate_decision_file = _phase17a_validate_decision_file
StudyEngine.apply_decision_file = _phase17a_apply_decision_file
StudyEngine.governance_history_window = _phase17a_history_window


# --- PHASE 17B extensions -------------------------------------------------

_ORIGINAL_PHASE17B_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE17B_CLEANUP_BUDGET_OVERRIDES = StudyEngine.cleanup_budget_overrides
_ORIGINAL_PHASE17B_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE17B_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE17B_COMPARE_CYCLES = StudyEngine.compare_cycles
_ORIGINAL_PHASE17B_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE17B_LOAD_QUERY_SETS = StudyEngine.load_query_sets
_ORIGINAL_PHASE17B_RUN_QUERY_SET = StudyEngine.run_query_set
_ORIGINAL_PHASE17B_VALIDATE_DECISION_FILE = StudyEngine.validate_decision_file
_ORIGINAL_PHASE17B_APPLY_DECISION_FILE = StudyEngine.apply_decision_file
_ORIGINAL_PHASE17B_HISTORY_WINDOW = StudyEngine.governance_history_window


def _phase17b_cleanup_batch_path(self) -> Path:
    path = self.runtime / "study_override_cleanup_batches.jsonl"
    if not path.exists():
        path.write_text("", encoding="utf-8")
    return path


def _phase17b_cleanup_report_dir(self) -> Path:
    path = self.runtime / "study_override_cleanup_reports"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _phase17b_decision_error_hint(error: dict[str, object], known_ids: list[str], allowed_states: list[str]) -> dict[str, object]:
    import difflib

    review_id = str(error.get("review_id", ""))
    code = str(error.get("error", ""))
    hint: dict[str, object] = dict(error)
    if code == "unknown_review_id":
        matches = difflib.get_close_matches(review_id, known_ids, n=1, cutoff=0.45)
        hint["hint"] = "Use an existing review_id from the target cycle or remove this item."
        if matches:
            hint["suggested_review_id"] = matches[0]
    elif code == "conflicting_decisions":
        hint["hint"] = "Keep the item in only one of approve, reject or reopen, or set one explicit item decision."
    elif code == "duplicate_review_id":
        hint["hint"] = "Keep one decision entry for this review_id; remove duplicate list/item entries."
    elif code == "missing_reviewer":
        hint["hint"] = "Set top-level reviewer, reviewers[review_id], or reviewer on the item."
    elif code in {"missing_comment", "missing_reject_comment"}:
        hint["hint"] = "Add comments[review_id] or item.comment before applying."
    elif code == "invalid_state":
        hint["hint"] = "Use one of the configured allowed decision states."
        hint["allowed_states"] = allowed_states
    else:
        hint["hint"] = "Review the item and regenerate or edit the decision file."
    return hint


def _phase17b_payload_item(payload: dict[str, object], review_id: str) -> dict[str, object]:
    for item in payload.get("items", []) if isinstance(payload.get("items", []), list) else []:
        if isinstance(item, dict) and str(item.get("review_id", "")) == review_id:
            return item
    return {}


def _phase17b_select_action_ids(
    action_ids: list[str],
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
) -> tuple[list[str], dict[str, object]]:
    ordered = [item for item in action_ids if item]
    selected: list[str] = []
    reasons: list[str] = []

    def add(value: str) -> None:
        if value and value not in selected:
            selected.append(value)

    if block_size and int(block_size) > 0:
        index = max(int(block_index or 1), 1)
        start = (index - 1) * int(block_size)
        end = start + int(block_size)
        for value in ordered[start:end]:
            add(value)
        reasons.append(f"block:{index}/{block_size}")

    for raw in ranges or []:
        value = str(raw).strip()
        if not value:
            continue
        if "-" in value and all(part.strip().isdigit() for part in value.split("-", 1)):
            left, right = [max(int(part.strip()), 1) for part in value.split("-", 1)]
            if right < left:
                left, right = right, left
            for value_id in ordered[left - 1:right]:
                add(value_id)
            reasons.append(f"range:{value}")
        elif ":" in value:
            left, right = [part.strip() for part in value.split(":", 1)]
            if left in ordered and right in ordered:
                left_index = ordered.index(left)
                right_index = ordered.index(right)
                if right_index < left_index:
                    left_index, right_index = right_index, left_index
                for value_id in ordered[left_index:right_index + 1]:
                    add(value_id)
                reasons.append(f"id_range:{value}")
        elif value in ordered:
            add(value)
            reasons.append(f"id:{value}")

    for value in review_ids or []:
        add(str(value))
    if review_ids:
        reasons.append("explicit_review_ids")

    if not reasons:
        selected = list(ordered)
        reasons.append("full")

    if max_items is not None and int(max_items) >= 0:
        selected = selected[:int(max_items)]
        reasons.append(f"max_items:{int(max_items)}")

    return selected, {
        "mode": "incremental" if reasons != ["full"] else "full",
        "selectors": reasons,
        "total_action_count": len(ordered),
        "selected_count": len(selected),
        "block_size": block_size,
        "block_index": block_index,
        "ranges": list(ranges or []),
        "review_ids": list(review_ids or []),
        "max_items": max_items,
    }


def _phase17b_validate_decision_file(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
    include_hints: bool = True,
) -> dict[str, object]:
    path = Path(decision_file)
    run_id = f"study_decision_file_validate_{int(time.time() * 1000)}"
    payload = read_json(path, default={})
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    if not isinstance(payload, dict):
        return {
            "run_id": run_id,
            "event_type": "study_decision_file_validation",
            "phase": "phase17b",
            "valid": False,
            "decision_file": str(path),
            "errors": [{"review_id": "", "error": "invalid_json_payload"}],
            "warnings": [],
            "planned_decisions": [],
            "correction_hints": [{"review_id": "", "error": "invalid_json_payload", "hint": "Use a JSON object decision file."}],
        }

    active_cycle_id = str(cycle_id or payload.get("cycle_id", "") or "")
    queue_tokens = _phase17a_string_list(payload.get("queue_tokens", []))
    queues = _phase17a_cycle_queues(self, cycle_id=active_cycle_id, queue_tokens=queue_tokens)
    items = _phase17a_queue_item_index(queues)
    known_ids = sorted(items.keys())
    actions, action_errors = _phase17a_collect_decision_actions(payload)
    action_ids = [str(action.get("review_id", "")) for action in actions if action.get("review_id")]
    selected_ids, incremental = _phase17b_select_action_ids(
        action_ids,
        block_size=block_size,
        block_index=block_index,
        ranges=ranges,
        review_ids=review_ids,
        max_items=max_items,
    )
    selected_set = set(selected_ids)
    filtered_actions = [action for action in actions if str(action.get("review_id", "")) in selected_set]
    errors.extend([row for row in action_errors if not selected_set or str(row.get("review_id", "")) in selected_set])

    policy = _phase17a_decision_policy(self)
    allowed_states = [str(item) for item in policy.get("allowed_states", ["approved", "rejected", "pending"]) if str(item)]
    allowed_set = set(allowed_states)
    by_review: dict[str, list[dict[str, str]]] = {}
    for action in filtered_actions:
        by_review.setdefault(action["review_id"], []).append(action)

    planned: list[dict[str, object]] = []
    for review_id in selected_ids:
        review_actions = by_review.get(review_id, [])
        if not review_actions:
            warnings.append({"review_id": review_id, "warning": "selected_review_id_has_no_decision"})
            continue
        decisions = {row["decision"] for row in review_actions}
        if any(decision not in allowed_set for decision in decisions):
            errors.append({"review_id": review_id, "error": "invalid_state", "states": sorted(decisions)})
            continue
        if len(decisions) > 1:
            errors.append({"review_id": review_id, "error": "conflicting_decisions", "states": sorted(decisions)})
            continue
        if len(review_actions) > 1:
            errors.append({"review_id": review_id, "error": "duplicate_review_id", "sources": [row["source"] for row in review_actions]})
        if review_id not in items:
            errors.append({"review_id": review_id, "error": "unknown_review_id"})
            continue
        decision = next(iter(decisions)) if decisions else ""
        queue_item = items[review_id]
        payload_item = _phase17b_payload_item(payload, review_id)
        metadata = _phase17a_decision_metadata(payload, payload_item or queue_item, review_id)
        if policy.get("require_reviewer") and not metadata["reviewer"]:
            errors.append({"review_id": review_id, "error": "missing_reviewer"})
        if policy.get("require_comment_for_apply") and not metadata["comment"]:
            errors.append({"review_id": review_id, "error": "missing_comment"})
        if decision == "rejected" and policy.get("require_comment_for_reject") and not metadata["comment"]:
            errors.append({"review_id": review_id, "error": "missing_reject_comment"})
        planned.append(
            {
                "review_id": review_id,
                "queue_token": queue_item.get("queue_token", ""),
                "cycle_id": queue_item.get("cycle_id", active_cycle_id),
                "item_type": queue_item.get("item_type", ""),
                "source_id": queue_item.get("source_id", ""),
                "claim_id": queue_item.get("claim_id", ""),
                "conflict_id": queue_item.get("conflict_id", ""),
                "decision": decision,
                "comment": metadata["comment"],
                "reviewer": metadata["reviewer"],
                "priority": metadata["priority"],
            }
        )

    if not queues:
        warnings.append({"warning": "no_matching_review_queues", "cycle_id": active_cycle_id, "queue_tokens": queue_tokens})

    hints = [_phase17b_decision_error_hint(error, known_ids, allowed_states) for error in errors] if include_hints else []
    errors_by_item: dict[str, list[dict[str, object]]] = {}
    for error in errors:
        errors_by_item.setdefault(str(error.get("review_id", "")), []).append(error)
    return {
        "run_id": run_id,
        "event_type": "study_decision_file_validation",
        "phase": "phase17b",
        "valid": not errors,
        "valid_subset": not errors,
        "decision_file": str(path),
        "cycle_id": active_cycle_id,
        "queue_tokens": queue_tokens or sorted({str(queue.get("queue_token", "")) for queue in queues if queue.get("queue_token")}),
        "policy": policy,
        "item_count": len(planned),
        "planned_decisions": planned,
        "errors": errors,
        "errors_by_item": errors_by_item,
        "warnings": warnings,
        "incremental": incremental,
        "correction_hints": hints,
    }


def _phase17b_apply_decision_file(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    reason: str = "",
    reviewer: str = "",
    dry_run: bool = True,
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
) -> dict[str, object]:
    validation = _phase17b_validate_decision_file(
        self,
        decision_file,
        cycle_id=cycle_id,
        block_size=block_size,
        block_index=block_index,
        ranges=ranges,
        review_ids=review_ids,
        max_items=max_items,
    )
    run_id = f"study_decision_file_apply_{int(time.time() * 1000)}"
    if not validation.get("valid"):
        return {
            "run_id": run_id,
            "event_type": "study_decision_file_apply",
            "phase": "phase17b",
            "dry_run": dry_run,
            "applied": 0,
            "valid": False,
            "validation": validation,
            "errors": validation.get("errors", []),
            "correction_hints": validation.get("correction_hints", []),
            "queue_results": [],
        }
    by_queue: dict[str, list[dict[str, object]]] = {}
    for row in validation.get("planned_decisions", []) if isinstance(validation.get("planned_decisions", []), list) else []:
        if isinstance(row, dict):
            by_queue.setdefault(str(row.get("queue_token", "")), []).append(row)
    queue_results = []
    applied = 0
    for token, rows in sorted(by_queue.items()):
        now = time.time()
        queue = self._latest_queue(token)
        decisions = [
            StudyReviewDecision(
                queue_token=token,
                review_id=str(row.get("review_id", "")),
                item_type=str(row.get("item_type", "")),
                decision=str(row.get("decision", "")),
                reason=reason or "phase17b_decision_file_apply",
                run_id=run_id,
                timestamp=now,
                source_id=str(row.get("source_id", "")),
                claim_id=str(row.get("claim_id", "")),
                conflict_id=str(row.get("conflict_id", "")),
                comment=str(row.get("comment", "")),
                reviewer=str(row.get("reviewer", "")),
                priority=str(row.get("priority", "")),
            )
            for row in rows
        ]
        existing = _decisions_for_queue(list(iter_jsonl(self.review_decisions_path)), token)
        projected = existing + [decision.to_dict() for decision in decisions]
        queue_view = _queue_with_decisions(queue, projected) if isinstance(queue, dict) else {}
        if not dry_run:
            for decision in decisions:
                _append_jsonl(self.review_decisions_path, decision.to_dict())
            _append_jsonl(
                self.history_path,
                {
                    "event_type": "study_review_decision",
                    "run_id": run_id,
                    "queue_token": token,
                    "timestamp": now,
                    "decisions": [decision.to_dict() for decision in decisions],
                    "approved": queue_view.get("approved", 0),
                    "rejected": queue_view.get("rejected", 0),
                    "pending": queue_view.get("pending", 0),
                    "cycle_id": str(cycle_id or validation.get("cycle_id", "")),
                    "source": "decision_file",
                },
            )
        result = {
            "run_id": run_id,
            "queue_token": token,
            "dry_run": dry_run,
            "found": bool(queue),
            "decisions": [decision.to_dict() | {"cycle_id": str(cycle_id or validation.get("cycle_id", ""))} for decision in decisions],
            "queue": queue_view,
            "cycle_id": str(cycle_id or validation.get("cycle_id", "")),
            "budget_summary": queue.get("budget_summary", {}) if isinstance(queue, dict) else {},
        }
        queue_results.append(result)
        applied += len(result.get("decisions", [])) if isinstance(result.get("decisions", []), list) else 0
    row = {
        "event_type": "study_decision_file_apply",
        "phase": "phase17b",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": str(cycle_id or validation.get("cycle_id", "")),
        "decision_file": str(decision_file),
        "reviewer": reviewer or str((validation.get("planned_decisions", [{}]) or [{}])[0].get("reviewer", "")) if isinstance(validation.get("planned_decisions", []), list) and validation.get("planned_decisions") else reviewer,
        "reason": reason,
        "planned": int(validation.get("item_count", 0) or 0),
        "applied": 0 if dry_run else applied,
        "dry_run": dry_run,
        "validation_run_id": validation.get("run_id", ""),
        "incremental": validation.get("incremental", {}),
        "queue_tokens": sorted(by_queue.keys()),
        "errors": [],
    }
    if not dry_run:
        _append_jsonl(_phase17a_decision_apply_index_path(self), row)
        if row["cycle_id"]:
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": str(row["cycle_id"]),
                    "cycle_event": "decision_file_apply",
                    "run_id": run_id,
                    "timestamp": row["timestamp"],
                    "projects": _ORIGINAL_PHASE17B_CYCLE_SUMMARY(self, str(row["cycle_id"])).get("projects", []),
                    "summary": row,
                },
            )
    return {
        "run_id": run_id,
        "event_type": "study_decision_file_apply",
        "phase": "phase17b",
        "dry_run": dry_run,
        "valid": True,
        "planned": int(validation.get("item_count", 0) or 0),
        "applied": 0 if dry_run else applied,
        "validation": validation,
        "queue_results": queue_results,
        "audit": row,
    }


def _phase17b_raw_query_sets(self) -> dict[str, object]:
    payload = read_json(_phase16b_query_sets_path(self), default={})
    return payload if isinstance(payload, dict) else {}


def _phase17b_profile_queries(
    payload: dict[str, object],
    profile_name: str,
    project: str | None,
    domain: str | None,
    purpose: str,
    seen: set[str] | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    seen = seen or set()
    profiles = payload.get("profiles", {}) if isinstance(payload.get("profiles", {}), dict) else {}
    profile = profiles.get(profile_name, {}) if isinstance(profiles.get(profile_name, {}), dict) else {}
    if profile_name in seen:
        return [], [{"profile": profile_name, "status": "already_resolved", "added": 0}]
    if not profile:
        return [], [{"profile": profile_name, "status": "missing", "added": 0}]
    seen.add(profile_name)
    queries: list[dict[str, object]] = []
    audit: list[dict[str, object]] = []
    parents = profile.get("extends", [])
    if isinstance(parents, str):
        parents = [parents]
    for parent in parents if isinstance(parents, list) else []:
        parent_queries, parent_audit = _phase17b_profile_queries(payload, str(parent), project, domain, purpose, seen)
        queries = _phase17a_merge_queries(queries, parent_queries)
        audit.extend(parent_audit)
    direct = _phase17a_query_list_from_container(profile, project, domain, purpose)
    before = len(queries)
    queries = _phase17a_merge_queries(queries, direct)
    audit.append(
        {
            "profile": profile_name,
            "extends": [str(parent) for parent in parents] if isinstance(parents, list) else [],
            "added": len(queries) - before,
            "description": str(profile.get("description", "")),
        }
    )
    return queries, audit


def _phase17b_load_query_sets(
    self,
    project: str | None = None,
    purpose: str | None = None,
    profile: str | None = None,
    domain: str | None = None,
) -> dict[str, object]:
    payload = _phase17b_raw_query_sets(self)
    if not profile or not purpose:
        base = _ORIGINAL_PHASE17B_LOAD_QUERY_SETS(self, project=project, purpose=purpose, profile=profile, domain=domain)
        base["inheritance_supported"] = True
        return base
    base = _ORIGINAL_PHASE17B_LOAD_QUERY_SETS(self, project=project, purpose=purpose, profile=None, domain=domain)
    base_queries = base.get("queries", []) if isinstance(base.get("queries", []), list) else []
    profile_queries, inheritance = _phase17b_profile_queries(payload, profile, project, domain, purpose)
    queries = _phase17a_merge_queries(base_queries, profile_queries)
    return {
        "version": payload.get("version", base.get("version", "fallback")),
        "project": project or "",
        "domain": domain or "",
        "profile": profile or "",
        "purpose": purpose,
        "queries": queries,
        "query_count": len(queries),
        "sources": {
            "base": bool(base_queries),
            "profile": bool(profile_queries),
            "inheritance": bool(inheritance),
        },
        "inheritance_audit": inheritance,
        "resolved_overrides": {
            "global": bool((payload.get("purposes", {}) if isinstance(payload.get("purposes", {}), dict) else {}).get(purpose, [])),
            "domain": bool(domain),
            "project": bool(project),
            "profile": profile or "",
        },
    }


def _phase17b_query_purpose(row: dict[str, object]) -> str:
    action = str(row.get("action", "") or row.get("action_type", ""))
    if "restore" in action:
        return "before_after_restore"
    if "tombstone" in action:
        return "before_after_tombstone"
    if "cycle" in action:
        return "cycle_audit"
    return "retrieval_impact"


def _phase17b_sample_query_history(
    self,
    project: str | None = None,
    purpose: str | None = None,
    since_seconds: float | None = None,
    max_queries: int = 5,
    balance_history: bool = False,
    balance_by: list[str] | None = None,
    max_per_bucket: int = 2,
    recent_ratio: float = 0.6,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    now = time.time()
    rows = list(iter_jsonl(_phase16a_project_query_history_path(self))) + list(iter_jsonl(_phase15b_query_history_path(self)))
    filtered: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if project and str(row.get("project_name", "")) != project:
            continue
        row_purpose = _phase17b_query_purpose(row)
        if purpose and purpose != "cycle_audit" and row_purpose != purpose and not (purpose == "retrieval_impact" and row_purpose == "retrieval_impact"):
            continue
        timestamp = float(row.get("timestamp", 0.0) or 0.0)
        if since_seconds is not None and timestamp < now - float(since_seconds):
            continue
        if not str(row.get("query", "")).strip():
            continue
        item = dict(row)
        item["sample_purpose"] = row_purpose
        filtered.append(item)
    filtered.sort(key=lambda row: float(row.get("timestamp", 0.0) or 0.0), reverse=True)
    max_queries = max(int(max_queries), 0)
    if not balance_history:
        sampled = []
        seen: set[str] = set()
        for row in filtered:
            query = str(row.get("query", ""))
            if query in seen:
                continue
            seen.add(query)
            sampled.append(row)
            if len(sampled) >= max_queries:
                break
        buckets = {"all": len(filtered)}
    else:
        keys = [str(item) for item in (balance_by or ["purpose"]) if str(item)] or ["purpose"]
        horizon = float(since_seconds or 30 * 86400)
        recent_floor = now - (horizon * max(min(float(recent_ratio), 1.0), 0.0))
        buckets_map: dict[str, list[dict[str, object]]] = {}
        for row in filtered:
            parts = []
            for key in keys:
                if key == "purpose":
                    parts.append(str(row.get("sample_purpose", "retrieval_impact")))
                elif key == "project":
                    parts.append(str(row.get("project_name", "")) or "unknown")
                elif key == "age":
                    parts.append("recent" if float(row.get("timestamp", 0.0) or 0.0) >= recent_floor else "historical")
                else:
                    parts.append(str(row.get(key, "")) or "unknown")
            buckets_map.setdefault("|".join(parts), []).append(row)
        sampled = []
        seen_queries: set[str] = set()
        for bucket, bucket_rows in sorted(buckets_map.items()):
            picked = 0
            for row in bucket_rows:
                query = str(row.get("query", ""))
                if query in seen_queries:
                    continue
                seen_queries.add(query)
                sampled.append(row)
                picked += 1
                if picked >= max(int(max_per_bucket), 1) or len(sampled) >= max_queries:
                    break
            if len(sampled) >= max_queries:
                break
        buckets = {key: len(value) for key, value in buckets_map.items()}
    formatted = [
        {
            "query_id": f"history_{index + 1}",
            "query": str(row.get("query", "")),
            "action": row.get("action", "impact"),
            "before_after": str(row.get("action_type", "")).startswith("retrieval_before_after") or _phase17b_query_purpose(row) in {"before_after_tombstone", "before_after_restore"},
            "sampled_from_history": True,
            "source_run_id": row.get("run_id", ""),
            "timestamp": row.get("timestamp", 0.0),
            "recorded_by": row.get("recorded_by", ""),
            "project_name": row.get("project_name", ""),
            "purpose": row.get("sample_purpose", purpose or ""),
        }
        for index, row in enumerate(sampled[:max_queries])
    ]
    return formatted, {
        "balanced": bool(balance_history),
        "balance_by": list(balance_by or []),
        "bucket_counts": buckets,
        "selected_count": len(formatted),
        "candidate_count": len(filtered),
        "max_per_bucket": max_per_bucket,
        "recent_ratio": recent_ratio,
    }


def _phase17b_run_query_set(
    self,
    memory_store=None,
    project: str | None = None,
    purpose: str = "retrieval_impact",
    cycle_id: str | None = None,
    action: str | None = None,
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
    profile: str | None = None,
    domain: str | None = None,
    sample_history: bool = False,
    sample_limit: int = 5,
    sample_since_seconds: float | None = None,
    balance_history: bool = False,
    balance_by: list[str] | None = None,
    history_max_per_bucket: int = 2,
    history_recent_ratio: float = 0.6,
) -> dict[str, object]:
    query_set = _phase17b_load_query_sets(self, project=project, purpose=purpose, profile=profile, domain=domain)
    queries = list(query_set.get("queries", []) if isinstance(query_set.get("queries", []), list) else [])
    sampled_queries: list[dict[str, object]] = []
    sampling_audit: dict[str, object] = {"balanced": False, "selected_count": 0, "bucket_counts": {}}
    if sample_history:
        sampled_queries, sampling_audit = _phase17b_sample_query_history(
            self,
            project=project,
            purpose=purpose,
            since_seconds=sample_since_seconds,
            max_queries=sample_limit,
            balance_history=balance_history,
            balance_by=balance_by,
            max_per_bucket=history_max_per_bucket,
            recent_ratio=history_recent_ratio,
        )
    queries = _phase17a_merge_queries(queries, sampled_queries)
    results = []
    for query in queries:
        query_text = str(query.get("query", ""))
        query_action = action or str(query.get("action", "")) or ("restore" if purpose == "before_after_restore" else "tombstone")
        before_after = bool(query.get("before_after", False)) or purpose in {"before_after_tombstone", "before_after_restore", "cycle_audit"}
        audit = _ORIGINAL_PHASE17B_RETRIEVAL_IMPACT(
            self,
            memory_store=memory_store,
            project=project,
            query=query_text,
            cycle_id=cycle_id,
            before_after=before_after,
            action=query_action,
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
        )
        results.append(
            {
                "query_id": query.get("query_id", ""),
                "purpose": purpose,
                "profile": profile or "",
                "domain": domain or "",
                "action": query_action,
                "query": query_text,
                "sampled_from_history": bool(query.get("sampled_from_history", False)),
                "risk_preview": audit.get("risk_preview", {}),
                "delta": audit.get("delta", {}),
                "audit": audit,
            }
        )
    run_id = f"study_query_set_run_{int(time.time() * 1000)}"
    row = {
        "event_type": "study_query_set_run",
        "phase": "phase17b",
        "run_id": run_id,
        "timestamp": time.time(),
        "project_name": project or "",
        "domain": domain or "",
        "profile": profile or "",
        "purpose": purpose,
        "cycle_id": cycle_id or "",
        "query_count": len(results),
        "sampled_query_count": len([result for result in results if result.get("sampled_from_history")]),
        "recorded_by": recorded_by,
        "balanced_sampling": sampling_audit,
        "inheritance_audit": query_set.get("inheritance_audit", []),
        "dry_run": dry_run,
    }
    if not dry_run:
        _append_jsonl(_phase17a_query_set_run_path(self), row)
        if cycle_id:
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": cycle_id,
                    "cycle_event": "query_set_run",
                    "run_id": run_id,
                    "timestamp": row["timestamp"],
                    "projects": [project] if project else [],
                    "summary": row,
                },
            )
    return {
        "version": query_set.get("version", "fallback"),
        "run_id": run_id,
        "project": project or "",
        "domain": domain or "",
        "profile": profile or "",
        "purpose": purpose,
        "cycle_id": cycle_id or "",
        "dry_run": dry_run,
        "query_count": len(results),
        "sampled_queries": sampled_queries,
        "balanced_sampling": sampling_audit,
        "results": results,
        "query_set": query_set,
        "summary": {
            "high_risk": sum(1 for row_result in results if isinstance(row_result.get("risk_preview", {}), dict) and row_result.get("risk_preview", {}).get("risk_level") == "high"),
            "recorded": bool(record_query and not dry_run),
            "sampled_query_count": len(sampled_queries),
            "balanced": bool(balance_history),
        },
        "audit": row,
    }


def _phase17b_retrieval_impact_audit(
    self,
    memory_store=None,
    project=None,
    queue_token=None,
    source_id=None,
    claim_id=None,
    memory_id=None,
    query: str = "",
    cycle_id: str | None = None,
    before_after: bool = False,
    action: str = "tombstone",
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
    query_set: bool = False,
    query_purpose: str = "retrieval_impact",
    query_profile: str | None = None,
    domain: str | None = None,
    sample_history: bool = False,
    sample_limit: int = 5,
    sample_since_seconds: float | None = None,
    balance_history: bool = False,
    balance_by: list[str] | None = None,
    history_max_per_bucket: int = 2,
    history_recent_ratio: float = 0.6,
):
    if query_set:
        return _phase17b_run_query_set(
            self,
            memory_store=memory_store,
            project=project,
            purpose=query_purpose,
            cycle_id=cycle_id,
            action=action,
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
            profile=query_profile,
            domain=domain,
            sample_history=sample_history,
            sample_limit=sample_limit,
            sample_since_seconds=sample_since_seconds,
            balance_history=balance_history,
            balance_by=balance_by,
            history_max_per_bucket=history_max_per_bucket,
            history_recent_ratio=history_recent_ratio,
        )
    return _ORIGINAL_PHASE17B_RETRIEVAL_IMPACT(
        self,
        memory_store=memory_store,
        project=project,
        queue_token=queue_token,
        source_id=source_id,
        claim_id=claim_id,
        memory_id=memory_id,
        query=query,
        cycle_id=cycle_id,
        before_after=before_after,
        action=action,
        record_query=record_query,
        recorded_by=recorded_by,
        dry_run=dry_run,
    )


def _phase17b_cleanup_targets(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    min_age_hours: float | None = None,
    max_items: int | None = None,
) -> list[dict[str, object]]:
    rows = _phase16a_override_lifecycle(self, cycle_id=cycle_id, project_name=project_name)
    now = time.time()
    targets = []
    for row in rows:
        if row.get("lifecycle_status") != "expired" or not row.get("override_id"):
            continue
        expires_at = float(row.get("expires_at", 0.0) or 0.0)
        expired_age_hours = max((now - expires_at) / 3600.0, 0.0) if expires_at else 0.0
        if min_age_hours is not None and expired_age_hours < float(min_age_hours):
            continue
        item = dict(row)
        item["expired_age_hours"] = round(expired_age_hours, 4)
        targets.append(item)
    targets.sort(key=lambda row: float(row.get("expires_at", 0.0) or 0.0))
    if max_items is not None and int(max_items) >= 0:
        targets = targets[:int(max_items)]
    return targets


def _phase17b_cleanup_impact(targets: list[dict[str, object]], filters: dict[str, object]) -> dict[str, object]:
    projects = sorted({str(row.get("project_name", "")) for row in targets if row.get("project_name")})
    cycles = sorted({str(row.get("cycle_id", "")) for row in targets if row.get("cycle_id")})
    planned = len(targets)
    return {
        "planned_cleaned": planned,
        "affected_projects": projects,
        "affected_cycles": cycles,
        "override_ids": [row.get("override_id", "") for row in targets],
        "operational_risk_before": "high" if planned > 5 or len(cycles) > 2 else "medium" if planned else "low",
        "operational_risk_after": "low" if planned else "low",
        "warnings": ["large_cleanup_batch"] if planned > 5 else [],
        "filters": filters,
    }


def _phase17b_cleanup_markdown(report: dict[str, object]) -> str:
    impact = report.get("impact_preview", {}) if isinstance(report.get("impact_preview", {}), dict) else {}
    lines = [
        "## Override Cleanup Batch Report",
        f"- Batch: `{report.get('batch_id', '')}`",
        f"- Cleaned: `{report.get('applied', 0)}`",
        f"- Projects: `{', '.join(impact.get('affected_projects', []) if isinstance(impact.get('affected_projects', []), list) else []) or 'none'}`",
        f"- Cycles: `{', '.join(impact.get('affected_cycles', []) if isinstance(impact.get('affected_cycles', []), list) else []) or 'none'}`",
        f"- Risk before/after: `{impact.get('operational_risk_before', 'low')}` -> `{impact.get('operational_risk_after', 'low')}`",
    ]
    warnings = impact.get("warnings", []) if isinstance(impact.get("warnings", []), list) else []
    if warnings:
        lines.append(f"- Warnings: `{', '.join(str(item) for item in warnings)}`")
    return "\n".join(lines) + "\n"


def _phase17b_cleanup_budget_overrides(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    reason: str = "",
    requester: str = "",
    dry_run: bool = True,
    min_age_hours: float | None = None,
    confirm_batch: bool = False,
    cleanup_batch_id: str | None = None,
    confirm_token: str = "",
    max_items: int | None = None,
) -> dict[str, object]:
    filters = {"cycle_id": cycle_id or "", "project_name": project_name or "", "min_age_hours": min_age_hours, "max_items": max_items}
    if cleanup_batch_id:
        batches = [row for row in iter_jsonl(_phase17b_cleanup_batch_path(self)) if str(row.get("batch_id", "")) == cleanup_batch_id]
        batch = batches[-1] if batches else {}
        if not batch:
            return {"event_type": "study_override_cleanup_batch_apply", "found": False, "batch_id": cleanup_batch_id, "dry_run": dry_run, "planned": 0, "applied": 0}
        expected = str(batch.get("confirm_token", ""))
        if expected and confirm_token and confirm_token != expected:
            return {"event_type": "study_override_cleanup_batch_apply", "found": True, "valid_confirmation": False, "batch_id": cleanup_batch_id, "dry_run": dry_run, "planned": 0, "applied": 0, "errors": ["confirm_token_mismatch"]}
        targets = batch.get("targets", []) if isinstance(batch.get("targets", []), list) else []
        run_id = f"study_override_cleanup_apply_{int(time.time() * 1000)}"
        now = time.time()
        cleanup_rows = []
        for row in targets:
            if not isinstance(row, dict):
                continue
            cleanup = {
                "event_type": "study_budget_override_cleanup",
                "phase": "phase17b",
                "run_id": run_id,
                "batch_id": cleanup_batch_id,
                "override_id": f"cleanup_{row.get('override_id', '')}",
                "cleaned_override_id": row.get("override_id", ""),
                "cycle_id": row.get("cycle_id", ""),
                "project_name": row.get("project_name", ""),
                "status": "cleaned",
                "timestamp": now,
                "reason": reason or str(batch.get("reason", "")) or "confirmed_override_cleanup",
                "requester": requester or str(batch.get("requester", "")) or "cli",
                "original_expires_at": row.get("expires_at", 0.0),
                "expired_age_hours": row.get("expired_age_hours", 0.0),
                "filters": batch.get("filters", {}),
            }
            cleanup_rows.append(cleanup)
        impact = _phase17b_cleanup_impact([row for row in targets if isinstance(row, dict)], dict(batch.get("filters", {}) if isinstance(batch.get("filters", {}), dict) else {}))
        report = {
            "event_type": "study_override_cleanup_post_apply_report",
            "phase": "phase17b",
            "run_id": run_id,
            "batch_id": cleanup_batch_id,
            "timestamp": now,
            "planned": len(cleanup_rows),
            "applied": 0 if dry_run else len(cleanup_rows),
            "dry_run": dry_run,
            "cleaned": cleanup_rows,
            "impact_preview": impact,
            "warnings": impact.get("warnings", []),
        }
        path = _phase17b_cleanup_report_dir(self) / f"cleanup_{cleanup_batch_id}_{int(now * 1000)}.md"
        if not dry_run:
            for cleanup in cleanup_rows:
                _append_jsonl(_phase15b_overrides_path(self), cleanup)
            report["report_path"] = str(path)
            path.write_text(_phase17b_cleanup_markdown(report), encoding="utf-8")
            _append_jsonl(_phase17b_cleanup_batch_path(self), {**report, "status": "applied"})
            for cycle in sorted({str(row.get("cycle_id", "")) for row in cleanup_rows if row.get("cycle_id")}):
                _phase15a_append_cycle_event(
                    self,
                    {
                        "event_type": "study_cycle",
                        "cycle_id": cycle,
                        "cycle_event": "override_cleanup",
                        "run_id": run_id,
                        "timestamp": now,
                        "projects": sorted({str(row.get("project_name", "")) for row in cleanup_rows if str(row.get("cycle_id", "")) == cycle and row.get("project_name")}),
                        "summary": {"cleaned": [row for row in cleanup_rows if str(row.get("cycle_id", "")) == cycle], "phase": "phase17b", "batch_id": cleanup_batch_id},
                    },
                )
        else:
            report["report_preview"] = _phase17b_cleanup_markdown(report)
        return report

    targets = _phase17b_cleanup_targets(self, cycle_id=cycle_id, project_name=project_name, min_age_hours=min_age_hours, max_items=max_items)
    impact = _phase17b_cleanup_impact(targets, filters)
    if confirm_batch:
        batch_id = f"cleanup_batch_{int(time.time() * 1000)}"
        raw_token = "|".join(str(row.get("override_id", "")) for row in targets) + f"|{reason}|{requester}"
        token = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()[:12]
        row = {
            "event_type": "study_override_cleanup_batch",
            "phase": "phase17b",
            "batch_id": batch_id,
            "confirm_token": token,
            "timestamp": time.time(),
            "status": "confirmed" if not dry_run else "preview",
            "reason": reason,
            "requester": requester,
            "targets": targets,
            "planned": len(targets),
            "filters": filters,
            "impact_preview": impact,
            "dry_run": dry_run,
        }
        if not dry_run:
            _append_jsonl(_phase17b_cleanup_batch_path(self), row)
        return {**row, "mode": "cleanup_batch_confirm", "applied": 0}
    if not dry_run and max_items is None:
        result = _ORIGINAL_PHASE17B_CLEANUP_BUDGET_OVERRIDES(
            self,
            cycle_id=cycle_id,
            project_name=project_name,
            reason=reason,
            requester=requester,
            dry_run=False,
            min_age_hours=min_age_hours,
        )
        result["phase"] = "phase17b"
        result["mode"] = "cleanup_direct_apply"
        result["impact_preview"] = impact
        return result
    if not dry_run and max_items is not None:
        batch = _phase17b_cleanup_budget_overrides(
            self,
            cycle_id=cycle_id,
            project_name=project_name,
            reason=reason,
            requester=requester,
            dry_run=False,
            min_age_hours=min_age_hours,
            confirm_batch=True,
            max_items=max_items,
        )
        return _phase17b_cleanup_budget_overrides(
            self,
            cleanup_batch_id=str(batch.get("batch_id", "")),
            confirm_token=str(batch.get("confirm_token", "")),
            reason=reason,
            requester=requester,
            dry_run=False,
        )
    preview = _ORIGINAL_PHASE17B_CLEANUP_BUDGET_OVERRIDES(
        self,
        cycle_id=cycle_id,
        project_name=project_name,
        reason=reason,
        requester=requester,
        dry_run=True,
        min_age_hours=min_age_hours,
    )
    preview["phase"] = "phase17b"
    preview["mode"] = "cleanup_batch_preview"
    preview["cleaned"] = targets
    preview["planned"] = len(targets)
    preview["impact_preview"] = impact
    preview["dry_run"] = True
    return preview


def _phase17b_grouped_diff(diff: dict[str, object]) -> dict[str, object]:
    base = _phase17a_grouped_diff(diff)
    details = {"by_source": {}, "by_reviewer": {}, "by_priority": {}, "by_state": {}}
    for row in diff.get("decisions_changed", []) if isinstance(diff.get("decisions_changed", []), list) else []:
        if not isinstance(row, dict):
            continue
        source = str(row.get("source_id", "") or "unknown")
        reviewer = str(row.get("reviewer_b", row.get("reviewer_a", "")) or "unknown")
        priority = str(row.get("priority_b", row.get("priority_a", "")) or "normal")
        state = str(row.get("decision_b", row.get("decision_a", "")) or "unknown")
        compact = {
            "review_id": row.get("review_id", ""),
            "from": row.get("decision_a", ""),
            "to": row.get("decision_b", ""),
            "comment_a": row.get("comment_a", ""),
            "comment_b": row.get("comment_b", ""),
        }
        details["by_source"].setdefault(source, []).append(compact)
        details["by_reviewer"].setdefault(reviewer, []).append(compact)
        details["by_priority"].setdefault(priority, []).append(compact)
        details["by_state"].setdefault(state, []).append(compact)
    base["details"] = details
    return base


def _phase17b_format_grouped_diff(diff: dict[str, object], grouped: dict[str, object]) -> str:
    lines = [
        "## Compact Grouped Claim/Source Diff",
        f"- Cycles: `{diff.get('cycle_id_a', '')}` -> `{diff.get('cycle_id_b', '')}`",
        f"- Sources +/-: `{len(diff.get('sources_added', []) if isinstance(diff.get('sources_added', []), list) else [])}` / `{len(diff.get('sources_removed', []) if isinstance(diff.get('sources_removed', []), list) else [])}`",
        f"- Claims +/-: `{len(diff.get('claims_added', []) if isinstance(diff.get('claims_added', []), list) else [])}` / `{len(diff.get('claims_removed', []) if isinstance(diff.get('claims_removed', []), list) else [])}`",
        f"- Decisions changed: `{len(diff.get('decisions_changed', []) if isinstance(diff.get('decisions_changed', []), list) else [])}`",
        "",
    ]
    details = grouped.get("details", {}) if isinstance(grouped.get("details", {}), dict) else {}
    for group_key, title in [("by_source", "By Source"), ("by_reviewer", "By Reviewer"), ("by_priority", "By Priority"), ("by_state", "By State")]:
        lines.append(f"### {title}")
        group = details.get(group_key, {}) if isinstance(details.get(group_key, {}), dict) else {}
        if not group:
            lines.append("- none")
            lines.append("")
            continue
        for key, rows in sorted(group.items()):
            rows = rows if isinstance(rows, list) else []
            lines.append(f"- `{key}` ({len(rows)})")
            for row in rows[:5]:
                if not isinstance(row, dict):
                    continue
                left = str(row.get("comment_a", "") or "").replace("\n", " ")[:72]
                right = str(row.get("comment_b", "") or "").replace("\n", " ")[:72]
                lines.append(f"  - `{row.get('review_id', '')}`: `{row.get('from', '')}` -> `{row.get('to', '')}` | {left or '-'} => {right or '-'}")
        lines.append("")
    return "\n".join(lines).strip()


def _phase17b_compare_cycles(
    self,
    cycle_id_a: str,
    cycle_id_b: str,
    reviewer: str | None = None,
    priority: str | None = None,
    project: str | None = None,
    source_kind: str | None = None,
    claim_state: str | None = None,
    grouped: bool = False,
    export_markdown: bool = False,
    dry_run: bool = True,
    compact_markdown: bool = True,
) -> dict[str, object]:
    base = _ORIGINAL_PHASE17B_COMPARE_CYCLES(
        self,
        cycle_id_a,
        cycle_id_b,
        reviewer=reviewer,
        priority=priority,
        project=project,
        source_kind=source_kind,
        claim_state=claim_state,
        grouped=grouped,
        export_markdown=False,
        dry_run=dry_run,
    )
    human = base.get("human_diff", {}) if isinstance(base.get("human_diff", {}), dict) else {}
    grouped_diff = _phase17b_grouped_diff(human)
    markdown = _phase17b_format_grouped_diff(human, grouped_diff) if compact_markdown else _phase17a_format_grouped_diff(human, grouped_diff)
    base["grouped_human_diff"] = {"grouped": grouped_diff, "markdown": markdown, "compact": compact_markdown}
    if grouped:
        base["report"] = str(base.get("report", "")).rstrip() + "\n\n" + markdown + "\n"
    if export_markdown:
        run_id = f"study_grouped_diff_{int(time.time() * 1000)}"
        path = _phase17a_grouped_diff_dir(self) / f"grouped_diff_{cycle_id_a}_to_{cycle_id_b}_phase17b_{int(time.time() * 1000)}.md"
        index = {
            "event_type": "study_grouped_diff_export",
            "phase": "phase17b",
            "run_id": run_id,
            "timestamp": time.time(),
            "cycle_id_a": cycle_id_a,
            "cycle_id_b": cycle_id_b,
            "path": str(path),
            "filters": human.get("filters", {}),
            "dry_run": dry_run,
            "compact": compact_markdown,
        }
        if not dry_run:
            path.write_text(markdown, encoding="utf-8")
            _append_jsonl(_phase17a_grouped_diff_index_path(self), index)
        base["grouped_human_diff"]["export"] = {"path": str(path), "index": index, "applied": not dry_run}
    return base


def _phase17b_history_aggregate(window: dict[str, object]) -> dict[str, object]:
    rows = window.get("rows", []) if isinstance(window.get("rows", []), list) else []
    by_kind: dict[str, int] = {}
    by_project: dict[str, int] = {}
    by_cycle: dict[str, int] = {}
    by_reviewer: dict[str, int] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        kind = str(row.get("history_kind", row.get("event_type", "")) or "unknown")
        by_kind[kind] = by_kind.get(kind, 0) + 1
        cycle = str(row.get("cycle_id", ""))
        if cycle:
            by_cycle[cycle] = by_cycle.get(cycle, 0) + 1
        projects = [str(row.get("project_name", ""))]
        projects.extend(str(item) for item in row.get("projects", []) if isinstance(row.get("projects", []), list))
        for project in {item for item in projects if item}:
            by_project[project] = by_project.get(project, 0) + 1
        actors = [str(row.get("reviewer", "")), str(row.get("requester", "")), str(row.get("recorded_by", ""))]
        for actor in {item for item in actors if item}:
            by_reviewer[actor] = by_reviewer.get(actor, 0) + 1
    top = lambda data: [{"key": key, "count": value} for key, value in sorted(data.items(), key=lambda item: (-item[1], item[0]))[:8]]
    return {
        "total": len(rows),
        "by_kind": by_kind,
        "bypass_count": by_kind.get("bypass", 0),
        "cleanup_count": by_kind.get("cleanup", 0),
        "decision_file_apply_count": by_kind.get("decision_file_apply", 0),
        "query_set_run_count": by_kind.get("query_set_run", 0),
        "top_projects": top(by_project),
        "top_cycles": top(by_cycle),
        "top_reviewers": top(by_reviewer),
    }


def _phase17b_history_window(
    self,
    kinds: list[str] | None = None,
    cycle_id: str | None = None,
    project: str | None = None,
    reviewer: str | None = None,
    since_seconds: float | None = None,
    limit: int = 20,
    aggregate: bool = False,
) -> dict[str, object]:
    window = _ORIGINAL_PHASE17B_HISTORY_WINDOW(
        self,
        kinds=kinds,
        cycle_id=cycle_id,
        project=project,
        reviewer=reviewer,
        since_seconds=since_seconds,
        limit=limit,
    )
    if aggregate:
        window["aggregate"] = _phase17b_history_aggregate(window)
    return window


def _phase17b_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE17B_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    base["cleanup_batches"] = [
        row for row in iter_jsonl(_phase17b_cleanup_batch_path(self))
        if str(row.get("cycle_id", "")) == cycle_id or any(isinstance(item, dict) and str(item.get("cycle_id", "")) == cycle_id for item in row.get("targets", []) if isinstance(row.get("targets", []), list))
    ]
    base["history_aggregate_preview"] = _phase17b_history_aggregate(_phase17b_history_window(self, cycle_id=cycle_id, limit=20))
    return base


def _phase17b_inspect(
    self,
    *args,
    include_history_window=False,
    history_kinds=None,
    history_since_seconds=None,
    query_profile=None,
    grouped_diff=False,
    history_aggregate=False,
    balance_history=False,
    **kwargs,
):
    payload = _ORIGINAL_PHASE17B_INSPECT(
        self,
        *args,
        include_history_window=include_history_window,
        history_kinds=history_kinds,
        history_since_seconds=history_since_seconds,
        query_profile=query_profile,
        grouped_diff=grouped_diff,
        **kwargs,
    )
    cycle_id = kwargs.get("cycle_id")
    project = kwargs.get("project")
    if payload.get("canonical_query_sets") is not None:
        payload["canonical_query_sets"] = _phase17b_load_query_sets(
            self,
            project=project,
            purpose=kwargs.get("query_purpose"),
            profile=query_profile,
            domain=kwargs.get("domain"),
        )
    if include_history_window:
        payload["governance_history_window"] = _phase17b_history_window(
            self,
            kinds=history_kinds,
            cycle_id=str(cycle_id) if cycle_id else None,
            project=project,
            reviewer=kwargs.get("diff_reviewer"),
            since_seconds=history_since_seconds,
            limit=int(kwargs.get("limit", 20) or 20),
            aggregate=history_aggregate,
        )
    if history_aggregate and "governance_history_window" not in payload:
        payload["governance_history_window"] = _phase17b_history_window(
            self,
            kinds=history_kinds,
            cycle_id=str(cycle_id) if cycle_id else None,
            project=project,
            reviewer=kwargs.get("diff_reviewer"),
            since_seconds=history_since_seconds,
            limit=int(kwargs.get("limit", 20) or 20),
            aggregate=True,
        )
    if payload.get("override_cleanup_preview") is not None:
        targets = _phase17b_cleanup_targets(
            self,
            cycle_id=str(cycle_id) if cycle_id else None,
            project_name=project,
            min_age_hours=kwargs.get("cleanup_min_age_hours"),
        )
        payload["override_cleanup_preview"]["impact_preview"] = _phase17b_cleanup_impact(
            targets,
            {"cycle_id": str(cycle_id or ""), "project_name": project or "", "min_age_hours": kwargs.get("cleanup_min_age_hours")},
        )
    if kwargs.get("include_claim_source_diff") and cycle_id and kwargs.get("cycle_id_b") and grouped_diff:
        human = payload.get("claim_source_human_diff", {}) if isinstance(payload.get("claim_source_human_diff", {}), dict) else {}
        grouped = _phase17b_grouped_diff(human)
        payload["grouped_claim_source_diff"] = {"grouped": grouped, "markdown": _phase17b_format_grouped_diff(human, grouped), "compact": True}
    payload["phase17b"] = {
        "history_aggregate": bool(history_aggregate),
        "balanced_history_available": bool(balance_history),
    }
    return payload


def _phase17b_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE17B_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    summary = _phase17b_cycle_summary(self, cycle_id)
    cleanup_preview = _phase17b_cleanup_budget_overrides(self, cycle_id=cycle_id, dry_run=True)
    history = _phase17b_history_window(self, cycle_id=cycle_id, limit=30, aggregate=True)
    extra = [
        "",
        "## PHASE 17B Operable Batch Governance",
        f"- Cleanup batch candidates: `{cleanup_preview.get('planned', 0)}`",
        f"- Cleanup risk: `{cleanup_preview.get('impact_preview', {}).get('operational_risk_before', 'low') if isinstance(cleanup_preview.get('impact_preview', {}), dict) else 'low'}`",
        f"- Historical events in window: `{history.get('aggregate', {}).get('total', 0) if isinstance(history.get('aggregate', {}), dict) else 0}`",
        f"- Decision file applications: `{len(summary.get('decision_file_applications', []) if isinstance(summary.get('decision_file_applications', []), list) else [])}`",
        f"- Query set runs: `{len(summary.get('query_set_runs', []) if isinstance(summary.get('query_set_runs', []), list) else [])}`",
    ]
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["summary"] = summary
    base["cleanup_batch_preview"] = cleanup_preview
    base["history_aggregate"] = history.get("aggregate", {})
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["phase"] = "phase17b"
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": summary.get("projects", []),
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    return base


StudyEngine.cycle_summary = _phase17b_cycle_summary
StudyEngine.cleanup_budget_overrides = _phase17b_cleanup_budget_overrides
StudyEngine.retrieval_impact_audit = _phase17b_retrieval_impact_audit
StudyEngine.inspect = _phase17b_inspect
StudyEngine.compare_cycles = _phase17b_compare_cycles
StudyEngine.export_cycle_report = _phase17b_export_cycle_report
StudyEngine.load_query_sets = _phase17b_load_query_sets
StudyEngine.run_query_set = _phase17b_run_query_set
StudyEngine.validate_decision_file = _phase17b_validate_decision_file
StudyEngine.apply_decision_file = _phase17b_apply_decision_file
StudyEngine.governance_history_window = _phase17b_history_window


# --- PHASE 18A extensions -------------------------------------------------

_ORIGINAL_PHASE18A_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE18A_CLEANUP_BUDGET_OVERRIDES = StudyEngine.cleanup_budget_overrides
_ORIGINAL_PHASE18A_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE18A_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE18A_COMPARE_CYCLES = StudyEngine.compare_cycles
_ORIGINAL_PHASE18A_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE18A_LOAD_QUERY_SETS = StudyEngine.load_query_sets
_ORIGINAL_PHASE18A_RUN_QUERY_SET = StudyEngine.run_query_set
_ORIGINAL_PHASE18A_VALIDATE_DECISION_FILE = StudyEngine.validate_decision_file
_ORIGINAL_PHASE18A_APPLY_DECISION_FILE = StudyEngine.apply_decision_file
_ORIGINAL_PHASE18A_HISTORY_WINDOW = StudyEngine.governance_history_window


def _phase18a_patch_suggestions_path(self) -> Path:
    return self.runtime / "study_decision_patch_suggestions.jsonl"


def _phase18a_cleanup_batch_lifecycle_path(self) -> Path:
    return self.runtime / "study_cleanup_batch_lifecycle.jsonl"


def _phase18a_dashboard_path(self) -> Path:
    return self.runtime / "study_governance_dashboards.jsonl"


def _phase18a_validation_known_ids(self, cycle_id: str | None, decision_file: Path | str) -> list[str]:
    payload = read_json(Path(decision_file), default={})
    if not isinstance(payload, dict):
        return []
    queue_tokens = _phase17a_string_list(payload.get("queue_tokens", []))
    queues = _phase17a_cycle_queues(self, cycle_id=str(cycle_id or payload.get("cycle_id", "") or ""), queue_tokens=queue_tokens)
    return sorted(_phase17a_queue_item_index(queues).keys())


def _phase18a_patch_for_error(
    error: dict[str, object],
    hint: dict[str, object],
    policy: dict[str, object],
) -> dict[str, object]:
    review_id = str(error.get("review_id", ""))
    code = str(error.get("error", ""))
    allowed_states = [str(item) for item in policy.get("allowed_states", ["approved", "rejected", "pending"]) if str(item)]
    normalized_status = "pending"
    if code == "invalid_state":
        states = [str(item) for item in error.get("states", [])] if isinstance(error.get("states", []), list) else []
        normalized_status = next((state for state in states if state in allowed_states), allowed_states[0] if allowed_states else "pending")
    elif code in {"missing_comment", "missing_reject_comment"}:
        normalized_status = "rejected" if code == "missing_reject_comment" else "pending"
    elif code == "missing_reviewer":
        normalized_status = "pending"
    elif code == "unknown_review_id" and hint.get("suggested_review_id"):
        normalized_status = "pending"

    missing_fields = []
    if code == "missing_reviewer":
        missing_fields.append("reviewer")
    if code in {"missing_comment", "missing_reject_comment"}:
        missing_fields.append("comment")

    json_patch: list[dict[str, object]] = []
    suggested_action = "review_item"
    suggested_fix: dict[str, object] = {}
    if code == "unknown_review_id":
        suggested = str(hint.get("suggested_review_id", ""))
        if suggested:
            suggested_action = "replace_review_id"
            suggested_fix = {"review_id": suggested}
            json_patch.append({"op": "replace", "path": f"/items/{review_id}/review_id", "value": suggested})
        else:
            suggested_action = "remove_unknown_review_id"
            json_patch.append({"op": "remove", "path": f"/items/{review_id}"})
    elif code == "conflicting_decisions":
        suggested_action = "choose_single_decision"
        duplicate_hint = "Remove this review_id from all but one of approve/reject/reopen or keep one items[] decision."
        suggested_fix = {"decision": normalized_status, "remove_from_lists": ["approve", "reject", "reopen"]}
        json_patch.append({"op": "replace", "path": f"/items/{review_id}/decision", "value": normalized_status})
    elif code == "duplicate_review_id":
        suggested_action = "deduplicate_review_id"
        duplicate_hint = "Keep one canonical decision row and remove duplicate list/item references."
        suggested_fix = {"keep_first": True, "remove_duplicates": True}
        json_patch.append({"op": "test", "path": f"/items/{review_id}/review_id", "value": review_id})
    elif code == "missing_reviewer":
        suggested_action = "add_reviewer"
        suggested_fix = {"reviewers": {review_id: "TODO_REVIEWER"}}
        json_patch.append({"op": "add", "path": f"/reviewers/{review_id}", "value": "TODO_REVIEWER"})
    elif code in {"missing_comment", "missing_reject_comment"}:
        suggested_action = "add_comment"
        suggested_fix = {"comments": {review_id: "TODO_COMMENT"}}
        json_patch.append({"op": "add", "path": f"/comments/{review_id}", "value": "TODO_COMMENT"})
    elif code == "invalid_state":
        suggested_action = "normalize_status"
        suggested_fix = {"decision": normalized_status, "allowed_states": allowed_states}
        json_patch.append({"op": "replace", "path": f"/items/{review_id}/decision", "value": normalized_status})
    else:
        duplicate_hint = ""
        suggested_fix = {"manual_review": True}
    duplicate_hint = locals().get("duplicate_hint", "")
    return {
        "review_id": review_id,
        "error": code,
        "hint": hint.get("hint", ""),
        "suggested_action": suggested_action,
        "normalized_status": normalized_status,
        "missing_fields": missing_fields,
        "duplicate_resolution_hint": duplicate_hint,
        "suggested_fix": suggested_fix,
        "json_patch": json_patch,
    }


def _phase18a_suggested_patches(
    self,
    validation: dict[str, object],
    decision_file: Path | str,
    cycle_id: str | None = None,
) -> list[dict[str, object]]:
    policy = validation.get("policy", {}) if isinstance(validation.get("policy", {}), dict) else _phase17a_decision_policy(self)
    hints = validation.get("correction_hints", []) if isinstance(validation.get("correction_hints", []), list) else []
    hint_by_key = {
        (str(hint.get("review_id", "")), str(hint.get("error", ""))): hint
        for hint in hints
        if isinstance(hint, dict)
    }
    known_ids = _phase18a_validation_known_ids(self, cycle_id, decision_file)
    allowed_states = [str(item) for item in policy.get("allowed_states", ["approved", "rejected", "pending"]) if str(item)]
    patches = []
    for error in validation.get("errors", []) if isinstance(validation.get("errors", []), list) else []:
        if not isinstance(error, dict):
            continue
        key = (str(error.get("review_id", "")), str(error.get("error", "")))
        hint = hint_by_key.get(key) or _phase17b_decision_error_hint(error, known_ids, allowed_states)
        patches.append(_phase18a_patch_for_error(error, hint, policy))
    return patches


def _phase18a_apply_suggestions_to_payload(payload: dict[str, object], suggestions: list[dict[str, object]]) -> dict[str, object]:
    patched = json.loads(json.dumps(payload))
    comments = patched.setdefault("comments", {})
    reviewers = patched.setdefault("reviewers", {})
    if not isinstance(comments, dict):
        patched["comments"] = comments = {}
    if not isinstance(reviewers, dict):
        patched["reviewers"] = reviewers = {}
    items = patched.get("items", []) if isinstance(patched.get("items", []), list) else []
    item_by_id = {str(item.get("review_id", "")): item for item in items if isinstance(item, dict)}
    for suggestion in suggestions:
        review_id = str(suggestion.get("review_id", ""))
        action = str(suggestion.get("suggested_action", ""))
        fix = suggestion.get("suggested_fix", {}) if isinstance(suggestion.get("suggested_fix", {}), dict) else {}
        if action == "replace_review_id" and review_id in item_by_id and fix.get("review_id"):
            item_by_id[review_id]["review_id"] = str(fix.get("review_id", ""))
        elif action == "add_reviewer" and review_id:
            reviewers[review_id] = str((fix.get("reviewers", {}) if isinstance(fix.get("reviewers", {}), dict) else {}).get(review_id, "TODO_REVIEWER"))
        elif action == "add_comment" and review_id:
            comments[review_id] = str((fix.get("comments", {}) if isinstance(fix.get("comments", {}), dict) else {}).get(review_id, "TODO_COMMENT"))
        elif action == "normalize_status" and review_id in item_by_id:
            item_by_id[review_id]["decision"] = str(suggestion.get("normalized_status", "pending"))
        elif action == "choose_single_decision" and review_id in item_by_id:
            item_by_id[review_id]["decision"] = str(suggestion.get("normalized_status", "pending"))
            for list_name in ["approve", "reject", "reopen"]:
                values = patched.get(list_name, [])
                if isinstance(values, list):
                    patched[list_name] = [value for value in values if str(value) != review_id]
        elif action == "remove_unknown_review_id":
            patched["items"] = [item for item in items if not (isinstance(item, dict) and str(item.get("review_id", "")) == review_id)]
            for list_name in ["approve", "reject", "reopen"]:
                values = patched.get(list_name, [])
                if isinstance(values, list):
                    patched[list_name] = [value for value in values if str(value) != review_id]
    return patched


def _phase18a_validate_decision_file(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
    include_patches: bool = True,
) -> dict[str, object]:
    validation = _ORIGINAL_PHASE18A_VALIDATE_DECISION_FILE(
        self,
        decision_file,
        cycle_id=cycle_id,
        block_size=block_size,
        block_index=block_index,
        ranges=ranges,
        review_ids=review_ids,
        max_items=max_items,
    )
    validation["phase"] = "phase18a"
    if include_patches and not validation.get("valid"):
        validation["suggested_patches"] = _phase18a_suggested_patches(self, validation, decision_file, cycle_id=cycle_id)
        validation["patch_roundtrip"] = {
            "flow": ["export", "validate", "suggest_patch", "revalidate", "apply"],
            "dry_run_default": True,
            "auto_applied": False,
        }
    return validation


def _phase18a_suggest_decision_file_patches(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
    revalidate: bool = False,
    dry_run: bool = True,
    reviewer: str = "",
) -> dict[str, object]:
    path = Path(decision_file)
    validation = _phase18a_validate_decision_file(
        self,
        path,
        cycle_id=cycle_id,
        block_size=block_size,
        block_index=block_index,
        ranges=ranges,
        review_ids=review_ids,
        max_items=max_items,
        include_patches=True,
    )
    suggestions = validation.get("suggested_patches", []) if isinstance(validation.get("suggested_patches", []), list) else []
    revalidation: dict[str, object] = {"requested": bool(revalidate), "valid": None}
    if revalidate and suggestions:
        payload = read_json(path, default={})
        if isinstance(payload, dict):
            patched = _phase18a_apply_suggestions_to_payload(payload, suggestions)
            with tempfile.TemporaryDirectory() as temp_dir:
                preview_path = Path(temp_dir) / "decision_patch_preview.json"
                preview_path.write_text(json.dumps(patched, ensure_ascii=False, indent=2), encoding="utf-8")
                revalidation = _ORIGINAL_PHASE18A_VALIDATE_DECISION_FILE(
                    self,
                    preview_path,
                    cycle_id=cycle_id,
                    block_size=block_size,
                    block_index=block_index,
                    ranges=ranges,
                    review_ids=review_ids,
                    max_items=max_items,
                )
                revalidation["requested"] = True
                revalidation["patched_preview"] = True
        else:
            revalidation = {"requested": True, "valid": False, "errors": [{"error": "invalid_json_payload"}]}
    run_id = f"study_decision_patch_suggest_{int(time.time() * 1000)}"
    row = {
        "event_type": "study_decision_patch_suggestion",
        "phase": "phase18a",
        "run_id": run_id,
        "timestamp": time.time(),
        "decision_file": str(path),
        "cycle_id": str(cycle_id or validation.get("cycle_id", "")),
        "reviewer": reviewer,
        "valid": bool(validation.get("valid")),
        "patch_count": len(suggestions),
        "dry_run": dry_run,
        "validation_run_id": validation.get("run_id", ""),
        "revalidation_valid": revalidation.get("valid"),
    }
    if not dry_run:
        _append_jsonl(_phase18a_patch_suggestions_path(self), row)
    return {
        "run_id": run_id,
        "event_type": "study_decision_patch_suggestion",
        "phase": "phase18a",
        "dry_run": dry_run,
        "decision_file": str(path),
        "cycle_id": row["cycle_id"],
        "validation": validation,
        "suggested_patches": suggestions,
        "patch_count": len(suggestions),
        "revalidation": revalidation,
        "audit": row,
        "patch_roundtrip": {
            "flow": ["export", "validate", "suggest_patch", "revalidate", "apply"],
            "suggest_patch_run_id": run_id,
            "auto_applied": False,
        },
    }


def _phase18a_apply_decision_file(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    reason: str = "",
    reviewer: str = "",
    dry_run: bool = True,
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
) -> dict[str, object]:
    result = _ORIGINAL_PHASE18A_APPLY_DECISION_FILE(
        self,
        decision_file,
        cycle_id=cycle_id,
        reason=reason,
        reviewer=reviewer,
        dry_run=dry_run,
        block_size=block_size,
        block_index=block_index,
        ranges=ranges,
        review_ids=review_ids,
        max_items=max_items,
    )
    result["phase"] = "phase18a"
    if not result.get("valid", True):
        validation = result.get("validation", {}) if isinstance(result.get("validation", {}), dict) else {}
        result["suggested_patches"] = _phase18a_suggested_patches(self, validation, decision_file, cycle_id=cycle_id)
    else:
        result["patch_roundtrip"] = {"validated_before_apply": True, "dry_run_default": bool(dry_run)}
    return result


def _phase18a_query_list_from_container(
    container: dict[str, object],
    project: str | None,
    domain: str | None,
    team: str | None,
    environment: str | None,
    purpose: str,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    queries: list[dict[str, object]] = []
    audit: list[dict[str, object]] = []

    def add_rows(level: str, key: str, rows: object) -> None:
        nonlocal queries
        if not isinstance(rows, list):
            return
        annotated = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            item = dict(row)
            item.setdefault("scope_level", level)
            item.setdefault("scope_key", key)
            if level == "domain":
                item.setdefault("domain", key)
            if level == "project":
                item.setdefault("project_name", key)
            if level == "team":
                item.setdefault("team", key)
            if level == "environment":
                item.setdefault("environment", key)
            annotated.append(item)
        before = len(queries)
        queries = _phase17a_merge_queries(queries, annotated)
        audit.append({"level": level, "key": key, "purpose": purpose, "added": len(queries) - before})

    add_rows("global", "global", (container.get("purposes", {}) if isinstance(container.get("purposes", {}), dict) else {}).get(purpose, []))
    domains = container.get("domains", {}) if isinstance(container.get("domains", {}), dict) else {}
    if domain and domain in domains and isinstance(domains.get(domain, {}), dict):
        add_rows("domain", domain, domains[domain].get(purpose, []))
    projects = container.get("projects", {}) if isinstance(container.get("projects", {}), dict) else {}
    if project and project in projects and isinstance(projects.get(project, {}), dict):
        add_rows("project", project, projects[project].get(purpose, []))
    teams = container.get("teams", {}) if isinstance(container.get("teams", {}), dict) else {}
    if team and team in teams and isinstance(teams.get(team, {}), dict):
        add_rows("team", team, teams[team].get(purpose, []))
    environments = container.get("environments", {}) if isinstance(container.get("environments", {}), dict) else {}
    if environment and environment in environments and isinstance(environments.get(environment, {}), dict):
        add_rows("environment", environment, environments[environment].get(purpose, []))
    return queries, audit


def _phase18a_profile_queries(
    payload: dict[str, object],
    profile_name: str,
    project: str | None,
    domain: str | None,
    team: str | None,
    environment: str | None,
    purpose: str,
    seen: set[str] | None = None,
) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
    seen = seen or set()
    profiles = payload.get("profiles", {}) if isinstance(payload.get("profiles", {}), dict) else {}
    profile = profiles.get(profile_name, {}) if isinstance(profiles.get(profile_name, {}), dict) else {}
    if profile_name in seen:
        return [], [{"profile": profile_name, "status": "already_resolved", "added": 0}], {}
    if not profile:
        return [], [{"profile": profile_name, "status": "missing", "added": 0}], {}
    seen.add(profile_name)
    queries: list[dict[str, object]] = []
    audit: list[dict[str, object]] = []
    quotas: dict[str, object] = {}
    parents = profile.get("extends", [])
    if isinstance(parents, str):
        parents = [parents]
    for parent in parents if isinstance(parents, list) else []:
        parent_queries, parent_audit, parent_quotas = _phase18a_profile_queries(
            payload,
            str(parent),
            project,
            domain,
            team,
            environment,
            purpose,
            seen,
        )
        queries = _phase17a_merge_queries(queries, parent_queries)
        audit.extend(parent_audit)
        quotas.update(parent_quotas)
    direct, direct_audit = _phase18a_query_list_from_container(profile, project, domain, team, environment, purpose)
    before = len(queries)
    queries = _phase17a_merge_queries(queries, direct)
    if isinstance(profile.get("quotas", {}), dict):
        quotas.update(profile.get("quotas", {}))
    audit.extend(direct_audit)
    audit.append(
        {
            "profile": profile_name,
            "extends": [str(parent) for parent in parents] if isinstance(parents, list) else [],
            "added": len(queries) - before,
            "levels": ["global", "domain", "project", "team", "environment"],
            "description": str(profile.get("description", "")),
        }
    )
    return queries, audit, quotas


def _phase18a_apply_query_quotas(
    queries: list[dict[str, object]],
    quotas: dict[str, object] | None = None,
) -> tuple[list[dict[str, object]], dict[str, object]]:
    quotas = quotas or {}
    limits = {
        "max_per_domain": int(quotas.get("max_per_domain", 10_000) or 10_000),
        "max_per_project": int(quotas.get("max_per_project", 10_000) or 10_000),
        "max_per_team": int(quotas.get("max_per_team", 10_000) or 10_000),
        "max_recent": int(quotas.get("max_recent", 10_000) or 10_000),
        "max_historical": int(quotas.get("max_historical", 10_000) or 10_000),
    }
    counters = {key: {} for key in ["domain", "project", "team", "recency"]}
    kept: list[dict[str, object]] = []
    skipped: list[dict[str, object]] = []
    for row in queries:
        domain = str(row.get("domain", row.get("scope_key", ""))) if row.get("scope_level") == "domain" or row.get("domain") else ""
        project = str(row.get("project_name", row.get("project", "")))
        team = str(row.get("team", ""))
        recency = str(row.get("recency", row.get("sample_age", "")) or "")
        checks = []
        if domain:
            checks.append(("domain", domain, "max_per_domain"))
        if project:
            checks.append(("project", project, "max_per_project"))
        if team:
            checks.append(("team", team, "max_per_team"))
        if recency == "recent":
            checks.append(("recency", "recent", "max_recent"))
        if recency == "historical":
            checks.append(("recency", "historical", "max_historical"))
        blocked = ""
        for kind, key, limit_name in checks:
            if counters[kind].get(key, 0) >= limits[limit_name]:
                blocked = limit_name
                break
        if blocked:
            skipped.append({"query_id": row.get("query_id", ""), "reason": blocked})
            continue
        kept.append(row)
        for kind, key, _ in checks:
            counters[kind][key] = counters[kind].get(key, 0) + 1
    return kept, {"quotas": limits, "kept": len(kept), "skipped": skipped, "counters": counters}


def _phase18a_load_query_sets(
    self,
    project: str | None = None,
    purpose: str | None = None,
    profile: str | None = None,
    domain: str | None = None,
    team: str | None = None,
    environment: str | None = None,
    quotas: dict[str, object] | None = None,
) -> dict[str, object]:
    payload = _phase17b_raw_query_sets(self)
    if not purpose:
        base = _ORIGINAL_PHASE18A_LOAD_QUERY_SETS(self, project=project, purpose=purpose, profile=profile, domain=domain)
        base["phase"] = "phase18a"
        base["hierarchy_supported"] = True
        return base
    base_queries, hierarchy_audit = _phase18a_query_list_from_container(payload, project, domain, team, environment, purpose)
    inherited_queries: list[dict[str, object]] = []
    inheritance: list[dict[str, object]] = []
    inherited_quotas: dict[str, object] = {}
    if profile:
        inherited_queries, inheritance, inherited_quotas = _phase18a_profile_queries(
            payload,
            profile,
            project,
            domain,
            team,
            environment,
            purpose,
        )
    query_quotas = {}
    if isinstance(payload.get("quotas", {}), dict):
        query_quotas.update(payload.get("quotas", {}))
    query_quotas.update(inherited_quotas)
    query_quotas.update(quotas or {})
    queries = _phase17a_merge_queries(base_queries, inherited_queries)
    queries, quota_audit = _phase18a_apply_query_quotas(queries, query_quotas)
    return {
        "version": payload.get("version", "fallback"),
        "phase": "phase18a",
        "project": project or "",
        "domain": domain or "",
        "team": team or "",
        "environment": environment or "",
        "profile": profile or "",
        "purpose": purpose,
        "queries": queries,
        "query_count": len(queries),
        "hierarchy_levels": ["global", "domain", "project", "team", "environment"],
        "hierarchy_audit": hierarchy_audit,
        "inheritance_audit": inheritance,
        "query_profile_resolution": {
            "profile": profile or "",
            "resolved_order": [row.get("profile", "") for row in inheritance if isinstance(row, dict) and row.get("profile")],
            "overrides": {"domain": domain or "", "project": project or "", "team": team or "", "environment": environment or ""},
        },
        "quota_audit": quota_audit,
        "resolved_overrides": {
            "global": True,
            "domain": bool(domain),
            "project": bool(project),
            "team": bool(team),
            "environment": bool(environment),
            "profile": profile or "",
        },
    }


def _phase18a_run_query_set(
    self,
    memory_store=None,
    project: str | None = None,
    purpose: str = "retrieval_impact",
    cycle_id: str | None = None,
    action: str | None = None,
    record_query: bool = False,
    recorded_by: str = "",
    dry_run: bool = True,
    profile: str | None = None,
    domain: str | None = None,
    team: str | None = None,
    environment: str | None = None,
    query_quotas: dict[str, object] | None = None,
    **kwargs,
) -> dict[str, object]:
    query_set = _phase18a_load_query_sets(
        self,
        project=project,
        purpose=purpose,
        profile=profile,
        domain=domain,
        team=team,
        environment=environment,
        quotas=query_quotas,
    )
    # Reuse the PHASE 17B runner for execution, then replace the resolved query set/audit with the richer hierarchy.
    base = _ORIGINAL_PHASE18A_RUN_QUERY_SET(
        self,
        memory_store=memory_store,
        project=project,
        purpose=purpose,
        cycle_id=cycle_id,
        action=action,
        record_query=record_query,
        recorded_by=recorded_by,
        dry_run=dry_run,
        profile=profile,
        domain=domain,
        **kwargs,
    )
    existing_results = base.get("results", []) if isinstance(base.get("results", []), list) else []
    existing_by_id = {str(row.get("query_id", "")): row for row in existing_results if isinstance(row, dict)}
    seen_result_ids: set[str] = set()
    results = []
    for query in query_set.get("queries", []) if isinstance(query_set.get("queries", []), list) else []:
        query_id = str(query.get("query_id", ""))
        if query_id in existing_by_id:
            item = dict(existing_by_id[query_id])
            item["team"] = team or str(query.get("team", ""))
            item["environment"] = environment or str(query.get("environment", ""))
            results.append(item)
            seen_result_ids.add(query_id)
            continue
        # For profile-only rows not seen by the 17B runner, run a direct audit.
        audit = _ORIGINAL_PHASE18A_RETRIEVAL_IMPACT(
            self,
            memory_store=memory_store,
            project=project,
            query=str(query.get("query", "")),
            cycle_id=cycle_id,
            before_after=bool(query.get("before_after", False)),
            action=action or str(query.get("action", "")) or "impact",
            record_query=record_query,
            recorded_by=recorded_by,
            dry_run=dry_run,
        )
        results.append(
            {
                "query_id": query_id,
                "purpose": purpose,
                "profile": profile or "",
                "domain": domain or "",
                "team": team or str(query.get("team", "")),
                "environment": environment or str(query.get("environment", "")),
                "action": action or str(query.get("action", "")) or "impact",
                "query": str(query.get("query", "")),
                "sampled_from_history": bool(query.get("sampled_from_history", False)),
                "risk_preview": audit.get("risk_preview", {}),
                "delta": audit.get("delta", {}),
                "audit": audit,
            }
        )
        seen_result_ids.add(query_id)
    for row in existing_results:
        if not isinstance(row, dict):
            continue
        query_id = str(row.get("query_id", ""))
        if query_id and query_id not in seen_result_ids:
            results.append(row)
    base["phase"] = "phase18a"
    base["query_set"] = query_set
    base["query_count"] = len(results)
    base["results"] = results
    base["query_profile_resolution"] = query_set.get("query_profile_resolution", {})
    base["hierarchy_audit"] = query_set.get("hierarchy_audit", [])
    base["quota_audit"] = query_set.get("quota_audit", {})
    return base


def _phase18a_retrieval_impact_audit(
    self,
    *args,
    query_set: bool = False,
    query_purpose: str = "retrieval_impact",
    query_profile: str | None = None,
    domain: str | None = None,
    team: str | None = None,
    environment: str | None = None,
    query_quotas: dict[str, object] | None = None,
    **kwargs,
):
    if query_set:
        return _phase18a_run_query_set(
            self,
            memory_store=kwargs.get("memory_store") if "memory_store" in kwargs else (args[0] if args else None),
            project=kwargs.get("project"),
            purpose=query_purpose,
            cycle_id=kwargs.get("cycle_id"),
            action=kwargs.get("action"),
            record_query=bool(kwargs.get("record_query", False)),
            recorded_by=str(kwargs.get("recorded_by", "")),
            dry_run=bool(kwargs.get("dry_run", True)),
            profile=query_profile,
            domain=domain,
            team=team,
            environment=environment,
            query_quotas=query_quotas,
            sample_history=bool(kwargs.get("sample_history", False)),
            sample_limit=int(kwargs.get("sample_limit", 5) or 5),
            sample_since_seconds=kwargs.get("sample_since_seconds"),
            balance_history=bool(kwargs.get("balance_history", False)),
            balance_by=kwargs.get("balance_by"),
            history_max_per_bucket=int(kwargs.get("history_max_per_bucket", 2) or 2),
            history_recent_ratio=float(kwargs.get("history_recent_ratio", 0.6) or 0.6),
        )
    return _ORIGINAL_PHASE18A_RETRIEVAL_IMPACT(
        self,
        *args,
        query_set=False,
        query_purpose=query_purpose,
        query_profile=query_profile,
        domain=domain,
        **kwargs,
    )


def _phase18a_cleanup_batch_lifecycle(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    max_age_hours: float | None = None,
) -> list[dict[str, object]]:
    now = time.time()
    applied_batch_ids = {
        str(row.get("batch_id", ""))
        for row in iter_jsonl(_phase17b_cleanup_batch_path(self))
        if str(row.get("status", "")) == "applied"
    }
    lifecycle_marks = list(iter_jsonl(_phase18a_cleanup_batch_lifecycle_path(self)))
    marked = {(str(row.get("batch_id", "")), str(row.get("status", ""))) for row in lifecycle_marks}
    rows = []
    for row in iter_jsonl(_phase17b_cleanup_batch_path(self)):
        if str(row.get("event_type", "")) != "study_override_cleanup_batch":
            continue
        batch_id = str(row.get("batch_id", ""))
        targets = row.get("targets", []) if isinstance(row.get("targets", []), list) else []
        projects = sorted({str(item.get("project_name", "")) for item in targets if isinstance(item, dict) and item.get("project_name")})
        cycles = sorted({str(item.get("cycle_id", "")) for item in targets if isinstance(item, dict) and item.get("cycle_id")})
        if cycle_id and cycle_id not in cycles and str(row.get("cycle_id", "")) != cycle_id:
            continue
        if project_name and project_name not in projects and str(row.get("project_name", "")) != project_name:
            continue
        age_hours = max((now - float(row.get("timestamp", 0.0) or 0.0)) / 3600.0, 0.0)
        status = str(row.get("status", "preview"))
        lifecycle_status = status
        if batch_id in applied_batch_ids:
            lifecycle_status = "applied"
        elif (batch_id, "cleaned") in marked:
            lifecycle_status = "cleaned"
        elif (batch_id, "expired") in marked:
            lifecycle_status = "expired"
        elif status == "confirmed" and max_age_hours is not None and age_hours >= float(max_age_hours):
            lifecycle_status = "expired"
        elif status == "confirmed":
            lifecycle_status = "pending"
        item = dict(row)
        item.update(
            {
                "lifecycle_status": lifecycle_status,
                "age_hours": round(age_hours, 4),
                "projects": projects,
                "cycles": cycles,
            }
        )
        rows.append(item)
    return rows


def _phase18a_expire_cleanup_batches(
    self,
    cycle_id: str | None = None,
    project_name: str | None = None,
    max_age_hours: float | None = None,
    clean_expired: bool = False,
    dry_run: bool = True,
    requester: str = "",
    reason: str = "",
) -> dict[str, object]:
    lifecycle = _phase18a_cleanup_batch_lifecycle(self, cycle_id=cycle_id, project_name=project_name, max_age_hours=max_age_hours)
    targets = [row for row in lifecycle if row.get("lifecycle_status") == "expired"]
    run_id = f"study_cleanup_batch_expire_{int(time.time() * 1000)}"
    status = "cleaned" if clean_expired else "expired"
    rows = []
    for target in targets:
        rows.append(
            {
                "event_type": "study_cleanup_batch_lifecycle",
                "phase": "phase18a",
                "run_id": run_id,
                "timestamp": time.time(),
                "batch_id": target.get("batch_id", ""),
                "status": status,
                "cycle_id": cycle_id or "",
                "project_name": project_name or "",
                "requester": requester,
                "reason": reason or ("clean_expired_cleanup_batch" if clean_expired else "expire_cleanup_batch"),
                "age_hours": target.get("age_hours", 0.0),
                "planned_overrides": target.get("planned", 0),
            }
        )
    if not dry_run:
        for row in rows:
            _append_jsonl(_phase18a_cleanup_batch_lifecycle_path(self), row)
    return {
        "event_type": "study_cleanup_batch_lifecycle",
        "phase": "phase18a",
        "run_id": run_id,
        "dry_run": dry_run,
        "mode": "clean_expired" if clean_expired else "expire_pending",
        "planned": len(rows),
        "applied": 0 if dry_run else len(rows),
        "targets": targets,
        "rows": rows,
        "filters": {"cycle_id": cycle_id or "", "project_name": project_name or "", "max_age_hours": max_age_hours},
    }


def _phase18a_cleanup_budget_overrides(
    self,
    *args,
    expire_batches: bool = False,
    cleanup_batch_age_hours: float | None = None,
    clean_expired_batches: bool = False,
    **kwargs,
) -> dict[str, object]:
    if expire_batches:
        return _phase18a_expire_cleanup_batches(
            self,
            cycle_id=kwargs.get("cycle_id"),
            project_name=kwargs.get("project_name"),
            max_age_hours=cleanup_batch_age_hours,
            clean_expired=clean_expired_batches,
            dry_run=bool(kwargs.get("dry_run", True)),
            requester=str(kwargs.get("requester", "")),
            reason=str(kwargs.get("reason", "")),
        )
    result = _ORIGINAL_PHASE18A_CLEANUP_BUDGET_OVERRIDES(self, *args, **kwargs)
    result["phase"] = "phase18a"
    result["cleanup_batch_lifecycle"] = _phase18a_cleanup_batch_lifecycle(
        self,
        cycle_id=kwargs.get("cycle_id"),
        project_name=kwargs.get("project_name"),
        max_age_hours=cleanup_batch_age_hours,
    )
    return result


def _phase18a_competition_summary(self, memory_store=None, project: str | None = None) -> dict[str, object]:
    memories = list(memory_store.all_items()) if memory_store is not None and hasattr(memory_store, "all_items") else []
    groups = {"closed": [], "archived": [], "ungoverned": [], "trusted": [], "low_trust": []}
    for item in memories:
        tags = {str(tag) for tag in getattr(item, "semantic_tags", [])}
        if project and f"study:project:{project}" not in tags:
            continue
        row = {"memory_id": getattr(item, "memory_id", ""), "tags": sorted(tags), "confidence": getattr(item, "confidence", 0.0)}
        if "study:cycle_state:closed" in tags:
            groups["closed"].append(row)
        if "study:cycle_state:archived" in tags:
            groups["archived"].append(row)
        if "study:approved" in tags and not any(tag.startswith("study:cycle_state:") for tag in tags):
            groups["ungoverned"].append(row)
        if "study:trust:high" in tags or "study:source_kind:test" in tags or "study:source_kind:doc" in tags:
            groups["trusted"].append(row)
        if "study:trust:low" in tags:
            groups["low_trust"].append(row)
    return {
        "phase": "phase18a",
        "project": project or "",
        "counts": {key: len(value) for key, value in groups.items()},
        "competition_present": bool(groups["closed"] and (groups["archived"] or groups["ungoverned"])),
        "governance_maturity": "mixed" if groups["closed"] and groups["ungoverned"] else "governed" if groups["closed"] else "unknown",
        "groups": {key: value[:8] for key, value in groups.items()},
    }


def _phase18a_governance_dashboard(
    self,
    cycle_id: str | None = None,
    project: str | None = None,
    since_seconds: float | None = None,
    limit: int = 10,
    dry_run: bool = True,
) -> dict[str, object]:
    window = _phase17b_history_window(
        self,
        cycle_id=cycle_id,
        project=project,
        since_seconds=since_seconds,
        limit=200,
        aggregate=True,
    )
    aggregate = window.get("aggregate", {}) if isinstance(window.get("aggregate", {}), dict) else {}
    lifecycle = _phase18a_cleanup_batch_lifecycle(self, cycle_id=cycle_id, project_name=project, max_age_hours=24)
    decision_apps = [
        row for row in iter_jsonl(_phase17a_decision_apply_index_path(self))
        if (not cycle_id or str(row.get("cycle_id", "")) == cycle_id)
    ]
    if project:
        decision_apps = [row for row in decision_apps if project in [str(item) for item in row.get("projects", [])] or str(row.get("project_name", "")) == project or not row.get("projects")]
    query_runs = [
        row for row in iter_jsonl(_phase17a_query_set_run_path(self))
        if (not cycle_id or str(row.get("cycle_id", "")) == cycle_id) and (not project or str(row.get("project_name", "")) == project)
    ]
    top_projects = aggregate.get("top_projects", []) if isinstance(aggregate.get("top_projects", []), list) else []
    top_cycles = aggregate.get("top_cycles", []) if isinstance(aggregate.get("top_cycles", []), list) else []
    dashboard = {
        "event_type": "study_governance_dashboard",
        "phase": "phase18a",
        "timestamp": time.time(),
        "cycle_id": cycle_id or "",
        "project": project or "",
        "dry_run": dry_run,
        "top_projects_active": top_projects[:limit],
        "top_cycles_with_bypass": [row for row in top_cycles if "bypass" in str(row.get("key", "")).lower()][:limit] or top_cycles[:limit],
        "top_decision_files_applied": [
            {
                "decision_file": row.get("decision_file", ""),
                "cycle_id": row.get("cycle_id", ""),
                "applied": row.get("applied", 0),
                "reviewer": row.get("reviewer", ""),
            }
            for row in decision_apps[-limit:]
        ],
        "query_set_runs_by_project": aggregate.get("by_project", {}),
        "query_set_runs": query_runs[-limit:],
        "cleanup_batches": {
            "pending": len([row for row in lifecycle if row.get("lifecycle_status") == "pending"]),
            "expired": len([row for row in lifecycle if row.get("lifecycle_status") == "expired"]),
            "cleaned": len([row for row in lifecycle if row.get("lifecycle_status") == "cleaned"]),
            "rows": lifecycle[:limit],
        },
        "history_aggregate": aggregate,
    }
    if not dry_run:
        _append_jsonl(_phase18a_dashboard_path(self), dashboard)
    return dashboard


def _phase18a_format_compact_grouped_diff(diff: dict[str, object], grouped: dict[str, object]) -> str:
    details = grouped.get("details", {}) if isinstance(grouped.get("details", {}), dict) else {}
    lines = [
        "## Study Mode Grouped Diff",
        f"- Cycles: `{diff.get('cycle_id_a', '')}` -> `{diff.get('cycle_id_b', '')}`",
        f"- Source/claim delta: `+{len(diff.get('sources_added', []) if isinstance(diff.get('sources_added', []), list) else [])}/-{len(diff.get('sources_removed', []) if isinstance(diff.get('sources_removed', []), list) else [])}` sources, `+{len(diff.get('claims_added', []) if isinstance(diff.get('claims_added', []), list) else [])}/-{len(diff.get('claims_removed', []) if isinstance(diff.get('claims_removed', []), list) else [])}` claims",
        f"- Decisions changed: `{len(diff.get('decisions_changed', []) if isinstance(diff.get('decisions_changed', []), list) else [])}`",
        "",
        "| Group | Key | Count | Sample changes |",
        "| --- | --- | ---: | --- |",
    ]
    for group_key, title in [("by_source", "source"), ("by_reviewer", "reviewer"), ("by_priority", "priority"), ("by_state", "state")]:
        group = details.get(group_key, {}) if isinstance(details.get(group_key, {}), dict) else {}
        for key, rows in sorted(group.items()):
            rows = rows if isinstance(rows, list) else []
            sample = "; ".join(
                f"{row.get('review_id', '')}:{row.get('from', '')}->{row.get('to', '')}"
                for row in rows[:3]
                if isinstance(row, dict)
            )
            lines.append(f"| {title} | `{key}` | {len(rows)} | {sample or '-'} |")
    filters = diff.get("filters", {}) if isinstance(diff.get("filters", {}), dict) else {}
    if filters:
        lines.extend(["", "### Persisted Filters"])
        for key, value in sorted(filters.items()):
            if value:
                lines.append(f"- `{key}`: `{value}`")
    return "\n".join(lines).strip()


def _phase18a_compare_cycles(
    self,
    cycle_id_a: str,
    cycle_id_b: str,
    *args,
    export_markdown: bool = False,
    compact_markdown: bool = True,
    **kwargs,
) -> dict[str, object]:
    base = _ORIGINAL_PHASE18A_COMPARE_CYCLES(
        self,
        cycle_id_a,
        cycle_id_b,
        *args,
        export_markdown=False,
        compact_markdown=compact_markdown,
        **kwargs,
    )
    human = base.get("human_diff", {}) if isinstance(base.get("human_diff", {}), dict) else {}
    grouped = base.get("grouped_human_diff", {}).get("grouped", {}) if isinstance(base.get("grouped_human_diff", {}), dict) else _phase17b_grouped_diff(human)
    markdown = _phase18a_format_compact_grouped_diff(human, grouped if isinstance(grouped, dict) else {})
    base.setdefault("grouped_human_diff", {})
    if isinstance(base["grouped_human_diff"], dict):
        base["grouped_human_diff"]["study_mode_markdown"] = markdown
        base["grouped_human_diff"]["filters_persisted"] = human.get("filters", {})
    if export_markdown:
        run_id = f"study_grouped_diff_{int(time.time() * 1000)}"
        path = _phase17a_grouped_diff_dir(self) / f"grouped_diff_{cycle_id_a}_to_{cycle_id_b}_phase18a_{int(time.time() * 1000)}.md"
        index = {
            "event_type": "study_grouped_diff_export",
            "phase": "phase18a",
            "run_id": run_id,
            "timestamp": time.time(),
            "cycle_id_a": cycle_id_a,
            "cycle_id_b": cycle_id_b,
            "path": str(path),
            "filters": human.get("filters", {}),
            "dry_run": bool(kwargs.get("dry_run", True)),
            "compact": True,
            "study_mode_compact": True,
        }
        if not kwargs.get("dry_run", True):
            path.write_text(markdown, encoding="utf-8")
            _append_jsonl(_phase17a_grouped_diff_index_path(self), index)
        base["grouped_human_diff"]["export"] = {"path": str(path), "index": index, "applied": not kwargs.get("dry_run", True)}
    return base


def _phase18a_history_window(
    self,
    *args,
    aggregate: bool = False,
    dashboard: bool = False,
    **kwargs,
) -> dict[str, object]:
    window = _ORIGINAL_PHASE18A_HISTORY_WINDOW(self, *args, aggregate=aggregate, **kwargs)
    if dashboard:
        window["dashboard"] = _phase18a_governance_dashboard(
            self,
            cycle_id=kwargs.get("cycle_id"),
            project=kwargs.get("project"),
            since_seconds=kwargs.get("since_seconds"),
            limit=int(kwargs.get("limit", 20) or 20),
        )
    return window


def _phase18a_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE18A_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    base["cleanup_batch_lifecycle"] = _phase18a_cleanup_batch_lifecycle(self, cycle_id=cycle_id, max_age_hours=24)
    base["patch_suggestions"] = [
        row for row in iter_jsonl(_phase18a_patch_suggestions_path(self))
        if str(row.get("cycle_id", "")) == cycle_id
    ]
    base["competition_summary"] = _phase18a_competition_summary(self, memory_store=memory_store)
    return base


def _phase18a_inspect(
    self,
    *args,
    include_suggested_patches=False,
    include_cleanup_batch_lifecycle=False,
    include_query_resolution=False,
    include_governance_dashboard=False,
    include_competition_summary=False,
    decision_file: str | None = None,
    query_team: str | None = None,
    query_environment: str | None = None,
    cleanup_batch_age_hours: float | None = None,
    **kwargs,
):
    payload = _ORIGINAL_PHASE18A_INSPECT(self, *args, **kwargs)
    cycle_id = kwargs.get("cycle_id")
    project = kwargs.get("project")
    if include_suggested_patches:
        if decision_file:
            payload["suggested_patches"] = _phase18a_suggest_decision_file_patches(
                self,
                decision_file,
                cycle_id=str(cycle_id) if cycle_id else None,
                dry_run=True,
            )
        else:
            payload["suggested_patches"] = list(iter_jsonl(_phase18a_patch_suggestions_path(self)))[-int(kwargs.get("limit", 20) or 20):]
    if include_cleanup_batch_lifecycle:
        payload["cleanup_batch_lifecycle"] = _phase18a_cleanup_batch_lifecycle(
            self,
            cycle_id=str(cycle_id) if cycle_id else None,
            project_name=project,
            max_age_hours=cleanup_batch_age_hours,
        )
    if include_query_resolution:
        payload["query_profile_resolution"] = _phase18a_load_query_sets(
            self,
            project=project,
            purpose=kwargs.get("query_purpose") or "cycle_audit",
            profile=kwargs.get("query_profile"),
            domain=kwargs.get("domain"),
            team=query_team,
            environment=query_environment,
        )
    if include_governance_dashboard:
        payload["governance_dashboard"] = _phase18a_governance_dashboard(
            self,
            cycle_id=str(cycle_id) if cycle_id else None,
            project=project,
            since_seconds=kwargs.get("history_since_seconds"),
            limit=int(kwargs.get("limit", 20) or 20),
        )
    if include_competition_summary:
        payload["competition_summary"] = _phase18a_competition_summary(
            self,
            memory_store=kwargs.get("memory_store"),
            project=project,
        )
    if payload.get("canonical_query_sets") is not None:
        payload["canonical_query_sets"] = _phase18a_load_query_sets(
            self,
            project=project,
            purpose=kwargs.get("query_purpose"),
            profile=kwargs.get("query_profile"),
            domain=kwargs.get("domain"),
            team=query_team,
            environment=query_environment,
        )
    payload["phase18a"] = {
        "suggested_patches": bool(include_suggested_patches),
        "cleanup_batch_lifecycle": bool(include_cleanup_batch_lifecycle),
        "query_resolution": bool(include_query_resolution),
        "governance_dashboard": bool(include_governance_dashboard),
        "competition_summary": bool(include_competition_summary),
    }
    return payload


def _phase18a_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE18A_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    summary = _phase18a_cycle_summary(self, cycle_id)
    dashboard = _phase18a_governance_dashboard(self, cycle_id=cycle_id, limit=8)
    cleanup_lifecycle = _phase18a_cleanup_batch_lifecycle(self, cycle_id=cycle_id, max_age_hours=24)
    query_sets = _phase18a_load_query_sets(self, project=None, purpose="cycle_audit")
    extra = [
        "",
        "## PHASE 18A Study Mode Readiness",
        f"- Suggested patch suggestions: `{len(summary.get('patch_suggestions', []) if isinstance(summary.get('patch_suggestions', []), list) else [])}`",
        f"- Cleanup batches pending/expired: `{dashboard.get('cleanup_batches', {}).get('pending', 0) if isinstance(dashboard.get('cleanup_batches', {}), dict) else 0}` / `{dashboard.get('cleanup_batches', {}).get('expired', 0) if isinstance(dashboard.get('cleanup_batches', {}), dict) else 0}`",
        f"- Query hierarchy levels: `{', '.join(query_sets.get('hierarchy_levels', []) if isinstance(query_sets.get('hierarchy_levels', []), list) else [])}`",
        f"- Dashboard active projects: `{len(dashboard.get('top_projects_active', []) if isinstance(dashboard.get('top_projects_active', []), list) else [])}`",
        f"- Evidence competition present: `{summary.get('competition_summary', {}).get('competition_present', False) if isinstance(summary.get('competition_summary', {}), dict) else False}`",
    ]
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["summary"] = summary
    base["governance_dashboard"] = dashboard
    base["cleanup_batch_lifecycle"] = cleanup_lifecycle
    base["query_profile_resolution"] = query_sets
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["phase"] = "phase18a"
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": summary.get("projects", []),
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    return base


StudyEngine.cycle_summary = _phase18a_cycle_summary
StudyEngine.cleanup_budget_overrides = _phase18a_cleanup_budget_overrides
StudyEngine.retrieval_impact_audit = _phase18a_retrieval_impact_audit
StudyEngine.inspect = _phase18a_inspect
StudyEngine.compare_cycles = _phase18a_compare_cycles
StudyEngine.export_cycle_report = _phase18a_export_cycle_report
StudyEngine.load_query_sets = _phase18a_load_query_sets
StudyEngine.run_query_set = _phase18a_run_query_set
StudyEngine.validate_decision_file = _phase18a_validate_decision_file
StudyEngine.apply_decision_file = _phase18a_apply_decision_file
StudyEngine.suggest_decision_file_patches = _phase18a_suggest_decision_file_patches
StudyEngine.governance_history_window = _phase18a_history_window
StudyEngine.governance_dashboard = _phase18a_governance_dashboard


# --- PHASE 18B extensions -------------------------------------------------

_ORIGINAL_PHASE18B_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE18B_CLEANUP_BUDGET_OVERRIDES = StudyEngine.cleanup_budget_overrides
_ORIGINAL_PHASE18B_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE18B_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE18B_COMPARE_CYCLES = StudyEngine.compare_cycles
_ORIGINAL_PHASE18B_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE18B_LOAD_QUERY_SETS = StudyEngine.load_query_sets
_ORIGINAL_PHASE18B_RUN_QUERY_SET = StudyEngine.run_query_set
_ORIGINAL_PHASE18B_VALIDATE_DECISION_FILE = StudyEngine.validate_decision_file
_ORIGINAL_PHASE18B_APPLY_DECISION_FILE = StudyEngine.apply_decision_file
_ORIGINAL_PHASE18B_SUGGEST_PATCHES = StudyEngine.suggest_decision_file_patches
_ORIGINAL_PHASE18B_HISTORY_WINDOW = StudyEngine.governance_history_window
_ORIGINAL_PHASE18B_DASHBOARD = StudyEngine.governance_dashboard


def _phase18b_patch_preview_dir(self) -> Path:
    path = self.runtime / "study_decision_patch_previews"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _phase18b_patch_preview_index_path(self) -> Path:
    return self.runtime / "study_decision_patch_preview_index.jsonl"


def _phase18b_batch_patch_index_path(self) -> Path:
    return self.runtime / "study_batch_patch_applications.jsonl"


def _phase18b_dashboard_dir(self) -> Path:
    path = self.runtime / "study_dashboards"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _phase18b_retention_path(self) -> Path:
    return self.runtime / "study_operational_retention.jsonl"


def _phase18b_compact_rows(rows: list[dict[str, object]], retain: int | None, retain_days: float | None) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    now = time.time()
    indexed = [(index, row) for index, row in enumerate(rows) if isinstance(row, dict)]
    if retain_days is not None:
        floor = now - (float(retain_days) * 86400)
        indexed = [(index, row) for index, row in indexed if float(row.get("timestamp", now) or now) >= floor]
    if retain is not None and int(retain) >= 0:
        indexed = indexed[-int(retain):]
    keep_indexes = {index for index, _ in indexed}
    kept = [row for index, row in enumerate(rows) if index in keep_indexes]
    removed = [row for index, row in enumerate(rows) if index not in keep_indexes]
    return kept, removed


def _phase18b_apply_suggestions_to_payload(payload: dict[str, object], suggestions: list[dict[str, object]]) -> dict[str, object]:
    patched = json.loads(json.dumps(payload))
    comments = patched.setdefault("comments", {})
    reviewers = patched.setdefault("reviewers", {})
    if not isinstance(comments, dict):
        patched["comments"] = comments = {}
    if not isinstance(reviewers, dict):
        patched["reviewers"] = reviewers = {}

    replace_ids: dict[str, str] = {}
    remove_ids: set[str] = set()
    canonical_decisions: dict[str, str] = {}
    for suggestion in suggestions:
        if not isinstance(suggestion, dict):
            continue
        review_id = str(suggestion.get("review_id", ""))
        action = str(suggestion.get("suggested_action", ""))
        fix = suggestion.get("suggested_fix", {}) if isinstance(suggestion.get("suggested_fix", {}), dict) else {}
        if action == "replace_review_id" and fix.get("review_id"):
            replace_ids[review_id] = str(fix.get("review_id", ""))
        elif action == "remove_unknown_review_id":
            remove_ids.add(review_id)
        elif action in {"choose_single_decision", "normalize_status"}:
            canonical_decisions[review_id] = str(suggestion.get("normalized_status", "pending"))
        elif action == "add_reviewer" and review_id:
            reviewers[review_id] = str((fix.get("reviewers", {}) if isinstance(fix.get("reviewers", {}), dict) else {}).get(review_id, "TODO_REVIEWER"))
        elif action == "add_comment" and review_id:
            comments[review_id] = str((fix.get("comments", {}) if isinstance(fix.get("comments", {}), dict) else {}).get(review_id, "TODO_COMMENT"))

    def normalize_id(value: object) -> str:
        raw = str(value).strip()
        return replace_ids.get(raw, raw)

    original_items = patched.get("items", []) if isinstance(patched.get("items", []), list) else []
    new_items: list[dict[str, object]] = []
    seen_items: set[str] = set()
    for item in original_items:
        if not isinstance(item, dict):
            continue
        review_id = normalize_id(item.get("review_id", ""))
        if not review_id or review_id in remove_ids or review_id in seen_items:
            continue
        new_item = dict(item)
        new_item["review_id"] = review_id
        if review_id in canonical_decisions:
            new_item["decision"] = canonical_decisions[review_id]
        else:
            new_item["decision"] = _phase17a_normalize_decision(new_item.get("decision", new_item.get("state", "")))
        new_items.append(new_item)
        seen_items.add(review_id)
    patched["items"] = new_items

    item_ids = {str(item.get("review_id", "")) for item in new_items}
    for list_name in ["approve", "reject", "reopen"]:
        values = patched.get(list_name, [])
        if not isinstance(values, list):
            patched[list_name] = []
            continue
        deduped = []
        seen: set[str] = set()
        for raw in values:
            review_id = normalize_id(raw)
            if not review_id or review_id in remove_ids or review_id in item_ids or review_id in seen:
                continue
            deduped.append(review_id)
            seen.add(review_id)
        patched[list_name] = deduped

    for old_id, new_id in replace_ids.items():
        if old_id in comments and new_id not in comments:
            comments[new_id] = comments.get(old_id, "")
        if old_id in reviewers and new_id not in reviewers:
            reviewers[new_id] = reviewers.get(old_id, "")
    for suggestion in suggestions:
        if not isinstance(suggestion, dict):
            continue
        review_id = replace_ids.get(str(suggestion.get("review_id", "")), str(suggestion.get("review_id", "")))
        if suggestion.get("suggested_action") == "add_reviewer" and review_id:
            reviewers.setdefault(review_id, "TODO_REVIEWER")
        if suggestion.get("suggested_action") == "add_comment" and review_id:
            comments.setdefault(review_id, "TODO_COMMENT")
    return patched


def _phase18b_patch_preview_path(self, decision_file: Path | str, cycle_id: str | None = None) -> Path:
    stem = Path(decision_file).stem or "decision_file"
    safe_cycle = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(cycle_id or "cycle"))
    return _phase18b_patch_preview_dir(self) / f"{stem}_{safe_cycle}_patch_preview_{int(time.time() * 1000)}.json"


def _phase18b_export_decision_patch_preview(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
    preview_path: Path | str | None = None,
    dry_run: bool = True,
    reviewer: str = "",
) -> dict[str, object]:
    source = Path(decision_file)
    suggestion = _ORIGINAL_PHASE18B_SUGGEST_PATCHES(
        self,
        source,
        cycle_id=cycle_id,
        block_size=block_size,
        block_index=block_index,
        ranges=ranges,
        review_ids=review_ids,
        max_items=max_items,
        revalidate=False,
        dry_run=True,
        reviewer=reviewer,
    )
    payload = read_json(source, default={})
    if not isinstance(payload, dict):
        payload = {}
    suggestions = suggestion.get("suggested_patches", []) if isinstance(suggestion.get("suggested_patches", []), list) else []
    patched = _phase18b_apply_suggestions_to_payload(payload, suggestions)
    target = Path(preview_path) if preview_path else _phase18b_patch_preview_path(self, source, cycle_id or suggestion.get("cycle_id", ""))
    revalidation: dict[str, object]
    with tempfile.TemporaryDirectory() as temp_dir:
        tmp = Path(temp_dir) / "patch_preview.json"
        tmp.write_text(json.dumps(patched, ensure_ascii=False, indent=2), encoding="utf-8")
        revalidation = _ORIGINAL_PHASE18B_VALIDATE_DECISION_FILE(
            self,
            tmp,
            cycle_id=cycle_id,
            block_size=block_size,
            block_index=block_index,
            ranges=ranges,
            review_ids=review_ids,
            max_items=max_items,
        )
    run_id = f"study_patch_preview_{int(time.time() * 1000)}"
    invalid_items = sorted((revalidation.get("errors_by_item", {}) if isinstance(revalidation.get("errors_by_item", {}), dict) else {}).keys())
    row = {
        "event_type": "study_decision_patch_preview",
        "phase": "phase18b",
        "run_id": run_id,
        "timestamp": time.time(),
        "decision_file": str(source),
        "preview_path": str(target),
        "cycle_id": str(cycle_id or suggestion.get("cycle_id", "")),
        "reviewer": reviewer,
        "patch_count": len(suggestions),
        "valid_after_patch": bool(revalidation.get("valid")),
        "remaining_invalid_items": invalid_items,
        "dry_run": dry_run,
    }
    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(patched, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_jsonl(_phase18b_patch_preview_index_path(self), row)
    return {
        "event_type": "study_decision_patch_preview",
        "phase": "phase18b",
        "run_id": run_id,
        "dry_run": dry_run,
        "decision_file": str(source),
        "preview_path": str(target),
        "patch_preview": patched,
        "suggestion": suggestion,
        "suggested_patches": suggestions,
        "items_corrected": len(suggestions),
        "remaining_invalid_items": invalid_items,
        "remaining_errors_by_item": revalidation.get("errors_by_item", {}),
        "revalidation": revalidation,
        "audit": row,
        "applied": not dry_run,
    }


def _phase18b_apply_suggested_decision_patches(
    self,
    decision_file: Path | str,
    cycle_id: str | None = None,
    reason: str = "",
    reviewer: str = "",
    dry_run: bool = True,
    block_size: int | None = None,
    block_index: int | None = None,
    ranges: list[str] | None = None,
    review_ids: list[str] | None = None,
    max_items: int | None = None,
) -> dict[str, object]:
    preview = _phase18b_export_decision_patch_preview(
        self,
        decision_file,
        cycle_id=cycle_id,
        block_size=block_size,
        block_index=block_index,
        ranges=ranges,
        review_ids=review_ids,
        max_items=max_items,
        dry_run=dry_run,
        reviewer=reviewer,
    )
    run_id = f"study_batch_patch_apply_{int(time.time() * 1000)}"
    revalidation = preview.get("revalidation", {}) if isinstance(preview.get("revalidation", {}), dict) else {}
    apply_result: dict[str, object] = {"valid": bool(revalidation.get("valid")), "planned": 0, "applied": 0}
    if revalidation.get("valid"):
        if dry_run:
            apply_result = {
                "valid": True,
                "planned": int(revalidation.get("item_count", 0) or 0),
                "applied": 0,
                "dry_run": True,
                "preview_only": True,
            }
        else:
            apply_result = _ORIGINAL_PHASE18B_APPLY_DECISION_FILE(
                self,
                Path(str(preview.get("preview_path", ""))),
                cycle_id=cycle_id,
                reason=reason or "phase18b_batch_patch_apply",
                reviewer=reviewer,
                dry_run=False,
                block_size=block_size,
                block_index=block_index,
                ranges=ranges,
                review_ids=review_ids,
                max_items=max_items,
            )
    row = {
        "event_type": "study_batch_patch_apply",
        "phase": "phase18b",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": str(cycle_id or preview.get("audit", {}).get("cycle_id", "") if isinstance(preview.get("audit", {}), dict) else cycle_id or ""),
        "decision_file": str(decision_file),
        "preview_path": preview.get("preview_path", ""),
        "reviewer": reviewer,
        "reason": reason,
        "items_corrected": preview.get("items_corrected", 0),
        "remaining_invalid_items": preview.get("remaining_invalid_items", []),
        "planned": apply_result.get("planned", 0),
        "applied": 0 if dry_run else apply_result.get("applied", 0),
        "dry_run": dry_run,
        "valid_after_patch": bool(revalidation.get("valid")),
    }
    if not dry_run:
        _append_jsonl(_phase18b_batch_patch_index_path(self), row)
    return {
        "event_type": "study_batch_patch_apply",
        "phase": "phase18b",
        "run_id": run_id,
        "dry_run": dry_run,
        "valid_after_patch": bool(revalidation.get("valid")),
        "items_corrected": preview.get("items_corrected", 0),
        "items_still_invalid": len(preview.get("remaining_invalid_items", []) if isinstance(preview.get("remaining_invalid_items", []), list) else []),
        "remaining_invalid_items": preview.get("remaining_invalid_items", []),
        "remaining_errors_by_item": preview.get("remaining_errors_by_item", {}),
        "patch_preview": preview,
        "apply_result": apply_result,
        "audit": row,
    }


def _phase18b_format_dashboard_markdown(dashboard: dict[str, object]) -> str:
    cleanup = dashboard.get("cleanup_batches", {}) if isinstance(dashboard.get("cleanup_batches", {}), dict) else {}
    lines = [
        "# Study Mode Governance Dashboard",
        "",
        f"- Cycle: `{dashboard.get('cycle_id', '') or 'all'}`",
        f"- Project: `{dashboard.get('project', '') or 'all'}`",
        f"- Cleanup batches pending/expired: `{cleanup.get('pending', 0)}` / `{cleanup.get('expired', 0)}`",
        f"- Suggested patches: `{dashboard.get('suggested_patch_count', 0)}`",
        f"- Batch patch applications: `{dashboard.get('batch_patch_apply_count', 0)}`",
        "",
        "## Top Projects",
    ]
    for row in dashboard.get("top_projects_active", []) if isinstance(dashboard.get("top_projects_active", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- `{row.get('key', '')}`: {row.get('count', 0)}")
    lines.append("")
    lines.append("## Top Cycles With Bypass")
    for row in dashboard.get("top_cycles_with_bypass", []) if isinstance(dashboard.get("top_cycles_with_bypass", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- `{row.get('key', '')}`: {row.get('count', 0)}")
    lines.append("")
    lines.append("## Query Runs")
    for row in dashboard.get("query_set_runs", []) if isinstance(dashboard.get("query_set_runs", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- `{row.get('run_id', '')}` project=`{row.get('project_name', '')}` profile=`{row.get('profile', '')}` count=`{row.get('query_count', 0)}`")
    lines.append("")
    lines.append("## Cleanup Batch Lifecycle")
    for row in cleanup.get("rows", []) if isinstance(cleanup.get("rows", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- `{row.get('batch_id', '')}` status=`{row.get('lifecycle_status', '')}` planned=`{row.get('planned', 0)}`")
    lines.append("")
    lines.append("## Patch Activity")
    for row in dashboard.get("patch_previews", []) if isinstance(dashboard.get("patch_previews", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- preview `{row.get('run_id', '')}` valid_after_patch=`{row.get('valid_after_patch', False)}` path=`{row.get('preview_path', '')}`")
    for row in dashboard.get("batch_patch_applications", []) if isinstance(dashboard.get("batch_patch_applications", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- batch `{row.get('run_id', '')}` valid_after_patch=`{row.get('valid_after_patch', False)}` applied=`{row.get('applied', 0)}`")
    return "\n".join(lines).strip() + "\n"


def _phase18b_governance_dashboard(
    self,
    cycle_id: str | None = None,
    project: str | None = None,
    since_seconds: float | None = None,
    limit: int = 10,
    dry_run: bool = True,
    markdown: bool = False,
    export_markdown: bool = False,
) -> dict[str, object]:
    dashboard = _ORIGINAL_PHASE18B_DASHBOARD(
        self,
        cycle_id=cycle_id,
        project=project,
        since_seconds=since_seconds,
        limit=limit,
        dry_run=dry_run,
    )
    dashboard["phase"] = "phase18b"
    patch_rows = [
        row for row in iter_jsonl(_phase18b_patch_preview_index_path(self))
        if (not cycle_id or str(row.get("cycle_id", "")) == cycle_id)
    ]
    batch_rows = [
        row for row in iter_jsonl(_phase18b_batch_patch_index_path(self))
        if (not cycle_id or str(row.get("cycle_id", "")) == cycle_id)
    ]
    dashboard["suggested_patch_count"] = len(patch_rows)
    dashboard["batch_patch_apply_count"] = len(batch_rows)
    dashboard["patch_previews"] = patch_rows[-limit:]
    dashboard["batch_patch_applications"] = batch_rows[-limit:]
    if markdown or export_markdown:
        dashboard_markdown = _phase18b_format_dashboard_markdown(dashboard)
        dashboard["markdown"] = dashboard_markdown
        path = _phase18b_dashboard_dir(self) / f"governance_dashboard_{cycle_id or 'all'}_{int(time.time() * 1000)}.md"
        dashboard["markdown_export"] = {"path": str(path), "applied": bool(export_markdown and not dry_run), "dry_run": dry_run}
        if export_markdown and not dry_run:
            path.write_text(dashboard_markdown, encoding="utf-8")
            _append_jsonl(_phase18a_dashboard_path(self), {**dashboard, "markdown_path": str(path)})
    return dashboard


def _phase18b_canonical_windows(self) -> dict[str, object]:
    payload = _phase17b_raw_query_sets(self)
    windows = payload.get("canonical_windows", {}) if isinstance(payload.get("canonical_windows", {}), dict) else {}
    return windows


def _phase18b_resolve_canonical_window(self, project: str | None = None, canonical_window: str | None = None) -> dict[str, object]:
    windows = _phase18b_canonical_windows(self)
    key = str(canonical_window or "")
    if not key:
        return {"selected": "", "seconds": None, "source": "none", "available": windows}
    projects = windows.get("projects", {}) if isinstance(windows.get("projects", {}), dict) else {}
    project_windows = projects.get(project, {}) if project and isinstance(projects.get(project, {}), dict) else {}
    selected = project_windows.get(key) if isinstance(project_windows, dict) else None
    source = "project" if selected is not None else "global"
    if selected is None:
        selected = (windows.get("global", {}) if isinstance(windows.get("global", {}), dict) else {}).get(key)
    seconds = None
    if isinstance(selected, dict):
        if selected.get("days") is not None:
            seconds = float(selected.get("days", 0) or 0) * 86400
        elif selected.get("hours") is not None:
            seconds = float(selected.get("hours", 0) or 0) * 3600
    return {
        "selected": key,
        "project": project or "",
        "source": source if selected is not None else "missing",
        "seconds": seconds,
        "definition": selected if isinstance(selected, dict) else {},
        "available": windows,
    }


def _phase18b_load_query_sets(
    self,
    project: str | None = None,
    purpose: str | None = None,
    profile: str | None = None,
    domain: str | None = None,
    team: str | None = None,
    environment: str | None = None,
    quotas: dict[str, object] | None = None,
    canonical_window: str | None = None,
) -> dict[str, object]:
    base = _ORIGINAL_PHASE18B_LOAD_QUERY_SETS(
        self,
        project=project,
        purpose=purpose,
        profile=profile,
        domain=domain,
        team=team,
        environment=environment,
        quotas=quotas,
    )
    base["phase"] = "phase18b"
    base["canonical_window_resolution"] = _phase18b_resolve_canonical_window(self, project=project, canonical_window=canonical_window)
    quota_audit = base.get("quota_audit", {}) if isinstance(base.get("quota_audit", {}), dict) else {}
    query_quotas = quota_audit.get("quotas", {}) if isinstance(quota_audit.get("quotas", {}), dict) else {}
    query_quotas.update(quotas or {})
    queries = base.get("queries", []) if isinstance(base.get("queries", []), list) else []
    max_per_environment = query_quotas.get("max_per_environment")
    max_per_window = query_quotas.get("max_per_window")
    if max_per_environment is not None or max_per_window is not None:
        kept = []
        counters = {"environment": {}, "canonical_window": {}}
        skipped = []
        selected_window = str(canonical_window or "")
        for query in queries:
            if not isinstance(query, dict):
                continue
            env = str(query.get("environment", environment or ""))
            if max_per_environment is not None and env:
                if counters["environment"].get(env, 0) >= int(max_per_environment):
                    skipped.append({"query_id": query.get("query_id", ""), "reason": "max_per_environment"})
                    continue
            if max_per_window is not None and selected_window:
                if counters["canonical_window"].get(selected_window, 0) >= int(max_per_window):
                    skipped.append({"query_id": query.get("query_id", ""), "reason": "max_per_window"})
                    continue
            kept.append(query)
            if env:
                counters["environment"][env] = counters["environment"].get(env, 0) + 1
            if selected_window:
                counters["canonical_window"][selected_window] = counters["canonical_window"].get(selected_window, 0) + 1
        base["queries"] = kept
        base["query_count"] = len(kept)
        base["quota_audit_18b"] = {"counters": counters, "skipped": skipped, "quotas": {"max_per_environment": max_per_environment, "max_per_window": max_per_window}}
    return base


def _phase18b_run_query_set(
    self,
    *args,
    canonical_window: str | None = None,
    query_quotas: dict[str, object] | None = None,
    **kwargs,
) -> dict[str, object]:
    project = kwargs.get("project")
    window = _phase18b_resolve_canonical_window(self, project=project, canonical_window=canonical_window)
    if canonical_window and kwargs.get("sample_since_seconds") is None and window.get("seconds") is not None:
        kwargs["sample_since_seconds"] = window.get("seconds")
    base = _ORIGINAL_PHASE18B_RUN_QUERY_SET(self, *args, query_quotas=query_quotas, **kwargs)
    base["phase"] = "phase18b"
    base["canonical_window_resolution"] = window
    if canonical_window:
        base["summary"]["canonical_window"] = canonical_window if isinstance(base.get("summary", {}), dict) else canonical_window
    return base


def _phase18b_retrieval_impact_audit(
    self,
    *args,
    canonical_window: str | None = None,
    query_quotas: dict[str, object] | None = None,
    **kwargs,
):
    if kwargs.get("query_set"):
        return _phase18b_run_query_set(
            self,
            memory_store=kwargs.get("memory_store") if "memory_store" in kwargs else (args[0] if args else None),
            project=kwargs.get("project"),
            purpose=kwargs.get("query_purpose", "retrieval_impact"),
            cycle_id=kwargs.get("cycle_id"),
            action=kwargs.get("action"),
            record_query=bool(kwargs.get("record_query", False)),
            recorded_by=str(kwargs.get("recorded_by", "")),
            dry_run=bool(kwargs.get("dry_run", True)),
            profile=kwargs.get("query_profile"),
            domain=kwargs.get("domain"),
            team=kwargs.get("team"),
            environment=kwargs.get("environment"),
            query_quotas=query_quotas,
            sample_history=bool(kwargs.get("sample_history", False)),
            sample_limit=int(kwargs.get("sample_limit", 5) or 5),
            sample_since_seconds=kwargs.get("sample_since_seconds"),
            balance_history=bool(kwargs.get("balance_history", False)),
            balance_by=kwargs.get("balance_by"),
            history_max_per_bucket=int(kwargs.get("history_max_per_bucket", 2) or 2),
            history_recent_ratio=float(kwargs.get("history_recent_ratio", 0.6) or 0.6),
            canonical_window=canonical_window,
        )
    return _ORIGINAL_PHASE18B_RETRIEVAL_IMPACT(self, *args, query_quotas=query_quotas, **kwargs)


def _phase18b_competition_weights(self) -> dict[str, object]:
    policy = read_json(self.policy_path, default=DEFAULT_STUDY_POLICY)
    cycle = policy.get("cycle_governance", {}) if isinstance(policy, dict) and isinstance(policy.get("cycle_governance", {}), dict) else {}
    competition = cycle.get("competition_policy", {}) if isinstance(cycle.get("competition_policy", {}), dict) else {}
    weights = competition.get("weights", {}) if isinstance(competition.get("weights", {}), dict) else {}
    return {
        "phase": "phase18b",
        "policy_version": policy.get("version", "fallback") if isinstance(policy, dict) else "fallback",
        "weights": weights,
        "competition_policy": competition,
    }


def _phase18b_cleanup_operational_ledgers(
    self,
    ledgers: list[str] | None = None,
    retain: int | None = None,
    retain_days: float | None = None,
    dry_run: bool = True,
    requester: str = "",
    reason: str = "",
) -> dict[str, object]:
    available = {
        "patch_suggestions": _phase18a_patch_suggestions_path(self),
        "patch_previews": _phase18b_patch_preview_index_path(self),
        "batch_patch": _phase18b_batch_patch_index_path(self),
        "cleanup_batch_lifecycle": _phase18a_cleanup_batch_lifecycle_path(self),
        "dashboards": _phase18a_dashboard_path(self),
    }
    selected = ledgers or list(available.keys())
    run_id = f"study_ledger_retention_{int(time.time() * 1000)}"
    results = []
    for name in selected:
        path = available.get(name)
        if path is None:
            results.append({"ledger": name, "found": False, "kept": 0, "removed": 0})
            continue
        rows = list(iter_jsonl(path))
        kept, removed = _phase18b_compact_rows(rows, retain=retain, retain_days=retain_days)
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept), encoding="utf-8")
        results.append({"ledger": name, "path": str(path), "found": True, "kept": len(kept), "removed": len(removed)})
    row = {
        "event_type": "study_operational_ledger_retention",
        "phase": "phase18b",
        "run_id": run_id,
        "timestamp": time.time(),
        "dry_run": dry_run,
        "requester": requester,
        "reason": reason,
        "retain": retain,
        "retain_days": retain_days,
        "results": results,
    }
    if not dry_run:
        _append_jsonl(_phase18b_retention_path(self), row)
    return {**row, "planned_removed": sum(int(result.get("removed", 0) or 0) for result in results), "applied": 0 if dry_run else sum(int(result.get("removed", 0) or 0) for result in results)}


def _phase18b_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE18B_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    base["patch_previews"] = [
        row for row in iter_jsonl(_phase18b_patch_preview_index_path(self))
        if str(row.get("cycle_id", "")) == cycle_id
    ]
    base["batch_patch_applications"] = [
        row for row in iter_jsonl(_phase18b_batch_patch_index_path(self))
        if str(row.get("cycle_id", "")) == cycle_id
    ]
    base["competition_weights"] = _phase18b_competition_weights(self)
    return base


def _phase18b_inspect(
    self,
    *args,
    include_patch_previews=False,
    include_batch_patch_status=False,
    include_markdown_dashboard=False,
    include_canonical_window=False,
    include_competition_weights=False,
    include_retention_preview=False,
    canonical_window: str | None = None,
    retention_retain: int | None = None,
    retention_retain_days: float | None = None,
    **kwargs,
):
    payload = _ORIGINAL_PHASE18B_INSPECT(self, *args, **kwargs)
    cycle_id = kwargs.get("cycle_id")
    project = kwargs.get("project")
    limit = int(kwargs.get("limit", 20) or 20)
    if include_patch_previews:
        payload["patch_previews"] = [
            row for row in iter_jsonl(_phase18b_patch_preview_index_path(self))
            if not cycle_id or str(row.get("cycle_id", "")) == str(cycle_id)
        ][-limit:]
    if include_batch_patch_status:
        payload["batch_patch_status"] = [
            row for row in iter_jsonl(_phase18b_batch_patch_index_path(self))
            if not cycle_id or str(row.get("cycle_id", "")) == str(cycle_id)
        ][-limit:]
    if include_markdown_dashboard:
        payload["markdown_dashboard"] = _phase18b_governance_dashboard(
            self,
            cycle_id=str(cycle_id) if cycle_id else None,
            project=project,
            since_seconds=kwargs.get("history_since_seconds"),
            limit=limit,
            markdown=True,
            dry_run=True,
        )
    if include_canonical_window:
        payload["canonical_window_resolution"] = _phase18b_resolve_canonical_window(self, project=project, canonical_window=canonical_window)
    if include_competition_weights:
        payload["competition_weights"] = _phase18b_competition_weights(self)
    if include_retention_preview:
        payload["ledger_retention_preview"] = _phase18b_cleanup_operational_ledgers(
            self,
            retain=retention_retain,
            retain_days=retention_retain_days,
            dry_run=True,
        )
    if payload.get("query_profile_resolution"):
        payload["query_profile_resolution"]["canonical_window_resolution"] = _phase18b_resolve_canonical_window(self, project=project, canonical_window=canonical_window)
    payload["phase18b"] = {
        "patch_previews": bool(include_patch_previews),
        "batch_patch_status": bool(include_batch_patch_status),
        "markdown_dashboard": bool(include_markdown_dashboard),
        "canonical_window": canonical_window or "",
        "competition_weights": bool(include_competition_weights),
        "retention_preview": bool(include_retention_preview),
    }
    return payload


def _phase18b_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE18B_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    dashboard = _phase18b_governance_dashboard(self, cycle_id=cycle_id, markdown=True)
    weights = _phase18b_competition_weights(self)
    extra = [
        "",
        "## PHASE 18B Study Mode Polish",
        f"- Patch previews exported: `{len([row for row in iter_jsonl(_phase18b_patch_preview_index_path(self)) if str(row.get('cycle_id', '')) == cycle_id])}`",
        f"- Batch patch applications: `{len([row for row in iter_jsonl(_phase18b_batch_patch_index_path(self)) if str(row.get('cycle_id', '')) == cycle_id])}`",
        f"- Dashboard Markdown available: `{bool(dashboard.get('markdown'))}`",
        f"- Competition weights policy: `{weights.get('policy_version', 'fallback')}`",
    ]
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["markdown_dashboard"] = dashboard.get("markdown", "")
    base["competition_weights"] = weights
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["phase"] = "phase18b"
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": base.get("summary", {}).get("projects", []) if isinstance(base.get("summary", {}), dict) else [],
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    return base


StudyEngine.cycle_summary = _phase18b_cycle_summary
StudyEngine.cleanup_budget_overrides = _ORIGINAL_PHASE18B_CLEANUP_BUDGET_OVERRIDES
StudyEngine.retrieval_impact_audit = _phase18b_retrieval_impact_audit
StudyEngine.inspect = _phase18b_inspect
StudyEngine.export_cycle_report = _phase18b_export_cycle_report
StudyEngine.load_query_sets = _phase18b_load_query_sets
StudyEngine.run_query_set = _phase18b_run_query_set
StudyEngine.validate_decision_file = _ORIGINAL_PHASE18B_VALIDATE_DECISION_FILE
StudyEngine.apply_decision_file = _ORIGINAL_PHASE18B_APPLY_DECISION_FILE
StudyEngine.suggest_decision_file_patches = _ORIGINAL_PHASE18B_SUGGEST_PATCHES
StudyEngine.export_decision_patch_preview = _phase18b_export_decision_patch_preview
StudyEngine.apply_suggested_decision_patches = _phase18b_apply_suggested_decision_patches
StudyEngine.governance_dashboard = _phase18b_governance_dashboard
StudyEngine.cleanup_operational_ledgers = _phase18b_cleanup_operational_ledgers
StudyEngine.competition_weights = _phase18b_competition_weights


# --- PHASE 19A extensions -------------------------------------------------

_ORIGINAL_PHASE19A_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE19A_CLEANUP_BUDGET_OVERRIDES = StudyEngine.cleanup_budget_overrides
_ORIGINAL_PHASE19A_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE19A_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE19A_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE19A_LOAD_QUERY_SETS = StudyEngine.load_query_sets
_ORIGINAL_PHASE19A_RUN_QUERY_SET = StudyEngine.run_query_set
_ORIGINAL_PHASE19A_VALIDATE_DECISION_FILE = StudyEngine.validate_decision_file
_ORIGINAL_PHASE19A_APPLY_DECISION_FILE = StudyEngine.apply_decision_file
_ORIGINAL_PHASE19A_DASHBOARD = StudyEngine.governance_dashboard
_ORIGINAL_PHASE19A_RETENTION = StudyEngine.cleanup_operational_ledgers
_ORIGINAL_PHASE19A_COMPETITION_WEIGHTS = StudyEngine.competition_weights


def _phase19a_promoted_preview_index_path(self) -> Path:
    return self.runtime / "study_promoted_patch_previews.jsonl"


def _phase19a_compaction_snapshot_path(self) -> Path:
    return self.runtime / "study_ledger_compaction_snapshots.jsonl"


def _phase19a_guided_runs_path(self) -> Path:
    return self.runtime / "study_mode_guided_runs.jsonl"


def _phase19a_period_dashboard_index_path(self) -> Path:
    return self.runtime / "study_period_dashboards.jsonl"


def _phase19a_official_decision_path(self, cycle_id: str) -> Path:
    clean_cycle = re.sub(r"[^A-Za-z0-9_.-]+", "_", cycle_id or "cycle")
    return _phase16b_decision_files_dir(self) / f"promoted_decision_{clean_cycle}_{int(time.time() * 1000)}.json"


def _phase19a_filter_rows(
    rows: list[dict[str, object]],
    cycle_id: str | None = None,
    project: str | None = None,
    limit: int | None = None,
) -> list[dict[str, object]]:
    filtered: list[dict[str, object]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if cycle_id and str(row.get("cycle_id", "")) != str(cycle_id):
            continue
        row_project = str(row.get("project_name", row.get("project", "")))
        if project and row_project and row_project != project:
            continue
        filtered.append(row)
    if limit is not None:
        return filtered[-int(limit):]
    return filtered


def _phase19a_period_seconds(self, period: str, project: str | None = None, canonical_window: str | None = None) -> tuple[float | None, dict[str, object]]:
    selected = str(period or "week")
    if selected == "day":
        return 86400.0, {"period": selected, "seconds": 86400.0, "source": "fixed"}
    if selected == "week":
        return 7 * 86400.0, {"period": selected, "seconds": 7 * 86400.0, "source": "fixed"}
    if selected == "project":
        window = _phase18b_resolve_canonical_window(self, project=project, canonical_window=canonical_window or "audit_window")
        return window.get("seconds"), {"period": selected, "canonical_window_resolution": window, "source": "project_window"}
    if selected == "canonical":
        window = _phase18b_resolve_canonical_window(self, project=project, canonical_window=canonical_window or "last_30d")
        return window.get("seconds"), {"period": selected, "canonical_window_resolution": window, "source": "canonical_window"}
    return None, {"period": selected, "seconds": None, "source": "all"}


def _phase19a_period_dashboard_markdown(dashboard: dict[str, object]) -> str:
    refs = dashboard.get("references", {}) if isinstance(dashboard.get("references", {}), dict) else {}
    lines = [
        "# Study Mode Period Dashboard",
        "",
        f"- Phase: `{dashboard.get('phase', '')}`",
        f"- Period: `{dashboard.get('period', '')}`",
        f"- Project: `{dashboard.get('project', '') or 'all'}`",
        f"- Cycle: `{dashboard.get('cycle_id', '') or 'all'}`",
        "",
        "## Activity",
        f"- Query set runs: `{len(dashboard.get('query_set_runs', []) if isinstance(dashboard.get('query_set_runs', []), list) else [])}`",
        f"- Decision files: `{len(refs.get('decision_files', []) if isinstance(refs.get('decision_files', []), list) else [])}`",
        f"- Reports: `{len(refs.get('reports', []) if isinstance(refs.get('reports', []), list) else [])}`",
        f"- Cleanup batches: `{len(refs.get('cleanup_batches', []) if isinstance(refs.get('cleanup_batches', []), list) else [])}`",
        "",
        "## References",
    ]
    for label in ["reports", "diffs", "decision_files", "cleanup_batches"]:
        rows = refs.get(label, []) if isinstance(refs.get(label, []), list) else []
        lines.append(f"### {label.replace('_', ' ').title()}")
        if not rows:
            lines.append("- none")
            continue
        for row in rows[:8]:
            if not isinstance(row, dict):
                continue
            path = row.get("path", row.get("decision_file_path", row.get("preview_path", "")))
            lines.append(f"- `{row.get('run_id', row.get('report_id', row.get('cleanup_batch_id', '')) )}` {path}")
    return "\n".join(lines).strip() + "\n"


def _phase19a_promote_patch_preview(
    self,
    preview_path: Path | str,
    cycle_id: str | None = None,
    output_path: Path | str | None = None,
    reviewer: str = "",
    reason: str = "",
    dry_run: bool = True,
) -> dict[str, object]:
    source = Path(preview_path)
    payload = read_json(source, default={})
    if not isinstance(payload, dict):
        payload = {}
    active_cycle_id = str(cycle_id or payload.get("cycle_id", "") or "")
    target = Path(output_path) if output_path else _phase19a_official_decision_path(self, active_cycle_id)
    run_id = f"study_patch_preview_promote_{int(time.time() * 1000)}"
    with tempfile.TemporaryDirectory() as temp_dir:
        tmp = Path(temp_dir) / "promoted_decision.json"
        promoted_payload = json.loads(json.dumps(payload))
        promoted_payload["promoted_from_patch_preview"] = str(source)
        promoted_payload["promotion"] = {
            "phase": "phase19a",
            "run_id": run_id,
            "timestamp": time.time(),
            "reviewer": reviewer,
            "reason": reason,
        }
        tmp.write_text(json.dumps(promoted_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        validation = _ORIGINAL_PHASE19A_VALIDATE_DECISION_FILE(self, tmp, cycle_id=active_cycle_id or None)
    valid = bool(validation.get("valid"))
    row = {
        "event_type": "study_patch_preview_promotion",
        "phase": "phase19a",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": active_cycle_id,
        "preview_path": str(source),
        "decision_file_path": str(target),
        "reviewer": reviewer,
        "reason": reason,
        "valid": valid,
        "planned_decisions": int(validation.get("item_count", 0) or 0),
        "dry_run": dry_run,
        "applied": bool(valid and not dry_run),
        "blocked": not valid,
    }
    if valid and not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(promoted_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        _append_jsonl(_phase19a_promoted_preview_index_path(self), row)
        _append_jsonl(
            _phase16b_decision_file_index_path(self),
            {
                "event_type": "study_decision_file_export",
                "phase": "phase19a",
                "run_id": run_id,
                "timestamp": row["timestamp"],
                "cycle_id": active_cycle_id,
                "path": str(target),
                "reviewer": reviewer,
                "reason": reason,
                "promoted_from_patch_preview": str(source),
                "item_count": row["planned_decisions"],
            },
        )
        if active_cycle_id:
            _phase15a_append_cycle_event(
                self,
                {
                    "event_type": "study_cycle",
                    "cycle_id": active_cycle_id,
                    "cycle_event": "patch_preview_promoted",
                    "run_id": run_id,
                    "timestamp": row["timestamp"],
                    "projects": _ORIGINAL_PHASE19A_CYCLE_SUMMARY(self, active_cycle_id).get("projects", []),
                    "summary": row,
                },
            )
    return {
        **row,
        "decision_file": payload,
        "validation": validation,
        "promotion_flow": ["suggest_patch", "export_patch_preview", "human_review", "promote_preview", "validate", "apply_decision_file"],
    }


def _phase19a_period_dashboard(
    self,
    period: str = "week",
    canonical_window: str | None = None,
    cycle_id: str | None = None,
    project: str | None = None,
    limit: int = 10,
    dry_run: bool = True,
    markdown: bool = False,
    export_markdown: bool = False,
) -> dict[str, object]:
    since_seconds, resolution = _phase19a_period_seconds(self, period, project=project, canonical_window=canonical_window)
    base = _ORIGINAL_PHASE19A_DASHBOARD(
        self,
        cycle_id=cycle_id,
        project=project,
        since_seconds=since_seconds,
        limit=limit,
        dry_run=True,
        markdown=False,
        export_markdown=False,
    )
    report_rows = _phase19a_filter_rows(list(iter_jsonl(self.report_index_path)), cycle_id=cycle_id, project=project, limit=limit)
    decision_rows = _phase19a_filter_rows(_phase16b_decision_file_index(self, cycle_id=cycle_id), cycle_id=cycle_id, project=project, limit=limit)
    cleanup_rows = _phase19a_filter_rows(list(iter_jsonl(_phase18a_cleanup_batch_lifecycle_path(self))), cycle_id=cycle_id, project=project, limit=limit)
    diff_rows = [row for row in report_rows if "diff" in str(row.get("event_type", "")) or "diff" in str(row.get("path", ""))]
    row = {
        **base,
        "event_type": "study_period_dashboard",
        "phase": "phase19a",
        "run_id": f"study_period_dashboard_{int(time.time() * 1000)}",
        "timestamp": time.time(),
        "period": period,
        "cycle_id": cycle_id or "",
        "project": project or "",
        "dry_run": dry_run,
        "period_resolution": resolution,
        "references": {
            "reports": report_rows,
            "diffs": diff_rows,
            "decision_files": decision_rows,
            "cleanup_batches": cleanup_rows,
        },
    }
    if markdown or export_markdown:
        markdown_text = _phase19a_period_dashboard_markdown(row)
        row["markdown"] = markdown_text
        path = _phase18b_dashboard_dir(self) / f"period_dashboard_{period}_{cycle_id or project or 'all'}_{int(time.time() * 1000)}.md"
        row["markdown_export"] = {"path": str(path), "applied": bool(export_markdown and not dry_run), "dry_run": dry_run}
        if export_markdown and not dry_run:
            path.write_text(markdown_text, encoding="utf-8")
    if not dry_run:
        _append_jsonl(_phase19a_period_dashboard_index_path(self), row)
    return row


def _phase19a_compact_operational_ledgers(
    self,
    ledgers: list[str] | None = None,
    retain: int | None = None,
    retain_days: float | None = None,
    dry_run: bool = True,
    requester: str = "",
    reason: str = "",
) -> dict[str, object]:
    available = {
        "patch_previews": _phase18b_patch_preview_index_path(self),
        "cleanup_batch_lifecycle": _phase18a_cleanup_batch_lifecycle_path(self),
        "dashboards": _phase18a_dashboard_path(self),
    }
    selected = ledgers or list(available.keys())
    run_id = f"study_ledger_compaction_{int(time.time() * 1000)}"
    snapshots = []
    for name in selected:
        path = available.get(name)
        if path is None:
            snapshots.append({"ledger": name, "found": False, "kept": 0, "removed": 0})
            continue
        rows = list(iter_jsonl(path))
        kept, removed = _phase18b_compact_rows(rows, retain=retain, retain_days=retain_days)
        snapshot = {
            "ledger": name,
            "path": str(path),
            "found": True,
            "kept": len(kept),
            "removed": len(removed),
            "removed_sample": removed[:5],
        }
        snapshots.append(snapshot)
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept), encoding="utf-8")
    row = {
        "event_type": "study_ledger_compaction_snapshot",
        "phase": "phase19a",
        "run_id": run_id,
        "timestamp": time.time(),
        "dry_run": dry_run,
        "requester": requester,
        "reason": reason,
        "retain": retain,
        "retain_days": retain_days,
        "snapshots": snapshots,
        "planned_removed": sum(int(snapshot.get("removed", 0) or 0) for snapshot in snapshots),
        "applied": 0 if dry_run else sum(int(snapshot.get("removed", 0) or 0) for snapshot in snapshots),
    }
    if not dry_run:
        _append_jsonl(_phase19a_compaction_snapshot_path(self), row)
    return row


def _phase19a_profile_competition_weights(self, profile: str | None = None) -> dict[str, object]:
    if not profile:
        return {}
    payload = _phase17b_raw_query_sets(self)
    profiles = payload.get("profiles", {}) if isinstance(payload.get("profiles", {}), dict) else {}
    seen: set[str] = set()

    def collect(name: str) -> dict[str, object]:
        if not name or name in seen:
            return {}
        seen.add(name)
        row = profiles.get(name, {}) if isinstance(profiles.get(name, {}), dict) else {}
        merged: dict[str, object] = {}
        parents = row.get("extends", [])
        if isinstance(parents, str):
            parents = [parents]
        for parent in parents if isinstance(parents, list) else []:
            merged = _deep_merge(merged, collect(str(parent)))
        weights = row.get("competition_weights", {}) if isinstance(row.get("competition_weights", {}), dict) else {}
        return _deep_merge(merged, weights)

    return collect(str(profile))


def _phase19a_project_budget_weights(self, project: str | None = None, domain: str | None = None) -> dict[str, object]:
    if not project:
        return {}
    budget = _phase15a_project_budget(self.project_budgets(), str(project), str(domain or ""))
    weights = budget.get("competition_weights", {}) if isinstance(budget.get("competition_weights", {}), dict) else {}
    return weights


def _phase19a_competition_weights(self, project: str | None = None, query_profile: str | None = None, domain: str | None = None) -> dict[str, object]:
    base = _ORIGINAL_PHASE19A_COMPETITION_WEIGHTS(self)
    weights = json.loads(json.dumps(base.get("weights", {}) if isinstance(base.get("weights", {}), dict) else {}))
    sources = [{"layer": "study_policy", "applied": bool(weights), "policy_version": base.get("policy_version", "fallback")}]
    profile_weights = _phase19a_profile_competition_weights(self, query_profile)
    if profile_weights:
        weights = _deep_merge(weights, profile_weights)
        sources.append({"layer": "query_profile", "profile": query_profile or "", "applied": True})
    budget_weights = _phase19a_project_budget_weights(self, project, domain)
    if budget_weights:
        weights = _deep_merge(weights, budget_weights)
        sources.append({"layer": "project_budget", "project": project or "", "applied": True})
    return {
        "phase": "phase19a",
        "policy_version": base.get("policy_version", "fallback"),
        "project": project or "",
        "domain": domain or "",
        "query_profile": query_profile or "",
        "weights": weights,
        "competition_policy": base.get("competition_policy", {}),
        "precedence": ["study_policy", "query_profile", "project_budget"],
        "sources": sources,
    }


def _phase19a_load_query_sets(
    self,
    *args,
    release_window: str | None = None,
    **kwargs,
) -> dict[str, object]:
    base = _ORIGINAL_PHASE19A_LOAD_QUERY_SETS(self, *args, **kwargs)
    project = kwargs.get("project")
    domain = kwargs.get("domain")
    profile = kwargs.get("profile")
    canonical_window = kwargs.get("canonical_window") or release_window
    base["phase19a"] = True
    base["release_sampling_profile"] = {
        "project": project or "",
        "domain": domain or "",
        "team": kwargs.get("team") or "",
        "environment": kwargs.get("environment") or "",
        "profile": profile or "",
        "canonical_window": canonical_window or "",
        "release_window": release_window or "",
    }
    base["effective_competition_weights"] = _phase19a_competition_weights(self, project=project, query_profile=profile, domain=domain)
    return base


def _phase19a_run_query_set(self, *args, release_window: str | None = None, **kwargs) -> dict[str, object]:
    base = _ORIGINAL_PHASE19A_RUN_QUERY_SET(self, *args, **kwargs)
    base["phase19a"] = True
    base["release_sampling_profile"] = {
        "project": kwargs.get("project") or "",
        "domain": kwargs.get("domain") or "",
        "profile": kwargs.get("profile") or "",
        "canonical_window": kwargs.get("canonical_window") or release_window or "",
    }
    return base


def _phase19a_retrieval_impact_audit(self, *args, release_window: str | None = None, **kwargs):
    result = _ORIGINAL_PHASE19A_RETRIEVAL_IMPACT(self, *args, **kwargs)
    if isinstance(result, dict) and kwargs.get("query_set"):
        result["phase19a"] = True
        result["release_sampling_profile"] = {
            "project": kwargs.get("project") or "",
            "domain": kwargs.get("domain") or "",
            "profile": kwargs.get("query_profile") or "",
            "canonical_window": kwargs.get("canonical_window") or release_window or "",
        }
    return result


def _phase19a_guided_study_mode(
    self,
    cycle_id: str,
    project: str | None = None,
    repo_manifest: Path | str | None = None,
    allowlist_file: Path | str | None = None,
    decision_file: Path | str | None = None,
    query_profile: str | None = None,
    canonical_window: str | None = None,
    domain: str | None = None,
    team: str | None = None,
    environment: str | None = None,
    reviewer: str = "",
    reason: str = "",
    memory_store=None,
    dry_run: bool = True,
) -> dict[str, object]:
    run_id = f"study_mode_guided_{int(time.time() * 1000)}"
    steps: list[dict[str, object]] = []
    intake = self.intake(
        repo_manifest=Path(repo_manifest) if repo_manifest else None,
        allowlist_file=Path(allowlist_file) if allowlist_file else None,
        dry_run=True,
        review_queue=True,
        limit=8,
    )
    intake["cycle_id"] = cycle_id
    steps.append({"step": "intake", "status": "preview", "summary": intake})
    pending = self.review_cycle(cycle_id=cycle_id, dry_run=True)
    steps.append({"step": "review_queue", "status": "preview", "summary": pending})
    if decision_file:
        patch = self.export_decision_patch_preview(Path(decision_file), cycle_id=cycle_id, reviewer=reviewer, dry_run=True)
    else:
        patch = {"skipped": True, "reason": "no_decision_file"}
    steps.append({"step": "decision_patch", "status": "preview", "summary": patch})
    query = self.retrieval_impact_audit(
        memory_store=memory_store,
        project=project,
        cycle_id=cycle_id,
        query_set=True,
        query_purpose="cycle_audit",
        query_profile=query_profile,
        domain=domain,
        team=team,
        environment=environment,
        canonical_window=canonical_window,
        dry_run=True,
    )
    steps.append({"step": "query_audit", "status": "preview", "summary": query})
    cleanup = self.cleanup_budget_overrides(cycle_id=cycle_id, project_name=project, requester=reviewer, reason=reason, dry_run=True)
    steps.append({"step": "cleanup_preview", "status": "preview", "summary": cleanup})
    report = self.export_cycle_report(cycle_id=cycle_id, dry_run=True)
    steps.append({"step": "report_export", "status": "preview", "summary": {"dry_run": True, "has_report": bool(report.get("report"))}})
    dashboard = _phase19a_period_dashboard(
        self,
        period="canonical" if canonical_window else "week",
        canonical_window=canonical_window,
        cycle_id=cycle_id,
        project=project,
        dry_run=True,
        markdown=True,
    )
    steps.append({"step": "period_dashboard", "status": "preview", "summary": {"has_markdown": bool(dashboard.get("markdown"))}})
    row = {
        "event_type": "study_mode_guided_run",
        "phase": "phase19a",
        "run_id": run_id,
        "timestamp": time.time(),
        "cycle_id": cycle_id,
        "project_name": project or "",
        "domain": domain or "",
        "query_profile": query_profile or "",
        "canonical_window": canonical_window or "",
        "reviewer": reviewer,
        "reason": reason,
        "dry_run": dry_run,
        "applied": False,
        "steps": steps,
        "ready_for_apply": all(str(step.get("status")) in {"preview", "ok"} for step in steps),
    }
    if not dry_run:
        _append_jsonl(_phase19a_guided_runs_path(self), row)
    return row


def _phase19a_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE19A_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    base["promoted_patch_previews"] = _phase19a_filter_rows(list(iter_jsonl(_phase19a_promoted_preview_index_path(self))), cycle_id=cycle_id)
    base["period_dashboards"] = _phase19a_filter_rows(list(iter_jsonl(_phase19a_period_dashboard_index_path(self))), cycle_id=cycle_id)
    base["compaction_snapshots"] = [row for row in iter_jsonl(_phase19a_compaction_snapshot_path(self)) if isinstance(row, dict)][-10:]
    base["guided_runs"] = _phase19a_filter_rows(list(iter_jsonl(_phase19a_guided_runs_path(self))), cycle_id=cycle_id)
    project = (base.get("projects", []) if isinstance(base.get("projects", []), list) else [""])[0] if base.get("projects") else ""
    base["effective_competition_weights"] = _phase19a_competition_weights(self, project=str(project or ""), domain="")
    return base


def _phase19a_inspect(
    self,
    *args,
    include_promoted_previews=False,
    include_period_dashboards=False,
    include_compaction_snapshots=False,
    include_effective_competition_weights=False,
    include_guided_runs=False,
    dashboard_period: str = "week",
    **kwargs,
):
    payload = _ORIGINAL_PHASE19A_INSPECT(self, *args, **kwargs)
    cycle_id = kwargs.get("cycle_id")
    project = kwargs.get("project")
    domain = kwargs.get("domain")
    profile = kwargs.get("query_profile")
    limit = int(kwargs.get("limit", 20) or 20)
    if include_promoted_previews:
        payload["promoted_patch_previews"] = _phase19a_filter_rows(list(iter_jsonl(_phase19a_promoted_preview_index_path(self))), cycle_id=cycle_id, project=project, limit=limit)
    if include_period_dashboards:
        payload["period_dashboard"] = _phase19a_period_dashboard(
            self,
            period=dashboard_period,
            canonical_window=kwargs.get("canonical_window"),
            cycle_id=str(cycle_id) if cycle_id else None,
            project=project,
            limit=limit,
            dry_run=True,
            markdown=True,
        )
    if include_compaction_snapshots:
        payload["ledger_compaction_snapshots"] = list(iter_jsonl(_phase19a_compaction_snapshot_path(self)))[-limit:]
    if include_effective_competition_weights:
        payload["effective_competition_weights"] = _phase19a_competition_weights(self, project=project, query_profile=profile, domain=domain)
    if include_guided_runs:
        payload["guided_study_runs"] = _phase19a_filter_rows(list(iter_jsonl(_phase19a_guided_runs_path(self))), cycle_id=cycle_id, project=project, limit=limit)
    payload["phase19a"] = {
        "promoted_previews": bool(include_promoted_previews),
        "period_dashboards": bool(include_period_dashboards),
        "compaction_snapshots": bool(include_compaction_snapshots),
        "effective_competition_weights": bool(include_effective_competition_weights),
        "guided_runs": bool(include_guided_runs),
    }
    return payload


def _phase19a_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE19A_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=True)
    summary = _phase19a_cycle_summary(self, cycle_id)
    dashboard = _phase19a_period_dashboard(self, period="week", cycle_id=cycle_id, markdown=True, dry_run=True)
    extra = [
        "",
        "## PHASE 19A Guided Study Mode",
        f"- Promoted patch previews: `{len(summary.get('promoted_patch_previews', []) if isinstance(summary.get('promoted_patch_previews', []), list) else [])}`",
        f"- Period dashboard refs: `{len((dashboard.get('references', {}) if isinstance(dashboard.get('references', {}), dict) else {}).get('reports', []) if isinstance((dashboard.get('references', {}) if isinstance(dashboard.get('references', {}), dict) else {}).get('reports', []), list) else [])}`",
        f"- Compaction snapshots: `{len(summary.get('compaction_snapshots', []) if isinstance(summary.get('compaction_snapshots', []), list) else [])}`",
        f"- Guided runs: `{len(summary.get('guided_runs', []) if isinstance(summary.get('guided_runs', []), list) else [])}`",
        f"- Effective competition weights: `{summary.get('effective_competition_weights', {}).get('phase', '') if isinstance(summary.get('effective_competition_weights', {}), dict) else ''}`",
    ]
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["summary"] = summary
    base["period_dashboard"] = dashboard
    if not dry_run:
        path = Path(str(base.get("index", {}).get("path", ""))) if isinstance(base.get("index", {}), dict) else self.reports_dir / f"study_cycle_report_{int(time.time() * 1000)}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(base["report"], encoding="utf-8")
        index = base.get("index", {}) if isinstance(base.get("index", {}), dict) else {}
        index["phase"] = "phase19a"
        _append_jsonl(self.report_index_path, index)
        _phase15a_append_cycle_event(
            self,
            {
                "event_type": "study_cycle",
                "cycle_id": cycle_id,
                "cycle_event": "report",
                "run_id": str(index.get("report_id", "")),
                "timestamp": time.time(),
                "projects": summary.get("projects", []),
                "summary": index,
            },
        )
    base["dry_run"] = dry_run
    return base


StudyEngine.cycle_summary = _phase19a_cycle_summary
StudyEngine.retrieval_impact_audit = _phase19a_retrieval_impact_audit
StudyEngine.inspect = _phase19a_inspect
StudyEngine.export_cycle_report = _phase19a_export_cycle_report
StudyEngine.load_query_sets = _phase19a_load_query_sets
StudyEngine.run_query_set = _phase19a_run_query_set
StudyEngine.promote_patch_preview = _phase19a_promote_patch_preview
StudyEngine.period_dashboard = _phase19a_period_dashboard
StudyEngine.compact_operational_ledgers = _phase19a_compact_operational_ledgers
StudyEngine.competition_weights = _phase19a_competition_weights
StudyEngine.guided_study_mode = _phase19a_guided_study_mode

_ORIGINAL_PHASE19B_CYCLE_SUMMARY = StudyEngine.cycle_summary
_ORIGINAL_PHASE19B_RETRIEVAL_IMPACT = StudyEngine.retrieval_impact_audit
_ORIGINAL_PHASE19B_INSPECT = StudyEngine.inspect
_ORIGINAL_PHASE19B_EXPORT_CYCLE_REPORT = StudyEngine.export_cycle_report
_ORIGINAL_PHASE19B_LOAD_QUERY_SETS = StudyEngine.load_query_sets
_ORIGINAL_PHASE19B_RUN_QUERY_SET = StudyEngine.run_query_set
_ORIGINAL_PHASE19B_PERIOD_DASHBOARD = StudyEngine.period_dashboard
_ORIGINAL_PHASE19B_COMPACT_OPERATIONAL_LEDGERS = StudyEngine.compact_operational_ledgers
_ORIGINAL_PHASE19B_GUIDED_STUDY_MODE = StudyEngine.guided_study_mode
_ORIGINAL_PHASE19B_CLEANUP_OPERATIONAL_LEDGERS = StudyEngine.cleanup_operational_ledgers


def _phase19b_guided_checkpoint_path(self) -> Path:
    return self.runtime / "study_mode_guided_checkpoints.jsonl"


def _phase19b_period_dashboard_history_path(self) -> Path:
    return self.runtime / "study_period_dashboard_history.jsonl"


def _phase19b_compaction_history_path(self) -> Path:
    return self.runtime / "study_ledger_compaction_history.jsonl"


def _phase19b_release_metadata_path(self) -> Path:
    return self.fixtures / "release_manifest_local_router.json"


def _phase19b_release_metadata(self) -> dict[str, object]:
    payload = _phase17b_raw_query_sets(self)
    metadata = payload.get("release_metadata", {}) if isinstance(payload.get("release_metadata", {}), dict) else {}
    return metadata


def _phase19b_load_release_manifest(self, manifest_hint: str | None = None) -> dict[str, object]:
    candidates: list[Path] = []
    if manifest_hint:
        candidate = Path(manifest_hint)
        if not candidate.is_absolute():
            candidates.extend([self.root / manifest_hint, self.fixtures / manifest_hint])
        else:
            candidates.append(candidate)
    candidates.append(_phase19b_release_metadata_path(self))
    for candidate in candidates:
        if candidate.exists():
            payload = read_json(candidate, default={})
            if isinstance(payload, dict):
                result = dict(payload)
                result["_manifest_path"] = str(candidate)
                return result
    return {}


def _phase19b_release_sampling_resolution(
    self,
    project: str | None = None,
    canonical_window: str | None = None,
    query_profile: str | None = None,
    domain: str | None = None,
    team: str | None = None,
    environment: str | None = None,
) -> dict[str, object]:
    metadata = _phase19b_release_metadata(self)
    project_meta = (
        metadata.get("projects", {}).get(project, {})
        if project and isinstance(metadata.get("projects", {}), dict)
        else {}
    )
    windows = project_meta.get("windows", {}) if isinstance(project_meta.get("windows", {}), dict) else {}
    global_windows = metadata.get("windows", {}) if isinstance(metadata.get("windows", {}), dict) else {}
    selected = windows.get(canonical_window, {}) if canonical_window else {}
    source = "project_release_metadata" if selected else ""
    if not selected and canonical_window:
        selected = global_windows.get(canonical_window, {}) if isinstance(global_windows, dict) else {}
        if selected:
            source = "global_release_metadata"
    manifest = _phase19b_load_release_manifest(self, str(selected.get("manifest_path", "") or project_meta.get("manifest_path", "") or ""))
    if manifest:
        source = source or "manifest"
    window_resolution = _phase18b_resolve_canonical_window(self, project=project, canonical_window=canonical_window)
    return {
        "project": project or "",
        "domain": domain or "",
        "query_profile": query_profile or "",
        "team": team or "",
        "environment": environment or "",
        "selected_window": canonical_window or "",
        "source": source or window_resolution.get("source", "none"),
        "release_metadata": selected if isinstance(selected, dict) else {},
        "manifest": manifest,
        "detected_version": str(manifest.get("version", selected.get("version", ""))) if isinstance(selected, dict) else str(manifest.get("version", "")),
        "detected_release_tag": str(manifest.get("release_tag", selected.get("release_tag", ""))) if isinstance(selected, dict) else str(manifest.get("release_tag", "")),
        "markers": list(selected.get("markers", [])) if isinstance(selected, dict) and isinstance(selected.get("markers", []), list) else [],
        "canonical_window_resolution": window_resolution,
    }


def _phase19b_checkpoint_risk(summary: dict[str, object]) -> dict[str, object]:
    risk_level = "low"
    reasons: list[str] = []
    if not isinstance(summary, dict):
        return {"risk_level": risk_level, "reasons": reasons}
    preview = summary.get("prechange_risk_preview", {}) if isinstance(summary.get("prechange_risk_preview", {}), dict) else {}
    impact = summary.get("impact_preview", {}) if isinstance(summary.get("impact_preview", {}), dict) else {}
    candidate = str(preview.get("risk_level", impact.get("risk_level", impact.get("operational_risk_before", ""))) or "")
    if candidate:
        risk_level = candidate
        reasons.append(f"explicit:{candidate}")
    if int(summary.get("pending", summary.get("pending_review_count", 0)) or 0) > 0:
        risk_level = "medium" if risk_level == "low" else risk_level
        reasons.append("pending_reviews")
    if summary.get("blocked"):
        risk_level = "high"
        reasons.append("blocked")
    if summary.get("valid") is False:
        risk_level = "high"
        reasons.append("invalid")
    return {"risk_level": risk_level, "reasons": reasons}


def _phase19b_build_guided_checkpoints(self, run_row: dict[str, object], review_batch_size: int | None = None) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    ordered = ["intake", "review_queue", "decision_patch", "query_audit", "cleanup_preview", "report_export", "period_dashboard"]
    steps = run_row.get("steps", []) if isinstance(run_row.get("steps", []), list) else []
    checkpoints: list[dict[str, object]] = []
    batches: list[dict[str, object]] = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        step_name = str(step.get("step", ""))
        summary = step.get("summary", {}) if isinstance(step.get("summary", {}), dict) else {}
        risk = _phase19b_checkpoint_risk(summary)
        checkpoint = {
            "checkpoint_id": f"{run_row.get('run_id', 'guided')}:{step_name}",
            "step": step_name,
            "status": step.get("status", "preview"),
            "risk": risk,
            "next_step": ordered[index + 1] if index + 1 < len(ordered) else "",
            "ready": step.get("status") in {"preview", "ok"},
        }
        checkpoints.append(checkpoint)
        if step_name == "query_audit":
            query_count = 0
            if isinstance(summary.get("query_set", {}), dict):
                query_count = int(summary.get("query_set", {}).get("query_count", 0) or 0)
            query_count = max(query_count, int(summary.get("query_count", 0) or 0))
            if query_count:
                batches.append(
                    {
                        "step": step_name,
                        "batch_id": f"{run_row.get('run_id', 'guided')}:query_audit",
                        "review_count": min(query_count, review_batch_size or query_count),
                        "kind": "query_audit",
                    }
                )
        if step_name == "cleanup_preview":
            planned = int(summary.get("planned", 0) or 0)
            if planned:
                batches.append(
                    {
                        "step": step_name,
                        "batch_id": f"{run_row.get('run_id', 'guided')}:cleanup_preview",
                        "review_count": min(planned, review_batch_size or planned),
                        "kind": "cleanup_preview",
                    }
                )
    return checkpoints, batches


def _phase19b_guided_study_mode(
    self,
    *args,
    checkpoint_step: str | None = None,
    apply_step: str | None = None,
    review_batch_size: int | None = None,
    **kwargs,
) -> dict[str, object]:
    result = _ORIGINAL_PHASE19B_GUIDED_STUDY_MODE(self, *args, **kwargs)
    checkpoints, batches = _phase19b_build_guided_checkpoints(self, result, review_batch_size=review_batch_size)
    if checkpoint_step:
        checkpoints = [row for row in checkpoints if str(row.get("step", "")) == checkpoint_step]
    result["phase"] = "phase19b"
    result["guided_checkpoints"] = checkpoints
    result["reviewable_batches"] = batches
    result["guided_checkpoint_summary"] = {
        "checkpoint_count": len(checkpoints),
        "reviewable_batch_count": len(batches),
        "selected_checkpoint": checkpoint_step or "",
        "apply_step": apply_step or "",
    }
    if apply_step:
        result["applied_steps"] = [apply_step]
    if apply_step and not bool(kwargs.get("dry_run", True)):
        row = {
            "event_type": "study_mode_guided_checkpoint",
            "phase": "phase19b",
            "run_id": result.get("run_id", ""),
            "cycle_id": result.get("cycle_id", ""),
            "project_name": result.get("project_name", ""),
            "timestamp": time.time(),
            "applied_step": apply_step,
            "checkpoint_count": len(checkpoints),
            "reviewable_batch_count": len(batches),
            "risk_summary": [checkpoint.get("risk", {}) for checkpoint in checkpoints],
        }
        _append_jsonl(_phase19b_guided_checkpoint_path(self), row)
    return result


def _phase19b_period_dashboard(
    self,
    *args,
    **kwargs,
) -> dict[str, object]:
    dry_run = bool(kwargs.get("dry_run", True))
    dashboard = _ORIGINAL_PHASE19B_PERIOD_DASHBOARD(self, *args, **kwargs)
    dashboard["phase"] = "phase19b"
    persisted_dir = self.reports_dir / "period_dashboards"
    slug = f"{dashboard.get('period', 'period')}_{dashboard.get('cycle_id', '') or dashboard.get('project', '') or 'all'}_{int(time.time() * 1000)}"
    json_path = persisted_dir / f"{slug}.json"
    md_path = persisted_dir / f"{slug}.md"
    history_row = {
        "event_type": "study_period_dashboard_persisted",
        "phase": "phase19b",
        "run_id": dashboard.get("run_id", ""),
        "timestamp": dashboard.get("timestamp", time.time()),
        "period": dashboard.get("period", ""),
        "cycle_id": dashboard.get("cycle_id", ""),
        "project": dashboard.get("project", ""),
        "json_path": str(json_path),
        "markdown_path": str(md_path),
        "references": dashboard.get("references", {}),
        "dry_run": dry_run,
        "applied": not dry_run,
    }
    dashboard["persisted_dashboard"] = history_row
    if not dry_run:
        persisted_dir.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2), encoding="utf-8")
        markdown_text = str(dashboard.get("markdown", ""))
        if markdown_text:
            md_path.write_text(markdown_text, encoding="utf-8")
        _append_jsonl(_phase19b_period_dashboard_history_path(self), history_row)
    return dashboard


def _phase19b_retention_defaults(self) -> dict[str, dict[str, object]]:
    policy = read_json(self.policy_path, default={})
    if not isinstance(policy, dict):
        return {}
    cycle = policy.get("cycle_governance", {}) if isinstance(policy.get("cycle_governance", {}), dict) else {}
    cleanup = cycle.get("cleanup_batches", {}) if isinstance(cycle.get("cleanup_batches", {}), dict) else {}
    ledger_retention = cleanup.get("ledger_retention", {}) if isinstance(cleanup.get("ledger_retention", {}), dict) else {}
    by_ledger = ledger_retention.get("by_ledger", {}) if isinstance(ledger_retention.get("by_ledger", {}), dict) else {}
    default_retain = ledger_retention.get("default_retain")
    default_days = ledger_retention.get("default_retain_days")
    defaults: dict[str, dict[str, object]] = {}
    for ledger, row in by_ledger.items():
        if isinstance(row, dict):
            defaults[str(ledger)] = dict(row)
    defaults.setdefault("_default", {"retain": default_retain, "retain_days": default_days})
    return defaults


def _phase19b_cleanup_operational_ledgers(
    self,
    ledgers: list[str] | None = None,
    retain: int | None = None,
    retain_days: float | None = None,
    dry_run: bool = True,
    requester: str = "",
    reason: str = "",
) -> dict[str, object]:
    available = {
        "patch_suggestions": _phase18a_patch_suggestions_path(self),
        "patch_previews": _phase18b_patch_preview_index_path(self),
        "batch_patch": _phase18b_batch_patch_index_path(self),
        "cleanup_batch_lifecycle": _phase18a_cleanup_batch_lifecycle_path(self),
        "dashboards": _phase18a_dashboard_path(self),
        "period_dashboards": _phase19b_period_dashboard_history_path(self),
        "guided_runs": _phase19a_guided_runs_path(self),
    }
    selected = ledgers or list(available.keys())
    defaults = _phase19b_retention_defaults(self)
    run_id = f"study_ledger_retention_{int(time.time() * 1000)}"
    results = []
    total_removed = 0
    for name in selected:
        path = available.get(name)
        policy = defaults.get(name, defaults.get("_default", {})) if isinstance(defaults, dict) else {}
        effective_retain = retain if retain is not None else policy.get("retain")
        effective_days = retain_days if retain_days is not None else policy.get("retain_days")
        if path is None:
            results.append({"ledger": name, "found": False, "kept": 0, "removed": 0, "effective_policy": {"retain": effective_retain, "retain_days": effective_days}})
            continue
        rows = list(iter_jsonl(path))
        kept, removed = _phase18b_compact_rows(rows, retain=effective_retain, retain_days=effective_days)
        if not dry_run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in kept), encoding="utf-8")
        removed_count = len(removed)
        total_removed += removed_count
        results.append({
            "ledger": name,
            "path": str(path),
            "found": True,
            "kept": len(kept),
            "removed": removed_count,
            "effective_policy": {"retain": effective_retain, "retain_days": effective_days},
        })
    row = {
        "event_type": "study_operational_ledger_retention",
        "phase": "phase19b",
        "run_id": run_id,
        "timestamp": time.time(),
        "dry_run": dry_run,
        "requester": requester,
        "reason": reason,
        "results": results,
        "planned_removed": total_removed,
        "applied": 0 if dry_run else total_removed,
    }
    if not dry_run:
        _append_jsonl(_phase18b_retention_path(self), row)
    return row


def _phase19b_compact_operational_ledgers(self, *args, **kwargs) -> dict[str, object]:
    result = _ORIGINAL_PHASE19B_COMPACT_OPERATIONAL_LEDGERS(self, *args, **kwargs)
    result["phase"] = "phase19b"
    result["history_path"] = str(_phase19b_compaction_history_path(self))
    history_row = {
        "event_type": "study_ledger_compaction_history",
        "phase": "phase19b",
        "run_id": result.get("run_id", ""),
        "timestamp": result.get("timestamp", time.time()),
        "dry_run": result.get("dry_run", True),
        "snapshots": result.get("snapshots", []),
        "planned_removed": result.get("planned_removed", 0),
        "retain": result.get("retain"),
        "retain_days": result.get("retain_days"),
    }
    result["historical_compaction_snapshot"] = history_row
    if not result.get("dry_run", True):
        _append_jsonl(_phase19b_compaction_history_path(self), history_row)
    return result


def _phase19b_load_query_sets(self, *args, **kwargs) -> dict[str, object]:
    base = _ORIGINAL_PHASE19B_LOAD_QUERY_SETS(self, *args, **kwargs)
    base["phase"] = "phase19b"
    base["release_sampling_resolution"] = _phase19b_release_sampling_resolution(
        self,
        project=kwargs.get("project"),
        canonical_window=kwargs.get("canonical_window"),
        query_profile=kwargs.get("profile"),
        domain=kwargs.get("domain"),
        team=kwargs.get("team"),
        environment=kwargs.get("environment"),
    )
    return base


def _phase19b_run_query_set(self, *args, **kwargs) -> dict[str, object]:
    base = _ORIGINAL_PHASE19B_RUN_QUERY_SET(self, *args, **kwargs)
    base["phase"] = "phase19b"
    project = kwargs.get("project")
    base["release_sampling_resolution"] = _phase19b_release_sampling_resolution(
        self,
        project=project,
        canonical_window=kwargs.get("canonical_window") or kwargs.get("release_window"),
        query_profile=kwargs.get("profile"),
        domain=kwargs.get("domain"),
        team=kwargs.get("team"),
        environment=kwargs.get("environment"),
    )
    return base


def _phase19b_retrieval_impact_audit(self, *args, **kwargs):
    result = _ORIGINAL_PHASE19B_RETRIEVAL_IMPACT(self, *args, **kwargs)
    if isinstance(result, dict) and kwargs.get("query_set"):
        result["phase"] = "phase19b"
        result["release_sampling_resolution"] = _phase19b_release_sampling_resolution(
            self,
            project=kwargs.get("project"),
            canonical_window=kwargs.get("canonical_window") or kwargs.get("release_window"),
            query_profile=kwargs.get("query_profile"),
            domain=kwargs.get("domain"),
            team=kwargs.get("team"),
            environment=kwargs.get("environment"),
        )
    return result


def _phase19b_cycle_summary(self, cycle_id: str, memory_store=None) -> dict[str, object]:
    base = _ORIGINAL_PHASE19B_CYCLE_SUMMARY(self, cycle_id, memory_store=memory_store)
    base["guided_checkpoints"] = _phase19a_filter_rows(list(iter_jsonl(_phase19b_guided_checkpoint_path(self))), cycle_id=cycle_id)
    base["persisted_dashboards"] = _phase19a_filter_rows(list(iter_jsonl(_phase19b_period_dashboard_history_path(self))), cycle_id=cycle_id)
    base["compaction_history"] = _phase19a_filter_rows(list(iter_jsonl(_phase19b_compaction_history_path(self))), cycle_id=cycle_id)
    return base


def _phase19b_inspect(
    self,
    *args,
    include_guided_checkpoints=False,
    include_persisted_dashboards=False,
    include_compaction_history=False,
    include_release_sampling=False,
    include_competition_audit=False,
    **kwargs,
):
    payload = _ORIGINAL_PHASE19B_INSPECT(self, *args, **kwargs)
    cycle_id = kwargs.get("cycle_id")
    project = kwargs.get("project")
    domain = kwargs.get("domain")
    profile = kwargs.get("query_profile")
    limit = int(kwargs.get("limit", 20) or 20)
    if include_guided_checkpoints:
        payload["guided_checkpoints"] = _phase19a_filter_rows(list(iter_jsonl(_phase19b_guided_checkpoint_path(self))), cycle_id=cycle_id, project=project, limit=limit)
    if include_persisted_dashboards:
        payload["persisted_dashboards"] = _phase19a_filter_rows(list(iter_jsonl(_phase19b_period_dashboard_history_path(self))), cycle_id=cycle_id, project=project, limit=limit)
    if include_compaction_history:
        payload["compaction_snapshot_history"] = _phase19a_filter_rows(list(iter_jsonl(_phase19b_compaction_history_path(self))), cycle_id=cycle_id, project=project, limit=limit)
    if include_release_sampling:
        payload["release_sampling_resolution"] = _phase19b_release_sampling_resolution(
            self,
            project=project,
            canonical_window=kwargs.get("canonical_window"),
            query_profile=profile,
            domain=domain,
            team=kwargs.get("query_team"),
            environment=kwargs.get("query_environment"),
        )
    if include_competition_audit:
        rift_events = recent_events("rift")
        payload["retrieval_competition_audit"] = rift_events[-1].details.get("competition_audit", []) if rift_events else []
    payload["phase19b"] = {
        "guided_checkpoints": bool(include_guided_checkpoints),
        "persisted_dashboards": bool(include_persisted_dashboards),
        "compaction_history": bool(include_compaction_history),
        "release_sampling": bool(include_release_sampling),
        "competition_audit": bool(include_competition_audit),
    }
    return payload


def _phase19b_export_cycle_report(self, cycle_id: str, dry_run: bool = True) -> dict[str, object]:
    base = _ORIGINAL_PHASE19B_EXPORT_CYCLE_REPORT(self, cycle_id, dry_run=dry_run)
    summary = _phase19b_cycle_summary(self, cycle_id)
    extra = [
        "",
        "## PHASE 19B Guided Workflow",
        f"- Guided checkpoints: `{len(summary.get('guided_checkpoints', []) if isinstance(summary.get('guided_checkpoints', []), list) else [])}`",
        f"- Persisted dashboards: `{len(summary.get('persisted_dashboards', []) if isinstance(summary.get('persisted_dashboards', []), list) else [])}`",
        f"- Compaction history rows: `{len(summary.get('compaction_history', []) if isinstance(summary.get('compaction_history', []), list) else [])}`",
    ]
    base["report"] = str(base.get("report", "")).rstrip() + "\n" + "\n".join(extra).rstrip() + "\n"
    base["summary"] = summary
    return base


StudyEngine.cycle_summary = _phase19b_cycle_summary
StudyEngine.retrieval_impact_audit = _phase19b_retrieval_impact_audit
StudyEngine.inspect = _phase19b_inspect
StudyEngine.export_cycle_report = _phase19b_export_cycle_report
StudyEngine.load_query_sets = _phase19b_load_query_sets
StudyEngine.run_query_set = _phase19b_run_query_set
StudyEngine.period_dashboard = _phase19b_period_dashboard
StudyEngine.compact_operational_ledgers = _phase19b_compact_operational_ledgers
StudyEngine.cleanup_operational_ledgers = _phase19b_cleanup_operational_ledgers
StudyEngine.guided_study_mode = _phase19b_guided_study_mode


def _phase20a_competition_audit_path(self) -> Path:
    return self.runtime / "study_retrieval_competition_audit.jsonl"


_ORIGINAL_PHASE20A_INSPECT = StudyEngine.inspect


def _phase21b_audit_row_projects(row: dict[str, object]) -> set[str]:
    projects = {str(row.get("project", ""))} if row.get("project") else set()
    for side in ("winner_influences", "loser_influences"):
        values = row.get(side, [])
        if not isinstance(values, list):
            continue
        for influence in values:
            if not isinstance(influence, dict):
                continue
            for tag in influence.get("study_tags", []):
                if isinstance(tag, str) and tag.startswith("study:project:"):
                    projects.add(tag.split(":", 2)[2])
    return {project for project in projects if project}


def _phase20a_filter_competition_audit(
    rows: list[dict[str, object]],
    cycle_id: str | None = None,
    project: str | None = None,
    memory_id: str | None = None,
    limit: int = 20,
) -> list[dict[str, object]]:
    selected: list[dict[str, object]] = []
    for row in rows:
        if cycle_id and str(row.get("cycle_id", "")) != cycle_id:
            continue
        if project and project not in _phase21b_audit_row_projects(row):
            continue
        if memory_id and memory_id not in {str(row.get("winner_memory_id", "")), str(row.get("loser_memory_id", ""))}:
            continue
        selected.append(row)
    return selected[-limit:]


def _phase20a_recent_competition_rows(limit: int = 20) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for event in recent_events("rift"):
        details = event.details
        query = str(details.get("query", ""))
        for row in details.get("competition_audit", []):
            if isinstance(row, dict):
                rows.append({"event_type": "study_retrieval_competition_audit", "query": query, **row})
    return rows[-limit:]


def _phase20a_inspect(self, *args, include_competition_audit=False, **kwargs):
    payload = _ORIGINAL_PHASE20A_INSPECT(self, *args, include_competition_audit=include_competition_audit, **kwargs)
    if include_competition_audit:
        limit = int(kwargs.get("limit", 20) or 20)
        rows = _phase20a_filter_competition_audit(
            list(iter_jsonl(_phase20a_competition_audit_path(self))),
            cycle_id=kwargs.get("cycle_id"),
            project=kwargs.get("project"),
            memory_id=kwargs.get("memory_id"),
            limit=limit,
        )
        if not rows:
            rows = _phase20a_recent_competition_rows(limit=limit)
        payload["retrieval_competition_audit"] = rows
        payload["competition_audit_summary"] = {
            "count": len(rows),
            "winner_memory_ids": sorted({str(row.get("winner_memory_id", "")) for row in rows if row.get("winner_memory_id")}),
            "loser_memory_ids": sorted({str(row.get("loser_memory_id", "")) for row in rows if row.get("loser_memory_id")}),
            "signals": sorted(
                {
                    str(row.get("winning_signal", ""))
                    for row in rows
                    if row.get("winning_signal")
                }
                | {
                    str(row.get("losing_signal", ""))
                    for row in rows
                    if row.get("losing_signal")
                }
            ),
        }
    payload["phase20a"] = {
        "competition_audit_persisted": bool(include_competition_audit),
    }
    return payload


StudyEngine.inspect = _phase20a_inspect


def _phase20b_default_study_fixture() -> Path:
    root = Path(__file__).resolve().parents[2]
    preferred = root / "data" / "fixtures" / "study_bridge_phase20b.json"
    if preferred.exists():
        return preferred
    return root / "data" / "fixtures" / "study_bridge_phase20a.json"


def _phase20b_seeded_fixtures_path(self) -> Path:
    return self.runtime / "study_seeded_fixtures.jsonl"


def _phase20b_replay_path(self) -> Path:
    return self.root / "data" / "replay" / "replay.jsonl"


def _phase20b_fixture_rows(fixture_path: Path) -> dict[str, object]:
    try:
        payload = read_json(fixture_path, default={})
    except TypeError:
        payload = {}
    return payload if isinstance(payload, dict) else {}


def _phase20b_seed_study_fixture(
    self,
    memory_store,
    fixture_path: Path | None = None,
    project: str | None = None,
    cycle_id: str | None = None,
    dry_run: bool = True,
) -> dict[str, object]:
    path = fixture_path or _phase20b_default_study_fixture()
    fixture = _phase20b_fixture_rows(path)
    memories = fixture.get("memories", []) if isinstance(fixture.get("memories", []), list) else []
    selected_project = project or str(fixture.get("project", "curated-router"))
    selected_cycle = cycle_id or str(fixture.get("cycle_id", "cycle_phase20b_curated_router"))
    planned: list[dict[str, object]] = []
    applied_ids: list[str] = []
    for index, row in enumerate(memories, start=1):
        if not isinstance(row, dict):
            continue
        source_kind = str(row.get("source_kind", "doc"))
        source_subkind = str(row.get("source_subkind", source_kind))
        trust = str(row.get("trust", "medium"))
        planned.append(
            {
                "index": index,
                "content": str(row.get("content", ""))[:220],
                "source_ref": str(row.get("source_ref", "")),
                "source_kind": source_kind,
                "source_subkind": source_subkind,
                "trust": trust,
                "project": selected_project,
                "cycle_id": selected_cycle,
            }
        )
        if dry_run:
            continue
        memory = memory_store.store(
            str(row.get("content", "")),
            memory_type="study_claim",
            source_ref=str(row.get("source_ref", "")),
            gravity_score=float(row.get("gravity_score", 0.78) or 0.78),
            confidence=float(row.get("confidence", 0.84) or 0.84),
        )
        memory.semantic_tags.extend(
            [
                "study:approved",
                "study:seeded_fixture",
                f"study:seeded_fixture:{fixture.get('version', 'phase20b')}",
                f"study:project:{selected_project}",
                f"study:cycle:{selected_cycle}",
                "study:cycle_state:closed",
                "study:governance_maturity:closed",
                f"study:source_kind:{source_kind}",
                f"study:source_subkind:{source_subkind}",
                f"study:trust:{trust}",
                "study:source_conflict",
                f"study:claim:seeded_{index}",
            ]
        )
        memory_store.update(memory)
        applied_ids.append(memory.memory_id)
    result = {
        "phase": "phase20b",
        "fixture": str(path),
        "project": selected_project,
        "cycle_id": selected_cycle,
        "dry_run": dry_run,
        "planned": len(planned),
        "applied": len(applied_ids),
        "memory_ids": applied_ids,
        "memories": planned,
    }
    if not dry_run:
        row = {
            "event_type": "study_fixture_seeded",
            "timestamp": time.time(),
            **{key: value for key, value in result.items() if key != "memories"},
        }
        _phase20b_seeded_fixtures_path(self).parent.mkdir(parents=True, exist_ok=True)
        with _phase20b_seeded_fixtures_path(self).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return result


def _phase20b_latest_replay_rows(self, limit: int = 20) -> list[dict[str, object]]:
    return list(iter_jsonl(_phase20b_replay_path(self)))[-limit:]


_ORIGINAL_PHASE20B_INSPECT = StudyEngine.inspect


def _phase20b_inspect(
    self,
    *args,
    include_seeded_fixtures=False,
    include_support_snapshot_snippets=False,
    include_recent_ask_audit=False,
    **kwargs,
):
    payload = _ORIGINAL_PHASE20B_INSPECT(self, *args, **kwargs)
    limit = int(kwargs.get("limit", 20) or 20)
    project = kwargs.get("project")
    cycle_id = kwargs.get("cycle_id")
    if include_seeded_fixtures:
        rows = []
        for row in iter_jsonl(_phase20b_seeded_fixtures_path(self)):
            if project and str(row.get("project", "")) != str(project):
                continue
            if cycle_id and str(row.get("cycle_id", "")) != str(cycle_id):
                continue
            rows.append(row)
        payload["seeded_study_fixtures"] = rows[-limit:]
    replay_rows = _phase20b_latest_replay_rows(self, limit=limit)
    if include_support_snapshot_snippets:
        snippets: list[dict[str, object]] = []
        for row in replay_rows:
            context = row.get("evidence_context", {}) if isinstance(row, dict) else {}
            snapshot = context.get("support_snapshot", {}) if isinstance(context, dict) else {}
            for snippet in snapshot.get("evidence_snippets", []) if isinstance(snapshot, dict) else []:
                if isinstance(snippet, dict):
                    snippets.append({"query": row.get("request_text", ""), **snippet})
        payload["support_snapshot_snippets"] = snippets[-limit:]
    if include_recent_ask_audit:
        audit_rows: list[dict[str, object]] = []
        for row in replay_rows:
            for audit in row.get("retrieval_competition_audit", []) if isinstance(row, dict) else []:
                if isinstance(audit, dict):
                    audit_rows.append({"query": row.get("request_text", ""), **audit})
        payload["recent_ask_competition_audit"] = audit_rows[-limit:]
    payload["phase20b"] = {
        "seeded_fixtures": bool(include_seeded_fixtures),
        "support_snapshot_snippets": bool(include_support_snapshot_snippets),
        "recent_ask_audit": bool(include_recent_ask_audit),
    }
    return payload


StudyEngine.seed_study_fixture = _phase20b_seed_study_fixture
StudyEngine.inspect = _phase20b_inspect


def _phase21a_seeded_validation_runs_path(self) -> Path:
    return self.runtime / "study_seeded_validation_runs.jsonl"


def _phase21a_latest_disagreement_claims(self, project: str | None = None, limit: int = 20) -> list[dict[str, object]]:
    claims: list[dict[str, object]] = []
    for row in _phase20b_latest_replay_rows(self, limit=max(limit * 3, 20)):
        for claim in row.get("lattice_claims", []) if isinstance(row, dict) else []:
            if not isinstance(claim, dict) or claim.get("claim_type") != "source_disagreement_claim":
                continue
            if project and str(claim.get("project_name", "")) != str(project):
                continue
            claims.append({"query": row.get("request_text", ""), **claim})
    return claims[-limit:]


def _phase21a_markdown_conflict_summary(
    self,
    project: str | None = None,
    cycle_id: str | None = None,
    limit: int = 20,
) -> str:
    lines = ["# MYTHOS Conflict Audit Summary", ""]
    claims = _phase21a_latest_disagreement_claims(self, project=project, limit=limit)
    if claims:
        lines.append("## Structured Disagreement")
        for claim in claims:
            provenance = claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}
            lines.append(
                f"- `{claim.get('query', '')}` claim=`{claim.get('claim_id', '')}` "
                f"`{provenance.get('source_kind', claim.get('source_subkind', 'source'))}` "
                f"stance=`{provenance.get('stance', '')}` cluster=`{provenance.get('conflict_cluster_id', '')}` "
                f"confidence=`{claim.get('confidence', '')}`"
            )
    snippets: list[dict[str, object]] = []
    audits: list[dict[str, object]] = []
    for row in _phase20b_latest_replay_rows(self, limit=max(limit * 3, 20)):
        context = row.get("evidence_context", {}) if isinstance(row, dict) else {}
        snapshot = context.get("support_snapshot", {}) if isinstance(context, dict) else {}
        for snippet in snapshot.get("evidence_snippets", []) if isinstance(snapshot, dict) else []:
            if isinstance(snippet, dict):
                snippets.append({"query": row.get("request_text", ""), **snippet})
        for audit in row.get("retrieval_competition_audit", []) if isinstance(row, dict) else []:
            if not isinstance(audit, dict):
                continue
            if project and str(audit.get("project", "")) != str(project):
                continue
            if cycle_id and str(audit.get("cycle_id", "")) != str(cycle_id):
                continue
            audits.append({"query": row.get("request_text", ""), **audit})
    if snippets:
        lines.extend(["", "## Support Snippets"])
        for snippet in snippets[-limit:]:
            lines.append(
                f"- `{snippet.get('source_kind', '')}` `{snippet.get('memory_id', '')}`: "
                f"{snippet.get('snippet', '')}"
            )
    if audits:
        lines.extend(["", "## Competition Audit"])
        for audit in audits[-limit:]:
            lines.append(
                f"- `{audit.get('winner_memory_id', '')}` over `{audit.get('loser_memory_id', '')}` "
                f"delta=`{audit.get('score_delta', '')}`"
            )
    return "\n".join(lines).rstrip() + "\n"


def _phase21a_effective_source_policy(project: str | None = None, domain: str | None = None) -> dict[str, object]:
    from mythos_core.lattice.synthesis import _study_response_preference_policy

    effective = _study_response_preference_policy(domain or "", project or "")
    return {
        "phase": "phase21a",
        "project": project or "",
        "domain": domain or "",
        "precedence": ["study_policy", "domain_override", "project_override", "project_budget"],
        "response_primary_preference": effective,
    }


_ORIGINAL_PHASE21A_INSPECT = StudyEngine.inspect


def _phase21a_inspect(
    self,
    *args,
    include_lattice_disagreement=False,
    include_markdown_conflicts=False,
    include_source_policy=False,
    include_seeded_validation_runs=False,
    **kwargs,
):
    payload = _ORIGINAL_PHASE21A_INSPECT(self, *args, **kwargs)
    limit = int(kwargs.get("limit", 20) or 20)
    project = kwargs.get("project")
    cycle_id = kwargs.get("cycle_id")
    domain = kwargs.get("domain")
    if include_lattice_disagreement:
        payload["lattice_disagreement_claims"] = _phase21a_latest_disagreement_claims(self, project=project, limit=limit)
    if include_markdown_conflicts:
        payload["markdown_conflict_summary"] = _phase21a_markdown_conflict_summary(
            self,
            project=project,
            cycle_id=cycle_id,
            limit=limit,
        )
    if include_source_policy:
        payload["effective_source_kind_policy"] = _phase21a_effective_source_policy(project=project, domain=domain)
    if include_seeded_validation_runs:
        rows: list[dict[str, object]] = []
        for row in iter_jsonl(_phase21a_seeded_validation_runs_path(self)):
            if project and str(row.get("project", "")) != str(project):
                continue
            if cycle_id and str(row.get("cycle_id", "")) != str(cycle_id):
                continue
            rows.append(row)
        payload["seeded_validation_runs"] = rows[-limit:]
    payload["phase21a"] = {
        "lattice_disagreement": bool(include_lattice_disagreement),
        "markdown_conflicts": bool(include_markdown_conflicts),
        "source_policy": bool(include_source_policy),
        "seeded_validation_runs": bool(include_seeded_validation_runs),
    }
    return payload


StudyEngine.inspect = _phase21a_inspect


def _phase21b_fixture_payload(path: Path) -> tuple[dict[str, object], list[dict[str, object]]]:
    errors: list[dict[str, object]] = []
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except OSError as exc:
        return {}, [{"scope": "fixture", "field": "fixture", "error": f"could_not_read_fixture: {exc}"}]
    if not text:
        return {}, [{"scope": "fixture", "field": "fixture", "error": "empty_fixture"}]
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return {}, [{"scope": "fixture", "field": "fixture", "error": f"invalid_json: {exc}"}]
    if not isinstance(payload, dict):
        return {}, [{"scope": "fixture", "field": "fixture", "error": "fixture_must_be_json_object"}]
    return payload, errors


def _phase21b_validate_seed_fixture(path: Path) -> tuple[dict[str, object], dict[str, object]]:
    payload, load_errors = _phase21b_fixture_payload(path)
    errors: list[dict[str, object]] = list(load_errors)
    warnings: list[dict[str, object]] = []
    required_top = ["version", "project", "cycle_id", "queries", "memories"]
    for field in required_top:
        if field not in payload:
            errors.append({"scope": "fixture", "field": field, "error": "missing_required_field"})
    memories = payload.get("memories", [])
    if "memories" in payload and not isinstance(memories, list):
        errors.append({"scope": "fixture", "field": "memories", "error": "memories_must_be_list"})
        memories = []
    if isinstance(memories, list) and not memories:
        errors.append({"scope": "fixture", "field": "memories", "error": "memories_must_not_be_empty"})
    for index, row in enumerate(memories if isinstance(memories, list) else [], start=1):
        if not isinstance(row, dict):
            errors.append({"scope": "memory", "index": index, "field": "memory", "error": "memory_must_be_object"})
            continue
        for field in ["content", "source_ref", "source_kind", "source_subkind", "trust"]:
            if not str(row.get(field, "")).strip():
                errors.append({"scope": "memory", "index": index, "field": field, "error": "missing_required_field"})
        if "gravity_score" in row:
            try:
                float(row.get("gravity_score", 0.0))
            except (TypeError, ValueError):
                errors.append({"scope": "memory", "index": index, "field": "gravity_score", "error": "must_be_number"})
        if "confidence" in row:
            try:
                float(row.get("confidence", 0.0))
            except (TypeError, ValueError):
                errors.append({"scope": "memory", "index": index, "field": "confidence", "error": "must_be_number"})
        metadata = row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}
        readme_role = str(row.get("readme_role", metadata.get("readme_role", ""))).strip()
        if readme_role and readme_role not in {"normative", "introductory", "mixed"}:
            warnings.append({"scope": "memory", "index": index, "field": "readme_role", "warning": "unknown_readme_role"})
    validation = {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "schema": {
            "required_top_level": required_top,
            "optional_top_level": ["domain"],
            "required_memory_fields": ["content", "source_ref", "source_kind", "source_subkind", "trust"],
            "optional_memory_fields": ["gravity_score", "confidence", "metadata", "readme_role", "tags"],
        },
        "memory_count": len(memories) if isinstance(memories, list) else 0,
    }
    return payload, validation


def _phase21b_seed_study_fixture(
    self,
    memory_store,
    fixture_path: Path | None = None,
    project: str | None = None,
    cycle_id: str | None = None,
    dry_run: bool = True,
) -> dict[str, object]:
    path = fixture_path or _phase20b_default_study_fixture()
    fixture, validation = _phase21b_validate_seed_fixture(path)
    if not validation.get("valid"):
        return {
            "phase": "phase21b",
            "fixture": str(path),
            "valid": False,
            "dry_run": dry_run,
            "planned": 0,
            "applied": 0,
            "memory_ids": [],
            "memories": [],
            "validation": validation,
            "errors": validation.get("errors", []),
        }
    memories = fixture.get("memories", []) if isinstance(fixture.get("memories", []), list) else []
    selected_project = project or str(fixture.get("project", "curated-router"))
    selected_cycle = cycle_id or str(fixture.get("cycle_id", "cycle_phase21b_custom"))
    domain = str(fixture.get("domain", "systems"))
    fixture_version = str(fixture.get("version", "custom"))
    planned: list[dict[str, object]] = []
    applied_ids: list[str] = []
    for index, row in enumerate(memories, start=1):
        if not isinstance(row, dict):
            continue
        source_kind = str(row.get("source_kind", "doc"))
        source_subkind = str(row.get("source_subkind", source_kind))
        trust = str(row.get("trust", "medium"))
        metadata = row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}
        readme_role = str(row.get("readme_role", metadata.get("readme_role", ""))).strip()
        extra_tags = [str(tag) for tag in row.get("tags", []) if str(tag)] if isinstance(row.get("tags", []), list) else []
        planned_row = {
            "index": index,
            "content": str(row.get("content", ""))[:220],
            "source_ref": str(row.get("source_ref", "")),
            "source_kind": source_kind,
            "source_subkind": source_subkind,
            "trust": trust,
            "project": selected_project,
            "cycle_id": selected_cycle,
            "domain": domain,
            "readme_role": readme_role,
        }
        planned.append(planned_row)
        if dry_run:
            continue
        memory = memory_store.store(
            str(row.get("content", "")),
            memory_type="study_claim",
            source_ref=str(row.get("source_ref", "")),
            gravity_score=float(row.get("gravity_score", 0.78) or 0.78),
            confidence=float(row.get("confidence", 0.84) or 0.84),
        )
        tags = [
            "study:approved",
            "study:seeded_fixture",
            "study:fixture_custom",
            f"study:seeded_fixture:{fixture_version}",
            f"study:project:{selected_project}",
            f"study:cycle:{selected_cycle}",
            f"study:domain:{domain}",
            "study:cycle_state:closed",
            "study:governance_maturity:closed",
            f"study:source_kind:{source_kind}",
            f"study:source_subkind:{source_subkind}",
            f"study:trust:{trust}",
            "study:source_conflict",
            f"study:claim:seeded_{index}",
        ]
        if readme_role:
            tags.append(f"study:readme_role:{readme_role}")
        tags.extend(extra_tags)
        for tag in tags:
            if tag not in memory.semantic_tags:
                memory.semantic_tags.append(tag)
        memory_store.update(memory)
        applied_ids.append(memory.memory_id)
    result = {
        "phase": "phase21b",
        "fixture": str(path),
        "valid": True,
        "validation": validation,
        "project": selected_project,
        "cycle_id": selected_cycle,
        "domain": domain,
        "dry_run": dry_run,
        "planned": len(planned),
        "applied": len(applied_ids),
        "memory_ids": applied_ids,
        "memories": planned,
    }
    if not dry_run:
        row = {
            "event_type": "study_fixture_seeded",
            "timestamp": time.time(),
            **{key: value for key, value in result.items() if key != "memories"},
        }
        _phase20b_seeded_fixtures_path(self).parent.mkdir(parents=True, exist_ok=True)
        with _phase20b_seeded_fixtures_path(self).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return result


def _phase21b_markdown_report_path(self) -> Path:
    return self.runtime / "study_markdown_report_index.jsonl"


def _phase21b_baseline_path(self, project: str) -> Path:
    return self.runtime / "study_validation_baselines" / f"{project or 'default'}.json"


def _phase21b_persist_markdown_report(self, report_type: str, markdown: str, project: str = "", cycle_id: str = "", dry_run: bool = True) -> dict[str, object]:
    report_id = f"{report_type}_{int(time.time() * 1000)}_{hashlib.sha1(markdown.encode('utf-8')).hexdigest()[:8]}"
    relative = Path("data") / "runtime" / "study_markdown_reports" / f"{report_id}.md"
    target = self.root / relative
    result = {
        "report_id": report_id,
        "report_type": report_type,
        "project": project,
        "cycle_id": cycle_id,
        "path": str(target),
        "dry_run": dry_run,
        "applied": False,
    }
    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(markdown, encoding="utf-8")
        row = {"event_type": "study_markdown_report", "timestamp": time.time(), **result}
        _phase21b_markdown_report_path(self).parent.mkdir(parents=True, exist_ok=True)
        with _phase21b_markdown_report_path(self).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        result["applied"] = True
    return result


def _phase21b_compare_baseline(self, project: str, current: dict[str, object], write: bool = False) -> dict[str, object]:
    path = _phase21b_baseline_path(self, project)
    baseline = read_json(path, default={}) if path.exists() else {}
    comparison = {
        "project": project,
        "baseline_path": str(path),
        "found": bool(baseline),
        "written": False,
        "deltas": {},
    }
    current_summary = current.get("audit_summary", {}) if isinstance(current.get("audit_summary", {}), dict) else {}
    baseline_summary = baseline.get("audit_summary", {}) if isinstance(baseline, dict) else {}
    for key in ["queries", "memories_total", "competition_rows", "disagreement_claims", "snippets"]:
        comparison["deltas"][key] = int(current_summary.get(key, 0) or 0) - int(baseline_summary.get(key, 0) or 0)
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
        comparison["written"] = True
        comparison["found"] = True
    return comparison


_ORIGINAL_PHASE21B_INSPECT = StudyEngine.inspect


def _phase21b_disagreement_clusters(self, project: str | None = None, limit: int = 20) -> list[dict[str, object]]:
    clusters: dict[str, dict[str, object]] = {}
    for claim in _phase21a_latest_disagreement_claims(self, project=project, limit=max(limit * 4, 20)):
        provenance = claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}
        cluster_id = str(provenance.get("conflict_cluster_id", "") or claim.get("claim_id", ""))
        if not cluster_id:
            continue
        entry = clusters.setdefault(
            cluster_id,
            {
                "conflict_cluster_id": cluster_id,
                "query_family": provenance.get("query_family", ""),
                "source_kinds": set(),
                "stance_families": set(),
                "claim_ids": [],
                "supporting_memory_ids": set(),
            },
        )
        entry["source_kinds"].add(str(provenance.get("source_kind", "")))
        entry["stance_families"].add(str(provenance.get("stance_family", "")))
        entry["claim_ids"].append(str(claim.get("claim_id", "")))
        for memory_id in provenance.get("supporting_memory_ids", []) if isinstance(provenance.get("supporting_memory_ids", []), list) else []:
            entry["supporting_memory_ids"].add(str(memory_id))
    result: list[dict[str, object]] = []
    for item in clusters.values():
        result.append(
            {
                **item,
                "source_kinds": sorted(item["source_kinds"]),
                "stance_families": sorted(item["stance_families"]),
                "supporting_memory_ids": sorted(item["supporting_memory_ids"]),
            }
        )
    return result[-limit:]


def _phase21b_inspect(
    self,
    *args,
    include_disagreement_ids=False,
    include_grouped_disagreements=False,
    include_markdown_reports=False,
    include_source_ref_policy=False,
    include_baseline_comparison=False,
    include_custom_fixture_status=False,
    include_fixture_validation_errors=False,
    **kwargs,
):
    payload = _ORIGINAL_PHASE21B_INSPECT(self, *args, **kwargs)
    limit = int(kwargs.get("limit", 20) or 20)
    project = kwargs.get("project")
    domain = kwargs.get("domain")
    if include_disagreement_ids:
        claims = _phase21a_latest_disagreement_claims(self, project=project, limit=limit)
        payload["disagreement_claim_ids"] = [
            {
                "claim_id": claim.get("claim_id", ""),
                "cluster_id": (claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}).get("conflict_cluster_id", ""),
                "source_kind": (claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}).get("source_kind", ""),
                "stance_family": (claim.get("provenance", {}) if isinstance(claim.get("provenance", {}), dict) else {}).get("stance_family", ""),
            }
            for claim in claims
        ]
    if include_grouped_disagreements:
        payload["grouped_disagreement_clusters"] = _phase21b_disagreement_clusters(self, project=project, limit=limit)
    if include_markdown_reports:
        rows = []
        for row in iter_jsonl(_phase21b_markdown_report_path(self)):
            if project and str(row.get("project", "")) != str(project):
                continue
            rows.append(row)
        payload["persisted_markdown_reports"] = rows[-limit:]
    if include_source_ref_policy:
        policy = _phase21a_effective_source_policy(project=project, domain=domain)
        preference = policy.get("response_primary_preference", {}) if isinstance(policy.get("response_primary_preference", {}), dict) else {}
        payload["source_ref_policy_resolution"] = {
            "project": project or "",
            "domain": domain or "",
            "precedence": policy.get("precedence", []),
            "source_ref_preferences": preference.get("source_ref_preferences", {}),
            "path_preferences": preference.get("path_preferences", {}),
            "path_calibration": preference.get("path_calibration", {}),
        }
    if include_baseline_comparison:
        path = _phase21b_baseline_path(self, str(project or "default"))
        payload["project_baseline_summary"] = {
            "project": project or "default",
            "path": str(path),
            "found": path.exists(),
            "summary": read_json(path, default={}).get("audit_summary", {}) if path.exists() else {},
        }
    if include_custom_fixture_status or include_fixture_validation_errors:
        rows = []
        errors = []
        for row in iter_jsonl(_phase20b_seeded_fixtures_path(self)):
            if project and str(row.get("project", "")) != str(project):
                continue
            if row.get("phase") == "phase21b" or row.get("valid") is not None:
                rows.append(row)
                validation = row.get("validation", {}) if isinstance(row.get("validation", {}), dict) else {}
                for error in validation.get("errors", []) if isinstance(validation, dict) else []:
                    if isinstance(error, dict):
                        errors.append(error)
        if include_custom_fixture_status:
            payload["custom_seeded_fixtures"] = rows[-limit:]
        if include_fixture_validation_errors:
            payload["fixture_validation_errors"] = errors[-limit:]
    payload["phase21b"] = {
        "disagreement_ids": bool(include_disagreement_ids),
        "grouped_disagreements": bool(include_grouped_disagreements),
        "markdown_reports": bool(include_markdown_reports),
        "source_ref_policy": bool(include_source_ref_policy),
        "baseline_comparison": bool(include_baseline_comparison),
        "custom_fixture_status": bool(include_custom_fixture_status),
        "fixture_validation_errors": bool(include_fixture_validation_errors),
    }
    return payload


StudyEngine.seed_study_fixture = _phase21b_seed_study_fixture
StudyEngine.inspect = _phase21b_inspect
StudyEngine.persist_markdown_report = _phase21b_persist_markdown_report
StudyEngine.compare_study_validation_baseline = _phase21b_compare_baseline


PHASE22A_SUPPORTED_FIXTURE_SCHEMAS = {"1.0.0", "1.0"}
PHASE22A_SUPPORTED_MANIFEST_SCHEMAS = {"1.0.0", "1.0"}


def _phase22a_schema_contract() -> dict[str, object]:
    return {
        "phase": "phase22a",
        "supported_fixture_schema_versions": sorted(PHASE22A_SUPPORTED_FIXTURE_SCHEMAS),
        "supported_manifest_schema_versions": sorted(PHASE22A_SUPPORTED_MANIFEST_SCHEMAS),
        "backward_compatible_without_fixture_schema_version": True,
        "fixture": {
            "required_top_level": ["version", "project", "cycle_id", "queries", "memories"],
            "optional_top_level": ["domain", "fixture_schema_version", "compatibility_version", "migration_notes"],
            "required_memory_fields": ["content", "source_ref", "source_kind", "source_subkind", "trust"],
            "optional_memory_fields": ["gravity_score", "confidence", "metadata", "readme_role", "tags"],
        },
        "manifest": {
            "required_top_level": ["version", "project", "cycle_id", "queries", "sources"],
            "optional_top_level": ["domain", "manifest_schema_version", "fixture_schema_version", "package_path", "compatibility_version", "migration_notes"],
            "required_source_fields": ["path", "source_kind", "source_subkind", "trust"],
            "optional_source_fields": ["source_id", "source_ref", "readme_role", "gravity_score", "confidence", "metadata", "tags"],
        },
    }


def _phase22a_version_error(scope: str, field: str, value: str, supported: set[str]) -> dict[str, object] | None:
    if not value:
        return None
    if value not in supported:
        return {
            "scope": scope,
            "field": field,
            "value": value,
            "error": "unsupported_semantic_version",
            "supported_versions": sorted(supported),
        }
    return None


def _phase22a_validate_seed_fixture(path: Path) -> tuple[dict[str, object], dict[str, object]]:
    payload, validation = _phase21b_validate_seed_fixture(path)
    errors = list(validation.get("errors", []))
    warnings = list(validation.get("warnings", []))
    schema_version = str(payload.get("fixture_schema_version", "") or "")
    compatibility_version = str(payload.get("compatibility_version", "21b-compatible" if not schema_version else "") or "")
    version_error = _phase22a_version_error("fixture", "fixture_schema_version", schema_version, PHASE22A_SUPPORTED_FIXTURE_SCHEMAS)
    if version_error:
        errors.append(version_error)
    if not schema_version:
        warnings.append({
            "scope": "fixture",
            "field": "fixture_schema_version",
            "warning": "missing_schema_version_using_21b_compatibility",
            "compatibility_version": compatibility_version,
        })
    validation = dict(validation)
    validation.update(
        {
            "valid": not errors,
            "errors": errors,
            "warnings": warnings,
            "schema": _phase22a_schema_contract()["fixture"],
            "fixture_schema_version": schema_version or "implicit-21b",
            "compatibility_version": compatibility_version,
            "semantic_schema": _phase22a_schema_contract(),
        }
    )
    return payload, validation


def _phase22a_parse_simple_yaml_manifest(text: str) -> dict[str, object]:
    manifest: dict[str, object] = {}
    section: str | None = None
    current_source: dict[str, object] | None = None

    def parse_value(raw: str) -> object:
        value = raw.strip()
        if value.startswith(("'", '"')) and value.endswith(value[:1]):
            return value[1:-1]
        if value.lower() in {"true", "false"}:
            return value.lower() == "true"
        try:
            return int(value)
        except ValueError:
            pass
        try:
            return float(value)
        except ValueError:
            return value

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0 and not stripped.startswith("- "):
            if ":" not in stripped:
                raise ValueError(f"line {line_number}: expected key: value")
            key, raw_value = stripped.split(":", 1)
            key = key.strip()
            raw_value = raw_value.strip()
            if raw_value:
                manifest[key] = parse_value(raw_value)
                section = None
            else:
                section = key
                manifest.setdefault(key, [])
            current_source = None
            continue
        if stripped.startswith("- "):
            item = stripped[2:].strip()
            if section == "queries":
                manifest.setdefault("queries", [])
                if isinstance(manifest["queries"], list):
                    manifest["queries"].append(str(parse_value(item)))
                current_source = None
                continue
            if section == "sources":
                source: dict[str, object] = {}
                if item:
                    if ":" not in item:
                        raise ValueError(f"line {line_number}: expected source key: value")
                    key, raw_value = item.split(":", 1)
                    source[key.strip()] = parse_value(raw_value)
                manifest.setdefault("sources", [])
                if isinstance(manifest["sources"], list):
                    manifest["sources"].append(source)
                current_source = source
                continue
            raise ValueError(f"line {line_number}: list item outside supported section")
        if section == "sources" and current_source is not None:
            if ":" not in stripped:
                raise ValueError(f"line {line_number}: expected source key: value")
            key, raw_value = stripped.split(":", 1)
            current_source[key.strip()] = parse_value(raw_value)
            continue
        raise ValueError(f"line {line_number}: unsupported simple YAML shape")
    return manifest


def _phase22a_load_manifest(path: Path) -> tuple[dict[str, object], list[dict[str, object]]]:
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except OSError as exc:
        return {}, [{"scope": "manifest", "field": "manifest", "error": f"could_not_read_manifest: {exc}"}]
    if not text:
        return {}, [{"scope": "manifest", "field": "manifest", "error": "empty_manifest"}]
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        if path.suffix.lower() not in {".yaml", ".yml"}:
            return {}, [{"scope": "manifest", "field": "manifest", "error": f"invalid_json_manifest: {exc}"}]
        try:
            payload = _phase22a_parse_simple_yaml_manifest(text)
        except ValueError as yaml_exc:
            return {}, [{"scope": "manifest", "field": "manifest", "error": f"invalid_simple_yaml_manifest: {yaml_exc}"}]
    if not isinstance(payload, dict):
        return {}, [{"scope": "manifest", "field": "manifest", "error": "manifest_must_be_json_object"}]
    return payload, []


def _phase22a_source_ref(project: str, row: dict[str, object], path_ref: str) -> str:
    if row.get("source_ref"):
        return str(row.get("source_ref", ""))
    source_id = str(row.get("source_id", "") or f"{project}_{path_ref.replace('/', '_').replace('.', '_')}")
    source_kind = str(row.get("source_kind", "file"))
    source_subkind = str(row.get("source_subkind", source_kind))
    claim = str(row.get("claim", "") or Path(path_ref).stem)
    return f"study:{source_id}:{source_kind}:{source_subkind}:{path_ref}#section=manifest&claim={claim}"


def _phase22a_build_fixture_from_manifest(
    manifest_path: Path | None = None,
    package_dir: Path | None = None,
) -> dict[str, object]:
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    if manifest_path:
        manifest, load_errors = _phase22a_load_manifest(manifest_path)
        errors.extend(load_errors)
    else:
        manifest = {}
    if package_dir and not manifest:
        manifest = {
            "version": "auto-package-v1",
            "project": package_dir.name,
            "cycle_id": f"cycle_{package_dir.name}_auto",
            "domain": "systems",
            "queries": [
                "Should ambiguous requests always use deep reasoning?",
                "Does the router always use fast path?",
                "Summarize the disagreement between docs, code and tests for ambiguous requests.",
            ],
            "sources": [],
            "package_path": str(package_dir),
        }
        for path in sorted(package_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(package_dir).as_posix()
            lowered = rel.lower()
            if "__pycache__" in lowered or lowered.endswith((".pyc", ".pyo")):
                continue
            if path.suffix.lower() not in {".md", ".py", ".json", ".txt", ".yaml", ".yml"}:
                continue
            if lowered.startswith("tests/"):
                subkind = "test"
            elif lowered.startswith("src/"):
                subkind = "code"
            elif lowered.startswith("docs/") or lowered.startswith("config/"):
                subkind = "docs"
            elif "readme" in lowered:
                subkind = "readme"
            elif lowered.startswith("examples/"):
                subkind = "example"
            else:
                subkind = "docs"
            manifest["sources"].append({"path": rel, "source_kind": "file" if subkind not in {"readme", "example"} else ("repo" if subkind == "readme" else "example"), "source_subkind": subkind, "trust": "high" if subkind in {"test", "code", "docs"} else "medium"})
    if errors:
        return {"valid": False, "manifest": manifest, "fixture": {}, "errors": errors, "warnings": warnings}
    manifest_path = manifest_path or Path(str(manifest.get("_manifest_path", "")) or "manifest.json")
    manifest_schema_version = str(manifest.get("manifest_schema_version", "") or "1.0.0")
    version_error = _phase22a_version_error("manifest", "manifest_schema_version", manifest_schema_version, PHASE22A_SUPPORTED_MANIFEST_SCHEMAS)
    if version_error:
        errors.append(version_error)
    required = ["version", "project", "cycle_id", "queries", "sources"]
    for field in required:
        if field not in manifest:
            errors.append({"scope": "manifest", "field": field, "error": "missing_required_field"})
    sources = manifest.get("sources", [])
    if "sources" in manifest and not isinstance(sources, list):
        errors.append({"scope": "manifest", "field": "sources", "error": "sources_must_be_list"})
        sources = []
    project = str(manifest.get("project", ""))
    domain = str(manifest.get("domain", "systems") or "systems")
    package_hint = package_dir or Path(str(manifest.get("package_path", "")))
    if not package_hint.is_absolute():
        package_hint = (manifest_path.parent / package_hint).resolve()
    memories: list[dict[str, object]] = []
    for index, row in enumerate(sources if isinstance(sources, list) else [], start=1):
        if not isinstance(row, dict):
            errors.append({"scope": "source", "index": index, "field": "source", "error": "source_must_be_object"})
            continue
        for field in ["path", "source_kind", "source_subkind", "trust"]:
            if not str(row.get(field, "")).strip():
                errors.append({"scope": "source", "index": index, "field": field, "error": "missing_required_field"})
        path_ref = str(row.get("path", "")).replace("\\", "/")
        file_path = (package_hint / path_ref).resolve()
        if path_ref and (not file_path.exists() or not file_path.is_file()):
            errors.append({"scope": "source", "index": index, "field": "path", "file": str(file_path), "error": "source_file_not_found"})
            continue
        try:
            content = str(row.get("content", "")) or file_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append({"scope": "source", "index": index, "field": "path", "file": str(file_path), "error": f"could_not_read_source: {exc}"})
            continue
        if not content.strip():
            warnings.append({"scope": "source", "index": index, "field": "path", "file": str(file_path), "warning": "empty_source_skipped"})
            continue
        memory = {
            "content": content.strip(),
            "source_ref": _phase22a_source_ref(project, row, path_ref),
            "source_kind": str(row.get("source_kind", "file")),
            "source_subkind": str(row.get("source_subkind", "docs")),
            "trust": str(row.get("trust", "medium")),
            "metadata": {
                **(row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}),
                "manifest_path": str(manifest_path),
                "package_path": str(package_hint),
                "path_ref": path_ref,
            },
        }
        for key in ["gravity_score", "confidence", "readme_role", "tags"]:
            if key in row:
                memory[key] = row[key]
        memories.append(memory)
    fixture = {
        "fixture_schema_version": str(manifest.get("fixture_schema_version", "1.0.0") or "1.0.0"),
        "compatibility_version": str(manifest.get("compatibility_version", "22a-manifest") or "22a-manifest"),
        "migration_notes": str(manifest.get("migration_notes", "")),
        "version": str(manifest.get("version", "")),
        "project": project,
        "cycle_id": str(manifest.get("cycle_id", "")),
        "domain": domain,
        "queries": [str(query) for query in manifest.get("queries", []) if str(query)],
        "memories": memories,
    }
    _, fixture_validation = _phase22a_validate_seed_fixture_from_payload(fixture)
    for error in fixture_validation.get("errors", []):
        if isinstance(error, dict):
            errors.append({"scope": "built_fixture", **error})
    warnings.extend(fixture_validation.get("warnings", []) if isinstance(fixture_validation.get("warnings", []), list) else [])
    return {
        "valid": not errors,
        "manifest": manifest,
        "fixture": fixture,
        "errors": errors,
        "warnings": warnings,
        "normalized_summary": {
            "project": project,
            "domain": domain,
            "cycle_id": fixture.get("cycle_id", ""),
            "source_count": len(sources) if isinstance(sources, list) else 0,
            "memory_count": len(memories),
            "package_path": str(package_hint),
        },
        "preview_memories": [
            {
                "index": index,
                "source_ref": row.get("source_ref", ""),
                "source_subkind": row.get("source_subkind", ""),
                "trust": row.get("trust", ""),
                "content_preview": str(row.get("content", ""))[:120],
            }
            for index, row in enumerate(memories, start=1)
        ],
    }


def _phase22a_validate_seed_fixture_from_payload(payload: dict[str, object]) -> tuple[dict[str, object], dict[str, object]]:
    path = Path("__phase22a_in_memory_fixture__.json")
    tmp_payload = dict(payload)
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    required_top = ["version", "project", "cycle_id", "queries", "memories"]
    for field in required_top:
        if field not in tmp_payload:
            errors.append({"scope": "fixture", "field": field, "error": "missing_required_field"})
    schema_version = str(tmp_payload.get("fixture_schema_version", "") or "")
    version_error = _phase22a_version_error("fixture", "fixture_schema_version", schema_version, PHASE22A_SUPPORTED_FIXTURE_SCHEMAS)
    if version_error:
        errors.append(version_error)
    memories = tmp_payload.get("memories", [])
    if not isinstance(memories, list) or not memories:
        errors.append({"scope": "fixture", "field": "memories", "error": "memories_must_not_be_empty"})
        memories = []
    for index, row in enumerate(memories, start=1):
        if not isinstance(row, dict):
            errors.append({"scope": "memory", "index": index, "field": "memory", "error": "memory_must_be_object"})
            continue
        for field in ["content", "source_ref", "source_kind", "source_subkind", "trust"]:
            if not str(row.get(field, "")).strip():
                errors.append({"scope": "memory", "index": index, "field": field, "error": "missing_required_field"})
    return tmp_payload, {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "schema": _phase22a_schema_contract()["fixture"],
        "fixture_schema_version": schema_version or "implicit-21b",
        "compatibility_version": str(tmp_payload.get("compatibility_version", "22a") or "22a"),
        "semantic_schema": _phase22a_schema_contract(),
        "memory_count": len(memories),
        "fixture_path": str(path),
    }


def _phase22a_seed_fixture_payload(
    self,
    memory_store,
    fixture: dict[str, object],
    fixture_label: str,
    validation: dict[str, object],
    project: str | None = None,
    cycle_id: str | None = None,
    dry_run: bool = True,
    manifest_build: dict[str, object] | None = None,
) -> dict[str, object]:
    if not validation.get("valid"):
        return {
            "phase": "phase22a",
            "fixture": fixture_label,
            "valid": False,
            "dry_run": dry_run,
            "planned": 0,
            "applied": 0,
            "memory_ids": [],
            "memories": [],
            "validation": validation,
            "manifest_build": manifest_build or {},
            "errors": validation.get("errors", []),
        }
    memories = fixture.get("memories", []) if isinstance(fixture.get("memories", []), list) else []
    selected_project = project or str(fixture.get("project", "curated-router"))
    selected_cycle = cycle_id or str(fixture.get("cycle_id", "cycle_phase22a_custom"))
    domain = str(fixture.get("domain", "systems"))
    fixture_version = str(fixture.get("version", "custom"))
    planned: list[dict[str, object]] = []
    applied_ids: list[str] = []
    for index, row in enumerate(memories, start=1):
        if not isinstance(row, dict):
            continue
        source_kind = str(row.get("source_kind", "doc"))
        source_subkind = str(row.get("source_subkind", source_kind))
        trust = str(row.get("trust", "medium"))
        metadata = row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}
        readme_role = str(row.get("readme_role", metadata.get("readme_role", ""))).strip()
        extra_tags = [str(tag) for tag in row.get("tags", []) if str(tag)] if isinstance(row.get("tags", []), list) else []
        planned_row = {
            "index": index,
            "content": str(row.get("content", ""))[:220],
            "source_ref": str(row.get("source_ref", "")),
            "source_kind": source_kind,
            "source_subkind": source_subkind,
            "trust": trust,
            "project": selected_project,
            "cycle_id": selected_cycle,
            "domain": domain,
            "readme_role": readme_role,
        }
        planned.append(planned_row)
        if dry_run:
            continue
        memory = memory_store.store(
            str(row.get("content", "")),
            memory_type="study_claim",
            source_ref=str(row.get("source_ref", "")),
            gravity_score=float(row.get("gravity_score", 0.78) or 0.78),
            confidence=float(row.get("confidence", 0.84) or 0.84),
        )
        tags = [
            "study:approved",
            "study:seeded_fixture",
            "study:fixture_custom",
            "study:fixture_schema:1.0.0",
            f"study:seeded_fixture:{fixture_version}",
            f"study:project:{selected_project}",
            f"study:cycle:{selected_cycle}",
            f"study:domain:{domain}",
            "study:cycle_state:closed",
            "study:governance_maturity:closed",
            f"study:source_kind:{source_kind}",
            f"study:source_subkind:{source_subkind}",
            f"study:trust:{trust}",
            "study:source_conflict",
            f"study:claim:seeded_{index}",
        ]
        if manifest_build:
            tags.append("study:manifest_seeded")
        if readme_role:
            tags.append(f"study:readme_role:{readme_role}")
        tags.extend(extra_tags)
        for tag in tags:
            if tag not in memory.semantic_tags:
                memory.semantic_tags.append(tag)
        memory_store.update(memory)
        applied_ids.append(memory.memory_id)
    result = {
        "phase": "phase22a",
        "fixture": fixture_label,
        "valid": True,
        "validation": validation,
        "manifest_build": manifest_build or {},
        "project": selected_project,
        "cycle_id": selected_cycle,
        "domain": domain,
        "dry_run": dry_run,
        "planned": len(planned),
        "applied": len(applied_ids),
        "memory_ids": applied_ids,
        "memories": planned,
    }
    if not dry_run:
        row = {
            "event_type": "study_fixture_seeded",
            "timestamp": time.time(),
            **{key: value for key, value in result.items() if key != "memories"},
        }
        _phase20b_seeded_fixtures_path(self).parent.mkdir(parents=True, exist_ok=True)
        with _phase20b_seeded_fixtures_path(self).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return result


_ORIGINAL_PHASE22A_SEED = StudyEngine.seed_study_fixture


def _phase22a_seed_study_fixture(
    self,
    memory_store,
    fixture_path: Path | None = None,
    project: str | None = None,
    cycle_id: str | None = None,
    dry_run: bool = True,
    manifest_path: Path | None = None,
    package_dir: Path | None = None,
) -> dict[str, object]:
    if manifest_path or package_dir:
        build = _phase22a_build_fixture_from_manifest(manifest_path=manifest_path, package_dir=package_dir)
        fixture = build.get("fixture", {}) if isinstance(build.get("fixture", {}), dict) else {}
        _, validation = _phase22a_validate_seed_fixture_from_payload(fixture) if fixture else ({}, {"valid": False, "errors": build.get("errors", []), "warnings": build.get("warnings", []), "schema": _phase22a_schema_contract()["fixture"]})
        if build.get("errors"):
            validation = dict(validation)
            validation["valid"] = False
            validation["errors"] = build.get("errors", [])
            validation["warnings"] = build.get("warnings", [])
        return _phase22a_seed_fixture_payload(
            self,
            memory_store,
            fixture,
            str(manifest_path or package_dir or "manifest"),
            validation,
            project=project,
            cycle_id=cycle_id,
            dry_run=dry_run,
            manifest_build=build,
        )
    path = fixture_path or _phase20b_default_study_fixture()
    fixture, validation = _phase22a_validate_seed_fixture(path)
    return _phase22a_seed_fixture_payload(
        self,
        memory_store,
        fixture,
        str(path),
        validation,
        project=project,
        cycle_id=cycle_id,
        dry_run=dry_run,
    )


def _phase22a_baseline_markdown(project: str, current: dict[str, object], comparison: dict[str, object]) -> str:
    lines = ["# MYTHOS Study Baseline Comparison", ""]
    lines.append(f"- Project: `{project}`")
    lines.append(f"- Baseline found: `{comparison.get('found', False)}`")
    lines.append(f"- Baseline written: `{comparison.get('written', False)}`")
    lines.append("")
    lines.append("## Deltas")
    for key, value in (comparison.get("deltas", {}) if isinstance(comparison.get("deltas", {}), dict) else {}).items():
        lines.append(f"- {key}: `{value}`")
    lines.append("")
    lines.append("## Queries")
    for row in current.get("query_results", []) if isinstance(current.get("query_results", []), list) else []:
        if isinstance(row, dict):
            ids = row.get("disagreement_claim_ids", []) if isinstance(row.get("disagreement_claim_ids", []), list) else []
            lines.append(
                f"- `{row.get('query', '')}`: memories={row.get('memories', 0)}, snippets={row.get('snippets', 0)}, "
                f"audit={row.get('competition_audit', 0)}, disagreement_ids={', '.join(str(item) for item in ids[:4])}"
            )
    lines.append("")
    lines.append("## Competition Audit")
    for row in current.get("competition_audit_sample", []) if isinstance(current.get("competition_audit_sample", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- winner `{row.get('winner_memory_id', '')}` over `{row.get('loser_memory_id', '')}` delta=`{row.get('score_delta', '')}`")
    lines.append("")
    lines.append("## Snippet Sample")
    for row in current.get("snippet_sample", []) if isinstance(current.get("snippet_sample", []), list) else []:
        if isinstance(row, dict):
            lines.append(f"- `{row.get('memory_id', '')}` {row.get('snippet', '')}")
    return "\n".join(lines).rstrip() + "\n"


def _phase22a_compare_baseline(self, project: str, current: dict[str, object], write: bool = False) -> dict[str, object]:
    comparison = _phase21b_compare_baseline(self, project, current, write=write)
    markdown = _phase22a_baseline_markdown(project, current, comparison)
    md_path = _phase21b_baseline_path(self, project).with_suffix(".md")
    comparison["markdown"] = markdown
    comparison["markdown_path"] = str(md_path)
    if write:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(markdown, encoding="utf-8")
        comparison["markdown_written"] = True
    else:
        comparison["markdown_written"] = False
    return comparison


def _phase22a_audit_side_project(row: dict[str, object], side: str) -> set[str]:
    key = f"{side}_influences"
    projects: set[str] = set()
    for influence in row.get(key, []) if isinstance(row.get(key, []), list) else []:
        if not isinstance(influence, dict):
            continue
        for tag in influence.get("study_tags", []):
            if isinstance(tag, str) and tag.startswith("study:project:"):
                projects.add(tag.split(":", 2)[2])
    return projects


def _phase22a_filter_recent_audit_rows(
    rows: list[dict[str, object]],
    winner_project: str | None = None,
    loser_project: str | None = None,
    query: str | None = None,
    cycle_id: str | None = None,
    source_kind: str | None = None,
) -> list[dict[str, object]]:
    selected: list[dict[str, object]] = []
    query_lower = str(query or "").lower()
    for row in rows:
        if winner_project and winner_project not in _phase22a_audit_side_project(row, "winner"):
            continue
        if loser_project and loser_project not in _phase22a_audit_side_project(row, "loser"):
            continue
        if query_lower and query_lower not in str(row.get("query", "")).lower():
            continue
        if cycle_id and str(row.get("cycle_id", "")) != str(cycle_id):
            continue
        if source_kind and source_kind not in {str(row.get("winner_source_kind", "")), str(row.get("loser_source_kind", ""))}:
            continue
        selected.append(row)
    return selected


def _phase22a_enrich_audit_rows_from_memory_store(rows: list[dict[str, object]], memory_store) -> list[dict[str, object]]:
    if memory_store is None:
        return rows
    try:
        items = {item.memory_id: item for item in memory_store.all_items()}
    except AttributeError:
        return rows
    enriched: list[dict[str, object]] = []
    for row in rows:
        row = dict(row)
        for side in ("winner", "loser"):
            memory = items.get(str(row.get(f"{side}_memory_id", "")))
            if not memory:
                continue
            tags = [str(tag) for tag in memory.semantic_tags]
            row.setdefault(f"{side}_influences", [{"memory_id": memory.memory_id, "study_tags": tags, "source_ref": memory.source_ref}])
            for tag in tags:
                if tag.startswith("study:project:"):
                    row.setdefault(f"{side}_project", tag.split(":", 2)[2])
        enriched.append(row)
    return enriched


_ORIGINAL_PHASE22A_INSPECT = StudyEngine.inspect


def _phase22a_inspect(
    self,
    *args,
    include_fixture_schema=False,
    include_manifest_summary=False,
    include_baseline_markdown=False,
    include_migrated_clusters=False,
    include_package_seed_runs=False,
    include_manifest_build_preview=False,
    recent_winner_project: str | None = None,
    recent_loser_project: str | None = None,
    recent_query: str | None = None,
    recent_source_kind: str | None = None,
    manifest_path: Path | None = None,
    package_dir: Path | None = None,
    **kwargs,
):
    payload = _ORIGINAL_PHASE22A_INSPECT(self, *args, **kwargs)
    limit = int(kwargs.get("limit", 20) or 20)
    project = kwargs.get("project")
    if include_fixture_schema:
        payload["fixture_schema"] = _phase22a_schema_contract()
    if include_manifest_summary or include_manifest_build_preview:
        build = _phase22a_build_fixture_from_manifest(manifest_path=manifest_path, package_dir=package_dir) if (manifest_path or package_dir) else {}
        if include_manifest_summary:
            payload["manifest_derived_fixture_summary"] = build.get("normalized_summary", {}) if isinstance(build, dict) else {}
        if include_manifest_build_preview:
            payload["manifest_build_preview"] = build
    if include_baseline_markdown:
        md_path = _phase21b_baseline_path(self, str(project or "default")).with_suffix(".md")
        payload["baseline_markdown_reference"] = {"path": str(md_path), "found": md_path.exists()}
        if md_path.exists():
            payload["baseline_markdown_preview"] = md_path.read_text(encoding="utf-8")[:1200]
    if include_migrated_clusters:
        clusters = _phase21b_disagreement_clusters(self, project=project, limit=limit)
        payload["migrated_cluster_summary"] = [
            {
                **cluster,
                "migration_key": "|".join(cluster.get("source_kinds", [])) + ":" + str(cluster.get("query_family", "")),
                "merge_strategy": "query_family_source_kind_stance_and_normalized_source_ref",
            }
            for cluster in clusters
        ]
    if include_package_seed_runs:
        rows = [
            row for row in iter_jsonl(_phase20b_seeded_fixtures_path(self))
            if (not project or str(row.get("project", "")) == str(project)) and bool(row.get("manifest_build"))
        ]
        payload["package_seed_runs"] = rows[-limit:]
    if payload.get("recent_ask_competition_audit"):
        rows = payload.get("recent_ask_competition_audit", [])
        if isinstance(rows, list):
            rows = _phase22a_enrich_audit_rows_from_memory_store([row for row in rows if isinstance(row, dict)], kwargs.get("memory_store"))
            payload["recent_ask_competition_audit"] = _phase22a_filter_recent_audit_rows(
                rows,
                winner_project=recent_winner_project,
                loser_project=recent_loser_project,
                query=recent_query,
                cycle_id=kwargs.get("cycle_id"),
                source_kind=recent_source_kind,
            )[-limit:]
            payload["recent_ask_audit_filters"] = {
                "winner_project": recent_winner_project or "",
                "loser_project": recent_loser_project or "",
                "query": recent_query or "",
                "cycle_id": kwargs.get("cycle_id") or "",
                "source_kind": recent_source_kind or "",
            }
    payload["phase22a"] = {
        "fixture_schema": bool(include_fixture_schema),
        "manifest_summary": bool(include_manifest_summary),
        "baseline_markdown": bool(include_baseline_markdown),
        "migrated_clusters": bool(include_migrated_clusters),
        "package_seed_runs": bool(include_package_seed_runs),
        "manifest_build_preview": bool(include_manifest_build_preview),
        "recent_ask_audit_filters": bool(recent_winner_project or recent_loser_project or recent_query or recent_source_kind),
    }
    return payload


StudyEngine.seed_study_fixture = _phase22a_seed_study_fixture
StudyEngine.inspect = _phase22a_inspect
StudyEngine.compare_study_validation_baseline = _phase22a_compare_baseline
StudyEngine.build_study_fixture_from_manifest = staticmethod(_phase22a_build_fixture_from_manifest)
StudyEngine.fixture_schema_contract = staticmethod(_phase22a_schema_contract)


PHASE22B_CURRENT_SCHEMA_VERSION = "1.0.0"
PHASE22B_COMPAT_FIXTURE_VERSIONS = {"1.0": PHASE22B_CURRENT_SCHEMA_VERSION, "1.0.0": PHASE22B_CURRENT_SCHEMA_VERSION}
PHASE22B_COMPAT_MANIFEST_VERSIONS = {"1.0": PHASE22B_CURRENT_SCHEMA_VERSION, "1.0.0": PHASE22B_CURRENT_SCHEMA_VERSION}
PHASE22B_PREPARED_FIXTURE_VERSIONS = {"1.1.0"}
PHASE22B_PREPARED_MANIFEST_VERSIONS = {"1.1.0"}
PHASE22B_FAILURE_TAXONOMY = {
    "schema_invalid": "Fixture schema version or required fixture fields are invalid.",
    "manifest_invalid": "Manifest version, structure, or source rows are invalid.",
    "migration_required": "The input requires an explicit schema migration not yet supported.",
    "seed_failed": "The seed/build step failed before running queries.",
    "no_memories": "No useful memories were produced or retrieved.",
    "no_snippets": "Support snapshot snippets are empty.",
    "no_disagreement": "Expected disagreement claims were not produced.",
    "competition_missing": "Competition audit did not appear where conflict was expected.",
    "baseline_regression": "Current validation regressed versus the stored baseline.",
}


def _phase22b_schema_docs_path() -> Path:
    return Path(__file__).resolve().parents[2] / "docs" / "study_custom_schema.md"


def _phase22b_schema_contract() -> dict[str, object]:
    return {
        "phase": "phase22b",
        "current_fixture_schema_version": PHASE22B_CURRENT_SCHEMA_VERSION,
        "current_manifest_schema_version": PHASE22B_CURRENT_SCHEMA_VERSION,
        "compatible_fixture_versions": sorted(PHASE22B_COMPAT_FIXTURE_VERSIONS),
        "compatible_manifest_versions": sorted(PHASE22B_COMPAT_MANIFEST_VERSIONS),
        "prepared_fixture_versions": sorted(PHASE22B_PREPARED_FIXTURE_VERSIONS),
        "prepared_manifest_versions": sorted(PHASE22B_PREPARED_MANIFEST_VERSIONS),
        "docs_path": str(_phase22b_schema_docs_path()),
        "backward_compatible_without_fixture_schema_version": True,
        "fixture": {
            "required_top_level": ["version", "project", "cycle_id", "queries", "memories"],
            "optional_top_level": ["domain", "fixture_schema_version", "compatibility_version", "migration_notes"],
            "required_memory_fields": ["content", "source_ref", "source_kind", "source_subkind", "trust"],
            "optional_memory_fields": ["gravity_score", "confidence", "metadata", "readme_role", "tags"],
        },
        "manifest": {
            "required_top_level": ["version", "project", "cycle_id", "queries", "sources"],
            "optional_top_level": ["domain", "manifest_schema_version", "fixture_schema_version", "package_path", "compatibility_version", "migration_notes"],
            "required_source_fields": ["path", "source_kind", "source_subkind", "trust"],
            "optional_source_fields": ["source_id", "source_ref", "readme_role", "gravity_score", "confidence", "metadata", "tags"],
        },
        "migrations": {
            "fixture": {
                "1.0": {
                    "target": "1.0.0",
                    "mode": "compatible_normalization",
                    "notes": "Alias legacy 1.0 to canonical 1.0.0 without changing field semantics.",
                },
                "1.1.0": {
                    "target": "",
                    "mode": "reserved_future_version",
                    "notes": "Prepared but not yet supported; reject explicitly until migration logic exists.",
                },
            },
            "manifest": {
                "1.0": {
                    "target": "1.0.0",
                    "mode": "compatible_normalization",
                    "notes": "Alias legacy 1.0 to canonical 1.0.0 without changing field semantics.",
                },
                "1.1.0": {
                    "target": "",
                    "mode": "reserved_future_version",
                    "notes": "Prepared but not yet supported; reject explicitly until migration logic exists.",
                },
            },
        },
        "failure_taxonomy": PHASE22B_FAILURE_TAXONOMY,
    }


def _phase22b_version_resolution(
    scope: str,
    field: str,
    value: str,
    compatibility_map: dict[str, str],
    prepared_versions: set[str],
) -> dict[str, object]:
    raw = str(value or "")
    if not raw:
        return {
            "raw_version": "",
            "normalized_version": "",
            "compatible": True,
            "migrated": False,
            "migration_summary": {
                "scope": scope,
                "field": field,
                "raw_version": "",
                "normalized_version": "",
                "mode": "implicit_backward_compatibility",
            },
            "warnings": [],
            "error": None,
        }
    if raw in compatibility_map:
        normalized = compatibility_map[raw]
        migrated = normalized != raw
        warning = None
        if migrated:
            warning = {
                "scope": scope,
                "field": field,
                "warning": "schema_version_normalized",
                "raw_version": raw,
                "normalized_version": normalized,
            }
        return {
            "raw_version": raw,
            "normalized_version": normalized,
            "compatible": True,
            "migrated": migrated,
            "migration_summary": {
                "scope": scope,
                "field": field,
                "raw_version": raw,
                "normalized_version": normalized,
                "mode": "compatible_normalization" if migrated else "native",
            },
            "warnings": [warning] if warning else [],
            "error": None,
        }
    if raw in prepared_versions:
        return {
            "raw_version": raw,
            "normalized_version": "",
            "compatible": False,
            "migrated": False,
            "migration_summary": {
                "scope": scope,
                "field": field,
                "raw_version": raw,
                "normalized_version": "",
                "mode": "future_version_not_yet_supported",
            },
            "warnings": [],
            "error": {
                "scope": scope,
                "field": field,
                "value": raw,
                "error": "future_semantic_version_not_supported_yet",
                "prepared_versions": sorted(prepared_versions),
                "supported_versions": sorted(set(compatibility_map)),
            },
        }
    return {
        "raw_version": raw,
        "normalized_version": "",
        "compatible": False,
        "migrated": False,
        "migration_summary": {
            "scope": scope,
            "field": field,
            "raw_version": raw,
            "normalized_version": "",
            "mode": "unsupported",
        },
        "warnings": [],
        "error": {
            "scope": scope,
            "field": field,
            "value": raw,
            "error": "unsupported_semantic_version",
            "supported_versions": sorted(set(compatibility_map)),
        },
    }


def _phase22b_parse_scalar(value: str) -> object:
    raw = value.strip()
    if raw.startswith(("'", '"')) and raw.endswith(raw[:1]):
        return raw[1:-1]
    if raw.lower() in {"true", "false"}:
        return raw.lower() == "true"
    if raw.lower() in {"null", "none"}:
        return ""
    try:
        return int(raw)
    except ValueError:
        pass
    try:
        return float(raw)
    except ValueError:
        return raw


def _phase22b_parse_simple_yaml_manifest(text: str) -> dict[str, object]:
    manifest: dict[str, object] = {}
    section: str | None = None
    current_source: dict[str, object] | None = None
    nested_key: str | None = None
    nested_indent = 0

    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0 and not stripped.startswith("- "):
            nested_key = None
            current_source = None
            if ":" not in stripped:
                raise ValueError(f"line {line_number}: expected key: value")
            key, raw_value = stripped.split(":", 1)
            key = key.strip()
            raw_value = raw_value.strip()
            if raw_value:
                manifest[key] = _phase22b_parse_scalar(raw_value)
                section = None
            else:
                section = key
                manifest[key] = [] if key in {"queries", "sources"} else {}
            continue
        if stripped.startswith("- "):
            item = stripped[2:].strip()
            if section == "queries":
                manifest.setdefault("queries", [])
                if not isinstance(manifest["queries"], list):
                    raise ValueError(f"line {line_number}: queries must be a list")
                manifest["queries"].append(str(_phase22b_parse_scalar(item)))
                nested_key = None
                current_source = None
                continue
            if section == "sources":
                if not isinstance(manifest.get("sources", []), list):
                    raise ValueError(f"line {line_number}: sources must be a list")
                source: dict[str, object] = {}
                if item:
                    if ":" not in item:
                        raise ValueError(f"line {line_number}: expected source key: value")
                    key, raw_value = item.split(":", 1)
                    source[key.strip()] = _phase22b_parse_scalar(raw_value)
                manifest["sources"].append(source)
                current_source = source
                nested_key = None
                nested_indent = indent
                continue
            if current_source is not None and nested_key and isinstance(current_source.get(nested_key), list):
                current_source[nested_key].append(_phase22b_parse_scalar(item))
                continue
            raise ValueError(f"line {line_number}: list item outside supported section")
        if section == "sources" and current_source is not None:
            if nested_key and indent <= nested_indent:
                nested_key = None
            if ":" not in stripped:
                raise ValueError(f"line {line_number}: expected source key: value")
            key, raw_value = stripped.split(":", 1)
            key = key.strip()
            raw_value = raw_value.strip()
            if nested_key and indent > nested_indent and isinstance(current_source.get(nested_key), dict):
                current_source[nested_key][key] = _phase22b_parse_scalar(raw_value)
                continue
            if raw_value:
                current_source[key] = _phase22b_parse_scalar(raw_value)
                continue
            current_source[key] = [] if key in {"tags"} else {}
            nested_key = key
            nested_indent = indent
            continue
        raise ValueError(f"line {line_number}: unsupported YAML shape or indentation")
    return manifest


def _phase22b_load_manifest(path: Path) -> tuple[dict[str, object], list[dict[str, object]], dict[str, object]]:
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except OSError as exc:
        return {}, [{"scope": "manifest", "field": "manifest", "error": f"could_not_read_manifest: {exc}"}], {}
    if not text:
        return {}, [{"scope": "manifest", "field": "manifest", "error": "empty_manifest"}], {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        if path.suffix.lower() not in {".yaml", ".yml"}:
            return {}, [{"scope": "manifest", "field": "manifest", "error": f"invalid_json_manifest: {exc}"}], {}
        try:
            payload = _phase22b_parse_simple_yaml_manifest(text)
        except ValueError as yaml_exc:
            return {}, [{"scope": "manifest", "field": "manifest", "error": f"invalid_simple_yaml_manifest: {yaml_exc}"}], {}
    if not isinstance(payload, dict):
        return {}, [{"scope": "manifest", "field": "manifest", "error": "manifest_must_be_object"}], {}
    resolution = _phase22b_version_resolution(
        "manifest",
        "manifest_schema_version",
        str(payload.get("manifest_schema_version", "") or PHASE22B_CURRENT_SCHEMA_VERSION),
        PHASE22B_COMPAT_MANIFEST_VERSIONS,
        PHASE22B_PREPARED_MANIFEST_VERSIONS,
    )
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = list(resolution.get("warnings", []))
    if resolution.get("error"):
        errors.append(resolution["error"])
    payload["manifest_schema_version"] = resolution.get("normalized_version") or str(payload.get("manifest_schema_version", "") or "")
    return payload, errors + warnings[:0], {
        "migration_summary": resolution.get("migration_summary", {}),
        "warnings": warnings,
        "errors": errors,
        "compatibility_summary": {
            "scope": "manifest",
            "raw_version": resolution.get("raw_version", ""),
            "normalized_version": resolution.get("normalized_version", ""),
            "compatible": resolution.get("compatible", False),
            "prepared_versions": sorted(PHASE22B_PREPARED_MANIFEST_VERSIONS),
        },
    }


def _phase22b_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "section"


def _phase22b_join_small_sections(sections: list[dict[str, object]], min_chars: int = 180) -> list[dict[str, object]]:
    joined: list[dict[str, object]] = []
    buffer: dict[str, object] | None = None
    for section in sections:
        content = str(section.get("content", "")).strip()
        if not content:
            continue
        if buffer is None:
            buffer = dict(section)
            continue
        if len(str(buffer.get("content", ""))) < min_chars:
            buffer["content"] = str(buffer.get("content", "")).rstrip() + "\n\n" + content
            buffer["title"] = str(buffer.get("title", "") or section.get("title", "section"))
            continue
        joined.append(buffer)
        buffer = dict(section)
    if buffer is not None:
        joined.append(buffer)
    return joined


def _phase22b_chunk_text(title: str, text: str, max_chars: int) -> list[dict[str, object]]:
    blocks: list[dict[str, object]] = []
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    current = ""
    chunk_index = 1
    for part in paragraphs or [text.strip()]:
        if current and len(current) + len(part) + 2 > max_chars:
            blocks.append({"title": title if chunk_index == 1 else f"{title} {chunk_index}", "content": current.strip()})
            chunk_index += 1
            current = part
        else:
            current = f"{current}\n\n{part}".strip() if current else part
    if current.strip():
        blocks.append({"title": title if chunk_index == 1 else f"{title} {chunk_index}", "content": current.strip()})
    return blocks


def _phase22b_split_markdown_sections(content: str, path_ref: str, max_chars: int) -> list[dict[str, object]]:
    matches = list(re.finditer(r"(?m)^(#{1,4})\s+(.+?)\s*$", content))
    if not matches:
        return _phase22b_chunk_text(Path(path_ref).stem or "document", content, max_chars)
    sections: list[dict[str, object]] = []
    if matches[0].start() > 0:
        preface = content[: matches[0].start()].strip()
        if preface:
            sections.extend(_phase22b_chunk_text("preface", preface, max_chars))
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        block = content[start:end].strip()
        title = match.group(2).strip()
        sections.extend(_phase22b_chunk_text(title, block, max_chars))
    return sections


def _phase22b_split_code_sections(content: str, path_ref: str, max_chars: int) -> list[dict[str, object]]:
    matches = list(re.finditer(r"(?m)^(def|class)\s+([A-Za-z0-9_]+)\b", content))
    if not matches:
        return _phase22b_chunk_text(Path(path_ref).stem or "code", content, max_chars)
    sections: list[dict[str, object]] = []
    if matches[0].start() > 0:
        header = content[: matches[0].start()].strip()
        if header:
            sections.extend(_phase22b_chunk_text("module_header", header, max_chars))
    for index, match in enumerate(matches):
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(content)
        block = content[start:end].strip()
        sections.extend(_phase22b_chunk_text(match.group(2), block, max_chars))
    return sections


def _phase22b_split_structured_sections(content: str, path_ref: str, max_chars: int) -> list[dict[str, object]]:
    lines = [line.rstrip() for line in content.splitlines()]
    boundaries: list[tuple[str, int]] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if re.match(r'^"[^"]+"\s*:\s*', stripped) or re.match(r"^[A-Za-z0-9_]+:\s*$", stripped):
            title = stripped.split(":", 1)[0].strip().strip('"')
            boundaries.append((title, index))
    if not boundaries:
        return _phase22b_chunk_text(Path(path_ref).stem or "config", content, max_chars)
    sections: list[dict[str, object]] = []
    for index, (title, start_line) in enumerate(boundaries):
        end_line = boundaries[index + 1][1] if index + 1 < len(boundaries) else len(lines)
        block = "\n".join(lines[start_line:end_line]).strip()
        sections.extend(_phase22b_chunk_text(title, block, max_chars))
    return sections


def _phase22b_sectionize_content(content: str, path_ref: str, source_subkind: str, section_aware: bool) -> list[dict[str, object]]:
    normalized = str(content or "").strip()
    if not normalized:
        return []
    if not section_aware:
        return [{"title": Path(path_ref).stem or "document", "content": normalized}]
    max_chars = 900
    lowered = path_ref.lower()
    if lowered.endswith((".md", ".txt")) or source_subkind in {"readme", "docs", "example"}:
        sections = _phase22b_split_markdown_sections(normalized, path_ref, max_chars)
    elif lowered.endswith(".py") or source_subkind in {"code", "test"}:
        sections = _phase22b_split_code_sections(normalized, path_ref, max_chars)
    elif lowered.endswith((".json", ".yaml", ".yml")) or "config/" in lowered:
        sections = _phase22b_split_structured_sections(normalized, path_ref, max_chars)
    else:
        sections = _phase22b_chunk_text(Path(path_ref).stem or "document", normalized, max_chars)
    sections = _phase22b_join_small_sections(sections)
    result: list[dict[str, object]] = []
    for index, section in enumerate(sections, start=1):
        chunk = str(section.get("content", "")).strip()
        if not chunk:
            continue
        result.append(
            {
                "title": str(section.get("title", "") or f"section_{index}"),
                "section_index": index,
                "content": chunk,
                "snippet_preview": normalize_text(chunk)[:160],
            }
        )
    return result or [{"title": Path(path_ref).stem or "document", "section_index": 1, "content": normalized, "snippet_preview": normalize_text(normalized)[:160]}]


def _phase22b_source_ref(project: str, row: dict[str, object], path_ref: str, section_title: str, section_index: int) -> str:
    base = _phase22a_source_ref(project, row, path_ref)
    suffix = f"&section_index={section_index}&section_title={_phase22b_slug(section_title)}"
    return base if f"section_index={section_index}" in base else f"{base}{suffix}"


def _phase22b_validate_seed_fixture_from_payload(payload: dict[str, object]) -> tuple[dict[str, object], dict[str, object]]:
    tmp_payload = dict(payload)
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    for field in ["version", "project", "cycle_id", "queries", "memories"]:
        if field not in tmp_payload:
            errors.append({"scope": "fixture", "field": field, "error": "missing_required_field"})
    resolution = _phase22b_version_resolution(
        "fixture",
        "fixture_schema_version",
        str(tmp_payload.get("fixture_schema_version", "") or ""),
        PHASE22B_COMPAT_FIXTURE_VERSIONS,
        PHASE22B_PREPARED_FIXTURE_VERSIONS,
    )
    warnings.extend(resolution.get("warnings", []))
    if resolution.get("error"):
        errors.append(resolution["error"])
    normalized_version = str(resolution.get("normalized_version", "") or "")
    if normalized_version:
        tmp_payload["fixture_schema_version"] = normalized_version
    elif not tmp_payload.get("fixture_schema_version"):
        warnings.append({
            "scope": "fixture",
            "field": "fixture_schema_version",
            "warning": "missing_schema_version_using_21b_compatibility",
            "compatibility_version": str(tmp_payload.get("compatibility_version", "21b-compatible") or "21b-compatible"),
        })
    memories = tmp_payload.get("memories", [])
    if not isinstance(memories, list) or not memories:
        errors.append({"scope": "fixture", "field": "memories", "error": "memories_must_not_be_empty"})
        memories = []
    for index, row in enumerate(memories, start=1):
        if not isinstance(row, dict):
            errors.append({"scope": "memory", "index": index, "field": "memory", "error": "memory_must_be_object"})
            continue
        for field in ["content", "source_ref", "source_kind", "source_subkind", "trust"]:
            if not str(row.get(field, "")).strip():
                errors.append({"scope": "memory", "index": index, "field": field, "error": "missing_required_field"})
    return tmp_payload, {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "schema": _phase22b_schema_contract()["fixture"],
        "fixture_schema_version": str(tmp_payload.get("fixture_schema_version", "") or "implicit-21b"),
        "compatibility_version": str(tmp_payload.get("compatibility_version", "22b") or "22b"),
        "semantic_schema": _phase22b_schema_contract(),
        "migration_summary": resolution.get("migration_summary", {}),
        "compatibility_summary": {
            "scope": "fixture",
            "raw_version": resolution.get("raw_version", ""),
            "normalized_version": resolution.get("normalized_version", ""),
            "compatible": resolution.get("compatible", False) or not resolution.get("raw_version", ""),
        },
        "memory_count": len(memories),
        "fixture_path": "__phase22b_in_memory_fixture__.json",
    }


def _phase22b_validate_seed_fixture(path: Path) -> tuple[dict[str, object], dict[str, object]]:
    payload, validation = _phase21b_validate_seed_fixture(path)
    migrated_payload, extra = _phase22b_validate_seed_fixture_from_payload(payload)
    validation = dict(validation)
    validation.update(extra)
    return migrated_payload, validation


def _phase22b_build_fixture_from_manifest(
    manifest_path: Path | None = None,
    package_dir: Path | None = None,
    section_aware: bool = False,
) -> dict[str, object]:
    errors: list[dict[str, object]] = []
    warnings: list[dict[str, object]] = []
    migration: dict[str, object] = {}
    if manifest_path:
        manifest, load_errors, migration = _phase22b_load_manifest(manifest_path)
        errors.extend(load_errors)
        warnings.extend(migration.get("warnings", []))
        if migration.get("errors"):
            errors.extend(migration.get("errors", []))
    else:
        manifest = {}
    if package_dir and not manifest:
        manifest = {
            "manifest_schema_version": PHASE22B_CURRENT_SCHEMA_VERSION,
            "fixture_schema_version": PHASE22B_CURRENT_SCHEMA_VERSION,
            "compatibility_version": "22b-package-auto",
            "version": "auto-package-v2",
            "project": package_dir.name,
            "cycle_id": f"cycle_{package_dir.name}_auto",
            "domain": "systems",
            "queries": [
                "Should ambiguous requests always use deep reasoning?",
                "Does the router always use fast path?",
                "Summarize the disagreement between docs, code and tests for ambiguous requests.",
            ],
            "sources": [],
            "package_path": str(package_dir),
        }
        for path in sorted(package_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(package_dir).as_posix()
            lowered = rel.lower()
            if "__pycache__" in lowered or lowered.endswith((".pyc", ".pyo")):
                continue
            if path.suffix.lower() not in {".md", ".py", ".json", ".txt", ".yaml", ".yml"}:
                continue
            if lowered.startswith("tests/"):
                subkind = "test"
            elif lowered.startswith("src/"):
                subkind = "code"
            elif lowered.startswith("docs/") or lowered.startswith("config/"):
                subkind = "docs"
            elif "readme" in lowered:
                subkind = "readme"
            elif lowered.startswith("examples/"):
                subkind = "example"
            else:
                subkind = "docs"
            manifest["sources"].append(
                {
                    "path": rel,
                    "source_kind": "file" if subkind not in {"readme", "example"} else ("repo" if subkind == "readme" else "example"),
                    "source_subkind": subkind,
                    "trust": "high" if subkind in {"test", "code", "docs"} else "medium",
                    "metadata": {"auto_package_dir": str(package_dir)},
                }
            )
        migration = {
            "migration_summary": {
                "scope": "manifest",
                "field": "manifest_schema_version",
                "raw_version": PHASE22B_CURRENT_SCHEMA_VERSION,
                "normalized_version": PHASE22B_CURRENT_SCHEMA_VERSION,
                "mode": "native",
            },
            "compatibility_summary": {
                "scope": "manifest",
                "raw_version": PHASE22B_CURRENT_SCHEMA_VERSION,
                "normalized_version": PHASE22B_CURRENT_SCHEMA_VERSION,
                "compatible": True,
            },
        }
    if errors and not manifest:
        return {"valid": False, "manifest": manifest, "fixture": {}, "errors": errors, "warnings": warnings, "migration_summary": migration}
    manifest_path = manifest_path or Path(str(manifest.get("_manifest_path", "")) or "manifest.json")
    for field in ["version", "project", "cycle_id", "queries", "sources"]:
        if field not in manifest:
            errors.append({"scope": "manifest", "field": field, "error": "missing_required_field"})
    sources = manifest.get("sources", [])
    if "sources" in manifest and not isinstance(sources, list):
        errors.append({"scope": "manifest", "field": "sources", "error": "sources_must_be_list"})
        sources = []
    project = str(manifest.get("project", ""))
    domain = str(manifest.get("domain", "systems") or "systems")
    package_hint = package_dir or Path(str(manifest.get("package_path", "")) or "")
    if not package_hint.is_absolute():
        package_hint = (manifest_path.parent / package_hint).resolve()
    memories: list[dict[str, object]] = []
    section_rows: list[dict[str, object]] = []
    for index, row in enumerate(sources if isinstance(sources, list) else [], start=1):
        if not isinstance(row, dict):
            errors.append({"scope": "source", "index": index, "field": "source", "error": "source_must_be_object"})
            continue
        for field in ["path", "source_kind", "source_subkind", "trust"]:
            if not str(row.get(field, "")).strip():
                errors.append({"scope": "source", "index": index, "field": field, "error": "missing_required_field"})
        path_ref = str(row.get("path", "")).replace("\\", "/")
        file_path = (package_hint / path_ref).resolve()
        if path_ref and (not file_path.exists() or not file_path.is_file()):
            errors.append({"scope": "source", "index": index, "field": "path", "file": str(file_path), "error": "source_file_not_found"})
            continue
        try:
            content = str(row.get("content", "")) or file_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append({"scope": "source", "index": index, "field": "path", "file": str(file_path), "error": f"could_not_read_source: {exc}"})
            continue
        if not content.strip():
            warnings.append({"scope": "source", "index": index, "field": "path", "file": str(file_path), "warning": "empty_source_skipped"})
            continue
        sections = _phase22b_sectionize_content(content, path_ref, str(row.get("source_subkind", "docs")), section_aware=section_aware)
        for section in sections:
            metadata = row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}
            memory = {
                "content": str(section.get("content", "")).strip(),
                "source_ref": _phase22b_source_ref(project, row, path_ref, str(section.get("title", "")), int(section.get("section_index", 1) or 1)),
                "source_kind": str(row.get("source_kind", "file")),
                "source_subkind": str(row.get("source_subkind", "docs")),
                "trust": str(row.get("trust", "medium")),
                "metadata": {
                    **metadata,
                    "manifest_path": str(manifest_path),
                    "package_path": str(package_hint),
                    "path_ref": path_ref,
                    "section_title": str(section.get("title", "")),
                    "section_index": int(section.get("section_index", 1) or 1),
                    "snippet_preview": str(section.get("snippet_preview", "")),
                    "derived_from_manifest": True,
                    "section_aware": bool(section_aware),
                },
            }
            for key in ["gravity_score", "confidence", "readme_role", "tags"]:
                if key in row:
                    memory[key] = row[key]
            memories.append(memory)
            section_rows.append(
                {
                    "path_ref": path_ref,
                    "section_title": str(section.get("title", "")),
                    "section_index": int(section.get("section_index", 1) or 1),
                    "snippet_preview": str(section.get("snippet_preview", "")),
                    "source_subkind": str(row.get("source_subkind", "docs")),
                }
            )
    fixture = {
        "fixture_schema_version": str(manifest.get("fixture_schema_version", PHASE22B_CURRENT_SCHEMA_VERSION) or PHASE22B_CURRENT_SCHEMA_VERSION),
        "compatibility_version": str(manifest.get("compatibility_version", "22b-manifest") or "22b-manifest"),
        "migration_notes": str(manifest.get("migration_notes", "")),
        "version": str(manifest.get("version", "")),
        "project": project,
        "cycle_id": str(manifest.get("cycle_id", "")),
        "domain": domain,
        "queries": [str(query) for query in manifest.get("queries", []) if str(query)],
        "memories": memories,
    }
    fixture, fixture_validation = _phase22b_validate_seed_fixture_from_payload(fixture)
    errors.extend(error for error in fixture_validation.get("errors", []) if isinstance(error, dict))
    warnings.extend(warning for warning in fixture_validation.get("warnings", []) if isinstance(warning, dict))
    return {
        "valid": not errors,
        "manifest": manifest,
        "fixture": fixture,
        "errors": errors,
        "warnings": warnings,
        "migration_summary": migration.get("migration_summary", fixture_validation.get("migration_summary", {})),
        "compatibility_summary": migration.get("compatibility_summary", fixture_validation.get("compatibility_summary", {})),
        "normalized_summary": {
            "project": project,
            "domain": domain,
            "cycle_id": fixture.get("cycle_id", ""),
            "source_count": len(sources) if isinstance(sources, list) else 0,
            "memory_count": len(memories),
            "package_path": str(package_hint),
            "section_aware": bool(section_aware),
            "section_count": len(section_rows),
        },
        "preview_memories": [
            {
                "index": idx,
                "source_ref": row.get("source_ref", ""),
                "source_subkind": row.get("source_subkind", ""),
                "trust": row.get("trust", ""),
                "content_preview": str(row.get("content", ""))[:120],
                "metadata": row.get("metadata", {}),
            }
            for idx, row in enumerate(memories, start=1)
        ],
        "section_rows": section_rows,
    }


def _phase22b_seed_fixture_payload(
    self,
    memory_store,
    fixture: dict[str, object],
    fixture_label: str,
    validation: dict[str, object],
    project: str | None = None,
    cycle_id: str | None = None,
    dry_run: bool = True,
    manifest_build: dict[str, object] | None = None,
) -> dict[str, object]:
    if not validation.get("valid"):
        return {
            "phase": "phase22b",
            "fixture": fixture_label,
            "valid": False,
            "dry_run": dry_run,
            "planned": 0,
            "applied": 0,
            "memory_ids": [],
            "memories": [],
            "validation": validation,
            "manifest_build": manifest_build or {},
            "errors": validation.get("errors", []),
            "warnings": validation.get("warnings", []),
        }
    memories = fixture.get("memories", []) if isinstance(fixture.get("memories", []), list) else []
    selected_project = project or str(fixture.get("project", "curated-router"))
    selected_cycle = cycle_id or str(fixture.get("cycle_id", "cycle_phase22b_custom"))
    domain = str(fixture.get("domain", "systems"))
    fixture_version = str(fixture.get("version", "custom"))
    planned: list[dict[str, object]] = []
    applied_ids: list[str] = []
    for index, row in enumerate(memories, start=1):
        if not isinstance(row, dict):
            continue
        metadata = row.get("metadata", {}) if isinstance(row.get("metadata", {}), dict) else {}
        source_kind = str(row.get("source_kind", "doc"))
        source_subkind = str(row.get("source_subkind", source_kind))
        trust = str(row.get("trust", "medium"))
        readme_role = str(row.get("readme_role", metadata.get("readme_role", ""))).strip()
        extra_tags = [str(tag) for tag in row.get("tags", []) if str(tag)] if isinstance(row.get("tags", []), list) else []
        planned_row = {
            "index": index,
            "content": str(row.get("content", ""))[:220],
            "source_ref": str(row.get("source_ref", "")),
            "source_kind": source_kind,
            "source_subkind": source_subkind,
            "trust": trust,
            "project": selected_project,
            "cycle_id": selected_cycle,
            "domain": domain,
            "readme_role": readme_role,
            "metadata": metadata,
        }
        planned.append(planned_row)
        if dry_run:
            continue
        memory = memory_store.store(
            str(row.get("content", "")),
            memory_type="study_claim",
            source_ref=str(row.get("source_ref", "")),
            gravity_score=float(row.get("gravity_score", 0.78) or 0.78),
            confidence=float(row.get("confidence", 0.84) or 0.84),
        )
        tags = [
            "study:approved",
            "study:seeded_fixture",
            "study:fixture_custom",
            f"study:fixture_schema:{validation.get('fixture_schema_version', PHASE22B_CURRENT_SCHEMA_VERSION)}",
            f"study:seeded_fixture:{fixture_version}",
            f"study:project:{selected_project}",
            f"study:cycle:{selected_cycle}",
            f"study:domain:{domain}",
            "study:cycle_state:closed",
            "study:governance_maturity:closed",
            f"study:source_kind:{source_kind}",
            f"study:source_subkind:{source_subkind}",
            f"study:trust:{trust}",
            "study:source_conflict",
            f"study:claim:seeded_{index}",
        ]
        if manifest_build:
            tags.append("study:manifest_seeded")
        if metadata.get("derived_from_manifest"):
            tags.append("study:derived_from_manifest")
        if metadata.get("section_title"):
            tags.append(f"study:section_title:{_phase22b_slug(str(metadata.get('section_title', '')))}")
        if metadata.get("section_index") is not None:
            tags.append(f"study:section_index:{metadata.get('section_index')}")
        if readme_role:
            tags.append(f"study:readme_role:{readme_role}")
        tags.extend(extra_tags)
        for tag in tags:
            if tag not in memory.semantic_tags:
                memory.semantic_tags.append(tag)
        memory_store.update(memory)
        applied_ids.append(memory.memory_id)
    result = {
        "phase": "phase22b",
        "fixture": fixture_label,
        "valid": True,
        "validation": validation,
        "manifest_build": manifest_build or {},
        "project": selected_project,
        "cycle_id": selected_cycle,
        "domain": domain,
        "dry_run": dry_run,
        "planned": len(planned),
        "applied": len(applied_ids),
        "memory_ids": applied_ids,
        "memories": planned,
    }
    if not dry_run:
        row = {
            "event_type": "study_fixture_seeded",
            "timestamp": time.time(),
            **{key: value for key, value in result.items() if key != "memories"},
            "memories": planned,
        }
        _phase20b_seeded_fixtures_path(self).parent.mkdir(parents=True, exist_ok=True)
        with _phase20b_seeded_fixtures_path(self).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return result


def _phase22b_seed_study_fixture(
    self,
    memory_store,
    fixture_path: Path | None = None,
    project: str | None = None,
    cycle_id: str | None = None,
    dry_run: bool = True,
    manifest_path: Path | None = None,
    package_dir: Path | None = None,
    section_aware: bool = False,
) -> dict[str, object]:
    if manifest_path or package_dir:
        build = _phase22b_build_fixture_from_manifest(manifest_path=manifest_path, package_dir=package_dir, section_aware=section_aware)
        fixture = build.get("fixture", {}) if isinstance(build.get("fixture", {}), dict) else {}
        _, validation = _phase22b_validate_seed_fixture_from_payload(fixture) if fixture else ({}, {"valid": False, "errors": build.get("errors", []), "warnings": build.get("warnings", []), "schema": _phase22b_schema_contract()["fixture"]})
        if build.get("errors"):
            validation = dict(validation)
            validation["valid"] = False
            validation["errors"] = build.get("errors", [])
            validation["warnings"] = build.get("warnings", [])
            validation["migration_summary"] = build.get("migration_summary", {})
            validation["compatibility_summary"] = build.get("compatibility_summary", {})
        return _phase22b_seed_fixture_payload(
            self,
            memory_store,
            fixture,
            str(manifest_path or package_dir or "manifest"),
            validation,
            project=project,
            cycle_id=cycle_id,
            dry_run=dry_run,
            manifest_build=build,
        )
    path = fixture_path or _phase20b_default_study_fixture()
    fixture, validation = _phase22b_validate_seed_fixture(path)
    return _phase22b_seed_fixture_payload(
        self,
        memory_store,
        fixture,
        str(path),
        validation,
        project=project,
        cycle_id=cycle_id,
        dry_run=dry_run,
    )


def _phase22b_failure_codes(payload: dict[str, object]) -> list[str]:
    codes: list[str] = []
    seed = payload.get("seed", {}) if isinstance(payload.get("seed", {}), dict) else {}
    validation = seed.get("validation", {}) if isinstance(seed.get("validation", {}), dict) else {}
    errors = list(validation.get("errors", [])) if isinstance(validation.get("errors", []), list) else []
    error_names = {str(row.get("error", "")) for row in errors if isinstance(row, dict)}
    fields = {str(row.get("field", "")) for row in errors if isinstance(row, dict)}
    if not seed.get("valid", True):
        if "fixture_schema_version" in fields or "future_semantic_version_not_supported_yet" in error_names or "unsupported_semantic_version" in error_names:
            codes.append("schema_invalid")
        if (
            "manifest_schema_version" in fields
            or "manifest" in fields
            or "invalid_simple_yaml_manifest" in error_names
            or "invalid_json_manifest" in error_names
            or any(str(name).startswith("invalid_simple_yaml_manifest") for name in error_names)
            or any(str(name).startswith("invalid_json_manifest") for name in error_names)
        ):
            codes.append("manifest_invalid")
        if "future_semantic_version_not_supported_yet" in error_names:
            codes.append("migration_required")
        codes.append("seed_failed")
    query_results = payload.get("query_results", []) if isinstance(payload.get("query_results", []), list) else []
    if query_results:
        if not any(int(row.get("memories", 0)) > 0 for row in query_results if isinstance(row, dict)):
            codes.append("no_memories")
        if not any(int(row.get("snippets", 0)) > 0 for row in query_results if isinstance(row, dict)):
            codes.append("no_snippets")
        if not any(int(row.get("disagreement_claims", 0)) > 0 for row in query_results if isinstance(row, dict)):
            codes.append("no_disagreement")
        if int((payload.get("audit_summary", {}) if isinstance(payload.get("audit_summary", {}), dict) else {}).get("competition_rows", 0)) <= 0:
            codes.append("competition_missing")
    comparison = payload.get("baseline_comparison", {}) if isinstance(payload.get("baseline_comparison", {}), dict) else {}
    deltas = comparison.get("deltas", {}) if isinstance(comparison.get("deltas", {}), dict) else {}
    if comparison.get("found") and any(int(deltas.get(key, 0) or 0) < 0 for key in ["competition_rows", "disagreement_claims", "snippets"]):
        codes.append("baseline_regression")
    return sorted(dict.fromkeys(codes))


def _phase22b_ci_summary(payload: dict[str, object]) -> dict[str, object]:
    failure_codes = _phase22b_failure_codes(payload)
    comparison = payload.get("baseline_comparison", {}) if isinstance(payload.get("baseline_comparison", {}), dict) else {}
    if comparison.get("found"):
        baseline_status = "changed" if any(int(value or 0) != 0 for value in (comparison.get("deltas", {}) if isinstance(comparison.get("deltas", {}), dict) else {}).values()) else "unchanged"
    else:
        baseline_status = "new"
    return {
        "passed": not failure_codes,
        "failure_codes": failure_codes,
        "primary_failure_code": failure_codes[0] if failure_codes else "ok",
        "baseline_status": baseline_status,
        "counts": dict(payload.get("audit_summary", {})) if isinstance(payload.get("audit_summary", {}), dict) else {},
        "query_summary": [
            {
                "query": row.get("query", ""),
                "memories": row.get("memories", 0),
                "disagreement_claims": row.get("disagreement_claims", 0),
                "snippets": row.get("snippets", 0),
                "competition_rows": row.get("competition_audit", 0),
                "status": row.get("evidence_status", ""),
            }
            for row in payload.get("query_results", []) if isinstance(row, dict)
        ],
    }


def _phase22b_recent_markdown_refs(self, project: str, limit: int = 5) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for row in iter_jsonl(_phase21b_markdown_report_path(self)):
        if project and str(row.get("project", "")) not in {"", str(project)}:
            continue
        if not isinstance(row, dict):
            continue
        rows.append(
            {
                "report_id": row.get("report_id", ""),
                "report_type": row.get("report_type", ""),
                "project": row.get("project", ""),
                "cycle_id": row.get("cycle_id", ""),
                "path": row.get("path", ""),
            }
        )
    return rows[-limit:]


def _phase22b_baseline_markdown(project: str, current: dict[str, object], comparison: dict[str, object]) -> str:
    query_rows = current.get("query_results", []) if isinstance(current.get("query_results", []), list) else []
    lines = ["# MYTHOS Study Baseline Comparison v2", ""]
    lines.append(f"- Project: `{project}`")
    lines.append(f"- Baseline found: `{comparison.get('found', False)}`")
    lines.append(f"- Baseline written: `{comparison.get('written', False)}`")
    lines.append(f"- Baseline status: `{comparison.get('baseline_status', 'new')}`")
    if current.get("failure_codes"):
        lines.append(f"- Failure codes: `{', '.join(str(code) for code in current.get('failure_codes', [])) or 'ok'}`")
    lines.append("")
    lines.append("## Summary")
    lines.append("| Metric | Delta |")
    lines.append("| --- | ---: |")
    for key, value in (comparison.get("deltas", {}) if isinstance(comparison.get("deltas", {}), dict) else {}).items():
        lines.append(f"| {key} | {value} |")
    lines.append("")
    lines.append("## Query Summary")
    lines.append("| Query | Memories | Disagreements | Snippets | Competition | Status |")
    lines.append("| --- | ---: | ---: | ---: | ---: | --- |")
    for row in query_rows:
        if isinstance(row, dict):
            lines.append(
                f"| {str(row.get('query', '')).replace('|', '/')} | {row.get('memories', 0)} | "
                f"{row.get('disagreement_claims', 0)} | {row.get('snippets', 0)} | {row.get('competition_audit', 0)} | {row.get('evidence_status', '')} |"
            )
    lines.append("")
    lines.append("## Key Disagreement IDs")
    for row in query_rows:
        if isinstance(row, dict):
            ids = row.get("disagreement_claim_ids", []) if isinstance(row.get("disagreement_claim_ids", []), list) else []
            lines.append(f"- `{row.get('query', '')}` -> {', '.join(str(item) for item in ids[:6]) or 'none'}")
    lines.append("")
    lines.append("## Per-Query Notes")
    for row in query_rows:
        if not isinstance(row, dict):
            continue
        lines.append(f"### {row.get('query', '')}")
        lines.append(
            f"- memories=`{row.get('memories', 0)}` disagreements=`{row.get('disagreement_claims', 0)}` "
            f"snippets=`{row.get('snippets', 0)}` competition=`{row.get('competition_audit', 0)}` "
            f"status=`{row.get('evidence_status', '')}`"
        )
        ids = row.get("disagreement_claim_ids", []) if isinstance(row.get("disagreement_claim_ids", []), list) else []
        lines.append(f"- disagreement_ids: {', '.join(str(item) for item in ids[:6]) or 'none'}")
    lines.append("")
    lines.append("## Key Snippets")
    for row in current.get("snippet_sample", []) if isinstance(current.get("snippet_sample", []), list) else []:
        if isinstance(row, dict):
            lines.append(
                f"- `{row.get('source_kind', '')}` `{row.get('memory_id', '')}` "
                f"[{row.get('source_ref', '')}] {row.get('snippet', '')}"
            )
    lines.append("")
    lines.append("## Competition Audit")
    lines.append("| Winner | Loser | Delta | Signal |")
    lines.append("| --- | --- | ---: | --- |")
    for row in current.get("competition_audit_sample", []) if isinstance(current.get("competition_audit_sample", []), list) else []:
        if isinstance(row, dict):
            lines.append(
                f"| {row.get('winner_memory_id', '')} | {row.get('loser_memory_id', '')} | "
                f"{row.get('score_delta', '')} | {row.get('winning_signal', '')} |"
            )
    lines.append("")
    lines.append("## Report References")
    report_export = current.get("markdown_report_export", {}) if isinstance(current.get("markdown_report_export", {}), dict) else {}
    if report_export.get("path"):
        lines.append(f"- Validation report: `{report_export.get('path', '')}`")
    if comparison.get("markdown_path"):
        lines.append(f"- Baseline Markdown: `{comparison.get('markdown_path', '')}`")
    report_refs = current.get("report_references", []) if isinstance(current.get("report_references", []), list) else []
    for row in report_refs:
        if isinstance(row, dict):
            lines.append(
                f"- {row.get('report_type', 'report')}: `{row.get('path', '')}` "
                f"(cycle `{row.get('cycle_id', '') or 'n/a'}`)"
            )
    return "\n".join(lines).rstrip() + "\n"


def _phase22b_compare_baseline(self, project: str, current: dict[str, object], write: bool = False) -> dict[str, object]:
    comparison = _phase21b_compare_baseline(self, project, current, write=write)
    comparison["baseline_status"] = (
        "changed"
        if comparison.get("found") and any(int(value or 0) != 0 for value in (comparison.get("deltas", {}) if isinstance(comparison.get("deltas", {}), dict) else {}).values())
        else ("unchanged" if comparison.get("found") else "new")
    )
    current_for_markdown = dict(current)
    current_for_markdown["report_references"] = _phase22b_recent_markdown_refs(self, project)
    markdown = _phase22b_baseline_markdown(project, current_for_markdown, comparison)
    md_path = _phase21b_baseline_path(self, project).with_suffix(".md")
    comparison["markdown"] = markdown
    comparison["markdown_path"] = str(md_path)
    if write:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(markdown, encoding="utf-8")
        comparison["markdown_written"] = True
    else:
        comparison["markdown_written"] = False
    return comparison


def _phase22b_section_memory_rows(self, project: str | None = None, limit: int = 20) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for row in iter_jsonl(_phase20b_seeded_fixtures_path(self)):
        if project and str(row.get("project", "")) != str(project):
            continue
        for memory in row.get("memories", []) if isinstance(row.get("memories", []), list) else []:
            if not isinstance(memory, dict):
                continue
            metadata = memory.get("metadata", {}) if isinstance(memory.get("metadata", {}), dict) else {}
            if not metadata.get("section_title"):
                continue
            rows.append(
                {
                    "fixture": row.get("fixture", ""),
                    "project": row.get("project", ""),
                    "cycle_id": row.get("cycle_id", ""),
                    "source_ref": memory.get("source_ref", ""),
                    "source_subkind": memory.get("source_subkind", ""),
                    "section_title": metadata.get("section_title", ""),
                    "section_index": metadata.get("section_index", 0),
                    "path_ref": metadata.get("path_ref", ""),
                    "snippet_preview": metadata.get("snippet_preview", ""),
                    "derived_from_manifest": metadata.get("derived_from_manifest", False),
                }
            )
    return rows[-limit:]


_ORIGINAL_PHASE22B_INSPECT = StudyEngine.inspect


def _phase22b_inspect(
    self,
    *args,
    include_schema_migrations=False,
    include_section_memories=False,
    include_smoke_summary=False,
    include_baseline_markdown_v2=False,
    include_fixture_compatibility=False,
    include_migration_warnings=False,
    **kwargs,
):
    payload = _ORIGINAL_PHASE22B_INSPECT(self, *args, **kwargs)
    limit = int(kwargs.get("limit", 20) or 20)
    project = kwargs.get("project")
    if kwargs.get("include_fixture_schema"):
        payload["fixture_schema"] = _phase22b_schema_contract()
    if include_schema_migrations:
        payload["schema_migration_summary"] = _phase22b_schema_contract()["migrations"]
    if include_section_memories:
        payload["section_derived_memories"] = _phase22b_section_memory_rows(self, project=project, limit=limit)
    if include_smoke_summary:
        runs = []
        for row in iter_jsonl(_phase21a_seeded_validation_runs_path(self)):
            if project and str(row.get("project", "")) != str(project):
                continue
            if str(row.get("command", "")) == "smoke-study-fixture" and row.get("ci_summary"):
                runs.append(row.get("ci_summary", {}))
        payload["smoke_ci_summary"] = runs[-1] if runs else {}
    if include_baseline_markdown_v2:
        md_path = _phase21b_baseline_path(self, str(project or "default")).with_suffix(".md")
        payload["baseline_markdown_v2_reference"] = {"path": str(md_path), "found": md_path.exists()}
        if md_path.exists():
            payload["baseline_markdown_v2_preview"] = md_path.read_text(encoding="utf-8")[:1800]
    if include_fixture_compatibility or include_migration_warnings:
        rows = []
        warnings: list[dict[str, object]] = []
        for row in iter_jsonl(_phase20b_seeded_fixtures_path(self)):
            if project and str(row.get("project", "")) != str(project):
                continue
            rows.append(row)
            validation = row.get("validation", {}) if isinstance(row.get("validation", {}), dict) else {}
            for warning in validation.get("warnings", []) if isinstance(validation.get("warnings", []), list) else []:
                if isinstance(warning, dict):
                    warnings.append(warning)
        latest = rows[-1] if rows else {}
        if include_fixture_compatibility:
            validation = latest.get("validation", {}) if isinstance(latest.get("validation", {}), dict) else {}
            payload["fixture_manifest_compatibility_summary"] = {
                "fixture_schema_version": validation.get("fixture_schema_version", ""),
                "compatibility_version": validation.get("compatibility_version", ""),
                "migration_summary": validation.get("migration_summary", {}),
                "compatibility_summary": validation.get("compatibility_summary", {}),
                "manifest_compatibility_summary": (latest.get("manifest_build", {}) if isinstance(latest.get("manifest_build", {}), dict) else {}).get("compatibility_summary", {}),
            }
        if include_migration_warnings:
            payload["migration_warnings"] = warnings[-limit:]
    payload["phase22b"] = {
        "schema_migrations": bool(include_schema_migrations),
        "section_memories": bool(include_section_memories),
        "smoke_summary": bool(include_smoke_summary),
        "baseline_markdown_v2": bool(include_baseline_markdown_v2),
        "fixture_compatibility": bool(include_fixture_compatibility),
        "migration_warnings": bool(include_migration_warnings),
    }
    return payload


StudyEngine.seed_study_fixture = _phase22b_seed_study_fixture
StudyEngine.inspect = _phase22b_inspect
StudyEngine.compare_study_validation_baseline = _phase22b_compare_baseline
StudyEngine.build_study_fixture_from_manifest = staticmethod(_phase22b_build_fixture_from_manifest)
StudyEngine.fixture_schema_contract = staticmethod(_phase22b_schema_contract)
StudyEngine.failure_taxonomy = staticmethod(lambda: dict(PHASE22B_FAILURE_TAXONOMY))
StudyEngine.summarize_validation_failures = staticmethod(_phase22b_failure_codes)
StudyEngine.summarize_smoke_ci = staticmethod(_phase22b_ci_summary)
