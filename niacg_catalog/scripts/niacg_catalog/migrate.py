"""migrate — 建库/建表。

只负责数据库结构，与拉取、下载分离（AGENT.md §4 解耦原则）。
"""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS albums (
    id        INTEGER PRIMARY KEY,  -- 站内 pid
    classid   INTEGER NOT NULL,     -- 1=COS 板，4=套图板
    title     TEXT NOT NULL,
    spicy     TEXT NOT NULL,        -- 荤/擦边/素/未分类
    pushed_at TEXT                  -- NULL=未推送 / 推送成功时间
);
"""


def init_db(db_path: str) -> sqlite3.Connection:
    """创建/打开主库并确保 `albums` 表存在。

    Args:
        db_path: SQLite 数据库文件路径。

    Returns:
        已建表的连接对象。
    """
    conn = sqlite3.connect(db_path)
    conn.execute(SCHEMA)
    conn.commit()
    return conn
