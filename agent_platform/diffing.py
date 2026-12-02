from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from .repository import Repository


def json_value(content: str | None) -> Any:
    """Decode an artifact snapshot without making diff consumers know storage details."""

    if content is None:
        return None
    try:
        return json.loads(content)
    except (TypeError, json.JSONDecodeError):
        return content


def structured_diff(left: Any, right: Any, path: str = "$.") -> dict[str, list[dict[str, Any]]]:
    """Return a deterministic, JSON-serializable field diff.

    The platform deliberately keeps this small and dependency-free. Objects are
    compared by field, arrays by index, and scalar changes retain both values so
    a reviewer can explain the change from the receipt alone.
    """

    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []

    def walk(before: Any, after: Any, current_path: str) -> None:
        if isinstance(before, dict) and isinstance(after, dict):
            keys = sorted(set(before) | set(after))
            for key in keys:
                child_path = f"{current_path}{key}"
                if key not in before:
                    added.append({"path": child_path, "value": after[key]})
                elif key not in after:
                    removed.append({"path": child_path, "value": before[key]})
                else:
                    walk(before[key], after[key], f"{child_path}.")
            return
        if isinstance(before, list) and isinstance(after, list):
            common = min(len(before), len(after))
            for index in range(common):
                walk(before[index], after[index], f"{current_path}[{index}].")
            for index in range(common, len(after)):
                added.append({"path": f"{current_path}[{index}]", "value": after[index]})
            for index in range(common, len(before)):
                removed.append({"path": f"{current_path}[{index}]", "value": before[index]})
            return
        if before != after:
            changed.append({"path": current_path.rstrip("."), "from": before, "to": after})

    walk(left, right, path)
    return {"added": added, "removed": removed, "changed": changed}


def artifact_snapshot(repository: Repository, artifact_id: str | None) -> dict[str, Any] | None:
    if not artifact_id:
        return None
    artifact = repository.get_artifact(artifact_id)
    if artifact is None:
        return None
    serialized = repository.serialize_model(artifact)
    serialized["parsed_content"] = json_value(artifact.content)
    return serialized


def _attempt_payload(repository: Repository, attempt: Any) -> dict[str, Any]:
    payload = repository.serialize_model(attempt)
    payload["attempt_id"] = attempt.id
    payload["output_artifact"] = artifact_snapshot(repository, attempt.output_artifact_id)
    return payload


def _attempt_scene_match(attempt: Any, scene_id: str) -> bool:
    snapshot = attempt.input_snapshot or {}
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, default=str)
    return scene_id in encoded


def select_attempt_pair(
    repository: Repository,
    run_id: str,
    *,
    left_attempt_id: str | None = None,
    right_attempt_id: str | None = None,
    step_name: str | None = None,
    scene_id: str | None = None,
) -> tuple[Any, Any]:
    attempts = repository.get_attempts(run_id)
    by_id = {attempt.id: attempt for attempt in attempts}
    if left_attempt_id or right_attempt_id:
        if not left_attempt_id or not right_attempt_id:
            raise ValueError("left_attempt_id and right_attempt_id must be provided together")
        left = by_id.get(left_attempt_id)
        right = by_id.get(right_attempt_id)
        if left is None or right is None:
            raise KeyError("attempt does not belong to run")
        return left, right

    candidates = attempts
    if step_name:
        steps = {step.step_name: step for step in repository.get_steps(run_id)}
        step = steps.get(step_name)
        if step is None:
            raise KeyError(f"step not found: {step_name}")
        candidates = [attempt for attempt in candidates if attempt.step_id == step.step_id]
    if scene_id:
        candidates = [attempt for attempt in candidates if _attempt_scene_match(attempt, scene_id)]
    if len(candidates) < 2:
        raise ValueError("at least two attempts are required to build a diff")
    return candidates[-2], candidates[-1]


def build_attempt_diff(
    repository: Repository,
    run_id: str,
    *,
    left_attempt_id: str | None = None,
    right_attempt_id: str | None = None,
    step_name: str | None = None,
    scene_id: str | None = None,
) -> dict[str, Any]:
    left, right = select_attempt_pair(
        repository,
        run_id,
        left_attempt_id=left_attempt_id,
        right_attempt_id=right_attempt_id,
        step_name=step_name,
        scene_id=scene_id,
    )
    left_payload = _attempt_payload(repository, left)
    right_payload = _attempt_payload(repository, right)
    left_input = left.input_snapshot or {}
    right_input = right.input_snapshot or {}
    left_output = (left_payload.get("output_artifact") or {}).get("parsed_content")
    right_output = (right_payload.get("output_artifact") or {}).get("parsed_content")
    return {
        "run_id": run_id,
        "left": left_payload,
        "right": right_payload,
        "input_diff": structured_diff(left_input, right_input),
        "output_diff": structured_diff(left_output, right_output),
        "changed": left_input != right_input or left_output != right_output,
    }


def build_review_diff(
    repository: Repository, run_id: str, *, scene_id: str | None = None
) -> dict[str, Any]:
    reviews = repository.get_reviews(run_id)
    if scene_id:
        reviews = [review for review in reviews if review.scene_id == scene_id]
    artifacts = {artifact.id: artifact for artifact in repository.get_artifacts(run_id)}
    attempts = {attempt.id: attempt for attempt in repository.get_attempts(run_id)}
    grouped: dict[str, list[Any]] = defaultdict(list)
    for review in reviews:
        grouped[review.scene_id or "__run__"].append(review)

    scenes: list[dict[str, Any]] = []
    for current_scene_id, scene_reviews in sorted(grouped.items()):
        history: list[dict[str, Any]] = []
        previous_artifact: Any = None
        for review in scene_reviews:
            review_artifact = artifacts.get(review.artifact_id)
            comparison_artifact = review_artifact
            if (
                review_artifact is not None
                and review_artifact.artifact_type == "wait_for_human_review"
                and review_artifact.parent_artifact_ids
            ):
                comparison_artifact = artifacts.get(review_artifact.parent_artifact_ids[-1])
            review_artifact_payload = artifact_snapshot(
                repository, review_artifact.id if review_artifact else None
            )
            artifact_payload = artifact_snapshot(
                repository, comparison_artifact.id if comparison_artifact else None
            )
            attempt = None
            if comparison_artifact is not None:
                attempt_id = (comparison_artifact.metadata_json or {}).get("attempt_id")
                attempt = attempts.get(attempt_id)
            attempt_payload = _attempt_payload(repository, attempt) if attempt else None
            current_content = artifact_payload.get("parsed_content") if artifact_payload else None
            history.append(
                {
                    "review": repository.serialize_model(review),
                    "artifact": review_artifact_payload,
                    "comparison_artifact": artifact_payload,
                    "attempt": attempt_payload,
                    "artifact_diff": structured_diff(previous_artifact, current_content),
                }
            )
            previous_artifact = current_content
        scenes.append(
            {
                "scene_id": None if current_scene_id == "__run__" else current_scene_id,
                "history": history,
                "current": history[-1] if history else None,
            }
        )
    return {"run_id": run_id, "scene_id": scene_id, "scenes": scenes, "items": scenes}
