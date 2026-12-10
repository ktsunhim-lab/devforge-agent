# 部署教程

DevForge 有两种形态：**CLI（一次性任务）** 和 **HTTP 服务（接入前端/机器人）**。两者共用同一个 Agent 内核。

## 环境要求

- Python 3.10+
- Linux / macOS / Windows(WSL)
- 可访问任意 OpenAI 兼容的 Chat Completions 服务
- （可选）Git，用于后续自动建分支/PR

## 1. 获取代码

```bash
git clone https://github.com/ktsunhim-lab/devforge-agent.git
cd devforge-agent
```

## 2. 安装依赖

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 3. 配置模型（环境变量）

DevForge 只从环境变量读取凭据，不接受把 Key 写进命令行或配置文件。

```bash
export DEVFORGE_BASE_URL="https://aiping.cn/api/v1"
export DEVFORGE_API_KEY="你的 API Key"
export DEVFORGE_MODEL="DeepSeek-V4.1-Flash-1017"
```

任何 OpenAI 兼容服务都可以，例如：

| 服务 | BASE_URL | 模型示例 |
|---|---|---|
| AI Ping | `https://aiping.cn/api/v1` | `DeepSeek-V4.1-Flash-1017` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| 本地 vLLM | `http://127.0.0.1:8000/v1` | 任意已加载模型 |

验证配置：

```bash
python devforge.py check
```

输出 `model: ok` 与一条真实补全即表示连通。

## 4. 运行第一个任务（CLI）

先准备一个**可写的工作副本**（Agent 会直接修改文件）：

```bash
cp -r /path/to/your/project /tmp/demo-project
cd /tmp/demo-project && git init && git add -A && git commit -m init
cd -
```

执行：

```bash
python devforge.py run \
  --repo /tmp/demo-project \
  --task "运行测试，修复所有失败用例，并为修复补充断言" \
  --max-steps 20
```

常用参数：

| 参数 | 说明 |
|---|---|
| `--repo` | 目标仓库目录（沙箱根） |
| `--task` | 自然语言任务 |
| `--max-steps` | 最大工具调用步数，默认 16 |
| `--allow-dangerous` | 允许执行破坏性命令（默认拒绝） |
| `--dry-run` | 只规划与读取，不写文件、不执行命令 |

## 5. 作为服务运行

```bash
python devforge.py serve --host 127.0.0.1 --port 8765
```

调用：

```bash
curl -N http://127.0.0.1:8765/api/run \
  -H 'Content-Type: application/json' \
  -d '{"repo":"/tmp/demo-project","task":"修复失败的测试"}'
```

返回 Server-Sent Events：

```
event: plan        data: {"steps":["读取失败测试","定位实现","修改","复跑"]}
event: tool        data: {"name":"run_shell","args":{"cmd":"pytest -q"}}
event: observation data: {"exit_code":1,"stderr":"..."}
event: final       data: {"summary":"...","files":["app/x.py"]}
```

## 6. Docker（可选）

```bash
docker build -t devforge .
docker run --rm -it \
  -e DEVFORGE_BASE_URL -e DEVFORGE_API_KEY -e DEVFORGE_MODEL \
  -v /path/to/project:/workspace \
  devforge run --repo /workspace --task "修复所有 lint 警告"
```

## 7. GitHub Pages 演示

仓库自带 `index.html`，启用 Pages 即可访问交互式工作流演示：

1. 打开仓库 **Settings → Pages**
2. Source 选择 **Deploy from a branch**
3. Branch 选 `main`，目录选 `/ (root)`，保存
4. 约 1 分钟后访问 `https://<你的用户名>.github.io/devforge-agent/`

演示页是纯前端模拟，不会执行任何命令、不需要 Key。

## 8. 常见问题

**Q：报 401 / model not found？**
A：`DEVFORGE_BASE_URL` 需要带 `/v1`；模型名按服务商文档填写。

**Q：Agent 一直重复改同一个文件？**
A：降低 `--max-steps`，或在任务里明确「先运行测试再修改」；也可换更强的决策模型。

**Q：命令被拒绝执行？**
A：命中破坏性命令黑名单。确认安全后加 `--allow-dangerous`。

**Q：想只让它出方案不动代码？**
A：加 `--dry-run`。

## 9. 卸载

删除虚拟环境与目录即可，DevForge 不写系统路径、不注册服务。
