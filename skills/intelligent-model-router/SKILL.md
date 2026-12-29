---
name: intelligent-model-router
description: Route a task to the cheapest capable Claude model, or show routing cost report, model availability and configuration.
argument-hint: "[task | report | doctor | config | verify <cmd>]"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/imr.py" *)
---
Request: $ARGUMENTS

If the request is `report`, `doctor`, `config` or `verify <cmd>`, run it and show the output with no commentary:
`python3 "${CLAUDE_PLUGIN_ROOT}/imr.py" <request>`

Otherwise it is a task. Follow the `[IMR]` directive attached to this message; if there is none, do the task yourself.

Rules when delegating:
- One foreground `Agent` call with a self-contained prompt: goal, known paths, constraints. The agent does not see this conversation.
- Trust its STATUS line. Do not redo, re-read or re-verify its work; relay the outcome in at most 3 lines.
- Escalate only when an `[IMR]` message says so. Earlier findings are handed over automatically.
