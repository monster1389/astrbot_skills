"""album_images — 抓取一套图集的全部主图 URL 并整套下载到本地目录。

只负责「URL 收集 + 下载 + 判定下载是否完整」；归档、发送、清理由编排层负责（AGENT.md §4）。
所有请求经 net.http_get（专属代理端口 + 403 换端口）。
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import httpx

from net import REF, http_get

MIN_BYTES = 2000  # 小于此字节数视为坏图

# 主图路径模式（COS 为 boom.xunge.cyou/hen|datu；套图板 tu.xunge.cyou/tupic；2022 老套 img2.xunge.cyou）
MAIN_IMG_RE = re.compile(
    r'(?:src|data-src)="(https?://(?:boom\.xunge\.cyou/(?:datu|hen)|tu\.xunge\.cyou/tupic|img2\.xunge\.cyou/(?:datu|d/file/p))/[^"]+\.(?:jpg|jpeg|webp|png))"'
)

Get = Callable[[str], httpx.Response]


class DownloadIncompleteError(RuntimeError):
    """整套图没有全部下载成功。"""


def collect_urls(classid: int, pid: int, get: Get = http_get) -> list[str]:
    """抓 moeupup 整页阅读页，提取全部主图 URL（去重保序）。

    Args:
        classid: 板块号。
        pid: 站内套图 id。
        get: GET 函数 f(url)->Response，测试注入用。

    Returns:
        主图 URL 列表。

    Raises:
        RuntimeError: 页面里一张主图都没提取到（分类不对或页面异常）。
    """
    url = f"{REF}moeupup-{classid}-{pid}.html"
    html = get(url).text
    urls = list(dict.fromkeys(m.group(1) for m in MAIN_IMG_RE.finditer(html)))
    if not urls:
        raise RuntimeError(f"{url} 未提取到主图 URL（可能分类不对或页面异常）")
    return urls


def _download_one(url: str, out_dir: Path, index: int, get: Get) -> Path:
    """下载单张图并按序号命名写入，返回写入路径。

    Raises:
        RuntimeError: 体积过小（坏图）。
    """
    content = get(url).content
    if len(content) <= MIN_BYTES:
        raise RuntimeError(f"体积 {len(content)}B 疑似坏图")
    path = out_dir / f"{index + 1:03d}{Path(urlparse(url).path).suffix or '.jpg'}"
    path.write_bytes(content)
    return path


def download_album(urls: list[str], out_dir: Path, concurrency: int = 12,
                   get: Get = http_get) -> list[Path]:
    """并发下载整套，按 URL 顺序返回写入路径；有任何一张失败即报错。

    Args:
        urls: 主图 URL 列表（保序）。
        out_dir: 目标目录（不存在则创建）。
        concurrency: 并发线程数。
        get: GET 函数 f(url)->Response，测试注入用。

    Returns:
        按序号排列的图片绝对路径。

    Raises:
        DownloadIncompleteError: 有图下载失败，信息含失败张数与首个原因。
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    def work(item: tuple[int, str]) -> Path | Exception:
        index, url = item
        try:
            return _download_one(url, out_dir, index, get)
        except Exception as e:  # 汇总后统一抛出，不吞
            return RuntimeError(f"{url}: {e}")

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as ex:
        results = list(ex.map(work, enumerate(urls)))
    failed = [r for r in results if isinstance(r, Exception)]
    if failed:
        raise DownloadIncompleteError(
            f"下载不全: 成功 {len(results) - len(failed)}/{len(results)} 张；首个失败: {failed[0]}")
    return [r.resolve() for r in results]
