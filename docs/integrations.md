# Integrations: LangGraph, Google ADK, A2A and FINOS Workspace

Līlāvatī does not try to replace agent frameworks. It provides validated finance tools over MCP
that any framework can call, and the examples below show the same task running in each.

* **LangGraph** loads Līlāvatī's MCP tools with `langchain-mcp-adapters` and runs them in a
  `create_react_agent` graph with a checkpointer.
* **Google ADK** loads them with `McpToolset` inside an `LlmAgent`.
* **A2A**: the ADK agent can be served over the Agent2Agent protocol (`to_a2a`), so agents built
  with other frameworks can delegate finance tasks to it.

These three were run end to end on 2026-11-19 with `gemma-4-31b-it` via the Gemini API. The
model's final answer quoted the exact tool outputs (bond clean price 95.0485, call price 8.3633).
LangGraph produced an empty final message in 1 of 2 runs, after correct tool calls.

## FINOS Workspace

[FINOS Workspace](https://workspace.finos.org/) is a self-hosted dashboard with an AI agent. It is a FINOS Labs
project, Apache-2.0, with v0.1.0 dated 23 December 2026. `examples/integrations/finos_workspace.py` is a backend for it that
serves a credit app from one local address:

| Address | What it is |
| :--- | :--- |
| `/widgets.json`, `/apps.json` | three widgets (covenant headroom, smallest curing repayment, Merton default probability) and one dashboard |
| `/widgets/...` | each widget as HTML, or as rows for the agent with `raw=true`, with the engine's validation status |
| `/mcp` | the fixed-income MCP tools over streamable HTTP; each widget is linked to the tool behind it |

**Status:** checked against Workspace's v0.1.0 documentation and its JSON Schema for `widgets.json`, with the MCP
tools called over HTTP (`tests/test_finos_workspace.py`). It has not been run inside a Workspace deployment.
It binds to `127.0.0.1`, has no login, and its default inputs are illustrative.
[Tutorial 16](tutorials/16_credit_dashboard_in_finos_workspace.md) builds it up and lists what can go wrong.

Not included: a custom agent (Workspace's `agents.json`), and dashboards written through its MCP Companion,
whose access tokens do not expire and give the holder the user's dashboard access.

## Commands and notes

See [`examples/integrations/README.md`](https://github.com/revendrat/lilavati/blob/main/examples/integrations/README.md)
for commands, the dependency note (LangGraph's MCP adapter needs `mcp<2`, so its client runs in a
separate environment) and security notes. MCP client configuration for Claude Code and Claude
Desktop is in [Using the MCP servers](mcp-setup.md).
