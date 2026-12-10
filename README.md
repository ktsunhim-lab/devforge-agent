# 码匠 DevForge · 自主 AI 软件工程师

> 给它一个 Issue、Ticket 或一句自然语言需求，它自己读代码、做规划、改多个文件、跑测试、修失败，最后交出一个可审阅的 PR。

DevForge 是一个**可本地运行、可审计**的自主软件工程 Agent。它不绑定某一家模型：任何 OpenAI 兼容的 Chat Completions 接口（AI Ping、DeepSeek、GLM、Qwen、本地 vLLM 等）都能直接接入。

- 在线演示（交互式工作流模拟）：https://ktsunhim-lab.github.io/devforge-agent/
- 产品说明：[PRODUCT.md](PRODUCT.md)
- 部署教程：[DEPLOY.md](DEPLOY.md)

## 为什么做它

市面上的编码 Agent 大多只做「补全」或「单轮问答」。真实研发任务的难点在于：跨文件修改、命令反馈、失败重试、把改动收敛成一个可 review 的 diff。DevForge 把这条链路做成一个显式的 Agent Loop：

```
理解需求 → 扫描仓库 → 制定计划 → 调用工具(读写/执行/搜索) → 观察结果
        ↑                                              │
        └──────────── 失败则反思、修正、重试 ←──────────┘
                          ↓
                    自检通过 → 生成变更摘要 + PR 描述
```

## 核心能力

| 能力 | 说明 |
|---|---|
| 自主规划 | 先产出可检查的任务清单，再逐步执行，必要时重排计划 |
| 多文件编辑 | `read_file` / `write_file` / `list_files`，所有写操作限制在沙箱目录内 |
| 命令执行 | `run_shell` 运行测试、构建、lint，捕获 stdout/stderr 回灌给模型 |
| 失败自愈 | 测试失败时读取报错，定位文件，重新修改后再次验证 |
| 安全护栏 | 写操作白名单、破坏性命令二次确认、密钥不落盘不出现在上下文、完整操作日志 |
| 可替换模型 | 决策模型与摘要模型可分开配置，用轻量模型压成本 |
| 可审计 | 每一步工具调用与结果写入 `runs/<id>/trace.jsonl` |

## 快速开始（本地）

```bash
git clone https://github.com/ktsunhim-lab/devforge-agent.git
cd devforge-agent
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# 任何 OpenAI 兼容服务均可，这里以 AI Ping 为例
export DEVFORGE_BASE_URL="https://aiping.cn/api/v1"
export DEVFORGE_API_KEY="<你的 Key>"          # 只放在环境变量里
export DEVFORGE_MODEL="DeepSeek-V4.1-Flash-1017"

# 对一个仓库目录执行任务
python devforge.py run \
  --repo /path/to/your/project \
  --task "修复 tests 里失败的用例，并补充对应单元测试"
```

运行结束后，程序会打印：

- 修改了哪些文件、每个文件的 diff 摘要
- 执行过的命令与退出码
- 测试结果
- 可直接粘贴到 PR 的描述文本

## 作为服务运行

```bash
python devforge.py serve --host 127.0.0.1 --port 8765
```

`POST /api/run` 接受 `{"repo": "...", "task": "..."}`，返回 SSE 事件流（`plan` / `tool` / `observation` / `final`），方便接到自己的前端或 IM 机器人。

## 架构

```
devforge.py
├── LLMClient        OpenAI 兼容客户端（流式 + function calling）
├── Workspace        路径沙箱、文件读写、差异统计
├── ToolBox          read_file / write_file / list_files / search / run_shell
├── AgentLoop        ReAct 循环、最大步数、失败重试、预算控制
└── Server           FastAPI + SSE，供前端或机器人调用
```

## 安全边界

1. **路径沙箱**：所有文件操作解析后必须落在 `--repo` 目录内，越界直接拒绝。
2. **破坏性命令**：`rm -rf`、`git reset --hard`、`curl | sh` 等默认拒绝，需 `--allow-dangerous` 显式开启。
3. **密钥**：只从环境变量读取，不写日志、不拼进 prompt、不回显。
4. **预算**：`--max-steps` 与 `--max-tokens` 双重限制，防止失控循环。
5. **可回溯**：每次运行生成独立 trace，失败可复现。

## 在线演示说明

GitHub Pages 上的演示是**纯前端的工作流模拟**：它把一次真实运行的计划、工具调用、测试失败与修复、最终 diff 完整回放出来，用于体验交互与信息结构；不会真的修改你的代码，也不需要 API Key。要跑真实 Agent，请按 [DEPLOY.md](DEPLOY.md) 在本机启动。

## License

MIT
