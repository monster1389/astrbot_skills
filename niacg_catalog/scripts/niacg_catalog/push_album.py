#!/usr/bin/env python3
"""push_album — niacg 套图「推模式」的唯一入口（脚本无发送能力，发送与 --done 由 LLM 编排）。

用法：
  push_album.py [--count N]   同步增量 → 挑 N 套未推送的 → 整套下到 tmp/ → stdout 输出 manifest(JSON)
  push_album.py --done ID...  把这些套标记已推送，并删掉它们在 tmp/ 下的目录（没发成功就不要调用）

任何一步失败都非零退出并在 stderr 写明原因，无兜底。
"""

from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sqlite3
import sys
from pathlib import Path

from album_images import collect_urls, download_album
from migrate import init_db
from net import PROJECT_ROOT, load_config
from sync_metadata import sync_board

CHUNK_SIZE = 40  # 单张合并转发卡片的图片上限
TMP_DIR = PROJECT_ROOT / "tmp"
DB_PATH = PROJECT_ROOT / "catalog" / "niacg.db"
PHOTOS_DIR = PROJECT_ROOT / "photos"  # 仅供 sync_metadata 的模特白名单扫描
UNCLASSIFIED = "未分类"


def chunk_paths(paths: list[str], size: int = CHUNK_SIZE) -> list[list[str]]:
    """把图片路径按 size 张一组顺序切块。"""
    return [paths[i:i + size] for i in range(0, len(paths), size)]


def select_unpushed(conn: sqlite3.Connection, boards: list[int], count: int) -> list[dict]:
    """挑未推送的套：板块在 boards 内、pushed_at 为空且旧版未看过（pdfed=0），id 降序（最新优先）。

    Args:
        conn: 主库连接。
        boards: 启用的板块号列表。
        count: 要挑的套数。

    Returns:
        每套 {album_id, classid, title, model, spicy}。
    """
    marks = ",".join("?" * len(boards))
    rows = conn.execute(
        f"SELECT id, classid, title, model, spicy FROM albums "
        f"WHERE pushed_at IS NULL AND pdfed = 0 AND classid IN ({marks}) "
        f"ORDER BY id DESC LIMIT ?",
        [*boards, count]).fetchall()
    return [dict(zip(("album_id", "classid", "title", "model", "spicy"), r)) for r in rows]


def card_title(title: str, model: str, spicy: str) -> str:
    """合并转发卡片标题：`{套名} | {模特} | {荤素}`；模特未识别时省略该段。"""
    parts = [title] if model == UNCLASSIFIED else [title, model]
    return " | ".join([*parts, spicy])


def clear_dir(path: Path) -> None:
    """清空并重建目录。"""
    shutil.rmtree(path, ignore_errors=True)
    path.mkdir(parents=True)


def remove_album_dirs(tmp_dir: Path, album_ids: list[int]) -> None:
    """只删这些套在 tmp_dir 下的目录（其余套的图还没发，不能动）。"""
    for album_id in album_ids:
        shutil.rmtree(tmp_dir / str(album_id), ignore_errors=True)


def mark_pushed(conn: sqlite3.Connection, album_ids: list[int]) -> None:
    """把这些套标记为已推送（写入 pushed_at）。

    Raises:
        ValueError: 有 id 不在库中（不写任何记录）。
    """
    marks = ",".join("?" * len(album_ids))
    found = {r[0] for r in conn.execute(f"SELECT id FROM albums WHERE id IN ({marks})", album_ids)}
    missing = sorted(set(album_ids) - found)
    if missing:
        raise ValueError(f"库中不存在这些套: {missing}")
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(f"UPDATE albums SET pushed_at = ? WHERE id IN ({marks})", [now, *album_ids])
    conn.commit()


def build_manifest(conn: sqlite3.Connection, config: dict, count: int, tmp_dir: Path) -> dict:
    """同步增量、挑套、整套下载到 tmp_dir，返回 manifest。

    Raises:
        RuntimeError: 没有可推送的套。
    """
    for classid in config["boards"]:
        sync_board(conn, classid, str(PHOTOS_DIR))
    albums = select_unpushed(conn, config["boards"], count)
    if not albums:
        raise RuntimeError("没有未推送的套")
    items = []
    for a in albums:
        urls = collect_urls(a["classid"], a["album_id"])
        paths = download_album(urls, tmp_dir / str(a["album_id"]))
        items.append({
            "album_id": a["album_id"],
            "title": card_title(a["title"], a["model"], a["spicy"]),
            "model": a["model"],
            "spicy": a["spicy"],
            "chunks": chunk_paths([str(p) for p in paths]),
        })
    return {"albums": items}


def parse_args(argv: list[str], max_count: int) -> argparse.Namespace:
    """解析命令行；--count 超过 max_count 直接报错。"""
    ap = argparse.ArgumentParser(description="niacg 套图推送（同步→挑选→下载到 tmp/ / 标记已推）")
    ap.add_argument("--count", type=int, default=1, help=f"本次推几套（上限 {max_count}）")
    ap.add_argument("--done", type=int, nargs="+", metavar="ID", help="标记这些套已推送并清空 tmp/")
    args = ap.parse_args(argv)
    if args.count < 1 or args.count > max_count:
        ap.error(f"--count 必须在 1~{max_count} 之间")
    return args


def main(argv: list[str]) -> int:
    """入口：返回进程退出码（失败原因写 stderr）。"""
    config = load_config()
    args = parse_args(argv, config["max_count"])
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = init_db(str(DB_PATH))
    try:
        if args.done:
            mark_pushed(conn, args.done)
            remove_album_dirs(TMP_DIR, args.done)
            return 0
        clear_dir(TMP_DIR)  # 清上次崩溃的残留
        print(json.dumps(build_manifest(conn, config, args.count, TMP_DIR), ensure_ascii=False))
        return 0
    except Exception as e:
        print(f"失败: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
