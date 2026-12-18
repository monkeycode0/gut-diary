"""分析引擎测试：mock、real 回退、模型安全兜底。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.analysis import AnalysisEngine
from app.config import Settings
from app.models import DISCLAIMER, RecordInput


def make_record(**overrides) -> RecordInput:
    data = {
        "bristol_type": 4,
        "color": "brown",
        "frequency": "once_per_day",
        "duration": "1_2_days",
        "symptoms": [],
        "note": "",
    }
    data.update(overrides)
    return RecordInput(**data)


def make_engine(tmp_path: Path, mode: str = "mock", key: str = "") -> AnalysisEngine:
    return AnalysisEngine(
        Settings(
            data_dir=tmp_path,
            analysis_mode=mode,
            openai_api_key=key,
            openai_model="test-model",
        )
    )


def safe_draft(**overrides) -> dict:
    data = {
        "summary": "这次记录看起来比较平稳，继续观察就好。",
        "observations": ["形态偏成形，颜色为棕褐色。"],
        "possible_factors": ["近期饮食或作息变化可能相关。"],
        "advice": ["多喝温水，保持规律作息。"],
        "when_to_seek_care": ["症状持续或加重时及时就医。"],
    }
    data.update(overrides)
    return data


def test_mock_analysis_structure_and_safety(tmp_path):
    record = make_record(color="black", bristol_type=7, symptoms=["abdominal_pain"])
    result, mode = make_engine(tmp_path).analyze(record, "最近有点累")

    assert mode == "mock"
    assert result.bristol.type == 7
    assert result.bristol.label
    assert result.color == "黑色"
    assert result.summary
    assert result.observations
    assert result.possible_factors
    assert result.advice
    assert result.when_to_seek_care
    assert result.disclaimer == DISCLAIMER
    assert [flag.title for flag in result.red_flags][0] == "黑色或柏油样便"

    payload = json.dumps(result.model_dump(), ensure_ascii=False)
    for phrase in ("你得了", "诊断为", "确诊", "患有"):
        assert phrase not in payload


def test_real_mode_without_key_falls_back_to_mock(tmp_path):
    result, mode = make_engine(tmp_path, mode="real", key="").analyze(make_record(color="red"), "")
    assert mode == "mock"
    assert any(flag.title == "大便带血或呈红色" for flag in result.red_flags)


def test_real_mode_exception_falls_back_and_keeps_rules(tmp_path, monkeypatch):
    def boom(self, record, note, image_path):
        raise RuntimeError("network down")

    monkeypatch.setattr(AnalysisEngine, "_request_model", boom)
    result, mode = make_engine(tmp_path, mode="real", key="test-key").analyze(
        make_record(color="black"), ""
    )

    assert mode == "mock_fallback"
    assert any(flag.title == "黑色或柏油样便" for flag in result.red_flags)
    assert result.disclaimer == DISCLAIMER


def test_real_mode_diagnostic_wording_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(
        AnalysisEngine,
        "_request_model",
        lambda self, record, note, image_path: safe_draft(summary="你得了肠炎，需要吃药。"),
    )
    result, mode = make_engine(tmp_path, mode="real", key="test-key").analyze(make_record(), "")

    assert mode == "mock_fallback"
    assert "你得了" not in result.summary
    assert "肠炎" not in result.summary


def test_real_mode_valid_output_keeps_rules_authoritative(tmp_path, monkeypatch):
    monkeypatch.setattr(
        AnalysisEngine,
        "_request_model",
        lambda self, record, note, image_path: safe_draft(),
    )
    result, mode = make_engine(tmp_path, mode="real", key="test-key").analyze(
        make_record(color="black"), ""
    )

    assert mode == "real"
    assert result.summary == "这次记录看起来比较平稳，继续观察就好。"
    assert [flag.title for flag in result.red_flags] == ["黑色或柏油样便"]
    assert result.disclaimer == DISCLAIMER


def test_real_mode_invalid_json_shape_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(
        AnalysisEngine,
        "_request_model",
        lambda self, record, note, image_path: {"summary": "", "observations": []},
    )
    result, mode = make_engine(tmp_path, mode="real", key="test-key").analyze(make_record(), "")

    assert mode == "mock_fallback"
    assert result.summary
