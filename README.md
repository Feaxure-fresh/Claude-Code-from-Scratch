# 从零开始构建 Claude Code

Title: Build Claude Code From Scratch

**目录**　[前言](#s00) · [Agent Loop](#s01) · [Todo Plan](#s02) · [Subagents](#s03) · [Skills](#s04) · [Context Compact](#s05) · [后记](#s42)

<a id="s00"></a>

## s00：前言

> [!NOTE]
> 这是我用 Python 学习编程助手工作原理的笔记。文中的实现细节和阈值对应学习时参考的版本，示例输出用于说明执行过程。

本篇内容以 Tifa-code 为载体，逐节拆解 Claude Code 的 Harness 工程，每节新增一个机制。正文保留分步实现的代码片段和运行记录，完整实现见 [tifa/](tifa/)，安装与使用见 [运行指南](TIFA.md)。

那么你肯定会问，什么是 Tifa-code？Tifa-code 是我基于对 Claude Code 的拆解从零开始构建的一个 Agent CLI，其主要目的是逆向工程学习 Claude Code，让我们能够更深入地理解 Harness，做一个更好的 “Harness 工程师”，其本身功能的强大与否并不是我们关心的内容。

Tifa-code 是 Claude Code 的 nano 版——保留核心逻辑，删除生产级细节（OAuth、多用户、远程会话、桌面集成、完整权限治理等），只保留足以说明每个 Harness 机制原理的最少代码（因此，所有 Tifa-code 中的实现均来源于 Claude Code，我们不设计 Tifa-code，我们只拆解 Claude Code）。每个模块都包含指向 Claude Code 源码对应位置的引用注释（Reference: src/...），方便读者在理解 nano 版之后查阅完整实现。

本项目的核心主张是：Claude Code 的智能来自 Claude 模型本身，而不是来自外部代码的编排。外部代码——也就是"Harness"——的职责是为模型提供工具、知识、上下文管理和权限边界，然后退出聚光灯，让模型自主决策。理解这一点，是从"写 prompt 工程师"成长为"Harness 工程师"的关键一跃。

参考：

[learn-claude-code](https://github.com/shareAI-lab/learn-claude-code)（章节设计）

[Claude Code 源码](https://github.com/yasasbanukaofficial/claude-code)（第三方镜像，原文核心参考）

Claude code 基于 TypeScript 实现，为了学习的方便 Tifa-code 将使用 Python 替换。

Tifa-code 的运行只需 4 个外部 Python 包，以下逐一说明各包在项目中的用途：

**requirements.txt**

~~~~text
# tifa-code dependencies
anthropic>=0.76.0     # 用于调用 Claude 系列 LLM 的接口
openai>=1.0.0         # 用于调用 OpenAI 的 LLM 接口
python-dotenv>=1.0.0  # 读取 OPENAI_API_KEY、ANTHROPIC_API_KEY 等配置
prompt_toolkit>=3.0.0 # Python 终端输入增强库，提供方向键、粘贴处理等功能
~~~~

是的，整个项目不需要任何大型 Python 包，我们不用 langchain/langgraph 等 agent 构建框架。

| 章节 | 一句话描述 |
| --- | --- |
| s01：one tool + one loop = an agent | 用一个 while 循环和一个 Bash 工具实现最小可用 Agent。 |
| s02：Todo Plan | 引入 TodoWrite 工具，让 Agent 在开始执行前先列出步骤，把漫游式响应变为有计划的行动。 |
| s03：Subagents | 添加 Agent 工具，使父 Agent 可以将子任务委托给拥有独立上下文的子 Agent 并行处理。 |
| s04：Skills | 引入 skill 机制，通过 LoadSkill 工具在需要时将专业知识（SKILL.md 文件）注入上下文。 |
| s05：Context Compact | 实现三层压缩管线（micro_compact + auto_compact + /compact 命令），让 Agent 能在超出上下文窗口后仍然持续工作。 |

<a id="s01"></a>

## s01: one tool + one loop = an agent

### 基本范式

~~~~text
AI coding agent的全部秘密就藏在一个模式里:

    while stop_reason == "tool_use":
        response = LLM(messages, tools)
        if stop_reason == "tool_use":
            execute tools
        append results to messages
~~~~

~~~~text
+----------+      +-------+      +---------+
|   User   | ---> |  LLM  | ---> |  Tool   | ---> Output
|  prompt  |      |       |      | execute |
+----------+      +---+---+      +----+----+
                      ^               |
                      |   tool_result |
                      +---------------+
                      (loop continues)
~~~~

什么是 stop_reason？

它本质上是模型在完成一轮思考或动作后，给出的“离场声明”。stop_reason 告诉开发者：“我为什么停止了当前的输出，接下来该轮到谁了？” 通常包括：

| stop_reason | 含义 |
| --- | --- |
| tool_use | 我正在执行任务，暂时暂停。我需要先获得工具的运行结果才能继续。 |
| end_turn | 我已经全部完成了。我的答案已经完整。 |

所以 stop_reason = “tool_use” 时，意味着循环仍需继续。

### 构建Tool

三个必须实现的字段：

| 字段 | 类型 | 作用 |
| --- | --- | --- |
| name | str | 工具的唯一名称，LLM 用此名称调用工具 |
| description | str | 工具的自然语言描述，帮助 LLM 决定何时使用此工具 |
| input_schema | dict | JSON Schema 格式的参数定义，规定工具的输入结构 |
| call() | 方法 | 工具的执行逻辑，接受参数字典，返回字符串结果 |

call() 重要原则：

- 即使出错也返回字符串（而不是抛出异常），让 LLM 看到错误信息并决定下一步；

- 返回有意义的错误描述。

所有 Tool 类均需要加入 ALL_TOOLS: list[Tool] = [MyTool] 列表，该列表将作为 LLM 所有可见可选的工具表。

<details>
<summary><strong>完整模板</strong></summary>

~~~~python
"""
my_tool.py — 工具的简要描述
"""

from __future__ import annotations
from typing import Any


class _MyTool:
    """
    工具的具体实现类。
    使用类（而非函数）的好处：未来可以添加权限检查、进度回调等方法，
    而不需要修改 Tool 协议或工具注册表。
    """

    # ── Tool 协议必须实现的三个字段 ────────────────────────────────────

    # 工具名称：必须唯一，LLM 生成的 ToolUseBlock 中的 name 字段要与此完全匹配
    name: str = "MyTool"

    # 工具描述：清晰说明工具的功能、适用场景，帮助 LLM 正确选择工具
    description: str = (
        "这里写工具的功能描述。"
        "说明什么时候应该使用它，它能做什么事情。"
    )

    # 输入参数的 JSON Schema：定义工具接受哪些参数及其类型
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "param1": {
                "type": "string",
                "description": "第一个参数的说明",
            },
            "param2": {
                "type": "number",
                "description": "第二个可选参数的说明（有默认值）",
            },
        },
        "required": ["param1"],  # 必填参数列表
    }

    # ── Tool 协议必须实现的方法 ────────────────────────────────────────

    def call(self, input: dict[str, Any]) -> str:
        """
        执行工具逻辑并返回字符串结果。
        """
        param1: str = input["param1"]
        param2: int = int(input.get("param2", 30))  # 带默认值的可选参数

        try:
            result = do_something(param1, param2)
            return result
        except TimeoutError:
            return f"Error: 操作超时（{param2}s）"
        except Exception as e:
            return f"Error: {e}"


# 单例实例，导出到工具注册表
# 每个工具只实例化一次，被所有调用共享
MyTool = _MyTool()

ALL_TOOLS: list[Tool] = [BashTool, MyTool]  # 加入注册表
~~~~

</details>

以用户输入 "请帮我列出当前目录的文件" 为例，完整追踪一次请求在调用 Tool 的执行过程：

<details>
<summary><strong>完整的调用时序示例</strong></summary>

![Bash 调用与工具结果回传](assets/bash-rounds.svg)

</details>

<details>
<summary><strong>对话 history 的演变</strong></summary>

~~~~text
初始：
  [UserMessage("用户输入")]

第 1 轮 LLM 响应后（调用工具）：
  [UserMessage("用户输入"),
   AssistantMessage([ToolUseBlock("Bash", "ls -la")]),
   UserMessage([ToolResultBlock("toolu_01", "total 32\n...")])]

第 2 轮 LLM 响应后（回答用户）：
  [UserMessage("用户输入"),
   AssistantMessage([ToolUseBlock("Bash", "ls -la")]),
   UserMessage([ToolResultBlock("toolu_01", "total 32\n...")]),
   AssistantMessage([TextBlock("当前目录包含以下文件：...")])]
~~~~

</details>

### Tool 信息传入 LLM

每次进入主循环、向 LLM 发起新一轮请求时，都会调用 to_api_tools(ALL_TOOLS)，将工具注册表转换为 API 所需的 JSON 格式，并作为 tools 参数传入 stream_api()：

**tifa/query.py**

~~~~python
for event in stream_api(
    messages=history,
    system=get_system_prompt(),
    tools=to_api_tools(ALL_TOOLS),   # ← 就在这里！
):
    ...
~~~~

to_api_tools 这个函数把每个 Tool 对象的三个核心字段（name、description、input_schema）提取出来，组成一个字典列表，这就是发送给 LLM 的工具定义：

~~~~python
def to_api_tools(tools: list[Tool]) -> list[dict[str, Any]]:
    return [
        {
            "name": t.name,             # ← 工具名称
            "description": t.description,  # ← 工具描述
            "input_schema": t.input_schema, # ← 参数的 JSON Schema
        }
        for t in tools
    ]
~~~~

### Tool 与 Skill 的区别

| 维度 | Tool（工具） | Skill（技能） |
| --- | --- | --- |
| 本质 | 可执行的代码函数，有输入/输出类型 | Markdown 提示词文件，给 Claude 的指令 |
| 调用方 | Claude（LLM）通过 API tool_use 协议主动调用 | 用户（/skill-name）或 Claude 通过 SkillTool 间接调用 |
| 输入 | 结构化 JSON | 字符串参数，插值到 Markdown 模板中 |
| 执行结果 | 有类型的结构化输出，映射为 tool_result | Claude 读取展开后的 Markdown 并继续推理 |
| 使用场景 | 系统操作、文件读写、执行命令等能力 | 领域知识、工作流指引、复杂任务编排等指导 |

在完整的 Claude Code 中，Skill 是 Tool 的上层：

- Tool = 新增系统能力（Claude 原本做不到的事）

- Skill = 用现有能力编排复杂任务（Claude 可以做但需要引导）

两者并不竞争，而是互补：一个复杂的 Skill 通常通过调用多个 Tool 来完成任务。

### 流式传输（streaming events）

当不使用流式传输调用 LLM API 时，需要等待模型完成生成其全部响应，然后一次性接收所有结果。这可能需要几秒钟，并且没有反馈。当启用流式传输时，API 会以增量方式发送响应——模型生成时，逐个token地发送。这就是为什么在 ChatGPT 或 Claude-code 看到的文本是逐个字母显示的，而不是屏幕冻结后才显示一大段文本。

当调用 LLM API 时，流式传输通过 Server-Sent Events (一种基于HTTP的实时通讯协议) 实现 LLM 服务与本地的连接，LLM 返回结果通过逐 token 的方式传入本地，Claude-code 再将它们逐个记录并打印，而不是一次性接收所有结果返回。

以用户输入 "list all py files here" 为例，完整追踪一次请求在 agent loop 中的执行过程：

<details>
<summary><strong>流式事件与第二轮 API 调用</strong></summary>

~~~~text
Turn 1 ── 第一次 API 调用（第一轮循环）
├── 发送请求给 Anthropic
├── 收到事件流 → 模型决定调用 Bash 工具
├── 执行 Bash("find . -name '*.py'")
└── 把工具结果追加进 history → 回到循环顶部

Turn 2 ── 第二次 API 调用（第二轮循环）
├── 发送请求给 Anthropic（history 现在包含工具结果）
├── 收到事件流 → 模型输出文字回答
└── stop_reason = "end_turn" → 循环退出

Turn 1 原始 SSE 事件流如下（每一行是服务器推送的一个事件）：
  服务器推送的block          本地对接收信息的处理
① content_block_start   → type="tool_use", id="toolu_01ABC", name="Bash"
② content_block_delta   → input_json_delta: '{"com'
③ content_block_delta   → input_json_delta: 'mand"'
④ content_block_delta   → input_json_delta: ': "find . -name \'*.py\'"}'
⑤ content_block_stop
⑥ message_delta         → stop_reason="tool_use"

Turn 2 原始 SSE 事件流如下:
① content_block_start   → type="text"
② content_block_delta   → text_delta: "Here are"
③ content_block_delta   → text_delta: " all the Python"
④ content_block_delta   → text_delta: " (.py) files"
⑤ content_block_delta   → text_delta: " in the project:\n\n"
⑥ content_block_delta   → text_delta: "- main.py\n"
   ... （其余文件，每个 delta 一行或数词）
⑦ content_block_stop
⑧ message_delta         → stop_reason="end_turn"
~~~~

</details>

需要注意到是，每一个 agent loop 只是处理一个请求（prompt 输入）的过程，其中的 history 也只是为了流式传输记录历史信息使用，当 agent loop 执行结束（模型给出回答）history 也将被清除，所以这里的 history 并不是为了实现跨轮次记忆的，真正的跨轮次记忆在其他地方实现。

### REPL

REPL 是 Read-Eval-Print Loop（读取-求值-输出-循环）的缩写。简单来说，它是一种交互式的编程环境。你输入一行代码（一个prompt），它立即执行并返回结果，而不是像传统开发那样需要先编写完整的程序、编译、再运行。

REPL 的四个步骤：

1. Read（读取）：接收用户输入的代码（prompt）。

2. Eval（求值）：执行代码并计算结果（进入一次 LLM 的 query loop）。

3. Print（输出）：将执行结果打印在屏幕上。

4. Loop（循环）：回到第一步，等待下一次输入。

### 本节代码总览

![Agent 的四层结构](assets/layers.svg)

<a id="s02"></a>

## s02: Todo Plan

"An agent without a plan drifts."

### Claude-code 范式

Claude Code 存在两套任务管理系统，可以在运行时切换。两种版本的核心区别：

| 维度 | V1 (TodoWrite) | V2 (TaskCreate/Update/Get/List) |
| --- | --- | --- |
| 工具数量 | 1 个工具 | 4 个工具 |
| 状态存储 | 内存 | 文件系统todos/&lt;Id>.json |
| 写入方式 | 全量替换（整个列表） | 增量操作（单条创建/更新） |
| 并发安全 | 无需（单线程） | 文件锁（LockfileError） |
| 适用场景 | SDK/API 调用、非交互式流水线 | 交互式 REPL、多 Agent swarm |
| 状态持久化 | 进程内存，重启丢失 | 写入磁盘，多进程/重启可见 |

Claude-code 的每个任务形式保存为三个字段：

~~~~typescript
// src/utils/todo/types.ts（V1）和 src/utils/tasks.ts（V2）
{
  content:    "Read key skill files",          // 命令式：任务描述
  activeForm: "Reading key skill files",       // 进行式：执行时显示在 ⏺ 后面
  status:     "in_progress"
}
~~~~

Todo 共有三种状态：

- 当 status === 'in_progress' 时，显示 ⏺ + activeForm（进行时态）

- 当 status === 'completed' 时，显示 ✓ + content（30 秒内高亮显示）

- 当 status === 'pending' 时，显示 □ + content

### 实现 Todo Plan

这里只实现 V1 (TodoWrite) 的范式，核心思路如下：

~~~~text
用户输入多步骤任务
     │
     ▼
LLM 决定调用 TodoWrite（模型自主决策，不是硬编码）
     │
     ▼
query.py 执行工具 → 调用 TodoWriteTool.call()
     │
     ├─→ 更新模块级全局列表 _TODO_STORE（内存状态）
     │
     └─→ _render_todos() 打印 ⏺/✓/□ 到 stderr（不干扰 stdout 流）
     │
     ▼
工具返回结果字符串（追加到 messages 历史）
     │
     ▼
LLM 看到结果，继续下一步，再次调用 TodoWrite 更新状态
~~~~

TodoWrite 本身即是一个 Tool，我们需要构建其 name，description，input_schema，call() 四要素。这里着重介绍 input_schema，每个 Todo 项是一个 Python 字典，输入需包含三个字段：

| 字段 | 说明 | 示例 |
| --- | --- | --- |
| content | 命令式描述，任务待执行或已完成时显示 | "Run the tests" |
| activeForm | 现在进行时描述，任务执行中时显示 | "Running the tests" |
| status | "pending"/"in_progress"/"completed"` | "in_progress" |

全局状态列表：

~~~~python
_TODO_STORE: list[dict[str, str]] = []
~~~~

这是一个模块级列表，在进程生命周期内持续存在。每次调用 TodoWrite 都会完整替换列表（全量写入，不是增量更新）。

### REPL 层的显示处理

repl.py 中的 _on_query_event() 在 AssistantMessage 到达时（即工具调用发出前），先打印一行工具摘要。对于不同工具都有各自的输出内容：

~~~~python
_TOOL_VERB = {
    "Bash":      "Running bash",
    "Read":      "Reading file",
    "Write":     "Writing file",
    "Edit":      "Editing file",
    "TodoWrite": "Updating todo list",
}
~~~~

REPL 会通过 result text 的内容决定对什么进行显示，例如：对于 TodoWrite 工具，其结果字符串以 "Todos updated" 开头，REPL 会跳过打印 [tool_result]，因为内容已由 _render_todos() 在 stderr 渲染过。

### System Prompt

工具本身只提供执行能力，何时使用、如何使用完全取决于系统提示词的指导。

为了实现 Todo Plan 的功能，需要修改 ./query.py 中的 get_system_prompt()：

<details>
<summary><strong>Todo Plan · 系统提示词</strong></summary>

~~~~python
def get_system_prompt() -> str:
    cwd = os.getcwd()
    return "\n".join([
        "You are Tifa-Code, a personal coding assistant running in the terminal.",
        f"Working directory: {cwd}",
        "",
        "You have access to tools. Use them when needed.",
        "Be concise. Prefer editing existing files over creating new ones.",
        "When you are done with a task, stop and wait for the next instruction.",
        "",
        # ── Todo Plan 指导 ──────────────────────────────────────────────────
        "# Task Management",
        "",
        "Use the TodoWrite tool to track progress on complex multi-step tasks.",
        "",
        "## When to use TodoWrite",
        "- The task requires 3 or more distinct steps",
        "- The user provides multiple things to do at once",
        "- The task is non-trivial and benefits from explicit tracking",
        "",
        "## When NOT to use TodoWrite",
        "- A single simple task (just do it directly)",
        "- A conversational or informational request",
        "- A task completable in under 3 trivial steps",
        "",
        "## Rules",
        "- Create the full todo list BEFORE starting any work",
        "- Mark a task in_progress BEFORE you begin it",
        "- Mark a task completed IMMEDIATELY after finishing it",
        "- Keep exactly ONE task in_progress at any time",
        "- Each item needs both 'content' (imperative) and 'activeForm' (present continuous)",
        "  e.g. content='Run tests', activeForm='Running tests'",
    ])
~~~~

</details>

问题：为什么要把指导写在系统提示词里而不是只靠工具描述？

1. 逻辑判断放系统提示词： 比如“使用 TodoWrite 工具跟踪复杂多步骤任务的进度”，这属于逻辑判断，写在系统提示词里。

2. 技术细节放工具描述： 比如“更新当前会话的待办事项列表；每次调用时都传递完整的更新列表——这将替换之前的列表...”，这属于接口功能和要求，写在工具参数描述里。

3. 协同配合： 在系统提示词里点名工具。例如：“你拥有一个 TodoWrite 工具，当你需要跟踪复杂多步骤任务的进度时，请使用它。” 这种“点名”能显著提高模型调用工具的积极性。

### 样例

<details>
<summary><strong>测试用例 · 创建并测试三个函数</strong></summary>

~~~~text
tifa> Please create a Python utility module at ./tests/string_utils.py with three functions: 1. reverse_string(s)
 — returns the string reversed; 2. count_vowels(s) — returns the count of vowels (
a,e,i,o,u, case-insensitive); 3. camel_to_snake(s) — converts camelCase to
snake_case. After writing the file, run it with a quick smoke test using bash to
verify each function works.


⏺ Updating todo list 2 items

  ⏺ Creating string_utils.py utility module in tests/
  □ Run a smoke test with Bash to verify each function works


⏺ Writing file ./tests/string_utils.py

[tool_result]
Written 22 line(s) to ./tests/string_utils.py

⏺ Updating todo list 2 items

  ✓ Create string_utils.py in the tests/ directory with three functions (reverse_string, count_vowels, camel_to_snake)
  ⏺ Running a smoke test using Bash


⏺ Running bash python3 -c "import sys; sys.path.insert(0, './tests…

[tool_result]
IAnepO
6
test_function_example


⏺ Updating todo list 2 items

  ✓ Create string_utils.py in the tests/ directory with three functions (reverse_string, count_vowels, camel_to_snake)
  ✓ Run a smoke test with Bash to verify each function works

The file ./tests/string_utils.py was created with all three functions.
A smoke test was run and each function works as expected:

- reverse_string('OpenAI') → 'IAnepO'
- count_vowels('Machine Learning') → 6
- camel_to_snake('testFunctionExample') → 'test_function_example'

Let me know if you need any further tests or changes!
~~~~

</details>

<details>
<summary><strong>工具调用时序</strong></summary>

~~~~text
用户: "请创建3个函数并测试"
         │
         ▼ (LLM 决策：任务复杂，先规划)
  TodoWrite([
    {content:"创建函数", activeForm:"创建函数中", status:"in_progress"},
    {content:"运行测试", activeForm:"运行测试中", status:"pending"},
  ])
         │ _render_todos() → stderr 打印 ⏺/□ 列表
         │
         ▼ (LLM 写文件)
  Write(file_path="...", content="...")
         │
         ▼ (LLM 更新：第1步完成，第2步开始)
  TodoWrite([
    {content:"创建函数", activeForm:"创建函数中", status:"completed"},
    {content:"运行测试", activeForm:"运行测试中", status:"in_progress"},
  ])
         │
         ▼ (LLM 运行测试)
  Bash(command="python -m pytest ...")
         │
         ▼ (LLM 全部完成)
  TodoWrite([
    {content:"创建函数", ..., status:"completed"},
    {content:"运行测试", ..., status:"completed"},
  ])
~~~~

</details>

### 本节代码总览

**1. 新增文件**

| 文件 | 功能说明 |
| --- | --- |
| ./tools/todo_tool.py | Todo Plan 核心工具；全量替换 _TODO_STORE；渲染 ⏺/✓/□ 到 stderr |
| ./tools/read_tool.py | 读文件；返回 N\t&lt;行内容> 格式（带行号，供 EditTool 精确定位） |
| ./tools/write_tool.py | 写文件；原子写入（tempfile + os.replace()）；自动创建父目录 |
| ./tools/edit_tool.py | 精确字符串替换；0 匹配 / 多匹配时返回清晰错误信息 |

**2. 修改文件**

| 文件 | 功能说明 |
| --- | --- |
| ./tools/__init__.py | ALL_TOOLS = [BashTool, ReadTool, WriteTool, EditTool, TodoWriteTool] |
| ./query.py | System prompt 增加 # Task Management 章节：何时使用 TodoWrite、字段约定、单个 in_progress 规则 |
| ./repl.py | AssistantMessage 中每个 tool_use 打印 ⏺ &lt;动词> &lt;细节>；TodoWrite 结果跳过重复打印 |

<a id="s03"></a>

## S03: Subagents

### Claude-code 范式

Claude Code 的 subagent 机制可以用一句话概括：

这解决了两个痛点：

1. 上下文污染：如果父 agent 把所有中间步骤都记在自己的 messages 里，很快就会撑爆 context window。

2. 并行能力：子 agent 可以异步运行，父 agent 不必等待就能继续处理其他事情。

### 同步 vs 异步

同步 subagent（默认）：父 agent 的 agentic loop 阻塞等待。父 agent 调用 AgentTool，整个父 loop 停在这一步，等子 agent 的 query() 循环跑完返回结果。这期间父 agent 什么都不做。

异步 subagent（run_in_background=true）：父 agent 立刻继续运行。AgentTool.call() 注册子任务后立刻返回 { type: 'async_launched' }，父 agent 收到这个 tool_result，继续下一步——可以继续和用户对话，或者做其他工作。子 agent 在后台独立跑自己的 query() 循环。

问题：异步时父 agent 如何得知子 agent 完成了？

整个机制分三层：

- 第一层：子 agent 完成时主动推通知

子 agent 完成（或失败）时，调用 enqueueAgentNotification()

- 第二层：全局命令队列

这是一个进程级别的统一队列，所有消息——用户输入、任务通知、权限请求——都走这个队列。通知的优先级是 'later'，低于用户输入（'next'），确保通知不会抢占用户正在输入的内容。

- 第三层：父 agent 的 loop 在下一个 tool-round 边界处理通知

这条通知被注入到父 agent 下一轮的 messages 里，作为 user 消息传给模型。模型读到 &lt;task-notification> 后，知道子 agent 完成了，可以读取结果文件或继续下一步。

### 异步工作空间隔离

Claude Code 没有文件系统层面的写锁。 如果父 agent 和子 agent 同时写同一个文件：

~~~~text
时间线：
t=0  子 agent A 读取 utils.py（内容版本 v1）
t=1  父 agent   读取 utils.py（内容版本 v1）
t=2  子 agent A 写入 utils.py（写入修改 A → v2）
t=3  父 agent   写入 utils.py（基于 v1 的修改 B → v3，覆盖了 v2！）
~~~~

v2 的修改被 v3 完全覆盖，A 的工作丢失了。这是经典的 lost update 问题。

#### Claude-code 的保护方案包含以下三点：

- 方法一：git worktree 隔离（isolation: "worktree"）

子 agent 在一个独立的 git worktree 分支里工作。父 agent 在 main 分支，子 agent 在 agent-abc12345 分支，两者操作完全独立的目录，不存在并发冲突。子 agent 完成后通过 PR/merge 将变更合并回来，冲突在 git merge 阶段处理（明确、可见）。

- 方法二：任务分工时避免重叠（依赖模型的判断）

system prompt 里明确告诉模型：

~~~~text
"avoid duplicating work that subagents are already doing"
~~~~

模型在分配任务时应该把不同的文件/模块分给不同的 agent，不重叠。

- 方法三：FileStateCache 的 timestamp 机制（软保护）

如果子 agent 修改了文件，父 agent 下次读该文件时，ReadTool 会检查磁盘 mtime vs cache timestamp。如果发现不一致，会重新读取，确保 Edit 时基于最新内容。但这只是"读到最新版"，不能阻止覆盖写。

### 实现 Subagent

首先，我们需要新建一个 AgentTool（没错，subagent 功能仍是一个 tool 实现的），核心逻辑：

~~~~python
def call(self, input):
    prompt = input["prompt"]

    # 全新 messages（子 agent 不知道父 agent 的历史）
    initial_messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]

    # 子 agent 工具列表：去掉 AgentTool 防递归
    from tifa.tools import ALL_TOOLS
    subagent_tools = [t for t in ALL_TOOLS if t.name != "Agent"]

    # 同步运行子 agent，收集文本输出
    from tifa.query import query
    text_parts = []
    for event in query(initial_messages, tools=subagent_tools, is_subagent=True):
        if event.get("type") == "text":
            text_parts.append(event["text"])
    return "".join(text_parts).strip()
~~~~

防递归：Claude-code 不允许子 agent 无限嵌套，默认情况下，AgentTool 本身被加入"所有 agent 的禁用工具列表"。 即：父 agent 可以调用 AgentTool，但子 agent 拿到的工具池里根本就没有 AgentTool——从工具定义层面直接截断。模型不会尝试、也无法再 spawn 子子 agent。

~~~~python
subagent_tools = [t for t in ALL_TOOLS if t.name != "Agent"]
~~~~

### System Prompt

Subagent 和主 agent 有着不同的 system prompt。为了实现，我们同样需要修改函数 get_system_prompt() 并引入 is_subagent 参数。

父 agent（is_subagent=False）：

含"# Sub-agent guidance"节：何时用 Agent 工具、如何并行、注意事项。

~~~~python
if not is_subagent:
    # Parent-agent guidance on when and how to use sub-agents.
    base += "\n\n".join([
        "",
        "# Sub-agent guidance",
        "- Use the Agent tool to delegate self-contained sub-tasks that would otherwise",
        "  produce large intermediate output filling your context window.",
        "- To run multiple independent sub-tasks concurrently, call the Agent tool",
        "  multiple times in the same response — they run in parallel and you receive",
        "  all results before proceeding.",
        "- Sub-agents share your filesystem but have NO access to your conversation",
        "  history.  Be explicit: include file paths, goals, and all needed context.",
        "- Do NOT assign overlapping file edits to concurrent sub-agents.",
        "- Do NOT use Agent for simple operations you can do in one direct tool call.",
        "- After a sub-agent returns, do NOT repeat work it already completed.",
    ])
~~~~

System prompt 里明确告诉模型 "Do NOT assign overlapping file edits to concurrent sub-agents." 就是为了简单地保障异步并行时子 agent 工作空间的隔离。为了简单，我们也仅仅实现了这一种隔离方案。

子 agent（is_subagent=True）：

替换为"# You are a sub-agent"：告知模型不要委托（即不要再构建子 agent）、无历史访问权限。

~~~~python
if is_subagent:
    # Tell the subagent it is a child and must not try to spawn further agents.
    base += "\n\n".join([
        "",
        "# You are a sub-agent",
        "You have been spawned by a parent agent to complete one specific sub-task.",
        "- Complete the task directly with your available tools.",
        "- The Agent tool is NOT available to you — do not attempt to delegate further.",
        "- You have NO access to the parent agent's conversation history.",
        "  All context you need is in the prompt above.",
        "- When finished, write a concise summary of exactly what you did.",
    ])
~~~~

### 异步并行

原来的串行工具执行：

~~~~python
# 原来（串行）
for tool_use in tool_use_blocks:
    tool = next(t for t in ALL_TOOLS if t.name == tool_use["name"])
    result = tool.call(tool_use["input"])
    tool_results.append(...)
~~~~

改为 _execute_tool() helper + ThreadPoolExecutor 并行：

<details>
<summary><strong>并行执行工具</strong></summary>

~~~~python
# 现在（并行）
def _execute_tool(tool_use, tools) -> tuple[str, str]:
    tool = next((t for t in tools if t.name == tool_use["name"]), None)
    if tool is None:
        return tool_use["id"], f'Error: unknown tool "{tool_use["name"]}"'
    try:
        return tool_use["id"], tool.call(tool_use["input"])
    except Exception as exc:
        return tool_use["id"], f"Error: {exc}"

# -- parallel execution for Agent tools only --
if len(agent_blocks) == 1:
    # 单agent：直接调用，无线程开销
    tid, result_content = _execute_tool(agent_blocks[0], effective_tools)
    id_to_result[tid] = result_content
elif len(agent_blocks) > 1:
    # 多agents：并行执行，等待全部完成
    with ThreadPoolExecutor(max_workers=len(agent_blocks)) as executor:
        futures = {
            executor.submit(_execute_tool, tu, effective_tools): tu["id"]
            for tu in agent_blocks
        }
        for future in as_completed(futures):
            tid, result_content = future.result()
            id_to_result[tid] = result_content
~~~~

</details>

父 agent "等待所有子 agent 完成"：with ThreadPoolExecutor(...) as executor 的 __exit__ 会调用 shutdown(wait=True)，确保所有线程结束后才继续执行。

注意：Claude code 中的父 agent 可以在子 agent 进行时处理别的任务（接收新的 query），在所有子 agent 完成后父 agent 会在下一轮 query loop 中处理 agent results 并进行剩余操作。这里我们为了保障运行正常刻意设计了父 agent 的等待机制。

### 样例

<details>
<summary><strong>测试用例 · 并行检查项目</strong></summary>

~~~~text
tifa> Please do a full codebase health check on this project. I need three things
 done in parallel:
1. Read every Python file under tifa/ and summarize what each module does and its
   dependencies. Report any circular imports or missing docstrings.
2. Run all tests under tests/ with `python -m pytest tests/ -v` and analyze the
   output. Identify any failing tests and suggest fixes.
3. Check the requirements.txt against actual imports in the codebase — find any
   packages listed but not used, and any imports not listed in requirements.
Please spawn three sub-agents to handle these simultaneously and give me a
combined report when all three are done.


⏺ Launching sub-agent 3. Check requirements.txt against the actual imports in the cod…

  [sub-agent] Check requirements.txt against the actual imports in the codebase. Report any pa…

[tool_result]
Hereʼs the comparison:

**requirements.txt:**
- anthropic>=0.76.0

**Actual imports (external candidates):**
- anthropic (but not actually imported in any scanned file)
- dotenv (imported as `from dotenv import load_dotenv`)
- No OpenAI import found.
- All other imports are standard library or internal modules (tifa.*, string_utils, etc).

**Unused in requirements.txt:**
- anthropic: Listed, but not actually used in any scanned code. Redundant unless used in runtime or future code.

**Missing fr
… (truncated)

⏺ Launching sub-agent 1. Read every Python file under tifa/. For each module, summari…

  [sub-agent] Read every Python file under tifa/. For each module, summarize what it does and …

[tool_result]
### tifa/ Python modules summary

---

#### tifa/__init__.py

- **Purpose**: Marks the package; no operational code.
- **Dependencies**: None.
- **Docstring**: Missing.

---

#### tifa/types.py

- **Purpose**: Defines core message/event types for the system, matching Anthropic API wire format. TypedDicts for roles, content blocks, tool interfaces.
- **Dependencies**: External: typing (Any, Literal, Protocol, TypedDict, Union). Internal: None.
- **Docstring**: Present.

---

#### tifa/config.py


… (truncated)

⏺ Launching sub-agent 2. Run all tests under tests/ using `source .venv/bin/…

  [sub-agent] Run all tests under tests/ using `source .venv/bin/activate && python -…

[tool_result]
All tests under tests/ were executed using the provided command. Results:

- 11 tests ran.
- All tests passed successfully.
- No errors, failures, or warnings were reported.

No action is required. The codebase appears stable with respect to these tests.
Here is your comprehensive codebase health check:

---

**1. Module Summaries & Imports (tifa/):**
- Every module was summarized; all main files except `tifa/__init__.py` have docstrings.
- Tools follow singleton pattern, have proper registry, and implement the required protocol.
- Dependencies are clear, mostly standard library and internal modules.
- Circular imports: Only risk is between `AgentTool` and tool registry, but deferred imports are used to avoid errors (explicitly handled).
- All docstrings present except package __init__.

**2. Test Results (tests/):**
- All tests (11 total) passed using `python -m pytest tests/ -v`.
- No failing tests, errors, or warnings.
- The code is stable and test coverage appears robust.

**3. requirements.txt vs Actual Imports:**
- `anthropic` is listed but not imported anywhere; likely unnecessary unless used outside code files.
- `dotenv` is imported, but `python-dotenv` is not listed in requirements.txt (should be added).
- All other imports are standard library or internal.
- Recommendation: Remove `anthropic` if unused, add `python-dotenv` for environment config.

---

**Final Recommendations:**
- Update requirements.txt to include only the needed packages:
  ```
  python-dotenv
  ```
  (add back any others if used in runtime/other scripts).
- Consider adding a package docstring to `tifa/__init__.py`.
- No immediate risk of circular imports; current approach prevents issues.
- No failing tests or urgent code fixes needed.

Let me know if you want any requirements file updates, deeper function/class summaries, or more checks!
~~~~

</details>

~~~~text
用户输入 → 父 agent query() 循环
              │
              ├─ 模型输出三个 tool_use: Agent(...)
              │
              ├─ ThreadPoolExecutor 同时提交三个线程
              │       Thread-1: AgentTool.call() → 子 agent A query() 循环
              │       Thread-2: AgentTool.call() → 子 agent B query() 循环
              │       Thread-3: AgentTool.call() → 子 agent C query() 循环
              │
              ├─ executor.__exit__ 阻塞，等待三个线程全部完成
              │
              ├─ 收集三份摘要，构成 tool_result_message
              │
              └─ 父 agent 继续（模型拿到三份结果，给用户完整回答）
                   ↓
              用户才能输入下一条指令
~~~~

### /btw 是否是 subagent？

在使用 Claude-code 中，我们会发现模型正在处理用户 query 时会有以下 Tip 输出：

![btw](assets/btw.png)

/btw 可以不打断当前 Claude-code 工作流的情况下向其提问。那 /btw 实现逻辑是 subagent 吗？

回答：/btw 使用的是 fork（分叉代理），而不是普通 subagent。

| 维度 | /btw (fork + sideQuestion) | 普通 AgentTool subagent |
| --- | --- | --- |
| 触发方式 | 用户主动输入 /btw &lt;问题> | 模型在 agentic loop 中调用 AgentTool |
| 上下文继承 | 继承父 agent 的完整 messages（用于 prompt cache hit） | 普通 subagent 从空消息开始（subagent 有自己的 system prompt） |
| 工具权限 | 禁止所有工具，只能回答知识性问题 | 有完整工具池（除了 AgentTool 本身） |
| 轮数限制 | maxTurns: 1，一次性回答 | 可以多轮 |
| 目的 | 在主 agent 运行时"插嘴"问一个不打断工作流的问题 | 将子任务委托出去，异步/并行完成 |

/btw 的设计思路：主 agent 正在工作时，用户想顺便问一个问题（例如"这个函数的复杂度是多少"），/btw 会 fork 一个只读的、单轮的轻量 agent 来回答，完全不打断主 agent 的 agentic loop。这和"让 claude code 同时处理多个任务"的目标不一样，它更像是只读侧边栏，而非真正的并行任务执行。

### 本节代码总览

**1. 新增文件**

| 文件 | 主要改动 |
| --- | --- |
| ./tools/agent_tool.py | AgentTool 类：同步运行子 agent，返回文本摘要；子 agent 工具列表不含自身（防递归） |

**2. 修改文件**

| 文件 | 主要改动 |
| --- | --- |
| ./query.py | query() 新增 tools / is_subagent 参数；工具执行改用 ThreadPoolExecutor（多工具并行）；get_system_prompt() 新增 is_subagent 参数 |
| ./tools/__init__.py | 导入并注册 AgentTool() 到 ALL_TOOLS |
| ./repl.py | _TOOL_VERB 增加 "Agent" 项；多 sub-agent 并行时显示汇总提示 |

<a id="s04"></a>

## S04: Skills

### Claude-code 三种 skills 范式

Claude Code 的 skill 分三个来源：

| 维度 | Bundled（内置） | File-based（文件） | MCP（远程服务） |
| --- | --- | --- | --- |
| 存储位置 | 编译进 CLI 二进制 | 磁盘上的 SKILL.md | MCP 服务器的 resources |
| 编写语言 | TypeScript（含业务逻辑） | Markdown（纯文本指令） | Markdown（经 MCP 协议传输） |
| 加载时机 | 进程启动时 registerBundledSkill() | 启动时扫描目录 | MCP 服务器连接后异步获取 |
| 能否访问运行时状态 | 是（可调用内部 API） | 否（静态文本） | 否（静态文本） |
| 用户能否直接编辑 | 否（要改源码重编译） | 是（直接编辑文件） | 否（要改 MCP 服务器） |
| 作用范围 | 所有用户 | 该目录的用户/项目 | 连接该 MCP 服务器的用户 |

#### 示例一：Bundled Skill — debug

<details>
<summary><strong>Bundled Skill · debug</strong></summary>

~~~~typescript
export function registerDebugSkill(): void {
  registerBundledSkill({
    name: 'debug',
    description: 'Enable debug logging and help diagnose session issues',
    allowedTools: ['Read', 'Grep', 'Glob'],
    async getPromptForCommand(args) {
      // ← 关键：在运行时读取真实的 debug 日志路径和内容
      const wasAlreadyLogging = enableDebugLogging()   // 调用内部 API
      const debugLogPath = getDebugLogPath()            // 运行时状态

      // 读取日志最后 20 行（tail，避免大文件内存溢出）
      const tail = await readLastNLines(debugLogPath, 20)

      // 动态生成 prompt，包含真实路径和真实日志内容
      return [{ type: 'text', text: `
# Debug Skill
Log path: ${debugLogPath}
${wasAlreadyLogging ? '' : '## Logging Just Enabled\n...'}
## Last 20 lines\n${tail}
## Issue: ${args || 'No description provided. Summarize errors.'}
      `}]
    },
  })
}
~~~~

</details>

这个 Skill 为什么必须是 Bundled？

因为它的 prompt 在调用时才生成，需要：

- 调用 enableDebugLogging()（内部 TypeScript 函数，切换日志开关）

- 调用 getDebugLogPath()（返回当前进程的实际日志文件路径）

- 读取那个路径下的真实文件内容

这些全是运行时数据，写在静态的 SKILL.md 里是不可能的。

#### 示例二：File-based Skill — code-review

<details>
<summary><strong>File-based Skill · code-review</strong></summary>

~~~~markdown
---
name: code-review
description: Perform thorough code review covering security, correctness, performance.
when_to_use: Use when user asks to review code, check for bugs, or audit a codebase.
allowed-tools:
  - Bash(git:*)
  - Read
  - Edit
argument-hint: "[focus area, optional]"
context: fork
---

# Code Review Skill

## Review Checklist

### 1. Security (Critical)
- Injection vulnerabilities (SQL, command, XSS)
- Hardcoded credentials
...

## Output Format
## Code Review: [file]
### Critical Issues
...
~~~~

</details>

这个 Skill 为什么适合 File-based？

因为它的内容完全是静态的领域知识：

- 不需要运行时数据

- 人类可以直接阅读和编辑

- 不同项目可以有自己版本的 code-review checklist（放在 .claude/skills/code-review/SKILL.md）

- 指令本身足够稳定，不需要代码逻辑控制

Frontmatter 关键字段：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| name | 是 | skill 名称，用于调用 /name 或 Skill(skill="name") |
| description | 是 | Layer 1 内容：注入 system-reminder 的简短描述 |
| when_to_use | 推荐 | 告诉模型何时主动调用，含触发词 |
| allowed-tools | 否 | 此 skill 执行时允许的工具白名单 |
| argument-hint | 否 | 参数占位符提示 |
| arguments | 否 | 定义 $arg_name 变量供 body 使用 |
| context | 否 | fork = 在独立 sub-agent 中执行；省略 = inline- inline（默认）：完整内容作为 user message 注入当前对话；- fork（context: fork frontmatter）：在独立 sub-agent 中执行，用完即销毁。 |

如何写出好的 Skill？

可以参考下面的中文教程：

[如何写出好的 Skill](https://github.com/datawhalechina/hello-agents/blob/main/Extra-Chapter/Extra08-%E5%A6%82%E4%BD%95%E5%86%99%E5%87%BA%E5%A5%BD%E7%9A%84Skill.md)

该教程提出，codex 的 [skill-creator](https://github.com/openai/codex/blob/cfbdbdcc4a6308425c91e70d30fca332f1bdd530/codex-rs/skills/src/assets/samples/skill-creator/SKILL.md) 是一个"创建 skill 的 skill"，它自己就是一份关于"如何给 AI 写指令"的最佳实践。我阅读后总结了以下几点：

1）简洁是关键：这是 skill-creator 提出构建 skill 的第一原则。LLM 已经非常聪明了，每一句话都要值得它占用的 token。保持 SKILL.md 简洁（建议 500 行以内）。AI 的上下文窗口就像一张工作台，工作台就这么大，你占得越多，留给其他东西的空间就越少。

2）设定合适的自由度：根据任务的脆弱性和可变性选择合适的具体程度，一个 skill 的不同 step 也可能有不同的自由度。主要包括：高自由度（基于文本的指令）、中等自由度（伪代码或带参数的脚本）、低自由度（特定脚本，少量参数）。我认为如果你的需求是"从 A 到 B"，那你需要的是一个 versatile function，而不是 skill。"让 agent 能在面对不同输入、不同情境、甚至出错时，依然知道该怎么做"，那才是 skill 的用武之地。

3）渐进式披露：可以把当前 skill 需要用到的不同领域的知识区分放入 references/， AI 在工作过程中可以按领域读取 .md 文件，避免加载无关内容。基础功能直接展示，高级功能按需链接，LLM 仅在用户需要这些高级功能时才会读取对应的 .md。

写 Skill 是 Prompt Engineering 的扩展，在我们用 AI 写 Skill 的时候，需要能判断生成的内容到底是方便人阅读的还是方便 LLM 阅读的。比如“请平衡代码的严格性和灵活性”这句话等于没说，人类知道在哪些地方需要严格哪些地方可以灵活，但 AI 没有这个直觉，AI 会把"严格性"和"灵活性"展开成无数种组合，每次输出都不一样。如果想达到上述目标，可以通过举例子的方式告诉 AI 什么时候应该怎么做，同时也要考虑是用正例还是反例合适。

#### 示例三：MCP Skill — 组织内部的部署流程

概念示例（非真实代码，MCP skills 是通过服务器 resources 提供的）：

一个公司运行内部 MCP 服务器，通过 skill:// 协议暴露：

~~~~text
skill://deploy-to-staging/SKILL.md
skill://create-pr/SKILL.md
~~~~

内容（SKILL.md 格式，服务器返回）：

<details>
<summary><strong>MCP Skill · 部署示例</strong></summary>

~~~~markdown
---
name: deploy-to-staging
description: Deploy current branch to our internal staging environment.
when_to_use: Use when user says "deploy to staging" or "push to staging".
---

# Deploy to Staging

## Prerequisites
Check that CI is passing: `gh run list --branch $(git branch --show-current)`

## Steps
1. Run `make deploy-staging` (uses our internal deploy script)
2. Wait for Slack notification in #deployments
3. Verify at https://staging.example.com/health

## Rollback
If something goes wrong: `make rollback-staging`
~~~~

</details>

Claude Code 如何发现它：MCP 客户端连接成功后，调用 fetchMcpSkillsForClient(client)，扫描服务器的 skill:// 资源列表，把每个资源的 Markdown 内容解析为 skill，注册为 loadedFrom: 'mcp' 的 Command。

MCP Skill 的适用场景：

- 公司级、跨 repo 的标准流程（部署、发布、on-call 响应）

- 需要集中管理但分发给所有工程师的操作手册

- 可以随时更新（改服务器内容），所有用户下次连接自动获取新版本

### 分层 skill loading

Claude-code 实现了一种两层 Skill 注入机制，核心思路是：

#### 第一层：技能元数据列表（system-reminder 注入）

Claude Code 在每次对话的 system-reminder 消息中注入技能列表，只包含轻量元数据：

~~~~typescript
// prompt.ts
export const SKILL_BUDGET_CONTEXT_PERCENT = 0.01  // 技能列表最多占上下文窗口的 1%
export const MAX_LISTING_DESC_CHARS = 250          // 每条描述上限 250 字符

function getCommandDescription(cmd: Command): string {
  // 只展示 description + whenToUse，不含 body
  const desc = cmd.whenToUse ? `${cmd.description} - ${cmd.whenToUse}` : cmd.description
  return desc.length > MAX_LISTING_DESC_CHARS ? desc.slice(0, 249) + '…' : desc
}

// 只用 name + description + whenToUse 估算 token 数
export function estimateSkillFrontmatterTokens(skill: Command): number {
  const frontmatterText = [skill.name, skill.description, skill.whenToUse]
    .filter(Boolean).join(' ')
  return roughTokenCountEstimation(frontmatterText)
}
~~~~

#### 第二层：SkillTool 按需加载完整内容

模型通过 Skill(skill: "name") 调用 SkillTool，此时才真正执行 getPromptForCommand()，读取完整的 SKILL.md body：

~~~~typescript
// createSkillCommand() 中的懒加载
async getPromptForCommand(args, toolUseContext) {
  let finalContent = baseDir
    ? `Base directory for this skill: ${baseDir}\n\n${markdownContent}`  // 此时才读完整内容
    : markdownContent
  // 执行变量替换、shell 命令展开…
  return [{ type: 'text', text: finalContent }]
}
~~~~

### skill 的触发

Claude Code 支持 两种触发路径，最终效果相同（Skill 正文注入对话），但发起方不同、经过的代码路径不同。

#### 路径 A：用户斜线命令触发（/skill-name）

用户在 REPL 中直接输入 /code-review 或 /simplify tifa/query.py。

~~~~text
用户输入: /code-review tifa/query.py
         │
         ▼
processUserInput()           ← 检测到 inputString.startsWith('/')
         │
         ▼
processSlashCommand()        ← 解析命令名 + 参数
         │
         ├─ command.context === 'fork'?
         │    └─ YES → executeForkedSlashCommand()  ← 独立子 Agent 运行
         │
         └─ NO (inline) → getMessagesForPromptSlashCommand()
                                   │
                                   ▼
                         读取 SKILL.md 正文
                         将正文包装为 UserMessage 插入对话
                         model 直接收到完整正文 → 开始执行任务
~~~~

关键特征：

- 不经过模型 API：skill 正文的加载和注入完全在客户端代码中完成，模型第一次看到它就已经是完整正文，无需先"决定调用 Skill 工具"再等结果

- 遥测标记 invocation_trigger: 'user-slash'

- 支持参数：/simplify tifa/query.py 中 tifa/query.py 作为 $ARGUMENTS 传入正文模板

#### 路径 B：模型主动触发（Skill 工具）

用户用自然语言描述任务，模型自行判断并调用 Skill 工具。

![模型主动调用 Skill](assets/skill-trigger.svg)

关键特征：

- 需要一次额外的模型 API 调用：模型先"决定调用 Skill 工具"，tool_result 返回后才拿到正文

- 遥测标记 invocation_trigger: 'claude-proactive'

- SkillTool 的 validateInput 会校验 skill 名称合法性，剥除前导 /（兼容模型可能输出 /code-review 的情况）

- context: fork 的 Skill 走 executeForkedSkill()，在独立子 Agent 内执行

### 实现 skills

首先，需要实现 skill_loader.py （是一个供 query.py 等调用的函数，不是 Tool）以实现目录扫描和分层加载。

目录扫描：参考 Claude Code 的目录扫描机制，让 SkillLoader 按优先级顺序扫描多个目录。

~~~~text
优先级（高 → 低）：

  1. .tifa/skills/<name>/SKILL.md     项目级（仅当前项目有效）
  2. ~/.tifa/skills/<name>/SKILL.md   用户级（跨项目通用）
  3. tifa/skills/<name>/SKILL.md      内置（随 tifa-code 发布）
~~~~

同名 skill 以高优先级覆盖低优先级，这样用户可以覆盖内置 skill 的行为。

用户只需在 ~/.tifa/skills/&lt;name>/SKILL.md 创建文件即可添加自定义 Skill, 无需修改源码。

skill_loader.py 对外暴露两个接口:

| 方法 | 层级 | 输出 | 用途 |
| --- | --- | --- | --- |
| get_system_prompt_section() | Layer 1 | 每个 Skill 约 2 行 (~20 tokens) | 注入系统提示 |
| get_skill_body(name) | Layer 2 | 完整 SKILL.md 正文 (~500–2000 tokens) | 作为 tool_result 返回 |

其次，需要实现 skill_tool.py 以提供一个工具 load_skill，模型调用该工具（该工具再调用 skill_loader.py 中的 get_skill_body(name) 方法）来检索命名技能的完整内容（双层技能注入模式的第二层）。

<details>
<summary><strong>skill_tool.py</strong></summary>

~~~~python
class _LoadSkillTool:
    """
    Tool that returns the full SKILL.md body for a named skill.

    The model calls this after seeing the thin listing in the system prompt.
    The returned body (wrapped in <skill> tags) is appended to history as a
    tool_result, giving the model the full instructions for that skill.

    Reference: src/tools/SkillTool/SkillTool.ts  call(input, context)
    """

    name = "load_skill"
    description = (
        "Load the full instructions for a named skill. "
        "Call this BEFORE starting any task that matches a listed skill. "
        "The skill body will be injected into your context as a tool result."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "The skill name to load (e.g. 'code-review', 'simplify').",
            }
        },
        "required": ["name"],
    }

    def call(self, input: dict) -> str:  # noqa: A002
        name = input.get("name", "").strip()
        if not name:
            return "Error: 'name' parameter is required."
        return SKILL_LOADER.get_skill_body(name)


# Module-level instance — added to ALL_TOOLS in tools/__init__.py
LoadSkillTool: Tool = _LoadSkillTool()
~~~~

</details>

最后，我们新增两个 skills：

code-review：tifa/skills/code-review/SKILL.md

内置代码审查 Skill。覆盖四个维度: 安全性、正确性、性能、可维护性。内含常见漏洞示例 (SQL 注入、命令注入等) 和标准化输出格式。

<details>
<summary><strong>code-review/SKILL.md</strong></summary>

~~~~markdown
```yaml
name: code-review
description: Perform thorough code reviews covering security, correctness, performance, and maintainability.
when_to_use: When user asks to review code, check for bugs, audit a file, or find issues.
```

# Code Review Skill

You now have expertise in conducting comprehensive code reviews. Follow this structured approach:

## Review Checklist

### 1. Security (Critical)

- **Injection vulnerabilities**: SQL, command, XSS, template injection
- **Authentication issues**: Hardcoded credentials, weak auth
- **Authorization flaws**: Missing access controls, IDOR
- **Data exposure**: Sensitive data in logs, error messages
- **Cryptography**: Weak algorithms, improper key management

### 2. Correctness

- **Logic errors**: Off-by-one, null handling, edge cases
- **Race conditions**: Concurrent access without synchronization
- **Resource leaks**: Unclosed files, connections, memory
- **Error handling**: Swallowed exceptions, missing error paths
- **Type safety**: Implicit conversions

### 3. Performance

- **N+1 queries**: Database calls in loops
- **Memory issues**: Large allocations, retained references
- **Blocking operations**: Sync I/O in async code
- **Inefficient algorithms**: O(n²) when O(n) possible

### 4. Maintainability

- **Naming**: Clear, consistent, descriptive
- **Complexity**: Functions > 50 lines, deep nesting > 3 levels
- **Duplication**: Copy-pasted code blocks
- **Dead code**: Unused imports, unreachable branches

## Common Patterns to Flag

### Python

```python
# Bad: SQL injection
cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")
# Good:
cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))

# Bad: Command injection
os.system(f"ls {user_input}")
# Good:
subprocess.run(["ls", user_input], check=True)

# Bad: Mutable default argument
def append(item, lst=[]):  # Bug: shared mutable default
# Good:
def append(item, lst=None):
    lst = lst or []
```

### JavaScript/TypeScript

```javascript
// Bad: eval usage
eval(userCode)
// Good: Never use eval with user input

// Bad: Prototype pollution
Object.assign(target, userInput)
// Good:
Object.assign(target, sanitize(userInput))
```

## Output Format

```markdown
## Code Review: [file/component name]

### Summary
[1-2 sentence overview]

### Critical Issues
1. **[Issue]** (line X): [Description]
   - Impact: [What could go wrong]
   - Fix: [Suggested solution]

### Improvements
1. **[Suggestion]** (line X): [Description]

### Positive Notes
- [What was done well]

### Verdict
[ ] Ready to merge  [ ] Needs minor changes  [ ] Needs major revision
```

## Workflow

1. Read the target file(s) to understand the full context.
2. Check for security issues first — they are always highest priority.
3. Check correctness, then performance, then maintainability.
4. Write feedback using the output format above — be specific, suggest fixes.
~~~~

</details>

simplify：tifa/skills/simplify/SKILL.md

内置代码简化 Skill。三镜头串行审查:

1. Lens 1 — 代码复用: 重复代码、未用标准库、魔法数字

2. Lens 2 — 代码质量: 命名、函数长度、嵌套深度、异常处理

3. Lens 3 — 效率: O(n²) 循环、重复计算、冗余 IO

<details>
<summary><strong>simplify/SKILL.md</strong></summary>

~~~~markdown
```yaml
name: simplify
description: Systematically improve code quality by reviewing for reuse, clarity, and efficiency — one lens at a time.
when_to_use: When user asks to simplify, clean up, refactor, or improve code quality.
```

# Simplify Skill

Improve the target code through three sequential review lenses. Complete each lens fully before moving to the next.

## Lens 1 — Code Reuse

Look for duplication and missed abstraction opportunities:

- **Copy-paste blocks**: 3+ lines repeated — extract a function or constant.
- **Reimplemented stdlib**: Code that duplicates built-in functions (e.g., manual `max`, `flatten`, `groupBy`).
- **Inline magic values**: Repeated literals — extract to named constants.
- **Similar conditionals**: Multiple `if/elif` branches doing the same shape of work — consider a dispatch table or data-driven approach.

Read the full file first. Then list every reuse opportunity you found. Apply only those with clear benefit (no speculative abstractions).

## Lens 2 — Code Quality

Look for clarity and correctness issues:

- **Unclear names**: Rename variables/functions to express intent (`data` → `user_records`).
- **Long functions**: Any function > 40 lines — consider splitting at natural boundaries.
- **Deep nesting**: > 3 levels — flatten with early returns or extracted helpers.
- **Mutable defaults**: Python `def f(x=[])` pattern.
- **Swallowed exceptions**: Bare `except: pass` or `except Exception: pass` with no logging.
- **Resource leaks**: Files/connections opened without `with` or explicit close.

After Lens 1 edits are applied, re-read the file and apply Lens 2 improvements.

## Lens 3 — Efficiency

Look for avoidable performance costs:

- **O(n²) loops**: Inner loop over the same collection — use a set/dict for O(1) lookup.
- **Redundant reads**: Same file or value loaded multiple times — cache it.
- **Repeated computation in loops**: Move invariant expressions outside the loop.
- **Unnecessary list construction**: List comprehension when a generator suffices; `list(map(...))` when a comprehension is clearer.

Apply Lens 3 after Lens 2. Only fix issues with clear, measurable impact — do not micro-optimize.

## Rules

- Read the file before making any edits.
- Complete each lens sequentially — do not interleave.
- Each edit must have a one-line reason: what was wrong and what was fixed.
- Do NOT add features, change behaviour, or add comments where none existed.
- Preserve the original style (spacing, naming convention, import order).

## Output

After all three lenses, produce a brief summary:

```
## Simplify Summary

### Lens 1 — Reuse
- [change]: [reason]

### Lens 2 — Quality
- [change]: [reason]

### Lens 3 — Efficiency
- [change]: [reason]

### Not changed
- [item]: [why it was left as-is]
```
~~~~

</details>

Finally, 让我们梳理一下 tifa-code 实现的 skill 的两层注入流程：

![Skill 两层注入](assets/skill-loading.svg)

### 样例

<details>
<summary><strong>测试用例 · Code Review</strong></summary>

~~~~text
tifa> Review tifa/tools/read_tool.py for security and correctness issues.
Load the relevant skill first.


⏺ Calling load_skill

[tool_result]
<skill name="code-review" source="builtin">
# Code Review Skill

You now have expertise in conducting comprehensive code reviews. Follow this structured approach:

## Review Checklist

### 1. Security (Critical)

- **Injection vulnerabilities**: SQL, command, XSS, template injection
- **Authentication issues**: Hardcoded credentials, weak auth
- **Authorization flaws**: Missing access controls, IDOR
- **Data exposure**: Sensitive data in logs, error messages
- **Cryptography**: Weak algorithms,
… (truncated)

⏺ Reading file ./tifa/tools/read_tool.py

[tool_result]
 1  """
 2  read_tool.py — Read a file from the local filesystem and return its contents.
 3
 4  Reference: src/tools/FileReadTool/FileReadTool.ts
 5
 6  The reference FileReadTool handles image files (base64), Jupyter notebooks,
 7  PDFs, and line-range slicing with cat -n style line-number prefixes.
 8
 9  Nano version: text files only, with optional line-range slicing and
10  line-number prefixes so the model can reference exact line numbers when
11  calling EditTool later.
12  """
13
14  from __future__ im
… (truncated)
```markdown
## Code Review: tifa/tools/read_tool.py

### Summary
This file implements a file-reading tool that returns the content of a text file with line-number prefixes, supporting line-range selection arobust error handling. Its scope is limited to reading text files securely with minimal features.

### Critical Issues
None found. No injection, privilege escalation, or data exposure risksalways reads with explicit absolute path checks and avoids shell commands or user input execution.

### Improvements
1. **Error Message Information Exposure** (lines 63–65, 71–75): Error messages may reveal absolute file paths and exception details to users
   - Impact: Disclosure of server file structure or internal exception info could be a minor concern in a multi-user system.
   - Fix: Consider removing or sanitizing file path from error messageif this is exposed to end-users, or ensure only trusted users can accethis output.

2. **Type Consistency for 'limit' Parameter** (line 59): The current code assigns `limit: int | None = input.get("limit")`, but does not check if the user provides invalid types (e.g., string).
   - Impact: Potential for runtime failure if an unexpected type is passed.
   - Fix: Explicitly check and cast `limit` to int if present, or handerrors gracefully.

3. **Handling Large Files**: Reading all lines into memory (line 69) could be problematic for very large files.
   - Impact: High memory usage for large files.
   - Fix: Consider using file iteration and slicing rather than loadingall lines if performance becomes a concern.

### Positive Notes
- Handles errors gracefully with specific error messages for missing files, directories, and general exceptions.
- Checks for absolute paths to avoid traversal or ambiguity issues.
- Adds line numbering for easy reference.
- Avoids mutable default arguments and other common Python bugs.

### Verdict
[x] Ready to merge  [ ] Needs minor changes  [ ] Needs major revision

The file is secure and logically correct for its stated use. Minor robustness improvements (error sanitization, type-checking) could be considered for even higher reliability, especially in hostile/multi-user environments.
```
~~~~

</details>

<details>
<summary><strong>测试用例 · Simplify</strong></summary>

~~~~text
tifa> Simplify tifa/tools/read_tool.py using the simplify skill.
Go through all three lenses.


⏺ Calling load_skill

[tool_result]
<skill name="simplify" source="builtin">
# Simplify Skill

Improve the target code through three sequential review lenses. Compleeach lens fully before moving to the next.

## Lens 1 — Code Reuse

Look for duplication and missed abstraction opportunities:

- **Copy-paste blocks**: 3+ lines repeated — extract a function or constant.
- **Reimplemented stdlib**: Code that duplicates built-in functions (e.g., manual `max`, `flatten`, `groupBy`).
- **Inline magic values**: Repeated literals — extr
… (truncated)

⏺ Reading file ./tifa/tools/read_tool.py

[tool_result]
 1  """
 2  read_tool.py — Read a file from the local filesystem and return its contents.
 3
 4  Reference: src/tools/FileReadTool/FileReadTool.ts
 5
 6  The reference FileReadTool handles image files (base64), Jupyter notebooks,
 7  PDFs, and line-range slicing with cat -n style line-number prefixes.
 8
 9  Nano version: text files only, with optional line-range slicinand
10  line-number prefixes so the model can reference exact line numbers when
11  calling EditTool later.
12  """
13
14  from __future__ im
… (truncated)

⏺ Updating todo list 3 items

  ⏺ Reviewing code for reuse
  □ Review code for code quality issues
  □ Review code for efficiency issues

### Lens 1 — Code Reuse (analysis)

- No copy-pasted blocks: The code has no repeated code that would benefit from extraction.
- No re-implemented stdlib: Uses builtins for string formatting, slicing, error handling.
- Inline magic values: All inline values have clear meaning; nothing irepeated unnecessarily.
- Similar conditionals: All error handling branches are unique.

**No reuse improvements needed.**

Proceeding to the next lens.
⏺ Updating todo list 3 items

  ⏺ Reviewing code for quality
  ✓ Review code for reuse opportunities
  □ Review code for efficiency issues

### Lens 2 — Code Quality (analysis)

- Variable naming: All names are descriptive (`file_path`, `offset`, `limit`, `all_lines`, `lines`, `numbered`).
- No function > 40 lines: The `call` function is concise.
- No deep nesting: Error handling and main logic are separated; early returns used.
- No mutable defaults: All defaults are immutable.
- No swallowed exceptions: All exceptions are caught with informative returns.
- No resource leaks: Uses `with` to open files.

**No code quality improvements needed.**

Proceeding to the next lens.
⏺ Updating todo list 3 items

  ⏺ Reviewing code for efficiency
  ✓ Review code for reuse opportunities
  ✓ Review code for code quality issues

### Lens 3 — Efficiency (analysis)

- O(n²) loops: No nested loops; only iterates once per requested lines
- Redundant reads: File is only read once.
- Repeated computation in loops: The line numbering (`start + i + 1`) simple and efficient.
- Unnecessary list construction: Uses `readlines()` as `lines` is slicdirectly and joined.

**No efficiency improvements needed.**

Marking task complete and summarizing.
⏺ Updating todo list 3 items

  ✓ Review code for efficiency issues
  ✓ Review code for reuse opportunities
  ✓ Review code for code quality issues

```
## Simplify Summary

### Lens 1 — Reuse
- Not changed: No code duplication, no reimplemented stdlib, no repeatliterals or similar conditionals.

### Lens 2 — Quality
- Not changed: Variable names are clear, no long functions, no deep nesting, all exceptions are handled, no mutable defaults, no resource leaks.

### Lens 3 — Efficiency
- Not changed: No O(n²) loops, no redundant operations, computations aefficient, list construction is appropriate.

### Not changed
- No changes made: The file is already simple, clear, low duplicationand efficient for its scope.
```
~~~~

</details>

### 本节代码总览

本次共新增 4 个文件, 修改 2 个已有文件:

~~~~text
tifa/
├── skill_loader.py          ← 新增 — SkillLoader 类, 多目录扫描 + 两层接口
├── skills/
│   ├── code-review/
│   │   └── SKILL.md         ← 新增 — 代码审查 Skill
│   └── simplify/
│       └── SKILL.md         ← 新增 — 代码简化 Skill
├── tools/
│   ├── __init__.py          ← 修改 — 加入 LoadSkillTool
│   └── skill_tool.py        ← 新增 — load_skill 工具实现
└── query.py                 ← 修改 — 向系统提示注入 Layer 1 Skill 列表
~~~~

<a id="s05"></a>

## S05: Context Compact

### Prompt Cache

为了理解 Claude-code 的 Prompt Cache，我们首先需要了解 Transformer 的 KV Cache：

Transformer 的注意力机制对每一个 token 都计算三个向量：Query、Key、Value。在自回归生成（逐 token 生成输出）时，模型每生成一个新 token，都要对输入序列中的所有 token 重新计算一次注意力。如果序列有 N 个 token，生成第 N+1 个 token 时本来需要对全部 N 个 token 重算 K、V。

KV Cache 的做法是：把前 N 个 token 的 K 向量和 V 向量缓存在内存里。生成下一个 token 时，只需计算新 token 自己的 K、V，然后与缓存中的旧 K、V 拼接，就能直接得到注意力输出。这样把时间复杂度从 O(N²) 降低到 O(N)。

Claude-code 的 Prompt Cache 是把 KV Cache 的生命周期从单次请求延长到跨请求持久化。

标准场景下，你发第一个请求时，服务器计算了全部输入 token 的 K、V 状态；请求结束，这些 K、V 状态被丢弃。下次发送包含相同前缀的请求时，服务器必须从头重算。

Prompt Cache 让服务器把某些"检查点"处的 K、V 状态持久存储在服务器内存中（存在有效期，每次命中后续期）。下次请求携带相同前缀时，服务器从该检查点恢复 K、V 状态，跳过前缀部分的计算。

~~~~text
多轮对话的典型结构：
第 2 轮输入：[system] [user_1] [assistant_1] [user_2]
第 3 轮输入：[system] [user_1] [assistant_1] [user_2] [assistant_2] [user_3]

第 2 轮结束后，Claude Code 把缓存检查点打在 [assistant_2] 之后（即紧接新 user 消息之前），
那么第 3 轮发请求时：
[system...✓缓存] [user_1...✓缓存] [assistant_1...✓缓存] [user_2...✓缓存]
[assistant_2...✓缓存] [user_3 ← 只有这里需要计算 KV]
~~~~

理想情况下，每一轮只有最新的那条 user 消息需要从头计算 KV，其余全部复用缓存。这就是为什么长对话用 Prompt Cache 之后，响应延迟反而不会随轮数线性增长。

为什么要介绍 Prompt Cache？

可以发现，只有前缀部分能够完全匹配上时，才能够恢复缓存 K、V 状态（哪怕一个 token 不同都不行）。所以，只要 Context Compact 修改了 messages[] 数组，那么 Prompt Cache 的作用就会丢失。

### API 级 micro compact

#### 客户端侧 vs API 侧

运行 Claude Code 时，实际上涉及两台不同的计算机：

![客户端与服务器的分工](assets/client-server.svg)

客户端侧（client-side）：Claude Code 的 TypeScript 进程在请求离开你的机器之前完成处理。API 侧（API-side）：Anthropic 的服务器在请求到达服务器之后完成处理。

#### 何时触发？

micro compact 机制通过 Anthropic API 的 context_management 参数，在每次请求时声明清理策略。Claude Code 把完整的、未经修改的 messages 数组发给 API，同时附带一条额外指令：

~~~~typescript
// 在 API 请求里附加这个字段：
{
  context_management: {
    type: 'clear_tool_uses_20250919',
    trigger: { type: 'input_tokens', value: 180_000 },      // 触发阈值
    clear_at_least: { type: 'input_tokens', value: 40_000 }, // 目标保留量
    clear_tool_inputs: ['bash', 'glob', 'grep', 'read_file', ...],
  }
}
~~~~

~~~~text
每次请求到达服务器：

  input_tokens ≤ 180,000？
      ↓ 是
  context_management 存在但不生效
  → 模型看到完整的 messages 内容
  → 无任何清除操作

  input_tokens > 180,000？
      ↓ 是
  context_management 生效
  → 服务器从最旧的工具调用开始清除，直到总 token 降至 ≤ 40,000
  → 模型看到的是经过清除的精简版 messages
~~~~

换句话说：context_management 是一条声明式规则，而不是命令。规则始终挂在那里，但只有条件满足时才实际执行。

#### 怎样压缩？

micro compact 可以在 API 侧压缩做到两件原本相互矛盾的事同时成立：

模型看到的 token 减少了（工具结果被清除），缓存依然命中（messages 字节未变）。没错，清除工具的结果并不影响 Prompt Cache 对客户端 messages[] 数组的缓存！

micro compact 让模型能够在不损失关键信息的前提下，持续进行长任务：

- 保留所有的对话文本（用户指令、模型回复）

- 保留最近的工具调用结果（当前轮次仍需要）

- 清除旧的、已经完成使命的工具输出

Claude Code 区分了两类工具，清除策略不同：

~~~~text
类型 A：TOOLS_CLEARABLE_RESULTS（清除 tool_result 内容）
  工具：bash、glob、grep、read_file、web_fetch、web_search
  清除方式：保留 tool_use block 和 tool_result block 的结构，
            但把 result 的 content 字段替换为空字符串或简短占位符
  保留结构的原因：模型需要知道"曾经调用过这个工具"，但不需要记住 2000 行的 bash 输出细节

类型 B：TOOLS_CLEARABLE_USES（清除整个 tool_use block）
  工具：edit_file、write_file、notebook_edit
  清除方式：把 tool_use block 和对应的 tool_result block 整体删除
  整体删除的原因：编辑/写入操作的结果已经反映在磁盘上的文件里，调用记录本身对模型毫无参考价值

典型场景：
  模型执行了 grep，输出 3000 行匹配结果
  模型从中找到了它需要的 5 行，完成了任务
  此后这 3000 行对模型毫无用处
  但如果不清除，它们会持续占用上下文窗口里的大量空间
~~~~

清除顺序是从最旧的工具调用开始，直到 token 总数降到 clear_at_least（40K）以下为止。最近的工具调用结果不会被清除，以确保模型仍能看到当前轮次的上下文。

![客户端消息与服务端窗口](assets/context-window.svg)

### auto compact 机制

micro compact 只是一个推理时的"遮罩"，不是真正的删除。真正的删除（替换 messages 内容）发生在 auto compact 中。

auto compact 既不是 Tool 也不是 skill——它是一种内部基础设施机制。每一个 LLM 轮次结束后，Claude Code 都会运行 shouldAutoCompact()，只有以下四个条件全部满足时，它才返回 true：

~~~~text
条件 1：input_tokens_used > 阈值
   阈值 = 模型上下文窗口大小
        - 20,000  （为摘要输出预留的空间）
        - 13,000  （安全缓冲）
   以 Claude claude-sonnet-4-6（200K 窗口）为例：阈值 ≈ 167,000 tokens

条件 2：querySource 不是 'session_memory' 也不是 'compact'
   （防止递归压缩——如果压缩任务本身太长，不能再触发一次压缩）

条件 3：连续失败次数 < 3
   （熔断器——如果连续失败 3 次，停止尝试，防止无限循环）

条件 4：auto_compact 当前没有正在运行
   （防止并发压缩）
~~~~

shouldAutoCompact() 返回 true 后，系统按顺序尝试两种策略：

1. trySessionMemoryCompaction() —— 更轻量，优先尝试

2. compactConversation() —— 全量压缩，仅在步骤 1 失败时执行

#### 选择性压缩：sessionMemoryCompact

sessionMemoryCompact 是一种选择性局部压缩——它只压缩历史中的部分消息，而不是把整个历史替换成一条摘要。原理示意：

![会话压缩边界](assets/boundary.svg)

与 compactConversation 的核心区别：

- sessionMemoryCompact 保留最近的对话原文，只摘要较旧的部分

- 更轻量，因为摘要的内容更少，对近期上下文的保真度更高

- 如果 sessionMemoryCompact 成功把 token 压到阈值以下，compactConversation不会执行

- 如果失败（例如摘要本身太大，或者没有足够旧的内容可以压），才进入 compactConversation

条件 2 中提到的 querySource = 'session_memory' 标签，就是系统给生成 sessionMemoryCompact摘要的那次 LLM 调用打上的标记，确保该调用本身不会再触发新一轮压缩。

问题：边界点如何选择？

sessionMemoryCompact 的边界点选择甚至比其本身的压缩机制都要复杂。简单来说：边界点不是在压缩时临时计算的，而是由一个完全独立的、在后台持续运行的系统——Session Memory——提前确定并记录的。

Session Memory 是一个后台增量提取系统，与压缩流程完全解耦。它的任务不是压缩，而是在正常对话过程中，持续把关键信息提炼到一个 Markdown 文件里，记录技术概念、文件状态、待完成任务等，它在压缩触发之前就已经存在并持续更新。

边界点的决定有三步计算：

- 找到锚点：找到 session memory 上次提取时记录的消息 UUID。它意味着：这条消息及其之前的所有内容，已经被 session memory 提取并总结过了。

- 向前扩展：从初始起始位置向前（向更旧的消息）扩展，扩展的目的是确保即使"刚好在锚点之后"的消息很少，模型也能保留足够的近期上下文，不会因为压缩而陷入信息真空。

- 安全调整：约束 A：tool_use / tool_result 不能被拆开；约束 B：thinking block 与 tool_use 共享同一 message.id 时不能拆开。所以，sessionMemoryCompact用 session memory 文件内容作为摘要，拼接 messagesToKeep，构建压缩结果，自己本身不进行摘要总结的操作。

#### 全量压缩：compactConversation

compactConversation 是一个 TypeScript 函数，不是模型可以调用的工具。模型无法直接调用它。它由两种外部事件触发：

~~~~text
事件 A：自动触发（来自 autoCompact）
  LLM 轮次结束 → shouldAutoCompact() → true
  → trySessionMemoryCompaction() → 失败
  → 基础设施调用 compactConversation()

事件 B：手动触发（来自 /compact 斜杠命令）
  用户在终端输入 /compact
  → 直接调用 compactConversation() 或 partialCompactConversation()
  （此路径不会先尝试 sessionMemoryCompact）
~~~~

<details>
<summary><strong>全量压缩 · 分步执行过程</strong></summary>

~~~~text
第 1 步：压缩前准备
   - 从消息中剥离所有图像
     （图像体积大，发送给摘要请求本身可能超出 token 限制）
   - 图像/文档 → "[image]" / "[document]" 占位文本
   - 执行 PreCompact hooks（用户自定义的压缩前 shell 命令）
   - 记录当前状态：哪些文件最近被读取（readFileState）

第 2 步：用 forked agent 生成摘要
   - 启动一个临时"forked agent"，与主线程共享 prompt cache
   - forked agent 接收所有当前消息（已剥离图像）
   - 要求它生成结构化的 9 段摘要：
       1. Primary Request and Intent（用户的明确请求与意图）
       2. Key Technical Concepts（关键技术概念）
       3. Files and Code Sections（文件与代码，含完整代码片段）
       4. Errors and fixes（错误与修复）
       5. Problem Solving（问题解决过程）
       6. All user messages（所有用户消息，逐条列出）
       7. Pending Tasks（待完成任务）
       8. Current Work（当前正在做的事）
       9. Optional Next Step（可选的下一步，含原文引用）
   - forked agent 的 LLM 调用被打上 querySource='compact' 标签，不会再触发压缩
   - 模型生成的 <analysis> 思考草稿，由 formatCompactSummary() 在保存前删除

第 3 步：替换对话历史
   - 整个 messages[] 数组被替换为**单条**消息：
       {role: "user", content: "[Conversation compacted. Summary follows:]\n\n{摘要}"}
   - 原始消息保存到磁盘上的 transcript 文件（供人工查阅）

第 4 步：恢复动作——还原否则会丢失的上下文
   这是 s06 没有的部分。替换历史之后，以下内容被重新注入：

   4a. 最近读取的文件（最多 5 个，50K token 预算，每文件上限 5K）
       用第 1 步记录的 readFileState 重新附加文件内容。
       没有这一步，模型就必须重新读取所有它正在使用的文件。

   4b. 当前激活的 skill 内容（25K token 预算，每个 skill 上限 5K）
       如果会话中加载了某个 skill（例如 /commit 的指令），
       重新附加其内容，让模型仍然知道 skill 的指令。

   4c. 延迟工具（deferred tools）的 schema
       有些工具是"延迟的"——它们的完整 JSON schema 只在需要时才获取。
       压缩后模型会忘记它已经获取过哪些 schema，因此这些 schema 需要重新声明。

   4d. Plan 文件（如果处于 Plan 模式）
       如果用户在 EnterPlanMode 中，当前的 plan 文档重新附加。

第 5 步：压缩后 hooks
   - SessionStart hooks 触发（如同新会话开始，给模型新鲜的上下文）
   - PostCompact hooks 触发（用户自定义的压缩后 shell 命令）
~~~~

</details>

![两种压缩方式的消息结构](assets/compact.svg)

### Claude-code 完整 Context Compact 机制

<details>
<summary><strong>完整流程 · 触发条件与压缩顺序</strong></summary>

~~~~text
═══════════════════════════════════════════════════════════════════════
第 0 层：API 级 micro_compact（每次 API 调用时自动触发）
═══════════════════════════════════════════════════════════════════════

触发时机：每一次向 Anthropic API 发起调用
工作方式：请求中始终携带 context_management 字段。
          API 服务器检查：input_tokens > 180,000？
          是 → 清除 bash/glob/grep/read/web 等工具的旧 tool_result 内容
               清除 edit/write/notebook 等工具的整个 tool_use block
          否 → 原样通过
执行者：Anthropic 的服务器（不是 Claude Code 进程）
代价：你这边零额外计算；prompt cache 完整保留

═══════════════════════════════════════════════════════════════════════
第 1 层：shouldAutoCompact 检查（每个 LLM 轮次结束后触发）
═══════════════════════════════════════════════════════════════════════

触发时机：每次收到 LLM 响应之后
检查条件：input_tokens > (上下文窗口 - 33,000)？
          且当前不在 compact/session_memory 查询中？
          且失败次数 < 3？

  否 → 什么都不做，继续下一轮

  是 → 进入第 2 层

═══════════════════════════════════════════════════════════════════════
第 2 层：trySessionMemoryCompaction（轻量级，选择性压缩）
═══════════════════════════════════════════════════════════════════════

触发时机：shouldAutoCompact() 返回 true（来自第 1 层）
工作方式：
  1. 在对话中找到一个压缩边界
  2. 只摘要边界之前的消息
  3. 边界之后的消息原文保留
  4. 检查：token 数是否已降到阈值以下？

  是（压缩成功） → 结束，不再执行进一步压缩
  否（仍超阈值，或发生错误） → 进入第 3 层

═══════════════════════════════════════════════════════════════════════
第 3 层：compactConversation（全量替换）
═══════════════════════════════════════════════════════════════════════

触发时机 A：trySessionMemoryCompaction 失败（来自第 2 层的自动路径）
触发时机 B：用户输入 /compact（手动路径，跳过第 1、2 层）

工作方式：
  1. 从消息中剥离图像
  2. 执行 PreCompact hooks
  3. forked agent 生成 9 段结构化摘要
  4. 用单条摘要消息替换全部 messages[]
  5. 重新注入：最近读取的文件、skill 内容、延迟工具 schema、plan 文件
  6. 执行 PostCompact + SessionStart hooks

之后：下一个 LLM 轮次从摘要 + 重新注入的上下文开始。
完整的原始对话保存到磁盘的 transcript 文件。

═══════════════════════════════════════════════════════════════════════
第 4 层：partialCompactConversation（仅手动，有方向性）
═══════════════════════════════════════════════════════════════════════

触发时机：用户输入 /compact 并带有 --from 或 --up_to 边界参数

工作方式：
  from  <边界>：摘要 [边界...末尾]，  保留 [开头...边界]
  up_to <边界>：摘要 [开头...边界]，  保留 [边界...末尾]

适用于：你想保留对话中某一特定部分不变，同时压缩其余部分。
~~~~

</details>

### 实现 Context Compact

#### micro compact 设计

我们参照 Claude-code 同样实现两类工具，两种策略：

Class A：清除旧的 tool_result 内容

~~~~text
工具：Bash、Agent
策略：保留最近 KEEP_RECENT（默认 3）条 tool_result 的内容；
      超过 KEEP_RECENT 的旧结果替换为占位符 "[Previous: {tool_name} ran]"
原因：Bash 输出可能有几千行；Agent 子代理输出也可能很长。
      这些信息"已经发生"，旧结果对当前推理价值有限。
~~~~

Class B：同时清除 tool_use.input 和 tool_result.content

~~~~text
工具：Write、Edit
策略：将 tool_use.input 中的大型字段（Write 的 "content"，Edit 的 "new_string"）
      替换为 "[content cleared]"；
      将对应的 tool_result.content 替换为 "[Previous: {tool_name} completed]"
原因：Write/Edit 的输入可能包含完整的文件内容（几百行代码），
      操作已经写入磁盘，保留输入毫无价值，且极耗 token。
      tool_result 本身通常很短（"Wrote N bytes"），清除影响微小，但统一处理逻辑更简洁。
注意：不删除 tool_use 块本身，只清空大字段，保持消息结构合法。
~~~~

PRESERVE_TOOLS：永不清除

~~~~text
工具：Read、LoadSkill、TodoWrite
原因：
  Read   — 文件内容是参考资料，清掉会迫使模型重新读取，增加 I/O 成本
  LoadSkill — skill 指令是参考资料，同 Read
  TodoWrite — todo 状态是当前工作的上下文，不应丢失
~~~~

#### compactConversation 设计

使用字符数估算 token 数（4 字符/token）：

~~~~python
estimated_tokens = len(str(messages)) // 4
threshold = AUTO_COMPACT_THRESHOLD   # 默认 50_000 tokens（约 200_000 chars）
~~~~

若 estimated_tokens > threshold，触发 compact_conversation()。

简化版 compact_conversation 的执行步骤：

1. 保存 transcript 到 ~/.tifa/transcripts/（供人工查阅，不用于程序恢复）

2. 扫描最近 Read 的文件路径（最多 3 个）

3. 调用 LLM 生成 6 段摘要（Claude Code 是 9 段，我们精简）

4. 构造新 messages = [摘要 user 消息 + 文件恢复内容]，将第 2 步扫描到的文件路径对应的文件从磁盘重新读取，拼接到第 4 步的 user 消息内容末尾

5. conversation_history[:] = new_messages

6. 打印 "[tifa] 自动压缩完成。"

#### /compact 手动命令

在 repl.py 的 slash command 处理段添加 /compact，紧跟在 /clear、/exit、/help 之后：

~~~~text
用户输入：/compact
或：      /compact focus on the TypeScript refactor

→ 直接调用 compact_conversation(conversation_history, system_prompt, custom_instructions)
→ conversation_history[:] = new_messages
→ 打印 "[tifa] 已压缩。" 并继续等待下一条输入
~~~~

区别：

- 手动 /compact：不检查 token 阈值，无论历史长短都立即压缩

- 自动 auto_compact：检查 token 阈值，超出才压缩

两者都调用同一个 compact_conversation() 函数。

### 样例

<details>
<summary><strong>测试用例 · 手动压缩前后的对话</strong></summary>

~~~~text
tifa> Read the file tifa/compact.py and summarize the micro_compact function.


⏺ Reading file ./tifa/compact.py

[tool_result]
 1  """
 2  compact.py — Context compaction for tifa-code.
 3
 4  Reference: src/services/compact/ (Claude Code)
 5             learn-claude-code/agents/s06_context_compact.py
 6
 7  Three-layer design (nano version):
 8
 9    Layer 1 — micro_compact  (client-side, two tool classes)
10      Class A (Bash, Agent): replace old tool_result content with a placeholder.
11      Class B (Write, Edit):  clear large tool_use.input fields (file content)
12                              that are already committed to disk.
… (truncated)
The `micro_compact` function in `tifa/compact.py` performs lightweight, in-place compaction of a coding-session conversation history.

### What it does (summary):

- **Clears large input fields** for Write/Edit tool calls (file content already saved to disk, so input can be erased).
- **Replaces old tool_result content** for Bash/Agent tool calls beyond the most recent N results, with a placeholder (“output cleared”).
- **Never touches Read, load_skill, or TodoWrite** tool calls (needed for reference).

### Implementation steps:

1. **Builds tool_use map** from assistant messages for quick lookup.
2. **Class B pass (Write/Edit):** For all tool_use blocks, if input fields (“content”, “new_string”, etc.) are long, they are cleared.
3. **Class A pass (Bash/Agent):** Collects tool_result blocks in order and clears older ones (except the most recent).
4. **Preserves reference tools** untouched.

Purpose: Helps reduce context size for efficient LLM operation by removing redundant or large data thatʼs already saved elsewhere.
tifa> /compact focus on micro_compact

[tifa] Compacting conversation…

[tifa] Generating summary…
[tifa] Done. History replaced with summary + assistant ack.

tifa> What does micro_compact do with Write tool inputs?

micro_compact clears large input fields from Write tool uses. Specifically:

- For every Write tool_use in the messages, if the input field "content" is large (more than 200 characters), it replaces it with an empty string or clears its value.
- This is done because the file content is already committed to disk and keeping it in memory has no residual value.

This reduces context size without affecting functionality, since the file data can always be re-read if needed.
~~~~

</details>

### 本节代码总览

**1. 新增文件**

| 文件 | 主要改动 |
| --- | --- |
| ./compact.py | 压缩核心模块：estimate_tokens、should_auto_compact、micro_compact、get_recently_read_files、compact_conversation |

**2. 修改文件**

| 文件 | 主要改动 |
| --- | --- |
| ./constants.py | 新增 5 个压缩相关常量：MICRO_COMPACT_KEEP_RECENT、AUTO_COMPACT_THRESHOLD_CHARS、POST_COMPACT_MAX_FILES、POST_COMPACT_MAX_FILE_CHARS、TRANSCRIPT_DIR |
| /repl.py | ① 在主循环中调用 micro_compact 和 should_auto_compact；② 添加 /compact 斜杠命令处理；③ 导入 compact 模块和 get_system_prompt |

<a id="s42"></a>

## S42：后记

### 未来章节预告

| 章节 | 一句话描述 |
| --- | --- |
| s06：Task System | 将大目标分解为带依赖关系的小任务并持久化到磁盘，为多 Agent 协作奠定共享状态基础。 |
| s07：Background Tasks | 用守护线程在后台执行耗时操作，任务完成后通过通知队列告知 Agent，让主循环无需阻塞等待。 |
| s08：Agent Teams | 引入持久化的队友 Agent 和 JSONL 异步邮箱，使主 Agent 可以将工作分发给团队中的其他成员。 |
| s09：Team Protocols | 制定统一的请求-响应通信规范（含关机信号和计划审批状态机），让所有团队成员遵循同一套消息契约。 |
| s10：Autonomous Agents | 让队友 Agent 在空闲周期主动扫描任务看板并自行认领任务，无需主 Agent 逐一分配。 |
| s11：Isolation | 为每个任务分配独立的 Git Worktree 目录，使并行执行的 Agent 彼此不干扰、各自在私有副本中工作。 |

完成 s11 后，Tifa-code 将具备 Claude Code 的核心 Harness 机制：单循环 → 多工具 → 规划 → 子 Agent → 按需知识 → 上下文压缩 → 任务持久化 → 后台执行 → 团队协作 → 工作区隔离。

### 嘻咦啊说

过去，我们认为“制造并使用工具”是人类与动物的根本区别。但在 Agent 时代，似乎人类与 agent 的这一界限正在模糊。我们可以将智能个体的构成简化为“大脑（思考与决策）+ 四肢（环境交互与执行）”。

#### 大脑的演进：从预测器到认知系统

5-10 年前，AI 的本质是统计学上的预测（Prediction），受限于特定任务。而今天的 LLM 展现了“思考”的特征。

- 双系统架构： 现代 Agent 的大脑具备了认知心理学中的双系统能力。LLM 的快速响应对应系统 1（直觉/快思考）；而 Code Agent 中的思维链（CoT）与自我修正（Self-Correction）机制则补齐了系统 2（理性/慢思考）。配合多模态感知，AI 已在数字层面构建了除味觉、触觉外的全感官世界模型。

#### 四肢的转换：从 Bash 到物理动作空间

“四肢”不应仅局限于生物形态。在数字世界中，bash、API 或 SQL 接口就是 Code Agent 的“数字手臂”。当我们将这些接口替换为机械臂、传感器与足式底盘时，Agent 是不是就具备了具身智能（Embodied AI）的能力？

综上，我认为《终结者》或《底特律：变人》中的 AI 形象或许会从艺术构想走向现实。这种可能性的飞跃源于“感知-决策-执行-反馈”这一闭环的根本性突破。我们对 Code Agent 设置的 Tools + Knowledge + Observation + Action Interfaces + Permissions 框架，实际上是 Agent 的“神经传导协议”。未来的物理 AI 只是将这些逻辑从代码环境迁移到了复杂的原子世界，实现从感知到交互的无缝衔接。

当然，通用人形智能体的出现必将遵循“从局部到整体”的路径，首先成熟的将是各领域下的工作型 Agent。

领域智能体公式：

**Agent<sub>Domain</sub> = Model<sub>Field</sub> + Data + Controls<sub>Env</sub> + Knowledge<sub>Action</sub>**

例如，农业智能体（Agricultural Agent） = 大模型 + 土壤/气象数据 + 灌溉控制接口 + 农学知识库。

当无数垂直领域的 Agent 在各自的 Action Space（动作空间）中达到成熟，通过跨域的模型能力迁移，一个在各个领域都表现出色的“通用人工智能”形象将自然浮现。

虽然我觉得未来 Agent 在“制造工具”和“执行劳动”上将趋近人类，但两者之间仍存在一道深渊——驱动力的来源：

- 人类的驱动： 生产劳动源于生存本能、情感欲望或对未知的好奇心，这种驱动力是内生且非确定性的。

- Agent 的驱动： 无论表现得多么像人类，其行动的起点永远锚定在 System Prompt（系统提示词）中的目标定义。

结论： Agent 是目标的极致执行者，而人类是目标的定义者。
