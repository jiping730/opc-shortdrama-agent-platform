from __future__ import annotations

from typing import Any

from ..db import ImportPreviewModel, ScriptVersionModel
from ..domain import ContractViolation, content_hash, stable_id
from ..repository import Repository
from ..schemas import (
    ImportPreviewResponse,
    ParserConfig,
    PreviewScene,
    SceneBoundaryPatch,
    ValidationReport,
    stable_scene_id,
)
from .parser import DeterministicScriptParser, ParserStrategy
from .validation import validate_preview


class ScriptProcessingService:
    """Application service for the Preview -> Confirm script lifecycle."""

    def __init__(
        self,
        repository: Repository,
        parser: ParserStrategy | None = None,
    ) -> None:
        self.repository = repository
        self.parser = parser or DeterministicScriptParser()

    def preview(
        self,
        *,
        project_id: str,
        workspace_id: str,
        project_name: str | None,
        script_id: str,
        title: str,
        text: str,
        parser_config: ParserConfig | None = None,
    ) -> ImportPreviewModel:
        self.repository.ensure_project(project_id, workspace_id, project_name)
        scenes = self.parser.parse(script_id=script_id, text=text, config=parser_config)
        validation = validate_preview(text=text, scenes=scenes)
        parser_version = self.parser.parser_version
        preview_id = stable_id(
            "import-preview", project_id, script_id, content_hash(text), parser_version
        )
        return self.repository.create_import_preview(
            id=preview_id,
            project_id=project_id,
            script_id=script_id,
            title=title,
            content=text,
            content_hash=content_hash(text),
            parser_version=parser_version,
            scenes_json=[scene.model_dump(mode="json") for scene in scenes],
            validation_json=validation.model_dump(mode="json"),
            status="draft",
            confirmed_script_version_id=None,
        )

    def get_preview(self, preview_id: str) -> ImportPreviewModel:
        preview = self.repository.get_import_preview(preview_id)
        if preview is None:
            raise KeyError(preview_id)
        return preview

    def update_scene(
        self,
        preview_id: str,
        scene_id: str,
        patch: SceneBoundaryPatch,
    ) -> ImportPreviewModel:
        preview = self.get_preview(preview_id)
        if preview.status != "draft":
            raise ContractViolation("only draft previews can be edited")
        scenes = [PreviewScene.model_validate(item) for item in preview.scenes_json]
        current = next((scene for scene in scenes if scene.scene_id == scene_id), None)
        if current is None:
            raise KeyError(scene_id)
        if patch.source_end > len(preview.content) or patch.source_start >= patch.source_end:
            raise ContractViolation("scene source range must be non-empty and inside the script")
        source_text = preview.content[patch.source_start : patch.source_end]
        # The parser's IDs are based on the original script identifier. Store it
        # explicitly in the preview response path instead of deriving it from an
        # opaque stable ID when the preview was created.
        new_scene_id = stable_scene_id(preview.script_id, current.scene_no, source_text)
        default_title = source_text.splitlines()[0][:120] if source_text.splitlines() else "Scene"
        updated = current.model_copy(
            update={
                "scene_id": new_scene_id,
                "title": patch.title if patch.title is not None else default_title,
                "source_start": patch.source_start,
                "source_end": patch.source_end,
                "source_text": source_text,
                "evidence_ids": [
                    stable_id(
                        "preview-evidence",
                        preview.script_id,
                        new_scene_id,
                        patch.source_start,
                        patch.source_end,
                        content_hash(source_text),
                    )
                ],
            }
        )
        replaced = [updated if scene.scene_id == scene_id else scene for scene in scenes]
        validation = validate_preview(text=preview.content, scenes=replaced)
        if not validation.valid:
            messages = "; ".join(issue.message for issue in validation.errors)
            raise ContractViolation(f"scene boundary patch failed validation: {messages}")
        return self.repository.update_import_preview(
            preview_id,
            scenes_json=[scene.model_dump(mode="json") for scene in replaced],
            validation_json=validation.model_dump(mode="json"),
        )

    def confirm(self, preview_id: str) -> ScriptVersionModel:
        preview = self.get_preview(preview_id)
        validation = validate_preview(
            text=preview.content,
            scenes=[PreviewScene.model_validate(item) for item in preview.scenes_json],
        )
        if not validation.valid:
            raise ContractViolation("preview validation must pass before confirmation")
        version_id = stable_id("script-version", preview.id, preview.parser_version)
        return self.repository.confirm_import_preview(
            preview_id,
            script_version_id=version_id,
        )

    def version(self, script_version_id: str) -> ScriptVersionModel:
        version = self.repository.get_script_version(script_version_id)
        if version is None:
            raise KeyError(script_version_id)
        return version

    def compare(self, first_id: str, second_id: str) -> dict[str, Any]:
        return self.repository.compare_script_versions(first_id, second_id)

    def rollback(self, script_version_id: str, *, title: str | None = None) -> ScriptVersionModel:
        target = self.version(script_version_id)
        versions = self.repository.list_script_versions(
            project_id=target.project_id, script_id=target.script_id
        )
        next_version_no = max((version.version_no for version in versions), default=0) + 1
        new_id = stable_id("script-version-rollback", target.id, next_version_no)
        return self.repository.rollback_script_version(
            target.id,
            new_script_version_id=new_id,
            title=title,
        )

    @staticmethod
    def preview_response(preview: ImportPreviewModel) -> ImportPreviewResponse:
        return ImportPreviewResponse(
            preview_id=preview.id,
            project_id=preview.project_id,
            script_id=preview.script_id,
            title=preview.title,
            content=preview.content,
            content_hash=preview.content_hash,
            parser_version=preview.parser_version,
            scenes=[PreviewScene.model_validate(item) for item in preview.scenes_json],
            validation=ValidationReport.model_validate(preview.validation_json),
            status=preview.status,
            confirmed_script_version_id=preview.confirmed_script_version_id,
        )
