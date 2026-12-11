"""Build the reference library.

Modes (run from backend/):
  python scripts/build_reference_library.py --demo
      Seed the 3 synthetic demo routines (no video, no dataset licence issues).
  python scripts/build_reference_library.py --folder ../reference_library_src
      Ingest every video listed in <folder>/metadata.csv with columns:
      file,slug,title,style,bpm,difficulty,source,attribution
      (source in self_recorded|licensed|aist_plus_plus|finedance|other; attribution required for
      aist_plus_plus / finedance). Pose is extracted locally with MediaPipe and stored as
      data/references/<id>/pose.json; source videos are NOT copied.

Licence caveat: AIST++ / FineDance terms restrict use (research / non-commercial, attribution).
Check the dataset licence before ingesting; do not commit dataset files to GitHub.
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import get_settings  # noqa: E402
from app.db.base import init_schema, make_engine, make_session_factory  # noqa: E402
from app.services.seed_service import add_routine_from_pose, ensure_demo_user, seed_demo_routines  # noqa: E402
from app.services.storage_service import StorageService  # noqa: E402
from dancecoach.pose_extractor import PoseExtractor  # noqa: E402


def ingest_folder(folder: Path, db, storage: StorageService, model: Path) -> int:
    """Extract pose for each row of metadata.csv and register it as a ready routine."""
    n = 0
    with open(folder / "metadata.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    with PoseExtractor(model) as ex:
        for row in rows:
            src = (folder / row["file"]).resolve()
            if folder.resolve() not in src.parents:
                print("skip (outside folder):", row["file"])
                continue
            seq = ex.extract(src)
            if seq.detected_ratio < 0.5:
                print(f"skip {row['slug']}: person detected in only {seq.detected_ratio:.0%} of frames")
                continue
            r = add_routine_from_pose(db, storage, seq, slug=row["slug"], title=row["title"], style=row["style"],
                                      bpm=float(row["bpm"]) if row.get("bpm") else None,
                                      difficulty=row["difficulty"], source=row.get("source") or "self_recorded",
                                      attribution=row.get("attribution") or None, has_video=False)
            print(f"ready: id={r.id} slug={r.slug} frames={seq.frame_count} detected={seq.detected_ratio:.0%}")
            n += 1
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--folder", type=Path)
    a = ap.parse_args()
    s = get_settings()
    engine = make_engine(s.db_url)
    init_schema(engine)
    storage = StorageService(s.data_dir)
    with make_session_factory(engine)() as db:
        ensure_demo_user(db)
        if a.demo or not a.folder:
            for r in seed_demo_routines(db, storage):
                print(f"ready: id={r.id} slug={r.slug} duration={r.duration_s}s")
        if a.folder:
            print("ingested", ingest_folder(a.folder, db, storage, s.pose_model_path))


if __name__ == "__main__":
    main()
