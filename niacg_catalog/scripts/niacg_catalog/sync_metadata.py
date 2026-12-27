"""sync_metadata — 增量抓取列表页元数据并落库。

只负责「拉列表页元数据 → 解析 → 增量筛选 → upsert 落库」。
与建库( migrate )、下载、发送/删除( 编排层 )分离（AGENT.md §4 解耦原则）。
"""

from __future__ import annotations

import re
import os
import sys
import sqlite3
import datetime
from dataclasses import dataclass, asdict

from net import REF, http_get
from spicy import classify_str

# ---------------- 常量 ----------------

LIST_RE = re.compile(
    r'<div class="col-xs-6 col-sm-4 col-md-3 col-lg-3 list-col col-xl-2">(.*?)(?=<div class="col-xs-6 col-sm-4 col-md-3 col-lg-3 list-col col-xl-2">|$)', re.S)
HREF_RE = re.compile(r'/moehome-\d+-(\d+)\.html')
TITLE_RE = re.compile(r'title="([^"]+)"')
COVER_RE = re.compile(r'data-src="([^"]+)"')
TAG_RE = re.compile(r'class="tag">([^<]+)<')
TS_RE = re.compile(r'/(\d{10})/')  # 封面 URL 里的 unix 秒时间戳
UNCLASSIFIED = "未分类"


# ---------------- 领域模型 ----------------

@dataclass
class Album:
    """一套图集的元数据（对应 albums 表一行）。"""
    pid: int                       # 站内 pid（主键）
    classid: int                   # 1=COS 板 / 4=套图板
    title: str = ""
    model: str = UNCLASSIFIED      # 模特名，白名单初始猜测，下载回填覆盖
    tags: str = ""                 # JSON 数组或逗号分隔
    pages: int | None = None       # 张数，列表页查不到，详情页补全
    cover_url: str = ""
    preview_urls: str = ""         # 缩略图 URL JSON 列表（详情页 slthh 补全）
    date: str = ""                 # 发布日期，详情页 datePublished
    spicy: str = UNCLASSIFIED
    pdfed: int = 0
    pulled: int = 0
    updated_at: str = ""


# ---------------- extract_model（纯逻辑） ----------------

def _normalize_candidate(name: str) -> str:
    """归一化候选/白名单：剥括号内容、去首尾符号。"""
    name = re.sub(r'\(.*?\)', '', name)
    return name.strip(' -!·:')


def extract_candidate(title: str) -> str:
    """从标题抽取模特候选（纯文本，不含白名单匹配）。

    抽取规则：优先按 ` - ` 分割取左段；无则按双空格；再无则整串。
    随后归一化（剥括号、去首尾符号）。

    Args:
        title: 列表页标题（如 `Luniie (루니) - Swimming Lessons Sunna`）。

    Returns:
        归一化后的候选字符串（可能为空串）。
    """
    cand = title
    for sep in (' - ', '  '):
        if sep in cand:
            cand = cand.split(sep)[0]
            break
    return _normalize_candidate(cand)


def extract_model(title: str, whitelist: set[str]) -> str:
    """从标题抽取模特候选，与现有 photos/ 白名单做归一化精确匹配。

    匹配策略（拍板口径）：候选与白名单都做同样归一化，然后**完全相等**才算
    命中（不模糊/不子串）；命中返回白名单名，未命中归「未分类」。

    Args:
        title: 列表页标题（如 `Luniie (루니) - Swimming Lessons Sunna`）。
        whitelist: 现有 photos/ 顶层模特目录名集合（除「未分类」）。

    Returns:
        白名单模特名；未命中时返回「未分类」。
    """
    cand = extract_candidate(title)
    if not cand:
        return UNCLASSIFIED
    for w in whitelist:
        if _normalize_candidate(w) == cand:
            return w
    return UNCLASSIFIED


# ---------------- S2：卡片解析 ----------------

def _parse_album(block: str, classid: int, whitelist: set[str]) -> Album:
    """从单个卡片块解析出一套 Album。

    Args:
        block: 一个列表卡片块的 HTML 片段。
        classid: 板块号（1=COS / 4=套图）。
        whitelist: 现有 photos/ 模特目录名集合。

    Returns:
        Album 对象（pages 恒为 None，date 由封面时间戳派生）。

    Raises:
        ValueError: 缺 pid / title / cover_url 时抛出（无兜底，显式报错）。
    """
    href = HREF_RE.search(block)
    title = TITLE_RE.search(block)
    cover = COVER_RE.search(block)
    if not (href and title and cover):
        raise ValueError(f"卡片块缺必备字段: pid={bool(href)} title={bool(title)} cover={bool(cover)}")

    pid = int(href.group(1))
    full_title = title.group(1)
    cover_url = cover.group(1)
    tags = ",".join(TAG_RE.findall(block))
    model = extract_model(full_title, whitelist)
    # 列表页即算荤素（切片1）：复用 spicy.classify_str（含「无」占位符兜底，切片2）
    spicy = classify_str(tags)
    # date/pages/preview_urls 列表页拿不到可靠值，留空/None，由详情页 enrich 补全
    return Album(
        pid=pid,
        classid=classid,
        title=full_title,
        model=model,
        tags=tags,
        pages=None,           # 列表页无张数，详情页补
        cover_url=cover_url,
        preview_urls=cover_url,  # 列表页阶段只能用封面这张预览
        date="",              # 详情页 datePublished 补
        spicy=spicy,          # 列表页即算荤素档位
        updated_at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )


def parse_list_page(html: str, classid: int = 1, whitelist: set[str] | None = None) -> list[Album]:
    """解析列表页 HTML，返回全部卡片对应的 Album 列表。

    Args:
        html: 列表页完整 HTML 文本。
        classid: 板块号（默认 COS 板 1）。
        whitelist: 现有 photos/ 模特目录名集合；为 None 时全部模特归「未分类」。

    Returns:
        Album 列表（按页面原始顺序，即时间倒序）。
    """
    whitelist = whitelist or set()
    blocks = LIST_RE.findall(html)
    return [_parse_album(b, classid, whitelist) for b in blocks]


# ---------------- S3：增量停止 ----------------

def select_new(albums: list[Album], existing_pids: set[int]) -> list[Album]:
    """增量筛选：按页顶→页尾（最新→最旧），撞到库中已有 pid 即停。

    约定列表页按发布时间倒序，页顶为最新。因此从前往后扫，
    一旦遇到库中已有的 pid，说明后续更老的都已入库，直接截断返回。

    Args:
        albums: 本次解析出的 Album 列表（时间倒序）。
        existing_pids: 库中已存在的 pid 集合。

    Returns:
        需要入库的新增前缀段（从页顶到首次撞到已有 pid 之前）。
    """
    new: list[Album] = []
    for a in albums:
        if a.pid in existing_pids:
            break
        new.append(a)
    return new


# ---------------- S4：落库 ----------------

UPSERT_SQL = """
INSERT INTO albums (id,classid,title,model,tags,pages,cover_url,preview_urls,date,spicy,updated_at)
VALUES (:pid,:classid,:title,:model,:tags,:pages,:cover_url,:preview_urls,:date,:spicy,:updated_at)
ON CONFLICT(id) DO UPDATE SET
    classid=excluded.classid,
    title=excluded.title,
    model=excluded.model,
    tags=excluded.tags,
    pages=excluded.pages,
    cover_url=excluded.cover_url,
    preview_urls=excluded.preview_urls,
    date=excluded.date,
    spicy=excluded.spicy,
    updated_at=excluded.updated_at
"""


def upsert_albums(conn: sqlite3.Connection, albums: list[Album]) -> int:
    """将 Album 列表按 pid upsert 落库。

    Args:
        conn: 已连接的 SQLite 连接（需已建 albums 表）。
        albums: 待入库的 Album 列表。

    Returns:
        处理的记录数。

    Raises:
        sqlite3.Error: 落库失败时抛出。
    """
    if not albums:
        return 0
    conn.executemany(UPSERT_SQL, [asdict(a) for a in albums])
    conn.commit()
    return len(albums)


# ---------------- S6：网络层与编排（沾 IO，活体验证） ----------------

LIST_PAGE_URL = "listinfo-{classid}-{page}.html"      # 板块分页（0 起=最新）


def list_whitelist(photos_dir: str) -> set[str]:
    """运行时扫描 photos/ 顶层目录作为模特白名单（除「未分类」）。

    Args:
        photos_dir: photos/ 根目录路径。

    Returns:
        模特目录名集合。
    """
    if not os.path.isdir(photos_dir):
        return set()
    return {d for d in os.listdir(photos_dir)
            if os.path.isdir(os.path.join(photos_dir, d)) and d != UNCLASSIFIED}


def fetch_list_page(page: int, classid: int = 1) -> str:
    """拉取板块 classid 第 page 页的列表页 HTML（0 起=最新）。"""
    return http_get(REF + LIST_PAGE_URL.format(classid=classid, page=page)).text


def sync_meta(conn: sqlite3.Connection, page: int, photos_dir: str,
              classid: int = 1, f_list: object = None) -> int:
    """执行一次「纯列表页 + 增量落库」同步，**不碰详情页**。

    date/pages 留空：推送链路不需要它们，只靠列表页的 id/标题/tag/封面。

    Args:
        conn: 已初始化的 SQLite 连接（需已建 albums 表）。
        page: 要同步的列表页号（0 起=最新）。
        photos_dir: photos/ 根目录（用于动态白名单）。
        classid: 板块号（1=COS）。
        f_list: 可选，列表页抓取函数（默认为 fetch_list_page），测试注入用。

    Returns:
        新入库的记录数。

    Raises:
        RuntimeError: 抓取失败时抛出（见 net.http_get）。
    """
    f_list = f_list or (lambda p: fetch_list_page(p, classid))

    whitelist = list_whitelist(photos_dir)
    albums = parse_list_page(f_list(page), classid=classid, whitelist=whitelist)

    # 增量筛选 + 落库（date/pages 留空，preview_urls 用列表页封面）
    existing = {r[0] for r in conn.execute("SELECT id FROM albums")}
    new = select_new(albums, existing)
    if not new:
        print(f"  [sync_meta] board {classid} page {page} 无新增（首个 pid 已在库中或页为空，撞停）",
              file=sys.stderr)
        return 0
    n = upsert_albums(conn, new)
    print(f"  [sync_meta] board {classid} page {page}: 解析{len(albums)}套 / 新增{len(new)}套 落库{n}行",
          file=sys.stderr)
    return n


def sync_board(conn: sqlite3.Connection, classid: int, photos_dir: str,
               f_list: object = None) -> int:
    """从最新页起逐页增量同步一个板块，某页无新增即停（更老页已在库）。

    首次追平一个落后很久的库会翻多页；日常只翻 1 页。

    Args:
        conn: 已初始化的 SQLite 连接。
        classid: 板块号（1=COS）。
        photos_dir: photos/ 根目录（白名单）。
        f_list: 可选，列表页抓取函数 f(page)->html，测试注入用。

    Returns:
        该板块总入库记录数。
    """
    total = 0
    page = 0
    while True:
        n = sync_meta(conn, page, photos_dir, classid=classid, f_list=f_list)
        if n == 0:
            return total
        total += n
        page += 1

