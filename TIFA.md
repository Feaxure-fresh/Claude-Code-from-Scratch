# Tifa-Code

用 Python 实现的 [Claude Code](https://claude.ai/code) 微型版本——一个运行在终端里的个人编程助手。

Tifa-Code 以简洁可读的 Python 代码还原了 Claude Code 的核心 Harness 机制：智能体循环、工具注册表、并行子智能体、上下文压缩和按需技能加载。每个模块都包含 `Reference:` 注释，指向 Claude Code 对应的源文件。

[学习笔记](README.md)

---

## 环境要求

- Python 3.10+
- OpenAI（或兼容代理）**或** Anthropic 的 API Key

---

## 安装

```bash
# 1. 克隆仓库
git clone git@github.com:Feaxure-fresh/Claude-Code-from-Scratch.git
cd Claude-Code-from-Scratch

# 2. 创建并激活虚拟环境
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 3. 安装 tifa-code（同时注册 tifa 命令）
pip install -e .

# 4. 配置 API Key
cp .env.example .env
# 用编辑器打开 .env，填入你的密钥
# 注意：.env 是隐藏文件（文件名以 . 开头）
# macOS Finder 中按 Command + Shift + . 可显示/隐藏隐藏文件
```

---

## 配置

将 `.env.example` 复制为 `.env` 并填写：

| 变量                  | 默认值               | 说明                          |
| ------------------- | ----------------- | --------------------------- |
| `LLM_PROVIDER`      | `openai`          | 选择后端：`openai` 或 `anthropic` |
| `OPENAI_API_KEY`    | *(openai 时必填)*    | OpenAI API Key              |
| `OPENAI_BASE_URL`   | *(留空)*            | 可选代理地址；留空则使用 OpenAI 官方接口    |
| `OPENAI_MODEL`      | `gpt-4.1`         | 模型名称                        |
| `ANTHROPIC_API_KEY` | *(anthropic 时必填)* | Anthropic API Key           |
| `ANTHROPIC_MODEL`   | `claude-opus-4-6` | 模型名称                        |

---

## 使用方法

```bash
tifa                        # 启动交互式 REPL
tifa "列出当前目录的文件"    # 一次性模式——执行单条指令后退出
python -m tifa              # 虚拟环境已激活但 PATH 未配置时的替代方式
```

### 斜杠命令

| 命令                 | 说明                |
| ------------------ | ----------------- |
| `/help`            | 显示帮助              |
| `/clear`           | 清空对话历史            |
| `/compact [focus]` | 将历史压缩为摘要（可附加焦点提示） |
| `/exit` 或 `/quit`  | 退出                |

---

## 快速上手示例

### 分析工具源码并生成说明报告

输入 `tifa` 启动 REPL，输入以下提示词：

```
tifa> 请分析当前目录下 ./tifa/tools/bash_tool.py 中的 Bash 工具，分析其作用，生成报告并保存在当前目录下，命名为 bash_tool_explanation.md。
```

Tifa-Code 的内部执行流程：

1. **Read 工具** — 读取 `./tifa/tools/bash_tool.py` 的源码
2. **Write 工具** — 将分析报告写入 `bash_tool_explanation.md`（相对路径自动解析为绝对路径）

生成的 `bash_tool_explanation.md` 示例内容：

```markdown
# Bash 工具说明

## 功能概述
BashTool 在当前工作目录中执行 shell 命令，并返回 stdout + stderr 的合并输出。

## 核心参数
- `command`（必填）：要执行的 shell 命令字符串
- `timeout`（可选）：超时秒数，默认 120 秒

## 返回行为
- 命令成功：返回标准输出内容
- 命令失败：返回 "Exit code N:\n<错误信息>"
- 超时：返回超时提示信息
...
```

## 添加自定义技能

1. 在 `tifa/skills/<技能名>/` 下新建目录
2. 添加包含技能说明的 `SKILL.md` 文件
3. 重启 `tifa`——技能会自动出现在系统提示词中

---

## License

MIT
