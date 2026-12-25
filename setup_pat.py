#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动配置 GitHub PAT 并重跑产物上传。

用法:
    python setup_pat.py <PAT>          # 直接传入 token
    python setup_pat.py                # 从 GITHUB_PAT 环境变量读取
    echo <PAT> | python setup_pat.py   # 从标准输入读取
    python setup_pat.py --check        # 仅检查当前 PAT 状态并重跑

行为:
    1. 解析 PAT: 命令行参数 > GITHUB_PAT 环境变量 > stdin
    2. 校验格式: classic(ghp_...) / fine-grained(github_pat_...)
    3. 写入 .tokens/github_pat (已 gitignore，收紧文件权限)
    4. 设置 git remote origin 为带 token 的 HTTPS URL
    5. 调用 auto_upload.py once 同步变更
"""
import os
import sys
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOKEN_FILE = ROOT / ".tokens" / "github_pat"
REPO = "zhlxqqq/workbuddy-outputs"
BRANCH = "main"


def run(cmd):
    p = subprocess.run(
        cmd, cwd=str(ROOT), shell=True, text=True,
        encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    return p.returncode, (p.stdout or "").strip()


def masked(tok):
    if not tok:
        return "<空>"
    return tok[:4] + "*" * max(0, len(tok) - 8) + tok[-4:]


def resolve_token(argv):
    # 1) 命令行参数
    for a in argv:
        if a not in ("--check",):
            return a.strip()
    # 2) 环境变量
    tok = os.environ.get("GITHUB_PAT", "").strip()
    if tok:
        return tok
    # 3) 已有 token 文件
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    # 4) 标准输入（非 tty 时）
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    return ""


def validate(tok):
    if not tok:
        return "token 为空"
    if not (tok.startswith("ghp_") or tok.startswith("github_pat_")):
        return "格式异常：GitHub classic 以 ghp_ 开头，fine-grained 以 github_pat_ 开头"
    if len(tok) < 20:
        return "长度异常：token 过短"
    return None


def write_token(tok):
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(tok + "\n", encoding="utf-8")
    try:
        TOKEN_FILE.chmod(stat.S_IRUSR | stat.S_IWUSR)  # 0600
    except OSError:
        # Windows 下 chmod 受限，用 icacls 收紧
        subprocess.run(
            f'icacls "{TOKEN_FILE}" /inheritance:r /grant:r "%USERNAME%:(F)"',
            shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    print(f"[OK] PAT 已写入 {TOKEN_FILE.relative_to(ROOT)} ({masked(tok)})")


def set_remote(tok):
    url = f"https://{tok}@github.com/{REPO}.git"
    run("git remote remove origin")
    code, out = run(f'git remote add origin "{url}"')
    if code != 0:
        print(f"[错误] 设置 remote 失败: {out}")
        return False
    print(f"[OK] remote -> https://github.com/{REPO}")
    return True


def main():
    tok = resolve_token([a for a in sys.argv[1:]])
    err = validate(tok)
    if err:
        print(f"[错误] PAT 不可用: {err}")
        print("获取: https://github.com/settings/tokens (classic, 勾选 repo) 或 fine-grained (Contents: write)")
        print("用法: python setup_pat.py <PAT>  |  set GITHUB_PAT=<PAT> && python setup_pat.py")
        return 1

    write_token(tok)
    if not set_remote(tok):
        return 1

    print("[步骤] 重跑 auto_upload.py once ...")
    code, out = run("python auto_upload.py once")
    print(out)
    return code


if __name__ == "__main__":
    sys.exit(main())
