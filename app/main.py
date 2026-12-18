"""FastAPI 入口：页面、记录增删查、导出与健康检查。"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from app.analysis import MODE_LABELS, AnalysisEngine
from app.config import Settings, load_settings
from app.db import (
    create_record,
    delete_all_records,
    delete_record,
    get_record,
    init_db,
    list_records,
)
from app.imaging import UploadError, clear_uploads, delete_image, process_upload, safe_upload_name
from app.models import (
    BRISTOL_LABELS,
    BRISTOL_SHORT,
    COLORS,
    DISCLAIMER,
    DURATIONS,
    FREQUENCIES,
    SYMPTOMS,
    RecordInput,
)
from app.rules import highest_level

logger = logging.getLogger(__name__)

APP_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))


def format_datetime(value: str, style: str = "short") -> str:
    try:
        moment = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return value or ""
    if style == "full":
        return f"{moment.year}年{moment.month}月{moment.day}日 {moment:%H:%M}"
    return f"{moment.month}月{moment.day}日 {moment:%H:%M}"


templates.env.filters["dt"] = format_datetime
templates.env.globals.update(
    bristol_labels=BRISTOL_LABELS,
    bristol_short=BRISTOL_SHORT,
    color_labels=COLORS,
    frequency_labels=FREQUENCIES,
    duration_labels=DURATIONS,
    symptom_labels=SYMPTOMS,
)

LEVEL_LABELS = {"urgent": "尽快就医", "see_doctor": "建议就医"}


def _greeting(hour: int) -> str:
    if hour < 5:
        return "夜深了"
    if hour < 11:
        return "早上好"
    if hour < 14:
        return "中午好"
    if hour < 18:
        return "下午好"
    return "晚上好"


def _record_view(row, request: Request) -> dict:
    analysis = json.loads(row["analysis_json"])
    image_url = None
    if row["image_filename"]:
        image_url = str(request.url_for("upload_file", filename=row["image_filename"]))
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "bristol_type": row["bristol_type"],
        "bristol_label": analysis["bristol"]["label"],
        "color_key": row["color"],
        "color_label": analysis["color"],
        "frequency": row["frequency"],
        "duration": row["duration"],
        "symptoms": json.loads(row["symptoms"]),
        "note": row["note"],
        "image_url": image_url,
        "analysis": analysis,
        "flags": analysis["red_flags"],
        "flag_count": len(analysis["red_flags"]),
        "level": row["red_flag_level"],
        "mode": row["analysis_mode"],
        "mode_label": MODE_LABELS.get(row["analysis_mode"], row["analysis_mode"]),
    }


def _markdown(row) -> str:
    analysis = json.loads(row["analysis_json"])
    symptom_text = "、".join(SYMPTOMS.get(item, item) for item in json.loads(row["symptoms"])) or "无"
    lines = [
        f"# 肠道小记 · {format_datetime(row['created_at'], 'full')}",
        "",
        f"> {analysis['summary']}",
        "",
        "## 本次摘要",
        "",
        f"- Bristol 分型：{analysis['bristol']['type']} 型（{analysis['bristol']['label']}）",
        f"- 颜色：{analysis['color']}",
        f"- 频率：{FREQUENCIES.get(row['frequency'], row['frequency'])}",
        f"- 持续时间：{DURATIONS.get(row['duration'], row['duration'])}",
        f"- 伴随症状：{symptom_text}",
    ]
    if row["note"]:
        lines.append(f"- 备注：{row['note']}")
    lines.extend(["", "## 需要留意的信号", ""])
    if analysis["red_flags"]:
        for flag in analysis["red_flags"]:
            lines.append(f"- **{flag['title']}**（{LEVEL_LABELS.get(flag['level'], flag['level'])}）：{flag['detail']}")
    else:
        lines.append("- 本次没有触发红 flag 提示，继续观察即可。")

    for title, key in [
        ("照片与记录里看到的", "observations"),
        ("可能相关因素", "possible_factors"),
        ("日常建议", "advice"),
        ("何时就医", "when_to_seek_care"),
    ]:
        lines.extend(["", f"## {title}", ""])
        lines.extend(f"- {item}" for item in analysis[key])

    lines.extend(["", "---", "", analysis.get("disclaimer", DISCLAIMER), ""])
    return "\n".join(lines)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    init_db(settings.db_path)

    app = FastAPI(title="肠道小记", docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")

    def context(request: Request, **extra) -> dict:
        data = {
            "request": request,
            "disclaimer": DISCLAIMER,
            "current_path": request.url.path,
            "mode": settings.analysis_mode,
            "level_labels": LEVEL_LABELS,
        }
        data.update(extra)
        return data

    def render(request: Request, name: str, status_code: int = 200, **extra) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name=name,
            context=context(request, **extra),
            status_code=status_code,
        )

    def new_form(request: Request, values: dict | None = None, error: str | None = None, status_code: int = 200):
        return render(request, "new.html", status_code=status_code, values=values or {}, error=error)

    if settings.app_password:
        token = hashlib.sha256(settings.app_password.encode("utf-8")).hexdigest()

        @app.middleware("http")
        async def password_gate(request: Request, call_next):
            path = request.url.path
            if path in {"/health", "/unlock", "/favicon.ico"} or path.startswith("/static/"):
                return await call_next(request)
            cookie = request.cookies.get("stool_access", "")
            if hmac.compare_digest(cookie, token):
                return await call_next(request)
            return RedirectResponse("/unlock", status_code=303)

        @app.get("/unlock", response_class=HTMLResponse)
        def unlock_page(request: Request, error: str | None = None):
            return render(request, "unlock.html", error=error)

        @app.post("/unlock")
        def unlock(request: Request, password: str = Form("")):
            if not hmac.compare_digest(password, settings.app_password):
                return render(request, "unlock.html", status_code=401, error="口令不对，再试一次。")
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(
                "stool_access",
                token,
                max_age=60 * 60 * 24 * 30,
                httponly=True,
                samesite="lax",
            )
            return response

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "mode": settings.analysis_mode}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        rows = list_records(settings.db_path, limit=3)
        recent = [_record_view(row, request) for row in rows]
        return render(
            request,
            "index.html",
            recent=recent,
            greeting=_greeting(datetime.now().hour),
        )

    @app.get("/new", response_class=HTMLResponse)
    def new_record(request: Request):
        return new_form(request)

    @app.post("/records")
    async def save_record(
        request: Request,
        bristol_type: str = Form(""),
        color: str = Form(""),
        frequency: str = Form(""),
        duration: str = Form(""),
        symptoms: list[str] = Form(default=[]),
        note: str = Form(""),
        photo: list[UploadFile] = File(default=[]),
    ):
        values = {
            "bristol_type": bristol_type,
            "color": color,
            "frequency": frequency,
            "duration": duration,
            "symptoms": symptoms,
            "note": note,
        }
        cleaned_symptoms = [item for item in dict.fromkeys(symptoms) if item in SYMPTOMS]
        if "none" in cleaned_symptoms:
            cleaned_symptoms = [item for item in cleaned_symptoms if item != "none"]

        try:
            record = RecordInput(
                bristol_type=int(bristol_type),
                color=color,
                frequency=frequency,
                duration=duration,
                symptoms=cleaned_symptoms,
                note=note,
            )
        except (ValidationError, ValueError):
            return new_form(request, values, "还有题目没选完，或者填写内容超长了，请检查一下。", 400)

        upload = next((item for item in photo if item.filename), None)
        image_filename = None
        if upload is not None:
            try:
                image_filename = await process_upload(upload, settings.upload_dir, settings.max_upload_bytes)
            except UploadError as exc:
                return new_form(request, values, exc.message, exc.status_code)

        image_path = settings.upload_dir / image_filename if image_filename else None
        try:
            result, analysis_mode = AnalysisEngine(settings).analyze(record, note, image_path)
        except Exception:
            logger.exception("生成记录失败")
            if image_filename:
                delete_image(settings.upload_dir, image_filename)
            return new_form(request, values, "记录暂时没保存成功，请稍后再试。", 500)

        red_flag_level = highest_level(result.red_flags)
        record_id = create_record(
            settings.db_path,
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            bristol_type=record.bristol_type,
            color=record.color,
            frequency=record.frequency,
            duration=record.duration,
            symptoms_json=json.dumps(record.symptoms, ensure_ascii=False),
            note=record.note.strip(),
            image_filename=image_filename,
            analysis_json=result.model_dump_json(),
            analysis_mode=analysis_mode,
            red_flag_level=red_flag_level,
        )
        return RedirectResponse(f"/records/{record_id}", status_code=303)

    @app.get("/records/{record_id}", response_class=HTMLResponse)
    def record_detail(request: Request, record_id: int):
        row = get_record(settings.db_path, record_id)
        if row is None:
            raise HTTPException(status_code=404, detail="记录不存在")
        view = _record_view(row, request)
        urgent = sum(1 for flag in view["flags"] if flag["level"] == "urgent")
        return render(
            request,
            "result.html",
            record=view,
            urgent_count=urgent,
            care_count=len(view["flags"]) - urgent,
        )

    @app.post("/records/{record_id}/delete")
    def remove_record(record_id: int):
        row = delete_record(settings.db_path, record_id)
        if row is None:
            raise HTTPException(status_code=404, detail="记录不存在")
        delete_image(settings.upload_dir, row["image_filename"])
        return RedirectResponse("/history", status_code=303)

    @app.get("/records/{record_id}/export.md")
    def export_markdown(record_id: int):
        row = get_record(settings.db_path, record_id)
        if row is None:
            raise HTTPException(status_code=404, detail="记录不存在")
        markdown = _markdown(row)
        return Response(
            content=markdown,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="stool-record-{record_id}.md"'},
        )

    @app.get("/history", response_class=HTMLResponse)
    def history(request: Request):
        rows = list_records(settings.db_path)
        records = [_record_view(row, request) for row in rows]
        return render(request, "history.html", records=records)

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request, deleted: str | None = None):
        rows = list_records(settings.db_path)
        return render(request, "about.html", record_count=len(rows), deleted=deleted == "1")

    @app.post("/data/delete-all")
    def delete_all():
        filenames = delete_all_records(settings.db_path)
        for filename in filenames:
            delete_image(settings.upload_dir, filename)
        clear_uploads(settings.upload_dir)
        return RedirectResponse("/about?deleted=1", status_code=303)

    @app.get("/uploads/{filename}", name="upload_file")
    def upload_file(filename: str):
        if not safe_upload_name(filename):
            raise HTTPException(status_code=404, detail="文件不存在")
        path = settings.upload_dir / filename
        if not path.is_file():
            raise HTTPException(status_code=404, detail="文件不存在")
        return FileResponse(path, media_type="image/jpeg")

    return app


app = create_app()
