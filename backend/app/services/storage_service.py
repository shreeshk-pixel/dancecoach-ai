"""Filesystem layout, streamed uploads with a size guard, and guaranteed safe deletion.

Paths are derived from ids only; user-supplied filenames never reach the filesystem.
"""

from __future__ import annotations

import json
import logging
import shutil
import uuid
from pathlib import Path

from fastapi import UploadFile

from ..core.errors import AppError

log = logging.getLogger(__name__)
CHUNK = 1024 * 1024


class StorageService:
    """Owns ``data/`` sub-folders: tmp_uploads, retained, results, references."""

    def __init__(self, data_dir: Path) -> None:
        self.root = Path(data_dir).resolve()
        for sub in ("tmp_uploads", "retained", "results", "references", "db"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def _safe(self, *parts: str) -> Path:
        p = self.root.joinpath(*parts).resolve()
        if self.root not in p.parents and p != self.root:
            raise AppError("BAD_REQUEST", {"reason": "path_escape"})
        return p

    @staticmethod
    def check_session_id(session_id: str) -> str:
        """Only canonical UUID4 strings are accepted as path components."""
        try:
            return str(uuid.UUID(session_id, version=4))
        except (ValueError, AttributeError, TypeError) as exc:
            raise AppError("NOT_FOUND") from exc

    def tmp_dir(self, sid: str) -> Path:
        return self._safe("tmp_uploads", self.check_session_id(sid))

    def retained_dir(self, sid: str) -> Path:
        return self._safe("retained", self.check_session_id(sid))

    def results_dir(self, sid: str) -> Path:
        return self._safe("results", self.check_session_id(sid))

    def reference_dir(self, routine_id: int) -> Path:
        return self._safe("references", str(int(routine_id)))

    def reference_pose(self, routine_id: int) -> Path:
        return self.reference_dir(routine_id) / "pose.json"

    def find_upload(self, sid: str) -> Path | None:
        d = self.tmp_dir(sid)
        files = sorted(d.glob("learner.*")) if d.exists() else []
        return files[0] if files else None

    def find_music(self, sid: str) -> Path | None:
        d = self.tmp_dir(sid)
        files = sorted(d.glob("music.*")) if d.exists() else []
        return files[0] if files else None

    async def save_music(self, sid: str, upload: UploadFile, ext: str, max_bytes: int) -> tuple[Path, int]:
        """Stream optional music to ``tmp_uploads/<sid>/music<ext>`` (deleted with the upload folder)."""
        d = self.tmp_dir(sid)
        d.mkdir(parents=True, exist_ok=True)
        dst, size = d / f"music{ext}", 0
        try:
            with open(dst, "wb") as f:
                while chunk := await upload.read(CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        raise AppError("FILE_TOO_LARGE", {"max_mb": max_bytes // (1024 * 1024), "field": "music"})
                    f.write(chunk)
        except BaseException:
            self.delete_tmp(sid)
            raise
        return dst, size

    def write_weights(self, sid: str, weights: dict[str, float]) -> None:
        (self.tmp_dir(sid) / "weights.json").write_text(json.dumps(weights), encoding="utf-8")

    def read_weights(self, sid: str) -> dict[str, float] | None:
        p = self.tmp_dir(sid) / "weights.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    def find_retained(self, sid: str) -> Path | None:
        d = self.retained_dir(sid)
        files = sorted(d.glob("learner.*")) if d.exists() else []
        return files[0] if files else None

    async def save_upload(self, sid: str, upload: UploadFile, ext: str, max_bytes: int) -> tuple[Path, int]:
        """Stream the upload to ``tmp_uploads/<sid>/learner<ext>``; stop and delete past ``max_bytes``."""
        d = self.tmp_dir(sid)
        d.mkdir(parents=True, exist_ok=True)
        dst = d / f"learner{ext}"
        size = 0
        try:
            with open(dst, "wb") as f:
                while chunk := await upload.read(CHUNK):
                    size += len(chunk)
                    if size > max_bytes:
                        raise AppError("FILE_TOO_LARGE", {"max_mb": max_bytes // (1024 * 1024)})
                    f.write(chunk)
        except BaseException:
            self.delete_tmp(sid)
            raise
        return dst, size

    def delete_tmp(self, sid: str) -> bool:
        """Delete the temporary upload folder. Returns True if nothing remains."""
        d = self.tmp_dir(sid)
        shutil.rmtree(d, ignore_errors=True)
        ok = not d.exists()
        log.info("upload_deleted", extra={"session_id": sid, "ok": ok})
        return ok

    def retain(self, sid: str) -> Path | None:
        """Move the upload to ``retained/<sid>/`` (opt-in only)."""
        src = self.find_upload(sid)
        if not src:
            return None
        dst_dir = self.retained_dir(sid)
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / src.name
        shutil.move(str(src), dst)
        self.delete_tmp(sid)
        return dst

    def delete_session_files(self, sid: str) -> None:
        for d in (self.tmp_dir(sid), self.retained_dir(sid), self.results_dir(sid)):
            shutil.rmtree(d, ignore_errors=True)

    def orphan_tmp_ids(self) -> list[str]:
        return [p.name for p in (self.root / "tmp_uploads").iterdir() if p.is_dir()]
