"""POST /api/projects/{project_id}/apps/android?name=…&description=…   body: the APK file (application/octet-stream)

The file is streamed to disk with a size cap, checked to really be an Android app (a zip holding AndroidManifest.xml
and compiled code), and kept once per content (sha256). Raw body instead of multipart: no extra dependency, and the
browser can show upload progress.
"""
import hashlib
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request, status
from psycopg import errors

from app.apps import repo
from app.apps.schemas import App
from app.core.config import get_settings
from app.core.db import transaction
from app.projects.router import get_or_404 as project_or_404

router = APIRouter(prefix="/api/projects/{project_id}/apps", tags=["apps"])

MAX_BYTES = 500 * 1024 * 1024


def check_apk(path: Path) -> None:
    if not zipfile.is_zipfile(path):
        raise HTTPException(422, "this file is not an APK (not a zip archive)")
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
    if "AndroidManifest.xml" not in names or not any(n.startswith("classes") and n.endswith(".dex") for n in names):
        raise HTTPException(422, "this file is not an Android app (no AndroidManifest.xml or code inside)")


@router.post("/android", response_model=App, status_code=status.HTTP_201_CREATED)
async def upload_android(project_id: int, request: Request, name: str = Query(min_length=1, max_length=120),
                         description: str = Query("", max_length=2000)) -> dict:
    project_or_404(project_id)
    root = get_settings().runs_dir / "apks"
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f"upload-{id(request)}.part"
    digest, size = hashlib.sha256(), 0
    try:
        with tmp.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise HTTPException(413, "the APK is larger than 500 MB")
                digest.update(chunk)
                f.write(chunk)
        if size == 0:
            raise HTTPException(422, "no file was sent")
        check_apk(tmp)
        sha = digest.hexdigest()
        final = root / f"{sha}.apk"
        tmp.replace(final)  # same content uploaded twice is kept once
    finally:
        tmp.unlink(missing_ok=True)
    with transaction() as con:
        try:
            with con.transaction():
                app = con.execute("INSERT INTO apps (project_id, kind, name, description) VALUES (%s, 'android', %s, %s) RETURNING *",
                                  (project_id, name.strip(), description.strip())).fetchone()
                con.execute("""INSERT INTO environments (app_id, name, base_url, apk_path, apk_sha256, apk_size)
                               VALUES (%s, 'build', %s, %s, %s, %s)""",
                            (app["id"], f"app://{sha[:12]}", final.relative_to(get_settings().runs_dir).as_posix(), sha, size))
        except errors.UniqueViolation:
            raise HTTPException(status.HTTP_409_CONFLICT, f"an app named '{name}' already exists in this project") from None
        return repo.get(con, project_id, app["id"])
