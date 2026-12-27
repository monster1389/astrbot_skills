"""album_images：主图 URL 提取与整套下载「不全即报错」（注入假 get，不打网络）。"""

import httpx
import pytest

from album_images import MAIN_IMG_RE, DownloadIncompleteError, collect_urls, download_album

GOOD = b"x" * 3000


def _resp(content: bytes = GOOD, text: str | None = None) -> httpx.Response:
    return httpx.Response(200, content=content if text is None else text.encode(),
                          request=httpx.Request("GET", "https://x"))


def test_main_img_re_matches_img2_datu():
    for attr in ("src", "data-src"):
        html = f'<img {attr}="https://img2.xunge.cyou/datu/1487/16/1195abc.jpg">'
        assert MAIN_IMG_RE.search(html).group(1) == "https://img2.xunge.cyou/datu/1487/16/1195abc.jpg"


def test_collect_urls_dedups_and_keeps_order():
    html = ('<img src="https://boom.xunge.cyou/hen/a.jpg"><img data-src="https://boom.xunge.cyou/hen/b.webp">'
            '<img src="https://boom.xunge.cyou/hen/a.jpg">')
    assert collect_urls(1, 5, get=lambda u: _resp(text=html)) == [
        "https://boom.xunge.cyou/hen/a.jpg", "https://boom.xunge.cyou/hen/b.webp"]


def test_collect_urls_empty_raises():
    with pytest.raises(RuntimeError):
        collect_urls(1, 5, get=lambda u: _resp(text="<html>none</html>"))


def test_download_album_writes_numbered_files_in_order(tmp_path):
    urls = ["https://h/a.jpg", "https://h/b.webp"]
    paths = download_album(urls, tmp_path / "1", get=lambda u: _resp())
    assert [p.name for p in paths] == ["001.jpg", "002.webp"]
    assert all(p.is_absolute() and p.read_bytes() == GOOD for p in paths)


def test_download_album_incomplete_raises(tmp_path):
    def get(url: str) -> httpx.Response:
        return _resp(b"tiny") if url.endswith("bad.jpg") else _resp()

    with pytest.raises(DownloadIncompleteError, match="1/2"):
        download_album(["https://h/a.jpg", "https://h/bad.jpg"], tmp_path / "1", get=get)
