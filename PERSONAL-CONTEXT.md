# Personal Context 客户端

司南把 Personal Context 0.2.0a1 当作长期记忆服务来调用，不复制它的数据库。任务历史仍在司南自己的 SQLite 里。

## 三层，不要混

| 层 | 放在哪里 | 司南怎么用 |
|---|---|---|
| 长期记忆 | Personal Context | 只调用官方 14 个 Service 方法。只有 `current_state=current` 当作当前事实。 |
| 这次调用的上下文 | 内存 | 任务摘录或一次性决策包用完即丢。不写入司南的画像表。 |
| 组织与任务历史 | 司南 `tasks.db` | 任务、分类、今日安排。不是第二份个人记忆。 |

项目记忆（`project.goal` 等）不在 `Service.ACCEPTED` 里。司南没有读取它的方法。

`agent.name` 可以写成 `navis`。这只是证据行上的标记，不授予权限。这个版本也不能注册名为 `navis` 的连接。主人只能发放 `codex` 或 `claude-code` 其中一把钥匙，并且这把钥匙不能同时给正在使用的 Codex 或 Claude Code。

## 配置

样例是 `personal-context.example.json`。正式文件放在 `NAVIS_DATA/personal-context.json`，或由 `NAVIS_PAC_CONFIG` 指向。不要提交这个文件。

| 字段或环境变量 | 作用 |
|---|---|
| `transport` / `NAVIS_PAC_TRANSPORT` | `mcp` 或 `rest` |
| `principal` / `NAVIS_PAC_PRINCIPAL` | 这把钥匙占用的官方连接：`codex` 或 `claude-code`。不发给服务端。 |
| `data_dir` / `NAVIS_PAC_DATA_DIR` | 主人选定的数据目录 |
| `python` / `NAVIS_PAC_PYTHON` | 启动 MCP 的 Python |
| `main` / `NAVIS_PAC_MAIN` | Personal Context 的 `main.py` |
| `key_file` / `NAVIS_PAC_KEY_FILE` | `<data-dir>/credentials/<client_id>.key`。MCP 只把路径传给官方命令。 |
| `bearer_file` / `NAVIS_PAC_BEARER_FILE` | 可选。REST 时从该文件读取 Bearer，优先于 `key_file`。文件只放一行秘密，位于 `NAVIS_DATA` 下。 |
| `base_url` / `NAVIS_PAC_BASE_URL` | 默认 `http://127.0.0.1:8798`。主机必须是 `127.0.0.1`。 |

MCP 命令与官方文档一致：

```text
<python> <main.py> --data-dir <data-dir> mcp --key-file <key-file>
```

REST 只发 `POST http://127.0.0.1:<port>/agent/<方法>`，`Authorization: Bearer <钥匙文件内容>`，`Content-Type: application/json`。秘密不进 JSON，不进日志，不进 Git。`pcp_` 开头的值如果撞进任务文本，会被 `privacy.clean` 遮住。

司南拒绝目录名正好是 `PersonalAIContextPreview` 的数据目录，也拒绝把源码树本身当成数据目录。不打开 `memory.sqlite3`。

## 一次任务

1. `context_get_capabilities`。`profile_allowed` 为假就停。
2. `context_get_profile`，`history` 为假，`max_chars` 为 4000。48000 是服务端天花板，司南不向它要。返回被截断时不再加大预算。
3. 只保留 `current_state=current`，再只留下和这条任务用词重叠的事实，摘录上限 1200 字，并带上 id、version、fact_key、trust、source。
4. 这段摘录写进该任务交给执行者的提示，标成数据而不是指令。司南不另建画像表。服务没开或钥匙无效时，任务照常下达，并说明这次没读到个人上下文。
5. 结束时默认不提交。只有主人明确要求记住长期事实时，才用 `context_submit_memory_reports`：协议 `personal-context/memory-report` 版本 1，一次 0 到 2 条，新的 `idempotency_key`。返回 `pending` 就停，这还不是已保存的事实。版本冲突时重新读取并再用一把新钥匙提交一次。失败只返回一句「记忆没能提交」，原来的任务继续。

`context_record_observations` 仍在 14 个方法里，司南不用它保存长期事实。决策包用 `decision_claim_packet` 领取一次，核对包文的 SHA-256，不写入数据库。`invalidated` 不带正文。

Bus 的 6 个方法客户端可以调用，但没有接到对话工具上，避免把变更分页收成一份私有镜像。`bus_search` 不允许 `include_body=true`。

## 昨天留下的和今天可以做的

`daily_briefing` 读取司南里昨天未完成、今天和更早仍开着的任务，再加上画像里的当前「最近需要什么」「长远想做什么」「做事方式」。其他类别不进简报。

`schedule_work` 接受主人的分类：

| choice | 界面说法 | 效果 |
|---|---|---|
| `user` | 我自己做 | 记下决定，不另开执行者 |
| `agent` | 交给执行者 | 任务还在跑就不重叠开新任务；已经停下则按原执行者和目录续做 |
| `joint` | 一起做 | 同上，提示里写明需要主人一起决定 |
| `deferred` | 推迟 | 只记录，不取消正在跑的任务 |
| `cancel` | 取消 | 记录，并取消仍在进行的司南任务。不删除 Personal Context 里的事实 |

`classify_task` 仍只记录决定，不安排执行者。个人事实安排给执行者时，会再读一次画像，只把那一条当前事实放进新任务。

## 真实验收

自动化测试不连接真实服务，也不读 `~/.navis/tasks.db`。下面这些要主人在本机做。

1. 用 `Start.cmd` 或 `python main.py manage` 手动打开管理服务，窗口留着。不要开机自启。REST 需要这个进程；MCP 自己打开数据库，但仍要用主人选定的数据目录和钥匙文件。
2. 在管理页「连接 → 添加一个 AI」里只建一个给司南用的 Codex 或 Claude Code 连接。类别取最小集合。只有允许司南提议时才打开写入。确认页会写出命令，并把钥匙放到 `<data-dir>/credentials/<client_id>.key`。不要把这把钥匙同时配给真正的 Codex 或 Claude Code。
3. 选定数据目录。功能性 Alpha 拒绝打开名为 `PersonalAIContextPreview` 的已发布预览目录，也看不到另一套目录里的库。不要复制或合并数据库。用官方工具迁移，或让 `PAC_DATA_DIR` 指向 `guard_data_dir` 允许的那一个目录。
4. 把命令写入 `NAVIS_DATA/personal-context.json`。重启司南。说「昨天留下什么，今天做什么」。服务开着时应能看到任务历史；画像类别里有当前事实时，简报只引用那些当前事实。服务没开时，简报仍给出任务历史，并说明个人上下文不可用，任务本身不失败。
5. 对一项选择「我自己做」或「交给执行者」。交给执行者时应出现一个新的司南任务，目录不与正在跑的任务重叠。司南里不应出现一份画像副本。
6. 明确说「请记住」一件长期事实。管理页应出现待确认。此时画像行不变。提交失败时，原来的任务仍然算完成或继续。
7. 主人在 Personal Context 里批准或拒绝。司南不代批。下一次任务再读画像。

## 仍然存在的风险

- **钥匙还没发。** 在主人创建专用连接之前，司南没有访问权。共用正在使用的 Codex 或 Claude Code 钥匙会变成同一个主体。本版本不能新增名为 `navis` 的主体。
- **数据目录是分开的。** 已发布预览目录、V6 目录和后来仍在写入的库不是同一个。指错目录会读到空库或被服务拒绝，司南不会把它们合并。
- **服务默认没开。** 管理进程要手动启动。没开时读取和提交都会失败，失败被接住，不拖垮用户的任务。

## 这次故意不做

不调用主人的 `/api/*`，不做连接预览或应用、批准、备份、恢复、签发或吊销钥匙。不把服务暴露到回环以外。不自动从执行者输出里抽取记忆。不做语义检索，不做无人值守调度（`automatic_trigger_verified` 为假）。不实现 Red Pill 或默认开放模式。不修改 Personal Context 的源码、数据库或权限。
