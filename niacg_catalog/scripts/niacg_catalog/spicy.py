"""spicy — 套图荤素分级。

从 spicy_tags.json 加载三档 tag 白名单，按「荤优先」规则判定档位：
荤 > 擦边 > 素；剔除「无」占位符后没有任何实质 tag 则为「未分类」（数据缺失 ≠ 真素）。
改档位/加 tag 只动 JSON，不动代码。
"""

from __future__ import annotations

import json
from pathlib import Path

_DATA = json.loads(Path(__file__).with_name("spicy_tags.json").read_text(encoding="utf-8"))
SPICY = set(_DATA["spicy"])
EDGY = set(_DATA["edgy"])

UNCLASSIFIED = "未分类"
PLACEHOLDER = "无"  # 站点在没有 tag 时填的占位符


def classify(tags: str) -> str:
    """把逗号分隔的 tag 字符串判为荤素档位（未知 tag 不影响档位）。

    Args:
        tags: 逗号分隔的 tag 字符串，可为空串。

    Returns:
        "荤" / "擦边" / "素" / "未分类"。
    """
    tag_list = [t.strip() for t in (tags or "").split(",") if t.strip() and t.strip() != PLACEHOLDER]
    if not tag_list:
        return UNCLASSIFIED
    if SPICY.intersection(tag_list):
        return "荤"
    if EDGY.intersection(tag_list):
        return "擦边"
    return "素"
