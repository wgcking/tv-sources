# -*- coding: utf-8 -*-
"""把 output/live.m3u 同步到 Gitee 固定 release 的附件，作为 jsDelivr 之外的国内兜底出口。

设计要点：
- 仅用标准库，GitHub Actions 标准 runner 无需 pip 安装依赖。
- 固定一个 release（默认 tag=v1）：同名附件在 Gitee 不覆盖，每次先删旧同名附件再传新附件。
- Gitee 私人令牌从环境变量 GITEE_TOKEN 读取；未配置时跳过同步并打印日志，不使流程失败。
- 附件固定下载路由：/releases/download/latest/live.m3u（latest 指向该仓库最新 release）。
"""
import json
import os
import ssl
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_FILE = ROOT / "output" / "live.m3u"
ATTACH_NAME = "live.m3u"

OWNER = os.environ.get("GITEE_OWNER", "wgcking")
REPO = os.environ.get("GITEE_REPO", "tv-sources")
RELEASE_TAG = os.environ.get("RELEASE_TAG", "v1")
TOKEN = os.environ.get("GITEE_TOKEN", "").strip()
API = f"https://gitee.com/api/v5/repos/{OWNER}/{REPO}"
TIMEOUT_SEC = 30

_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE


def _request(url: str, method: str = "GET", body: bytes = None,
             headers: dict = None, content_type: str = None):
    h = {"Authorization": f"token {TOKEN}", "User-Agent": "okHttp/3.12.0"}
    if headers:
        h.update(headers)
    if content_type:
        h["Content-Type"] = content_type
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC, context=_SSL_CTX) as r:
        raw = r.read()
        if not raw:
            return None
        return json.loads(raw.decode("utf-8-sig", errors="ignore"))


def get_release():
    releases = _request(f"{API}/releases") or []
    for rel in releases:
        if rel.get("tag_name") == RELEASE_TAG:
            return rel
    return None


def ensure_tag():
    tags = _request(f"{API}/tags") or []
    if any(t.get("name") == RELEASE_TAG for t in tags):
        return
    payload = json.dumps({"tag_name": RELEASE_TAG, "message": "tv-sources release",
                          "refs": "main"}).encode("utf-8")
    _request(f"{API}/tags", method="POST", body=payload,
             content_type="application/json")
    print(f"[gitee] tag {RELEASE_TAG} 已创建")


def ensure_release():
    rel = get_release()
    if rel:
        return rel
    payload = json.dumps({
        "tag_name": RELEASE_TAG, "name": RELEASE_TAG,
        "body": "tv-sources auto-updated playlist", "target_commitish": "main",
    }).encode("utf-8")
    rel = _request(f"{API}/releases", method="POST", body=payload,
                   content_type="application/json")
    print(f"[gitee] release {RELEASE_TAG} 已创建 id={rel.get('id')}")
    return rel


def clear_old_attachments(release_id: int):
    files = _request(f"{API}/releases/{release_id}/attach_files") or []
    for f in files:
        if f.get("name") == ATTACH_NAME:
            _request(f"{API}/releases/{release_id}/attach_files/{f['id']}", method="DELETE")
            print(f"[gitee] 旧附件已删除 id={f['id']} name={f['name']}")


def upload_attachment(release_id: int, data: bytes):
    boundary = "----tv-sync-boundary-7f3a9c"
    parts = []
    parts.append(f"--{boundary}\r\n".encode("utf-8"))
    parts.append(
        f'Content-Disposition: form-data; name="file"; filename="{ATTACH_NAME}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n".encode("utf-8"))
    parts.append(data)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(parts)
    res = _request(f"{API}/releases/{release_id}/attach_files", method="POST",
                   body=body, content_type=f"multipart/form-data; boundary={boundary}")
    print(f"[gitee] 新附件已上传 id={res.get('id')} size={res.get('size')}")
    print(f"[gitee] 下载地址: {res.get('browser_download_url')}")
    return res


def main():
    if not TOKEN:
        print("[gitee] GITEE_TOKEN 未配置，跳过 Gitee 同步（不影响 GitHub 侧产物）")
        return 0
    if not LOCAL_FILE.exists():
        print(f"[gitee] 本地清单不存在: {LOCAL_FILE}，跳过")
        return 0
    data = LOCAL_FILE.read_bytes()
    print(f"[gitee] 待同步 {ATTACH_NAME} {len(data)} 字节 -> {OWNER}/{REPO}@{RELEASE_TAG}")

    ensure_tag()
    rel = ensure_release()
    clear_old_attachments(rel["id"])
    upload_attachment(rel["id"], data)
    print("[gitee] 同步完成")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # 同步失败打印细节，workflow 标红，不抛栈污染日志
        print(f"[gitee] 同步失败: {type(e).__name__}: {e}")
        sys.exit(1)
