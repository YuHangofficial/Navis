# 司南 Navis

双击 Navis.cmd，输入「司南，让 Codex 检查这个项目，完成后告诉我」。重装依赖请运行 install.ps1。启动器使用 Pi 的当前认证与模型配置，可用 NAVIS_PI_MODEL 指定模型。

可说「继续刚才的任务」「现在有哪些任务」「取消刚才的任务」或「让 Claude 独立审查刚才的交付物」。任务目录应明确。并行写任务使用独立目录；同一目录及其父子目录互斥。原生会话追加在上轮结束后执行。

后台 worker 独立于 Pi。SQLite 默认位于用户主目录 .navis/tasks.db，NAVIS_DATA 可选择独立数据目录。Pi 在交互模式显示审批选择，按事件序号接收状态更新。使用一个活动的 Pi 交互窗口；异常发生在消息注入和确认之间时仍可能重报。遇到未知状态时网关保留目录占用。

授权任务目录内，Codex app-server 使用 sandbox workspace-write 与 approvalPolicy on-request：目录内读写和沙箱内命令不逐项询问，目录外和提权仍交给 Pi。Claude 使用 --permission-mode acceptEdits、--permission-prompts host，以及有限的 --allowedTools。目录内写入因此可以无人值守完成。Claude 的 print 模式对目录外写入会在发出 can_use_tool 之前直接拒绝，这种结果记为失败，不能在 Pi 里补批准。Grok Build 使用 --permission-mode acceptEdits，另加 --allow Edit(./**)、Write(./**) 和该任务目录的绝对路径规则；headless 下 acceptEdits 本身不会放行 Write。Grok 的 streaming-messages-json 没有可停靠的权限事件，规则未覆盖的调用会明确失败。沙箱保持开启。Grok Bot 状态为 BLOCKED_UNSUPPORTED_INTERFACE。

请参阅 TEST-RESULTS.md 中的本机实测结果、SECURITY.md 中的密钥轮换步骤及 CHANGELOG.md。
## Phase 3 日常使用

可以输入「汇报昨天的工作和今天待处理的事项」「找出上周由 Codex 做的那个任务」「这个任务延期」或「等前一个完成后再做下一项」。历史按北京时间取自然日和周一开始的一周。用户分类记录与实际取消或分配是独立操作。审查由 review_of 绑定来源，提示中附带来源目录的只读副本，不把来源目录加入可写范围。依赖由 depends_on 绑定前置任务，前置失败或取消会阻止后续执行。

也可以说「昨天留下什么，今天做什么」。司南会对照 Personal Context 里的当前事实和自己的任务历史给出建议。你再选：我自己做、交给执行者、一起做、推迟或取消。`classify_task` 仍然只记录决定。长期事实留在 Personal Context，待确认的提交还不是已保存。配置和真实验收见 PERSONAL-CONTEXT.md。

第五个 Worker 为本机 DSH headless。优先发现 DSH_HOME 或用户主目录 .dsh 下已安装的 profile CLI，可通过 NAVIS_DSH_ENTRY 指定原生入口。该 profile 每次新建会话。现有凭据文件与 CLI 解析器不兼容。状态和恢复步骤见 HANDOVER.md、USER-ACTIONS.md。

事件采用至少一次投递，在原 Pi 保存会话中根据任务 ID 和序号去重。切换到全新会话时可能重报。Pi 的普通轮次、权限弹窗和入口离线期间，持久化状态仍由 SQLite 保存。

## Phase 4 live status

Claude Code and Grok Build can be dispatched through Navis and can read isolated project files. The two can run concurrently in separate directories. DeepSeek Harness still stops during local credential parsing because the installed parser requires a string-valued top-level version. Grok Bot has no verified supported external interface. Check `TEST-RESULTS.md` and `HANDOVER.md` for the current evidence and limits.
Phase 5 新增同项目成员回复转发与通信查询，可要求司南将一名成员的已记录问题转交另一成员原会话。真实验收限制见 TEST-RESULTS.md。
打开 Navis.cmd 后说「司南，召集所有可用成员开组会，议题是当前项目验收」。司南收集三轮真实发言后汇总，重大分工由用户决定。
