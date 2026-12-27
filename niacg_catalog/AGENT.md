# niacg_catalog — Agent 上下文

> 本文档面向维护此项目的 agent（Amadeus 红莉栖），记录**项目背景、环境约束、编码规范与决策**。
> 可复现的技术链路（搜索→下载→验货）见 `REPRODUCE.md`；当前功能定稿见 `design.md`，本文档不重复。

---

## 1. 项目定位

niacg.com（次元 niacg）免费图集采集项目。目标：**真人私拍 / 荤向 / 免费 / 非AI，亚洲向为主**。
独立项目根：`/AstrBot/data/skills/niacg_catalog/`（不放在会话工作区）。

## 2. 目录结构

```
niacg_catalog/
├── AGENT.md         # 本文档（项目背景/环境/编码规范/决策）
├── SKILL.md         # 技能入口（触发词 + LLM 编排步骤）
├── config.json      # boards / max_count / 代理端口（无密钥，入库）
├── design.md        # 功能设计定稿（推模式 workflow）
├── requirements.txt # 依赖声明（唯一依赖清单，见 §3）
├── .gitignore       # 忽略 runtime 产物，见 §4
├── docs/
│   └── REPRODUCE.md # 可复现链路（搜索→下载→验货）
├── scripts/
│   └── niacg_catalog/
│       ├── push_album.py         # 唯一入口：同步 → 挑选 → 下载 → manifest / --done
│       ├── net.py                # 唯一 HTTP 出口（专用代理端口 + 403/超时换端口）
│       ├── album_images.py       # 整套主图 URL 提取与下载（缺图即报错）
│       ├── migrate.py            # 建库/建表
│       ├── sync_metadata.py      # 列表页增量抓取并落库
│       ├── spicy_tags.json       # 荤素 tag 映射表（配置）
│       └── spicy.py              # 分级查表逻辑（荤优先）
├── catalog/
│   ├── niacg.db      # SQLite 主库（albums: id/classid/title/spicy/pushed_at）
│   └── archive/      # 旧版完整库，仅留存，不参与任何逻辑（gitignore）
└── tmp/              # 推送中转目录（发完即清，gitignore）
```

## 3. 环境约束

- **所有依赖必须在 `requirements.txt` 声明**。运行环境以 `requirements.txt` 为准，任何脚本不得凭空引入未声明的第三方库。
- **新增依赖流程：先在 `requirements.txt` 追加声明，再执行 `pip install`**——「先声明、后安装」，保证环境可复现、可追溯，防止依赖进代码却不进清单。
- 依赖**建议锁定版本**（如 `httpx==0.28.1`），避免上游变更破坏链路。
- 运行环境为 Linux 容器，直连 niacg 超时，出网一律经 `net.http_get`，走 `config.json` 的专用代理端口（`172.17.0.1:7901/7902`，宿主机 mihomo 的 niacg 专用 listener，7901=iKuuu 香港默认、7902=赔钱机场新加坡兜底，与全局代理切换无关；改动在 `~/.config/mihomo/config.yaml` 末尾 `niacg begin/end` 注释块内，含回滚说明）。
- 请求必须带完整 Chrome UA + `Referer: https://www.niacg.com/`，短 UA 会 403。

## 4. 编码规范（硬性要求）

- **无兜底**：不写掩盖错误的兜底逻辑——禁止空 `try/except` 吞异常、禁止「出错也返回默认值继续跑」的防呆代码。真实失败应当**显式抛出 / 明确报错**，宁可失败也不要静默出错、装作无事发生。
- **高度复用**：重复逻辑抽成公共函数/模块，**不复制粘贴**、不出现「改一处忘一处」的散落逻辑。
- **解耦**：职责单一、边界清晰。脚本是执行层，**无发送/删除能力**；发送、删临时文件等由编排层（agent）负责。建库与抓取分离、分级与流程分离。
- **语言与文档**：注释、docstring、日志均用**中文**；Docstring 采用 **Google style**（模块/函数/类都写）。
- **类型注解**：所有函数签名必须带**完整类型注解**（参数类型 + 返回类型），如 `def collect_urls(classid: int, pid: int) -> list[str]:`。
- **测试**：核心逻辑（纯逻辑类，如分级、入参解析、抽样、SQL 构造）必须有 **pytest 覆盖**；沾 IO 的部分用 REPRODUCE.md 的复现命令当活体集成测试。

## 5. 内容分级规则（荤素四档）

- 查表：`spicy_tags.json`，四档 **荤 / 擦边 / 素 / 未分类**
- 判定规则：**荤优先**——任一荤 tag 命中即荤档，其次擦边；表外 tag 不影响档位，没有任何荤/擦边 tag 即为素
- 剔除「无」占位符后没有任何 tag → **未分类**（数据缺失 ≠ 真素）
- 分级（`spicy`）仅作卡片标题标注，**不参与「推不推」判定**；旧行的 `spicy` 已固化，改 JSON 只影响之后新同步的套
- 数据库 `spicy` 列为**字符串**（"荤"/"擦边"/"素"/"未分类"），非整数

## 6. 临时文件规范

- 推送用的图片只落在 `tmp/{id}/`，**发完即删**（`--done` 删对应套目录，下次运行开头清空残留）；不再归档到 `photos/`。
- 旧脚本污染说明：相关推荐位杂图曾被当主图，新链路正则（只匹配 boom/tu 主图路径）已规避。

## 7. SQLite 主库方案（已拍板，已落地）

- **SQLite 为主库**，JSON/md 降级为导出物
- 存**元数据清单**（`albums` 表：id/classid/title/spicy/pushed_at），全 COS 板 ≈1.9 万行，约 1 MB
- **图片本体不进库**：下载到 `tmp/` 发完即清
- 状态机（推模式）：`pushed_at` 非空 = 已推送；旧版完整库（含 pdfed/tags 等）在 `catalog/archive/niacg_legacy.db`，不计入新逻辑
- COS 板规模（2026-08-29 实测）：280 页 × 60 套/页 ≈ **1.67 万套**、百万张图、几百 GB~1TB 级——**只拉清单可全量，图片必须按需增量**
- 详情页**无**浏览量/点赞/评分（`video-views` 被模板注释，全站零热度数据）——schema 已砍掉这三个虚字段

## 8. 文档分工

| 文件 | 承载内容 |
|---|---|
| `design.md` | 功能 workflow 定稿、脚本分工、红线 |
| `docs/REPRODUCE.md` | 纯可复现技术链路（搜索→下载→验货）、已知坑 |
| `AGENT.md` | 项目背景 / 环境约束 / 编码规范 / 决策记录 / 归档规范 |

文件名一律**大写**（`AGENT.md` / `REPRODUCE.md`）；`AGENT.md`、`requirements.txt`、`.gitignore` 位于项目根目录。

## 9. 决策记录（tool-nut 拍板）

| 日期 | 决策 |
|---|---|
| 08-28 | scripts 按用途分包，探路脚本不保留，文件名说明用途 |
| 08-28 | photos 按「模特→套」整理，可重建 zip 全删 |
| 08-28 | 荤素分级、映射表先写、不扫全量、荤优先 |
| 08-28 | 清单脚本先测后进工作区 |
| 08-28 | SQLite 为主库，JSON/md 降级为导出物 |
| 08-28 | 项目迁移至 `/AstrBot/data/niacg_catalog/` |
| 08-29 | 链路文档只写可复现内容，项目背景归 AGENT.md |
| 08-30 | 发送不判荤素；`pdfed`=看过没、`pulled`=看过整套没；存量 photos 全部初始化 0 |
| 08-30 | `spicy` 改字符串四档；`selected` 作废；建库建表拆到 `migrate.py` |
| 08-30 | 增量同步「撞到已有 id 即停」；建库/抓取分离 |
| 08-30 | 归档两级 photos/{模特}/{套名}/；unclassified 兜底；下载器并发（--concurrency） |
| 08-31 | preview_batch.pid 改名 album_id（指向 albums.id）；排序键统一为 id 升序 |
| 08-31 | 发图按套分组（image_sender）；SKILL 补模型传参/占位符/发图契约 |
| 08-31 | spicy 列表页即算（`_parse_album` 调 `classify_str`）；「无」占位→未分类；白名单补露穴/大乳晕/阿黑顏(繁)；存量 12965 行回填（`backfill_spicy.py`，只改 spicy 列），`catalog/niacg.db.bak_20260831` 备份 |
| 12-27 | 改为**推模式**：每次推 N 套（默认 1、上限 config.max_count）、最新优先、整套发、每卡 ≤ 40 张（merge_send_images）；删预览 PDF / 下载器 / 详情页补全 / preview_batch；新增 `pushed_at`；触发词必须含 niacg；失败只报因，禁止改脚本/配置 |
| 12-27 | 专用代理端口（mihomo listeners → 隐藏 select 组 + provider filter），net.py 403/超时换端口；merge_sender 插件补 cron 事件的 bot/uin 解析 |
| 12-27 | 精简：库缩为 `albums(id,classid,title,spicy,pushed_at)`，旧完整库归档到 `catalog/archive/`（旧 `pdfed` 480 套不继承）；删模特白名单/model/tags 等死代码，卡片标题改 `{套名} \| {荤素}`；`spicy.classify` 合并为单函数；下载 12 线程；代理端口收敛为 7901 iKuuu 香港（默认）+ 7902 赔钱机场新加坡 hy2（兜底），实测赔钱机场日本节点访问站点 403、HKT TLS 失败 |

## 10. 工作流程规范

- **先测后进**：脚本先在 /tmp 等临时位置跑通验证，再归档进 `scripts/`
- **来源标注**：社区/官方结论标来源；自推导结论标「推测：」
- **红线**：含违法内容（乱伦/裸贷/盗摄，如铁手叫兽系列）一律不碰
- **token 纪律**：图片不整包塞上下文，走 元数据(file/identify)→缩略图→抽样→脚本闭环 四档方案
- **先问后干**：遇到不清楚的**优先问 tool-nut 拍板**，不要自己闷头框框干

## 11. 当前状态（2026-12-27）

- 推模式已落地：`push_album.py` 为唯一入口；列表页已追平（albums 19305 行，首次运行补抓约 43 页）
- `spicy.py` + `spicy_tags.json` 分级仅用于卡片标题（`{套名} | {荤素}`）
- 旧版 `photos/`、`pdf/` 已于 12-27 清理；旧完整库在 `catalog/archive/niacg_legacy.db`（仅留存，确认稳定后可删）
- 定时任务（`future_task`）由用户自行创建，备注模板见 SKILL.md
