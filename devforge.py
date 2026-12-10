#!/usr/bin/env python3
"""DevForge - 自主 AI 软件工程师（可本地运行、可审计）.

用法:
    python devforge.py check
    python devforge.py run --repo ./project --task "修复失败的测试"
    python devforge.py serve --port 8765
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from openai import OpenAI

VERSION = "0.1.0"
MAX_OUTPUT = 12_000          # 单个工具结果回灌给模型的最大字符数
DANGEROUS = ("rm -rf", "git reset --hard", "git clean -fd", "mkfs", ":(){:|:&};:",
             "shutdown", "reboot", "curl | sh", "wget | sh", "> /dev/sd")


# ---------------------------------------------------------------- config ----
class Config:
    def __init__(self) -> None:
        self.base_url = os.environ.get("DEVFORGE_BASE_URL", "https://api.openai.com/v1")
        self.api_key = os.environ.get("DEVFORGE_API_KEY", "")
        self.model = os.environ.get("DEVFORGE_MODEL", "gpt-4o-mini")
        self.max_steps = int(os.environ.get("DEVFORGE_MAX_STEPS", "16"))
        self.allow_dangerous = os.environ.get("DEVFORGE_ALLOW_DANGEROUS") == "1"

    def client(self) -> OpenAI:
        if not self.api_key:
            raise SystemExit("缺少 DEVFORGE_API_KEY，请先按 DEPLOY.md 配置环境变量")
        return OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=120)


# ------------------------------------------------------------- workspace ----
class Workspace:
    """所有文件操作都限制在 root 目录内。"""

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise SystemExit(f"仓库目录不存在: {root}")

    def _resolve(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if not (p == self.root or self.root in p.parents):
            raise PermissionError(f"路径越界，已拒绝: {rel}")
        return p

    def list_files(self, rel: str = ".", depth: int = 2) -> str:
        base = self._resolve(rel)
        rows: list[str] = []
        skip = {".git", "__pycache__", ".venv", "node_modules", "dist", "build"}
        base_depth = len(base.parts)
        for p in sorted(base.rglob("*")):
            if any(part in skip for part in p.relative_to(self.root).parts):
                continue
            if len(p.parts) - base_depth > depth:
                continue
            rows.append(str(p.relative_to(self.root)) + ("/" if p.is_dir() else ""))
            if len(rows) >= 400:
                rows.append("... (truncated)")
                break
        return "\n".join(rows)

    def read_file(self, rel: str, start: int = 1, limit: int = 400) -> str:
        p = self._resolve(rel)
        if not p.is_file():
            raise FileNotFoundError(rel)
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        chunk = lines[start - 1: start - 1 + limit]
        numbered = "\n".join(f"{start + i:>5}| {ln}" for i, ln in enumerate(chunk))
        return numbered

    def write_file(self, rel: str, content: str) -> str:
        p = self._resolve(rel)
        old = p.read_text(encoding="utf-8", errors="replace") if p.exists() else ""
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        diff = list(difflib.unified_diff(
            old.splitlines(), content.splitlines(),
            fromfile=f"a/{rel}", tofile=f"b/{rel}", lineterm=""))
        added = sum(1 for d in diff if d.startswith("+") and not d.startswith("+++"))
        removed = sum(1 for d in diff if d.startswith("-") and not d.startswith("---"))
        return f"已写入 {rel}（+{added} / -{removed} 行）\n" + "\n".join(diff[:80])

    def search(self, pattern: str, glob: str = "*") -> str:
        import re
        rx = re.compile(pattern)
        hits: list[str] = []
        for p in sorted(self.root.rglob(glob)):
            if not p.is_file() or any(x in p.parts for x in (".git", ".venv", "node_modules")):
                continue
            try:
                for i, ln in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if rx.search(ln):
                        hits.append(f"{p.relative_to(self.root)}:{i}: {ln.strip()[:200]}")
                        if len(hits) >= 60:
                            return "\n".join(hits)
            except OSError:
                continue
        return "\n".join(hits) or "(无匹配)"

    def run_shell(self, cmd: str, timeout: int = 180, allow_dangerous: bool = False) -> str:
        if not allow_dangerous and any(d in cmd for d in DANGEROUS):
            return "已拒绝执行：命中破坏性命令黑名单。确认安全后使用 --allow-dangerous。"
        try:
            cp = subprocess.run(cmd, shell=True, cwd=self.root, timeout=timeout,
                                capture_output=True, text=True, env=os.environ.copy())
            out = (cp.stdout or "") + (("\n[stderr]\n" + cp.stderr) if cp.stderr else "")
            return f"exit_code={cp.returncode}\n{out[-MAX_OUTPUT:]}"
        except subprocess.TimeoutExpired:
            return f"命令超时（>{timeout}s）"


# ----------------------------------------------------------------- tools ----
TOOLS = [
    {"type": "function", "function": {
        "name": "list_files",
        "description": "列出仓库中的文件与目录，了解项目结构。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string", "description": "相对路径，默认 ."},
            "depth": {"type": "integer", "description": "递归深度，默认 2"}}}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "读取文本文件，返回带行号的内容。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "start": {"type": "integer", "default": 1},
            "limit": {"type": "integer", "default": 400}},
            "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file",
        "description": "写入整个文件（覆盖），返回统一 diff。",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "search",
        "description": "按正则搜索文件内容。",
        "parameters": {"type": "object", "properties": {
            "pattern": {"type": "string"},
            "glob": {"type": "string", "default": "*"}}, "required": ["pattern"]}}},
    {"type": "function", "function": {
        "name": "run_shell",
        "description": "在仓库根目录执行命令（测试、构建、lint 等），返回退出码与输出。",
        "parameters": {"type": "object", "properties": {
            "cmd": {"type": "string"},
            "timeout": {"type": "integer", "default": 180}}, "required": ["cmd"]}}},
    {"type": "function", "function": {
        "name": "finish",
        "description": "任务完成时调用，提交最终摘要与验证结果。",
        "parameters": {"type": "object", "properties": {
            "summary": {"type": "string"},
            "files": {"type": "array", "items": {"type": "string"}},
            "tests": {"type": "string"}}, "required": ["summary"]}}},
]

SYSTEM = """你是 DevForge，一个严谨的自主软件工程师。
工作方式：
1. 先用 list_files / read_file 理解仓库，不要凭空猜测。
2. 修改前先定位失败原因或目标代码；每次只做最小必要改动。
3. 改完必须用 run_shell 跑测试或构建验证；失败就读报错继续修。
4. 不执行破坏性命令；不读取或输出任何密钥。
5. 完成后调用 finish，给出改了什么、动过哪些文件、测试结果。
目标仓库根目录: {root}
"""


# ------------------------------------------------------------- agent loop ----
class Agent:
    def __init__(self, cfg: Config, repo: str, task: str, dry_run: bool = False) -> None:
        self.cfg = cfg
        self.ws = Workspace(repo)
        self.task = task
        self.dry_run = dry_run
        self.client = cfg.client()
        self.run_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        self.trace_dir = Path.cwd() / "runs" / self.run_id
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.messages: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM.format(root=self.ws.root)},
            {"role": "user", "content": task},
        ]
        self.steps = 0

    def _log(self, obj: dict[str, Any]) -> None:
        with (self.trace_dir / "trace.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, ensure_ascii=False) + "\n")

    def _exec(self, name: str, args: dict[str, Any]) -> str:
        if name == "list_files":
            return self.ws.list_files(args.get("path", "."), int(args.get("depth", 2)))
        if name == "read_file":
            return self.ws.read_file(args["path"], int(args.get("start", 1)), int(args.get("limit", 400)))
        if name == "write_file":
            if self.dry_run:
                return "dry-run：已跳过写入"
            return self.ws.write_file(args["path"], args["content"])
        if name == "search":
            return self.ws.search(args["pattern"], args.get("glob", "*"))
        if name == "run_shell":
            if self.dry_run:
                return "dry-run：已跳过命令执行"
            return self.ws.run_shell(args["cmd"], int(args.get("timeout", 180)),
                                     self.cfg.allow_dangerous)
        return f"未知工具: {name}"

    def run(self) -> dict[str, Any]:
        final: dict[str, Any] | None = None
        while self.steps < self.cfg.max_steps and final is None:
            self.steps += 1
            resp = self.client.chat.completions.create(
                model=self.cfg.model, messages=self.messages, tools=TOOLS,
                tool_choice="auto", temperature=0.2)
            msg = resp.choices[0].message
            self.messages.append(msg.model_dump(exclude_none=True))
            if not msg.tool_calls:
                # 模型直接给文字：视为收尾
                final = {"summary": msg.content or "(无输出)", "files": []}
                self._log({"step": self.steps, "type": "text", "content": msg.content})
                break
            for call in msg.tool_calls:
                name = call.function.name
                try:
                    args = json.loads(call.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                if name == "finish":
                    final = {"summary": args.get("summary", ""),
                             "files": args.get("files", []),
                             "tests": args.get("tests", "")}
                    self.messages.append({"role": "tool", "tool_call_id": call.id,
                                          "content": "已记录，任务结束。"})
                    self._log({"step": self.steps, "type": "finish", **final})
                    break
                self._log({"step": self.steps, "type": "tool", "name": name, "args": args})
                try:
                    result = self._exec(name, args)
                except Exception as exc:  # noqa: BLE001 - 工具错误需要回灌给模型
                    result = f"工具执行失败: {type(exc).__name__}: {exc}"
                self._log({"step": self.steps, "type": "observation", "name": name,
                           "result": result[:2000]})
                self.messages.append({"role": "tool", "tool_call_id": call.id,
                                      "content": result})
        if final is None:
            final = {"summary": f"达到最大步数 {self.cfg.max_steps}，任务未收敛，请检查 trace。",
                     "files": []}
        final["run_id"] = self.run_id
        final["trace"] = str(self.trace_dir / "trace.jsonl")
        final["steps"] = self.steps
        return final


# ------------------------------------------------------------------ serve ----
def build_app(cfg: Config):
    from fastapi import FastAPI
    from fastapi.responses import StreamingResponse
    from pydantic import BaseModel

    app = FastAPI(title="DevForge", version=VERSION)

    class RunReq(BaseModel):
        repo: str
        task: str
        dry_run: bool = False

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "model": cfg.model, "base_url": cfg.base_url}

    @app.post("/api/run")
    def run(req: RunReq) -> StreamingResponse:
        def gen():
            agent = Agent(cfg, req.repo, req.task, req.dry_run)
            yield f"event: plan\ndata: {json.dumps({'run_id': agent.run_id}, ensure_ascii=False)}\n\n"
            result = agent.run()
            yield f"event: final\ndata: {json.dumps(result, ensure_ascii=False)}\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


# -------------------------------------------------------------------- cli ----
def cmd_check(cfg: Config) -> None:
    client = cfg.client()
    print(f"base_url: {cfg.base_url}\nmodel: {cfg.model}")
    r = client.chat.completions.create(
        model=cfg.model, temperature=0,
        messages=[{"role": "user", "content": "回复两个字符：ok"}])
    print("model:", (r.choices[0].message.content or "").strip())


def cmd_run(cfg: Config, args: argparse.Namespace) -> None:
    agent = Agent(cfg, args.repo, args.task, args.dry_run)
    print(f"[devforge] run_id={agent.run_id}\n[devforge] task={args.task}\n")
    result = agent.run()
    print("\n" + "=" * 60)
    print("完成".center(56))
    print("=" * 60)
    print(result.get("summary", ""))
    if result.get("files"):
        print("\n改动文件:")
        for f in result["files"]:
            print(f"  - {f}")
    if result.get("tests"):
        print("\n测试:", result["tests"])
    print(f"\nsteps: {result.get('steps')}\ntrace: {result.get('trace')}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="devforge", description="DevForge 自主 AI 软件工程师")
    p.add_argument("--version", action="version", version=f"devforge {VERSION}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="检查模型配置")

    r = sub.add_parser("run", help="对一个仓库执行任务")
    r.add_argument("--repo", required=True)
    r.add_argument("--task", required=True)
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--max-steps", type=int, default=None)
    r.add_argument("--allow-dangerous", action="store_true")

    s = sub.add_parser("serve", help="启动 HTTP 服务")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)

    args = p.parse_args(argv)
    cfg = Config()
    if getattr(args, "max_steps", None):
        cfg.max_steps = args.max_steps
    if getattr(args, "allow_dangerous", False):
        cfg.allow_dangerous = True

    if args.cmd == "check":
        cmd_check(cfg)
    elif args.cmd == "run":
        cmd_run(cfg, args)
    elif args.cmd == "serve":
        import uvicorn
        uvicorn.run(build_app(cfg), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
