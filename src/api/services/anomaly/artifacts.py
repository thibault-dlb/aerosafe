"""Reads the files of a trained model: its description in JSON and its numbers in `.npz`.

The numbers are plain arrays (no pickle), and their SHA-256 is written in the description, so a
file that was changed or truncated is refused.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class ArtifactError(Exception):
    """The files of a model are unreadable or do not belong together."""


@dataclass(frozen=True)
class Artifact:
    description: dict
    arrays: dict[str, np.ndarray]

    @property
    def checksum(self) -> str:
        return self.description["sha256"]


class ArtifactStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def exists(self, name: str) -> bool:
        return all(path.is_file() for path in self._paths(name))

    def read(self, name: str) -> Artifact:
        description_path, arrays_path = self._paths(name)
        try:
            description = json.loads(description_path.read_text(encoding="utf-8"))
            content = arrays_path.read_bytes()
            if hashlib.sha256(content).hexdigest() != description["sha256"]:
                raise ArtifactError(f"{arrays_path.name} does not match its description")
            with np.load(arrays_path, allow_pickle=False) as stored:
                arrays = {key: stored[key] for key in stored.files}
        except (OSError, ValueError, KeyError) as error:
            raise ArtifactError(f"cannot read the model '{name}': {error}") from error
        return Artifact(description, arrays)

    def write(self, name: str, description: dict, arrays: dict[str, np.ndarray]) -> Artifact:
        description_path, arrays_path = self._paths(name)
        self.directory.mkdir(parents=True, exist_ok=True)
        with arrays_path.open("wb") as stream:
            np.savez_compressed(stream, **arrays)
        described = description | {"sha256": hashlib.sha256(arrays_path.read_bytes()).hexdigest()}
        text = json.dumps(described, indent=2, ensure_ascii=False) + "\n"
        description_path.write_text(text, encoding="utf-8", newline="\n")
        return Artifact(described, arrays)

    def _paths(self, name: str) -> tuple[Path, Path]:
        return self.directory / f"{name}.json", self.directory / f"{name}.npz"
