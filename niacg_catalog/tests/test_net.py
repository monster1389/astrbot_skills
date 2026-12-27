"""net.http_get：403 / 超时 / 连接失败时换端口，用尽报错（注入假 fetch，不打网络）。"""

import httpx
import pytest

from net import ProxyExhaustedError, http_get

CONFIG = {"proxy_host": "h", "proxy_ports": [1, 2, 3]}
URL = "https://www.niacg.com/x"


def _resp(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("GET", URL), content=b"ok")


def _script(outcomes: list) -> tuple:
    """按调用顺序依次返回/抛出 outcomes，同时记录用过的代理。"""
    used: list[str] = []

    def fetch(url: str, proxy: str) -> httpx.Response:
        used.append(proxy)
        out = outcomes[len(used) - 1]
        if isinstance(out, Exception):
            raise out
        return _resp(out)

    return fetch, used


def test_first_port_ok_no_switch():
    fetch, used = _script([200])
    assert http_get(URL, config=CONFIG, fetch=fetch).status_code == 200
    assert used == ["http://h:1"]


def test_403_then_timeout_then_ok_walks_ports_in_order():
    fetch, used = _script([403, httpx.ConnectTimeout("t"), 200])
    assert http_get(URL, config=CONFIG, fetch=fetch).status_code == 200
    assert used == ["http://h:1", "http://h:2", "http://h:3"]


def test_all_ports_fail_raises_with_reasons():
    fetch, used = _script([403] * 6)
    with pytest.raises(ProxyExhaustedError, match="403"):
        http_get(URL, config=CONFIG, fetch=fetch)
    assert len(used) == 6  # 3 个端口 × 2 轮


def test_non_403_error_status_raises_without_switching():
    fetch, used = _script([404])
    with pytest.raises(httpx.HTTPStatusError):
        http_get(URL, config=CONFIG, fetch=fetch)
    assert used == ["http://h:1"]
