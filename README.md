# Leo Memory

本地聊天记忆系统，用于**导入、存储、处理、检索**你与 AI 的对话记录。

## 设计目标

- **本地优先**：单个 SQLite 文件，无需外部数据库
- **三层记忆**：
  - **情景记忆（Episodic）**：完整对话与消息
  - **语义记忆（Semantic）**：摘要、话题、提取的事实
  - **程序记忆（Procedural）**：从对话中识别出的偏好与规则
- **可检索**：基于 SQLite FTS5 的全文搜索（关键词/BM25）
- **Agent 友好**：提供 CLI，适合自动化导入与上下文构建

## 架构

```text
┌─────────────┐     ┌──────────────┐     ┌─────────────────┐
│ JSON 导入   │ ──► │ SQLite 存储  │ ──► │ FTS5 全文检索   │
│ (Cursor等)  │     │ conversations│     │ messages/memories│
└─────────────┘     │ messages     │     └─────────────────┘
                    │ memories     │              │
                    └──────────────┘              ▼
                           ▲               ┌─────────────────┐
                           │               │ context 命令    │
                    ┌──────────────┐       │ 生成 prompt 片段 │
                    │ 处理管道     │       └─────────────────┘
                    │ 摘要/话题/偏好│
                    └──────────────┘
```

## 快速开始

### 安装

```bash
pip install -e .
pip install -e ".[dev]"   # 可选：开发依赖
```

### 初始化数据库

默认数据库路径：`~/.leo/memory.db`

```bash
leo-memory init
```

### 导入示例对话

```bash
leo-memory import examples/sample_chat.json --process
```

### 常用命令

```bash
leo-memory list
leo-memory show 1
leo-memory search 记忆系统
leo-memory process
leo-memory memories --kind preference
leo-memory context "用户偏好"
leo-memory stats
```

## 导入格式

支持 JSON 文件，最小结构如下：

```json
{
  "title": "可选标题",
  "source": "cursor",
  "external_id": "可选唯一 ID（用于去重）",
  "messages": [
    {"role": "user", "content": "...", "timestamp": "2026-07-07T12:00:00+00:00"},
    {"role": "assistant", "content": "..."}
  ]
}
```

也兼容以下变体：

- 顶层 `transcript` 数组（Cursor 风格导出）
- 消息字段 `text` / `author` / `type`

## 记忆提取规则（v0.1）

当前版本使用**轻量规则引擎**（不依赖 LLM）：

| 类型 | 说明 |
|------|------|
| `summary` | 每个会话一条：消息统计 + 起始话题 |
| `topic` | 从用户消息中提取以 `?` / `？` 结尾的问题 |
| `preference` | 匹配「希望/想要/总是/不要」等偏好表达 |

后续可扩展：接入本地/云端 embedding，实现语义检索与 RRF 混合排序。

## 与 Cursor 集成建议

1. 定期导出对话为 JSON，放入固定目录
2. 用脚本调用 `leo-memory import ... --process`
3. 在新对话前运行 `leo-memory context "当前任务关键词"`，将输出粘贴到 system prompt 或用户消息中

## 开发

```bash
pytest
```

## 路线图

- [ ] Markdown / 纯文本导入
- [ ] 向量检索（sqlite-vec + 可选 embedding）
- [ ] Windows 计划任务 / Cursor Hook 自动同步
- [ ] Web UI 浏览与搜索
