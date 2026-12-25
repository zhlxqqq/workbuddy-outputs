#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过 GitHub Contents API 上传工作区产物（无需 git push，绕过 github.com 主站不通）。

用法:
    python gh_api_upload.py once            # 立即同步一次
    python gh_api_upload.py init             # 仅创建远端仓库
    python gh_api_upload.py status           # 查看认证与仓库状态

PAT 配置（二选一，优先环境变量）:
    1) 环境变量 GITHUB_PAT
    2) .tokens/github_pat 文件（已加入 .gitignore）

生成 PAT（在能打开 github.com 的设备上）:
    https://github.com/settings/tokens  ->  Generate new token (classic)
    勾选 repo 权限 -> 生成后把 token 写入 .tokens/github_pat
"""
import os
import sys
import json
import time
import base64
import fnmatch
import urllib.request
import urllib.error
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent
TOKEN_FILE = ROOT / ".tokens" / "github_pat"
API = "https://api.github.com"
OWNER = "zhlxqqq"
REPO = "workbuddy-outputs"
BRANCH = "main"

# 跳过上传的目录/文件（与 .gitignore 对齐）
EXCLUDE_DIRS = {".git", "__pycache__", ".tokens", ".venv", "venv", "node_modules", ".pytest_cache"}
EXCLUDE_FILES = {"*.pyc", "*.log", ".env", "*.pem", "*.key", "git-credentials", "Thumbs.db", ".DS_Store"}
MAX_BYTES = 99 * 1024 * 1024  # GitHub Contents API 单文件上限 100MB


def get_token():
    tok = os.environ.get("GITHUB_PAT", "").strip()
    if tok:
        return tok
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    return ""


def masked(tok):
    if not tok:
        return "<空>"
    return tok[:4] + "*" * max(0, len(tok) - 8) + tok[-4:]


def api(method, path, data=None, token=None, raw=False):
    tok = token or get_token()
    if not tok:
        raise RuntimeError("未找到 PAT。请设置 GITHUB_PAT 或写入 .tokens/github_pat")
    headers = {
        "Authorization": f"Bearer {tok}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "WorkBuddy-AutoUpload",
    }
    body = json.dumps(data).encode("utf-8") if data is not None else None
    if body:
        headers["Content-Type"] = "application/json"
    last_err = None
    for attempt in range(1, 6):  # 代理偶发 502，重试 5 次
        req = urllib.request.Request(API + path, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                text = r.read().decode("utf-8", "replace")
                return text if raw else (json.loads(text) if text else None)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")
            raise RuntimeError(f"GitHub API {method} {path} -> HTTP {e.code}: {detail[:400]}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last_err = e
            if attempt < 5:
                time.sleep(2 * attempt)
    raise RuntimeError(f"GitHub API {method} {path} 网络失败（重试5次）: {last_err}")


def ensure_repo():
    try:
        api("GET", f"/repos/{OWNER}/{REPO}")
        return "已存在"
    except RuntimeError as e:
        if "HTTP 404" not in str(e):
            raise
    api("POST", "/user/repos", {
        "name": REPO,
        "description": "WorkBuddy 产物自动同步",
        "private": False,
        "auto_init": False,
    })
    return "已创建"


def get_sha(repo_path):
    try:
        d = api("GET", f"/repos/{OWNER}/{REPO}/contents/{repo_path}?ref={BRANCH}")
        return d.get("sha") if isinstance(d, dict) else None
    except RuntimeError as e:
        if "HTTP 404" in str(e):
            return None
        raise


def iter_files():
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        parts = rel.parts
        if any(seg in EXCLUDE_DIRS for seg in parts[:-1]):
            continue
        name = p.name
        if any(fnmatch.fnmatch(name, pat) for pat in EXCLUDE_FILES):
            continue
        size = p.stat().st_size
        if size > MAX_BYTES:
            print(f"  [跳过-过大] {rel} ({size // 1024 // 1024}MB)")
            continue
        yield p, rel.as_posix()


def upload_one(local, repo_path):
    content = base64.b64encode(local.read_bytes()).decode("ascii")
    payload = {
        "message": f"chore: sync {repo_path} @ {datetime.now():%Y-%m-%d %H:%M:%S}",
        "content": content,
        "branch": BRANCH,
    }
    sha = get_sha(repo_path)
    if sha:
        payload["sha"] = sha
    api("PUT", f"/repos/{OWNER}/{REPO}/contents/{repo_path}", payload)


def cmd_init():
    tok = get_token()
    if not tok:
        print("[错误] 未找到 PAT。")
        return 1
    state = ensure_repo()
    print(f"[OK] 仓库 https://github.com/{OWNER}/{REPO} {state} (PAT: {masked(tok)})")
    return 0


def cmd_once():
    tok = get_token()
    if not tok:
        print("[错误] 未找到 PAT，跳过上传。")
        return 1
    ensure_repo()
    ok = 0
    fail = 0
    for local, rel in iter_files():
        try:
            upload_one(local, rel)
            ok += 1
            print(f"  [上传] {rel}")
        except RuntimeError as e:
            fail += 1
            print(f"  [失败] {rel}: {e}")
    print(f"[完成] 成功 {ok}，失败 {fail} -> https://github.com/{OWNER}/{REPO}")
    return 0 if fail == 0 else 1


def cmd_status():
    tok = get_token()
    print(f"PAT     : {masked(tok)}")
    print(f"仓库    : https://github.com/{OWNER}/{REPO}")
    print(f"工作区  : {ROOT}")
    files = list(iter_files())
    print(f"待上传  : {len(files)} 个文件")
    if tok:
        try:
            api("GET", "/user")
            print("认证    : 有效")
        except RuntimeError as e:
            print(f"认证    : 无效 -> {e}")
    else:
        print("认证    : 未配置 PAT")
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 0
    cmd = sys.argv[1].lower()
    if cmd == "init":
        return cmd_init()
    if cmd == "once":
        return cmd_once()
    if cmd == "status":
        return cmd_status()
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
