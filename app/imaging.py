"""上传图片校验与再编码：限大小、限格式、压到 1280px、剥离 EXIF。"""

from __future__ import annotations

import io
import re
import uuid
from pathlib import Path

from fastapi import UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED_MIME = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_SIDE = 1280
MAX_PIXELS = 40_000_000
CHUNK_SIZE = 256 * 1024
SAFE_NAME = re.compile(r"^[0-9a-f]{32}\.jpg$")


class UploadError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


async def process_upload(upload: UploadFile, upload_dir: Path, max_bytes: int) -> str:
    filename = (upload.filename or "").strip()
    suffix = Path(filename).suffix.lower()
    content_type = (upload.content_type or "").lower()

    if not filename or suffix not in ALLOWED_EXT:
        raise UploadError("请选择 JPG、PNG 或 WebP 格式的图片。")
    if content_type not in ALLOWED_MIME:
        raise UploadError("这个文件看起来不是图片，请换一张试试。")

    raw = bytearray()
    while True:
        chunk = await upload.read(CHUNK_SIZE)
        if not chunk:
            break
        raw.extend(chunk)
        if len(raw) > max_bytes:
            raise UploadError(
                f"图片超过 {max_bytes // (1024 * 1024)}MB，请换一张小一点的。",
                status_code=413,
            )
    if not raw:
        raise UploadError("图片是空的，请重新选择。")

    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise UploadError("只支持 JPG、PNG 或 WebP 图片。")
            width, height = probe.size
            if width * height > MAX_PIXELS:
                raise UploadError("图片尺寸太大，请换一张。")
            probe.verify()

        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source)
            image = image.convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)

        upload_dir.mkdir(parents=True, exist_ok=True)
        target_name = f"{uuid.uuid4().hex}.jpg"
        target_path = upload_dir / target_name
        image.save(target_path, format="JPEG", quality=85, optimize=True)
    except UploadError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise UploadError("图片无法读取，可能是文件损坏，请换一张。") from exc

    return target_name


def delete_image(upload_dir: Path, filename: str | None) -> None:
    if not filename or not SAFE_NAME.fullmatch(filename):
        return
    path = upload_dir / filename
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def clear_uploads(upload_dir: Path) -> None:
    if not upload_dir.is_dir():
        return
    for path in upload_dir.iterdir():
        if path.is_file() and SAFE_NAME.fullmatch(path.name):
            try:
                path.unlink()
            except OSError:
                pass


def safe_upload_name(filename: str) -> bool:
    return bool(SAFE_NAME.fullmatch(filename))
