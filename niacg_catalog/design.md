# niacg_catalog — 功能设计（推模式）

> 取代旧的「预览 PDF → 用户挑 → 下载」拉模式。技术链路见 `docs/REPRODUCE.md`，项目约束见 `AGENT.md`，LLM 操作步骤见 `SKILL.md`。

## 1. 需求
每次触发推 N 套（默认 1）**从未推过**的 COS 套图，最新优先；整套图以 QQ 合并转发卡片发出（每卡 ≤ 40 张）。无需用户挑选。

## 2. 流程
```
push_album.py --count N
  ├─ 清空 tmp/（上次崩溃残留）
  ├─ sync_board：从最新页逐页拉列表元数据，某页首个 id 已在库即停（板块见 config.json boards）
  ├─ select_unpushed：pushed_at IS NULL AND pdfed=0，id 降序，取 N
  ├─ 每套：collect_urls（阅读页）→ download_album（整套下到 tmp/{id}/，缺图即报错）
  └─ stdout 输出 manifest(JSON)
LLM：逐 chunk merge_send_images → 全部成功后 push_album.py --done ID...
--done：写 pushed_at、删这些套在 tmp/ 下的目录
```

## 3. 状态机
| 字段 | 含义 |
|---|---|
| `pushed_at` | 已推送时间；空 = 未推送 |
| `pdfed` | 旧版「看过」遗留；=1 视为已推送，不再写 |
| `pulled` | 旧版「整套归档」遗留，不再使用 |

## 4. 网络
- 唯一出口 `net.http_get`：完整 Chrome UA + `Referer: https://www.niacg.com/`（短 UA 会 403）。
- 代理：`config.json` 的 `proxy_host` + `proxy_ports`，对应宿主机 mihomo 的 niacg 专用 listener（各指向一个隐藏 select 组，固定一个节点过滤规则）。403 / 传输错误换下一端口，共 2 轮，用尽抛 `ProxyExhaustedError`。
- 与全局代理组完全独立，用户切全局节点不影响本技能。

## 5. 配置 `config.json`
`boards`（默认 `[1]`，COS 板）、`max_count`、`proxy_host`、`proxy_ports`。

## 6. 红线
- 脚本无发送/删除能力；失败只报原因，无兜底，LLM 不得改脚本/配置。
- 含违法内容（乱伦/裸贷/盗摄）一律不碰。
- 荤素分级（`spicy`）仅用于卡片标题标注，不参与「推不推」。
