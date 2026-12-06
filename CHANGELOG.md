# Phase 2 · 2026-12-05

- Codex 改用双向 app-server stdio，Pi 显示原生审批选项。默认 read-only 与 on-request。
- 默认 Claude CLI 增加流式 host 权限协议，命名 profile 保留旧调用方式。真实 Claude 审批仍待验证。
- SQLite 增加审批记录、带序号的状态通知、工具请求去重和独立审查来源。
- Windows Job Object 随 worker 退出回收执行器。超时默认一小时，可设置 NAVIS_TIMEOUT_SECONDS。
- 修正自定义 PI_CODING_AGENT_DIR 导致启动器选错模型的问题。
- 加入凭据遮罩、泄露防护测试及真实 Pi 消息观察脚本。
## Phase 3 · 2026-12-05

本轮增加第五个 Worker DeepSeek Harness、任务依赖、事件消费租约、重启后的同一 Pi 会话去重、分类决策和按时间查询的工作汇报。修复 worker 重复认领、取消与完成竞态、凭据字段遮罩和审批状态过期问题。真实运行限制见 HANDOVER.md 和 USER-ACTIONS.md。

## 2026-12-05 Phase 4

- Added live verification evidence for Claude Code and Grok Build through independent CLI and concurrent Navis dispatch.
- Recorded the rotated `cc-switch-deep-seek` [redacted configuration fingerprint]
- Recorded that `keyan1` remains stale in the Pi models file and requires user-side propagation.
- Recorded the DeepSeek Harness credentials schema blocker and preserved the no-modification boundary.
Phase 5 增加 relay_message、list_messages 和 SQLite 通信记录。修正 DSH 凭据格式诊断。
Phase 5 增加主动组会、当前轮次等待、分层超时和用户 Pi 配置选择。Pi 主持的跨厂商问答与三方会议通过真实验收。
