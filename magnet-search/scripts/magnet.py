#!/usr/bin/env python3
"""bt4g 磁力搜索 —— 走 RSS 接口，绕过 Cloudflare。

用法:
    python3 magnet.py 关键词 [条数]           # 默认写入 txt，stdout 只打印路径
    python3 magnet.py 关键词 [条数] --stdout   # 直接把 magnet 打到 stdout
    python3 magnet.py 关键词 [条数] --out 路径 # 指定输出文件

示例:
    python3 magnet.py ubuntu 5
    python3 magnet.py 前拍 12
    python3 magnet.py 蘿莉 15 --stdout

输出:
    默认写入 /tmp/magnet_<关键词>_<条数>.txt，一行一条 magnet，
    空行分隔；stdout 只输出该文件路径，不打印内容。

代理:
    默认走宿主机代理 http://172.17.0.1:7890（本容器无默认路由，必须走）。
    覆盖: PROXY=http://其他:端口
    强制直连: PROXY=

注意:
    简中关键词常被站点过滤返回空结果，换繁体或英文即可。
    退出码 2 表示无结果，3 表示请求失败。
"""
import os
import re
import sys
import html
import urllib.parse
import urllib.request

RSS = "https://bt4g.org/search?q={}&page=rss"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
DEFAULT_PROXY = "http://172.17.0.1:7890"


def fetch(keyword, timeout=30):
    # PROXY 环境变量优先；未设置时用默认代理；设为空串则强制直连
    proxy = os.environ["PROXY"] if "PROXY" in os.environ else DEFAULT_PROXY
    proxy = proxy or None
    handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy else []
    opener = urllib.request.build_opener(*handlers)
    opener.addheaders = [("User-Agent", UA)]
    url = RSS.format(urllib.parse.quote(keyword))
    with opener.open(url, timeout=timeout) as r:
        return html.unescape(r.read().decode("utf-8", "replace"))


def parse(text):
    """返回 [(infohash, magnet), ...]，保持站点原始顺序。"""
    out = []
    for block in re.findall(r"<item>(.*?)</item>", text, re.S):
        m = re.search(r"<link>(.*?)</link>", block, re.S)
        if not m:
            continue
        magnet = html.unescape(m.group(1)).strip()
        h = re.search(r"btih:([A-Za-z0-9]{32,40})", magnet)
        out.append((h.group(1) if h else "", magnet))
    return out


def safe_name(keyword):
    """把关键词压成可用作文件名的片段。"""
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]", "_", keyword)
    return (cleaned[:40] or "result").strip("_") or "result"


def main():
    argv = sys.argv[1:]
    if not argv:
        print(__doc__.strip())
        return 1

    # 解析 --out 路径
    out_path = None
    if "--out" in argv:
        idx = argv.index("--out")
        if idx + 1 >= len(argv):
            print("--out 需要一个路径参数", file=sys.stderr)
            return 1
        out_path = argv[idx + 1]
        argv = argv[:idx] + argv[idx + 2:]

    to_stdout = "--stdout" in argv
    positional = [a for a in argv if not a.startswith("-")]

    if not positional:
        print(__doc__.strip())
        return 1

    keyword = positional[0]
    limit = int(positional[1]) if len(positional) > 1 and positional[1].isdigit() else 15

    try:
        results = parse(fetch(keyword))[:limit]
    except Exception as e:
        print(f"请求失败: {type(e).__name__}: {e}", file=sys.stderr)
        return 3

    if not results:
        print("无结果。简体中文常被过滤，换繁体或英文再试。", file=sys.stderr)
        return 2

    if to_stdout:
        for i, (infohash, magnet) in enumerate(results, 1):
            print(f"{i:02d}  {magnet}")
        return 0

    path = out_path or f"/tmp/magnet_{safe_name(keyword)}_{len(results)}.txt"
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n\n".join(magnet for _, magnet in results))
        f.write("\n")

    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
