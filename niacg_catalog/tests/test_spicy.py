"""spicy.classify：荤优先 / 占位符 / 空串。"""
import pytest

from spicy import classify


@pytest.mark.parametrize("tags,expected", [
    ("露穴", "荤"),
    ("大乳晕", "荤"),
    ("阿黑顏", "荤"),
    ("丝袜,无圣光", "荤"),               # 荤优先
    ("绝区零,化妆,泳装,sunna", "擦边"),
    ("原神,甘雨", "素"),
    ("化妆,未知新tag", "素"),            # 未知 tag 不影响档位
    ("无,泳装", "擦边"),                 # 占位符不干扰有效 tag
    ("无", "未分类"),
    ("无,,,,,无", "未分类"),
    ("", "未分类"),
])
def test_classify(tags, expected):
    assert classify(tags) == expected
