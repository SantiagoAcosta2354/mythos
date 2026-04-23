from __future__ import annotations

from pathlib import Path

from mythos_core.aion.orchestrator import AIONOrchestrator
from mythos_core.atlas.cache_manager import LRUCache
from mythos_core.atlas.hardware_profile import read_hardware_profile
from mythos_core.atlas.placement_policy import choose_placement
from mythos_core.atlas.quantization_policy import choose_quantization
from mythos_core.echo.learner import EchoLearner
from mythos_core.echo.replay_buffer import ReplayBuffer
from mythos_core.glyph.storage_codec import GlyphStorage
from mythos_core.habit.executor import HabitRegistry
from mythos_core.lattice.engine import LatticeEngine
from mythos_core.lattice.microcircuits import MicrocircuitStore
from mythos_core.rift.memory_store import MemoryStore
from mythos_core.rift.retrieval import Retriever
from mythos_core.runtime.adaptation import AdaptationLog
from mythos_core.runtime.state import RuntimeState
from mythos_core.runtime.study import StudyEngine
from mythos_core.shared.config import MythosSettings, build_paths, ensure_directories


class MythosSession:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or Path(__file__).resolve().parents[2]
        self.paths = build_paths(self.root)
        ensure_directories(self.paths)
        self.settings = MythosSettings()

        self.hardware_profile = read_hardware_profile(str(self.root))
        self.placement_policy = choose_placement(self.hardware_profile)
        self.quantization_policy = choose_quantization(self.hardware_profile)

        self.state = RuntimeState(
            caches={
                "memory": LRUCache(capacity=self.placement_policy.memory_cache_items),
                "shards": LRUCache(capacity=self.placement_policy.shard_cache_items),
            }
        )

        self.aion = AIONOrchestrator()
        self.glyph_storage = GlyphStorage(self.paths.glyph_shards, self.paths.glyph_manifests)
        self.memory_store = MemoryStore(self.paths.rift_items)
        self.retriever = Retriever(self.memory_store)
        self.habit_registry = HabitRegistry(self.paths.habits)
        self.microcircuits = MicrocircuitStore(self.paths.patches_file)
        self.lattice = LatticeEngine(self.microcircuits)
        self.replay = ReplayBuffer(self.paths.replay)
        self.echo_learner = EchoLearner(self.memory_store, self.microcircuits)
        self.adaptation_log = AdaptationLog(
            self.paths.adaptation_file,
            ledger_path=self.paths.adaptation_ledger_file,
            summary_path=self.paths.adaptation_summary_file,
            consolidation_ledger_path=self.paths.consolidation_ledger_file,
            memory_store=self.memory_store,
        )
        self.study_engine = StudyEngine(self.root)
