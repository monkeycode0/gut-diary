"""硬编码红 flag 规则。这里是最终兜底，模型输出无法覆盖。"""

from __future__ import annotations

from app.models import RedFlag, RecordInput


def evaluate_rules(record: RecordInput) -> list[RedFlag]:
    """按固定规则筛选需要就医的信号，urgent 永远排在前面。"""
    symptoms = set(record.symptoms) - {"none"}
    flags: list[RedFlag] = []

    if record.color == "black" or "black_stool" in symptoms:
        flags.append(
            RedFlag(
                level="urgent",
                title="黑色或柏油样便",
                detail="黑色、柏油样的外观可能与上消化道出血有关。建议尽快就医评估，不要只在家观察。",
            )
        )

    if record.color == "red" or "blood_in_stool" in symptoms:
        flags.append(
            RedFlag(
                level="urgent",
                title="大便带血或呈红色",
                detail="便血的原因需要医生判断。建议尽快到消化科或急诊就医，并记录出现的时间和次数。",
            )
        )

    if record.bristol_type >= 6 and record.duration == "over_2_weeks":
        flags.append(
            RedFlag(
                level="see_doctor",
                title="水样便持续两周以上",
                detail="持续两周以上的稀水样便可能带来脱水和营养流失，建议近期就医查因。",
            )
        )

    if "fever" in symptoms and "abdominal_pain" in symptoms:
        flags.append(
            RedFlag(
                level="see_doctor",
                title="发热同时伴有腹痛",
                detail="发热伴腹痛需要医生排查感染或其他腹部问题，建议尽快就医。",
            )
        )

    if "weight_loss" in symptoms and record.duration == "over_2_weeks":
        flags.append(
            RedFlag(
                level="see_doctor",
                title="体重下降且持续两周以上",
                detail="没有主动减重却体重下降，又持续两周以上，建议近期就医做进一步评估。",
            )
        )

    if "dehydration" in symptoms:
        flags.append(
            RedFlag(
                level="urgent",
                title="可能有脱水",
                detail="明显口渴、尿少、头晕或皮肤干燥等脱水表现需要尽快处理，建议尽快就医。",
            )
        )
    elif "fatigue" in symptoms:
        flags.append(
            RedFlag(
                level="urgent",
                title="明显乏力",
                detail="明显乏力可能与脱水、营养摄入不足或其他情况有关，建议尽快就医评估。",
            )
        )

    if record.bristol_type == 7 and record.frequency == "several_per_day":
        flags.append(
            RedFlag(
                level="see_doctor",
                title="一天多次水样便",
                detail="频繁水样便容易脱水，建议尽快补充水分和电解质，必要时就医。",
            )
        )

    flags.sort(key=lambda flag: 0 if flag.level == "urgent" else 1)
    return flags


def highest_level(flags: list[RedFlag]) -> str:
    if any(flag.level == "urgent" for flag in flags):
        return "urgent"
    if flags:
        return "see_doctor"
    return ""
