"""红 flag 规则测试：覆盖需求列出的每一条硬规则。"""

from __future__ import annotations

import pytest

from app.models import RecordInput
from app.rules import evaluate_rules, highest_level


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


@pytest.mark.parametrize(
    ("overrides", "title", "level"),
    [
        ({"color": "black"}, "黑色或柏油样便", "urgent"),
        ({"symptoms": ["black_stool"]}, "黑色或柏油样便", "urgent"),
        ({"color": "red"}, "大便带血或呈红色", "urgent"),
        ({"symptoms": ["blood_in_stool"]}, "大便带血或呈红色", "urgent"),
        (
            {"bristol_type": 6, "duration": "over_2_weeks"},
            "水样便持续两周以上",
            "see_doctor",
        ),
        (
            {"symptoms": ["fever", "abdominal_pain"]},
            "发热同时伴有腹痛",
            "see_doctor",
        ),
        (
            {"symptoms": ["weight_loss"], "duration": "over_2_weeks"},
            "体重下降且持续两周以上",
            "see_doctor",
        ),
        ({"symptoms": ["dehydration"]}, "可能有脱水", "urgent"),
        ({"symptoms": ["fatigue"]}, "明显乏力", "urgent"),
        (
            {"bristol_type": 7, "frequency": "several_per_day"},
            "一天多次水样便",
            "see_doctor",
        ),
    ],
)
def test_required_red_flags(overrides, title, level):
    flags = evaluate_rules(make_record(**overrides))
    matched = [flag for flag in flags if flag.title == title]
    assert matched, f"没有命中规则：{title}"
    assert matched[0].level == level
    assert matched[0].detail


def test_baseline_has_no_flags():
    assert evaluate_rules(make_record()) == []
    assert highest_level([]) == ""


def test_urgent_flags_come_first():
    flags = evaluate_rules(make_record(color="black", bristol_type=7, frequency="several_per_day"))
    assert len(flags) >= 2
    assert flags[0].level == "urgent"
    assert highest_level(flags) == "urgent"


def test_multiple_symptoms_add_multiple_flags():
    flags = evaluate_rules(make_record(symptoms=["fever", "abdominal_pain", "weight_loss"], duration="over_2_weeks"))
    titles = {flag.title for flag in flags}
    assert "发热同时伴有腹痛" in titles
    assert "体重下降且持续两周以上" in titles


def test_dehydration_takes_precedence_over_fatigue():
    flags = evaluate_rules(make_record(symptoms=["dehydration", "fatigue"]))
    titles = {flag.title for flag in flags}
    assert "可能有脱水" in titles
    assert "明显乏力" not in titles
