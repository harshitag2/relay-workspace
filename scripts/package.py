"""Create a source-only submission archive, excluding local data and secrets."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT.parent / "Relay-Submission-v4.zip"
ALLOWED = {"relay", "static", "tests", "scripts", "docs", "README.md", "requirements.txt", "package.json", "pytest.ini", "run.py", "run_voice.py", "run_hosted.py", "render.yaml", ".gitignore", ".env.example"}
EXCLUDED = {"__pycache__", ".pytest_cache", ".venv", "node_modules", ".env", "data"}

if __name__ == "__main__":
    count = 0
    with ZipFile(OUTPUT, "w", compression=ZIP_DEFLATED) as archive:
        for item in sorted(ROOT.rglob("*")):
            relative = item.relative_to(ROOT)
            if relative.parts[0] not in ALLOWED or any(part in EXCLUDED for part in relative.parts) or item.name == "failure.png" or not item.is_file():
                continue
            archive.write(item, Path("relay") / relative)
            count += 1
    print(f"Created {OUTPUT} ({count} files, {OUTPUT.stat().st_size:,} bytes)")
