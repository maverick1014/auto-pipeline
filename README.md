# auto-pipeline

A way to run coding agents so you can read the result, trust it, and not get interrupted.
A main manager agent talks to you, and workers do the coding in the background.

## Install

Claude Code on your own computer, from your shell (installs for all your repos):

```
claude plugin marketplace add maverick1014/auto-pipeline
claude plugin install auto-pipeline@auto-pipeline
```

Or inside Claude Code: `/plugin marketplace add maverick1014/auto-pipeline`, then `/plugin install auto-pipeline`. That one lets you pick the scope: all your repos, or only this project.

Set your Language in Configure; the defaults fit the other settings. Open Claude Code in that
repo. Run `/auto-pipeline:init` once, then paste the permissions block it prints into
`.claude/settings.json` (a plugin cannot add permission rules for you):

```
Bash(git push origin --delete *)
Bash(git branch -d *)
Bash(git worktree remove *)
Bash(git worktree prune)
Bash(orca worktree rm *)
Bash(orca terminal close *)
```

Setup asks whether to use auto-pipeline in all repos or only selected ones; change it later with `bin/agent-init.sh --scope ...` (or rerun `/auto-pipeline:init`).

Cloud sessions (claude.ai/code): the agent handles them with cloud-pack. Nothing to do here.

## With or without Orca

- With Orca: big tasks get a task manager each, in its own terminal and worktree, and several run in parallel. Small tasks run as fast-lane deputies, side by side, each in its own worktree.
- macOS Terminal (Runtime setting `terminal`, also found by itself): `bin/agent-runtime.sh` opens, reads and closes a session, each a tab of one Terminal window (`launch`, `read <window id>`, `close <window id>`); watch, tell, resume and merge manage these sessions; the cleanup sweep does not close their windows.
- Without Orca (plain Claude Code): the main manager runs a big task itself, with worker subagents, no extra terminals. Small tasks still run in parallel as fast-lane deputies, each in its own worktree and branch.

## Commands

| Command | What it does |
|---|---|
| `/auto-pipeline:init` | One-time project setup. Prints the permissions block. |
| `/auto-pipeline:settings` | Show the settings as a table. |
| `/auto-pipeline:todo` | Show every open task, wait, to-do and parked question in one table. |
| `/auto-pipeline:question` | List the questions waiting for you and take your answers. |
| `/auto-pipeline:close-case` | Settle one finished case, or wrap up the whole repo. |
| `/auto-pipeline:clean-up` | List rubbish docs and outdated lines, remove only what you say yes to. |
| `/auto-pipeline:slim-testcase` | Measure the tests of a repo, merge duplicates and make the slow ones cheaper, with an audit that no check is lost. |
| `/auto-pipeline:slim-markdown` | Keep the files agents read short and exact: one term per concept, the technical term instead of a long description, a proof that no rule is lost. |
| `/auto-pipeline:teach-me` | Ask anything about this repo. It is explained in plain, simple words right in this chat, and you can keep asking follow-up questions. |
| `/auto-pipeline:update` | Typed by you only. Pulls the new plugin version, reloads this session and confirms the version (`all`: the other stale sessions too, CEO or main manager only). |
| `/auto-pipeline:city` | Start the agent city visualiser and print its URL. |
| `/auto-pipeline:design-plan` | Plan or rethink a design from the real flow: numbered questions, each with options and a recommendation, never framed on your own idea. |
| `/auto-pipeline:flow-diagram` | Draw a flow diagram of the agents in the approved style (role tags on top, one diagram, nothing below). |
| `/auto-pipeline:spec-page` | Make a spec page as an Artifact in one standard format (7 types, shared frame, light and dark, your brand colour). |
| `/auto-pipeline:assign-ceo` | Typed by you only. Makes this session the CEO of the machine: every attested message it sends counts as your words in every repo. In a cloud session: makes this chat the one you talk to (`ceo_always=on` in `agent_repo.conf`: every chat you open in that repo is, nothing to type); it gives your work to one agent session per repo (list: `ceo_github_repos=<owner>/<name>,...` in `agent_repo.conf`), several repos at once, and asks you before each merge (`ceo_publish=auto`: it publishes finished work by itself, and still asks for data, money, missing checks and app builds). |
| `/auto-pipeline:unassign-ceo` | Typed by you only. Removes the CEO. |
| `/auto-pipeline:assign-child-repo` | Run in a parent repo: `<repo-name>` makes that repo its child (`--remove` undoes it). A child repo is run by its parent's main manager as if it were a folder of the parent; a session opened in the child alone still works. |
| `/auto-pipeline:build-rules` | Typed by you only, never on a timer. Set up or audit a repo's rule docs (CLAUDE.md, ARCHITECTURE.md, ADRs) and check that agents read them. |
| `/auto-pipeline:design-slots` | Choose which of the repo's own agents fills each design slot (brief, examples, mock, domain, architect). |
| `/auto-pipeline:cloud-pack` | Lay the pipeline into a repo as committed files, so cloud sessions (claude.ai/code) get it too. |
| `/auto-pipeline:release-playstore` | Build a signed Android bundle and upload it to Google Play Console. Asks for your word at each store step. |
| `/auto-pipeline:release-appstore` | Build an iOS archive and deliver it to App Store Connect, up to submit. Asks for your word at each store step. |

You can also just type a keyword instead of the command (case does not matter):

| Command | Keywords |
|---|---|
| `/auto-pipeline:init` | setup pipeline, 设置插件 |
| `/auto-pipeline:settings` | show settings, 看设置, 改设置 |
| `/auto-pipeline:todo` | show todo, 看任务, 进度 |
| `/auto-pipeline:question` | show question, 有什么问题, 要我决定什么 |
| `/auto-pipeline:close-case` | close case, 收尾 |
| `/auto-pipeline:clean-up` | clean up files, 清理文件 |
| `/auto-pipeline:city` | open city, 看 agent |
| `/auto-pipeline:design-plan` | rethink, redesign, think again, plan the design, 重新想, 重新设计, 重新规划, 规划一下 |
| `/auto-pipeline:teach-me` | teach me, explain to me, can you explain, 教我, 解释一下, 给我讲讲 |
| `/auto-pipeline:spec-page` | artifact, artifect, spec page, introduce, introduction, presentation, proposal, explainer, 做页面, 介绍, 演示, 提案 |

## Flow diagram

The whole agent flow, from your request to the release, is one page in English: [`guide/agent-flow.html`](guide/agent-flow.html). Open it in a browser to read the flow. [`guide/README.md`](guide/README.md) lists everything in `guide/`, the home of the pages meant for people to read. The skill keeps a copy of the page as the model for any new flow diagram ([`skills/flow-diagram/SKILL.md`](skills/flow-diagram/SKILL.md) says how). Update both when the flow changes.

## Change settings

Settings change only in /plugin -> Installed -> auto-pipeline -> Configure. `/auto-pipeline:settings` shows them and never changes them. Settings are shared across Orca profiles and Terminal through `~/.claude`. A profile that looks restored from an older copy is held: it uses the `~/.claude` values, and `bin/agent-settings.sh take <key>` keeps its own value of one key instead.

The task files (`agent_todo.txt`, `agent_ideas.txt`, ...) are local: git-ignored, never committed; only the finished records and the estimate model go to the data branch `ap-data`.
To share tasks with your team, use a task app outside the repo. An older repo that still commits its task files runs `agent-file.sh files move` once.

Built by dev.
