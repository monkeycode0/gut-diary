"""接口与存储测试：创建、列表、详情、删除、上传校验、数据清理。"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.db import list_records
from app.main import create_app
from tests.conftest import create_record, image_bytes, record_form


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["mode"] == "mock"


def test_home_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "今天，肠道还好吗" in response.text
    assert "不构成医疗诊断" in response.text
    assert "开始记录" in response.text


def test_create_list_detail_and_delete(client, settings):
    response = create_record(client, note="昨晚吃了火锅")
    assert response.status_code == 200
    assert "Bristol 4" in response.text
    assert "昨晚吃了火锅" in response.text

    rows = list_records(settings.db_path)
    assert len(rows) == 1
    row = rows[0]
    image_path = settings.upload_dir / row["image_filename"]
    assert image_path.is_file()

    history = client.get("/history")
    assert history.status_code == 200
    assert "Bristol 4 型" in history.text

    detail = client.get(f"/records/{row['id']}")
    assert detail.status_code == 200
    assert "这次记录以" in detail.text

    deleted = client.post(f"/records/{row['id']}/delete", follow_redirects=False)
    assert deleted.status_code == 303
    assert list_records(settings.db_path) == []
    assert not image_path.exists()
    assert client.get(f"/records/{row['id']}").status_code == 404


def test_create_without_photo(client, settings):
    response = create_record(client, with_photo=False)
    assert response.status_code == 200
    rows = list_records(settings.db_path)
    assert len(rows) == 1
    assert rows[0]["image_filename"] is None


def test_photo_is_resized_and_exif_stripped(client, settings):
    image = Image.new("RGB", (3000, 2000), (190, 160, 140))
    exif = Image.Exif()
    exif[271] = "TestCamera"
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)

    response = client.post(
        "/records",
        data=record_form(),
        files={"photo": ("big.jpg", buffer.getvalue(), "image/jpeg")},
    )
    assert response.status_code == 200

    row = list_records(settings.db_path)[0]
    stored = settings.upload_dir / row["image_filename"]
    with Image.open(stored) as saved:
        assert max(saved.size) <= 1280
        assert dict(saved.getexif()) == {}
        assert saved.format == "JPEG"


@pytest.mark.parametrize(
    ("filename", "content", "mime"),
    [
        ("note.txt", b"hello", "text/plain"),
        ("fake.jpg", b"not an image", "image/jpeg"),
        ("fake.png", b"\x89PNG\r\n\x1a\nnotreally", "image/png"),
    ],
)
def test_reject_invalid_uploads(client, settings, filename, content, mime):
    response = client.post(
        "/records",
        data=record_form(),
        files={"photo": (filename, content, mime)},
    )
    assert response.status_code == 400
    assert list_records(settings.db_path) == []
    assert list(settings.upload_dir.iterdir()) == []


def test_reject_oversized_upload(client, settings):
    oversized = b"0" * (10 * 1024 * 1024 + 1)
    response = client.post(
        "/records",
        data=record_form(),
        files={"photo": ("huge.jpg", oversized, "image/jpeg")},
    )
    assert response.status_code == 413
    assert list_records(settings.db_path) == []


def test_invalid_form_returns_400(client, settings):
    response = client.post(
        "/records",
        data=record_form(bristol_type=""),
        files={"photo": ("sample.jpg", image_bytes(), "image/jpeg")},
    )
    assert response.status_code == 400
    assert "没选完" in response.text
    assert list_records(settings.db_path) == []


def test_markdown_export(client, settings):
    create_record(client, note="想观察几天")
    row = list_records(settings.db_path)[0]

    response = client.get(f"/records/{row['id']}/export.md")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert "attachment" in response.headers["content-disposition"]
    assert "肠道小记" in response.text
    assert "Bristol" in response.text
    assert "不构成医疗诊断" in response.text


def test_note_is_escaped(client, settings):
    create_record(client, note="<script>alert(1)</script>")
    row = list_records(settings.db_path)[0]
    response = client.get(f"/records/{row['id']}")
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;" in response.text


def test_delete_all_data_clears_records_and_images(client, settings):
    create_record(client, note="第一条")
    create_record(client, note="第二条", color="red")
    assert len(list_records(settings.db_path)) == 2
    assert len(list(settings.upload_dir.iterdir())) == 2

    response = client.post("/data/delete-all", follow_redirects=False)
    assert response.status_code == 303
    assert list_records(settings.db_path) == []
    assert list(settings.upload_dir.iterdir()) == []

    about = client.get("/about?deleted=1")
    assert "所有记录和照片都已删除" in about.text


def test_upload_path_rejects_unknown_and_traversal(client):
    assert client.get("/uploads/not-a-real-file.jpg").status_code == 404
    assert client.get("/uploads/..%2Fapp.db").status_code == 404


def test_about_page_has_privacy_and_disclaimer(client):
    response = client.get("/about")
    assert response.status_code == 200
    assert "数据只在这台设备" in response.text
    assert "删除全部数据" in response.text
    assert "不构成医疗诊断" in response.text


def test_optional_password_gate(tmp_path: Path):
    settings = Settings(
        data_dir=tmp_path / "protected",
        analysis_mode="mock",
        app_password="open-sesame",
    )
    app = create_app(settings)
    with TestClient(app) as protected:
        redirect = protected.get("/", follow_redirects=False)
        assert redirect.status_code == 303
        assert redirect.headers["location"] == "/unlock"
        assert protected.get("/health").status_code == 200

        wrong = protected.post("/unlock", data={"password": "nope"})
        assert wrong.status_code == 401

        unlocked = protected.post("/unlock", data={"password": "open-sesame"}, follow_redirects=False)
        assert unlocked.status_code == 303
        assert protected.get("/").status_code == 200
