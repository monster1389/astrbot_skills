"""migrate.init_db：建表结构与主键。"""
from migrate import init_db


def test_init_db_creates_minimal_albums_table(tmp_path):
    conn = init_db(str(tmp_path / "t.db"))
    cols = {r[1]: (r[2], r[3], r[5]) for r in conn.execute("PRAGMA table_info('albums')")}  # 类型, notnull, pk
    assert cols == {
        "id": ("INTEGER", 0, 1),
        "classid": ("INTEGER", 1, 0),
        "title": ("TEXT", 1, 0),
        "spicy": ("TEXT", 1, 0),
        "pushed_at": ("TEXT", 0, 0),
    }
    conn.close()


def test_init_db_is_idempotent_and_keeps_data(tmp_path):
    path = str(tmp_path / "t.db")
    conn = init_db(path)
    conn.execute("INSERT INTO albums (id,classid,title,spicy) VALUES (1,1,'t','素')")
    conn.commit()
    conn.close()
    conn = init_db(path)
    assert conn.execute("SELECT id,pushed_at FROM albums").fetchall() == [(1, None)]
    conn.close()
