"""Workflow adapter for the offline O8-L4 character-sheet flow.

The adapter owns character-sheet business semantics while ``WorkflowRuntime``
continues to own durable state, attempts, checkpoints, reviews and transitions.
It deliberately has no database or FastAPI dependency.
"""

from __future__ import annotations

from typing import Any

from ..character_sheet import (
    CharacterSheetProjection,
    CharacterSheetProjectionError,
    project_character_sheet,
    validate_character_sheet,
)
from ..domain import ErrorCode, WorkflowStepError
from .base import StepSpec, WorkflowDefinition

CHARACTER_SHEET_STEPS = (
    "prepare_source",
    "collect_character_facts",
    "build_character_sheet",
    "validate_character_sheet",
    "wait_for_character_review",
    "revise_rejected_characters",
    "adopt_character_sheet",
    "export_character_sheet",
)


class CharacterSheetAdapter:
    """Evidence-first character-sheet adapter for the shared Runtime."""

    definition = WorkflowDefinition(
        name="script-to-character-sheet",
        version="1.0.0",
        description="Evidence-backed, reviewable character sheet projection",
        steps=tuple(
            StepSpec(name, name.replace("_", " ").title(), name == "wait_for_character_review")
            for name in CHARACTER_SHEET_STEPS
        ),
    )

    def register(self) -> WorkflowDefinition:
        return self.definition

    def start(self, context: dict[str, Any]) -> dict[str, Any]:
        return dict(context)

    def resume(self, context: dict[str, Any]) -> dict[str, Any]:
        return dict(context)

    def recover(self, context: dict[str, Any]) -> dict[str, Any]:
        return dict(context)

    def validate_source(self, source: dict[str, Any]) -> None:
        try:
            project_character_sheet(source)
        except CharacterSheetProjectionError as exc:
            raise self._projection_error(exc) from exc

    @staticmethod
    def _projection_error(exc: CharacterSheetProjectionError) -> WorkflowStepError:
        try:
            code = ErrorCode(exc.code)
        except ValueError:
            code = ErrorCode.SCHEMA_VALIDATION_FAILED
        return WorkflowStepError(code, str(exc))

    def validate(self, step_name: str, value: Any) -> Any:
        try:
            if step_name == "prepare_source":
                if not isinstance(value, dict) or value.get("ready") is not True:
                    raise ValueError("prepare_source must return a ready source report")
                return value
            if step_name == "collect_character_facts":
                if not isinstance(value, list):
                    raise ValueError("collect_character_facts must return an array")
                return value
            if step_name in {"build_character_sheet", "validate_character_sheet"}:
                return CharacterSheetProjection.model_validate(value)
            if step_name == "wait_for_character_review":
                if not isinstance(value, dict) or value.get("review_required") is not True:
                    raise ValueError("wait_for_character_review must return a review report")
                return value
            if step_name == "revise_rejected_characters":
                if not isinstance(value, dict) or not isinstance(value.get("characters"), list):
                    raise ValueError("revise_rejected_characters must return character records")
                return value
            if step_name in {"adopt_character_sheet", "export_character_sheet"}:
                if not isinstance(value, dict):
                    raise ValueError(f"{step_name} must return an object")
                return value
            return value
        except CharacterSheetProjectionError as exc:
            raise self._projection_error(exc) from exc
        except (TypeError, ValueError) as exc:
            raise WorkflowStepError(ErrorCode.SCHEMA_VALIDATION_FAILED, str(exc)) from exc

    def execute_step(self, step_name: str, context: dict[str, Any]) -> Any:
        if step_name == "prepare_source":
            source = context.get("source")
            if not isinstance(source, dict) or source.get("status") != "completed":
                raise WorkflowStepError(
                    ErrorCode.CHARACTER_SHEET_SOURCE_NOT_READY,
                    "storyboard source Run is not completed",
                )
            return {
                "ready": True,
                "source_run_id": context["source_run_id"],
                "script_version_id": source["script_version_id"],
            }
        if step_name == "collect_character_facts":
            return [fact for fact in context["source"]["facts"] if fact.get("kind") == "character"]
        if step_name == "build_character_sheet":
            projection = project_character_sheet(context["source"])
            return {"source": context["source"], **projection.model_dump(mode="json")}
        if step_name == "validate_character_sheet":
            projection = validate_character_sheet(context["source"], context["character_sheet"])
            return {"source": context["source"], **projection.model_dump(mode="json")}
        if step_name == "wait_for_character_review":
            return {
                "review_required": True,
                "character_ids": [character["character_id"] for character in context["characters"]],
            }
        if step_name == "revise_rejected_characters":
            rejected = set(context.get("rejected_character_ids", []))
            if not rejected:
                return {"characters": []}
            projection = project_character_sheet(context["source"])
            return {
                "characters": [
                    character.model_dump(mode="json")
                    for character in projection.characters
                    if character.character_id in rejected
                ]
            }
        if step_name == "adopt_character_sheet":
            sheet = context.get("character_sheet")
            if not isinstance(sheet, dict) or not sheet.get("characters"):
                raise WorkflowStepError(
                    ErrorCode.INVALID_INPUT, "no validated character sheet to adopt"
                )
            return {
                "adopted": True,
                "schema_version": "character-sheet.v1",
                "character_count": len(sheet["characters"]),
            }
        if step_name == "export_character_sheet":
            sheet = context.get("character_sheet")
            if not isinstance(sheet, dict):
                raise WorkflowStepError(
                    ErrorCode.INVALID_INPUT, "no adopted character sheet to export"
                )
            return {
                "exported": True,
                "formats": ["json"],
                "schema_version": "character-sheet.v1",
                "character_count": len(sheet.get("characters", [])),
            }
        raise WorkflowStepError(ErrorCode.INVALID_INPUT, f"unknown step: {step_name}")

    def apply_step_result(
        self, step_name: str, result: Any, context: dict[str, Any], *, run_id: str
    ) -> dict[str, Any]:
        del run_id
        context = dict(context)
        if step_name == "collect_character_facts":
            context["character_facts"] = list(result)
        elif step_name in {"build_character_sheet", "validate_character_sheet"}:
            context["character_sheet"] = dict(result)
            context["characters"] = list(result["characters"])
        elif step_name == "revise_rejected_characters":
            current = dict(context.get("character_sheet") or {})
            current_characters = list(current.get("characters", []))
            replacement_by_id = {
                item["character_id"]: item for item in result.get("characters", [])
            }
            current["characters"] = [
                replacement_by_id.get(item["character_id"], item) for item in current_characters
            ]
            context["character_sheet"] = current
            context["characters"] = list(current["characters"])
        return context

    def review_step_name(self) -> str:
        return "wait_for_character_review"

    def review_trigger_step_name(self) -> str:
        return "validate_character_sheet"

    def revision_step_name(self) -> str:
        return "revise_rejected_characters"

    def review_subjects(self, context: dict[str, Any]) -> list[str]:
        return [character["character_id"] for character in context.get("characters", [])]

    def prepare_selective_retry(
        self, context: dict[str, Any], subject_ids: list[str]
    ) -> dict[str, Any]:
        known_ids = {character["character_id"] for character in context.get("characters", [])}
        if not set(subject_ids) <= known_ids:
            raise WorkflowStepError(
                ErrorCode.CHARACTER_SHEET_LINEAGE_INVALID,
                "retry character is not part of the current candidate sheet",
            )
        updated = dict(context)
        updated["rejected_character_ids"] = list(subject_ids)
        updated["revision"] = int(updated.get("revision", 1)) + 1
        updated["selective_retry_active"] = True
        return updated

    def selective_retry_order(self) -> tuple[str, ...]:
        return (
            "prepare_source",
            "collect_character_facts",
            "build_character_sheet",
            "revise_rejected_characters",
            "validate_character_sheet",
            "wait_for_character_review",
            "adopt_character_sheet",
            "export_character_sheet",
        )

    def step_input_snapshot(self, step_name: str, context: dict[str, Any]) -> dict[str, Any]:
        keys = {
            "prepare_source": ["source_run_id", "source"],
            "collect_character_facts": ["source"],
            "build_character_sheet": ["source", "character_facts"],
            "validate_character_sheet": ["source", "character_sheet", "revision"],
            "wait_for_character_review": ["character_sheet", "revision"],
            "revise_rejected_characters": [
                "source",
                "character_sheet",
                "rejected_character_ids",
                "revision",
            ],
            "adopt_character_sheet": ["character_sheet"],
            "export_character_sheet": ["character_sheet"],
        }.get(step_name)
        if keys is None:
            return dict(context)
        return {key: context.get(key) for key in keys}
