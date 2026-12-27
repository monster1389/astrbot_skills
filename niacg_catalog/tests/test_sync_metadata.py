"""sync_metadata：列表页解析 / 增量筛选 / 落库（fixture 为真实卡片块 tests/fixtures/sample_page.html）。"""
import pytest

from conftest import FIXTURES_DIR
from migrate import init_db
from sync_metadata import insert_albums, parse_list_page, select_new, sync_meta

PAGE = (FIXTURES_DIR / "sample_page.html").read_text(encoding="utf-8")


def test_parse_list_page_fields_from_real_cards():
    albums = parse_list_page(PAGE, classid=1)
    assert len(albums) == 2
    a = albums[0]
    assert (a.pid, a.classid) == (149343, 1)
    assert a.title == "DJAWA Photo Luniie (\ub8e8\ub2c8) - Swimming Lessons Sunna"
    assert a.spicy == "擦边"  # tags=绝区零,化妆,泳装,sunna：泳装=擦边，无荤 tag


def test_parse_list_page_placeholder_tag_is_unclassified():
    block = ('<div class="col-xs-6 col-sm-4 col-md-3 col-lg-3 list-col col-xl-2">'
             '<a href="/moehome-1-78888.html" title="T"></a><div class="tag">无</div></div>')
    assert parse_list_page(block)[0].spicy == "未分类"


def test_parse_list_page_card_without_title_raises():
    block = ('<div class="col-xs-6 col-sm-4 col-md-3 col-lg-3 list-col col-xl-2">'
             '<a href="/moehome-1-1.html"></a></div>')
    with pytest.raises(ValueError, match="title"):
        parse_list_page(block)


def test_select_new_stops_at_first_existing_pid():
    albums = parse_list_page(PAGE)
    assert [a.pid for a in select_new(albums, {albums[1].pid})] == [albums[0].pid]
    assert len(select_new(albums, set())) == 2
    assert select_new(albums, {a.pid for a in albums}) == []


def test_insert_albums_updates_existing_but_keeps_pushed_at(tmp_path):
    conn = init_db(str(tmp_path / "t.db"))
    albums = parse_list_page(PAGE)
    insert_albums(conn, albums)
    conn.execute("UPDATE albums SET pushed_at='2026-01-01 00:00:00' WHERE id=?", (albums[0].pid,))
    albums[0].title = "NEW_TITLE"
    insert_albums(conn, albums)
    assert conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0] == 2
    assert conn.execute("SELECT title,pushed_at FROM albums WHERE id=?", (albums[0].pid,)).fetchone() == (
        "NEW_TITLE", "2026-01-01 00:00:00")


def test_sync_meta_persists_new_albums(tmp_path):
    conn = init_db(str(tmp_path / "t.db"))
    assert sync_meta(conn, page=0, f_list=lambda page: PAGE) == 2
    assert conn.execute("SELECT spicy,pushed_at FROM albums WHERE id=149343").fetchone() == ("擦边", None)
