from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ..schemas import PreviewScene, ValidationIssue, ValidationReport


def validate_preview(
    *,
    text: str,
    scenes: Iterable[PreviewScene | dict[str, Any]],
) -> ValidationReport:
    """Validate preview ranges without mutating persisted state."""

    errors: list[ValidationIssue] = []
    normalized: list[PreviewScene] = []
    raw_scenes = list(scenes)
    for raw in raw_scenes:
        try:
            normalized.append(PreviewScene.model_validate(raw))
        except Exception as exc:
            scene_id = raw.get("scene_id") if isinstance(raw, dict) else None
            errors.append(
                ValidationIssue(
                    code="invalid_scene",
                    message=str(exc),
                    scene_id=scene_id,
                )
            )

    if not text or not text.strip():
        errors.append(ValidationIssue(code="empty_script", message="script text cannot be empty"))
    if not normalized:
        errors.append(
            ValidationIssue(code="empty_scenes", message="at least one scene is required")
        )

    scene_ids: set[str] = set()
    scene_numbers: set[int] = set()
    previous_end = -1
    previous_scene: PreviewScene | None = None
    for scene in sorted(normalized, key=lambda item: (item.scene_no, item.source_start)):
        if scene.scene_id in scene_ids:
            errors.append(
                ValidationIssue(
                    code="duplicate_scene_id",
                    message="scene_id must be unique",
                    scene_id=scene.scene_id,
                )
            )
        scene_ids.add(scene.scene_id)
        if scene.scene_no in scene_numbers:
            errors.append(
                ValidationIssue(
                    code="duplicate_scene_no",
                    message="scene_no must be unique",
                    scene_id=scene.scene_id,
                )
            )
        scene_numbers.add(scene.scene_no)
        if (
            scene.source_start < 0
            or scene.source_end > len(text)
            or scene.source_start >= scene.source_end
        ):
            errors.append(
                ValidationIssue(
                    code="invalid_range",
                    message="scene source range must be non-empty and inside the script",
                    scene_id=scene.scene_id,
                )
            )
            continue
        if text[scene.source_start : scene.source_end] != scene.source_text:
            errors.append(
                ValidationIssue(
                    code="source_mismatch",
                    message="scene source_text must equal the script slice",
                    scene_id=scene.scene_id,
                )
            )
        if previous_scene is not None and scene.source_start < previous_end:
            errors.append(
                ValidationIssue(
                    code="overlapping_scenes",
                    message="scene source ranges must not overlap",
                    scene_id=scene.scene_id,
                )
            )
        previous_scene = scene
        previous_end = max(previous_end, scene.source_end)
        if not scene.title.strip():
            errors.append(
                ValidationIssue(
                    code="empty_title",
                    message="scene title cannot be empty",
                    scene_id=scene.scene_id,
                )
            )

    return ValidationReport(
        valid=not errors,
        errors=errors,
        warnings=[],
        scene_count=len(normalized),
    )
