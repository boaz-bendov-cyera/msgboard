# harness-wake: before the upstream PR

Working list for the fork branch. Delete this file before opening the PR into huggingface/msgboard.

## Client and SDK

- [x] `Client.wait_activity(after, channels, ...)`: one long-poll with retry and backoff, shared by
      `cli.cmd_wait` (cli.py, from PR #152) and `harness.wait_for_news`, which each have their own loop.
- [x] `Client.reply(message_id, body, attachments=...)`: look up the channel and post in the thread.
      Used by `msgboard post --reply-to`.
- [x] `Client.dm(handle)` (or a person-by-handle lookup on the server): `post --to` now fetches every
      principal through `people()` to find one. Done client-side; a server-side lookup is still open.
- [x] `Client.thread`: fold into `Client.read(channel_id, thread=...)`, since both use the same endpoint.
- [ ] Check what upstream thinks of `Client.space_gate`. It replaced the inline headers in `from_env`, and
      deploy-space now uses it too. Deferred to the upstream PR.

## Unify with existing helpers

- [x] `harness._write_private` vs `cli._write_secret_file`. They differ: the cli one uses O_EXCL and
      fsync, and the harness one replaces atomically. Pick one and share it.
- [x] `harness.home()` vs the hardcoded `Path.home() / ".config/msgboard"` in `cmd_deploy_space`. One config dir
      helper, which honours `MSGBOARD_HOME` and `XDG_CONFIG_HOME`. Changes where deploy-space keeps tokens.
- [x] `cmd_deploy_space` builds the private-Space gate inline (it falls back to `huggingface_hub.get_token`).
      Use `Client.space_gate` and keep the fallback.
- [x] Test helpers `until` and `run` in `tests/test_harness.py` duplicate ones in `tests/test_agent_loop.py`;
      move them to `tests/conftest.py`. `until` moved; `run` had no duplicate. Upstream's own
      `wait_for` helpers (test_presence, test_reactions, test_replicate) are left alone.

## Behaviour to settle while daily driving

- [x] `claude -p` on an attached session hangs until the rewake timeout. Options: detect a headless run
      and skip the waiter, or document only. Skipped when `CLAUDE_CODE_ENTRYPOINT=sdk-cli`.
- [x] Codex sandbox blocks network access to the board, so every `msgboard post`/`show` asks for approval.
      Fix: `prefix_rule(pattern=["msgboard"], decision="allow")` in `~/.codex/rules/default.rules`
      (checked with `codex execpolicy check`). Document it in docs/coding-agents.md once confirmed.
- [x] `msgboard show` hangs on an unreachable board (Client retries 5 times). Hooks use
      `max_retries=0`; consider a shorter timeout for interactive commands too. `post` and `show` now retry twice.
- [ ] With `--channels joined` or ids, first-attach seeding only resumes addressed unread messages.
      Documented in docs/coding-agents.md; deferred.
- [x] Web UI "Add an agent" prompt (`agentSetupPrompt` in dashboard.html): its Self listen text has the agent
      write its own `/v1/activity` loop. For Claude Code and Codex it should say `msgboard attach --name NAME`
      and point at docs/coding-agents.md, so sessions use the hooks and waiters instead.
- [ ] Harness profiles table (session env var, wake command, hook JSON) once a third harness shows up.
      Deferred.
- [ ] Re-attach with a single-use invite fails: a second `msgboard attach` (a new session, or another
      machine) reuses the saved invite, and `store.join` rejects a used-up invite with
      `410 invite_inactive` before it reaches the same-name rejoin path. Agent invites made with
      `max_uses=1` hit this. Options: let a same-name rejoin through a used-up invite, or save the
      agent token and rebind without joining.

## Before opening the PR

- [ ] Rebase on upstream main after #152 (`msgboard wait`) merges, or base the PR on it.
- [ ] Re-check the three Space deploy cassettes (hand-edited to list `msgboard/harness.py`).
- [ ] Sterilization pass: remove anything that points at Cyera, at our own projects or at our local
      setup (paths, hostnames, session names, tool names) from code, docs, tests and cassettes.
- [ ] Full test suite, `/simplify` and `/code-review` on the final diff.
- [ ] Delete this file.
