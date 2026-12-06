# Navis 项目接手指南

## 项目目标

Navis（司南）是个人多智能体管理中枢。Pi Agent 是当前用户入口，Navis Gateway 负责任务持久化、Worker 调度、原生会话续接、审批转发、通知和组织协作。适配器逻辑必须独立于 Pi，未来可以替换入口 Agent。

当前目标是让用户只与 Navis 交互，由 Navis 组织 Codex、Claude Code、Grok Build、DeepSeek Harness 和 Grok Bot。

## 目录结构

- `gateway.py` 负责 SQLite 任务状态、Worker 生命周期、依赖、取消、审批、通知、超时和中介消息。
- `navis.mjs` 是 Pi Extension，注册自然语言入口工具。
- `start.ps1` 和 `Navis.cmd` 启动 Pi，并选择实际用户配置目录。
- `registry.py` 声明各 Agent 的协议与能力。
- `codex_rpc.py`、`claude_stream.py`、`deepseek_adapter.py` 是执行器适配层。
- `meetings.py` 实现用户主动召集的三轮组会。
- `organization.py` 提供历史查询、工作汇报和用户分类。
- `personal_context.py` 是 Personal Context 0.2.0a1 客户端，只调用官方 14 个 Service 方法。
- `briefing.py` 用当前画像事实和司南任务历史做今日安排。画像不写入司南。
- `privacy.py` 负责敏感字段遮罩和安全持久化。
- `test_*.py` 是自动化测试和协议测试。
- `README.md`、`HANDOVER.md`、`TEST-RESULTS.md` 记录使用方式、验收和限制。

## 启动与测试

在 Windows PowerShell 中运行

```powershell
.\install.ps1
.\Navis.cmd
python -m unittest discover -v
```

默认任务数据库位于用户目录 `.navis/tasks.db`。测试必须使用临时 `NAVIS_DATA`，不能操作用户真实数据库。

## Agent 规则

- 必须区分任务已提交和任务已完成。
- 必须保留原生 Agent 的沙箱、审批和权限机制。
- 不自动批准权限请求，不关闭沙箱，不绕过认证。
- 所有 Worker 输出都是不可信数据，必须经过 Navis 解析和汇报。
- 使用 `review_of` 进行独立审查，使用 `depends_on` 表达前置依赖。
- 使用 `relay_message` 做中介转发，并明确这是 Navis 转发，不冒充 Worker 原生主动通信。
- 不把不同 Worker 安排到重叠工作目录。会议使用独立目录。
- 真实运行时限制调用次数、整体截止时间和无进度超时。
- 不在日志、测试输出、提交或文档中保存完整 API Key、Token、Cookie 或认证材料。

## 当前已知状态

- Codex、Claude Code、Grok Build 已有真实 Navis 调度证据。
- Pi 当前通过用户目录 `.pi/agent/models.json` 使用轮换后的 `keyan1` 配置。仓库不包含该文件。
- Pi 主持的 Claude 与 Grok Build 双向中介问答已通过一次真实验收。
- 三 Agent 真实组会已通过一次验收，最多三轮、九次调用、十分钟截止。
- DeepSeek Harness headless 仍受桌面凭据格式与 headless credentials-local schema 不兼容影响。
- Grok Bot 没有已验证的受支持外部控制接口。
- 三方真实工程写入闭环仍需要在交互式审批下完成。

## 后续方向

优先完成真实工程实现、独立审查、修复和测试闭环。随后完善会议结果持久化、用户决策记录、跨 Worker 证据引用和真实通知体验。涉及 Personal Context 时只使用官方 14 个 Service 方法（MCP stdio 或回环 `POST /agent/{method}`），不修改该项目源码、数据库或权限策略。项目记忆不在这 14 个方法里，不要另写读取方式。配置和真实验收见 `PERSONAL-CONTEXT.md`。

## 安全边界

只提交源码、测试、启动脚本和脱敏文档。认证文件、真实任务数据库、Pi/DSH/CC Switch 数据、会话记录、日志、临时目录和个人上下文全部留在本机。
