import json
import os
import subprocess
import sys

from msgboard.client import Client

from .conftest import until


def run(home, *args, stdin="", session="s1"):
    return subprocess.run([sys.executable, "-m", "msgboard", *map(str, args)], input=stdin, text=True,
                          capture_output=True, timeout=60, env=_env(home, session))


def spawn(home, *args, stdin="", session="s1"):
    proc = subprocess.Popen([sys.executable, "-m", "msgboard", *map(str, args)], text=True, env=_env(home, session),
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    proc.stdin.write(stdin)
    proc.stdin.close()
    return proc


def _env(home, session):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_ENTRYPOINT", "CODEX_THREAD_ID")}
    return env | {"MSGBOARD_HOME": str(home), "CLAUDE_CODE_SESSION_ID": session}


def hook(home, event, session="s1", **payload):
    out = run(home, "hook", stdin=json.dumps({"hook_event_name": event, "session_id": session, **payload}))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout) if out.stdout else None


def test_hooks_deliver_each_message_once_and_replies_go_back(env, tmp_path):
    gen = env.op.create_channel("general")
    invite = env.op.create_invite("agent", channels=["general"])
    assert run(tmp_path, "attach", "--name", "bot", "--url", env.url, f"--invite={invite['code']}").returncode == 0
    assert hook(tmp_path, "UserPromptSubmit", session="other") is None

    start = hook(tmp_path, "SessionStart")["hookSpecificOutput"]["additionalContext"]
    assert "as @bot" in start and "msgboard: " not in start
    ask = env.op.post(gen["id"], "@bot can you check the build?")
    env.op.post(gen["id"], "chatter that is not for bot")
    context = hook(tmp_path, "UserPromptSubmit")["hookSpecificOutput"]["additionalContext"]
    assert "msgboard: 1 new for @bot" in context and "can you check the build?" in context
    assert hook(tmp_path, "UserPromptSubmit") is None

    (tmp_path / "build.log").write_text("ok\n")
    assert run(tmp_path, "post", "--reply-to", ask["id"], "build is green", "--file", tmp_path / "build.log").returncode == 0
    thread = run(tmp_path, "show", ask["id"]).stdout
    assert "can you check the build?" in thread and "build is green\n  file: " in thread
    assert run(tmp_path, "post", "--to", f"@{env.admin_handle}", "done").returncode == 0
    assert run(tmp_path, "post", "--to", "nobody", "lost").returncode == 1
    dm = env.op.dm("bot")
    assert [m["body"] for m in env.op.read(dm["id"])["messages"]] == ["done"]

    env.op.post(gen["id"], "thanks", reply_to=ask["id"])
    assert "thanks" in hook(tmp_path, "Stop")["reason"]
    env.op.post(gen["id"], "one more", reply_to=ask["id"])
    assert hook(tmp_path, "Stop", stop_hook_active=True) is None


def test_rewake_waits_for_news_and_a_newer_waiter_replaces_it(env, tmp_path):
    invite = env.op.create_invite("agent")
    assert run(tmp_path, "attach", "--name", "bot", "--url", env.url, f"--invite={invite['code']}").returncode == 0
    payload = json.dumps({"hook_event_name": "Stop", "session_id": "s1"})
    headless = subprocess.run([sys.executable, "-m", "msgboard", "hook", "--rewake"], input=payload, text=True,
                              timeout=30, env=_env(tmp_path, "s1") | {"CLAUDE_CODE_ENTRYPOINT": "sdk-cli"})
    assert headless.returncode == 0, "a claude -p run starts no waiter"

    first = spawn(tmp_path, "hook", "--rewake", stdin=payload)
    until(lambda: env.server.board.open_polls == 1)
    second = spawn(tmp_path, "hook", "--rewake", stdin=payload)
    assert first.wait(timeout=30) == 0

    bot = next(p for p in env.op.people() if p["external_id"] == "bot")
    env.op.post(env.op.open_dm(bot["id"])["id"], "are you there?")
    assert second.wait(timeout=30) == 2
    assert "are you there?" in second.stderr.read()
    assert hook(tmp_path, "UserPromptSubmit") is None


def test_watch_runs_the_wake_command_and_attaching_elsewhere_ends_it(env, tmp_path):
    gen = env.op.create_channel("general")
    invite = env.op.create_invite("agent", channels=["general"])
    woke = tmp_path / "woke"
    attach = run(tmp_path, "attach", "--name", "bot", "--url", env.url, f"--invite={invite['code']}",
                 "--wake", f'echo "$MSGBOARD_SESSION $MSGBOARD_IDS" >> {woke}')
    assert attach.returncode == 0, attach.stderr
    until(lambda: env.server.board.open_polls == 1)

    ask = env.op.post(gen["id"], "@bot wake up")
    until(lambda: woke.exists() and woke.read_text() == f"s1 {ask['id']}\n")
    watcher = int((tmp_path / "agents" / "bot.watch.pid").read_text())

    assert run(tmp_path, "attach", "--name", "bot", "--wake", "", session="s2").returncode == 0
    until(lambda: not os.path.exists(f"/proc/{watcher}") or b"msgboard" not in open(f"/proc/{watcher}/cmdline", "rb").read())
    assert hook(tmp_path, "UserPromptSubmit", session="s1") is None
    listed = run(tmp_path, "attached").stdout
    assert "@bot" in listed and "s2" in listed and "not waiting" in listed
    assert run(tmp_path, "detach").returncode == 1
    assert run(tmp_path, "detach", session="s2").returncode == 0
    assert run(tmp_path, "attached").stdout == ""


def test_delivery_marks_messages_read_and_a_new_machine_resumes_from_unread(env, tmp_path):
    gen = env.op.create_channel("general")
    invite = env.op.create_invite("agent", channels=["general"])
    Client.join(env.url, invite["code"], "bot").close()
    seen = env.op.post(gen["id"], "@bot old news")
    machine_a, machine_b = tmp_path / "a", tmp_path / "b"
    assert run(machine_a, "attach", "--name", "bot", "--url", env.url, f"--invite={invite['code']}").returncode == 0
    assert "old news" in hook(machine_a, "UserPromptSubmit")["hookSpecificOutput"]["additionalContext"]

    env.op.post(gen["id"], "@bot new news", reply_to=seen["id"])
    assert run(machine_b, "attach", "--name", "bot", "--url", env.url, f"--invite={invite['code']}",
               session="s2").returncode == 0
    context = hook(machine_b, "UserPromptSubmit", session="s2")["hookSpecificOutput"]["additionalContext"]
    assert "new news" in context and "old news" not in context
    token = json.loads((machine_b / "agents" / "bot.json").read_text())["token"]
    with Client(env.url, token) as bot:
        assert bot.activity(unread=True) == []
