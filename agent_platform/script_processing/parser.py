from __future__ import annotations

import re
from typing import Any, Protocol

from ..domain import content_hash, stable_id
from ..schemas import ParserConfig, PreviewScene, stable_scene_id


class ParserStrategy(Protocol):
    """Contract for deterministic or domain-specific script parsers."""

    @property
    def parser_version(self) -> str: ...

    def parse(
        self,
        *,
        script_id: str,
        text: str,
        config: ParserConfig | None = None,
    ) -> list[PreviewScene]: ...


class DeterministicScriptParser:
    """Split scripts using headings and preserve exact source ranges.

    The parser intentionally has no model or retrieval dependency. A heading
    starts a scene; when no heading is present, the complete script is one
    scene. Whitespace outside a scene is not silently claimed as evidence.
    """

    parser_version = "deterministic.v1"
    _heading_pattern = re.compile(
        r"(?m)^(?:\s*(?:场景|SCENE)\s*[-#：:]?\s*(\d+)?[^\n]*|\s*(?:INT\.|EXT\.)[^\n]*)$",
        re.IGNORECASE,
    )

    def parse(
        self,
        *,
        script_id: str,
        text: str,
        config: ParserConfig | None = None,
    ) -> list[PreviewScene]:
        del config
        if not text or not text.strip():
            raise ValueError("script text cannot be empty")
        matches = list(self._heading_pattern.finditer(text))
        ranges: list[tuple[int, int]] = []
        if matches:
            for index, match in enumerate(matches):
                ranges.append(
                    (
                        match.start(),
                        matches[index + 1].start() if index + 1 < len(matches) else len(text),
                    )
                )
        else:
            ranges.append((0, len(text)))

        scenes: list[PreviewScene] = []
        for scene_no, (start, end) in enumerate(ranges, 1):
            raw = text[start:end]
            source_text = raw.strip()
            leading = len(raw) - len(raw.lstrip())
            source_start = start + leading
            source_end = source_start + len(source_text)
            scene_id = stable_scene_id(script_id, scene_no, source_text)
            evidence_id = stable_id(
                "preview-evidence",
                script_id,
                scene_id,
                source_start,
                source_end,
                content_hash(source_text),
            )
            title = source_text.splitlines()[0][:120] if source_text.splitlines() else "Scene"
            scenes.append(
                PreviewScene(
                    scene_id=scene_id,
                    scene_no=scene_no,
                    title=title,
                    source_start=source_start,
                    source_end=source_end,
                    source_text=source_text,
                    evidence_ids=[evidence_id],
                )
            )
        return scenes


def scene_to_dict(scene: PreviewScene) -> dict[str, Any]:
    return scene.model_dump(mode="json")
