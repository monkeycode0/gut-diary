"""测试公共夹具与辅助函数。"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


def image_bytes(size: tuple[int, int] = (800, 600), color: tuple[int, int, int] = (205, 170, 145)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def record_form(**overrides) -> dict:
    data = {
        "bristol_type": "4",
        "color": "brown",
        "frequency": "once_per_day",
        "duration": "1_2_days",
        "symptoms": [],
        "note": "",
    }
    data.update(overrides)
    return data


def create_record(client: TestClient, with_photo: bool = True, **overrides):
    files = None
    if with_photo:
        files = {"photo": ("sample.jpg", image_bytes(), "image/jpeg")}
    return client.post("/records", data=record_form(**overrides), files=files)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        analysis_mode="mock",
        openai_api_key="",
        app_password="",
        max_upload_bytes=10 * 1024 * 1024,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client
