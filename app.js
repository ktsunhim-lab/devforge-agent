/* DevForge 在线演示：回放一次完整的 Agent 运行 trace（纯前端模拟）。 */
(() => {
  const $ = (id) => document.getElementById(id);
  const log = $("log"), statusEl = $("status"), runidEl = $("runid"),
        stepsEl = $("steps"), modelEl = $("modelLabel");
  let running = false;

  const esc = (s) => String(s).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function diffHTML(text) {
    return text.split("\n").map((ln) => {
      const c = ln.startsWith("+") ? "plus" : ln.startsWith("-") ? "minus" : "ctx";
      return `<span class="${c}">${esc(ln)}</span>`;
    }).join("\n");
  }

  function add(ev) {
    const div = document.createElement("div");
    div.className = "ev " + ev.t;
    const label = { plan: "plan", tool: "tool", obs: "observe", think: "think",
                    pass: "pass", fail: "fail", final: "final" }[ev.t] || ev.t;
    let body;
    if (ev.diff) body = `<pre>${diffHTML(ev.body)}</pre>`;
    else if (ev.pre) body = `<pre>${esc(ev.body)}</pre>`;
    else body = esc(ev.body).replace(/\n/g, "<br>");
    div.innerHTML = `<span class="k">${label}</span><span class="body">${body}</span>`;
    const empty = log.querySelector(".empty");
    if (empty) empty.remove();
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
  }

  const scenarios = {
    "fix-test": [
      { t: "plan", body: "计划：1) 读取失败测试  2) 定位分页实现  3) 修正边界条件  4) 复跑全部测试" },
      { t: "tool", body: "list_files(path=\".\", depth=2)", step: 1 },
      { t: "obs", pre: true, body: "README.md\ntests/\n  test_pagination.py\napp/\n  pagination.py\n  __init__.py" },
      { t: "tool", body: "run_shell(cmd=\"pytest -q\")", step: 1 },
      { t: "fail", pre: true, body: "exit_code=1\nFAILED tests/test_pagination.py::test_last_page - assert [10] == [9]\n1 failed, 7 passed" },
      { t: "tool", body: "search(pattern=\"def paginate\")", step: 1 },
      { t: "obs", pre: true, body: "app/pagination.py:4: def paginate(items, page, size):" },
      { t: "tool", body: "read_file(path=\"app/pagination.py\")", step: 1 },
      { t: "obs", pre: true, body: "    1| def paginate(items, page, size=10):\n    2|     if page < 1:\n    3|         raise ValueError(\"page must be >= 1\")\n    4|     start = page * size\n    5|     return items[start:start + size]" },
      { t: "think", body: "根因：start 用了 page * size，第一页会从索引 10 开始，末页多取一页。应为 (page - 1) * size。" },
      { t: "tool", body: "write_file(path=\"app/pagination.py\")", step: 1 },
      { t: "obs", diff: true, body: "--- a/app/pagination.py\n+++ b/app/pagination.py\n@@ -1,5 +1,5 @@\n def paginate(items, page, size=10):\n     if page < 1:\n         raise ValueError(\"page must be >= 1\")\n-    start = page * size\n+    start = (page - 1) * size\n     return items[start:start + size]" },
      { t: "tool", body: "run_shell(cmd=\"pytest -q\")", step: 1 },
      { t: "pass", pre: true, body: "exit_code=0\n8 passed in 0.31s" },
      { t: "final", body: "完成：修正 pagination 的起始索引（page*size → (page-1)*size）。补跑全部测试通过。\n改动：app/pagination.py（+1 / -1）\ntrace: runs/20261210-2355-a1b2c3/trace.jsonl" }
    ],
    feature: [
      { t: "plan", body: "计划：1) 读 CLI 入口  2) 增加 --json 开关  3) 输出结构化结果  4) 补测试  5) 验证" },
      { t: "tool", body: "read_file(path=\"devforge.py\", start=330, limit=60)", step: 1 },
      { t: "obs", pre: true, body: "  330|     r = sub.add_parser(\"run\", help=\"对一个仓库执行任务\")\n  331|     r.add_argument(\"--repo\", required=True)\n  332|     r.add_argument(\"--task\", required=True)\n  333|     r.add_argument(\"--dry-run\", action=\"store_true\")" },
      { t: "think", body: "--json 应作为全局输出开关：命中时只打印一行 JSON，不打印人类可读横幅，便于管道消费。" },
      { t: "tool", body: "write_file(path=\"devforge.py\")", step: 1 },
      { t: "obs", diff: true, body: "--- a/devforge.py\n+++ b/devforge.py\n@@ -356,6 +356,7 @@\n     p.add_argument(\"--version\", action=\"version\")\n+    p.add_argument(\"--json\", action=\"store_true\", help=\"输出一行 JSON\")\n     sub = p.add_subparsers(dest=\"cmd\", required=True)" },
      { t: "tool", body: "write_file(path=\"tests/test_cli_json.py\")", step: 1 },
      { t: "obs", diff: true, body: "--- /dev/null\n+++ b/tests/test_cli_json.py\n@@ -0,0 +1,9 @@\n+import json, subprocess, sys\n+\n+def test_json_output():\n+    out = subprocess.run(\n+        [sys.executable, \"devforge.py\", \"--json\", \"run\",\n+         \"--repo\", \".\", \"--task\", \"noop\"],\n+        capture_output=True, text=True).stdout\n+    assert json.loads(out)[\"run_id\"]" },
      { t: "tool", body: "run_shell(cmd=\"pytest -q tests/test_cli_json.py\")", step: 1 },
      { t: "pass", pre: true, body: "exit_code=0\n1 passed in 0.22s" },
      { t: "final", body: "完成：新增全局 --json 开关，run/check 输出单行 JSON；补充端到端测试。\n改动：devforge.py、tests/test_cli_json.py" }
    ],
    lint: [
      { t: "plan", body: "计划：1) 复现 CI  2) 跑 ruff  3) 修正告警  4) 复跑 ruff + pytest" },
      { t: "tool", body: "run_shell(cmd=\"ruff check .\")", step: 1 },
      { t: "fail", pre: true, body: "exit_code=1\napp/pagination.py:1:1: F401 `typing.Optional` imported but unused\napp/pagination.py:18:101: E501 line too long (117 > 100)" },
      { t: "tool", body: "read_file(path=\"app/pagination.py\")", step: 1 },
      { t: "obs", pre: true, body: "    1| from typing import Optional\n    2| import math\n   18|     return items[start:start + size] if start < len(items) else []  # 末页可能为空，直接返回空列表避免上层再做一次判断" },
      { t: "think", body: "两条独立告警：删除未使用的 Optional；把行尾注释移到上一行，缩短该行。" },
      { t: "tool", body: "write_file(path=\"app/pagination.py\")", step: 1 },
      { t: "obs", diff: true, body: "--- a/app/pagination.py\n+++ b/app/pagination.py\n@@ -1,2 +1,1 @@\n-from typing import Optional\n import math\n@@ -18 +17 @@\n-    return items[start:start + size] if start < len(items) else []  # 末页可能为空，直接返回空列表避免上层再做一次判断\n+    # 末页可能为空，直接返回空列表，避免上层再判断一次\n+    return items[start:start + size] if start < len(items) else []" },
      { t: "tool", body: "run_shell(cmd=\"ruff check . && pytest -q\")", step: 1 },
      { t: "pass", pre: true, body: "exit_code=0\nAll checks passed!\n8 passed in 0.29s" },
      { t: "final", body: "完成：清理未使用导入、拆分超长行；ruff 与 pytest 全绿。\n改动：app/pagination.py（+2 / -2）" }
    ]
  };

  const custom = [
    { t: "plan", body: "计划：1) 扫描仓库结构  2) 定位与需求相关的模块  3) 最小改动  4) 运行验证  5) 汇报" },
    { t: "tool", body: "list_files(path=\".\", depth=2)", step: 1 },
    { t: "obs", pre: true, body: "README.md\napp/\ntests/\npyproject.toml" },
    { t: "tool", body: "search(pattern=\"TODO|FIXME\")", step: 1 },
    { t: "obs", pre: true, body: "app/core.py:42: # TODO: 处理空输入\napp/api.py:88: # FIXME: 错误码未区分" },
    { t: "tool", body: "read_file(path=\"app/api.py\", start=80, limit=20)", step: 1 },
    { t: "obs", pre: true, body: "   80| def handle(payload):\n   81|     if not payload:\n   82|         return {\"error\": \"bad request\"}\n   83|     ..." },
    { t: "think", body: "按需求做最小改动，并让错误响应带上可区分的错误码，便于调用方处理。" },
    { t: "tool", body: "write_file(path=\"app/api.py\")", step: 1 },
    { t: "obs", diff: true, body: "--- a/app/api.py\n+++ b/app/api.py\n@@ -80,3 +80,3 @@\n def handle(payload):\n     if not payload:\n-        return {\"error\": \"bad request\"}\n+        return {\"error\": \"bad_request\", \"code\": 40001}" },
    { t: "tool", body: "run_shell(cmd=\"pytest -q\")", step: 1 },
    { t: "pass", pre: true, body: "exit_code=0\n12 passed in 0.44s" },
    { t: "final", body: "完成：按需求完成最小改动并通过全部测试。\n改动：app/api.py（+1 / -1）" }
  ];

  const texts = {
    "fix-test": "运行测试，修复所有失败用例，并为修复补充断言。",
    feature: "给 CLI 增加 --json 输出，只打印一行结构化结果，并补充测试。",
    lint: "CI 的 lint 阶段红了，修复所有 ruff 告警，确保测试仍然通过。"
  };

  async function run(key) {
    if (running) return;
    running = true;
    $("run").disabled = true;
    log.innerHTML = "";
    stepsEl.textContent = "0";
    const rid = "20261210-" + Math.random().toString(16).slice(2, 8);
    runidEl.textContent = rid;
    modelEl.textContent = $("model").value;
    statusEl.className = "status run";
    statusEl.textContent = "运行中";

    const script = scenarios[key] || custom;
    let steps = 0;
    for (const ev of script) {
      if (ev.step) { steps += 1; stepsEl.textContent = steps; }
      add(ev);
      let delay = ev.t === "think" ? 700 : ev.t === "final" ? 400 : 420;
      if (ev.t === "obs" || ev.t === "pass" || ev.t === "fail") delay = 520;
      await sleep(delay);
    }
    statusEl.className = "status done";
    statusEl.textContent = "已完成";
    $("run").disabled = false;
    running = false;
  }

  $("run").addEventListener("click", () => {
    const t = $("task").value;
    let key = null;
    for (const k of Object.keys(texts)) if (t.trim() === texts[k]) key = k;
    run(key);
  });
  $("reset").addEventListener("click", () => {
    if (running) return;
    log.innerHTML = '<div class="empty">点击「运行 Agent」开始。你会看到：规划 → 工具调用 → 观察结果 → 失败自愈 → 交付。</div>';
    statusEl.className = "status idle";
    statusEl.textContent = "待运行";
    stepsEl.textContent = "0";
    runidEl.textContent = "—";
  });
  document.querySelectorAll("#chips button").forEach((b) => {
    b.addEventListener("click", () => {
      if (running) return;
      $("task").value = texts[b.dataset.k];
      run(b.dataset.k);
    });
  });
})();
