"""问卷选项、Pydantic 数据结构与固定免责声明。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DISCLAIMER = (
    "本记录仅用于个人健康观察，不构成医疗诊断。"
    "如有不适、症状持续或加重，请及时就医。"
)

BRISTOL_LABELS: dict[int, str] = {
    1: "一颗颗硬球，很难排出",
    2: "香肠状，表面凹凸",
    3: "香肠状，表面有裂纹",
    4: "香肠状，光滑柔软",
    5: "柔软小块，边缘清晰",
    6: "糊状，边缘不清晰",
    7: "水样，没有固体块",
}

BRISTOL_SHORT: dict[int, str] = {
    1: "硬球",
    2: "凹凸香肠",
    3: "裂纹香肠",
    4: "光滑香肠",
    5: "柔软小块",
    6: "糊状",
    7: "水样",
}

COLORS: dict[str, str] = {
    "brown": "棕/黄褐",
    "dark_brown": "深褐",
    "black": "黑色",
    "red": "红色/带血",
    "pale": "灰白",
    "green": "绿色",
    "other": "其他",
}

FREQUENCIES: dict[str, str] = {
    "several_per_day": "每天多次",
    "once_per_day": "每天 1 次",
    "every_2_3_days": "每 2–3 天",
    "less_than_3_per_week": "每周少于 3 次",
    "irregular": "不规律",
}

DURATIONS: dict[str, str] = {
    "1_2_days": "1–2 天",
    "3_7_days": "3–7 天",
    "1_2_weeks": "1–2 周",
    "over_2_weeks": "2 周以上",
}

SYMPTOMS: dict[str, str] = {
    "abdominal_pain": "腹痛",
    "fever": "发热",
    "nausea_vomiting": "恶心/呕吐",
    "weight_loss": "体重下降",
    "fatigue": "乏力",
    "dehydration": "脱水",
    "blood_in_stool": "便血",
    "black_stool": "黑便",
    "mucus": "黏液",
    "none": "无",
}

ColorValue = Literal["brown", "dark_brown", "black", "red", "pale", "green", "other"]
FrequencyValue = Literal[
    "several_per_day", "once_per_day", "every_2_3_days", "less_than_3_per_week", "irregular"
]
DurationValue = Literal["1_2_days", "3_7_days", "1_2_weeks", "over_2_weeks"]
SymptomValue = Literal[
    "abdominal_pain",
    "fever",
    "nausea_vomiting",
    "weight_loss",
    "fatigue",
    "dehydration",
    "blood_in_stool",
    "black_stool",
    "mucus",
    "none",
]


class RecordInput(BaseModel):
    """一次记录的问卷内容（照片单独处理）。"""

    bristol_type: int = Field(ge=1, le=7)
    color: ColorValue
    frequency: FrequencyValue
    duration: DurationValue
    symptoms: list[SymptomValue] = Field(default_factory=list)
    note: str = Field(default="", max_length=1000)


class BristolInfo(BaseModel):
    type: int = Field(ge=1, le=7)
    label: str


class RedFlag(BaseModel):
    level: Literal["urgent", "see_doctor"]
    title: str
    detail: str


class AnalysisResult(BaseModel):
    """结果页与导出共用的统一结构。"""

    summary: str
    bristol: BristolInfo
    color: str
    observations: list[str]
    possible_factors: list[str]
    red_flags: list[RedFlag]
    advice: list[str]
    when_to_seek_care: list[str]
    disclaimer: str = DISCLAIMER


class ModelDraft(BaseModel):
    """只接受模型输出的描述性字段，红 flag 与免责声明不交给模型。"""

    summary: str = Field(min_length=1, max_length=300)
    observations: list[str] = Field(min_length=1, max_length=8)
    possible_factors: list[str] = Field(min_length=1, max_length=8)
    advice: list[str] = Field(min_length=1, max_length=8)
    when_to_seek_care: list[str] = Field(min_length=1, max_length=8)
