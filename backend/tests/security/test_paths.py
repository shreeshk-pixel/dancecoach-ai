"""SEC-01: user-supplied names never become paths; ids are validated."""

import pytest

from app.core.errors import AppError
from app.services.storage_service import StorageService


def test_bad_session_ids_rejected(tmp_path):
    s = StorageService(tmp_path)
    for bad in ["../../etc", "..", "a/b", "", "00000000-0000-0000-0000-000000000000/.."]:
        with pytest.raises(AppError):
            s.tmp_dir(bad)


def test_paths_stay_inside_root(tmp_path):
    s = StorageService(tmp_path)
    sid = "7b1f6a4e-2c1d-4a53-9e0b-5f3c8d2a91e4"
    for p in (s.tmp_dir(sid), s.results_dir(sid), s.retained_dir(sid), s.reference_dir(3)):
        assert s.root in p.parents
