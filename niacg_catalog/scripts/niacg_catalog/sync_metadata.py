"""sync_metadata — 增量抓取列表页并落库。

只负责「拉列表页 → 解析 → 增量筛选 → 落库」，与建库（migrate）、下载、发送（编排层）分离（AGENT.md §4）。
"""

from __future__ import annotations

import re
import sqlite3
import sys
from dataclasses import asdict, dataclass

from net import REF, http_get
from spicy import classify

CARD_START = '<div class="col-xs-6 col-sm-4 col-md-3 col-lg-3 list-col col-xl-2">'
LIST_RE = re.compile(re.escape(CARD_START) + r'(.*?)(?=' + re.escape(CARD_START) + r'|$)', re.S)
HREF_RE = re.compile(r'/moehome-\d+-(\d+)\.html')
TITLE_RE = re.compile(r'title="([^"]+)"')
TAG_RE = re.compile(r'class="tag">([^<]+)<')
LIST_PAGE_URL = "listinfo-{classid}-{page}.html"  # 板块分页（0 起 = 最新）


@dataclass
class Album:
    """一套图集（对应 albums 表一行，不含推送状态）。"""
    pid: int      # 站内 pid（主键）
    classid: int  # 板块号：1=COS / 4=套图
    title: str
    spicy: str    # 荤/擦边/素/未分类


def _parse_album(block: str, classid: int) -> Album:
    """从单个卡片块解析一套 Album。

    Raises:
        ValueError: 缺 pid 或 title（无兜底，显式报错）。
    """
    href = HREF_RE.search(block)
    title = TITLE_RE.search(block)
    if not (href and title):
        raise ValueError(f"卡片块缺必备字段: pid={bool(href)} title={bool(title)}")
    return Album(pid=int(href.group(1)), classid=classid, title=title.group(1),
                 spicy=classify(",".join(TAG_RE.findall(block))))


def parse_list_page(html: str, classid: int = 1) -> list[Album]:
    """解析列表页 HTML，返回全部卡片的 Album（页面原始顺序，即新→旧）。"""
    return [_parse_album(b, classid) for b in LIST_RE.findall(html)]


def select_new(albums: list[Album], existing_pids: set[int]) -> list[Album]:
    """增量筛选：从页顶（最新）往后扫，撞到库中已有 pid 即截断（更老的都已入库）。"""
    new: list[Album] = []
    for a in albums:
        if a.pid in existing_pids:
            break
        new.append(a)
    return new


def insert_albums(conn: sqlite3.Connection, albums: list[Album]) -> int:
    """写入新套；pid 已存在则只更新标题/板块/荤素，不动 pushed_at。

    Returns:
        处理的记录数。
    """
    if not albums:
        return 0
    conn.executemany(
        "INSERT INTO albums (id,classid,title,spicy) VALUES (:pid,:classid,:title,:spicy) "
        "ON CONFLICT(id) DO UPDATE SET classid=excluded.classid, title=excluded.title, spicy=excluded.spicy",
        [asdict(a) for a in albums])
    conn.commit()
    return len(albums)


def fetch_list_page(page: int, classid: int = 1) -> str:
    """拉取板块 classid 第 page 页的列表页 HTML（0 起 = 最新）。"""
    return http_get(REF + LIST_PAGE_URL.format(classid=classid, page=page)).text


def sync_meta(conn: sqlite3.Connection, page: int, classid: int = 1, f_list: object = None) -> int:
    """同步列表页的一页：增量筛选后落库。

    Args:
        conn: 已初始化的主库连接。
        page: 列表页号（0 起 = 最新）。
        classid: 板块号。
        f_list: 列表页抓取函数 f(page)->html，测试注入用。

    Returns:
        新入库的记录数。

    Raises:
        ProxyExhaustedError: 抓取失败（见 net.http_get）。
    """
    f_list = f_list or (lambda p: fetch_list_page(p, classid))
    albums = parse_list_page(f_list(page), classid=classid)
    existing = {r[0] for r in conn.execute("SELECT id FROM albums")}
    new = select_new(albums, existing)
    if not new:
        print(f"  [sync_meta] board {classid} page {page} 无新增（首个 pid 已在库中或页为空，撞停）",
              file=sys.stderr)
        return 0
    n = insert_albums(conn, new)
    print(f"  [sync_meta] board {classid} page {page}: 解析{len(albums)}套 / 新增{len(new)}套",
          file=sys.stderr)
    return n


def sync_board(conn: sqlite3.Connection, classid: int, f_list: object = None) -> int:
    """从最新页起逐页增量同步一个板块，某页无新增即停；日常只翻 1 页，首次追平会翻多页。

    Returns:
        该板块总入库记录数。
    """
    total = 0
    page = 0
    while True:
        n = sync_meta(conn, page, classid=classid, f_list=f_list)
        if n == 0:
            return total
        total += n
        page += 1
