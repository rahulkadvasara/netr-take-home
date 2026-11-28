"""Resumable checkpointing for Zepto crawler runs."""

import json
import logging
from pathlib import Path
from typing import Set

logger = logging.getLogger("zepto_crawler.checkpoint")


class CheckpointManager:
    """Tracks completed (locality, keyword) crawls to enable resumability."""

    def __init__(self, filepath: Path | str = "part1/checkpoint.json"):
        self.filepath = Path(filepath)
        self.completed_pairs: Set[str] = set()
        self._load()

    def _make_key(self, locality: str, keyword: str) -> str:
        return f"{locality.strip()}:::{keyword.strip()}"

    def _load(self) -> None:
        if self.filepath.exists():
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        self.completed_pairs = set(data)
                    elif isinstance(data, dict):
                        self.completed_pairs = set(data.get("completed", []))
                logger.info(f"Loaded {len(self.completed_pairs)} completed checkpoints from {self.filepath}")
            except Exception as e:
                logger.warning(f"Failed to read checkpoint file {self.filepath}: {e}. Starting fresh.")
                self.completed_pairs = set()
        else:
            self.completed_pairs = set()

    def _save(self) -> None:
        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        temp_file = self.filepath.with_suffix(".tmp")
        try:
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump({"completed": sorted(list(self.completed_pairs))}, f, indent=2)
            temp_file.replace(self.filepath)
        except Exception as e:
            logger.error(f"Failed to persist checkpoint to {self.filepath}: {e}")

    def is_completed(self, locality: str, keyword: str) -> bool:
        """Check if a locality-keyword pair has already been crawled."""
        return self._make_key(locality, keyword) in self.completed_pairs

    def mark_completed(self, locality: str, keyword: str) -> None:
        """Mark a locality-keyword pair as finished and persist."""
        self.completed_pairs.add(self._make_key(locality, keyword))
        self._save()

    def completed_count(self) -> int:
        return len(self.completed_pairs)

    def clear(self) -> None:
        """Clear all checkpoints."""
        self.completed_pairs.clear()
        if self.filepath.exists():
            try:
                self.filepath.unlink()
            except Exception as e:
                logger.warning(f"Could not remove checkpoint file: {e}")
