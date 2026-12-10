<div align="center">

<img src="img/brand/logo-wide.png" alt="BLINK" width="420">

**A little desk gauge for your Claude Code and Codex usage.**
Your 5-hour session and 7-day week, as two live dials you can glance at all day.

<p>
  <a href="https://github.com/KfirLevy258/Blink/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/KfirLevy258/Blink?style=flat-square&labelColor=171B22&color=D97757&label=release"></a>
  <img src="https://img.shields.io/badge/board-ESP32%20%C2%B7%20CYD-8A8F98?style=flat-square&labelColor=171B22">
  <img src="https://img.shields.io/badge/RTOS-Zephyr-6FBF8B?style=flat-square&labelColor=171B22">
  <img src="https://img.shields.io/badge/updates-over--the--air-E8A05C?style=flat-square&labelColor=171B22">
</p>

<img src="img/photos/claude-case-gauges.webp" alt="Blink in its Claude case, both dials live" width="420">

</div>

<table>
  <tr>
    <td width="33%"><img src="img/screen-claude.png" alt="The Claude page: six coloured marks in the top-left corner, one per live session, the clock under the BLINK wordmark, and the session and weekly dials."></td>
    <td width="33%"><img src="img/screen-codex.png" alt="The Codex page, with its own session and weekly dials."></td>
    <td width="33%"><img src="img/screen-desktop.png" alt="Claude Desktop alone: the session dial shows a fill rate where a countdown would otherwise be."></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Claude</b></sub>&nbsp;</td>
    <td align="center"><sub><b>Codex</b></sub>&nbsp;</td>
    <td align="center"><sub><b>Desktop alone</b></sub>&nbsp;</td>
  </tr>
</table>

Session and weekly, the countdown to each reset, and the time under the wordmark.
The marks in the top-left corner are the live sessions, one per session, coloured
by what each is doing.

*The three screens above are rendered from the shipping firmware's own drawing code (`tools/panel_render`), not mocked up.*

## What is Blink?

Blink is a small desk display that shows how much of your Claude Code usage you've spent - the same numbers as the `/usage` command, but always in view. It reads your **5-hour session** limit and your **7-day weekly** limit and draws each as a dial, green while you have room, amber as you get close, red when it's nearly gone. Glance over, know where you stand, keep working.

Beside the dials is a small pip telling you whether anything is waiting on you - across every Claude Code and Codex session you have open, one light: amber the moment a session has finished or is asking permission, a green pulse while everything is still working, red when something is stuck or rate-limited. Under them, a countdown to each window's reset.

### Sessions card

Tap the marks in the top-left corner and the board lists every open session, one row each, four to a page: its project folder's name, what it is doing (Needs you, Session failed, Editing, Running a tool, Working, Idle), how long it has been doing it, and for Claude Code how full its context is. Sessions that need you come first. The back button closes it. The context figure is the last one Claude Code's status line showed for that session while the bridge was looking; a session it has not seen yet shows no bar rather than an empty one. Codex rows have no context bar yet. Needs firmware that lists `sessions` in its capabilities; older boards are sent nothing new.

It runs on a cheap (~$12) ESP32 touchscreen. Plug it into your computer, run the setup once, and it sits on your desk and keeps itself up to date.

### Where the numbers come from

Blink keeps no credential and never sends your usage or your sessions anywhere. (If you turn on status-page alerts, it reads the public status pages every 5 minutes; see "Security & privacy".) It reads figures other programs have already worked out, from files they already write: from Codex's session log it takes the rate-limit line, the folder each session runs in and when each turn starts and ends, and on an account with no five-hour limit the token counts, and nothing of the conversation; from Claude Code's status line it keeps the last payload (which also names your working directory and session), readable by you alone, and reads the usage figures, the session id and the session's cost out of it; Claude Code's config (`~/.claude.json`) it parses whole in memory, though it can hold your MCP servers' tokens and, on Linux and Windows, an API key, and looks only at the plan name and rate-limit tier (of which only whether they say Ultra is kept), the seat type, the account and organisation ids and, on a usage-billed seat, the spend Claude Code saved at the last `/usage`; on such a seat a one-way fingerprint of the ids, each session's highest cost estimate and when it was first seen or last rose, each rise counted in the last five hours with its time, the month's total of older ones and the time of the last `/usage` are kept in `~/.blink/spend-count.json`. While the account is marked as having no five-hour window it also reads the output-token counts in Claude Code's transcripts, or, for a Codex account with none, every token count of each turn in Codex's session log, held in memory until five hours after Codex last wrote that turn (board plugged in or not) with only the output tokens added up, and sends the board only a total per quarter-hour. From Claude Desktop it reads its usage cache and the five-hour usage record in its Local Storage; for the Desktop chat light it also reads the names, sizes and times of the files in Desktop's IndexedDB folder, never opening them, and uses only the name and time of each event in Desktop's analytics queue (the Local Storage files it parses to get there stay in the daemon's memory while it runs, ids and drafts included, and nothing from them is written, logged or sent); the light's only file, `~/.blink/desktop_chat.json`, holds a yes or no, whether the light is available, the time and the app's own process id, for `blink status`. See "What the installer changes" for exactly what is read.

### Keeping figures fresh

Claude Code's status line only updates while a Claude Code session is open in a terminal. If you work in Claude Desktop or in claude.ai in a browser, the figures can go stale, and a usage-billed seat sees exact dollars only right after someone types `/usage`. All of that use counts against the same account limits, and Claude Code's `/usage` reports them account-wide. So BLINK can run your own Claude Code's `/usage` about every 10 minutes while you're at the computer, and soon after each Claude Code turn ends, and read the answer Claude Code saves in `~/.claude.json` (`cachedUsageUtilization`, stamped `fetchedAtMs`): the 5-hour and weekly windows with their reset times, and the month's spend.

It is **off unless you say yes**, and it is a fallback: BLINK's other sources come first. It runs in two ways. **On a timer**, about every 10 minutes, when all of these hold: you turned it on; no other source (Claude Code's status line, or Claude Desktop's Code tab, chat or Cowork) has given a figure for your login in the last 15 minutes; someone is at the computer (input in the last 30 minutes, where macOS and Windows report it; Linux has no such source, so there it needs another Claude source, such as the status line or Claude Desktop, to have shown activity in the last 30 minutes, and a desk left on overnight is left alone); the board is answering; the saved `/usage` answer is older than 10 minutes; and BLINK's own last run started more than 10 minutes ago. **After a Claude Code turn**, about 5 seconds after it ends: a turn that finishes (Claude Code's Stop hook, or StopFailure when it dies on an API error such as the rate limit) or a session that ends (SessionEnd, which leaves `<sid>.ended` in `~/.blink/state`; `claude -p` ends its session right after its turn) asks for a run. This needs no one at the computer and no 10-minute-old answer, since a turn that just ended shows Claude Code is in use, so sessions left working on their own still move the dial. It is skipped when another source has reported since that turn ended, or in the 10 seconds before it: a terminal Claude Code redraws its status line when the turn's last message arrives, and that already shows the figure, so only sessions that never draw one (Claude Desktop's Code tab, `claude -p`) cause a run. It still needs the setting on, the board answering and nothing turned off by the cost guard, and however many sessions are running there is at most one run every 2 minutes (one an hour once three runs in a row have failed). If Claude Code answers from its own recent result without saving a new one (it reuses one for a few minutes, see `docs/plans/usage-refresh.md`), that run counts neither as a success nor a failure, and it is tried once more when the saved answer is 5 minutes old. A run made while the computer reported input in the last 30 minutes counts as someone being there, so the board does not doze on a desk used only in a browser; a run with no such input (on Linux, or a desk left alone while its sessions work), or a `/usage` answer saved by anything else, counts as nobody, and the board still dozes overnight.

The command is exactly this, run from an empty folder BLINK owns (`~/.blink/refresh/`) so no project settings or trust prompt is picked up:

```
claude -p /usage --output-format json --no-session-persistence \
       --strict-mcp-config --mcp-config '{"mcpServers":{}}' \
       --settings '{"disableAllHooks":true}'
```

It finds `claude` on `PATH`, then in `~/.local/bin` (`%USERPROFILE%\.local\bin` on Windows), `~/.claude/local`, and on macOS and Linux `/opt/homebrew/bin`, `/usr/local/bin`, `~/.npm-global/bin` and the newest Node under `~/.nvm`. The background service does not get your shell's `PATH`, so while the refresh is on, `blink install`, `blink update` and `blink config usage-refresh on` note where your terminal found `claude`, and the service tries that first. If it finds none, `blink status` says "on, but Claude Code wasn't found". If you set `CLAUDE_CONFIG_DIR` when you installed, the run is given the same folder. It is your own, unmodified Claude Code, signed in as you. BLINK never reads, holds or sends a login token and never calls Anthropic itself. Claude Code does the asking.

**It costs nothing, as measured.** `-p /usage` runs Claude Code's built-in command, not a prompt: on 2026-11-04 (Claude Code 2.1.318) the answer showed zero turns, zero cost and no model use, and left no session in your history. BLINK checks every answer for that. If one ever shows a turn, a cost or model use, the refresh turns itself off at once and `blink status` says "off: Claude Code's /usage used the model". It stays off until you turn it on again.

**It needs Claude Code 2.1.120 or newer.** Older versions answer `-p /usage` with one or two turns instead of none (2.1.100 does not know the command; 2.1.119 shows the figures but counts two turns), still at no cost, and BLINK's check would read that as model use and turn the refresh off. So below 2.1.120 it never runs: install and the board do not offer it, and `blink status` says "on, but this Claude Code has no /usage yet; update Claude Code". After you update Claude Code it starts on its own; nothing needs turning back on. Measured 2026-11-06 on every release we tried from 2.1.100 to 2.1.318, signed out.

**Failures.** A run counts only if the saved answer actually moved, because a Claude Code that is signed out also answers "success" at zero cost without refreshing anything. After 3 failures in a row BLINK waits an hour between tries; after 24 hours of nothing but failures, at least 6 of them, it turns itself off ("off: /usage kept failing; run claude and /login, then turn it on again"). Turning it on again with `blink config usage-refresh on` starts the count afresh. The log names these events and nothing else: no figures and no text from the answer.

**How you are asked.** `blink install` and `blink update` ask once: "BLINK can keep your figures current by running Claude Code's /usage about every 10 minutes while you're at the computer, and soon after each Claude Code turn ends. It sends no messages and uses no quota. Turn on?" The default is Yes on a personal login and No on a work login (a usage-billed seat, or an Enterprise or Team organization), because your employer's rules apply. A non-interactive install asks nothing and leaves it off. If you updated without running the installer, a board with firmware that supports it asks once on its own screen, "Keep figures fresh?", with **Turn on** and **No thanks**. **No thanks** is final. Closed without an answer, it asks again the next day, and it is shown at most 3 times in all. A question the board could not put up within 10 minutes (because it was dozing, say) is dropped and does not count, and neither does one taken down because the board started to doze; BLINK asks again an hour later, while you are at the computer. An answer given after you already chose in the terminal changes nothing. It asks only while someone is at the computer and Claude Code is installed, and never on a work login, which is asked in the terminal only, or on a WSL home, which is not asked at all yet.

**Turning it on or off.** `blink config usage-refresh on` or `off`. `blink status` shows its state, and "not set up (turn on with: blink config usage-refresh on)" until you have answered. It is not available for WSL yet: it would have to start or keep the Linux distribution awake.

**Terms.** Anthropic's Consumer Terms restrict access "through automated or non-human means" except with an API key or where Anthropic explicitly permits it, and a scheduled `claude -p /usage` is automated use. Nothing Anthropic publishes explicitly permits it. That is why it is off by default, why work logins default to No, and why the decision is yours. BLINK does not make it for you, and if you use a work account your employer's rules apply as well.

### What it supports, and how well

| You use | What the panel shows | |
|---|---|---|
| **Claude Code in a terminal** | Everything: both limits, both countdowns, the activity light. An account with no five-hour window (verified Ultra, from 2026-10-30) has no session dial to show, so the left half becomes the burn view: Claude Code's output tokens over the last five hours, a bar per quarter-hour labelled with the hour, and an arrow for whether the last hour ran faster or slower than the one before. `blink status` says when the account has no window. BLINK decides that only on proof. On a desk whose Claude Code config names the Ultra plan (its rate-limit tier as well as its plan name), the first Claude Code reply with no five-hour figure is that proof, and the burn view comes up within a poll of it, unless Claude Code has shown a five-hour figure in the five hours before that reply. Any other account, or one whose config cannot be read, keeps `--%` for its first five and a quarter hours or so of Claude Code use (a break of over an hour, or a restart of the daemon, starts that count again. So does closing the lid or unplugging the board for most of an hour, because replies made while it is closed or unplugged are not seen: about 58 minutes if Claude Code replies every two minutes, 50 if every ten. A shorter gap does not), and any five-hour figure Claude Code shows after that brings the session dial back. The weekly limit is unchanged. Until the first burn line arrives, the dial reads `--%`. The view counts Claude Code only: Desktop and claude.ai chats leave no token counts on disk. | **Full** |
| **Claude Code in the VS Code / JetBrains extension** | The same. The extension runs the same CLI and reads the same `~/.claude/settings.json`, so the status line and hooks work identically | **Full** |
| **Claude Code in Claude Desktop's Code tab** | What Desktop chat gets (below), plus the full activity light: the Code tab runs its own copy of Claude Code, which reads `~/.claude/settings.json`, so the hooks fire. It runs headless, so the status line never does, and the figures come from Desktop's files rather than from Claude Code. Measured on macOS (2026-09-26) and Windows 11 ARM64 (2026-09-30) | **Partial** |
| **Claude Desktop chat, without Claude Code** | Both percentages and the five-hour countdown whenever Desktop holds a reset time (the fill rate covers the gaps). The five-hour figure and its countdown come from Desktop's Local Storage, refreshed within seconds of a turn when Desktop writes that record (it does not on every account); the weekly percentage follows Desktop's own refresh: about every 5 minutes while it is in use, every 15 (occasionally 30) when it sits idle, and at once when its usage panel is opened. The weekly countdown once learned, `--` until then. On macOS and Windows, a **best-effort activity light** while a chat is answering: green, then gone, never amber (see [The Desktop chat light](#the-desktop-chat-light)) | **Partial** |
| **Codex CLI** | Both limits and both countdowns, on its own page | **Full** |
| **claude.ai in a browser** | Nothing | **Not supported** |

**How current the Desktop figure is.** This is the weekly percentage; the five-hour one comes from Local Storage within seconds of a turn when Desktop writes that record, which it does not on every account (below). Claude Desktop only writes this five-hour record on some accounts, when that usage display is enabled for the account; on an account where it never writes it, BLINK has nothing to read there. A Claude Desktop chat turn does not change that: chat runs no hooks (see below), so it never triggers the usage refresh. Only a Claude Code turn does -- in a terminal, an IDE or Desktop's Code tab -- and only with Claude Code installed and the usage refresh turned on (see [Keeping figures fresh](#keeping-figures-fresh)); otherwise the five-hour figure on such an account moves only when the refresh's timer runs. BLINK never asks the server; it reads the sample Desktop last wrote. Measured over 1,672 samples on one Mac (July-August 2026): Desktop writes one every 5 minutes while it is being used, every 15 minutes in the background (occasionally 30), and immediately when its usage panel is opened. The daemon reads the file every minute, so the board is at most a minute behind Desktop, and Desktop is at most 5-15 minutes behind the server. A person watching the board while the app sits idle sees the figure move in 15-minute steps - reported 2026-08-30 as "stuck on 16 %, then 21 %" - which is the app's clock, not a fault.

**Sleep.** The board pings the app every 10 s. Thirty seconds without an answer, on a board that has shown figures this boot and is not mid-update, means the computer is asleep: the screen plays a closing clip, loops a sleeping one, and plays an opening clip when the app answers again. Uninstall sends a `bye` first so a removed app shows "connecting" instead. Clips: `tools/make_sleepanim.py`; design: `docs/sleep-mode-design.md`.

**Why Claude Desktop is only half.** The five-hour window has a real countdown: Claude Desktop's own Local Storage carries a reset time next to its percentage, refreshed within seconds of a turn when Desktop writes that record. It does not on every account, and then there is no five-hour figure here to read. The seven-day window does not: Claude Desktop does not save a seven-day reset time on a chat-only machine (as of August 2026). So BLINK remembers one, the first time any source reports it, and counts it forward a week at a time; that countdown is published only while nothing has contradicted it, and withdrawn the moment something does. Wherever a window has no countdown to show, the panel shows a **rate** instead (`+14%/h`) - measured from readings actually taken, not a guessed reset time. The full activity light needs Claude Code's hooks. Chat never runs them, so a chat gets only the best-effort light described under [The Desktop chat light](#the-desktop-chat-light), read from Desktop's own files; Desktop's Code tab runs the hooks - measured 2026-09-26 on Desktop 2.9939.2, whose bundled Claude Code 2.1.281 starts with `--setting-sources=user,project,local` and fired the installed hooks on a real session, though it is not on `PATH` and so the machine still reads as "no Claude Code". The same measurement found the status line never runs there: Desktop drives Claude Code headless over stream-json, with nothing to draw it on. `blink install` says which of these this machine gets -- it reads the hooks and any learned weekly reset rather than promising them -- instead of only reporting each step as done.

**Why claude.ai is not supported.** A browser extension was built to read usage from response headers and measured against the real site: 178 responses, none carrying a rate-limit header of any kind. There is nothing to read. It was removed rather than shipped as a feature that does nothing. [`docs/next-steps.md`](next-steps.md) §A has the measurement.

### The sources

| Source | Gives | Needs |
|---|---|---|
| Claude Code's status line | both limits, reset times | nothing - set up by `blink install` |
| Claude Code's hooks | per-session busy / waiting / finished / rate-limited | nothing - set up by `blink install` |
| Claude Desktop's usage cache | both limits, and the burn rate derived from its history | nothing - read if the app is installed |
| Claude Desktop's Local Storage | a five-hour reset time, refreshed within seconds of a turn when Desktop writes that record (it does not on every account); for the Desktop chat light, the name and time of each event in its analytics queue (the only parts used) | nothing - read if the app is installed |
| Claude Desktop's IndexedDB folder | for the Desktop chat light, when Desktop writes there: file names, sizes and times only, never opened | nothing - read if the app is installed, on unless `blink config desktop-chat-light off` |
| A remembered weekly boundary | a weekly reset time, once one has been learned from any of the sources above; published only while nothing contradicts it | nothing - learned automatically, never configured |
| Codex CLI's own session log | both limits and reset times, for Codex; on an account with no five-hour limit, every token count of each turn, held in memory until five hours after Codex last wrote that turn, with only the output tokens added up for the burn view | nothing - read if Codex is installed |

**How each source is tested.** Claude Code: CI installs real releases (oldest supported, stable, latest, next) and checks the status-line contract is still there. Codex: CI reads the struct that defines `rate_limits` in Codex's own source at the latest release, and fails the day a field is renamed - Codex will not write a log without an account, so the parser is pinned to a real captured log instead. Claude Desktop: a closed app no runner can launch; the parser is pinned to a real captured cache file, and `blink status` reports on the customer's machine whether today's file still parses.

When two of them disagree, the most recently observed number wins - field by field, so a source that knows your reset time still supplies it even when a fresher one takes over the percentage. [`docs/multi-provider.md`](multi-provider.md) has the details.

**Two providers get a page each**, rather than sharing the dials. The name at the bottom of the screen says whose numbers you are looking at, and tapping it switches - as does a swipe up or down. Each page carries its own freshness, so a Codex reading that has gone quiet never puts "reading is old" over live Claude numbers. Changing page moves the needles from one reading to the other instead of redrawing the screen, because this is an instrument and that is what an instrument does.

## What's in here

| Path | What's there |
|---|---|
| `firmware/` | The device firmware (Zephyr, C) - this is the product |
| `firmware/src/ota.c` | The update engine: signed install + automatic rollback |
| `pc/`, `claude_usage_bridge.py` | The USB bridge and its setup, shipped as one binary - this is how a board gets its numbers |
| `tools/` | Build, flash, and release helpers |
| `docs/img/` | Logo, icons, and the screen renders above |

## Hardware

Blink runs on the **ESP32-2432S028 "Cheap Yellow Display" (CYD)** - a popular all-in-one board with a 2.8" 320×240 touchscreen, for around $12. The common variants all work.

**Get the board:** [search AliExpress for "ESP32-2432S028"](https://www.aliexpress.com/w/wholesale-esp32%2D2432s028.html)

### Enclosure

A 3D-printable case gives the bare board a home on your desk. The files are on **[MakerWorld](https://makerworld.com/en/models/3294736-blink-claude-code-codex-usage-monitor)**.

## Connecting it

Blink reads your usage from Claude Code itself and sends it to the board over the **USB cable**, which is the default. Plug the board into your computer and run the setup below; the same connection handles updates. The cable can be swapped for **WiFi**, an opt-in second link you set up from the settings page (see "WiFi"); the board then keeps working on a phone charger.

The device never signs in to anything and never holds a credential for Claude or Codex - the numbers come from the Claude Code already running on your machine. Unless you set up WiFi, it never joins a network at all; if you do, it joins only the one you give it, and talks only to your computer, encrypted.

**Which port, and what if you have two boards.** It does not scan. The daemon
writes down the board it connected to, so every later start opens that port
directly.

On a machine that has never seen a board — a new install — there is nothing to
remember, so it identifies one by asking. It shortlists ports by USB-serial
chip id, then asks each politely: a short message the board answers and
nothing else does. If none answers quickly it goes round once more listening
for longer, because a board plugged in seconds ago may still be booting and
will send an unprompted ping shortly. Only then does it stop. That matters because the CH340 in these boards is also in a great deal
of hardware that is not one. A device that stays silent is left alone
**permanently**: the daemon then waits for something to be plugged or
unplugged rather than reopening ports on a timer, so a stranger's Arduino is
opened once and never poked again.

Only a board it has identified before may be reset. That is the recovery a
genuinely wedged unit needs, and it is precisely the thing an unknown device
must never be given.

### Windows: the driver the shortlist depends on

All of the above enumerates **serial ports**. On Windows the CH340 does not
become one until a driver is installed, and Windows has never shipped that
driver — so a customer's board sat in front of them showing the setup wizard
while `blink status` said `Board not plugged in`, which was the one thing that
was definitely untrue (2026-09-06). Windows knew about the device the whole
time; it was just not reachable through anything that lists COM ports.

`blink install` now stages WCH's driver into Windows' driver store with
`pnputil /add-driver /install`, which is the one step that raises a Windows
permission prompt — and it raises it only when there is genuinely something to
install, so a re-run on a healthy machine is silent. A board plugged in
afterwards binds to the staged driver with no prompt at all. `blink driver`
does the same thing on demand, for anyone whose install predates this or who
declined the prompt.

Separately, and for free: `pc/win_driver.py` asks Windows' configuration
manager directly, so `blink status` and `bridge.log` distinguish an empty desk
from a board Windows cannot use, and name which it is. That half needs no
administrator and no bundled driver, so it works even in a build carrying
neither.

What it asks for is worth recording, because the obvious question is the wrong
one. An undriven board does **not** carry a problem code. Measured on the
Windows 10 release desk with the driver package deleted and the machine
rebooted so the board enumerated fresh: the device reported problem 0, and
`pnputil /enum-devices /problem` reported "No devices were found on the
system", while there was no COM port and no way to reach the board at all.
Windows does not treat a device with no function driver as broken — it is
simply a device that does nothing. The first version of this module keyed on
`CM_PROB_FAILED_INSTALL`, reasoning from the yellow triangle a customer had
described, and reported that desk as healthy.

So the signal is that no driver is **bound**: the devnode has no Service.
Problem codes still count — a device really can be disabled, or fail its
install, which is the shape the customer's machine was in — but they are the
rarer half.

The driver itself lives at `vendor/ch341ser/`, and its README records where it
came from and how to replace it. It is bundled into the Windows build only —
the other two platforms would be carrying a Windows `.sys` around for nothing —
and a Windows build that cannot find it **fails** rather than quietly producing
a download that cannot set up a board. That guard exists because the only
symptom downstream is a single line of `blink install` output.

Detection does not depend on any of it. A build carrying no driver still names
the problem and points at the vendor's download, which is what `blink status`
does on a machine where the install was declined.

**One daemon drives one board.** With several attached, the first that answers
wins and the others are ignored — the protocol, the board-side preference and
the update path are all written around a single unit. Name a specific one with
`blink run --port /dev/cu.usbserial-XXXX`. A second daemon on the same machine
waits rather than fighting for the port, and says so.

### Setting it up

**One file. Download it, run it, done.** No Python, no package manager,
nothing to keep installed.

```bash
# macOS (Apple silicon)
curl -fsSL https://github.com/KfirLevy258/Blink/releases/latest/download/blink-macos-arm64.tar.gz | tar xz && ./blink/blink
# macOS (Intel):  .../blink-macos-x86_64.tar.gz
# Linux:          .../blink-linux-x86_64.tar.gz
#                 (needs glibc 2.39 or newer: Ubuntu 24.04, Debian 13, Fedora 40)

```

That is the whole setup. It finds the board by itself and starts again every
time you log in - plug the cable in and the panel comes up.

**Then delete the file.** It copies itself to `~/.blink/bin` on the way
through, so nothing has to stay in your Downloads folder.

```bash
~/.blink/bin/blink status      # is the panel getting data?
~/.blink/bin/blink uninstall   # put everything back
```

*Downloading with `curl` rather than a browser is deliberate: macOS marks
browser downloads as quarantined and refuses to run them until the app is
notarised. `curl` does not, so this works today.*

**Needs Claude Code 2.1.100 or newer.** Blink reads the usage figures from
the status line, and older versions do not put them there - 2.1.0 has no
usage figures in that payload at all, so the panel would stay blank. Update
Claude Code first if yours is older.

### What the installer changes

Over USB, Blink reads the usage figures Claude Code has already worked out,
rather than asking Anthropic for them itself. Claude Code hands those figures
to whatever command is set as its **status line**, so that is the one setting
Blink has to change.

| | |
|---|---|
| Changes | two keys in `~/.claude/settings.json`: `statusLine.command`, and one entry under `hooks` for each of ten Claude Code lifecycle events (`SessionStart`, `PreToolUse`, `Stop`, ... - the activity light is derived from them). Your own hooks are left in place |
| Creates | `~/.blink/` (readable by you alone) - a copy of the program, the status line script, the hook script, and a `state/` directory holding one small file per open session (event name, time, the session and agent ids Claude Code generates, the project folder's name without the path above it, and on `PreToolUse` whether the tool edits files, written as `edit` or `other` and never as the tool's name - nothing else; never the tool's arguments) |
| Creates | a login item, so the bridge starts with your session (a LaunchAgent on macOS, a user systemd unit on Linux, a Scheduled Task on Windows) |
| Creates | `usage-refresh.json` in `~/.blink/` (when the last refresh ran, how many runs in a row failed and since when, the reason if BLINK turned it off, when you last turned it back on, whether the service could not find Claude Code, the path of the `claude` your terminal found, and for the board's question how many times it was answered, when it was last sent and whether you said no) and an empty `refresh/` folder there for the run to start in. Both are created only once the refresh is turned on or asked about; `blink uninstall` removes them. The on/off answer itself is the `usage-refresh` key in `config.json`. See "Keeping figures fresh" |
| Leaves alone | every other key in `settings.json`, and the file's own formatting and permissions. Nothing is installed system-wide |
| Keeps | the last status line payload Claude Code sent, in `~/.blink/statusline.json`. Alongside the two usage figures it carries the session id, working directory, transcript path and the session's cost. Three things are read from it: the usage figures (`rate_limits`), the session id and the session's running cost (`cost.total_cost_usd`). The last two only tell whether Claude Code's replies keep coming back without a five-hour window; the app holds them in memory for up to 64 sessions and never logs them, and saves them only on a usage-billed seat (see the `spend-count.json` row). Nothing in the file leaves the machine |
| Keeps | whether the account has a five-hour window, in `~/.blink/session-window.json`: that verdict, the kind of evidence it rests on and when that evidence was taken - nothing else. Written when the verdict changes, so a restarted app and `blink status` agree with the running one. Removed by `blink uninstall`, so a reinstall decides afresh from its own evidence |
| Changes | `~/.blink/config.json`: every install records in it which Claude Code folder it set up (`claude_home`: the folder, and whether `CLAUDE_CONFIG_DIR` named it; for WSL, see "Claude Code inside WSL" below), so the background service, which does not see your shell, reads the same one. The rest of it is written only if you ask, by `blink config` (it holds `status-page`, `usage-refresh` and `desktop-chat-light`; `desktop-chat-light` is written only by `blink config desktop-chat-light on` or `off`, and is absent, meaning on, until then; `usage-refresh` is also written by your answer on the board, and set to off by BLINK itself when the refresh turns itself off; `usage-refresh` is absent until you answer the question, and a reinstall that finds an answer keeps it and does not ask again). Removed by `blink uninstall`, so a reinstall starts with status-page alerts off and asks the usage-refresh question afresh; one that does not parse is left, since it may be the only record of where Blink was set up, and uninstall says so |
| Keeps | the board's theme, for a board that can show one (firmware 1.4.0 and later). `~/.blink/theme.json` holds the theme you set here or picked on the board. `theme_seen.json`, written by the app alone, holds the last theme it knew the board had, so a theme picked on the board while the app was off is kept rather than overwritten. `theme_sent.json` records the last theme the board confirmed storing, and `theme_preview.json` holds a builder preview or a cancel briefly, until the app next sends it to the board. All four are removed by `blink uninstall`, so a reinstall does not send an old theme back to the board |
| Keeps | a remembered weekly boundary, in `~/.blink/weekly-anchor.json`: one weekly reset time and when it was seen - two timestamps, nothing else. It is learned from the first source that reports one: the Claude Code status line or, on a machine with none remembered yet, once per start from a Cowork session record Claude Desktop wrote, of which only that reset time is taken. `blink uninstall` leaves it |
| Keeps | the board last connected, in `~/.blink/board.json`: the serial port it answered on, the id it reports (made from its chip's own hardware id), its firmware version and what it can show. It lets the next start open that port without scanning, and lets `blink status` and `blink theme` say what the board can do. `blink uninstall` leaves it |
| Keeps | the app's own log, `~/.blink/bridge.log`, with the four before it as `bridge.log.1` to `bridge.log.4` (4 MB each). A line per event, stamped with the local date and time: which port it connected on, the kind of each message to and from the board but never what it carried, the board's console cut to a fixed list of lines, a source failing or working again, updates, and errors. No credential, no message text, nothing read from a transcript. `blink uninstall` leaves it |
| Reads | Claude Desktop's usage cache, the five-hour usage record in its Local Storage, and the tail of Codex's session log, when present; from each only the usage figures are used, and from Codex's log also the folder each session runs in (its `session_meta` `cwd`, for the project name) and the `task_started`, `task_complete` and `turn_aborted` events (for the activity light). No credential, no token. (Reading the Local Storage record means parsing whole Local Storage files, which stay in the daemon's memory while it runs; see the Desktop chat light row below) |
| Reads | only when no weekly reset time is remembered yet, at most once per start: Claude Desktop's Cowork session records, first from its audit files and, if they have none, from its IndexedDB store. That store also holds your conversations; the app walks it by record key and field name to the one weekly reset time a Cowork record carries, takes that single timestamp and nothing else, and never logs, prints or saves anything else from it |
| Reads | for the Desktop chat light, unless `blink config desktop-chat-light off`: the names, sizes and modification times of the files in Claude Desktop's claude.ai IndexedDB folder and its blob folder, which are never opened; and the analytics queue in its Local Storage (`antalytics_queue_v1`), of which only each event's name and time are used. Reading the queue means parsing Desktop's Local Storage files, and the parser keeps whole parsed files in the daemon's memory while it runs (at most 16 files and 4 MB), the queue's account and conversation ids and composer drafts included, as it already did for the five-hour usage record. Nothing from either folder or the queue is logged, printed, saved or sent, and nothing leaves the machine. See "The Desktop chat light" |
| Keeps | the Desktop chat light's last verdict, in `~/.blink/desktop_chat.json`, for `blink status`: whether the light is available, unavailable or off, whether a chat is answering (yes or no), when the app wrote that and the app's own process id - nothing else, nothing from Desktop's folders. Written by the running app when the verdict changes and every 30 s, and removed by it when it starts; `blink status` ignores one older than two minutes, and one whose writer is no longer running (on Windows that check is (not yet measured on a desk)). Removed by `blink uninstall` |
| Reads | only when the file has changed (its size, time and identity are checked every two seconds; a change is read at most once every five seconds): Claude Code's config, `~/.claude.json` (or `$CLAUDE_CONFIG_DIR/.claude.json`; a non-empty legacy `.config.json` in `~/.claude` or `$CLAUDE_CONFIG_DIR` comes first, as it does for Claude Code). The whole file is read and parsed in memory to reach fields of `oauthAccount`: the rate-limit tier, `organizationRateLimitTier`, the plan name, `planDisplayName`, the seat type, `seatTier` and `billingType`, and the account and organisation ids; of the first two the app keeps only whether they say Ultra, in memory. On a usage-billed seat it also reads the spend Claude Code saved at the last `/usage` (`cachedUsageUtilization`): the month's spend and limit, and when it was saved. The file also holds your email address, your name, your project folders and your MCP servers' settings, which can include their tokens, and on Linux and Windows it can hold an API key; none of it, nor anything else from the file, is kept, logged or printed. A file over 8 MB, or anything but a regular file, is not opened, and neither it nor a file that parses but is not a JSON object is read again until it changes. A file that does not parse (most often one Claude Code is still writing) changes nothing: the last reading is kept and the file is tried again five seconds later |
| Keeps | only on a usage-billed Claude seat, in `~/.blink/spend-count.json`, readable by you alone: a one-way fingerprint of the account and organisation ids, the highest cost Claude Code's status line estimated for each session and when it was first seen or last rose (a session id, an amount and a time, no conversation), each rise in cost counted in the last five hours with its time (for the board's quarter-hour view), the month's total of the older ones, and the time of the last `/usage` it counts from. Older rises are added into that one total rather than kept one by one; what grows is the list of sessions, one short entry each until the month turns, so the file gains about 2 KB a day at thirty Claude Code sessions a day (about 66 KB by the end of such a month). It is written at most once a minute while costs rise, and at once when a new session appears. It is an estimate between `/usage` runs, and the file is replaced when the month turns or the login changes. Removed by `blink uninstall`, with any temp file a write left beside it, so a reinstall starts its count afresh from the spend Claude Code saved at the last `/usage` |
| Reads | only while the account is marked as having no five-hour window (see the row above and "Claude Code in a terminal"), and only for a board that can show the burn view: Claude Code's transcripts, under `~/.claude/projects` (or `$CLAUDE_CONFIG_DIR/projects`). Only lines containing `"output_tokens"` are decoded, and of each only `type`, `timestamp`, `message.id`, `requestId`, `message.model` and `message.usage.output_tokens` are looked at. It holds in memory, and nowhere else, each transcript's path, size, read position and a hash of the last 256 bytes it read (to notice a file rewritten in place), and for each reply still inside the last five hours its message and request ids and output-token count. What goes to the board is twenty quarter-hour totals. Nothing from a transcript - no line, no value, no path - is logged, printed or saved. The transcripts are read only while the account is marked as having no five-hour window; on the Ultra plan a mark can come from a single reply, and the next five-hour figure Claude Code shows lifts it and stops the reading |
| Reads | only on a Codex account whose session log reports a weekly limit and no five-hour one (such as Codex Pro), and only for a board that can show the burn view: Codex's session logs, under `~/.codex/sessions` (or `$CODEX_HOME/sessions`). Only lines containing `"token_count"` are decoded, and of each only `type`, `timestamp`, `payload.type` and the token figures of `payload.info.total_token_usage` and `payload.info.last_token_usage` (`input_tokens`, `cached_input_tokens`, `cache_write_input_tokens`, `output_tokens`, `reasoning_output_tokens`, `total_tokens`) are looked at; the `output_tokens` of `last_token_usage` is what is added up, and the rest only recognises a turn written twice. It holds in memory, and nowhere else, each log's path, size, read position and a hash of the last 256 bytes it read, and for each turn still inside the last five hours those figures and its quarter-hour. What goes to the board is twenty quarter-hour totals. Nothing from a session log - no line, no value, no path - is logged, printed or saved, and on an account with a five-hour limit this reading never happens |

**Claude Code inside WSL.** A plain install never looks into WSL on a desk
that has not been set up for it. `blink
install --wsl` lists the distributions (from the Windows registry; nothing is
started), and `blink install --wsl <name>` sets one up. It is the whole
install, as above (the program, the Codex hook and the background service),
with Claude Code's settings written inside the distribution instead of on
Windows. That starts the distribution if it is not running and runs your
login shell there once, to find `claude` and `CLAUDE_CONFIG_DIR`; of that
shell's environment only `CLAUDE_CONFIG_DIR` is kept, as the folder it names
and whether it was set (the "Keeps" row below). Then:

| | |
|---|---|
| Changes, inside the distribution | the same two keys as above, in Claude Code's `settings.json` there (`~/.claude/settings.json`, or `$CLAUDE_CONFIG_DIR/settings.json`), written as your Linux user, following a symlink to the real file, and refused if the file changed while Blink was writing it |
| Creates, inside the distribution | `~/.blink/blink-statusline.sh` and `~/.blink/blink-hook.sh`, the same scripts as above, and `~/.blink/out`, which names the Windows folder below in the form Linux sees it; `~/.blink/statusline-chain` too, if you had a status line of your own |
| Creates, on Windows | `%USERPROFILE%\.blink\wsl-<guid>` (`<guid>` is the distribution's registry id, which survives a rename): where those scripts write the status line payload and the per-session `state/` files, and Blink's record of what it installed. The app reads only this folder every 2 seconds |
| Keeps | in `~/.blink/config.json`, the distribution's id and name, your Linux user name and home folder, and Claude Code's config folder there, so the background service, which never sees your shell, reads the same one |
| Reads | Claude Code's config and transcripts inside the distribution, as listed above for a native install: only while the distribution is running and the Windows folder changed in the last ten minutes, and never on the thread that talks to the board. Whether the status line is still in place is checked then too, and, while the distribution is running anyway, every five minutes when it is not in use: `settings.json`, Blink's two scripts and `~/.blink/out` are read there and put back if they have changed or gone. That check never starts a stopped distribution, and never reads or writes a distribution other than the one set up: one installed again under the same name is a different distribution to Blink. With a WSL distribution set up, Claude Code on Windows itself is not read |

Once a distribution is set up, running the installer again (a new download,
a repair) sets the same distribution up again rather than moving back to
Claude Code on Windows; if that distribution has been removed, it says so and
sets up Claude Code on Windows instead. If Claude Code's folder or your
Linux user inside it has changed since, Blink is taken out of the old folder
first. Setting up a second distribution, or one after Claude Code on Windows,
takes Blink out of the one set up before; if that one cannot be reached, the
install stops and leaves Blink where it was.

`blink status` names the distribution and says whether it is running, asking
`wsl -l --running` only: it never opens a file inside one that is not
running, since that would start it. `blink uninstall` takes the settings and
scripts out of the distribution the same way and removes the Windows folder;
a distribution that has since been removed is said so and skipped.

**It does this without asking**, so that plugging the board in is the whole
setup. It prints all of the above before it changes anything, and every part
of it is reversible:

```bash
~/.blink/bin/blink uninstall
```

**If you already have your own status line, it keeps working.** Blink records
your existing command, and runs it after capturing the usage figures - your bar
renders exactly as before. Uninstalling puts your command back unchanged, and
will not touch a status line Blink did not install.

## Programming a unit

If you are building a unit to ship, this is the whole job:

```bash
tools/burn-claude.sh          # or tools/burn-codex.sh
```

It finds the board, refuses a fused chip (this path writes plaintext, which a
fused ROM cannot read), builds signed with MCUboot, flashes **both** images,
boot-verifies, stamps the edition, then reboots and confirms the stamp
survived. It stops the local daemon for the duration and puts it back
afterwards, including on Ctrl-C.

The edition is **write-once**. Stamp every unit, not just Codex ones — `0`
means both "Claude" and "never stamped", so an unstamped Claude board can be
turned into a Codex one by anyone with a cable. A re-burn of the same edition
passes and says so; a burn of the *other* edition fails and tells you what the
unit already is. A unit programmed before the latch existed arrives **latched
as Claude** the first time it boots this firmware - every unit built before
it was a Claude unit, and the alternative was delivering all of them
re-stampable by their owners. A bench board meant to become Codex needs its
config partition erased first (`esptool.py erase_region 0x3b0000 0x30000`).

Pass `--port` to name a board when more than one is attached, and `--no-build`
to reuse the last build.

**What it flashes is not the release artifact.** `zephyr.signed.bin` is signed
but not *confirmed*: its MCUboot trailer says "boot this once". That is right
for OTA, where the image lands in slot 1 and the firmware confirms it after it
proves itself, and wrong for a direct flash - a board on the bench has no
daemon and no network, never becomes healthy, and reverts at 90 seconds. On a
blank unit that is invisible, because there is nothing to revert to; on a
re-burn it silently undoes the flash minutes after the script printed PASS.

So `tools/sign_confirmed.py` re-signs the same image with `--pad --confirm` and
that is what goes to the board. It reads the signing parameters out of the
build's own `build.ninja` rather than repeating them, and it checks the trailer
it produced - an image that comes back with `image_ok` unset fails the burn
before esptool is called. Measured on hardware 2026-09-07: a confirmed image's
uptime runs straight through the 90-second deadline, where the unconfirmed one
rebooted.

### A screen that comes up mirrored

Not every CYD batch carries the same display module. On most, the firmware
corrects the panel's orientation and colour order and scales the backlight
down to suit it. A few batches carry a module
that needs neither: given the standard setting, it renders mirrored, with red
and blue swapped, and dim. The panel is a setting saved on the board, so the
same firmware serves both:

```bash
blink config panel alternate   # for a board that comes up mirrored and dim
blink config panel standard    # the default
```

A board that needs `alternate` looks mirrored, colour-swapped and too dark on
`standard`.

The command hands the setting to the running BLINK app (the background
service, or `blink run` in another terminal), which sends it to the board over
the USB cable. Neither the board nor the app is restarted. So the app has to
be running, and the board has to be on the cable: a board reached only over
WiFi refuses the setting, and the command says to plug it in. The board saves
the setting and applies it straight away, with no reboot, and keeps it across
restarts, updates and a factory reset. If the board saved it but could not
switch the screen over, the command says so: unplug the board and plug it back
in to show it. There is no menu for it on the board itself: on a mirrored
screen a tap lands on the wrong side, so it could not be reached on exactly
the boards that need it.

Firmware older than this release ignores the setting. Update the board first;
on older firmware the command reports that the board did not confirm, and the
screen stays as it was.

### Company units

A unit sold to a company shows the company's logo after the boot animation:

```bash
tools/burn.sh --edition claude --logo acme.png     # a still, held for 3 s
tools/burn.sh --edition claude --logo acme.bin     # a clip built by tools/encode_logo.py
```

`--logo` takes a picture (scaled to fit the screen), a short video, a folder of
320x240 frames, or a `.bin` already built with `tools/encode_logo.py` (which
also previews one as a GIF: `--info acme.bin --preview acme.gif`). The logo is
written to its own flash partition in the same call as the firmware, and the
boot check insists the board saw it. It is a clip in the boot animation's own
format, so a still costs a few KB and a 3-second animation a couple of hundred;
the partition holds 512 KB.

There is no flag to set: the partition **is** the flag. A unit that never had
one written boots as an individual unit, and a burn *without* `--logo` erases
the partition, so a re-burned board is an individual unit again. Nothing over
USB can change it - like the edition, it takes esptool with the board in
bootloader mode - but unlike the edition it is not write-once, because a logo
is a fact about the customer, not the enclosure. OTA never touches it: the
firmware slots and the settings partition are exactly where they were.
Edition and logo are independent - a company unit is still a Claude or a
Codex one.

### Your own logo, from the settings page

Any board can show a logo, set without opening the case: the settings page's
**Look > Logo** tab takes a picture or an animation and sends it to the board
over the cable or WiFi, with a preview of how it will sit (Fill, Large or
With margin) on a background colour you pick, or **Auto** to take it from the
picture's corner. **Replace** and **Clear** work on the file you picked:
**Clear** drops that choice and never talks to the board. A logo already on
the board is taken off with **Remove**, which asks first.

| Format | Limits |
|---|---|
| PNG, JPG, SVG | A still, shown for 3, 5 or 10 s (3 s by default); the file up to 20 MB, since the page redraws it to 320x240 before sending |
| GIF (animated) | The file up to 2 MB, up to 180 frames, 15 s long and 2048 px on a side |

Whatever the format, the encoded logo has to fit the board's 512 KB logo
partition; the page says so when it does not, and the board keeps the logo it
had.

### Tested without a board

`tests/ci/check_factory.sh` runs both scripts, unmodified, on every push: it
puts stub `esptool.py` / `espefuse.py` / `espsecure.py` on the PATH that
record their calls, and a fake `serial` module that plays a board - it
replays a boot transcript on every reset and answers the edition message.
Eleven scenarios cover what matters on a production line: the images and
addresses of an individual burn and a company burn, that the logo partition
is erased when no logo was asked for, that a fused chip is refused, that a
board which cannot see the logo it was given (or shows one it should not
have), a wrong edition, a stale build, or a flash that dies mid-way each end
in `FAILED` rather than a boxed unit. Run it locally with
`sh tests/ci/check_factory.sh` (needs numpy and pillow).

## Build &amp; flash by hand

You only need this to put firmware on a board yourself (after that, it updates over the air). It uses the [Zephyr](https://zephyrproject.org/) toolchain.

There is one shipped build: USB only. It has no radio, no sign-in and nowhere to keep a token.

```bash
. tools/lib_zephyr.sh && blink_zephyr_activate   # finds the workspace itself

cd firmware
west build --sysbuild -d build-sb -b esp32_devkitc/esp32/procpu . \
  -- -DSB_CONFIG_BOOTLOADER_MCUBOOT=y -DUSE_CCACHE=0 \
  -DSB_CONFIG_BOOT_SIGNATURE_KEY_FILE="\"$HOME/.blink/ota_signing_key_p256.pem\""

# Which flash path you need depends on the board -- stock CYDs are unfused,
# and the two kinds cannot boot each other's images:
espefuse.py --port <port> summary | grep FLASH_CRYPT_CNT   # odd bits set = encrypted

# Unfused board -- two commands, because west flash writes only the app at
# 0x20000 and leaves MCUboot at 0x1000 untouched:
west flash -d build-sb --esp-device <port> --esp-baud-rate 115200
esptool.py --port <port> --baud 115200 write_flash 0x1000 build-sb/mcuboot/zephyr/zephyr.bin

# Fused board (flash-encryption eFuses burned) -- the script re-checks the
# chip itself and refuses one it would leave dark:
../tools/flash_encrypted.sh
```

Full details - the signing key, the encrypted-flash setup, and the release flow - are in **[firmware/README.md](../firmware/README.md)**.

## Updates

Blink is two halves that ship as one release: the firmware on the board, and the app on your computer. They always carry the same version number.

Blink checks for a new release as soon as it starts up, and if it finds one it asks you - **Update now** or **Later** - right on the gauge screen. One tap installs both halves. If the release also carries a newer app, the screen says so, and that half goes first: the new app is what knows how to drive the new firmware.

The board never downloads anything, so the app does the work. It downloads the release and checks it against the hash the release publishes. What happens next depends on the link the board is on.

- **Cable.** The app writes the image over USB straight into the running slot, then reads it back off the chip to confirm what landed there. The screen goes dark for about four minutes while that happens; it tells you first, and comes back on the new version. Because this route writes the running slot directly it has no automatic rollback, which is a fair trade when the machine that can reflash it is the one already plugged in.
- **Encrypted WiFi.** The app sends the image over the link and the board writes it to the spare slot, checks the hash itself and asks the bootloader to test-boot it. The new version must confirm it is healthy within 90 seconds; if it does not, MCUboot reverts to the version that was running. There is no read-back over WiFi. The four-minute figure above was measured for the cable route only. See `docs/research/2026-11-wifi-ota-proof.md` for what has been proved on a board and what is still owed.

You get a confirmation on screen once the new version is up.

**Updating the app on your own.** You can also run it yourself:

```sh
~/.blink/bin/blink update     # fetch and install a newer app
~/.blink/bin/blink status     # which versions are you on?
```

The **About** screen shows both versions, and the **Update** screen says **App is old** when the half on your computer is the one that is behind.

Automatic app updates are off unless a release turns them on. To keep them off whatever a release says, `touch ~/.blink/no-auto-update`.

**Both halves are signed, by two separate keys.** Firmware images are signed with a key only you hold, and the bootloader rejects anything else - so nobody can push firmware to your device, not by forking this repo, not by uploading a release, even though the repo is public. The release manifest that drives app updates is signed with a second key, and the app refuses to read a manifest that does not verify. Two keys rather than one because they protect different things, and one compromise should not be two.

## Decisions

The things that were open before the first release, and how each was settled.

| | Decision |
|---|---|
| **Name** | **BLINK.** The panel, the app (`blink`), its directory (`~/.blink`), the login service and this repository all say it. Earlier names (Clauge, "Claude usage") are gone. |
| **Editions** | Two - Claude and Codex - from **one firmware image**, chosen by a write-once stamp at the factory (`tools/burn-claude.sh` / `tools/burn-codex.sh`). Never user-changeable; a unit from before the stamp existed arrives latched as Claude. |
| **Company units** | The same image plays a company logo (a still or a short clip) after the boot animation when the factory wrote one to the `logo` partition (`tools/burn.sh --logo`). No logo partition, no logo: individuals are the default, and a re-burn without `--logo` erases it. |
| **Windows on Arm** | Supported, with WCH's Arm64 driver (`vendor/ch341ser-arm64`). The package bundled for x64 lacks the Arm64 file its own `.INF` names, so on a Windows 11 ARM64 VM (2026-09-30) `pnputil` failed with exit 2 and a release told Arm customers no driver exists. WCH's current package carries one, and `blink install` stages it on Arm. Measured 2026-10-19 on a Windows 11 ARM64 VM with the board passed through: the driver installed Microsoft-signed, the board came up as `USB-SERIAL CH340 (COM3)`, and the daemon and board completed the handshake and exchanged usage. Not yet measured: the undriven case (`docs/windows-check.md`, A2) on Arm. |
| **One board per computer** | The app drives one BLINK. A second one attached is ignored; `--port` picks one deterministically. |
| **What is supported** | Claude Code in a terminal or IDE extension: everything (on an account with no five-hour window, such as Ultra, the session dial gives way to a five-hour burn view of Claude Code's output). Codex CLI: everything, on its own page (on an account with no five-hour limit, such as Codex Pro, the session dial gives way to the same burn view, of Codex's output). Claude Desktop alone: a five-hour countdown whenever Desktop is holding a reset time - it keeps one only while a window is running and clears it in between, so the countdown comes and goes and the fill rate covers the gaps - a weekly countdown once one has been learned, the full activity light only in Desktop's Code tab, and for chat a best-effort light that shows a reply being written and nothing else (see "The Desktop chat light"). claude.ai in a browser: nothing. |
| **The spend page's limits** | On a usage-billed seat the figure is exact just after `/usage` in a terminal and an estimate in between, built from Claude Code's own list-price cost estimate, which may differ from the bill. Spend in Claude Desktop (chat and its Code tab), Cowork, claude.ai, `claude -p`, the Agent SDK and other computers never reaches the status line, and appears only at the next `/usage`. The status line is one file shared by every session and read every 2 seconds, so a session's last rise can be missed. Just after a `/login` to another account the page can be blank until Claude Code next draws its status line (a render made in the few seconds before Blink notices the switch is taken for the old account's), or show the old account's figures once: the status line does not say which account drew it. |
| **Automatic app updates** | **Off** for the first release. The signed manifest carries the switch (`daemon.auto`), so it can be turned on for a later release - and off again within minutes - without touching any installed machine. |
| **What the app keeps on disk** | Exactly what the table under "What the installer changes" says, readable by the user alone, sent nowhere. |
| **Not yet** | macOS notarisation (the binary is unsigned; Gatekeeper asks once). Apple silicon runs the full suite and the real installer in CI, and is the desk BLINK is developed and released on (the fleet's `local-mac`). (Windows has been watched too: a real Windows 10 PC with a Hebrew user name, 2026-08-29 - which found four things that CI's ASCII English runners could not, fixed in 1.0.3 and 1.0.4.) Claude Desktop's cache location has been seen on macOS and on Windows 11 ARM64 (`%APPDATA%\Claude\`, written there despite the MSIX package, 2026-09-30). A later Store build, 3.6556.2.0 on Windows 11 (measured by Mor Gal, 2026-10-29), moves it to `%LOCALAPPDATA%\Claude-Data\<name>` and leaves a `.user-data-left.<name>` marker in `%APPDATA%\Claude\`; BLINK follows the marker, and `blink status` names the folder. A third layout, measured on a friend's Windows PC running Blink 1.4.1 on 2026-11-04, has no `%APPDATA%\Claude` at all, a `%LOCALAPPDATA%\Claude-Data` holding only a `README.txt`, and no marker (the same build then migrated to the marker layout the first time Desktop was opened): the Store package's own virtualised Roaming, `%LOCALAPPDATA%\Packages\Claude_<id>\LocalCache\Roaming\Claude`, is the data folder (older Store builds kept it there too). BLINK reads such a package folder when it holds the usage cache, Local Storage or IndexedDB, and `blink status` says `data found in the Store package folder`. A marker's target folder, a package folder and `%APPDATA%\Claude` compete on one rule, judged from files the app writes and never from a directory's modified time. A folder holding the usage cache beats every folder without one, and among those the newest cache wins; among folders without a cache, the newest file in Local Storage or IndexedDB wins (the signed-out desk). On a tie the marker's target wins, then the package, then Roaming. Another folder that holds a cache and lost is named in `blink status` as `other copy not read: <path>`. A folder with newer app files but no cache yet is named as `newer app files, no usage cache yet: <path>`, so a reading that stops moving has a stated reason, and a folder that exists but could not be read is named as `could not be read: <path>`. A fresh install of the same Store build (4.16336.0.0, a VM, 2026-11-05) wrote the marker into the package's `LocalCache\Roaming\Claude`, the only file there, and filled `%LOCALAPPDATA%\Claude-Data\<name>` with Local Storage, IndexedDB and `config.json`; the 1111-byte `README.txt` sits in `Claude-Data` itself. When nothing is found, `blink status` lists every place it looked. On Linux (`~/.config/Claude/`) it is the Electron convention, unconfirmed because there is no Linux Desktop to run. |

## Security &amp; privacy

- **Only you can update your device.** Firmware must be signed with your private key (kept off this repo, at `~/.blink/…`); the bootloader rejects anything else. App updates must be signed with a second key of yours, or the app will not install them. The public repo only lets people read and download the firmware, which holds no secrets.
- **The device holds no credential.** It never signs in and never talks to Anthropic. The figures come from the Claude Code on your own machine, which has already worked them out, and reach the board over the cable. There is no token on the device to leak, and nothing to revoke if you sell or lend it.
- **The usage refresh is opt-in and runs your own Claude Code.** Off until you answer yes. It runs `claude -p /usage` with your login, which BLINK never sees: no token is read, held or sent, and BLINK does not call Anthropic itself. It was measured at zero model turns and zero cost, and turns itself off if that changes. Anthropic's terms restrict automated use of consumer accounts, so the decision is yours; see "Keeping figures fresh".
- **Status-page alerts are off unless you turn them on.** `blink config status-page on` lets the app on your computer read the public status pages (status.claude.com, and status.openai.com when the board shows a Codex page) every 5 minutes, so the panel can say when the service, not your machine, is having trouble. Board firmware 1.3.4 and earlier does not show it; update the board to see it. These are plain public requests: no account, token or usage goes with them. Off, the app makes no such request at all.
- **The Desktop chat light reads two things of Claude Desktop's, and uses almost nothing.** It reads Desktop's analytics queue in its Local Storage (`antalytics_queue_v1`), and the chat light's own code uses and holds only each event's name and time, for one poll. That is not all that sits in memory, though. To reach the queue it parses Desktop's Local Storage files, and the parser (`pc/leveldb.py`) caches whole parsed files in the daemon's memory while the daemon runs, up to 16 files and 4 MB at a time, the least recently used dropped first; those files include the queue's account and conversation ids and your composer drafts (messages typed and not yet sent). Nothing from them is written to disk, logged, printed or sent, and nothing leaves the computer. That cache is older than the chat light: the five-hour usage record is read through the same parser. Desktop's claude.ai IndexedDB folder, which holds your conversations, is read only by the names, sizes and modification times of its files; no file in it is ever opened. What the light learns and observes stays in memory; the one thing it writes is `~/.blink/desktop_chat.json`, with a yes or no for "a chat is answering", whether the light is available, unavailable or off, the time it was written and the app's own process id, which `blink status` reads. Nothing is sent. The rule for the light is that the queue may only hold it on and never turns it on by itself. The light turns on only from activity in the IndexedDB folders. While there has been such activity recently, a "message sent" in the queue with no finish after it keeps the light on through a reply that writes nothing for a while, for up to 10 minutes. A finish in the queue never switches off the hold the IndexedDB started. The queue is kept to that because on macOS it reaches disk 20-60 s late and can miss turns that come quickly one after another, so a stale "sent" whose finish was lost would otherwise light a desk where nobody is chatting. It is on by default because it reads local files only and nothing leaves the computer, unlike the usage refresh and status-page alerts, which are off until you turn them on; `blink config desktop-chat-light off` stops both reads.
- **The setup touches few files, and says which first.** Claude Code's `settings.json` (in `~/.claude`, or the folder `CLAUDE_CONFIG_DIR` names): its `statusLine.command`, and a hook entry per lifecycle event; Codex's `hooks.json` when Codex is installed; and `~/.blink/config.json`, which records the Claude Code folder it set up. See "What the installer changes" above for exactly what is written and what is kept. All of it is reversible with one command.
- Earlier versions of this repository also held an on-device Wi-Fi and sign-in path, which no release ever included. It used Claude Code's OAuth client id to sign the board in to Anthropic, and it was deleted on 2026-10-27. If its strings ever reappear in an image, the release script refuses to publish it.

## The status dot

A small dot in the top-right corner is one light for the whole desk: what
your sessions need from you, across Claude Code and Codex together, worst one
wins.

| Dot | Meaning |
|---|---|
| 🟢 green, pulsing | Everything is working; nothing needs you |
| 🟠 amber | **Your turn** - a session has finished its answer (Claude or Codex), even if others are still working |
| 🟠 amber, pulsing | A session is asking permission right now |
| 🔴 red | A turn died on an API error - a rate limit shows here |
| 🟢 green, steady | Connected, live data, no session has anything to say |
| ⚪ grey | Not connected |

Stale numbers also show amber, with "Reading is old" on the page: the last
good reading is kept on screen because Claude Code has not refreshed it
recently, or the window it describes has since reset.

"Your turn" is deliberately ranked above "working": a finished answer is
waiting on you, and the sessions still running are not, so one finished
session shows through any number of busy ones. A terminal you opened and have
not typed into claims nothing, and neither does one that has ended. Codex has
no hook interface, so its state comes from its own session log: a turn that
started, finished or was interrupted. Codex permission prompts are not in that
log, so a prompt shows as "working" until you answer it.

### The Desktop chat light

Claude Desktop's chat runs no hooks, so it cannot tell the board what it is
doing the way Claude Code does. On macOS and Windows, BLINK lights the dot
anyway while a Desktop chat is answering, as a **best effort**, from two
things Desktop already writes:

- **Its claude.ai IndexedDB folder and blob folder.** Desktop writes there
  while a reply streams in. BLINK reads only the names, sizes and modification
  times of the files and never opens one. The rule that decides "busy" uses
  the timing and the file names, never how much was written.
- **Its analytics queue**, a key in its Local Storage
  (`antalytics_queue_v1`). Of each event the chat light uses and holds only
  the name and the time, for one poll. To get at the queue it parses
  Desktop's Local Storage files, and the parser caches whole parsed files in
  the daemon's memory while the daemon runs (up to 16 files and 4 MB at a
  time, the least recently used dropped first). Those files hold the queue's
  account and conversation ids and your composer drafts (messages typed and
  not yet sent). Nothing from them is written to disk, logged, printed or
  sent, and nothing leaves the computer. That cache is older than the chat
  light: the five-hour usage record is read through the same parser.

What the light learns and observes in those folders (names, sizes, times,
queue events, which sub-folders churn) is kept in memory and never written,
logged or sent. The one thing it writes is a small file in the Blink folder,
`~/.blink/desktop_chat.json`, holding four values: whether the light can
work here ("available", "unavailable" or "off"), whether a chat is answering
(yes or no), the time the app wrote them and the running app's own process
id (its own, not anything from Desktop's folders). `blink status` reads it;
nothing is sent anywhere.

The light turns on only from activity in the IndexedDB folders. The queue
may only hold it on and never turns it on by itself. While there has been
recent IndexedDB activity and the light is on, a "message sent" in the queue
with no finish after it keeps the light on, for up to 10 minutes, through a
reply that leaves the IndexedDB quiet for a while. A finish in the queue
never switches off the hold the IndexedDB started. The
reason is that on macOS the queue reaches disk 20-60 s late and can miss
turns that come quickly one after another, so a stale "sent" whose finish was
lost would otherwise light a desk where nobody is chatting. It also means
that if the IndexedDB's hold (20 s on Windows, 50 s on macOS) runs out before
the queue's "sent" reaches disk, the light goes off and the late "sent" does
not bring it back.

Desktop also keeps an idle cache in one of the blob sub-folders, churning
when nobody is chatting. On macOS, until BLINK has learned which sub-folder
that is, no IndexedDB write is taken as a reply, so **the chat light does not
come on at all**: the queue cannot light it alone, so on macOS the light
depends on the IndexedDB itself, its log growing with no new blob in the
learned sub-folder beside that growth, or a new blob in a sub-folder that is
not the idle cache. A new blob in a sub-folder while the light is off and no
send is pending is only a candidate. It counts as an idle occasion once about
90 s have passed with no "sent" or finish for that time showing up in the
queue and no IndexedDB activity counted after the candidate was seen (a
light lit by the candidate's own write does not drop it); the queue can be up to 60 s late, so this is
what keeps a reply's own write from being counted as churn. Three such
occasions at least 60 s apart mark the sub-folder as the idle cache. So on
macOS learning takes at least several minutes of Desktop sitting idle after
the daemon starts, and it is held in memory only, so it starts again when the
daemon restarts. A reply whose "sent" the queue never records can still be
miscounted as an idle occasion. The learning rule has not been replayed
against recorded data (not yet measured on a desk). When the set of
sub-folders changes (after a Desktop update, say) it forgets and learns
again, including when the change happened while the folders could not be
read or the light was turned off.

On the board a busy chat counts as one running session, so a Claude Code
session and a chat answering show as two. It is only ever **running, then
gone**: never amber and never "your turn", because the signal that a reply
has ended trails the real end by too much to be worth a prompt.

What it costs:

- It can light while a message is being typed, before it is sent.
- It trails the end of a reply by about 20 s on Windows and about 50 s on
  macOS.
- Two chats replying at once count as one.
- On macOS every poll (about every 2 s) lists the blob folder by name, three
  folder levels deep, opening nothing. On 2026-11-25, on a Mac running macOS
  27.2, a single listing of a Desktop blob folder holding 89 entries took
  about 1.4 ms (mean of 500 runs). What that listing costs a running daemon
  over a day, and on a large, long-used store, is unknown (not yet measured
  on a desk). Windows does not list it.
- On macOS, learning is slow on purpose: a background write is counted as
  idle only after about 90 s, and it is dropped if a "sent" shows up in the
  queue within that window, so the light stays dark for at least several
  minutes after the daemon starts.

It is **on by default**: it reads local files only and nothing leaves the
computer, which is why it differs from status-page alerts and the usage
refresh, which are off until you turn them on. `blink config desktop-chat-light
off` turns it off (and `on` back on). `blink status` says which state it is in,
"Desktop chat light: available (best effort)", "not available on this Desktop
version" or "turned off". When it is available, it also says "Desktop chat:
busy" or "Desktop chat: idle", as the running app last reported it. One look
cannot tell a quiet chat from a busy one, and `blink status` is a separate
program, so the running app writes its verdict to `~/.blink/desktop_chat.json`
when it changes and every 30 s otherwise, and status reads that. A reading more
than two minutes old does not count, so when the app is not running (or has
stopped reporting) status shows no busy or idle line at all rather than guess.
A reading counts only while the app that wrote it is the one running. When the
app starts, it removes the reading the previous run left, so for its first
couple of seconds status shows no busy or idle line, never the old run's.
Status also checks that the process that wrote the reading is still alive
and ignores the reading if not. On Windows it checks a different way from
macOS and Linux, because the check used there would end the process it asked
about on Windows; the Windows check only looks, and when it cannot tell,
status ignores the reading rather than quote an app that may have stopped.
On Windows itself that check is (not yet measured on a desk).
If the folder is missing or
cannot be read (on macOS that includes any folder inside the blob folder that
is refused), or Desktop changes its layout, the light stays off, `blink
status` says it is not available, and the daemon keeps running. It does not
exist on Linux, where there is no Claude Desktop.

Measured in throwaway probes on 2026-10-01 and 2026-10-02, on macOS with
Desktop 2.19675.0 and on Windows 11 ARM64 with Desktop 2.16120.0.0, with one
account. Still open:

- Two chats at once on macOS (not yet measured on a desk).
- Desktop with analytics turned off in its privacy settings (not yet measured on a desk). The queue may then never fill, in which case nothing bridges a quiet stretch in a reply.
- Going offline, reconnecting, and a Desktop restart in the middle of a reply (not yet measured on a desk).
- A second Desktop version on each OS (not yet measured on a desk).

## WiFi

The board can talk to your computer over WiFi instead of the cable. It is
the same display and the same daemon; only the link changes. The cable still
wins: plug it in and the board uses it within seconds.

Set it up from the settings page: **Settings > Open on PC** on the board, or
`blink settings` in a terminal. Open the **Connect** tab and press **Move to
WiFi** (it reads **Change network** once a network is saved), pick the network
from the list the board finds and type its password. The cable is needed once,
to give the board the network name and password and to pair it with this
computer (pairing makes a key that only this computer and this board hold).
After that the board finds the computer on its own, the link is encrypted, and
firmware updates go over it too (see "Updates"). The page also holds the
display and board settings, and the logo.

**Forget WiFi** makes the board delete the network and the key. It is on the
page's Connect tab, and on the board itself: **Settings > Connection**, then
**Forget WiFi**, then **Forget** to confirm.

**Plugging the cable into a WiFi board.** The cable wins and the board uses
it within seconds. Known fault: on the owner's desk the board restarted about
4 s after the daemon opened the port, four times in five. It comes back on its
own and nothing is lost; the measurements are in
[docs/open-bugs/usb-plug-restarts-a-wifi-board.md](open-bugs/usb-plug-restarts-a-wifi-board.md).

Limits:

- 2.4 GHz networks only (ESP32). A router with one combined name usually
  offers 2.4 GHz as well.
- WPA2 and WPA2/WPA3 mixed networks. Not WPA3-only, not enterprise/802.1X,
  not open networks, not captive portals.
- Networks that isolate clients from each other (many guest and office
  networks) cannot work: the computer cannot reach the board.
- Changing networks needs the cable once.
- The board shows HOST LOST when the computer sleeps or leaves the network,
  as it does today when the cable is pulled.
- Someone holding the board can read the WiFi password and the pairing key
  from its flash (on every board), and with the key can read any session they
  recorded earlier: there is no forward secrecy. Forget WiFi before giving a
  board away; pairing again from the computer makes a new key.
- WSL2 in NAT mode cannot receive the discovery answer (broadcast does not
  cross the NAT); it relies on the remembered address.
- A board with flash encryption (a fused unit) that is already on a desk
  cannot get the WiFi feature by itself: its firmware has no radio and the
  app refuses to write an encrypted chip over USB. It needs the factory
  tool once.

## Settings on the board

Settings is the screen beside the dials: swipe across from them to reach it,
and back to return. It is six tiles, three by two, each with an icon:

| Tile | What it does |
|---|---|
| **Brightness** | Tap a level. It is kept across a power cycle. **Quiet hours**, the row under the levels, is a switch, **Off** or **On**, with a **From** and an **Until** time set in half-hour steps (22:00 to 07:00 to begin with). Between them the screen dims to 20%, and your chosen brightness returns at Until. The board has no clock of its own: it needs the time from your computer, and until the app has sent it quiet hours do nothing and the page says so |
| **Open on PC** | Opens the settings page on your computer, where the theme, the logo and WiFi are set (below) |
| **Focus** | One window big instead of two side by side: **Off**, **Session** or **Weekly**. The other window stays on screen as a single dim line under the big dial. Off remembers which window was big |
| **Update** | The software update: **Up to date**, **Available** when there is something to install, or **App is old** when the half on your computer is behind (see "Updates") |
| **Connection** | How the board is reaching your computer now, **USB**, **WiFi** or **None**; tap it for the network, address and signal, and to forget the WiFi (see "WiFi") |
| **About** | The board's name (**Blink-** and the last four characters of its id), the firmware version, the app version on your computer, and how long the board has been on |

<table>
  <tr>
    <td width="50%"><img src="img/screen-settings.png" alt="The board's Settings screen: six tiles, Brightness, Open on PC, Focus, Update, Connection and About."></td>
    <td width="50%"><img src="img/screen-about.png" alt="The About screen: board name, firmware version, app version on the computer and time up."></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Settings</b></sub>&nbsp;</td>
    <td align="center"><sub><b>About</b></sub>&nbsp;</td>
  </tr>
</table>

Focus needs board firmware 1.4.0 or later; Open on PC, Connection and About
come with the WiFi firmware (a 1.4.0 board still shows a Theme tile). A board on
1.3.4 or earlier shows its old settings screen; update it to see these.

### Themes

Twelve themes are built in: **Dark** (the default), **Neon**, **Bold**,
**Mono**, **Ocean**, **Synthwave**, **Forest**, **Retro LCD**,
**Colour-blind** (blue, orange and yellow, getting brighter as a dial
fills, so the levels part for someone who sees no hue at all), and three
light ones for a bright room - **Light**, **Light soft** and **Light ink**.
Each sets every colour on the panel, the width of the dials' arcs, round or
flat arc ends, and whether a dot rides the tip of each arc. Those are the
names on the board's tiles, and the theme builder and `blink theme show`
use them too. On the command line a few are spelt differently
(`cvd-safe`, `retro-lcd`, `light-soft`, `light-ink`); `blink theme set`
takes that spelling in any capitals, with `-` or `_`, and also the tile's
own name in quotes (`"Colour-blind"`) or the theme's number.
`blink theme list` shows all three:

```bash
~/.blink/bin/blink theme list       # number, name to type, name on the board
~/.blink/bin/blink theme set 8      # the same as: blink theme set cvd-safe
```

**Custom**, a thirteenth tile, is a theme you make on your computer. The
tile appears on the board only once a custom theme has been saved, from the
builder or with `blink theme set`; until then the picker shows the twelve
built-ins. A custom theme has:

- seven colours - background, text, the two gauges, and the low, middle and
  high levels a dial turns as it fills;
- arcs thin, normal or thick, with round or flat ends;
- the dot at the tip of each arc, on or off;
- arcs coloured by how full they are, or one colour per gauge. Per gauge, a
  dial still turns to your high colour from 90 %.

Text has to stand out from the background by at least 3.05:1: about 3:1 is
the point below which the small labels stop being readable at arm's length,
and the last 0.05 keeps a theme this side accepts clear of the board's own
rounding. A theme under that is refused with the measured ratio, before it
reaches the board, because a panel nobody can read is one you would have to
find Settings on through that same text.

A theme lives on the board and on your computer at once. One picked on the
board is taken up by the computer; one set on the computer goes to the
board within a few seconds. A theme picked on the board while the app was
off or asleep is kept when it comes back. If both sides changed while they
were apart, the board's choice wins - it is the one in front of you - and
`blink theme show` says so, naming the theme that was set here. A board
other than the last one the computer talked to is sent the computer's
theme.

### The settings page

<img src="img/settings-page.png" alt="The settings page: the board drawn in the middle, linked to this computer by USB cable, with WiFi not set up, and Look, Connect and Board tabs under it.">

The page has three tabs: **Look** (themes, the theme builder and the logo),
**Connect** (WiFi) and **Board** (board id, brightness, firmware, the screen shown, WiFi details and the computer-side settings). Focus and the main screen are under **Look > Customise > Screen**.

<img src="img/settings-page-look.png" alt="The Look tab: twelve built-in themes on the left, the board preview in the middle, colour pickers and arc settings on the right.">

### Making a theme on your computer

On the board, **Settings > Open on PC** opens the settings page in your
computer's browser; its **Look** tab holds the built-in themes (**Look > Themes**) and the theme builder (**Look > Customise**). While the page
is open the tile reads **Editing on your computer**, dimmed, and does nothing
when pressed, so one page stays in one tab; it reads **Open on PC** again,
ready to press, a moment after the page closes (about 2 s after its tab
does). It also comes back while the board has lost its connection to the
computer, and is held again when the connection returns with the page still
open. On a computer with no browser to open (a server, or an SSH session),
the board says **On your computer, run: blink settings** instead, for 8
seconds. Running that yourself does the same thing:

```bash
~/.blink/bin/blink settings
```

`blink theme` still opens the theme builder alone, from a terminal, for
people who only want colours. It is a smaller page: the board's own tile
never opens it, and it has no WiFi, logo or brightness controls.

The builder is a page served by the app to your own browser and nobody else:
it listens on 127.0.0.1 only, on a link that works once, and fetches nothing
from the internet. It opens on the theme your board has now, and until it
has read that (usually at once) it says **Loading your current theme.** and
its controls, all but **Cancel**, stay off, so nothing can be saved over a
theme it has not seen. Every change shows on the board as you make it, as a
preview. **Save** keeps it. **Cancel**, closing the tab, or ten minutes
without a change puts the board back on the theme it had. When it cannot
be so, it says that instead of "Preview sent": a board still on firmware
1.3.4 shows no preview (the page and `blink theme` say so, and a saved
theme is sent once the board is updated), and a preview that nothing has
picked up after a few seconds, because the app is not running or the board
is not plugged in, is named as not on the board. Once it has
closed, **Open on PC** opens a new one. On Windows, and on some Linux
desktops, the builder's tab may open behind your other windows, with only
the browser's taskbar button flashing. If a second tab does open on the same
builder - from a board whose firmware predates the held button - only the
newest tab is live, and it opens on the changes you have made so far.
Within about a minute the older tab stops: it tries to close itself if it
has nothing you have not saved, and otherwise keeps your colours on screen.

When a builder tab ends, a popup appears over the page, which is dimmed and
stops working behind it. Its heading says what happened and the line under it
says what follows:

| Ending | Heading | Under it |
|---|---|---|
| You pressed Save to board | **Saved.** | Your board keeps *name*. |
| You pressed Cancel | **Cancelled.** | Your board is back on its saved theme. |
| The builder stopped (ten minutes idle, or the app quit) | **The builder stopped.** | Run blink settings on your computer to start it again (blink theme, if you started it that way). |
| A newer tab took over | **Continued in a newer tab.** | This tab has handed over to the newer one. |

After **Save to board** or **Cancel** the popup counts down (**This tab closes
in 5 s.**) and then closes the tab. A **Close tab** button closes it at once.
Press a key, click or touch anywhere, the popup and the dimmed page behind it
included, and the count stops and the line reads **You can close this tab.**
(moving the mouse and scrolling do not count; clicking **Close tab** does not
stop the count, it closes the tab). After Save the countdown runs only if you
have changed nothing since; after Cancel it runs whatever the tab held,
because Cancel throws the changes away. A browser that will not let a page
close a tab (one you pasted the link into after other pages) gets the same
**You can close this tab.** when the count ends or **Close tab** is pressed.
A stopped builder and a tab a newer one took over show that line and
**Close tab** at once, with no countdown.

If the tab holds changes you have not saved (a stopped builder, a tab a newer
one took over, or changes made after you saved), there is no countdown and no
**Close tab**. The popup says **Your changes here are not saved. Copy the
share code to keep them.** (after a save: **Changes you made after saving are
not on the board. Copy the share code to keep them.**) and offers **Copy share
code**, so you can paste them into the newer tab or keep them. The status line
at the top keeps a short version of the ending under the popup. A preview the
board never hears the end of - the computer went to sleep mid-edit - drops by
itself after 15 minutes.

A custom theme has a **share code**, a line starting `BT1.`, that carries the
whole theme. Copy it from the builder to send to somebody; paste one in to
load theirs. A built-in theme shares by its name.

The same, from a terminal:

```bash
blink theme list                    # every theme, and which one is set
blink theme show                    # the theme set now, and how to set it elsewhere
blink theme set ocean               # a built-in, by name
blink theme set BT1.eyJjIjpb...     # a shared custom theme
blink theme set bg=000000 text=ffffff width=thick ends=flat dot=off arcs=per-gauge
blink theme reset                   # back to Dark
```

`set` with colours edits your custom theme, starting from the one you have
(or from Dark's colours, the first time), so one setting changes one thing.
The settings are `bg`, `text`, `gauge1`, `gauge2`, `low`, `mid`, `high`,
`width` (thin, normal, thick), `ends` (round, flat), `dot` (on, off) and
`arcs` (by-level, per-gauge). `blink theme show` prints the command, and
for a custom theme the share code, that sets the same theme on another desk.

### Status-page alerts, per provider

With `blink config status-page on`, each provider's page on the board says
when that provider's own service is having trouble: the Claude page reads
status.claude.com, and the Codex page, when the board shows one, reads
status.openai.com. An incident appears on the page it belongs to, so a Codex
outage never sits over live Claude numbers. Only confirmed incidents are
shown - one has to be reported on two checks in a row, at least five
minutes apart -
and a check that fails changes nothing: the last good answer stands for up to half an hour, then the panel goes back to showing nothing, and a page that cannot be read never shows an incident. It is off until you
turn it on; see "Security & privacy" for what it asks and of whom.

## Third-party notices

The panel's text is drawn in **Montserrat**, Copyright 2011 The Montserrat
Project Authors (https://github.com/JulietaUla/Montserrat), used under the
SIL Open Font License 1.1: the sizes LVGL builds in, and Focus mode's large
figure, a subset in `firmware/src/font_focus_40.c`. The licence is in
`firmware/src/fonts/OFL.txt`. The arrows and the check mark on the panel
are from **Font Awesome Free**, by Fonticons, Inc.
(https://fontawesome.com), which LVGL merges into those same built-in fonts;
the font is also under the SIL Open Font License 1.1. That font data is
under the OFL, not under the PolyForm licence that covers the rest of this
repository.

## Support

`~/.blink/bin/blink status` first: it names the service state, every source it
reads and the age of each reading. Then a replug of the board. If neither
helps, run `~/.blink/bin/blink support` and email the zip it writes to
**support@blink-buddy.com**. It holds the main rows of `blink status`, the
app's and board's versions (the board's as the app last recorded it), the
system and service state, and the newest 256 KB of `bridge.log` and
`bridge.log.1`. It goes on the Desktop (the OneDrive Desktop on Windows when
Explorer uses it, the folder `user-dirs.dirs` names on Linux), named for the
day. When there is no Desktop folder, or it refuses the file (macOS does
when Terminal was not given access to the Desktop), the zip goes in
`~/.blink`, and the command says so and prints the full location. A second
run that day writes `-2` beside the first rather than over it. It reads
only: it does not stop or restart the service and does not open the board's
port.

What goes in is cut by an allowlist (`pc/support.py`). A log line is kept
only if it starts with one of the app's own tags, and it keeps its time, its
tag and the one fixed phrase it opens with, from that tag's short list, so
`[bridge] -> usage` reads as it was written and `[bridge] connected on` is
followed by `<x>`. Everything after the phrase (a folder, a network name, an
id, a number) is that one `<x>`, whatever it says. The board's own console
lines are kept whole when they are exactly one of the fixed messages the app
already logs (`[ota] update REVERTED`, `rst:0xf (BROWNOUT_RESET)`). A status
row keeps its label and an opening phrase from one more fixed list the same
way; other rows, the Wire row and every indented continuation line are left
out. What is left over: a line whose first words were filled in and spell a
whole listed phrase would show that phrase. No number is kept from the log
or the status rows. The versions (app, firmware, Claude Code, Python) are in
`system.txt`, each asked for by the command itself. Lines that are not the
app's own (a whole message logged before 2026-10-30, a traceback) are left
out and counted. This is a filter, not a proof that nothing private is left,
so open the zip and read it before sending. If `blink support` itself fails,
email what it printed. Don't send `blink status` or `bridge.log` by hand,
because neither is filtered.

If the Board lines say "A USB serial device here isn't answering as a BLINK",
the app found a USB-serial chip and nothing on it answered, neither within 1.5
seconds nor within 11, which is long enough to hear a board that is still
booting. Silence is all it measured. A BLINK with no firmware reads this way,
and so does one whose firmware is not starting, and so does any other device
built on the same chip, an Arduino clone for instance, which is none of our
business and can be left alone. If it is your BLINK, unplug it and plug it back
in. If it stays this way, email **support@blink-buddy.com** with the output of
`blink status`; there is nothing to flash yourself. Until the running app has
listened that long, or when it is not running, the line keeps saying "none
identified yet".

Every line in that log carries the local date and time it was written. The
file is capped at 4 MB and the four previous ones are kept beside it as
`bridge.log.1` through `bridge.log.4`, so it uses at most 20 MB and holds
something over a month on a busy machine - one customer's reached 2 MB in a
week, growing without any limit at all, before this existed. If the problem
you are reporting is older than the log, send `bridge.log.1` too.

The daemon does not write a line for every message it sends. The board's
10-second keepalive is counted rather than printed, and a usage reading that
repeats what the previous one said is held back; both are reported as a count
every ten minutes. So a quiet stretch in the log means a quiet desk, not a
daemon that stopped.

A message to or from the board is logged by its type alone - `-> usage`,
`<- hello` - never by what it carries: no usage figures, project names,
theme colours or the board's id. `blink status --wire` shows the next usage
message in full on your own screen when you want to see it. The one thing
the board reports that the log does repeat is which firmware it runs, in
the update check (`ota: board has 1.4.0, release has 1.4.0`), and that is
rebuilt from the numbers the app read rather than copied as sent. The
board's own console lines are copied in the same spirit: a known message as
its fixed words (`[ota] image confirmed`, `[ota] downloading`), a known tag
on anything else as the tag alone (`[mem]`), and a line from anything other
than BLINK's own firmware code - the bootloader, the operating system, the
graphics library - as `(board line)`. Nothing the board printed after those
words is kept.
