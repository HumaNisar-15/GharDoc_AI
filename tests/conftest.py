"""Keep test accounts, photos and databases outside the delivered source folder."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setenv('GHARDOC_DB_PATH', str(tmp_path / 'test.db'))
    monkeypatch.setenv('GHARDOC_UPLOAD_DIR', str(tmp_path / 'uploads'))
