"""Thread-safe lazy Engine Registry managing HardenedRenewalEngine instances."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pipeline_runner
from renewal_solver_hardened import HardenedRenewalEngine, TABLES, load_jsonl

from backend.app.config import ALLOWED_DATASETS, DATASET_SIZE_LABELS


class DatasetSelectionError(ValueError):
    """Raised when a requested dataset name is not in the strict allowlist."""


class QuestionNotFoundError(KeyError):
    """Raised when a question ID does not exist in the selected dataset."""


class AuthorizationDeniedError(PermissionError):
    """Raised when a question viewer lacks room authorization at question time."""


@dataclass
class ManagedDataset:
    name: str
    size_label: str
    data_dir: Path
    engine: HardenedRenewalEngine
    questions: list[dict[str, Any]]
    questions_by_id: dict[str, dict[str, Any]]
    record_counts: dict[str, int]
    lock: threading.RLock = field(default_factory=threading.RLock)
    prev_seq: int | None = None
    prev_emitted: datetime | None = None
    event_count: int = 0
    version: int = 0
    summary_cache: dict[tuple[str, str | None, str | None], dict[str, Any]] = field(
        default_factory=dict
    )
    summary_cache_version: int = -1
    question_eval_cache: list[tuple[int, dict[str, Any], bool, dict[str, Any]]] | None = None
    question_eval_cache_version: int = -1


def _count_jsonl_rows(folder: Path, name: str) -> int:
    path = folder / f"{name}.jsonl"
    if not path.is_file():
        return 0
    with path.open("r", encoding="utf-8") as fh:
        return sum(1 for line in fh if line.strip())


class EngineRegistry:
    """Lazy, thread-safe registry of cached HardenedRenewalEngine instances."""

    def __init__(
        self,
        dataset_paths: dict[str, Path] | None = None,
        dataset_sizes: dict[str, str] | None = None,
    ) -> None:
        self._dataset_paths: dict[str, Path] = dict(
            dataset_paths if dataset_paths is not None else ALLOWED_DATASETS
        )
        self._dataset_sizes: dict[str, str] = dict(
            dataset_sizes if dataset_sizes is not None else DATASET_SIZE_LABELS
        )
        self._registry_lock = threading.RLock()
        self._datasets: dict[str, ManagedDataset] = {}
        self._catalog_counts: dict[str, dict[str, int]] = {}

    def available_datasets(self) -> list[str]:
        return list(self._dataset_paths.keys())

    def loaded_datasets(self) -> list[str]:
        with self._registry_lock:
            return list(self._datasets.keys())

    def validate_dataset_name(self, dataset: str) -> str:
        if not isinstance(dataset, str) or dataset not in self._dataset_paths:
            allowed = ", ".join(self._dataset_paths.keys())
            raise DatasetSelectionError(
                f"Invalid dataset {dataset!r}. Allowed datasets: {allowed}"
            )
        return dataset

    def get_dataset(self, dataset: str) -> ManagedDataset:
        name = self.validate_dataset_name(dataset)
        with self._registry_lock:
            existing = self._datasets.get(name)
            if existing is not None:
                return existing

            data_dir = self._dataset_paths[name]
            if not data_dir.is_dir():
                raise FileNotFoundError(f"Configured dataset directory missing for {name!r}")

            preloaded_tables: dict[str, list[dict[str, Any]]] = {}
            record_counts: dict[str, int] = {}
            for table_name in TABLES:
                rows = load_jsonl(data_dir, table_name)
                preloaded_tables[table_name] = rows
                record_counts[table_name] = len(rows)

            questions = load_jsonl(data_dir, "questions")
            record_counts["questions"] = len(questions)
            pipeline_runner.validate_question_batch(questions)

            engine = pipeline_runner._init_engine_from_preloaded(data_dir, preloaded_tables)
            preloaded_tables.clear()

            questions_by_id = {q["id"]: q for q in questions}
            managed = ManagedDataset(
                name=name,
                size_label=self._dataset_sizes.get(name, name),
                data_dir=data_dir,
                engine=engine,
                questions=questions,
                questions_by_id=questions_by_id,
                record_counts=record_counts,
            )
            self._datasets[name] = managed
            self._catalog_counts[name] = dict(record_counts)
            return managed

    def get_catalog(self) -> list[dict[str, Any]]:
        """Return actual record and question counts for all allowlisted datasets."""
        items: list[dict[str, Any]] = []
        with self._registry_lock:
            for name, data_dir in self._dataset_paths.items():
                loaded_ds = self._datasets.get(name)
                if loaded_ds is not None:
                    with loaded_ds.lock:
                        counts = dict(loaded_ds.record_counts)
                        q_count = len(loaded_ds.questions)
                    loaded = True
                else:
                    counts = self._catalog_counts.get(name)
                    if counts is None:
                        counts = {t: _count_jsonl_rows(data_dir, t) for t in TABLES}
                        counts["questions"] = _count_jsonl_rows(data_dir, "questions")
                        self._catalog_counts[name] = dict(counts)
                    q_count = counts.get("questions", 0)
                    loaded = False

                total_table_records = sum(counts.get(t, 0) for t in TABLES)
                items.append(
                    {
                        "name": name,
                        "size_label": self._dataset_sizes.get(name, name),
                        "loaded": loaded,
                        "record_counts": dict(counts),
                        "total_table_records": total_table_records,
                        "question_count": q_count,
                    }
                )
        return items
