---
name: niacg_catalog
description: niacg COS 套图推送：每次推 N 套（默认 1，最新优先、从未推过的），整套图以合并转发卡片发给用户。触发词必须含 niacg：「niacg 来一套」「niacg 来 N 套」「niacg 新图」「niacg 再来一套」，或定时任务触发。
---

# niacg_catalog — 套图推送

## 触发
- 触发词**必须含 "niacg"**：`niacg 来一套` / `niacg 来 N 套` / `niacg 新图` / `niacg 再来一套`；定时任务（见下）也触发。
- 单说「来一套 / 新图 / 最新 / 看看」**不触发**。
- 「再来一套」仅在本会话刚跑过本技能时视作续推，否则不触发。
- N 缺省 1；上限见 `config.json` 的 `max_count`（脚本会拒绝超限）。

## 脚本（执行层，无发送/删除能力；唯一入口）
`python3 /AstrBot/data/skills/niacg_catalog/scripts/niacg_catalog/push_album.py`（须在 astrbot 容器内运行）

| 用法 | 作用 |
|---|---|
| `push_album.py --count N` | 增量同步列表页 → 挑 N 套未推送的（id 降序）→ 整套下载到 `tmp/` → stdout 输出 manifest JSON |
| `push_album.py --done ID [ID...]` | 标记这些套已推送，并删除它们在 `tmp/` 下的目录（**没发成功不要调**） |

manifest：`{"albums":[{"album_id","title","model","spicy","chunks":[[图片绝对路径…],…]}]}`，每个 chunk ≤ 40 张，`title` 已是卡片标题。

## 编排步骤（LLM）
1. 运行 `push_album.py --count N`，读 stdout 的 manifest。
2. 对每套的每个 chunk 依次调用 `merge_send_images`：`image_paths=chunk`，`force_merge=true`，`title=该套 title`；一套有多个 chunk 时标题加后缀 `（1/3）`、`（2/3）`……
3. 一套的**所有** chunk 都发送成功后，立即调 `push_album.py --done {album_id}`（多套时每套发完就标记，中途失败不会让已发的套重复推送）。
4. 简短告知用户发了哪几套（标题）。

> 首次运行会补抓历史列表页（约 1 分钟），属正常。

## 失败处理（硬性）
- 脚本非零退出、或 `merge_send_images` 报错：**只把 stderr / 工具报错的原因原样告知用户**。
- **禁止**改脚本、改配置（含 `config.json`、Clash/mihomo）、换端口、重试到成功、绕过流程。不调 `--done`（该套下次仍会被挑中）。

## 定时任务（由用户自行创建，示例 `future_task` 备注）
```
每天 HH:MM 执行：运行 niacg_catalog 的 push_album.py --count 5，按 SKILL.md 把输出的 5 套图用 merge_send_images 逐卡片发给我，每套的所有卡片发成功后立即 --done 该套。失败只告诉我原因，不要自行修复。
```

## 网络
所有出网经 `scripts/niacg_catalog/net.py`：走 `config.json` 里的专用代理端口（宿主机 mihomo 的 niacg 专用 listener，与全局代理切换无关），403/超时自动换下一个端口，全部用尽才报错。

## 状态
`albums.pushed_at`：非空 = 已推送。旧版「看过」（`pdfed=1`）视为已推送。
