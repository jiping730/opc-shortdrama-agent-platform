from __future__ import annotations

from typing import Any, List, Optional

try:
    from typing import Literal
except ImportError:  # Python 3.7 compatibility
    from typing_extensions import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .domain import content_hash, stable_id


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_id: str
    script_id: str
    script_version_id: Optional[str] = None
    scene_id: Optional[str] = None
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    source_text: str = Field(min_length=1)
    content_hash: str
    schema_version: str = "evidence.v1"

    @field_validator("source_end")
    @classmethod
    def end_after_start(cls, value: int, info: Any) -> int:
        start = info.data.get("source_start")
        if start is not None and value < start:
            raise ValueError("source_end must be >= source_start")
        return value


class ScriptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    script_id: str = Field(default="script-1", min_length=1)
    script_version_id: Optional[str] = None
    parser_version: str = "inline.v1"
    title: str = Field(default="Untitled", min_length=1)
    text: str = Field(min_length=1)

    @property
    def input_hash(self) -> str:
        return content_hash({"script_id": self.script_id, "title": self.title, "text": self.text})


class ParserConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parser_name: str = "deterministic"
    parser_version: Optional[str] = None


class PreviewScene(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene_id: str = Field(min_length=1)
    scene_no: int = Field(ge=1)
    title: str = ""
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    source_text: str = ""
    evidence_ids: List[str] = Field(default_factory=list)
    schema_version: str = "preview-scene.v1"


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    message: str
    scene_id: Optional[str] = None
    field: Optional[str] = None


class ValidationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    valid: bool
    errors: List[ValidationIssue] = Field(default_factory=list)
    warnings: List[ValidationIssue] = Field(default_factory=list)
    scene_count: int = Field(ge=0)


class ImportPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preview_id: str
    project_id: str
    script_id: str
    title: str
    content: str
    content_hash: str
    parser_version: str
    scenes: List[PreviewScene]
    validation: ValidationReport
    status: str
    confirmed_script_version_id: Optional[str] = None


ImportPreviewResponse = ImportPreview


class ScriptVersionCompare(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_version_id: str
    second_version_id: str
    first_version_no: int
    second_version_no: int
    content_changed: bool
    added_scene_ids: List[str] = Field(default_factory=list)
    removed_scene_ids: List[str] = Field(default_factory=list)
    changed_scene_ids: List[str] = Field(default_factory=list)


class SceneBoundaryPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    title: Optional[str] = None


class ScriptPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: str = Field(min_length=1)
    workspace_id: str = "default-workspace"
    project_name: Optional[str] = None
    script_id: str = Field(default="script-1", min_length=1)
    title: str = Field(default="Untitled", min_length=1)
    text: str = Field(min_length=1)
    parser: ParserConfig = Field(default_factory=ParserConfig)


class BootstrapRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3)
    display_name: str = Field(min_length=1)
    workspace_id: str = Field(min_length=1)
    workspace_name: str = Field(min_length=1)


class TokenIssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    expires_in_hours: int | None = Field(default=None, gt=0)


class WorkspaceMemberRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1)
    role: Literal["admin", "operator", "reviewer", "developer", "auditor"]


class WorkflowPublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(min_length=1, max_length=50)
    step_names: List[str] = Field(min_length=1)
    description: str = ""


class SecretWriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    value: str = Field(min_length=1, max_length=10000)


class RollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = None
    reason: str = ""


class Scene(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene_id: str
    script_version_id: Optional[str] = None
    scene_no: int = Field(ge=1)
    title: str
    source_start: int = Field(ge=0)
    source_end: int = Field(ge=0)
    source_text: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    schema_version: str = "scene.v1"


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact_id: str
    script_version_id: Optional[str] = None
    scene_id: Optional[str] = None
    kind: Literal["character", "location", "prop", "action", "dialogue"]
    value: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    schema_version: str = "fact.v1"


class Shot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scene_id: str
    script_version_id: Optional[str] = None
    shot_id: str
    shot_type: str = Field(min_length=1)
    duration_hint: str = Field(min_length=1)
    location: str = Field(min_length=1)
    characters: List[str]
    action: str = Field(min_length=1)
    camera: str = Field(min_length=1)
    dialogue_or_voiceover: str
    visual_intent: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)
    schema_version: str = "shot.v1"


class ShotListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shot_id: str
    scene_id: str
    order: int = Field(ge=1)
    duration_hint: str = Field(min_length=1)
    location: str = Field(min_length=1)
    characters: List[str]
    action: str = Field(min_length=1)
    evidence_ids: List[str] = Field(min_length=1)


class ShotList(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shotlist_id: str
    script_id: str
    revision: int = Field(ge=1)
    items: List[ShotListItem] = Field(min_length=1)


class Storyboard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    storyboard_id: str
    script_id: str
    script_version_id: Optional[str] = None
    revision: int = Field(ge=1)
    shots: List[Shot] = Field(min_length=1)
    schema_version: str = "storyboard.v1"


class RunCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", protected_namespaces=())
    project_id: str = Field(min_length=1)
    workflow: str = "script-to-storyboard"
    workflow_version: str = "1.0.0"
    script_version_id: str = Field(min_length=1)
    model_mode: Literal["success", "invalid_output", "timeout", "model_error", "unknown"] = (
        "success"
    )
    idempotency_key: Optional[str] = None


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_name: Optional[str] = None
    scene_ids: List[str] = Field(default_factory=list)


class ExternalCallReconcileRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["succeeded", "failed", "abandoned"]
    provider_request_id: Optional[str] = None
    session_id: Optional[str] = None
    nonce: str = Field(min_length=1)
    generation: int = Field(ge=1)
    result: Any = None
    error_code: Optional[str] = None
    actor: str = Field(default="operator", min_length=1)


class ReviewDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: str = Field(min_length=1)
    comment: str = ""


class BatchReviewDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_id: str = Field(min_length=1)
    decision: Literal["approve", "reject"]
    comment: str = ""


class BatchReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: str = Field(min_length=1)
    decisions: List[BatchReviewDecision] = Field(min_length=1)


class RunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    run_id: str
    status: str
    current_step: Optional[str]
    workflow_version: str
    input_hash: str
    error_code: Optional[str] = None


def stable_scene_id(script_id: str, scene_no: int, source_text: str) -> str:
    return stable_id("scene", script_id, scene_no, content_hash(source_text))


def validate_source_range(
    *, source: str, source_start: int, source_end: int, source_text: str
) -> None:
    """Validate that evidence is an exact, bounded slice of the script source."""

    if source_end < source_start:
        raise ValueError("source_end must be >= source_start")
    if source_end > len(source):
        raise ValueError("evidence source range exceeds script length")
    if source[source_start:source_end] != source_text:
        raise ValueError("evidence source_text must equal the script slice")
