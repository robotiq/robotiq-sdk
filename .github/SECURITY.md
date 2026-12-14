# Security policy

## Reporting a vulnerability

Email github@robotiq.com with the subject "Security report". Please do not open a public issue or pull request for a vulnerability, and do not publish it before we have answered you.

Please include:

- what you found, and where: the file, and the plugin version in the `plugin.json` of `claude-plugin/robotiq-connector/.claude-plugin` or of `openai-plugin/robotiq-connector`;
- the steps to reproduce it;
- what an attacker could do with it;
- how we can reach you.

We read every report, investigate it with reasonable care, and tell you what we decide. We ask you to give us a reasonable time to fix a problem before you make it public.

## What counts

A flaw in either plugin that could make the gripper move before the user has confirmed the safety notice, run code that the README of the plugin does not describe, or send data to a place that it does not name.

## What this covers

- The plugin, in `claude-plugin/robotiq-connector`, and the marketplace file `.claude-plugin/marketplace.json`.
- The plugin in `openai-plugin/robotiq-connector`, and the marketplace file `.agents/plugins/marketplace.json`.
- The program the plugin starts, `robotiq-mcp`, with the compiled bindings it carries. Its source is in this repository, in `grippers/mcp`, and its reports come to the same address.

- The rest of this repository, the SDKs and tools of the other products: report to the same address.

It does not cover Claude or Claude Code (report those to Anthropic), Codex or ChatGPT (report those to OpenAI), `uv` (report it to Astral), or the open-source libraries the program depends on (report them to their maintainers).

## Supported versions

Only the latest version of the plugin, and the latest release of the rest of this repository. A fix ships as a new version: update to the latest one.
