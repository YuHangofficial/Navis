# Phase 3 agent interfaces

Checked on Windows on December 5, 2026. Registry entries describe interfaces. Credential validity and authenticated inference remain unverified for these probes.

| Agent | Installed evidence | Gateway implications |
| --- | --- | --- |
| DeepSeek Harness | Installed npm package `@deepseek-ai/dsh` 0.1.0-rc.6 returned launcher help in a stripped environment. Matching `dsh-headless/lib/index.js` creates a fresh session, selects the profile's default provider and model, flushes the session, and exits 0 on a completed turn. DSH NEXT desktop was also present under `D:/dsh/app`. | Use one-shot CLI stdout. Native resume and interactive approval forwarding are unavailable through the inspected driver. The desktop executable and npm CLI are separate launch targets. |
| Grok Build | `grok --version` returned 1.0.70. Local help advertises `-p`, `--output-format streaming-messages-json`, `--resume` and `agent stdio`. Login help lists device-code and browser OAuth. | Keep the existing CLI route. Current credential validity is unknown. A credential error should fail the task. |
| Grok Bot | Windows registered the desktop app as `electron.app.Grok Bot`. The local data directory contains daemon and approval metadata. No supported external conversation submission or resume contract was verified. | Keep dispatch disabled. Leave daemon credentials and private desktop state untouched. |

## Gateway integration

1. Import `AGENTS` from `registry.py` for the known names and interface metadata in gateway discovery and submission validation. Reject Grok Bot before scheduling. Report executable discovery, authentication and live turn verification separately.
2. For `deepseek`, configure trusted absolute paths to Node and the installed `@deepseek-ai/dsh/lib/bin.js`. The inspected entry was under `%LOCALAPPDATA%/npm-cache/_npx/1e7f6d9597241db0/node_modules/`. Cache contents can change. Pin a reviewed installation for deployment. Pass both paths, task and optional session to `deepseek_adapter.command` before accepting a task. It returns the existing `(argv, stdin_text)` pair. Launch directly with shell disabled in the requested work directory.
3. Enable dispatch only with a separately provisioned clean DSH home/profile and verified credential source. Supply a deliberate child environment, excluding inherited provider credentials. The profile selects its own provider and may persist sessions. Use a fresh test account/profile and isolated data directory for eventual live validation. Never log argv, raw stderr, provider configuration or auth headers.
4. Route DeepSeek stdout as plain UTF-8 text. Drain stdout and stderr separately, retain the existing timeout, process-tree and cancellation handling, then pass the exit code and stdout to `outcome`. Apply existing privacy filtering before storing or displaying final text. Preserve cancellation precedence. Reject resume and approval-forward requests for this route. Validate native profile permissions before allowing tool-using jobs.
5. From the workspace run `python -B -m unittest -v test_adapters`. These tests use temporary files and synthetic outcomes. The gateway imports database initialization code, so the tests import the standalone modules directly. Authenticated end-to-end delivery and gateway wiring remain pending.
## 网关实测补记

Phase 3 已将三个接口接入点（注册、原生进程启动和终态解析）接入 gateway.py。DSH NEXT 的本地上次使用目录指向用户主目录 .dsh。其中 profiles/node_modules 的 DSH 版本与缓存 CLI 均为 0.1.0-rc.6。真实 Pi 调度任务 0dedc6c5 在模型调用前因 credentials-local 对顶层 version 的字符串要求而失败。未获得文件内容。Grok Build 最小请求明确返回未登录。
