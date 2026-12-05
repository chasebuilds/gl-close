from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EM_DASH = chr(0x2014)
TEXT = {".py", ".md", ".toml", ".csv", ".txt", ".yml", ".yaml", ".html", ".json", ".cfg", ".ini", ""}
SKIP_DIRS = {"venv", ".venv", "__pycache__", "build", "dist", "node_modules"}


def text_files():
    for p in ROOT.rglob("*"):
        rel = p.relative_to(ROOT).parts
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in rel):
            continue
        if any(part.startswith(".") and part != ".github" for part in rel[:-1]):
            continue
        if p.is_file() and (p.suffix.lower() in TEXT or p.name in {".gitattributes", "LICENSE"}):
            yield p


def test_no_em_dash_anywhere():
    files = list(text_files())
    assert len(files) > 20
    bad = [str(p.relative_to(ROOT)) for p in files if EM_DASH in p.read_text(encoding="utf-8", errors="replace")]
    assert bad == []


def test_ci_workflow_present_with_read_permissions():
    wf = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "permissions:\n  contents: read" in wf and "windows-latest" in wf and '"3.11"' in wf
