"""分析引擎：mock 模板 + 可选的多模态模型描述，规则结果始终兜底。"""

from __future__ import annotations

import base64
import json
import logging
import re
from pathlib import Path
from typing import Any

from app.config import Settings
from app.models import (
    BRISTOL_LABELS,
    COLORS,
    DISCLAIMER,
    DURATIONS,
    FREQUENCIES,
    SYMPTOMS,
    AnalysisResult,
    BristolInfo,
    ModelDraft,
    RedFlag,
    RecordInput,
)
from app.rules import evaluate_rules, highest_level

logger = logging.getLogger(__name__)

MODE_LABELS = {
    "mock": "本地规则生成",
    "real": "AI 辅助描述",
    "mock_fallback": "本地规则生成（AI 暂不可用）",
}

# 模型输出里一旦出现这些“下诊断”的说法，就整体回退到本地模板，保证页面安全。
UNSAFE_PATTERNS = (
    "你得了",
    "您得了",
    "可能得了",
    "可能患",
    "诊断为",
    "确诊",
    "患有",
    "可以确定是",
    "一定是",
    "说明你",
    "肠癌",
    "胃癌",
    "结肠癌",
    "肿瘤",
    "息肉",
    "炎症性肠病",
    "肠易激综合征",
    "克罗恩",
    "溃疡性结肠炎",
    "肠胃炎",
    "胃肠炎",
    "肠炎",
    "胃炎",
    "结肠炎",
    "痔疮",
    "肛裂",
)

SYSTEM_PROMPT = """你是「肠道小记」里的健康记录助手。你只做温和、克制的描述和日常科普，不做诊断，不给药物剂量，不制造恐慌。

必须遵守：
1. 绝对不要出现“你得了……”“诊断为……”“确诊……”“患有……”这类判断疾病的说法；只能说“可能相关”“值得留意”“建议就医/观察”。
2. 不要根据照片推断具体疾病，只描述可见的形态、颜色、光泽、是否成形等。
3. 红 flag 由系统规则另行计算，你不需要输出，也不能推翻它。
4. 语气温暖、口语化、简短，像朋友提醒，不像医院报告。
5. 只输出一个 JSON 对象，不要 Markdown 代码块，字段固定为：
   summary（一句友好总结）、observations（照片与记录中可观察到的内容）、
   possible_factors（饮食、用药、作息等常见相关因素）、advice（日常建议）、
   when_to_seek_care（何时就医）。
   每个列表 2–5 条，每条不超过 60 字。
"""


class AnalysisEngine:
    def __init__(self, settings: Settings):
        self.settings = settings

    def analyze(
        self, record: RecordInput, note: str, image_path: Path | None = None
    ) -> tuple[AnalysisResult, str]:
        flags = evaluate_rules(record)
        draft: ModelDraft | None = None
        mode = "mock"

        if self.settings.analysis_mode == "real" and self.settings.openai_api_key:
            try:
                raw = self._request_model(record, note, image_path)
                draft = self._validate_draft(raw)
                if _contains_unsafe_claim(draft):
                    raise ValueError("model output contained diagnostic wording")
                mode = "real"
            except Exception as exc:  # 网络、鉴权、格式、安全校验统一回退
                logger.warning("real 分析不可用，已回退到本地规则：%s", type(exc).__name__)
                draft = None
                mode = "mock_fallback"
        elif self.settings.analysis_mode == "real":
            logger.info("ANALYSIS_MODE=real 但未配置 OPENAI_API_KEY，使用本地 mock")

        if draft is None:
            draft = _mock_draft(record, note, flags)

        return _build_result(record, draft, flags), mode

    def _validate_draft(self, raw: dict[str, Any]) -> ModelDraft:
        cleaned = {
            "summary": _clean_text(raw.get("summary", "")),
            "observations": _clean_list(raw.get("observations")),
            "possible_factors": _clean_list(raw.get("possible_factors")),
            "advice": _clean_list(raw.get("advice")),
            "when_to_seek_care": _clean_list(raw.get("when_to_seek_care")),
        }
        return ModelDraft.model_validate(cleaned)

    def _request_model(
        self, record: RecordInput, note: str, image_path: Path | None
    ) -> dict[str, Any]:
        from openai import OpenAI

        client = OpenAI(
            api_key=self.settings.openai_api_key,
            base_url=self.settings.openai_base_url or None,
            timeout=45.0,
            max_retries=0,
        )

        symptoms = "、".join(SYMPTOMS[item] for item in record.symptoms if item != "none") or "未勾选"
        question = (
            f"Bristol 分型：{record.bristol_type} 型（{BRISTOL_LABELS[record.bristol_type]}）\n"
            f"颜色：{COLORS[record.color]}\n"
            f"频率：{FREQUENCIES[record.frequency]}\n"
            f"持续时间：{DURATIONS[record.duration]}\n"
            f"伴随症状：{symptoms}\n"
            f"备注：{note.strip() or '无'}\n"
            "请结合这张照片（如有）描述可观察到的形态与颜色，给出日常建议和就医时机。"
        )

        content: list[dict[str, Any]] = [{"type": "text", "text": question}]
        if image_path and image_path.is_file():
            encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                }
            )

        completion = client.chat.completions.create(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
            temperature=0.4,
        )
        text = completion.choices[0].message.content or ""
        return _extract_json(text)


def _clean_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()[:300]


def _clean_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    result: list[str] = []
    for item in value:
        text = _clean_text(item)
        if text and text not in result:
            result.append(text[:140])
    return result[:8]


def _contains_unsafe_claim(draft: ModelDraft) -> bool:
    texts = [draft.summary, *draft.observations, *draft.possible_factors, *draft.advice, *draft.when_to_seek_care]
    joined = "\n".join(texts)
    return any(pattern in joined for pattern in UNSAFE_PATTERNS)


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("model did not return JSON")
    payload = json.loads(cleaned[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("model JSON is not an object")
    return payload


def _mock_draft(record: RecordInput, note: str, flags: list[RedFlag]) -> ModelDraft:
    level = highest_level(flags)
    bristol = BRISTOL_LABELS[record.bristol_type]
    color = COLORS[record.color]
    symptoms = [SYMPTOMS[item] for item in record.symptoms if item != "none"]

    summary = f"这次记录以「{bristol}」为主，颜色是{color}。"
    if level == "urgent":
        summary += "有几项需要尽快留意的信号，已经放在最前面，先别慌，按提示处理。"
    elif level == "see_doctor":
        summary += "有几点建议近期留意，已经整理在下面。"
    else:
        summary += "整体没有触发红 flag 提示，接下来几天继续按自己的节奏观察就好。"

    observations = [
        f"形态：{bristol}（Bristol {record.bristol_type} 型）。",
        f"颜色：本次记录为{color}。照片只作个人记录，颜色也会受光线和饮食影响。",
        f"频次与持续：{FREQUENCIES[record.frequency]}，已持续{DURATIONS[record.duration]}。",
    ]
    if symptoms:
        observations.append(f"同时记录了：{'、'.join(symptoms)}。这些是主观感受，需要结合医生判断。")
    else:
        observations.append("这次没有勾选伴随症状。")
    if note.strip():
        observations.append("备注里提到的变化也一并收好了，之后复诊时可以拿给医生看。")
    observations.append("照片无法替代医生面诊，这里只做形态和颜色的日常记录。")

    factors: list[str] = []
    if record.bristol_type >= 5 or record.color == "green":
        factors.append("近期饮食变化，比如生冷、辛辣、油腻或乳制品摄入增多。")
    if record.bristol_type <= 2:
        factors.append("饮水偏少、膳食纤维不足或活动量下降，可能让排便更费力。")
    if record.bristol_type >= 6 or "dehydration" in record.symptoms:
        factors.append("饮水不足、出汗较多或腹泻本身，都可能让身体更缺水。")
    if record.color in {"dark_brown", "black"}:
        factors.append("某些食物、铁剂或铋剂会影响颜色，但黑色便仍需医生判断，不能用饮食解释掉。")
    if record.color == "green":
        factors.append("绿色可能与深色蔬菜或肠道通过较快有关，通常先观察。")
    if "fatigue" in record.symptoms or record.frequency == "irregular":
        factors.append("近期作息、压力或睡眠变化，也会影响肠道节律。")
    factors.append("近期用药（如抗生素、泻药）也可能影响排便，可以留意一下时间关系。")
    factors.append("以上只是常见相关因素，不代表本次不适的原因。")

    advice = [
        "温水小口多次补充；腹泻明显时可考虑口服补液盐，按包装说明使用。",
        "这两天饮食清淡一点，适量吃熟蔬菜、粥类等易消化食物。",
        "记录接下来 2–3 次排便的形态、颜色和次数，就医时更好说明。",
        "避免自行长期使用止泻药或泻药，需要用药时问医生或药师。",
        "保持规律作息和轻度活动，别久坐。",
    ]

    when_to_seek_care: list[str] = []
    if level == "urgent":
        when_to_seek_care.append("本次记录触发了需要尽快就医的提示，建议尽快就医；症状明显时可直接去急诊。")
    elif level == "see_doctor":
        when_to_seek_care.append("本次记录有建议近期就医的信号，如果持续或加重，请尽快就诊。")
    when_to_seek_care.extend(
        [
            "出现便血、黑便、灰白便，或大便颜色突然明显改变。",
            "腹泻或便秘持续两周以上，或反复发作影响日常生活。",
            "剧烈腹痛、反复呕吐、发热不退、明显口渴尿少等脱水表现。",
            "没有主动减重却体重明显下降，或出现明显贫血、乏力。",
        ]
    )

    return ModelDraft(
        summary=summary,
        observations=observations[:8],
        possible_factors=factors[:8],
        advice=advice[:8],
        when_to_seek_care=when_to_seek_care[:8],
    )


def _build_result(record: RecordInput, draft: ModelDraft, flags: list[RedFlag]) -> AnalysisResult:
    when_to_seek_care = list(draft.when_to_seek_care)
    level = highest_level(flags)
    rule_line = ""
    if level == "urgent":
        rule_line = "本次记录有需要尽快就医的提示，请优先按红 flag 建议处理。"
    elif level == "see_doctor":
        rule_line = "本次记录有建议近期就医的提示，若持续或加重请尽快就诊。"
    if rule_line and all(rule_line not in item for item in when_to_seek_care):
        when_to_seek_care.insert(0, rule_line)

    return AnalysisResult(
        summary=draft.summary,
        bristol=BristolInfo(type=record.bristol_type, label=BRISTOL_LABELS[record.bristol_type]),
        color=COLORS[record.color],
        observations=draft.observations,
        possible_factors=draft.possible_factors,
        red_flags=flags,
        advice=draft.advice,
        when_to_seek_care=when_to_seek_care,
        disclaimer=DISCLAIMER,
    )
