import json
import os
import pathlib
import subprocess
import sys

import pytest

from pc import usage_refresh as ur
from tests.support.home import inside
from pc.usage_refresh import (State, Verdict, command, find_claude, judge,
                              load_state, record, run_once, save_state,
                              spacing)

# The real one, for the tests of the version floor itself; every other test
# runs a fake claude that cannot answer --version (or none at all), which the
# autouse fixture below makes "cannot be told", i.e. not too old.
REAL_VERSION_OF = ur.version_of


@pytest.fixture(autouse=True)
def _version_untold(monkeypatch):
    monkeypatch.setattr(ur, "version_of", lambda *a, **k: None)


@pytest.fixture(autouse=True)
def _no_system_claude(monkeypatch, tmp_path):
    """find_claude also looks in /opt/homebrew/bin and /usr/local/bin, which
    are this machine's, not the sandbox's: a claude installed there would
    be found by every test that expects none."""
    monkeypatch.setattr(ur, "SYSTEM_BIN_DIRS",
                        (str(tmp_path / "no-system-bin"),))


ZERO = json.dumps({"type": "result", "subtype": "success", "is_error": False,
                   "num_turns": 0, "total_cost_usd": 0, "modelUsage": {},
                   "result": "x"})


WIN = sys.platform == "win32"
# The name find_claude looks for in a folder it searches: the native
# installer's claude.exe on Windows, a plain `claude` everywhere else.
CLAUDE = "claude.exe" if WIN else "claude"


def _same(a, b):
    # shutil.which on Windows names a hit with PATHEXT's spelling, so the
    # fake written as claude.cmd comes back as claude.CMD.
    return os.path.normcase(a) == os.path.normcase(b)


def _fake_claude(tmp_path, stdout, exit_code=0, sleep=0, config=None):
    """A stand-in claude: records its arguments, folder and BLINK_REFRESH
    in rec.txt, writes `config` (path, text) when given, as a logged-in
    /usage rewrites ~/.claude.json, then prints `stdout` and exits.

    The work is a Python script, started by a `claude` shell script on
    POSIX and by a claude.cmd on Windows, so run_once reaches the same
    CreateProcess a customer's claude does (npm's shim is a claude.cmd).
    It was a /bin/sh script alone until 2026-11-05, when the Windows VM's
    suite failed nineteen tests here: Windows cannot start a shell script,
    so every run was an OSError, FAILED, and no run path had been tested
    on Windows at all."""
    d = tmp_path / "fakebin"
    d.mkdir(exist_ok=True)
    rec = tmp_path / "rec.txt"
    n = len(list(d.glob("fake*.py")))
    script = d / f"fake{n}.py"
    script.write_text(
        "import os, sys, time\n"
        f"with open({str(rec)!r}, 'w', encoding='utf-8') as f:\n"
        "    f.write('\\n'.join([' '.join(sys.argv[1:]), os.getcwd(),\n"
        "                       os.environ.get('BLINK_REFRESH', '')]) + '\\n')\n"
        + (f"with open({config[0]!r}, 'w', encoding='utf-8') as f:\n"
           f"    f.write({config[1]!r})\n" if config else "")
        + (f"time.sleep({sleep})\n" if sleep else "")
        + f"sys.stdout.write({stdout + chr(10)!r})\n"
        f"sys.exit({exit_code})\n", encoding="utf-8")
    if WIN:
        # One wrapper per fake, as on POSIX; a later fake replaces it.
        p = d / "claude.cmd"
        p.write_text(f'@echo off\n"{sys.executable}" "{script}" %*\n'
                     "exit /b %ERRORLEVEL%\n")
    else:
        # Written by a child, never by this process. Linux refuses to exec
        # a file that any process holds open for writing (ETXTBSY), and a
        # thread an earlier test left running can fork while our write is
        # open, the child keeping the descriptor until its own exec. Once
        # in Ubuntu's full suite (2026-11-05, not reproduced in two more
        # full runs) a fake written here came back FAILED from run_once.
        p = d / "claude"
        subprocess.run(
            [sys.executable, "-c",
             "import sys; open(sys.argv[1], 'w').write(sys.argv[2])", str(p),
             f"#!/bin/sh\nexec '{sys.executable}' '{script}' \"$@\"\n"],
            check=True)
        p.chmod(0o755)
    return str(p), rec


def test_judge_zero_cost_is_ok():
    assert judge(0, ZERO.encode()) is Verdict.OK


@pytest.mark.parametrize("field,value", [
    ("num_turns", 1), ("total_cost_usd", 0.0001),
    ("modelUsage", {"claude-x": {}})])
@pytest.mark.parametrize("rc", [0, 1])
def test_judge_any_model_use_is_cost(field, value, rc):
    d = json.loads(ZERO)
    d[field] = value
    assert judge(rc, json.dumps(d).encode()) is Verdict.COST


@pytest.mark.parametrize("out", [
    b"", b"not json", b"[]",
    json.dumps({"type": "result", "is_error": True, "num_turns": 0,
                "total_cost_usd": 0}).encode()])
def test_judge_anything_else_is_failed(out):
    assert judge(0, out) is Verdict.FAILED


def test_judge_nonzero_exit_without_model_use_is_failed():
    assert judge(1, ZERO.encode()) is Verdict.FAILED


def test_command_is_exact():
    assert command("/x/claude") == [
        "/x/claude", "-p", "/usage", "--output-format", "json",
        "--no-session-persistence", "--strict-mcp-config", "--mcp-config",
        '{"mcpServers":{}}', "--settings", '{"disableAllHooks":true}']


def test_command_never_bare():
    assert "--bare" not in command("c")


@pytest.mark.allow_claude_launch
def test_run_once_runs_in_its_own_folder_with_the_marker(tmp_path):
    exe, rec = _fake_claude(tmp_path, ZERO)
    home = tmp_path / ".blink"
    home.mkdir()
    assert run_once(exe, str(home)) is Verdict.OK
    args, cwd, marker = rec.read_text().splitlines()
    assert os.path.realpath(cwd) == os.path.realpath(home / "refresh")
    assert marker == "1"
    assert args.startswith("-p /usage")


@pytest.mark.allow_claude_launch
def test_run_once_real_timeout_path_maps(tmp_path):
    exe, _ = _fake_claude(tmp_path, ZERO, sleep=0)
    assert run_once(exe, str(tmp_path)) is Verdict.OK


def test_run_once_timeout(tmp_path):
    def runner(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])
    assert run_once("c", str(tmp_path), runner) is Verdict.TIMEOUT


def test_run_once_oserror_is_failed(tmp_path):
    def runner(argv, **kw):
        raise FileNotFoundError("x")
    assert run_once("c", str(tmp_path), runner) is Verdict.FAILED


def test_run_once_passes_no_window_on_windows(tmp_path, monkeypatch):
    seen = {}

    def runner(argv, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(argv, 0, ZERO.encode(), None)
    monkeypatch.setattr(sys, "platform", "win32")
    assert run_once("c", str(tmp_path), runner) is Verdict.OK
    assert seen["creationflags"] == 0x08000000
    assert seen["timeout"] == ur.RUN_TIMEOUT_S
    assert seen["stdin"] == subprocess.DEVNULL
    assert seen["stderr"] == subprocess.DEVNULL


@pytest.mark.allow_claude_launch
def test_run_once_logs_nothing(tmp_path, capsys):
    exe, _ = _fake_claude(tmp_path, ZERO)
    assert run_once(exe, str(tmp_path)) is Verdict.OK
    exe2, _ = _fake_claude(tmp_path, "garbage", exit_code=1)
    assert run_once(exe2, str(tmp_path)) is Verdict.FAILED
    out, err = capsys.readouterr()
    assert out == "" and err == ""


def test_find_claude_on_path_then_local_bin(tmp_path, monkeypatch):
    home = tmp_path / "h"
    (home / ".local" / "bin").mkdir(parents=True)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert find_claude(str(home)) is None
    local = home / ".local" / "bin" / CLAUDE
    local.write_text("x")
    assert find_claude(str(home)) == str(local)
    exe, _ = _fake_claude(tmp_path, ZERO)
    monkeypatch.setenv("PATH", os.path.dirname(exe))
    assert _same(find_claude(str(home)), exe)


def test_find_claude_windows_exe(tmp_path, monkeypatch):
    home = tmp_path / "h"
    (home / ".local" / "bin").mkdir(parents=True)
    exe = home / ".local" / "bin" / "claude.exe"
    exe.write_text("x")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setattr(sys, "platform", "win32")
    assert find_claude(str(home)) == str(exe)


def test_record_cost_turns_off():
    assert record(State(), Verdict.COST, 10).off_reason == "cost"


def test_record_backoff_after_three_failures():
    s = State()
    for t in (1, 2, 3):
        assert spacing(s) == ur.REFRESH_AFTER_S or t == 3
        s = record(s, Verdict.FAILED, t)
    assert spacing(s) == ur.BACKOFF_S
    s = record(s, Verdict.OK, 4)
    assert spacing(s) == ur.REFRESH_AFTER_S
    assert s.failing_since is None and s.last_run_at == 4


def test_record_timeout_counts_as_failure():
    assert record(State(), Verdict.TIMEOUT, 5).fails == 1


def test_record_gives_up_after_a_day_of_failures():
    s = State()
    step = ur.GIVE_UP_S / (ur.GIVE_UP_AFTER - 1)
    for i in range(ur.GIVE_UP_AFTER):
        assert s.off_reason == ""
        s = record(s, Verdict.FAILED, i * step)
    assert s.fails == ur.GIVE_UP_AFTER and s.off_reason == "failing"
    s = record(State(), Verdict.FAILED, 0)
    s = record(s, Verdict.OK, 100)
    s = record(s, Verdict.FAILED, ur.GIVE_UP_S)
    assert s.off_reason == ""


def test_two_failures_a_weekend_apart_are_not_a_day_of_failures():
    # V12 of the /code-review max: one failure on Friday evening, nobody at
    # the desk over the weekend, one on Monday morning before the network
    # was up. A day of wall time, two failures: not "failing".
    s = record(State(), Verdict.FAILED, 0)
    s = record(s, Verdict.FAILED, 2.6 * ur.GIVE_UP_S)
    assert s.fails == 2 and s.off_reason == ""
    for i in range(ur.GIVE_UP_AFTER - 3):
        s = record(s, Verdict.FAILED, 2.7 * ur.GIVE_UP_S + i)
        assert s.off_reason == ""
    s = record(s, Verdict.FAILED, 2.8 * ur.GIVE_UP_S)
    assert s.fails == ur.GIVE_UP_AFTER and s.off_reason == "failing"


def test_six_failures_inside_a_day_are_not_a_day_of_failures():
    s = State()
    for i in range(ur.GIVE_UP_AFTER + 3):
        s = record(s, Verdict.FAILED, i * 60.0)
    assert s.off_reason == ""


def test_state_round_trip_and_corrupt_file(tmp_path):
    h = str(tmp_path)
    assert load_state(h) == State()
    s = State(12.5, 2, 3.0, "failing")
    save_state(h, s)
    assert load_state(h) == s
    p = tmp_path / "usage-refresh.json"
    p.write_text("{nope")
    assert load_state(h) == State()
    p.write_text(json.dumps({"run": {"fails": "x"}}))
    assert load_state(h) == State()


def test_save_state_keeps_other_keys(tmp_path):
    h = str(tmp_path)
    (tmp_path / "usage-refresh.json").write_text(
        json.dumps({"ask": {"n": 1}, "run": {"fails": 9}}))
    save_state(h, State(fails=1))
    doc = json.loads((tmp_path / "usage-refresh.json").read_text())
    assert doc["ask"] == {"n": 1}
    assert doc["run"]["fails"] == 1


# --- due: the fallback rule ------------------------------------------------

NOW = 1793828400.0


def _due(**over):
    kw = dict(enabled=True, native=True, board_alive=True, idle_s=60.0,
              cache_at=NOW - ur.REFRESH_AFTER_S, other_at=None,
              state=State(last_run_at=NOW - ur.REFRESH_AFTER_S))
    kw.update(over)
    return ur.due(NOW, **kw)


def test_due_when_every_condition_holds():
    assert _due() is True


@pytest.mark.parametrize("over", [
    {"enabled": False},
    {"native": False},
    {"board_alive": False},
    {"state": State(off_reason="cost")},
    {"state": State(off_reason="failing")},
    {"idle_s": float(ur.IDLE_LIMIT_S)},
    {"other_at": NOW - ur.FRESH_SOURCE_S + 1},
    {"cache_at": NOW - ur.REFRESH_AFTER_S + 1},
    {"state": State(last_run_at=NOW - ur.REFRESH_AFTER_S + 1)},
    {"state": State(last_run_at=NOW - ur.REFRESH_AFTER_S,
                    fails=ur.BACKOFF_AFTER, failing_since=NOW - 7200)},
], ids=lambda o: next(iter(o)))
def test_each_condition_alone_stops_it(over):
    assert _due(**over) is False


def test_no_cache_and_no_run_yet_is_due():
    assert _due(cache_at=None, state=State()) is True


def test_a_terminal_used_14_minutes_ago_blocks_it_and_16_does_not():
    assert _due(other_at=NOW - 14 * 60) is False
    assert _due(other_at=NOW - 16 * 60) is True


def test_a_desktop_chat_reading_10_minutes_old_blocks_it():
    assert _due(other_at=NOW - 10 * 60) is False


def test_a_spend_seat_with_a_fresh_status_line_is_not_due():
    # No exception for a spend seat: the running count covers terminal use.
    assert _due(other_at=NOW - 30) is False


def test_linux_with_no_idle_figure_and_no_other_activity_is_not_due():
    # Nobody can be shown to be here: a desk left on overnight.
    assert _due(idle_s=None) is False
    assert _due(idle_s=None, other_at=NOW - ur.IDLE_LIMIT_S) is False
    assert _due(idle_s=None, other_at=NOW - 8 * 3600) is False


def test_linux_with_other_activity_in_the_last_30_minutes_is_due():
    # Past the 15-minute freshness rule, inside the 30-minute presence one.
    assert _due(idle_s=None, other_at=NOW - 20 * 60) is True
    # Fresher than 15 minutes is a source that already has the figure.
    assert _due(idle_s=None, other_at=NOW - 10 * 60) is False


def test_a_real_idle_reading_ignores_other_activity_for_presence():
    assert _due(idle_s=float(ur.IDLE_LIMIT_S), other_at=NOW - 20 * 60) is False
    assert _due(idle_s=60.0, other_at=NOW - 8 * 3600) is True


# --- IngestionBus.claude_fresh_at -----------------------------------------

def _bus(held):
    import types

    from pc import ingest
    src = types.SimpleNamespace(get_provider_id=lambda: "claude",
                                poll=lambda now: list(held))
    return ingest.IngestionBus(providers=[src], now=lambda: NOW,
                               verdict=None)


def _frame(src, at, **kw):
    from pc.providers import base
    return base.NormalizedUsageFrame(provider="claude", src=src,
                                     observed_at=at, **kw)


def test_a_desktop_frame_sets_claude_fresh_at():
    bus = _bus([_frame("desktop", NOW - 600, weekly_pct=10.0)])
    assert bus.claude_fresh_at() is None
    bus.poll()
    assert bus.claude_fresh_at() == NOW - 600


def test_a_usage_frame_alone_leaves_it_unchanged():
    from pc.providers import base
    held = [_frame("desktop", NOW - 900, weekly_pct=10.0)]
    bus = _bus(held)
    bus.poll()
    held[:] = [_frame(base.USAGE_SRC_ID, NOW - 5, weekly_pct=12.0)]
    bus.poll()
    assert bus.claude_fresh_at() == NOW - 900


def test_a_frame_with_no_figure_is_ignored():
    bus = _bus([_frame("cli", NOW - 5, state="running")])
    bus.poll()
    assert bus.claude_fresh_at() is None


def test_another_providers_frame_is_ignored():
    from pc.providers import base
    f = base.NormalizedUsageFrame(provider="codex", src="cli",
                                  observed_at=NOW - 5, weekly_pct=10.0)
    bus = _bus([f])
    bus.poll()
    assert bus.claude_fresh_at() is None


# --- RefreshWatch.tick_once ------------------------------------------------

ACCOUNT = "00000000-0000-0000-0000-000000000001"


def _config_doc(fetched_at):
    return {"oauthAccount": {"accountUuid": ACCOUNT},
            "cachedUsageUtilization": {
                "accountUuid": ACCOUNT,
                "fetchedAtMs": int(fetched_at * 1000),
                "utilization": {"five_hour": None,
                                "seven_day": {"utilization": 15.0,
                                              "resets_at": None}}}}


def _write_config(home, fetched_at):
    p = inside(home, pathlib.Path(home) / ".claude.json")
    pathlib.Path(p).write_text(json.dumps(_config_doc(fetched_at)))


class _Watch:
    """A RefreshWatch over tmp_path with every input a test can turn."""

    def __init__(self, tmp_path, monkeypatch, *, clock=NOW, runner=None,
                 enabled=True, alive=True, other=None, idle_s=60.0,
                 home_kind=None):
        from pc import claude_home
        self.home = pathlib.Path(os.environ["HOME"])
        self.blink = tmp_path / ".blink"
        self.blink.mkdir(exist_ok=True)
        self.clock = [clock]
        self.enabled, self.alive = [enabled], [alive]
        self.other, self.idle_s = [other], [idle_s]
        self.idle_asked = 0
        native = claude_home.from_environ({})
        kind = home_kind or claude_home.NATIVE

        def home():
            import dataclasses
            return dataclasses.replace(native, kind=kind)

        def idle():
            self.idle_asked += 1
            return self.idle_s[0]

        kw = {} if runner is None else {"runner": runner}
        # `enabled` may be the real thing (a callable); otherwise a value the
        # test turns through self.enabled.
        on = enabled if callable(enabled) else (lambda: self.enabled[0])
        self.w = ur.RefreshWatch(
            str(self.blink), home, enabled=on,
            board_alive=lambda: self.alive[0],
            view=ur.config_view(home), other_at=lambda: self.other[0],
            now=lambda: self.clock[0], idle=idle, **kw)

    def state(self):
        return load_state(str(self.blink))


def _on_path(monkeypatch, exe):
    # In front, not instead, so the rest of PATH stays as it was.
    monkeypatch.setenv("PATH", os.path.dirname(exe) + os.pathsep
                       + os.environ.get("PATH", ""))


def _moving_claude(home, stdout, fetched_at, doc=None):
    """A fake claude, kept under `home` (the caller's, tmp_path under the
    sandbox), that answers `stdout` and rewrites `home`/.claude.json with
    the cache fetched at `fetched_at`, as a logged-in /usage does."""
    cfg = inside(home, pathlib.Path(home) / ".claude.json")
    body = json.dumps((doc or _config_doc)(fetched_at))
    return _fake_claude(pathlib.Path(inside(home, home)), stdout,
                        config=(cfg, body))


@pytest.mark.allow_claude_launch
def test_tick_runs_once_when_due_and_records_the_start(tmp_path, monkeypatch,
                                                       capsys):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    exe, rec = _moving_claude(tmp_path, ZERO, NOW + 2)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    t.w.tick_once()
    assert rec.exists()
    s = t.state()
    assert s.last_run_at == NOW and s.fails == 0 and s.off_reason == ""
    assert capsys.readouterr().err.splitlines() == ["usage refresh ran"]
    rec.unlink()
    t.clock[0] = NOW + 60
    t.w.tick_once()                      # the cache is fresh now
    assert not rec.exists()


def test_tick_does_not_run_when_not_due(tmp_path, monkeypatch, capsys):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    ran = []

    def runner(argv, **kw):
        ran.append(argv)
        raise AssertionError("ran")
    t = _Watch(tmp_path, monkeypatch, runner=runner,
               other=NOW - 5 * 60)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t.w.tick_once()
    t.other[0] = None
    t.alive[0] = False
    t.w.tick_once()
    t.alive[0] = True
    t.enabled[0] = False
    t.w.tick_once()
    assert ran == [] and t.state() == State()
    assert capsys.readouterr().err == ""


def test_the_idle_probe_is_asked_only_when_all_else_says_due(tmp_path,
                                                            monkeypatch):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 60)
    t = _Watch(tmp_path, monkeypatch, runner=lambda *a, **k: 1 / 0)
    t.w.tick_once()
    assert t.idle_asked == 0
    t.idle_s[0] = float(ur.IDLE_LIMIT_S + 1)
    t.clock[0] = NOW + 3600
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t.w.tick_once()
    assert t.idle_asked == 1 and t.state() == State()


def test_a_wsl_home_never_runs(tmp_path, monkeypatch):
    from pc import claude_home
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    t = _Watch(tmp_path, monkeypatch, home_kind=claude_home.WSL,
               runner=lambda *a, **k: 1 / 0)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t.w.tick_once()
    assert t.state() == State()


@pytest.mark.allow_claude_launch
def test_ok_whose_cache_did_not_move_is_failed(tmp_path, monkeypatch, capsys):
    # What a logged-out Claude Code gives (measured 2026-11-05): a zero-cost
    # success, and no cache written.
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    exe, rec = _fake_claude(tmp_path, ZERO)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    t.w.tick_once()
    assert rec.exists()
    s = t.state()
    assert s.fails == 1 and s.failing_since == NOW and s.last_run_at == NOW
    # Named apart from output that changed shape (review of PR #8).
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh failed (no cache written)"]


@pytest.mark.allow_claude_launch
def test_ok_whose_cache_moved_is_ok(tmp_path, monkeypatch):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    # Within the 5 s slack before the run's start still counts.
    exe, _ = _moving_claude(tmp_path, ZERO, NOW - 4)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    t.w.tick_once()
    assert t.state().fails == 0 and t.state().last_run_at == NOW


@pytest.mark.allow_claude_launch
def test_cost_turns_the_setting_off_and_says_only_that(tmp_path, monkeypatch,
                                                      capsys):
    from pc import user_config
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    costly = json.loads(ZERO)
    costly.update(num_turns=1, total_cost_usd=0.02, result="secret 42%")
    exe, _ = _moving_claude(tmp_path, json.dumps(costly), NOW)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    user_config.put(str(t.blink), ur.SETTING, True)
    t.w.tick_once()
    assert t.state().off_reason == "cost"
    assert user_config.load(str(t.blink))[ur.SETTING] is False
    err = capsys.readouterr().err
    assert err.splitlines() == ["usage refresh off (cost)"]
    assert "secret" not in err and "42" not in err


def test_a_day_of_failures_turns_it_off(tmp_path, monkeypatch, capsys):
    from pc import user_config
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               subprocess.CompletedProcess(argv, 2, b"nope", None))
    ur.save_state(str(t.blink), State(last_run_at=NOW - 7200, fails=5,
                                      failing_since=NOW - ur.GIVE_UP_S))
    user_config.put(str(t.blink), ur.SETTING, True)
    t.w.tick_once()
    assert t.state().off_reason == "failing"
    assert user_config.load(str(t.blink))[ur.SETTING] is False
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh off (failing)"]


def test_a_timeout_is_logged_as_one(tmp_path, monkeypatch, capsys):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")

    def runner(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])
    t = _Watch(tmp_path, monkeypatch, runner=runner)
    t.w.tick_once()
    assert t.state().fails == 1
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh failed (timeout)"]


def test_a_runner_that_raises_leaves_the_watch_ticking(tmp_path, monkeypatch,
                                                       capsys):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    calls = []

    def runner(argv, **kw):
        calls.append(1)
        raise RuntimeError("stdout said 42% for someone@example.com")
    t = _Watch(tmp_path, monkeypatch, runner=runner)
    t.w.tick_once()
    assert t.state().fails == 1 and t.state().last_run_at == NOW
    t.clock[0] = NOW + ur.REFRESH_AFTER_S
    t.w.tick_once()                      # still runs
    assert len(calls) == 2 and t.state().fails == 2
    err = capsys.readouterr().err
    # The type, once for the streak; never the message.
    assert err.splitlines() == ["usage refresh failed (RuntimeError)"]


def test_anything_else_that_raises_is_caught_by_type(tmp_path, monkeypatch,
                                                     capsys):
    t = _Watch(tmp_path, monkeypatch)

    def boom():
        raise ValueError("private")
    t.w._board_alive = boom
    t.w.tick_once()
    t.w.tick_once()
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh failed (ValueError)"]


def test_no_claude_says_so_once_per_streak(tmp_path, monkeypatch, capsys):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    found = [None]
    monkeypatch.setattr(ur, "find_claude", lambda home: found[0])
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               subprocess.CompletedProcess(argv, 3, b"", None))
    for i in range(3):
        t.clock[0] = NOW + 60 * i
        t.w.tick_once()
    assert t.state() == State(missing=True)
    assert capsys.readouterr().err.splitlines() == ["usage refresh skipped"]
    found[0] = "/x/claude"
    t.w.tick_once()
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh failed (exit 3)"]
    found[0] = None
    t.clock[0] = NOW + 7200
    t.w.tick_once()
    assert capsys.readouterr().err.splitlines() == ["usage refresh skipped"]


def test_a_last_run_in_the_future_is_taken_as_now(tmp_path, monkeypatch):
    # A clock set back must not hold the refresh off until it catches up.
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    ran = []
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               ran.append(1) or subprocess.CompletedProcess(argv, 1, b"",
                                                            None))
    ur.save_state(str(t.blink), State(last_run_at=NOW + 86400))
    t.w.tick_once()
    assert ran == [] and t.state().last_run_at == NOW
    t.clock[0] = NOW + ur.REFRESH_AFTER_S
    t.w.tick_once()
    assert ran == [1]


def test_start_names_its_thread(tmp_path, monkeypatch):
    t = _Watch(tmp_path, monkeypatch)
    monkeypatch.setattr(ur.RefreshWatch, "_run", lambda self: None)
    th = t.w.start()
    th.join(5)
    assert th.name == "blink-refresh" and th.daemon


# --- the daemon's wiring ---------------------------------------------------

def _wire(monkeypatch, home, kind):
    """start_usage_refresh with the setting on in `home`/.blink and a record
    of `kind`. The thread's loop is replaced by one that returns at once,
    so a real thread named blink-refresh starts and nothing outlives the
    test."""
    import dataclasses
    import types

    import claude_usage_bridge as cub
    from pc import claude_home, user_config
    blink = inside(home, os.path.join(str(home), ".blink"))
    os.makedirs(blink, exist_ok=True)
    user_config.put(blink, ur.SETTING, True)
    rec = dataclasses.replace(claude_home.from_environ({}), kind=kind)
    monkeypatch.setattr(claude_home, "current", lambda: rec)
    monkeypatch.setattr(ur.RefreshWatch, "_run", lambda self: None)
    bus = types.SimpleNamespace(claude_fresh_at=lambda: None,
                                credit_refresh=lambda fn: None)
    th = cub.start_usage_refresh(blink, bus, lambda: True)
    if th is not None:
        th.join(5)
    return th


def test_the_daemon_starts_the_refresh_on_a_native_home(monkeypatch, tmp_path):
    from pc import claude_home
    th = _wire(monkeypatch, tmp_path, claude_home.NATIVE)
    assert th is not None and th.name == "blink-refresh"


def test_the_daemon_starts_no_refresh_on_a_wsl_home(monkeypatch, tmp_path):
    from pc import claude_home
    th = _wire(monkeypatch, tmp_path, claude_home.WSL)
    assert th is None


def test_main_starts_the_refresh_once_outside_every_loop():
    import ast

    import claude_usage_bridge as cub
    src = pathlib.Path(cub.__file__).resolve().with_name(
        "claude_usage_bridge.py")
    tree = ast.parse(src.read_text(encoding="utf-8"))
    main = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                and n.name == "main")
    parents = {c: p for p in ast.walk(main) for c in ast.iter_child_nodes(p)}
    calls = [n for n in ast.walk(main) if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "start_usage_refresh"]
    assert len(calls) == 1
    node = calls[0]
    while node in parents:
        node = parents[node]
        assert not isinstance(node, (ast.While, ast.For)), "in a loop"


def test_the_daemon_starts_no_refresh_under_a_scenario(monkeypatch, tmp_path):
    # A scenario's bus replays invented usage; a real run would mix this
    # desk's login into it.
    from pc import claude_home
    monkeypatch.setenv("BLINK_SCENARIO", "x.json")
    assert _wire(monkeypatch, tmp_path, claude_home.NATIVE) is None


# --- review round 1 --------------------------------------------------------

def test_a_spend_frame_alone_leaves_claude_fresh_at_unchanged():
    from pc.providers import base
    held = [_frame("desktop", NOW - 900, weekly_pct=10.0)]
    bus = _bus(held)
    bus.poll()
    held[:] = [_frame(base.SPEND_SRC_ID, NOW - 5, plan=base.PLAN_SPEND,
                      spend_usd=12.0, spend_period="monthly")]
    assert held[0].has_usage()
    bus.poll()
    assert bus.claude_fresh_at() == NOW - 900


def _unwritable(monkeypatch):
    def refuse(blink_home, state):
        raise OSError("disk full")
    monkeypatch.setattr(ur, "save_state", refuse)


def test_a_state_that_cannot_be_saved_still_holds_the_spacing(
        tmp_path, monkeypatch, capsys):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    ran = []
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               ran.append(1) or subprocess.CompletedProcess(argv, 1, b"",
                                                            None))
    _unwritable(monkeypatch)
    for i in range(5):
        t.clock[0] = NOW + 60 * i
        t.w.tick_once()
    assert ran == [1]
    t.clock[0] = NOW + ur.REFRESH_AFTER_S
    t.w.tick_once()
    assert ran == [1, 1]
    err = capsys.readouterr().err.splitlines()
    assert err[:2] == ["usage refresh failed (exit 1)",
                       "usage refresh failed (OSError)"]
    assert all("disk" not in line for line in err)


@pytest.mark.allow_claude_launch
def test_cost_with_an_unsaveable_state_still_turns_it_off(tmp_path,
                                                         monkeypatch):
    from pc import user_config
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    costly = json.loads(ZERO)
    costly.update(num_turns=1, total_cost_usd=0.02)
    exe, rec = _moving_claude(tmp_path, json.dumps(costly), NOW)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    user_config.put(str(t.blink), ur.SETTING, True)
    _unwritable(monkeypatch)
    t.w.tick_once()
    assert user_config.load(str(t.blink))[ur.SETTING] is False
    rec.unlink()
    t.clock[0] = NOW + 7200
    t.w.tick_once()
    assert not rec.exists()


@pytest.mark.allow_claude_launch
def test_cost_with_neither_write_still_holds_it_off(tmp_path, monkeypatch):
    # Setting and state both unwritable: the watch's own copy holds it.
    from pc import user_config
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    costly = json.loads(ZERO)
    costly.update(num_turns=1, total_cost_usd=0.02)
    exe, rec = _moving_claude(tmp_path, json.dumps(costly), NOW)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    _unwritable(monkeypatch)

    def no_put(*a, **k):
        raise OSError("read-only")
    monkeypatch.setattr(user_config, "put", no_put)
    t.w.tick_once()
    rec.unlink()
    for h in (2, 30):
        t.clock[0] = NOW + 3600 * h
        t.w.tick_once()
    assert not rec.exists()


@pytest.mark.parametrize("unreadable", ["raises", "none"])
def test_a_post_run_view_that_cannot_be_read_is_inconclusive(
        tmp_path, monkeypatch, unreadable):
    # V3 of the /code-review max: a torn read straight after a good run
    # counted a failure, a step toward the day that turns it off. Not
    # known is neither OK nor FAILED: the streak stands, the run is spaced.
    _write_config(tmp_path, NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    ran = []
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               ran.append(1) or subprocess.CompletedProcess(
                   argv, 0, ZERO.encode(), None))
    save_state(str(t.blink), State(last_run_at=NOW - 7200, fails=2,
                                   failing_since=NOW - 9000))
    look = t.w._view

    def view(now):
        if ran:
            if unreadable == "raises":
                raise ValueError("unreadable")
            return None
        return look(now)
    t.w._view = view
    t.w.tick_once()
    s = t.state()
    assert ran == [1] and s.last_run_at == NOW
    assert s.fails == 2 and s.failing_since == NOW - 9000
    ran.clear()
    t.w._view = look
    t.clock[0] = NOW + 60
    t.w.tick_once()
    assert ran == []


def test_a_config_that_cannot_be_read_is_not_due(tmp_path, monkeypatch):
    # No cache time known is not "no cache yet, due" (V3).
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    ran = []
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               ran.append(1))
    t.w._view = lambda now: None
    t.w.tick_once()
    assert ran == [] and t.state() == State()


def test_config_look_says_not_known_for_a_failed_read(tmp_path, monkeypatch):
    from pc import claude_home, claude_plan
    rec = claude_home.from_environ({})
    look = ur.config_view(lambda: rec)
    assert look(NOW) == claude_plan.EMPTY_VIEW          # no file: known
    _write_config(tmp_path, NOW - 60)
    assert look(NOW).cache_fetched_at == NOW - 60
    # A read caught half done: parse says "try again".
    real = claude_plan.parse
    monkeypatch.setattr(claude_plan, "parse", lambda path, st=None: None)
    assert look(NOW) is None
    monkeypatch.setattr(claude_plan, "parse", real)
    # A file over the reader's cap is not opened, and is not "consumer".
    monkeypatch.setattr(claude_plan, "MAX_BYTES", 10)
    assert look(NOW) is None
    monkeypatch.setattr(claude_plan, "MAX_BYTES", 1 << 30)
    # Parsed at every look: the look straight after a quick run sees it.
    _write_config(tmp_path, NOW + 1)
    assert look(NOW + 1).cache_fetched_at == NOW + 1


def test_a_failed_config_read_never_asks_on_the_board(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    assert k.a.due(CAPS) is True
    k.view[0] = None
    assert k.a.due(CAPS) is False


def test_an_unreadable_setting_keeps_the_streak_held_here(tmp_path,
                                                          monkeypatch):
    # V11: enabled() None (config.json locked or half written) is not
    # "off"; it once wiped the streak and a cost guard held only here.
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    ran = []
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               ran.append(1))
    held = State(last_run_at=NOW - 7200, fails=4, failing_since=NOW - 9000,
                 off_reason="cost")
    t.w._mem = held
    t.enabled[0] = None
    t.w.tick_once()
    assert t.w._mem == held and ran == []
    t.enabled[0] = True
    t.w.tick_once()
    assert ran == []                     # the cost guard still holds


def test_the_daemon_hands_the_watch_an_enabled_that_can_say_unknown(
        monkeypatch, tmp_path):
    from pc import claude_home
    got = {}

    class Capture(ur.RefreshWatch):
        def __init__(self, *a, **kw):
            got.update(kw)
            super().__init__(*a, **kw)
    monkeypatch.setattr(ur, "RefreshWatch", Capture)
    _wire(monkeypatch, tmp_path, claude_home.NATIVE)
    (tmp_path / ".blink" / "config.json").write_text("{not json")
    assert got["enabled"]() is None


def _clearing_runner(t, at, code):
    """A run during which `blink config usage-refresh on` lands."""
    def runner(argv, **kw):
        _turn_on(t, at)
        return subprocess.CompletedProcess(argv, code, b"", None)
    return runner


def test_a_clear_during_a_run_wins_over_its_streak(tmp_path, monkeypatch):
    # V13: the run's verdict was recorded over the state from before it,
    # which put the streak back and could turn it off again at the next
    # failure, right after the person turned it on.
    _write_config(tmp_path, NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t = _Watch(tmp_path, monkeypatch)
    t.w._runner = _clearing_runner(t, NOW + 10, 2)
    save_state(str(t.blink), State(last_run_at=NOW - 7200, fails=9,
                                   failing_since=NOW - ur.GIVE_UP_S + 30))
    t.w.tick_once()
    s = t.state()
    assert s == State(last_run_at=NOW, cleared_at=NOW + 10)
    assert t.w._mem == s


def test_a_cost_during_a_clear_still_turns_it_off(tmp_path, monkeypatch):
    from pc import user_config
    _write_config(tmp_path, NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t = _Watch(tmp_path, monkeypatch)
    costly = json.loads(ZERO)
    costly.update(num_turns=1)

    def runner(argv, **kw):
        _turn_on(t, NOW + 10)
        return subprocess.CompletedProcess(argv, 0, json.dumps(
            costly).encode(), None)
    t.w._runner = runner
    t.w.tick_once()
    assert t.state().off_reason == "cost"
    assert user_config.load(str(t.blink))[ur.SETTING] is False


# --- asking on the board (Task 7) ------------------------------------------

from pc.usage_refresh import (ASK_AT_MOST, ASK_EVERY_S, IDLE_LIMIT_S,  # noqa: E402
                              AskState, load_ask, save_ask, should_ask)

_YES = dict(setting_absent=True, native=True, claude_found=True,
            work_login=False, board_caps=frozenset({"svc", "ask"}),
            idle_s=60.0, ask_state=AskState())


def test_should_ask_when_everything_says_yes():
    assert should_ask(NOW, **_YES) is True


@pytest.mark.parametrize("key,value", [
    ("setting_absent", False),          # already answered, either way
    ("native", False),                  # a WSL home: never
    ("claude_found", False),            # nothing to run
    ("work_login", True),               # asked only in the terminal
    ("board_caps", frozenset({"svc"})),  # an older board: terminal only
    ("board_caps", frozenset()),
    ("idle_s", float(IDLE_LIMIT_S)),    # nobody at the computer
    ("ask_state", AskState(times=ASK_AT_MOST, last_at=0.0)),
    ("ask_state", AskState(declined=True)),
    ("ask_state", AskState(times=1, last_at=NOW - ASK_EVERY_S + 1)),
])
def test_each_condition_alone_stops_the_ask(key, value):
    assert should_ask(NOW, **dict(_YES, **{key: value})) is False


def test_an_os_that_cannot_say_idle_asks_only_after_other_activity():
    assert should_ask(NOW, **dict(_YES, idle_s=None)) is False
    assert should_ask(NOW, **dict(_YES, idle_s=None,
                                  other_at=NOW - 8 * 3600)) is False
    assert should_ask(NOW, **dict(_YES, idle_s=None,
                                  other_at=NOW - 60)) is True


def test_a_day_after_the_last_ask_it_asks_again():
    st = AskState(times=1, last_at=NOW - ASK_EVERY_S)
    assert should_ask(NOW, **dict(_YES, ask_state=st)) is True


def test_three_laters_then_never():
    st = AskState()
    t = NOW
    for _ in range(ASK_AT_MOST):
        assert should_ask(t, **dict(_YES, ask_state=st)) is True
        st = AskState(times=st.times + 1, last_at=t)   # sent; "later"
        t += ASK_EVERY_S
    for _ in range(5):
        assert should_ask(t, **dict(_YES, ask_state=st)) is False
        t += ASK_EVERY_S


def test_ask_state_lives_beside_the_run_state(tmp_path):
    home = str(tmp_path)
    save_state(home, State(last_run_at=5.0))
    save_ask(home, AskState(times=2, last_at=7.0, declined=False))
    assert load_state(home).last_run_at == 5.0     # "run" left alone
    assert load_ask(home) == AskState(2, 7.0, False)
    save_state(home, State(last_run_at=9.0))       # and the other way round
    assert load_ask(home) == AskState(2, 7.0, False)
    with open(os.path.join(home, ur.STATE_FILE), encoding="utf-8") as f:
        doc = json.load(f)
    assert set(doc) == {"run", "ask"}


@pytest.mark.parametrize("ask", [
    None, "x", [], {"times": "2"}, {"times": True}, {"last_at": "y"},
    {"declined": 1}, {"times": -1}])
def test_a_bad_ask_record_is_a_fresh_one(tmp_path, ask):
    home = str(tmp_path)
    with open(os.path.join(home, ur.STATE_FILE), "w", encoding="utf-8") as f:
        json.dump({"ask": ask}, f)
    assert load_ask(home) == AskState()


class _Asker:
    """A BoardAsk over tmp_path with every input a test can turn."""

    def __init__(self, home, *, kind=None, idle_s=60.0, work=False,
                 claude=True, clock=NOW, view=None):
        """`home` is the caller's (tmp_path under the sandbox): .blink and
        the stand-in claude are written there and nowhere else. `view`,
        given, replaces the config look."""
        import dataclasses

        from pc import claude_home, claude_plan
        home = pathlib.Path(home)
        self.blink = pathlib.Path(inside(home, home / ".blink"))
        self.blink.mkdir(exist_ok=True)
        self.clock = [clock]
        self.idle_s = [idle_s]
        self.idle_asked = 0
        self.views = 0
        rec = dataclasses.replace(claude_home.from_environ({}),
                                  kind=kind or claude_home.NATIVE)
        if claude:
            b = pathlib.Path(inside(home, home / ".local" / "bin"))
            b.mkdir(parents=True, exist_ok=True)
            exe = b / ("claude.exe" if sys.platform == "win32" else "claude")
            exe.write_text("")
        if view is None:
            view = dataclasses.replace(claude_plan.EMPTY_VIEW,
                                       spend_seat=work)
        self.view = [view]

        def look(now):
            self.views += 1
            return self.view[0]

        def idle():
            self.idle_asked += 1
            return self.idle_s[0]

        self.a = ur.BoardAsk(str(self.blink), lambda: rec, look,
                             now=lambda: self.clock[0], idle=idle)

    def ask(self):
        return load_ask(str(self.blink))

    def setting(self):
        from pc import user_config
        return user_config.load(str(self.blink)).get(ur.SETTING)


CAPS = frozenset({"svc", "ask"})


def test_board_ask_due_and_spaced_a_day_when_answered(tmp_path,
                                                      monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    assert k.a.due(CAPS) is True
    k.a.asked()
    # Sent, not counted: only an answer shows the person saw it.
    assert k.ask() == AskState(0, 0.0, False, sent_at=NOW)
    assert k.a.due(CAPS) is False
    k.clock[0] += 60
    k.a.answer("later")
    assert k.ask() == AskState(1, NOW + 60, False, sent_at=NOW)
    k.clock[0] += ur.ASK_RETRY_S
    assert k.a.due(CAPS) is False                  # not again today
    k.clock[0] = NOW + 60 + ASK_EVERY_S
    assert k.a.due(CAPS) is True


def test_an_unanswered_ask_is_sent_again_an_hour_later(tmp_path,
                                                      monkeypatch):
    # V21 of the /code-review max: a dozing board drops the ask after ten
    # minutes, and the daemon waited a day anyway, every day -- so the
    # person the board ask is for was never asked. No answer: the next
    # goes out an hour later, still only while someone is at the computer.
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    k.a.asked()
    k.clock[0] = NOW + ur.ASK_RETRY_S - 1
    assert k.a.due(CAPS) is False
    k.clock[0] = NOW + ur.ASK_RETRY_S
    k.idle_s[0] = IDLE_LIMIT_S + 1
    assert k.a.due(CAPS) is False                  # nobody there
    k.idle_s[0] = 60.0
    assert k.a.due(CAPS) is True


def test_board_ask_never_for_a_board_without_the_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    assert k.a.due(frozenset({"svc"})) is False
    assert k.idle_asked == 0 and k.views == 0      # nothing costly asked


def test_board_ask_never_on_a_work_login(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert _Asker(tmp_path, work=True).a.due(CAPS) is False


def test_board_ask_never_on_a_wsl_home(tmp_path, monkeypatch):
    from pc import claude_home
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path, kind=claude_home.WSL)
    assert k.a.due(CAPS) is False
    assert k.views == 0                            # no UNC config read


def test_board_ask_never_without_claude_code(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert _Asker(tmp_path, claude=False).a.due(CAPS) is False


def test_board_ask_never_to_an_empty_room(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path, idle_s=IDLE_LIMIT_S + 1)
    assert k.a.due(CAPS) is False


def test_board_ask_never_once_the_setting_exists(tmp_path, monkeypatch):
    from pc import user_config
    monkeypatch.setenv("PATH", "")
    for value in (True, False):
        k = _Asker(tmp_path)
        user_config.put(str(k.blink), ur.SETTING, value)
        assert k.a.due(CAPS) is False
        assert k.idle_asked == 0


def test_board_ask_never_when_config_cannot_be_read(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    (k.blink / "config.json").write_text("{not json")
    assert k.a.due(CAPS) is False


def test_the_idle_probe_is_asked_last(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path, work=True)
    k.a.due(CAPS)
    assert k.idle_asked == 0


def test_answer_on_turns_it_on(tmp_path, monkeypatch):
    k = _Asker(tmp_path)
    k.a.asked()
    k.a.answer("on")
    assert k.setting() is True
    assert k.ask().declined is False


def test_answer_no_turns_it_off_for_good(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    k.a.asked()
    k.a.answer("no")
    assert k.setting() is False
    assert k.ask().declined is True
    # Even were the setting removed by hand, a no stays a no on the board.
    os.remove(k.blink / "config.json")
    k.clock[0] += 10 * ASK_EVERY_S
    assert k.a.due(CAPS) is False


def test_answer_later_counts_one_ask_and_writes_nothing_else(tmp_path,
                                                            monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    for _ in range(ASK_AT_MOST):
        assert k.a.due(CAPS) is True
        k.a.asked()
        k.a.answer("later")
        assert k.setting() is None
        k.clock[0] += ASK_EVERY_S
    assert k.ask().times == ASK_AT_MOST
    assert k.a.due(CAPS) is False


@pytest.mark.parametrize("junk", ["yes", "", None, 1, "ON"])
def test_an_unknown_answer_changes_nothing(tmp_path, junk):
    k = _Asker(tmp_path)
    k.a.answer(junk)
    assert k.setting() is None and k.ask() == AskState()


def test_a_failed_save_still_holds_the_day(tmp_path, monkeypatch):
    """save_ask is one try; the copy held in memory is the floor, so a disk
    that refuses the write does not put the box up at every heartbeat."""
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)

    def refuse(*a, **kw):
        raise OSError("read-only")
    monkeypatch.setattr(ur, "save_ask", refuse)
    k.a.asked()
    assert k.a.due(CAPS) is False


def test_board_ask_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)

    def boom():
        raise RuntimeError("x")
    k.a._idle = boom
    assert k.a.due(CAPS) is False
    monkeypatch.setattr(ur.user_config, "put", lambda *a: boom())
    k.a.answer("on")                               # swallowed, not raised


def test_the_daemon_builds_one_board_ask_and_hands_it_to_the_bridge():
    import ast

    import claude_usage_bridge as cub
    src = pathlib.Path(cub.__file__).resolve().with_name(
        "claude_usage_bridge.py")
    tree = ast.parse(src.read_text(encoding="utf-8"))
    main = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)
                and n.name == "main")
    parents = {c: p for p in ast.walk(main) for c in ast.iter_child_nodes(p)}
    built = [n for n in ast.walk(main) if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "board_ask"]
    assert len(built) == 1
    node = built[0]
    while node in parents:              # once, not per connection
        node = parents[node]
        assert not isinstance(node, (ast.While, ast.For)), "in a loop"
    bridges = [n for n in ast.walk(main) if isinstance(n, ast.Call)
               and getattr(n.func, "id", None) == "Bridge"]
    assert bridges and all(any(k.arg == "refresh_ask" for k in c.keywords)
                           for c in bridges)


def test_no_board_ask_under_a_scenario(monkeypatch, tmp_path):
    import claude_usage_bridge as cub
    monkeypatch.setenv("BLINK_SCENARIO", "x.json")
    assert cub.board_ask(str(tmp_path)) is None
    monkeypatch.delenv("BLINK_SCENARIO")
    assert isinstance(cub.board_ask(str(tmp_path)), ur.BoardAsk)


# --- final review, Important 1: turning it back on is a fresh start --------

def _failing_watch(home, monkeypatch):
    """A watch one failure from its day of failures, the setting on, and a
    runner that always fails; returns (watch, runs). Everything is written
    under `home`, the caller's (tmp_path under the sandbox)."""
    from pc import user_config
    tmp_path = pathlib.Path(inside(home, home))
    _write_config(tmp_path, NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    runs = []
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               runs.append(1) or subprocess.CompletedProcess(argv, 2, b"",
                                                            None))
    ur.save_state(str(t.blink), State(last_run_at=NOW - 7200, fails=26,
                                      failing_since=NOW - ur.GIVE_UP_S))
    user_config.put(str(t.blink), ur.SETTING, True)
    t.w.tick_once()
    assert t.state().off_reason == "failing"
    assert user_config.load(str(t.blink))[ur.SETTING] is False
    return t, runs


def _turn_on(t, at):
    """What `blink config usage-refresh on` does."""
    from pc import user_config
    user_config.put(str(t.blink), ur.SETTING, True)
    ur.clear_off(str(t.blink), now=at)


def test_reenabled_after_failing_one_failure_does_not_turn_it_off(
        tmp_path, monkeypatch, capsys):
    # The review's reproduction: the watch sees the setting off first, then
    # the person turns it on, then one run fails (a network blip). Before,
    # the watch's memory kept fails=26 and a day-old failing_since, and that
    # one failure turned it off again at once.
    from pc import user_config
    t, runs = _failing_watch(tmp_path, monkeypatch)
    t.clock[0] = NOW + 60
    t.w.tick_once()                      # sees it off
    _turn_on(t, NOW + 120)
    t.clock[0] = NOW + ur.REFRESH_AFTER_S   # spacing from the last run
    t.w.tick_once()
    assert len(runs) == 2
    s = t.state()
    assert s.off_reason == "" and s.fails == 1
    assert s.failing_since == NOW + ur.REFRESH_AFTER_S
    assert user_config.load(str(t.blink))[ur.SETTING] is True


def test_reenabled_within_one_tick_runs_again(tmp_path, monkeypatch):
    # The other order (Task 6 note): turned on before the watch ever saw it
    # off. Before, the reason held in memory kept it off until a restart
    # while `blink status` said "on".
    from pc import user_config
    t, runs = _failing_watch(tmp_path, monkeypatch)
    _turn_on(t, NOW + 30)
    t.clock[0] = NOW + 60
    t.w.tick_once()
    assert len(runs) == 1                # the throttle still holds
    t.clock[0] = NOW + ur.REFRESH_AFTER_S
    t.w.tick_once()
    assert len(runs) == 2
    assert t.state().off_reason == "" and t.state().fails == 1
    assert user_config.load(str(t.blink))[ur.SETTING] is True


@pytest.mark.allow_claude_launch
def test_a_cost_off_holds_until_turned_on_with_blink_config(tmp_path,
                                                            monkeypatch):
    from pc import user_config
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    costly = json.loads(ZERO)
    costly.update(num_turns=1, total_cost_usd=0.02)
    exe, rec = _moving_claude(tmp_path, json.dumps(costly), NOW)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    user_config.put(str(t.blink), ur.SETTING, True)
    t.w.tick_once()
    assert t.state().off_reason == "cost"
    rec.unlink()
    t.clock[0] = NOW + 60
    t.w.tick_once()                      # sees it off
    # The key flipped by hand, not `blink config`: the reason on disk holds.
    user_config.put(str(t.blink), ur.SETTING, True)
    t.clock[0] = NOW + 3600
    t.w.tick_once()
    assert not rec.exists()
    _turn_on(t, NOW + 3600)
    t.clock[0] = NOW + 7200
    t.w.tick_once()
    assert rec.exists()


def test_a_state_file_that_reads_as_nothing_never_lifts_a_held_cost(
        tmp_path, monkeypatch):
    # Only a newer cleared_at lifts what the watch holds; a corrupt file
    # loads as all zeros and must not.
    from pc import user_config
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    runs = []
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               runs.append(1))
    t.w._mem = State(last_run_at=NOW - 7200, off_reason="cost",
                     cleared_at=5.0)
    user_config.put(str(t.blink), ur.SETTING, True)
    (t.blink / ur.STATE_FILE).write_text("{broken")
    t.w.tick_once()
    assert runs == []


def test_clear_off_always_writes_a_stamp(tmp_path):
    home = str(tmp_path)
    ur.clear_off(home, now=42.0)
    assert load_state(home).cleared_at == 42.0
    save_state(home, State(last_run_at=7.0, fails=3, failing_since=1.0,
                           off_reason="failing"))
    ur.clear_off(home, now=50.0)
    assert load_state(home) == State(last_run_at=7.0, cleared_at=50.0)


@pytest.mark.parametrize("run", [{"cleared_at": "x"}, {"cleared_at": True},
                                 {"missing": 1},
                                 {"last_run_at": float("nan")},
                                 {"last_run_at": float("inf")},
                                 {"last_run_at": True},
                                 {"failing_since": float("-inf")},
                                 {"cleared_at": float("nan")}])
def test_a_bad_new_field_is_a_fresh_state(tmp_path, run):
    with open(os.path.join(str(tmp_path), ur.STATE_FILE), "w",
              encoding="utf-8") as f:
        json.dump({"run": run}, f)
    assert load_state(str(tmp_path)) == State()


# --- final review, Important 2: finding claude without the shell's PATH ----

def _exe_at(d, name=CLAUDE):
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text("")
    return str(p)


# Homebrew, a user npm prefix and nvm are POSIX installs: find_claude looks
# in them off Windows only, where npm's claude.cmd lands in %APPDATA%\npm,
# which the npm installer puts on the PATH that is searched first.
POSIX_ONLY = pytest.mark.skipif(
    WIN, reason="a POSIX installer's folder; not searched on Windows")


@pytest.mark.parametrize("where", [
    (".claude", "local"),
    pytest.param((".npm-global", "bin"), marks=POSIX_ONLY)])
def test_find_claude_in_the_other_installers_folders(tmp_path, monkeypatch,
                                                     where):
    home = tmp_path / "h"
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    exe = _exe_at(home.joinpath(*where))
    assert find_claude(str(home)) == exe


@POSIX_ONLY
def test_find_claude_in_homebrew(tmp_path, monkeypatch):
    home = tmp_path / "h"
    brew = tmp_path / "opt" / "homebrew" / "bin"
    monkeypatch.setattr(ur, "SYSTEM_BIN_DIRS", (str(brew),))
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    exe = _exe_at(brew)
    assert find_claude(str(home)) == exe
    # The official installer's folder comes first.
    local = _exe_at(home / ".local" / "bin")
    assert find_claude(str(home)) == local


@POSIX_ONLY
def test_find_claude_takes_the_newest_nvm_node(tmp_path, monkeypatch):
    home = tmp_path / "h"
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    node = home / ".nvm" / "versions" / "node"
    _exe_at(node / "v9.11.2" / "bin")
    new = _exe_at(node / "v20.11.1" / "bin")   # newer, though "v2" < "v9"
    assert find_claude(str(home)) == new
    # Only the newest Node is looked in: the one nvm's default most likely
    # is, rather than a claude left in a version nobody runs.
    (node / "v22.1.0" / "bin").mkdir(parents=True)
    assert find_claude(str(home)) is None


def test_the_recorded_path_comes_first_and_a_gone_one_falls_back(
        tmp_path, monkeypatch):
    home = tmp_path / "h"
    blink = tmp_path / ".blink"
    blink.mkdir()
    local = _exe_at(home / ".local" / "bin")
    rec = _exe_at(tmp_path / "opt" / "homebrew" / "bin")
    exe, _ = _fake_claude(tmp_path, ZERO)
    _on_path(monkeypatch, exe)            # even ahead of PATH
    ur.remember_claude(str(blink), rec)
    assert ur.recorded_claude(str(blink)) == rec
    assert ur.locate_claude(str(blink), str(home)) == rec
    os.remove(rec)
    assert _same(ur.locate_claude(str(blink), str(home)), exe)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    assert ur.locate_claude(str(blink), str(home)) == local


def test_remember_claude_keeps_the_rest_of_the_file(tmp_path):
    home = str(tmp_path)
    # Absolute on this OS: remember_claude keeps abspath(exe), and on
    # Windows "/opt/homebrew/bin/claude" comes back as C:\opt\homebrew\...
    exe = str(tmp_path / "bin" / CLAUDE)
    save_state(home, State(fails=2))
    ur.save_ask(home, ur.AskState(times=1))
    ur.remember_claude(home, exe)
    assert load_state(home).fails == 2 and ur.load_ask(home).times == 1
    save_state(home, State(fails=3))        # and the other way round
    assert ur.recorded_claude(home) == exe


@pytest.mark.parametrize("junk", [3, "", "relative/claude", None])
def test_a_bad_recorded_path_is_none(tmp_path, junk):
    with open(os.path.join(str(tmp_path), ur.STATE_FILE), "w",
              encoding="utf-8") as f:
        json.dump({"exe": junk}, f)
    assert ur.recorded_claude(str(tmp_path)) is None


@pytest.mark.allow_claude_launch
def test_the_daemon_runs_the_recorded_claude_with_no_path(tmp_path,
                                                          monkeypatch,
                                                          capsys):
    # launchd's PATH holds no claude; the CLI recorded where it was.
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    exe, rec = _moving_claude(tmp_path, ZERO, NOW + 2)
    t = _Watch(tmp_path, monkeypatch)
    # The service manager's own PATH, with no claude in it: launchd's, or
    # on Windows the system folder alone (cmd.exe starts the fake there).
    monkeypatch.setenv("PATH", os.path.join(os.environ["SystemRoot"],
                                            "System32")
                       if WIN else "/usr/bin:/bin:/usr/sbin:/sbin")
    assert ur.find_claude(os.environ["HOME"]) is None
    ur.remember_claude(str(t.blink), exe)
    t.w.tick_once()
    assert rec.exists()
    assert capsys.readouterr().err.splitlines() == ["usage refresh ran"]


def test_a_daemon_that_finds_no_claude_says_so_in_the_state(tmp_path,
                                                            monkeypatch):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    found = [None]
    monkeypatch.setattr(ur, "find_claude", lambda home: found[0])
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               subprocess.CompletedProcess(argv, 3, b"", None))
    t.w.tick_once()
    assert t.state().missing is True
    found[0] = "/x/claude"
    t.w.tick_once()
    assert t.state().missing is False and t.state().fails == 1


# --- final review, Important 3: a cache with no figures still moves --------

def _null_cache_doc(fetched_at):
    return {"oauthAccount": {"accountUuid": ACCOUNT},
            "cachedUsageUtilization": {
                "accountUuid": ACCOUNT,
                "fetchedAtMs": int(fetched_at * 1000),
                "utilization": {"five_hour": None, "seven_day": None}}}


def test_the_view_carries_the_caches_own_fetch_time():
    from pc import claude_plan
    v = claude_plan._view(_null_cache_doc(NOW - 60), 0.0)
    assert v.windows is None and v.anchor is None
    assert v.cache_fetched_at == NOW - 60
    assert ur._cache_at(v) == NOW - 60
    other = _null_cache_doc(NOW)
    other["cachedUsageUtilization"]["accountUuid"] = "someone-else"
    assert claude_plan._view(other, 0.0).cache_fetched_at is None


@pytest.mark.allow_claude_launch
def test_a_run_that_moves_an_all_null_cache_is_ok_and_spaced(tmp_path,
                                                            monkeypatch,
                                                            capsys):
    home = pathlib.Path(os.environ["HOME"])
    (home / ".claude.json").write_text(
        json.dumps(_null_cache_doc(NOW - 3600)))
    exe, rec = _moving_claude(tmp_path, ZERO, NOW + 2, doc=_null_cache_doc)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch)
    t.w.tick_once()
    assert t.state().fails == 0 and t.state().last_run_at == NOW
    assert capsys.readouterr().err.splitlines() == ["usage refresh ran"]
    rec.unlink()
    t.clock[0] = NOW + ur.REFRESH_AFTER_S - 60
    t.w.tick_once()                      # fresh: 25 min from the cache
    assert not rec.exists()
    t.clock[0] = NOW + ur.REFRESH_AFTER_S + 5
    t.w.tick_once()
    assert rec.exists()


# --- final review, Important 4: an ask counts only when it was seen --------

def test_an_ask_never_answered_is_asked_again_daily_past_three(tmp_path,
                                                             monkeypatch):
    # A board that dozed through every ask (withdrawn, or dropped after ten
    # minutes) sends no answer; none of them was seen, so none counts.
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    for _ in range(ASK_AT_MOST + 2):
        assert k.a.due(CAPS) is True
        k.a.asked()
        assert k.a.due(CAPS) is False        # an hour apart
        k.clock[0] += ur.ASK_RETRY_S
    assert k.ask().times == 0


def test_three_seen_laters_then_never(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    for i in range(ASK_AT_MOST):
        assert k.a.due(CAPS) is True
        k.a.asked()
        k.a.answer("later")
        assert k.ask().times == i + 1
        k.clock[0] += ASK_EVERY_S
    assert k.a.due(CAPS) is False


@pytest.mark.parametrize("have", [True, False])
@pytest.mark.parametrize("a", ["on", "no"])
def test_an_answer_after_the_choice_was_made_changes_nothing(tmp_path,
                                                             have, a):
    # A box answered after `blink install` or `blink config` chose must not
    # overturn that choice.
    from pc import user_config
    k = _Asker(tmp_path)
    k.a.asked()
    user_config.put(str(k.blink), ur.SETTING, have)
    k.a.answer(a)
    assert k.setting() is have
    assert k.ask().declined is False


def test_an_answer_when_config_cannot_be_read_changes_nothing(tmp_path):
    k = _Asker(tmp_path)
    (k.blink / "config.json").write_text("{not json")
    k.a.answer("on")
    assert (k.blink / "config.json").read_text() == "{not json"


# --- final review, Important 5: CLAUDE_CONFIG_DIR goes with the run --------

def _env_runner(seen):
    def runner(argv, **kw):
        seen.update(kw["env"])
        return subprocess.CompletedProcess(argv, 0, ZERO.encode(), None)
    return runner


def test_run_once_passes_the_recorded_config_dir(tmp_path, monkeypatch):
    from pc import claude_home
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    h = claude_home.from_environ({"CLAUDE_CONFIG_DIR": str(tmp_path / "cc")})
    assert h.config_dir_set
    seen = {}
    run_once("c", str(tmp_path), _env_runner(seen), home=h)
    assert seen["CLAUDE_CONFIG_DIR"] == h.config_dir
    assert seen["BLINK_REFRESH"] == "1"


def test_run_once_drops_a_config_dir_the_record_did_not_choose(tmp_path,
                                                               monkeypatch):
    from pc import claude_home
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "elsewhere"))
    h = claude_home.from_environ({})
    assert not h.config_dir_set
    seen = {}
    run_once("c", str(tmp_path), _env_runner(seen), home=h)
    assert "CLAUDE_CONFIG_DIR" not in seen


def test_the_watch_hands_its_home_to_the_run(tmp_path, monkeypatch):
    import dataclasses

    from pc import claude_home
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    cc = pathlib.Path(os.environ["HOME"]) / "cc"
    cc.mkdir()
    (cc / ".claude.json").write_text(json.dumps(_config_doc(NOW - 3600)))
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    seen = {}
    t = _Watch(tmp_path, monkeypatch, runner=_env_runner(seen))
    rec = dataclasses.replace(
        claude_home.from_environ({"CLAUDE_CONFIG_DIR": str(cc)}),
        kind=claude_home.NATIVE)
    t.w._home = lambda: rec
    t.w._view = ur.config_view(lambda: rec)
    t.w.tick_once()
    assert seen["CLAUDE_CONFIG_DIR"] == str(cc)


def test_usage_refresh_does_not_import_ota():
    assert not hasattr(ur, "ota")


# --- /code-review max of feat/usage-refresh --------------------------------

def test_a_deeply_nested_state_file_is_a_fresh_state(tmp_path):
    # V15: json raises RecursionError, not ValueError, for an array nested
    # thousands deep; `blink status` and `config usage-refresh on` died.
    home = str(tmp_path)
    with open(os.path.join(home, ur.STATE_FILE), "w", encoding="utf-8") as f:
        f.write("[" * 100000)
    assert load_state(home) == State()
    assert load_ask(home) == AskState()
    assert ur.recorded_claude(home) is None
    ur.clear_off(home, now=5.0)
    assert load_state(home) == State(cleared_at=5.0)


@pytest.mark.parametrize("ask", [{"last_at": float("nan")},
                                 {"last_at": float("inf")},
                                 {"sent_at": float("nan")},
                                 {"sent_at": "x"}])
def test_a_non_finite_ask_time_is_a_fresh_one(tmp_path, ask):
    with open(os.path.join(str(tmp_path), ur.STATE_FILE), "w",
              encoding="utf-8") as f:
        json.dump({"ask": ask}, f)
    assert load_ask(str(tmp_path)) == AskState()


def test_clear_off_forgets_that_claude_was_missing(tmp_path):
    home = str(tmp_path)
    save_state(home, State(last_run_at=7.0, missing=True))
    ur.clear_off(home, now=9.0)
    assert load_state(home).missing is False


def _project_with_claude(tmp_path, name):
    proj = tmp_path / "project"
    proj.mkdir()
    p = proj / name
    p.write_text("@echo off\n" if name.lower().endswith(".cmd")
                 else "#!/bin/sh\n")
    p.chmod(0o755)
    return proj


@pytest.mark.parametrize("entry", ["", ".", "cwd"])
def test_a_claude_in_the_current_folder_is_never_found(tmp_path, monkeypatch,
                                                       entry):
    # V18: shutil.which on Windows looks in the current folder first, so a
    # project's claude.cmd was recorded by `blink config usage-refresh on`
    # and run by the daemon. Never the current folder, however PATH names
    # it.
    proj = _project_with_claude(tmp_path, CLAUDE if not WIN else "claude.cmd")
    monkeypatch.chdir(proj)
    named = {"": str(tmp_path / "empty"), ".": ".", "cwd": str(proj)}[entry]
    monkeypatch.setenv("PATH", named)
    assert find_claude(str(tmp_path / "h")) is None


def test_a_claude_cmd_in_the_current_folder_is_never_found_on_windows(
        tmp_path, monkeypatch):
    # Spelled as PATHEXT spells it: posing as Windows on Linux, the file
    # system still tells claude.cmd from claude.CMD.
    proj = _project_with_claude(tmp_path, "claude.CMD")
    monkeypatch.chdir(proj)
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("PATHEXT", ".COM;.EXE;.BAT;.CMD")
    monkeypatch.setattr(sys, "platform", "win32")
    assert find_claude(str(tmp_path / "h")) is None
    # The same file in a PATH folder that is not the current one is found.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(proj))
    assert _same(find_claude(str(tmp_path / "h")), str(proj / "claude.CMD"))


# --- no refresh at night, and what a refresh counts as ----------------------

def test_a_linux_tick_with_nothing_else_going_on_never_runs(tmp_path,
                                                           monkeypatch):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    t = _Watch(tmp_path, monkeypatch, idle_s=None,
               runner=lambda *a, **k: 1 / 0)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t.w.tick_once()
    t.clock[0] = NOW + 8 * 3600
    t.w.tick_once()
    assert t.state() == State()


@pytest.mark.allow_claude_launch
def test_activity_for_is_set_by_a_run_after_a_real_idle_reading(
        tmp_path, monkeypatch):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    exe, rec = _moving_claude(tmp_path, ZERO, NOW + 2)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch, idle_s=60.0)
    assert t.w.activity_for(NOW + 2) is None
    t.w.tick_once()
    assert rec.exists()
    assert t.w.activity_for(NOW + 2) == NOW
    # A cache fetched by anything else, later or long before, is not it.
    assert t.w.activity_for(NOW + ur.RUN_TIMEOUT_S + 1) is None
    assert t.w.activity_for(NOW - 3600) is None


@pytest.mark.allow_claude_launch
def test_a_run_under_the_linux_rule_is_no_activity(tmp_path, monkeypatch):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    exe, rec = _moving_claude(tmp_path, ZERO, NOW + 2)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch, idle_s=None, other=NOW - 20 * 60)
    t.w.tick_once()
    assert rec.exists()
    assert t.w.activity_for(NOW + 2) is None


@pytest.mark.allow_claude_launch
def test_a_failed_run_is_no_activity(tmp_path, monkeypatch):
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    exe, rec = _moving_claude(tmp_path, ZERO, NOW - 3600)   # cache unmoved
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch, idle_s=60.0)
    t.w.tick_once()
    assert rec.exists() and t.state().fails == 1
    assert t.w.activity_for(NOW) is None


def _usage_bus(held):
    import types

    from pc import ingest
    src = types.SimpleNamespace(get_provider_id=lambda: "claude",
                                poll=lambda now: list(held))
    return ingest.IngestionBus(providers=[src], now=lambda: NOW,
                               verdict=None)


def _cache_frame(at):
    from pc.providers import base
    return _frame(base.USAGE_SRC_ID, at, weekly_pct=15.0,
                  active_at=base.NO_CONTACT)


def test_the_bus_dates_a_proven_refresh_as_activity_and_no_other():
    bus = _usage_bus([_cache_frame(NOW - 90)])
    assert bus.poll()["active_age_s"] >= 14400          # unwired: nobody
    bus.credit_refresh(lambda fetched: NOW - 100 if fetched == NOW - 90
                       else None)
    assert bus.poll()["active_age_s"] == 100
    bus.credit_refresh(lambda fetched: None)
    assert bus.poll()["active_age_s"] >= 14400


def test_the_bus_never_credits_a_frame_that_is_not_the_cache():
    bus = _usage_bus([_frame("desktop", NOW - 7200, weekly_pct=10.0)])
    bus.credit_refresh(lambda fetched: NOW)
    assert bus.poll()["active_age_s"] == 7200


def test_bridge_wires_the_refresh_credit_to_the_bus(monkeypatch, tmp_path):
    import types

    import claude_usage_bridge as cub
    from pc import claude_home, user_config
    wired = []
    blink = inside(tmp_path, os.path.join(str(tmp_path), ".blink"))
    os.makedirs(blink, exist_ok=True)
    user_config.put(blink, ur.SETTING, True)
    monkeypatch.setattr(ur.RefreshWatch, "_run", lambda self: None)
    bus = types.SimpleNamespace(claude_fresh_at=lambda: None,
                                credit_refresh=wired.append)
    th = cub.start_usage_refresh(blink, bus, lambda: True)
    th.join(5)
    assert len(wired) == 1 and callable(wired[0])


def test_the_board_ask_on_linux_needs_other_activity(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path, idle_s=None)
    assert k.a.due(CAPS) is False
    k.a._other_at = lambda: NOW - 60
    assert k.a.due(CAPS) is True


def test_a_reading_dated_ahead_is_not_somebody_at_the_computer():
    """From the cut list of the /code-review max of 277b81a..4003b0b
    (verify/v6/repro_c27.py): a render dated five hours ahead by a clock
    since put right counted as activity "now" for five hours, on Linux as
    somebody at the desk all night, and held every refresh off as a fresh
    source. A reading dated ahead of now says nothing."""
    now = 1_800_000_000.0
    ahead = now + 5 * 3600
    assert ur.at_computer(now, None, ahead) is False
    assert ur.at_computer(now, 3 * 3600.0, ahead) is False
    assert ur.at_computer(now, None, now - 60) is True
    assert ur.due(now, enabled=True, native=True, board_alive=True,
                  idle_s=0.0, cache_at=None, other_at=ahead,
                  state=ur.State()) is True


def _spend_frame_at(fetched, active):
    from pc.providers import base
    return _frame(base.SPEND_SRC_ID, fetched, plan=base.PLAN_SPEND,
                  spend_usd=12.34, spend_limit_usd=250.0, session_pct=4.9,
                  active_at=active)


@pytest.mark.parametrize("render", [None, 3 * 3600])
def test_the_bus_credits_the_spend_page_of_a_proven_refresh(render):
    """Item 8 of the /code-review max of 277b81a..4003b0b (verify/v9/c26):
    the credit was for the windows frame only, so on a seat billed by
    usage a proven run kept nothing awake, the feature's main audience
    included. The spend page from the same run's /usage is credited too,
    and never dated older than its own last render."""
    from pc.providers import base
    active = base.NO_CONTACT if render is None else NOW - render
    bus = _usage_bus([_spend_frame_at(NOW - 90, active)])
    bus.credit_refresh(lambda fetched: NOW - 100 if fetched == NOW - 90
                       else None)
    assert bus.poll()["active_age_s"] == 100
    newer = _usage_bus([_spend_frame_at(NOW - 90, NOW - 10)])
    newer.credit_refresh(lambda fetched: NOW - 100)
    assert newer.poll()["active_age_s"] == 10


@pytest.mark.allow_claude_launch
def test_a_restart_keeps_the_credit_for_the_cache_its_run_made(
        tmp_path, monkeypatch):
    """Item 8 (verify/v11/s1_restart.py): the proven run lived in the
    process's memory, so a daemon restarted two minutes after one (an
    update, a nudged cable is not it, a login) took the cache that run made
    for nobody there and the board dozed with the person at it. The last
    proven run is kept in usage-refresh.json's "run" half."""
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    exe, rec = _moving_claude(tmp_path, ZERO, NOW + 2)
    _on_path(monkeypatch, exe)
    t = _Watch(tmp_path, monkeypatch, idle_s=60.0)
    t.w.tick_once()
    assert t.w.activity_for(NOW + 2) == NOW
    again = _Watch(tmp_path, monkeypatch, clock=NOW + 120, idle_s=60.0)
    assert again.w.activity_for(NOW + 2) == NOW
    assert again.w.activity_for(NOW + 3) is None
    # And the file's other halves still load.
    assert again.state().last_run_at == NOW


# --- review of PR #8, 2026-11-06 --------------------------------------------

@pytest.mark.parametrize("content, want", [
    (None, False),                         # no config.json at all
    ({}, False),                           # the key absent: never answered
    ({ur.SETTING: "true"}, False),
    ({ur.SETTING: 1}, False),
    ({ur.SETTING: "on"}, False),
    ({ur.SETTING: None}, False),
    ({ur.SETTING: False}, False),
    ({ur.SETTING: True}, True),
])
def test_only_a_literal_true_turns_the_refresh_on(tmp_path, content, want):
    """The one line between a desk that never answered and a `claude -p`
    on the owner's quota. Every watch test stubbed it, so `is not False`
    or a truthy check would have passed the whole suite."""
    blink = tmp_path / ".blink"
    blink.mkdir()
    if content is not None:
        (blink / "config.json").write_text(json.dumps(content))
    assert ur.enabled(str(blink)) is want


def test_a_desk_that_never_answered_runs_nothing(tmp_path, monkeypatch):
    # The real enabled() over a config.json without the key, and every
    # other condition saying yes: the runner must never be reached.
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    ran = []

    def runner(*a, **k):
        ran.append(a)
        raise OSError("not run")
    blink = tmp_path / ".blink"
    blink.mkdir()
    (blink / "config.json").write_text("{}")
    t = _Watch(tmp_path, monkeypatch, runner=runner,
               enabled=lambda: ur.enabled(str(blink)))
    t.w.tick_once()
    assert ran == [] and t.state() == State()
    # The same desk with the setting on does reach the runner, so the
    # nothing above is the gate's doing.
    (blink / "config.json").write_text(json.dumps({ur.SETTING: True}))
    t.w.tick_once()
    assert ran


def test_a_board_ask_that_raises_is_said_once_by_type(tmp_path, monkeypatch,
                                                      capsys):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)

    def broken(caps):
        raise RuntimeError("someone@example.com 42%")
    monkeypatch.setattr(k.a, "_due", broken)
    assert k.a.due(CAPS) is False
    assert k.a.due(CAPS) is False
    err = capsys.readouterr().err
    assert err.splitlines() == ["usage refresh ask failed (RuntimeError)"]
    assert "example" not in err and "42" not in err


@pytest.mark.parametrize("answer", ["on", "no"])
def test_an_answer_that_cannot_be_saved_is_said_by_type(tmp_path, monkeypatch,
                                                        capsys, answer):
    from pc import user_config
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)

    def refuse(*a, **kw):
        raise PermissionError(13, "refused")
    monkeypatch.setattr(user_config, "put", refuse)
    k.a.answer(answer)
    err = capsys.readouterr().err
    # The type, never which way the person answered.
    assert err.splitlines() == [
        "usage refresh answer not saved (PermissionError)"]
    assert k.ask().times == 1


def test_a_board_ask_fault_that_comes_back_is_said_again(tmp_path,
                                                         monkeypatch, capsys):
    # Once per streak, not once per process: a call that works ends it.
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    real = k.a._due

    def broken(caps):
        raise PermissionError(13, "refused")
    monkeypatch.setattr(k.a, "_due", broken)
    k.a.due(CAPS)
    monkeypatch.setattr(k.a, "_due", real)
    k.a.due(CAPS)
    monkeypatch.setattr(k.a, "_due", broken)
    k.a.due(CAPS)
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh ask failed (PermissionError)"] * 2


def test_an_exit_0_answer_that_is_not_the_result_is_said_so(
        tmp_path, monkeypatch, capsys):
    # Told apart from "no cache written" (a logged-out Claude Code), and
    # nothing the run printed goes into the line.
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               subprocess.CompletedProcess(argv, 0, b"secret 42%", None))
    t.w.tick_once()
    assert t.state().fails == 1
    err = capsys.readouterr().err
    assert err.splitlines() == ["usage refresh failed (unexpected output)"]
    assert "secret" not in err


def test_a_cost_guard_whose_setting_write_fails_says_so(tmp_path,
                                                         monkeypatch, capsys):
    # The state file holds it off; config.json still says on, and the log
    # says why, by type.
    from pc import user_config
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    costly = json.loads(ZERO)
    costly.update(num_turns=1, total_cost_usd=0.02)
    t = _Watch(tmp_path, monkeypatch, runner=lambda argv, **kw:
               subprocess.CompletedProcess(
                   argv, 0, json.dumps(costly).encode(), None))

    def refuse(*a, **k):
        raise PermissionError(13, "refused")
    monkeypatch.setattr(user_config, "put", refuse)
    t.w.tick_once()
    assert t.state().off_reason == "cost"
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh off (cost)",
        "usage refresh failed (PermissionError)"]


# --- the /usage version floor (USAGE_SINCE), 2026-11-06 ---------------------

@pytest.mark.parametrize("text, want", [
    ("2.1.318 (Claude Code)", (2, 1, 318)),
    ("2.1.120", (2, 1, 120)),
    ("3", (3, 0, 0)),
    ("claude version unknown", None),
    ("2.x.1 (Claude Code)", None),
    ("", None),
])
def test_parse_version(text, want):
    assert ur.parse_version(text) == want


@pytest.mark.parametrize("v, old", [
    ((2, 1, 100), True), ((2, 1, 113), True), ((2, 1, 119), True),
    ((2, 1, 120), False), ((2, 1, 318), False), ((3, 0, 0), False),
    (None, False),                     # cannot be told: judge() guards it
])
def test_version_too_old(v, old):
    assert ur.version_too_old(v) is old


def test_version_of_asks_once_per_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ur, "_versions", {})
    exe = tmp_path / "claude"
    exe.write_text("v1")
    calls = []

    def runner(argv, **kw):
        calls.append(argv)
        assert argv == [str(exe), "--version"] and kw["timeout"]
        return subprocess.CompletedProcess(argv, 0, b"2.1.119 (Claude Code)\n",
                                           None)
    assert REAL_VERSION_OF(str(exe), runner) == (2, 1, 119)
    assert REAL_VERSION_OF(str(exe), runner) == (2, 1, 119)
    assert len(calls) == 1
    exe.write_text("v2, a longer file")        # updated in place
    assert REAL_VERSION_OF(str(exe), runner) == (2, 1, 119)
    assert len(calls) == 2


@pytest.mark.parametrize("fault", [OSError, subprocess.TimeoutExpired])
def test_version_of_never_raises(tmp_path, monkeypatch, fault):
    monkeypatch.setattr(ur, "_versions", {})
    exe = tmp_path / "claude"
    exe.write_text("")

    def runner(argv, **kw):
        raise (fault("x") if fault is OSError else fault(argv, 1))
    assert REAL_VERSION_OF(str(exe), runner) is None
    assert REAL_VERSION_OF(str(tmp_path / "gone"), runner) is None


def test_a_claude_too_old_for_usage_is_never_run(tmp_path, monkeypatch,
                                                 capsys):
    # 2.1.119 answers /usage with two turns at no cost, which judge() reads
    # as COST: run, it turned the refresh off for a cost nobody paid.
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    monkeypatch.setattr(ur, "version_of", lambda *a, **k: (2, 1, 119))
    ran = []
    t = _Watch(tmp_path, monkeypatch,
               runner=lambda *a, **k: ran.append(a) or 1 / 0)
    t.w.tick_once()
    t.clock[0] += 3600
    t.w.tick_once()
    assert ran == [] and t.state().off_reason == ""
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh skipped (Claude Code too old for /usage)"]
    # Updated: run at the next tick, nothing to turn back on.
    monkeypatch.setattr(ur, "version_of", lambda *a, **k: (2, 1, 318))
    t.clock[0] += 3600
    t.w.tick_once()
    assert ran


def test_the_board_never_asks_with_a_claude_too_old_for_usage(tmp_path,
                                                              monkeypatch):
    monkeypatch.setenv("PATH", "")
    k = _Asker(tmp_path)
    monkeypatch.setattr(ur, "version_of", lambda *a, **k: (2, 1, 100))
    assert k.a.due(CAPS) is False
    monkeypatch.setattr(ur, "version_of", lambda *a, **k: (2, 1, 120))
    assert k.a.due(CAPS) is True


def test_a_claude_found_too_old_clears_wasnt_found(tmp_path, monkeypatch):
    # Status checks "wasn't found" before the version, so a held one would
    # hide "update Claude Code" for good.
    _write_config(pathlib.Path(os.environ["HOME"]), NOW - 3600)
    monkeypatch.setattr(ur, "find_claude", lambda home: "/x/claude")
    monkeypatch.setattr(ur, "version_of", lambda *a, **k: (2, 1, 100))
    t = _Watch(tmp_path, monkeypatch, runner=lambda *a, **k: 1 / 0)
    ur.save_state(str(t.blink), State(missing=True))
    t.w.tick_once()
    assert t.state().missing is False


def test_switch_on_is_a_fresh_start(tmp_path):
    from pc import usage_refresh
    bh = str(tmp_path / ".blink")
    st = usage_refresh.load_state(bh)
    st.off_reason, st.fails = "cost", 3
    usage_refresh.save_state(bh, st)
    usage_refresh.switch_on(bh, str(tmp_path))
    st = usage_refresh.load_state(bh)
    assert st.off_reason == "" and st.fails == 0 and st.cleared_at


# --- a run after each Claude Code turn ---------------------------------------
#
# Stop / StopFailure / <sid>.ended -> scan_stops -> poke -> POKE_DELAY_S later
# the same zero-cost /usage, past REFRESH_AFTER_S and the idle reading, never
# past a source that reported since the Stop, under one POKE_MIN_S floor for
# every session.

def _poke_runner(home, runs, fetched=lambda: NOW + 1000):
    """A runner that answers like a logged-in /usage and moves the cache."""
    def runner(argv, **kw):
        runs.append(argv)
        _write_config(home, fetched())
        return subprocess.CompletedProcess(argv, 0, ZERO.encode(), b"")
    return runner


def _poke_watch(tmp_path, monkeypatch, **kw):
    """A watch whose cache is fresh (so the plain timer is not due), with no
    other source, a counting fake claude, and the scan pointed at its state
    folder as a tick with the setting on leaves it."""
    home = pathlib.Path(os.environ["HOME"])
    _write_config(home, NOW - 30)
    runs = []
    kw.setdefault("other", None)
    kw.setdefault("idle_s", 5.0)
    t = _Watch(tmp_path, monkeypatch, runner=_poke_runner(home, runs), **kw)
    monkeypatch.setattr(ur, "find_claude", lambda h: "/x/claude")
    t.w._scan_dir = t.w._home().state_dir
    return t, runs


def _set_state(t, **kw):
    save_state(str(t.blink), State(**kw))


def _state_dir(t):
    d = pathlib.Path(t.w._home().state_dir)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _slot(t, sid, event, at):
    (_state_dir(t) / f"{sid}.state").write_text(
        json.dumps({"event": event, "t": at}))


# poke_due, pure

def _poke_due(**over):
    kw = dict(enabled=True, native=True, board_alive=True,
              state=State(last_run_at=NOW - ur.POKE_MIN_S),
              poke_at=NOW - ur.POKE_DELAY_S, other_at=None,
              idle_s=60.0, cache_at=NOW)
    kw.update(over)
    return ur.poke_due(NOW, **kw)


def test_poke_due_waits_the_delay_after_the_stop():
    assert _poke_due(poke_at=NOW - ur.POKE_DELAY_S + 1) is False
    assert _poke_due(poke_at=NOW - ur.POKE_DELAY_S) is True


def test_poke_due_holds_the_floor_and_runs_at_120_s():
    assert _poke_due(state=State(last_run_at=NOW - ur.POKE_MIN_S + 1)) is False
    assert _poke_due(state=State(last_run_at=NOW - ur.POKE_MIN_S)) is True
    assert ur.POKE_MIN_S == 120


def test_poke_due_waits_an_hour_in_the_failure_backoff():
    hourly = dict(fails=ur.BACKOFF_AFTER, failing_since=NOW - 7200)
    assert _poke_due(state=State(last_run_at=NOW - ur.POKE_MIN_S,
                                 **hourly)) is False
    assert _poke_due(state=State(last_run_at=NOW - ur.BACKOFF_S + 1,
                                 **hourly)) is False
    assert _poke_due(state=State(last_run_at=NOW - ur.BACKOFF_S,
                                 **hourly)) is True


@pytest.mark.parametrize("over", [
    {"enabled": False},
    {"native": False},
    {"board_alive": False},
    {"state": State(last_run_at=NOW - 3600, off_reason="cost")},
    {"state": State(last_run_at=NOW - 3600, off_reason="failing")},
], ids=lambda o: next(iter(o)))
def test_poke_due_keeps_every_other_guard(over):
    assert _poke_due(**over) is False


def test_poke_due_ignores_a_fresh_cache_and_an_idle_desk():
    assert _poke_due(cache_at=NOW, idle_s=float(ur.IDLE_LIMIT_S * 10)) is True
    assert _poke_due(idle_s=None) is True


def test_poke_due_skips_when_another_source_reported_since_the_stop():
    stop = NOW - ur.POKE_DELAY_S
    assert _poke_due(poke_at=stop, other_at=stop) is False
    assert _poke_due(poke_at=stop, other_at=stop + 2) is False
    # The redraw for the turn's last message, a moment before its Stop.
    assert _poke_due(poke_at=stop,
                     other_at=stop - ur.POKE_SOURCE_SLACK_S) is False
    # A source from before the turn ended does not show the turn.
    assert _poke_due(poke_at=stop,
                     other_at=stop - ur.POKE_SOURCE_SLACK_S - 1) is True
    assert _poke_due(poke_at=stop, other_at=NOW - ur.FRESH_SOURCE_S) is True


def test_poke_due_honours_a_later_due_time():
    assert _poke_due(due_at=NOW + 1) is False
    assert _poke_due(due_at=NOW) is True


# The watch: a pending run

def test_a_ripe_poke_runs_once_and_a_second_inside_the_floor_does_not(
        tmp_path, monkeypatch, capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _set_state(t, last_run_at=NOW - 3600)
    t.w.tick_once()
    assert runs == []                    # the plain timer is not due
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1 and runs[0][1:3] == ["-p", "/usage"]
    assert t.state().last_run_at == NOW and t.state().fails == 0
    assert capsys.readouterr().err.splitlines() == ["usage refresh ran"]
    t.clock[0] = NOW + 60
    t.w.poke(NOW + 50)
    t.w.tick_once()
    assert len(runs) == 1
    # Held for the floor, then it runs once.
    t.clock[0] = NOW + ur.POKE_MIN_S
    t.w.tick_once()
    assert len(runs) == 2


def test_the_poke_is_cleared_by_its_run(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1 and t.w._pending is None
    t.clock[0] = NOW + ur.POKE_MIN_S + 1          # inside POKE_TTL_S
    t.w.tick_once()
    assert len(runs) == 1


def test_a_failed_run_clears_the_poke_before_the_ttl(tmp_path, monkeypatch,
                                                     capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)

    def failing(argv, **kw):
        runs.append(argv)
        return subprocess.CompletedProcess(argv, 1, b"", b"")
    t.w._runner = failing
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1 and t.state().fails == 1
    assert t.w._pending is None
    # Past the floor, well inside POKE_TTL_S of the Stop: nothing again.
    t.clock[0] = NOW + ur.POKE_MIN_S + 10
    assert NOW + ur.POKE_MIN_S + 10 - (NOW - ur.POKE_DELAY_S) < ur.POKE_TTL_S
    t.w.tick_once()
    assert len(runs) == 1


def test_a_poke_that_finds_no_claude_is_spent(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    monkeypatch.setattr(ur, "find_claude", lambda h: None)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert t.w._pending is None
    monkeypatch.setattr(ur, "find_claude", lambda h: "/x/claude")
    t.clock[0] = NOW + 30
    t.w.tick_once()
    assert runs == []


def test_a_poke_that_arrives_during_a_run_stays_pending(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    inner = t.w._runner

    def during(argv, **kw):
        r = inner(argv, **kw)
        t.w.poke(t.clock[0])
        return r
    t.w._runner = during
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1 and t.w._pending is not None
    t.clock[0] = NOW + ur.POKE_MIN_S
    t.w.tick_once()
    assert len(runs) == 2


def test_a_burst_of_stops_does_not_postpone_the_run(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.poke(NOW)
    for i in range(1, 5):                 # a Stop every 2 s
        t.clock[0] = NOW + 2 * i
        t.w.poke(NOW + 2 * i)
    t.clock[0] = NOW + ur.POKE_DELAY_S
    t.w.tick_once()
    assert len(runs) == 1


def test_a_poke_is_skipped_when_a_status_line_reported_after_the_stop(
        tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.other[0] = NOW - 2                  # rendered after the turn ended
    t.w.tick_once()
    assert runs == [] and t.w._pending is None


def test_a_poke_is_skipped_for_a_redraw_just_before_the_stop(tmp_path,
                                                             monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.other[0] = NOW - ur.POKE_DELAY_S - 1
    t.w.tick_once()
    assert runs == [] and t.w._pending is None


def test_a_source_from_before_the_stop_does_not_hold_it(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch, other=NOW - 60)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1


def test_a_poke_with_an_off_reason_does_not_run(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _set_state(t, off_reason="cost", last_run_at=NOW - 3600)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert runs == []


def test_a_poke_in_the_failure_backoff_does_not_run(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _set_state(t, fails=ur.BACKOFF_AFTER, failing_since=NOW - 1000,
               last_run_at=NOW - 600)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert runs == []
    # An hour after the last run, a pending run may go. The cache is kept
    # younger than REFRESH_AFTER_S, so the plain timer could not be what ran.
    later = NOW - 600 + ur.BACKOFF_S
    t.clock[0] = later
    _write_config(t.home, later - 60)
    t.w.poke(later - ur.POKE_DELAY_S)
    assert not ur.due(later, enabled=True, native=True, board_alive=True,
                      idle_s=5.0, cache_at=later - 60, other_at=None,
                      state=t.state())
    t.w.tick_once()
    assert len(runs) == 1


@pytest.mark.parametrize("what", ["disabled", "no board", "wsl", "too old"])
def test_a_poke_keeps_the_other_guards(tmp_path, monkeypatch, what):
    from pc import claude_home
    kw = {"home_kind": claude_home.WSL} if what == "wsl" else {}
    t, runs = _poke_watch(tmp_path, monkeypatch, **kw)
    if what == "disabled":
        t.enabled[0] = False
    if what == "no board":
        t.alive[0] = False
    if what == "too old":
        monkeypatch.setattr(ur, "too_old", lambda exe, *a, **k: True)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert runs == []


def test_a_wsl_home_never_runs_on_a_poke(tmp_path, monkeypatch):
    from pc import claude_home
    t, runs = _poke_watch(tmp_path, monkeypatch, home_kind=claude_home.WSL)
    _slot(t, "w1", "Stop", NOW - ur.POKE_DELAY_S)
    for _ in range(3):
        t.w.tick_once()
        t.w.scan_stops()
        t.clock[0] += ur.POKE_MIN_S
        t.w.poke(t.clock[0] - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert runs == [] and t.w._scan_dir is None


def test_a_cost_answer_on_a_poked_run_turns_the_setting_off(tmp_path,
                                                           monkeypatch):
    from pc import user_config
    t, runs = _poke_watch(tmp_path, monkeypatch)
    user_config.put(str(t.blink), ur.SETTING, True)
    costly = json.loads(ZERO)
    costly.update(num_turns=1, total_cost_usd=0.02)

    def runner(argv, **kw):
        runs.append(argv)
        return subprocess.CompletedProcess(
            argv, 0, json.dumps(costly).encode(), b"")
    t.w._runner = runner
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert t.state().off_reason == "cost"
    assert user_config.load(str(t.blink))[ur.SETTING] is False
    t.clock[0] = NOW + 1000
    t.w.poke(t.clock[0] - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1


def test_a_pending_run_that_expires_says_so_once(tmp_path, monkeypatch,
                                                 capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch, alive=False)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    t.clock[0] = NOW + ur.POKE_TTL_S + 1
    t.w.tick_once()
    assert runs == [] and t.w._pending is None
    t.w.poke(t.clock[0])
    t.clock[0] += ur.POKE_TTL_S + ur.POKE_DELAY_S + 1
    t.w.tick_once()
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh skipped (turn not refreshed in time)"]


# Away from the desk

def test_a_turn_with_nobody_at_the_desk_still_refreshes(tmp_path,
                                                        monkeypatch):
    # Hours idle, no other source fresh, the plain timer held by the idle
    # gate: a turn that ends (an unattended session) still moves the dial.
    t, runs = _poke_watch(tmp_path, monkeypatch,
                          idle_s=float(ur.IDLE_LIMIT_S * 8), other=None)
    _write_config(t.home, NOW - 3600)     # stale: the timer would want to run
    t.w.tick_once()
    assert runs == []                     # ...and the idle gate holds it
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1
    # Not counted as someone at the computer: the board is not kept awake
    # by it, and the timer stays idle-gated after it.
    assert t.w.activity_for(NOW + 1000) is None
    assert t.state().proven_start is None
    t.clock[0] = NOW + 2 * ur.REFRESH_AFTER_S
    t.w.tick_once()
    assert len(runs) == 1


def test_a_poked_run_at_the_desk_counts_as_someone_there(tmp_path,
                                                         monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch, idle_s=60.0)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1
    assert t.w.activity_for(NOW + 1000) == NOW


def test_a_poked_run_with_no_idle_reading_is_not_proven(tmp_path,
                                                        monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch, idle_s=None)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1
    assert t.w.activity_for(NOW + 1000) is None


# Claude Code's /usage reuse window

def _unmoved_runner(runs):
    """A runner that answers a zero-cost success and leaves the cache."""
    def runner(argv, **kw):
        runs.append(argv)
        return subprocess.CompletedProcess(argv, 0, ZERO.encode(), b"")
    return runner


def test_an_unmoved_young_cache_is_inconclusive_not_a_failure(
        tmp_path, monkeypatch, capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w._runner = _unmoved_runner(runs)
    _set_state(t, fails=1, failing_since=NOW - 900, last_run_at=NOW - 900)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    s = t.state()
    assert len(runs) == 1
    assert s.fails == 1 and s.failing_since == NOW - 900   # neither counted
    assert s.last_run_at == NOW                            # nor reset
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh skipped (answer reused)"]


def test_three_reused_answers_in_a_row_do_not_start_the_backoff(
        tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w._runner = _unmoved_runner(runs)
    for i in range(3):
        now = NOW + i * ur.POKE_MIN_S
        t.clock[0] = now
        _write_config(t.home, now - 60)   # a minute old each time
        t.w._pending = None
        t.w.poke(now - ur.POKE_DELAY_S)
        t.w.tick_once()
    assert len(runs) == 3
    assert t.state().fails == 0
    assert ur.spacing(t.state()) == ur.REFRESH_AFTER_S


def test_a_reused_answer_is_tried_once_more_when_the_cache_is_old_enough(
        tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _write_config(t.home, NOW - 60)
    unmoved = _unmoved_runner(runs)
    t.w._runner = unmoved
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert len(runs) == 1
    again = NOW - 60 + ur.USAGE_REUSE_S
    t.clock[0] = again - 1
    t.w.tick_once()
    assert len(runs) == 1                 # not before the window
    t.clock[0] = again
    t.w.tick_once()
    assert len(runs) == 2                 # once, at the window
    t.clock[0] = again + ur.POKE_MIN_S
    t.w.tick_once()
    assert len(runs) == 2                 # and only once


def test_a_retry_for_a_reused_answer_outlives_the_stops_ttl(tmp_path,
                                                          monkeypatch,
                                                          capsys):
    # A run at L, a Stop at L+5. The run held by the floor goes at L+120 and
    # Claude Code answers from its reuse window (the cache, fetched about
    # L+10, is not rewritten), so the retry is due at L+10+USAGE_REUSE_S =
    # L+310: after Stop + POKE_TTL_S = L+305. It must still run, and the
    # expiry line must not be said.
    L = NOW
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _set_state(t, last_run_at=L)
    _write_config(t.home, L + 10)
    t.clock[0] = L + 5
    t.w.poke(L + 5)
    assert L + 5 + ur.POKE_TTL_S < L + 10 + ur.USAGE_REUSE_S

    answers = []

    def runner(argv, **kw):
        runs.append(argv)
        if len(runs) > 1:               # the retry: the cache is old enough
            _write_config(t.home, t.clock[0])
        answers.append(1)
        return subprocess.CompletedProcess(argv, 0, ZERO.encode(), b"")
    t.w._runner = runner
    for now in range(int(L) + 6, int(L) + 121):
        t.clock[0] = float(now)
        t.w.tick_once()
    assert len(runs) == 1               # at L+120, not before, and reused
    assert t.state().fails == 0 and t.w._pending is not None
    assert t.w._pending.due == L + 10 + ur.USAGE_REUSE_S
    capsys.readouterr()
    for now in range(int(L) + 121, int(L) + 10 + ur.USAGE_REUSE_S):
        t.clock[0] = float(now)
        t.w.tick_once()
    assert len(runs) == 1               # not before the cache is 5 min old
    t.clock[0] = L + 10 + ur.USAGE_REUSE_S
    t.w.tick_once()
    assert len(runs) == 2
    err = capsys.readouterr().err
    assert "turn not refreshed in time" not in err
    assert err.splitlines() == ["usage refresh ran"]
    assert t.w._pending is None and t.state().fails == 0


def test_a_retry_that_is_never_answered_still_expires(tmp_path, monkeypatch,
                                                      capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch, alive=False)
    t.w.poke(NOW)
    t.w._pending.due = NOW + 400
    t.clock[0] = NOW + 400 + ur.POKE_TTL_S
    t.w.tick_once()
    assert t.w._pending is not None      # still inside the TTL from due
    t.clock[0] += 1
    t.w.tick_once()
    assert t.w._pending is None and runs == []
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh skipped (turn not refreshed in time)"]


def test_an_unmoved_old_cache_is_still_a_failure(tmp_path, monkeypatch,
                                                 capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _write_config(t.home, NOW - ur.USAGE_REUSE_S - 1)
    t.w._runner = _unmoved_runner(runs)
    t.w.poke(NOW - ur.POKE_DELAY_S)
    t.w.tick_once()
    assert t.state().fails == 1
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh failed (no cache written)"]


# Seeing the turns: every session, one floor

def test_the_first_scan_is_a_baseline_and_pokes_nothing(tmp_path,
                                                        monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _slot(t, "s1", "Stop", NOW - 10)
    t.w.scan_stops()
    assert t.w._pending is None
    t.clock[0] += 60
    t.w.tick_once()
    assert runs == []


def test_a_new_stop_pokes_and_an_unchanged_one_does_not_again(tmp_path,
                                                              monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.scan_stops()
    _slot(t, "s1", "Stop", NOW)
    t.w.scan_stops()
    assert t.w._pending is not None and t.w._pending.last == NOW
    t.clock[0] = NOW + ur.POKE_DELAY_S
    t.w.tick_once()
    assert len(runs) == 1
    t.clock[0] = NOW + ur.POKE_MIN_S + 10
    t.w.scan_stops()                      # the same slot, unchanged
    assert t.w._pending is None
    t.w.tick_once()
    assert len(runs) == 1


def test_a_stop_failure_pokes_as_a_stop_does(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.scan_stops()
    # The exact string the shim writes: $1 of the StopFailure hook, which
    # pc/install_hooks registers.
    from pc import install_hooks
    assert "StopFailure" in [e for e, _ in install_hooks.HOOK_EVENTS]
    _slot(t, "s1", "StopFailure", NOW)
    t.w.scan_stops()
    t.clock[0] = NOW + ur.POKE_DELAY_S
    t.w.tick_once()
    assert len(runs) == 1


def test_a_session_that_ended_pokes(tmp_path, monkeypatch):
    # `claude -p` ends its session right after Stop and the shim removes the
    # slot, leaving only <sid>.ended (SessionEnd).
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.scan_stops()
    p = _state_dir(t) / "p1.ended"
    p.write_text("")
    os.utime(p, (NOW, NOW))
    t.w.scan_stops()
    t.clock[0] = NOW + ur.POKE_DELAY_S
    t.w.tick_once()
    assert len(runs) == 1


@pytest.mark.parametrize("event", ["UserPromptSubmit", "PreToolUse",
                                   "PostToolUse", "Notification",
                                   "SessionStart", "Interrupt"])
def test_other_events_do_not_poke(tmp_path, monkeypatch, event):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.scan_stops()
    _slot(t, "s1", event, NOW)
    t.w.scan_stops()
    assert t.w._pending is None


def test_a_stop_older_than_the_ttl_does_not_poke(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.scan_stops()
    _slot(t, "old", "Stop", NOW - ur.POKE_TTL_S - 1)
    t.w.scan_stops()
    assert t.w._pending is None


def test_codex_slots_are_not_looked_at(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.scan_stops()
    codex = _state_dir(t).parent / "state-codex"
    codex.mkdir()
    (codex / "x1.state").write_text(json.dumps({"event": "Stop", "t": NOW}))
    t.w.scan_stops()
    assert t.w._pending is None


def test_the_scan_skips_junk_and_still_sees_the_good_stop(tmp_path,
                                                          monkeypatch, capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w.scan_stops()
    d = _state_dir(t)
    (d / "j1.state").write_text('{"event":"Stop","t":')       # half written
    (d / "j2.state").write_text("[]")
    (d / "j3.state").write_text('{"event":"Stop","t":"x"}')
    (d / "j4.state").write_text('{"event":"Stop","t":NaN}')
    (d / "j5.state").write_text('{"event":"Stop","t":1' + "0" * 400 + "}")
    (d / "j6.state").write_text('{"event":"Stop"}')
    (d / "j7.state").write_bytes(b"\xff\xfe")
    (d / "dir.state").mkdir()
    _slot(t, "good", "Stop", NOW)
    t.w.scan_stops()
    assert capsys.readouterr().err == ""
    t.clock[0] = NOW + ur.POKE_DELAY_S
    t.w.tick_once()
    assert len(runs) == 1


def test_several_sessions_stopping_at_once_give_one_run(tmp_path,
                                                        monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    _set_state(t, last_run_at=NOW - 3600)
    t.w.scan_stops()
    for sid in ("a1", "b2", "c3"):
        _slot(t, sid, "Stop", NOW)
    t.w.scan_stops()
    t.clock[0] = NOW + ur.POKE_DELAY_S
    t.w.tick_once()
    assert len(runs) == 1
    # All three again inside the floor: one pending run, not three.
    t.clock[0] = NOW + 30
    for sid in ("a1", "b2", "c3"):
        _slot(t, sid, "Stop", NOW + 30)
    t.w.scan_stops()
    t.clock[0] = NOW + 40
    t.w.tick_once()
    assert len(runs) == 1
    t.clock[0] = NOW + ur.POKE_DELAY_S + ur.POKE_MIN_S
    t.w.tick_once()
    assert len(runs) == 2
    t.clock[0] += 30
    t.w.tick_once()
    assert len(runs) == 2


def test_a_missing_state_folder_does_not_raise(tmp_path, monkeypatch, capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    assert not pathlib.Path(t.w._scan_dir).exists()
    t.w.scan_stops()
    t.w.scan_stops()
    assert capsys.readouterr().err == "" and t.w._pending is None


def test_the_first_stop_after_the_state_folder_appears_pokes(tmp_path,
                                                             monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    assert not pathlib.Path(t.w._scan_dir).exists()
    t.w.scan_stops()                      # no folder yet: an empty baseline
    _slot(t, "first", "Stop", NOW)        # makes the folder
    t.w.scan_stops()
    t.clock[0] = NOW + ur.POKE_DELAY_S
    t.w.tick_once()
    assert len(runs) == 1


def test_a_scan_that_breaks_says_so(tmp_path, monkeypatch, capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)

    def broken(path):
        raise MemoryError("x")
    monkeypatch.setattr(ur.os, "listdir", broken)
    t.w.scan_stops()
    t.w.scan_stops()
    assert capsys.readouterr().err.splitlines() == [
        "usage refresh failed (MemoryError)"]


def test_nothing_is_scanned_while_the_setting_is_off(tmp_path, monkeypatch):
    t, runs = _Watch(tmp_path, monkeypatch, enabled=False), []
    _write_config(t.home, NOW - 30)
    t.w.tick_once()
    assert t.w._scan_dir is None
    listed = []
    real = os.listdir
    monkeypatch.setattr(ur.os, "listdir",
                        lambda p: listed.append(p) or real(p))
    t.w.scan_stops()
    assert listed == []
    # Turned on: the next tick points the scan at the folder, and the
    # first look is a fresh baseline.
    t.enabled[0] = True
    t.w.tick_once()
    assert t.w._scan_dir is not None
    t.w.scan_stops()
    assert t.w._stops_seen == {}


# The thread's loop

class _Loop:
    """_loop_once driven on a simulated clock: wall and monotonic move
    together, one POKE_SCAN_S per pass, and every tick is counted."""

    def __init__(self, t):
        self.t, self.ticks, self.mono = t, 0, [0.0]
        self.clock = [0.0]
        t.w._mono = lambda: self.mono[0]
        real = t.w.tick_once

        def counted():
            self.ticks += 1
            real()
        t.w.tick_once = counted

    def run(self, seconds):
        for _ in range(int(seconds / ur.POKE_SCAN_S)):
            self.t.w._loop_once(self.clock)
            self.mono[0] += ur.POKE_SCAN_S
            self.t.clock[0] += ur.POKE_SCAN_S


def test_the_loop_ticks_on_the_timer_and_runs_a_turn(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.w._scan_dir = None                  # as a fresh daemon starts
    loop = _Loop(t)
    loop.run(2)                           # first tick turns the scan on
    assert loop.ticks == 1 and t.w._scan_dir is not None
    _slot(t, "s1", "Stop", t.clock[0])
    loop.run(10)
    assert len(runs) == 1


def test_one_stop_with_the_board_away_makes_a_handful_of_ticks(tmp_path,
                                                               monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch, alive=False)
    loop = _Loop(t)
    loop.run(2)
    _slot(t, "s1", "Stop", t.clock[0])
    before = loop.ticks
    loop.run(300)
    assert runs == []
    # The timer's 5 and a look every POKE_RETRY_S, not one a second.
    assert loop.ticks - before <= 300 / ur.TICK_S + 300 / ur.POKE_RETRY_S + 1


def test_one_stop_with_the_setting_off_makes_only_the_timer_ticks(
        tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    t.enabled[0] = False
    loop = _Loop(t)
    loop.run(2)
    _slot(t, "s1", "Stop", t.clock[0])
    before = loop.ticks
    loop.run(300)
    assert runs == [] and t.w._pending is None
    assert loop.ticks - before <= 300 / ur.TICK_S + 1


def test_an_exception_in_the_loop_does_not_end_it(tmp_path, monkeypatch,
                                                  capsys):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    loop = _Loop(t)
    t.w._poke_ready = lambda now: 1 / 0
    loop.run(3)
    assert "usage refresh failed (ZeroDivisionError)" in (
        capsys.readouterr().err.splitlines())
    del t.w._poke_ready
    _slot(t, "s1", "Stop", t.clock[0])
    loop.run(10)
    assert len(runs) == 1


def test_run_passes_then_sleeps_the_scan_interval(tmp_path, monkeypatch):
    t, runs = _poke_watch(tmp_path, monkeypatch)
    calls = []

    class Stop(Exception):
        pass

    def sleep(s):
        calls.append(("sleep", s))
        if len(calls) >= 6:
            raise Stop
    real = t.w._loop_once
    t.w._loop_once = lambda clock: (calls.append(("pass", None)),
                                    real(clock))
    t.w._sleep = sleep
    with pytest.raises(Stop):
        t.w._run()
    assert calls == [("pass", None), ("sleep", ur.POKE_SCAN_S)] * 3


# BLINK's own run is never a turn

def test_the_refresh_run_switches_hooks_off_and_marks_itself(tmp_path):
    argv = command("/x/claude")
    assert argv[argv.index("--settings") + 1] == '{"disableAllHooks":true}'
    seen = {}

    def runner(argv, **kw):
        seen.update(kw.get("env") or {})
        return subprocess.CompletedProcess(argv, 0, ZERO.encode(), b"")
    run_once("/x/claude", str(tmp_path / "blink"), runner=runner)
    assert seen.get("BLINK_REFRESH") == "1"


@pytest.mark.skipif(WIN, reason="the shim is POSIX sh")
def test_the_hook_shim_writes_nothing_for_the_refresh_run(tmp_path):
    shim = pathlib.Path(__file__).resolve().parents[2] / "tools" / (
        "blink-hook.sh")
    home = tmp_path / "h"
    home.mkdir()
    env = dict(os.environ, HOME=str(home), BLINK_REFRESH="1")
    r = subprocess.run(["sh", str(shim), "Stop"], env=env,
                       input=b'{"session_id":"abc"}', capture_output=True,
                       timeout=20)
    assert r.returncode == 0 and r.stdout == b""
    assert not (home / ".blink" / "state").exists()
    env.pop("BLINK_REFRESH")
    for event in ("Stop", "StopFailure"):
        subprocess.run(["sh", str(shim), event], env=env,
                       input=b'{"session_id":"abc"}', capture_output=True,
                       timeout=20)
        doc = json.loads((home / ".blink" / "state" / "abc.state")
                         .read_text())
        assert doc["event"] == event
