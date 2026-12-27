"""push_album：挑选 / 分块 / 标题 / --done 标记 / tmp 清理 / --count 超限。"""

import sqlite3

import pytest

from migrate import init_db
from push_album import (card_title, chunk_paths, clear_dir, mark_pushed, parse_args,
                        remove_album_dirs, select_unpushed)


def _conn(tmp_path) -> sqlite3.Connection:
    return init_db(str(tmp_path / "t.db"))


def _add(conn, album_id, classid=1, pdfed=0, pushed_at=None, model="未分类", spicy="素"):
    conn.execute(
        "INSERT INTO albums (id,classid,title,model,spicy,pdfed,pushed_at) VALUES (?,?,?,?,?,?,?)",
        (album_id, classid, f"t{album_id}", model, spicy, pdfed, pushed_at))
    conn.commit()


def test_select_unpushed_newest_first_and_excludes_seen(tmp_path):
    conn = _conn(tmp_path)
    _add(conn, 10)
    _add(conn, 30)
    _add(conn, 20, pdfed=1)                       # 旧版看过：视为已推
    _add(conn, 40, pushed_at="2026-01-01 00:00:00")  # 新版已推
    _add(conn, 50, classid=3)                     # 未启用板块
    assert [a["album_id"] for a in select_unpushed(conn, [1], 5)] == [30, 10]
    assert [a["album_id"] for a in select_unpushed(conn, [1], 1)] == [30]


def test_select_unpushed_merges_enabled_boards_by_id_desc(tmp_path):
    conn = _conn(tmp_path)
    _add(conn, 10, classid=1)
    _add(conn, 20, classid=3)
    _add(conn, 15, classid=4)
    assert [a["album_id"] for a in select_unpushed(conn, [1, 3], 5)] == [20, 10]


def test_chunk_paths_splits_by_size_keeping_order():
    paths = [str(i) for i in range(85)]
    chunks = chunk_paths(paths, 40)
    assert [len(c) for c in chunks] == [40, 40, 5]
    assert sum(chunks, []) == paths
    assert chunk_paths([], 40) == []


def test_card_title_omits_unknown_model():
    assert card_title("A - B", "未分类", "荤") == "A - B | 荤"
    assert card_title("B", "Luniie", "擦边") == "B | Luniie | 擦边"


def test_mark_pushed_sets_timestamp_only_for_given_ids(tmp_path):
    conn = _conn(tmp_path)
    _add(conn, 1)
    _add(conn, 2)
    mark_pushed(conn, [1])
    assert conn.execute("SELECT pushed_at IS NOT NULL FROM albums WHERE id=1").fetchone() == (1,)
    assert conn.execute("SELECT pushed_at FROM albums WHERE id=2").fetchone() == (None,)


def test_mark_pushed_unknown_id_raises_and_writes_nothing(tmp_path):
    conn = _conn(tmp_path)
    _add(conn, 1)
    with pytest.raises(ValueError, match="999"):
        mark_pushed(conn, [1, 999])
    assert conn.execute("SELECT pushed_at FROM albums WHERE id=1").fetchone() == (None,)


def test_clear_dir_empties_and_recreates(tmp_path):
    d = tmp_path / "tmp"
    (d / "1").mkdir(parents=True)
    (d / "1" / "001.jpg").write_bytes(b"x")
    clear_dir(d)
    assert d.is_dir() and list(d.iterdir()) == []
    clear_dir(tmp_path / "fresh")  # 目录不存在也能建
    assert (tmp_path / "fresh").is_dir()


def test_remove_album_dirs_only_removes_given_ids(tmp_path):
    for i in (1, 2):
        (tmp_path / str(i)).mkdir()
        (tmp_path / str(i) / "001.jpg").write_bytes(b"x")
    remove_album_dirs(tmp_path, [1, 99])  # 99 不存在也不报错
    assert not (tmp_path / "1").exists()
    assert (tmp_path / "2" / "001.jpg").exists()


def test_parse_args_count_over_max_exits():
    assert parse_args([], 3).count == 1
    assert parse_args(["--count", "3"], 3).count == 3
    with pytest.raises(SystemExit):
        parse_args(["--count", "4"], 3)
    assert parse_args(["--done", "5", "6"], 3).done == [5, 6]
