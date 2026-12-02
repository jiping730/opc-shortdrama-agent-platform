import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_stage0_reference_documents_exist():
    assert (ROOT / "docs" / "reference-analysis.md").is_file()
    assert (ROOT / "docs" / "architecture-decisions.md").is_file()
    assert (ROOT / "docs" / "stage-gates.md").is_file()


def test_platform_has_no_reference_or_rag_path_dependency():
    source = "\n".join(
        path.read_text(encoding="utf-8") for path in (ROOT / "agent_platform").rglob("*.py")
    )
    # The gate deliberately scans for abstract dependency families. Concrete
    # names and machine paths belong in external review configuration, never in
    # this repository's test source.
    forbidden = ("vector-store-family", "embedding-family", "graph-retrieval-family")
    lowered = source.lower()
    assert not [token for token in forbidden if token.lower() in lowered]


def test_source_has_no_absolute_windows_path_literals_or_reference_imports():
    source_files = list((ROOT / "agent_platform").rglob("*.py"))
    source = "\n".join(path.read_text(encoding="utf-8") for path in source_files)
    assert not re.search(r"[A-Za-z]:\\[^\"']+", source)
    assert not re.search(r"(?:^|[\s\"'])from\s+\.\.?[\\/]|(?:^|[\s\"'])import\s+[A-Za-z]:", source)


def test_stage0_documents_state_the_required_boundaries():
    analysis = (ROOT / "docs" / "reference-analysis.md").read_text(encoding="utf-8").lower()
    decisions = (ROOT / "docs" / "architecture-decisions.md").read_text(encoding="utf-8").lower()
    for token in ("reviewgate", "stable", "evidence", "tool bridge"):
        assert token in analysis
    for token in ("workflow", "持久化", "rag", "模块化单体"):
        assert token in decisions
