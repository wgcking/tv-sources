# -*- coding: utf-8 -*-
"""云端采集：拉取公开上游 m3u/txt → 静态规则过滤 → 同名合并去重 → 产出 live.m3u（+ live.json 存档）。

设计要点：
- 仅用标准库，GitHub Actions 标准 runner 无需 pip 安装依赖。
- 云端 runner 在海外，不做硬探活剔除；只剔已知死域/非流类型/噪声成人购物广播类，
  可达性由 App 端上后台探活兜底，避免误杀国内内网线路导致丢台。
- 产出 m3u 供 App 远程订阅拉取；live.json 仅作存档，端上当前不消费远程 JSON。
"""
import json
import re
import ssl
import sys
import urllib.request
import concurrent.futures as cf
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rules  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT / "sources.json"
OUT_DIR = ROOT / "output"
MAX_LINES_PER_CHANNEL = 5
TIMEOUT_SEC = 20
RETRY = 1
UA = {"User-Agent": "okHttp/3.12.0"}

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE


def fetch(url: str) -> str:
    last = None
    for _ in range(RETRY + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC, context=_SSL_CTX) as r:
                return r.read().decode("utf-8-sig", errors="ignore").lstrip("﻿")
        except Exception as e:  # 单源超时/网络异常重试一次，仍失败向上抛
            last = e
    raise last


def _attr(line: str, key: str):
    m = re.search(rf'{key}\s*=\s*"([^"]*)"', line)
    return m.group(1) if m and m.group(1) else None


def _clean_url(u: str) -> str:
    return u.strip().lstrip(",").strip()


def parse(text: str):
    """产出 (name, group, referer, url) 列表，兼容 m3u 与 name#/name,url 文本。"""
    text = text.lstrip("﻿")
    out = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return out
    is_m3u = lines[0].lower().startswith("#extm3u")
    last = None  # 上一条 EXTINF 信息，供同一名下连续多线路沿用
    for line in lines:
        if is_m3u:
            if line.upper().startswith("#EXTINF"):
                group = _attr(line, "group-title") or ""
                referer = _attr(line, "http-referer") or _attr(line, "referer")
                tvg = _attr(line, "tvg-name") or _attr(line, "tvg-id")
                comma = line.split(",", 1)
                after = comma[1].strip() if len(comma) > 1 else ""
                name = after or (tvg or "")
                last = (name, group, referer)
            elif line.startswith("#"):
                continue
            else:
                name, group, referer = last or (line.rsplit("/", 1)[-1], "", None)
                for u in line.split("#"):
                    u = _clean_url(u)
                    if u:
                        out.append((name, group, referer, u))
        else:
            sep = "#" if "#" in line else ("," if "," in line else None)
            if not sep:
                continue
            parts = line.split(sep, 1)
            if len(parts) != 2:
                continue
            for u in parts[1].split("#"):
                u = _clean_url(u)
                if u:
                    out.append((parts[0].strip(), "", None, u))
    return out


def esc_attr(s: str) -> str:
    return (s or "").replace('"', "'").replace("\n", " ").strip()


def main():
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))["sources"]
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    channels = {}  # norm_key -> dict
    stats = {"ok": 0, "fail": 0, "raw": 0, "dropped_url": 0, "dropped_name": 0}
    url_cat = {"scheme": 0, "dead": 0, "nonstream": 0, "shop": 0, "foreign": 0}
    source_status = []

    def junk_cat(url):
        l = url.lower()
        if not rules.STREAM_SCHEME.match(url):
            return "scheme"
        if any(x in l for x in rules.KNOWN_DEAD):
            return "dead"
        if any(x in l for x in rules.NON_STREAM_MARKERS):
            return "nonstream"
        if any(x in l for x in rules.SHOPPING_URL_MARKERS):
            return "shop"
        if any(x in l for x in rules.FOREIGN_STREAM_MARKERS):
            return "foreign"
        return None

    def work(src):
        try:
            text = fetch(src["url"])
            return src, parse(text), None
        except Exception as e:  # 单源失败不中断整体
            return src, [], f"{type(e).__name__}: {e}"

    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for src, entries, err in ex.map(work, sources):
            if err:
                stats["fail"] += 1
                source_status.append(f"  FAIL {src['name']}: {err}")
                continue
            stats["ok"] += 1
            source_status.append(f"  OK   {src['name']}: {len(entries)} 条")
            for raw_name, group, referer, url in entries:
                stats["raw"] += 1
                cat = junk_cat(url)
                if cat:
                    stats["dropped_url"] += 1
                    url_cat[cat] += 1
                    continue
                name = rules.trad2sim(rules.clean_name(raw_name))
                if rules.invalid_name(name) or not name:
                    stats["dropped_name"] += 1
                    continue
                if rules.junk_name(name):
                    stats["dropped_name"] += 1
                    continue
                if rules.junk_group(group):
                    stats["dropped_name"] += 1
                    continue
                key = rules.norm_key(name)
                slot = channels.setdefault(key, {
                    "name": name, "group": group or "未分组",
                    "urls": [], "referer": referer,
                })
                # 简体展示名优先
                if rules.trad2sim(slot["name"]) != slot["name"] and rules.trad2sim(name) == name:
                    slot["name"] = name
                if url not in slot["urls"]:
                    slot["urls"].append(url)
                if not slot["referer"] and referer:
                    slot["referer"] = referer

    # 每台线路上限
    for slot in channels.values():
        slot["urls"] = slot["urls"][:MAX_LINES_PER_CHANNEL]

    ordered = sorted(channels.values(), key=lambda c: (c["group"], c["name"]))

    # ---- 产出 m3u（App 远程订阅消费）----
    m3u = ["#EXTM3U"]
    for c in ordered:
        inf = f'-1 tvg-name="{esc_attr(c["name"])}" group-title="{esc_attr(c["group"])}"'
        if c["referer"]:
            inf += f' http-referer="{esc_attr(c["referer"])}"'
        m3u.append(f"#EXTINF:{inf},{c['name']}")
        m3u.extend(c["urls"])
    (OUT_DIR / "live.m3u").write_text("\n".join(m3u) + "\n", encoding="utf-8")

    # ---- 产出 JSON（存档，端上当前不消费远程 JSON）----
    json_doc = {"channels": [
        {
            "name": c["name"],
            "region": c["group"],
            "urls": c["urls"],
            **({"headers": {"Referer": c["referer"]}} if c["referer"] else {}),
        }
        for c in ordered
    ]}
    (OUT_DIR / "live.json").write_text(
        json.dumps(json_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    total_urls = sum(len(c["urls"]) for c in ordered)
    print("== 上游状态 ==")
    print("\n".join(source_status))
    print("== 统计 ==")
    print(f"上游成功 {stats['ok']} / 失败 {stats['fail']}")
    print(f"原始条目 {stats['raw']}，剔非流/死域 {stats['dropped_url']}，剔噪声/成人/购物 {stats['dropped_name']}")
    print("URL 剔类:", url_cat)
    print(f"产出 {len(ordered)} 台 / {total_urls} 线 -> output/live.m3u, output/live.json")


if __name__ == "__main__":
    main()
