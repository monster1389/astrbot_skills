"""sync_board：从最新页起逐页增量同步，某页无新增即停（注入假列表页，不打网络）。"""

from migrate import init_db
from sync_metadata import sync_board

CARD = ('<div class="col-xs-6 col-sm-4 col-md-3 col-lg-3 list-col col-xl-2">'
        '<a href="/moehome-{classid}-{pid}.html" title="T{pid}">'
        '<img data-src="https://boom.xunge.cyou/slthh/2026/08/26/1/0_{pid}.webp"></a></div>')


def _page(classid: int, *pids: int) -> str:
    return "".join(CARD.format(classid=classid, pid=p) for p in pids)


def test_sync_board_walks_pages_until_known_or_empty(tmp_path):
    conn = init_db(str(tmp_path / "t.db"))
    conn.execute("INSERT INTO albums (id,classid,title,spicy) VALUES (100,3,'known','素')")
    conn.commit()
    pages = {0: _page(3, 400, 300), 1: _page(3, 200), 2: _page(3, 100)}  # 第 3 页首个即已知 → 停
    fetched: list[int] = []

    def f_list(page: int) -> str:
        fetched.append(page)
        return pages[page]

    assert sync_board(conn, 3, f_list=f_list) == 3
    assert fetched == [0, 1, 2]
    rows = conn.execute("SELECT id,classid FROM albums WHERE id!=100 ORDER BY id").fetchall()
    assert rows == [(200, 3), (300, 3), (400, 3)]


def test_sync_board_stops_on_empty_page(tmp_path):
    conn = init_db(str(tmp_path / "t.db"))
    pages = {0: _page(1, 9, 8), 1: ""}
    assert sync_board(conn, 1, f_list=lambda p: pages[p]) == 2
