#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy 产物自动上传到 GitHub。

用法:
    python auto_upload.py init            # 写入 remote（需先配置 PAT）
    python auto_upload.py once            # 立即同步一次
    python auto_upload.py watch [秒数]    # 常驻监听，默认 300 秒
    python auto_upload.py status          # 查看当前状态

PAT 配置（二选一，优先环境变量）:
    1) 环境变量 GITHUB_PAT
    2) 同目录 .tokens/github_pat 文件（已加入 .gitignore）

仓库: https://github.com/zhlxqqq/workbuddy-outputs
"""
import os
import sys
import time
import subprocess
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent
TOKEN_FILE = ROOT / ".tokens" / "github_pat"
REPO = "zhlxqqq/workbuddy-outputs"
BRANCH = "main"
REMOTE = "origin"


def run(cmd, check=True, capture=True):
    """在 ROOT 下执行命令。"""
    p = subprocess.run(
        cmd, cwd=str(ROOT), shell=True,
        text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )
    out = (p.stdout or "").strip() if capture else ""
    if check and p.returncode != 0:
        raise RuntimeError(f"命令失败: {cmd}\n{out}")
    return p.returncode, out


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


def ensure_init():
    if not (ROOT / ".git").exists():
        run("git init -q")
        run(f'git config user.name "zhlxqqq"')
        run(f'git config user.email "282519193@qq.com"')
        run(f"git checkout -q -b {BRANCH}")


def set_remote():
    tok = get_token()
    if not tok:
        print("[错误] 未找到 PAT。请设置环境变量 GITHUB_PAT 或写入 .tokens/github_pat")
        return 1
    url = f"https://{tok}@github.com/{REPO}.git"
    code, out = run(f'git remote remove {REMOTE}', check=False)
    code, out = run(f'git remote add {REMOTE} "{url}"', check=False)
    if code != 0:
        print(f"[错误] 设置 remote 失败:\n{out}")
        return 1
    print(f"[OK] remote 已设置 -> https://github.com/{REPO} (PAT: {masked(tok)})")
    return 0


def sync_once():
    ensure_init()
    tok = get_token()
    if not tok:
        print("[错误] 未找到 PAT，跳过上传。")
        return 1

    # 确认 remote 带 token（兼容用户手动改过的情况）
    _, cur = run(f'git remote get-url {REMOTE}', check=False)
    if not cur or "@github.com" not in cur:
        rc = set_remote()
        if rc != 0:
            return rc

    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _, status = run("git status --porcelain", check=False)
    if not status:
        print(f"[{ts}] 无变更，跳过。")
        return 0

    run("git add -A")
    msg = f"chore: auto-sync artifacts {ts}"
    _, out = run(f'git commit -m "{msg}"', check=False)
    if out and "nothing to commit" in out:
        print(f"[{ts}] 无可提交内容。")
        return 0

    code, out = run(f"git push -u {REMOTE} {BRANCH}", check=False)
    if code != 0:
        print(f"[{ts}] 推送失败:\n{out}")
        return 1
    print(f"[{ts}] 已上传 {len(status.splitlines())} 个文件变更。")
    return 0


def show_status():
    ensure_init()
    _, branch = run("git branch --show-current", check=False)
    _, remote = run(f"git remote get-url {REMOTE}", check=False)
    if remote and "@github.com" in remote:
        remote = remote.split("@github.com")[-1].replace(":", "/", 1)
        remote = "https://github.com/" + remote
    _, changes = run("git status --short", check=False)
    tok = get_token()
    print(f"分支   : {branch or '(未创建)'}")
    print(f"远端   : {remote or '(未设置)'}")
    print(f"PAT    : {masked(tok)}")
    print(f"变更数 : {len(changes.splitlines()) if changes else 0}")
    print(f"工作区 : {ROOT}")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 0
    cmd = sys.argv[1].lower()
    if cmd == "init":
        ensure_init()
        return set_remote()
    if cmd == "once":
        return sync_once()
    if cmd == "status":
        show_status()
        return 0
    if cmd == "watch":
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 300
        print(f"启动监听，间隔 {interval} 秒。Ctrl+C 停止。")
        while True:
            try:
                sync_once()
            except Exception as e:
                print(f"[异常] {e}")
            time.sleep(interval)
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
