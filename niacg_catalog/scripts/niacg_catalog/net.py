"""net — 访问 niacg 站点与图床的唯一 HTTP 出口。

所有请求都走 config.json 里的专属代理端口（Clash listeners，与全局节点选择隔离）；
遇 403 / 超时 / 连接失败时按顺序换下一个端口，全部用尽即显式报错（无兜底）。
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Callable

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config.json"

REF = "https://www.niacg.com/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Referer": REF}  # 图床无 Referer 会 403
TIMEOUT = httpx.Timeout(25.0, connect=8.0)
ROUNDS = 2  # 端口列表整体轮询的轮数

Fetch = Callable[[str, str], httpx.Response]


class ProxyExhaustedError(RuntimeError):
    """所有代理端口都请求失败（403 / 超时 / 连接失败）。"""


@lru_cache(maxsize=1)
def load_config(path: Path = CONFIG_PATH) -> dict:
    """读取 config.json。

    Args:
        path: 配置文件路径。

    Returns:
        配置字典（boards / max_count / proxy_host / proxy_ports）。
    """
    return json.loads(path.read_text(encoding="utf-8"))


def _fetch(url: str, proxy: str) -> httpx.Response:
    """经指定代理发一次 GET。"""
    return httpx.get(url, proxy=proxy, headers=HEADERS, timeout=TIMEOUT)


def http_get(url: str, *, config: dict | None = None, fetch: Fetch = _fetch) -> httpx.Response:
    """GET 一个 URL；403 / 超时 / 连接失败时换端口，其他非 2xx 直接抛错。

    Args:
        url: 目标 URL。
        config: 配置字典；缺省读 config.json。
        fetch: 单次请求函数 f(url, proxy_url)，测试注入用。

    Returns:
        2xx 的响应。

    Raises:
        ProxyExhaustedError: 所有端口、所有轮次都失败。
        httpx.HTTPStatusError: 返回 403 以外的非 2xx 状态码。
    """
    cfg = config or load_config()
    proxies = [f"http://{cfg['proxy_host']}:{port}" for port in cfg["proxy_ports"]]
    reasons: list[str] = []
    for _ in range(ROUNDS):
        for proxy in proxies:
            try:
                resp = fetch(url, proxy)
            except httpx.TransportError as e:
                reasons.append(f"{proxy} {type(e).__name__}")
                continue
            if resp.status_code == 403:
                reasons.append(f"{proxy} 403")
                continue
            resp.raise_for_status()
            return resp
    raise ProxyExhaustedError(f"{url} 所有代理端口均失败: {'; '.join(reasons)}")
