"""The theme builder page's behaviour, run as a browser runs it.

The review of fp/builder-look found three behaviour bugs in its field
messages, each in a real browser, beside tests that checked the markup's
structure: a hex box's typing error outlived the value it was about, the
share box said "your board shows it now" over a code the board refused, and
every render rewrote the live regions, so a screen reader heard the same
warning over and over. These run the page's own script in node against
tests/support/builder_dom.js, and each was checked to fail on the code the
review read.
"""
import re
from pathlib import Path

import pytest

from pc import theme_server
from tests.support import builder_page

SAVED_DARK = {"/api/state": {"status": 200,
                             "body": {"saved": {"id": 0}, "draft": None}}}
# A faint theme: text 3.4:1 on its ground, readable enough to send and
# faint enough to earn a note under Text and Background.
FAINT = {"/api/state": {"status": 200, "body": {"saved": {
    "id": 12, "c": ["202020", "7a7a7a", "4387df", "0da243",
                    "0da243", "ba8107", "ff1900"],
    "w": 12, "ends": "round", "dot": 1, "by": "level"}, "draft": None}}}


def _code(c, text="111111", bg="121212"):
    import base64
    import json
    body = {"c": [bg, text] + c, "w": 12, "ends": "round", "dot": 1,
            "by": "level"}
    raw = json.dumps(body, separators=(",", ":")).encode()
    return "BT1." + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def test_a_hex_boxs_error_goes_when_a_preset_replaces_its_value():
    """S1: type #12345G, click away, pick Ocean. The box showed Ocean's
    colour under "Use six hex digits", still aria-invalid."""
    r = builder_page.run("""
    await advance(10);
    type('t-low', '#12345G');
    const before = [$('m-low').textContent, $('t-low').getAttribute('aria-invalid')];
    preset('Ocean');
    await advance(10);
    return { before, after: [$('m-low').textContent, $('t-low').getAttribute('aria-invalid'), $('t-low').value] };
    """, SAVED_DARK)
    assert r["before"] == ["Use six hex digits, 0 to 9 and A to F.", "true"]
    msg, invalid, value = r["after"]
    assert msg == "" and invalid == "false"
    assert re.fullmatch(r"#[0-9A-F]{6}", value)


def test_a_hex_boxs_error_goes_when_a_share_code_replaces_its_value():
    r = builder_page.run(f"""
    await advance(10);
    type('t-mid', '#ZZZZZZ');
    $('paste').focus(); $('paste').value = '{_code(["4387df", "0da243", "0da243", "ba8107", "ff1900"], text="e6e8eb", bg="0e1116")}';
    $('load').click();
    await advance(10);
    return [$('m-mid').textContent, $('t-mid').getAttribute('aria-invalid')];
    """, SAVED_DARK)
    assert r == ["", "false"]


def test_loaded_never_says_the_board_shows_a_code_it_refused():
    """S2: a valid code with unreadable text said "Loaded. The preview and
    your board show it now." while the bar said the board kept the last
    preview."""
    r = builder_page.run(f"""
    await advance(10);
    $('paste').focus(); $('paste').value = '{_code(["4387df", "0da243", "0da243", "ba8107", "ff1900"])}';
    $('load').click();
    await advance(300);
    return {{ field: $('m-paste').textContent, bar: $('status-text').textContent,
             previews: requests.filter(q => q.path === '/api/preview').length }};
    """, SAVED_DARK)
    assert r["previews"] == 0
    assert "unreadable" in r["field"] and "board keeps the last preview" in r["field"]
    assert "show it now" not in r["field"]


def test_loaded_goes_once_the_owner_moves_on():
    r = builder_page.run(f"""
    await advance(10);
    $('paste').focus(); $('paste').value = '{_code(["4387df", "0da243", "0da243", "ba8107", "ff1900"], text="e6e8eb", bg="0e1116")}';
    $('load').click();
    await advance(300);
    const loaded = $('m-paste').textContent;
    preset('Ocean');
    const afterPreset = $('m-paste').textContent;
    $('load').click();          // nothing pasted now: an error, then
    pick('c-high', '#ff0000');  // a colour picked by hand clears it too
    return [loaded, afterPreset, $('m-paste').textContent];
    """, SAVED_DARK)
    assert r == ["Loaded.", "", ""]


def test_a_live_region_is_written_only_when_its_words_change():
    """S5: ten ticks of the Session slider on a faint theme were twenty
    rewrites of the two live notes, each one announced again."""
    r = builder_page.run("""
    await advance(300);
    const at = liveWrites();
    const note = $('m-text').textContent;
    for (let i = 0; i < 10; i++) { $('p1').value = String(40 + i); $('p1').fire('input'); }
    const after = liveWrites();
    const grew = Object.keys(after).filter(k => after[k] !== at[k]);
    return { note, grew, bgLive: $('m-bg').getAttribute('aria-live') };
    """, FAINT)
    assert r["note"].startswith("Faint: text is")
    assert r["grew"] == []
    assert r["bgLive"] is None        # it repeats m-text word for word


# ------------------------------------------------------------- the CSS

def _rules(css):
    """(selector list, declarations) for each plain rule, @media bodies
    included, comments dropped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []
    for sel, body in re.findall(r"([^{}@]+)\{([^{}]*)\}", css):
        decls = dict(
            (k.strip(), v.strip()) for k, v in
            (d.split(":", 1) for d in body.split(";") if ":" in d))
        out.append(([s.strip() for s in sel.split(",")], decls))
    return out


def _px(v):
    m = re.fullmatch(r"(\d+)px", v or "")
    return int(m.group(1)) if m else None


def test_every_control_rule_is_at_least_44_px_tall():
    """S6: the segment buttons were 42 px, and the old check only found the
    string "min-height: 44px" somewhere in the file. This reads the rule
    each kind of control actually gets."""
    page = theme_server.page()
    css = page[page.index("<style>"):page.index("</style>")]
    rules = _rules(css)
    for control in (".btn", ".seg button", ".chips button", ".tabs button",
                    ".crow .pick", ".crow .hex", ".paste input", ".try input",
                    ".link", ".th"):
        heights = [max(_px(d.get("min-height")) or 0, _px(d.get("height")) or 0)
                   for sels, d in rules if control in sels]
        assert heights and max(heights) >= 44, (control, heights)


# ------------------------------------------------- how a tab that ended reads
#
# A tab that stopped being the live builder says so in a popup over an inert
# page, with the status bar's short sentence kept under it as the record.
# The popup went once, for a status line (the owner met a fixed "no longer
# active" heading four times and read it as a failure, at least twice after
# a save that had worked, 2026-10-31), and came back the same day with the
# countdown inside it and a heading of each ending's own ("lets do this in
# the popup"). Each test here reads the popup itself, so a page without it
# fails every one. The countdown has its own file: test_theme_close.py.

ENDED = """
    const hid = (id) => $(id).getAttribute('hidden') !== null;
    const d = $('notice-dialog');
    return {
      shown: !hid('notice'),
      title: $('notice-title').textContent, why: $('notice-why').textContent,
      end: $('notice-end').textContent, endShown: !hid('notice-end'),
      closeShown: !hid('notice-close'),
      role: d.getAttribute('role'), modal: d.getAttribute('aria-modal'),
      labelled: d.getAttribute('aria-labelledby'),
      focused: document.activeElement === d,
      inert: ['.top', '.studio'].map(s => document.querySelector(s).getAttribute('inert') !== null),
      offer: !hid('notice-copy') && !hid('notice-keep-text'),
      keep: $('notice-keep-text').textContent,
      described: d.getAttribute('aria-describedby'),
      status: $('status-text').textContent,
      off: $('cancel').disabled,
      live: document.querySelectorAll('header button, main button, main input')
              .filter(e => !e.disabled).map(e => e.id || e.tagName),
      closed: window.closed,
    };
"""

_OCEAN = "preset('Ocean'); await advance(300);"
_NEWER = """answer('/api/ping', () => ({ status: 200, body: { ok: true, newer: true } }));
    await advance(20000);"""
# A ping missed, and its retry 3 s later missed too.
_NO_ANSWER = "answer('/api/ping', () => 'fail'); await advance(23100);"

# What each ending's popup says: a heading of its own, and under it what
# follows from the ending rather than the heading again. No ending says the
# tab is inactive in so many words, the owner's dislike of 2026-10-31: the
# phrase is built in two halves below so that the repo holds it nowhere.
_DISLIKED = "no longer " + "active"
SAVED = ("Saved.", "Your board keeps Dark.")
CANCELLED = ("Cancelled.", "Your board is back on its saved theme.")
SUPERSEDED_POPUP = ("Continued in a newer tab.",
                    "This tab has handed over to the newer one.")
STOPPED_POPUP = ("The builder stopped.",
                 "Run blink theme on your computer to start it again.")
# The status bar keeps a short version under the popup.
SAVED_BAR = "Saved: Dark. Your board keeps it."
CANCELLED_BAR = "Cancelled. Your board is back on its saved theme."
SUPERSEDED = "Continued in a newer tab."
STOPPED = "The builder stopped. Run blink theme on your computer to start it again."
# The last line of a popup that closes itself, and of one that does not.
COUNTING = "This tab closes in 5 s."
CAN_CLOSE = "You can close this tab."
# What the popup says when the tab holds changes nobody saved.
KEEP_LINE = "Your changes here are not saved. Copy the share code to keep them."
KEEP_AFTER_SAVE = ("Changes you made after saving are not on the board."
                   " Copy the share code to keep them.")

# reason: (what the tab does first, what ends it, (heading, sentence),
#          the bar's sentence, the popup's last line, whether it holds a draft)
REASONS = {
    "saved": ("", "$('save').click(); await advance(10);", SAVED, SAVED_BAR,
              COUNTING, False),
    "cancelled": ("", "$('cancel').click(); await advance(10);", CANCELLED,
                  CANCELLED_BAR, COUNTING, False),
    "superseded": ("", _NEWER, SUPERSEDED_POPUP, SUPERSEDED, CAN_CLOSE, False),
    "stopped, no answer": ("", _NO_ANSWER, STOPPED_POPUP, STOPPED, CAN_CLOSE,
                           False),
    "stopped, refused": (
        "", "answer('/api/ping', () => ({ status: 403, body: {} })); await advance(23100);",
        STOPPED_POPUP, STOPPED, CAN_CLOSE, False),
    # A failed preview asks a ping, and the ping and its retry fail too.
    "stopped, preview unanswered": (
        "answer('/api/preview', () => 'fail'); answer('/api/ping', () => 'fail');",
        "preset('Ocean'); await advance(3500);", STOPPED_POPUP, STOPPED,
        None, True),
    # Save refused as superseded is the newer tab's ending, not a save.
    "save superseded": (
        "", "answer('/api/save', () => ({ status: 409, body: {} })); $('save').click(); await advance(10);",
        SUPERSEDED_POPUP, SUPERSEDED, CAN_CLOSE, False),
    # Save unanswered is a stop, whatever the owner pressed.
    "save unanswered": (
        "", "answer('/api/save', () => 'fail'); $('save').click(); await advance(10);",
        STOPPED_POPUP, STOPPED, CAN_CLOSE, False),
    "cancel superseded": (
        "", "answer('/api/cancel', () => ({ status: 409, body: {} })); $('cancel').click(); await advance(10);",
        SUPERSEDED_POPUP, SUPERSEDED, CAN_CLOSE, False),
    # Cancel unanswered is a stop too: the builder that was to be cancelled
    # is not there, and "Cancelled." would say the board was put back when
    # nothing was heard to have done it (review of fp/notice-title, SHOULD-1).
    "cancel unanswered": (
        "", "answer('/api/cancel', () => 'fail'); $('cancel').click(); await advance(10);",
        STOPPED_POPUP, STOPPED, CAN_CLOSE, False),
    # Save answered with something it does not expect (a proxy's 502, a
    # 403 from a builder that is no longer this session's) is a stop as well,
    # not a superseded tab and not a tab left live under "Saving...".
    "save refused, not 400/409/500": (
        "", "answer('/api/save', () => ({ status: 403, body: {} })); $('save').click(); await advance(10);",
        STOPPED_POPUP, STOPPED, CAN_CLOSE, False),
}


@pytest.mark.parametrize("reason", REASONS)
def test_every_ending_shows_the_popup_with_its_own_heading(reason):
    before, ending, (title, sentence), bar, last, draft = REASONS[reason]
    r = builder_page.run(f"""
    await advance(10);
    {before}
    {ending}
    """ + ENDED, SAVED_DARK)
    assert r["shown"] is True
    assert r["title"] == title
    assert r["why"] == sentence
    assert r["title"] != r["why"]
    assert r["status"] == bar       # the short version, under the popup
    assert (r["role"], r["modal"]) == ("dialog", "true")
    assert r["labelled"] == "notice-title"
    assert r["focused"] is True
    assert r["inert"] == [True, True]
    assert r["off"] is True
    assert r["live"] == []          # every control behind it, copy included
    # Nothing unsaved: the last line and the Close tab button. Something
    # unsaved: the share code instead, and neither of those.
    assert r["offer"] is draft
    assert r["endShown"] is not draft and r["closeShown"] is not draft
    if draft:
        assert r["keep"] == KEEP_LINE
    else:
        assert r["end"] == last
    for words in (r["title"], r["why"], r["end"], r["status"], r["keep"]):
        assert _DISLIKED not in words.lower()


def test_a_tab_whose_builder_never_answered_shows_the_popup():
    r = builder_page.run("await advance(10);" + ENDED,
                         {"/api/state": {"status": 500, "body": {}}})
    assert r["shown"] is True
    assert (r["title"], r["why"]) == STOPPED_POPUP
    assert r["status"] == STOPPED and r["off"] is True
    assert r["offer"] is False      # it never had the owner's theme


def test_a_live_tab_shows_no_popup():
    r = builder_page.run("await advance(10);" + _OCEAN + ENDED, SAVED_DARK)
    assert r["shown"] is False
    assert r["off"] is False
    assert r["inert"] == [False, False]
    assert "save" in r["live"] and "copy-code" in r["live"]


@pytest.mark.parametrize("before, ending, offer", [
    (_OCEAN, _NEWER, True),
    ("", _NEWER, False),
    (_OCEAN, _NO_ANSWER, True),
    ("", _NO_ANSWER, False),
    (_OCEAN, "$('save').click(); await advance(10);", False),
    (_OCEAN, "$('cancel').click(); await advance(10);", False),
], ids=["newer, draft", "newer, none", "stopped, draft", "stopped, none",
        "saved", "cancelled"])
def test_the_copy_button_is_offered_only_with_a_draft(before, ending, offer):
    """Cancel throws the changes away on purpose and Save keeps them, so
    only a tab taken over or stopped with changes in it offers them. The
    popup's button is the only one that can; everything behind is off."""
    r = builder_page.run(f"""
    await advance(10);
    {before}
    {ending}
    """ + ENDED, SAVED_DARK)
    assert r["off"] is True
    assert r["offer"] is offer
    assert r["live"] == []


def test_a_superseded_tab_with_nothing_unsaved_still_tries_to_close():
    r = builder_page.run("await advance(10);" + _NEWER + ENDED, SAVED_DARK)
    assert r["closed"] == 1
    assert r["end"] == CAN_CLOSE       # what stays when the browser refuses


def test_a_superseded_tab_with_a_draft_does_not_close():
    r = builder_page.run("await advance(10);" + _OCEAN + _NEWER + ENDED,
                         SAVED_DARK)
    assert r["closed"] == 0 and r["offer"] is True
    assert r["keep"] == KEEP_LINE
    assert r["status"] == SUPERSEDED


def test_the_popups_copy_button_copies_the_share_code():
    r = builder_page.run("""
    await advance(10);
    pick('c-high', '#ff0000');
    await advance(300);
    """ + _NEWER + """
    $('notice-copy').click();
    await flush();
    return { wrote: clipboard.writes, box: $('code').dataset.plain,
             label: $('notice-copy').querySelector('.lbl').textContent };
    """, SAVED_DARK)
    assert r["box"].startswith("blink theme set BT1.")
    assert r["wrote"] == [r["box"]]
    assert r["label"] == "Copied"


def test_nothing_else_can_be_reached_or_sent_from_an_ended_tab():
    """Every other control is disabled, and a click that arrives anyway,
    past disabled, the way a script or an extension could, sends nothing."""
    r = builder_page.run("""
    await advance(10);
    """ + _OCEAN + _NEWER + """
    const before = requests.length;
    ['save', 'cancel', 'load', 'copy-cmd', 'copy-code'].forEach(id => $(id).fire('click'));
    pick('c-high', '#00ff00');
    preset('Forest');
    await advance(400);
    return { sent: requests.length - before, off: ['save', 'cancel', 'load',
             'copy-cmd', 'copy-code', 'paste'].every(id => $(id).disabled) };
    """, SAVED_DARK)
    assert r["sent"] == 0 and r["off"] is True


def test_focus_stays_inside_the_popup():
    """With a share code to copy, the ring is the card and that button;
    with nothing unsaved it is the card and Close tab. Shift+Tab goes round
    the other way, and focus pulled out is put back."""
    for before, button in ((_OCEAN, "notice-copy"), ("", "notice-close")):
        r = builder_page.run("""
    await advance(10);
    """ + before + _NEWER + """
    const d = $('notice-dialog'), at = [];
    const name = () => document.activeElement === d ? 'dialog' : document.activeElement.id;
    for (let i = 0; i < 3; i++) {
      const e = document.fire('keydown', { key: 'Tab' });
      at.push([name(), !!e.prevented]);
    }
    const back = [];
    for (let i = 0; i < 2; i++) { document.fire('keydown', { key: 'Tab', shiftKey: true }); back.push(name()); }
    $('save').focus();
    document.fire('focusin', { target: $('save') });
    return { at, back, pulled: document.activeElement === d };
    """, SAVED_DARK)
        assert r["at"] == [[button, True], ["dialog", True], [button, True]]
        assert r["back"] == ["dialog", button]
        assert r["pulled"] is True


_SAVE = "$('save').click(); await advance(10);"
_CANCEL = "$('cancel').click(); await advance(10);"
_KEEP = "notice-why notice-keep-text"
_PLAIN = "notice-why notice-end"


@pytest.mark.parametrize("before, ending, described", [
    ("", _SAVE, _PLAIN), (_OCEAN, _SAVE, _PLAIN),
    (_OCEAN, _CANCEL, _PLAIN), ("", _NEWER, _PLAIN),
    (_OCEAN, _NEWER, _KEEP), ("", _NO_ANSWER, _PLAIN),
    (_OCEAN, _NO_ANSWER, _KEEP),
], ids=["saved", "saved, after a change", "cancelled", "newer, none",
        "newer, draft", "stopped, none", "stopped, draft"])
def test_the_dialog_is_described_by_only_what_it_shows(before, ending,
                                                       described):
    """M1: the description named the "not saved" line in every case, and a
    description reads an element it names even while it is hidden, so
    Chromium's accessibility tree read a saved tab as the saved sentence
    followed by "Your changes here are not saved." """
    r = builder_page.run(f"""
    await advance(10);
    {before}
    {ending}
    """ + ENDED, SAVED_DARK)
    assert r["described"] == described


def test_a_reply_landing_after_the_ending_does_not_replace_it():
    """S1: a ping's reply held back past Save's, then saying a newer tab
    took over, reaches superseded() after the tab has already ended as
    saved. Only the guard in retire() keeps the bar saying saved."""
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    const h = hold();
    answer('/api/ping', () => h.p);
    await advance(19700);                       // the ping is out, held
    $('save').click(); await advance(10);       // saved
    h.release({ status: 200, body: { ok: true, newer: true } }); await advance(10);
    """ + ENDED, SAVED_DARK)
    assert r["status"] == "Saved: Ocean. Your board keeps it."
    assert r["offer"] is False


# Save held from t = 19610, just before the 20 s ping. The ping and its
# retry 3 s later both miss, so a stop is owed while Save is still out,
# well inside Save's 10 s deadline.
_OWED = """
    await advance(10);
    preset('Ocean'); await advance(300);
    await advance(19300);
    const s = hold();
    answer('/api/save', () => s.p);
    answer('/api/ping', () => 'fail');
    $('save').click(); await advance(10);
    await advance(3500);
    const during = !$('cancel').disabled;
"""


def test_a_save_in_flight_outranks_a_failure_that_lands_first():
    """N3: a failure settling before Save's reply said "stopped" over a save
    that the server had stored."""
    r = builder_page.run(_OWED + """
    s.release({ status: 200, body: { ok: true } }); await advance(10);
    """ + ENDED.replace("return {", "return { during,"), SAVED_DARK)
    assert r["during"] is True                  # not ended while Save is out
    assert r["status"] == "Saved: Ocean. Your board keeps it."


def test_a_save_that_never_answers_lets_a_held_stop_through():
    """R2-MUST: a Save stuck inside the server held every stop back for
    good. After the server's own handler timeout the stop shows."""
    r = builder_page.run(_OWED + """
    const before = !$('cancel').disabled;
    await advance(7000);                        // past t = 29610
    """ + ENDED.replace("return {", "return { during, before,"), SAVED_DARK)
    assert r["during"] is True and r["before"] is True
    assert r["off"] is True
    assert r["status"] == STOPPED and r["keep"] == KEEP_LINE
    assert r["offer"] is True


def test_a_save_that_never_answers_with_nothing_owed_asks_a_ping():
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    answer('/api/save', () => hold().p);
    $('save').click(); await advance(10);
    const pings = () => requests.filter(q => q.path === '/api/ping').length;
    const at = pings();
    await advance(10100);
    return [at, pings(), $('save').disabled, !$('cancel').disabled];
    """, SAVED_DARK)
    assert r == [1, 2, False, True]   # asked; the builder is up; Save again


def test_a_save_refused_with_an_error_says_why_and_keeps_the_tab():
    """R2-S1: Save answering 500 proves the builder is up, but a stop owed
    from before still won, sending the owner to restart a builder that was
    running and never saying why the save failed."""
    r = builder_page.run(_OWED + """
    answer('/api/ping', () => ({ status: 200, body: { ok: true } }));
    s.release({ status: 500, body: { error: 'Not saved: this computer could not write the theme file.' } });
    await advance(10);
    await advance(3500);
    """ + ENDED.replace("return {", "return { during, save: $('save').disabled,"), SAVED_DARK)
    assert r["during"] is True
    assert r["off"] is False
    assert r["status"] == "Not saved: this computer could not write the theme file."
    assert r["save"] is False and "paste" in r["live"]


def test_a_save_refused_with_an_error_then_a_dead_builder_stops():
    r = builder_page.run(_OWED + """
    s.release({ status: 500, body: { error: 'Not saved: no.' } });
    await advance(10);
    const said = $('status-text').textContent;
    await advance(3500);                        // the ping and its retry miss
    """ + ENDED.replace("return {", "return { said,"), SAVED_DARK)
    assert r["said"] == "Not saved: no."
    assert r["off"] is True and r["status"] == STOPPED and r["keep"] == KEEP_LINE


def test_one_failed_preview_asks_a_ping_rather_than_stopping():
    """R2-N1: one dropped preview retired a live tab at once."""
    r = builder_page.run("""
    await advance(10);
    let n = 0;
    answer('/api/preview', () => (++n === 1 ? 'fail' : { status: 200, body: { ok: true } }));
    preset('Ocean'); await advance(300);
    const pings = requests.filter(q => q.path === '/api/ping').length;
    preset('Forest'); await advance(300);
    """ + ENDED.replace("return {", "return { pings,"), SAVED_DARK)
    assert r["pings"] == 2            # the one at load, and the one asked
    assert r["off"] is False
    assert r["status"].startswith("Preview sent: Forest")


def test_save_is_off_while_one_is_out():
    """R2-N2: a second click shared the first's state."""
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    const s = hold();
    answer('/api/save', () => s.p);
    $('save').click(); await advance(10);
    const during = $('save').disabled;
    pick('c-high', '#ff0000'); await advance(10);   // a render: still off
    const rendered = $('save').disabled;
    $('save').click(); await advance(10);
    const saves = requests.filter(q => q.path === '/api/save').length;
    s.release({ status: 400, body: { error: 'Refused.' } }); await advance(10);
    return [during, rendered, saves, $('save').disabled];
    """, SAVED_DARK)
    assert r == [True, True, 1, False]


def test_one_missed_ping_is_asked_again_before_the_tab_stops():
    """N2: one dropped request on loopback ended a live tab for good."""
    r = builder_page.run("""
    await advance(10);
    let n = 0;
    answer('/api/ping', () => (++n === 1 ? 'fail' : { status: 200, body: { ok: true } }));
    await advance(20000);
    const after1 = !$('cancel').disabled;
    await advance(3100);
    const pings = requests.filter(q => q.path === '/api/ping').length;
    """ + ENDED.replace("return {", "return { after1, pings,"), SAVED_DARK)
    assert r["after1"] is True
    assert r["pings"] == 3            # load, the miss, its retry
    assert r["off"] is False and r["live"]


def test_two_missed_pings_stop_the_tab():
    r = builder_page.run("""
    await advance(10);
    answer('/api/ping', () => 'fail');
    await advance(20000);
    const early = $('cancel').disabled;
    await advance(3100);
    """ + ENDED.replace("return {", "return { early,"), SAVED_DARK)
    assert r["early"] is False
    assert r["off"] is True and r["status"] == STOPPED


def test_a_tab_back_from_the_back_forward_cache_asks_at_once():
    """S2: such a tab sent /api/closed as it left, and the builder may have
    ended since."""
    r = builder_page.run("""
    await advance(10);
    const count = () => requests.filter(q => q.path === '/api/ping').length;
    const at = count();
    (window.listeners.pageshow || []).forEach(f => f({ persisted: false }));
    await flush();
    const fresh = count();
    (window.listeners.pageshow || []).forEach(f => f({ persisted: true }));
    await flush();
    return [at, fresh, count()];
    """, SAVED_DARK)
    assert r == [1, 1, 2]


def test_a_refused_clipboard_shows_the_code_in_the_popup_selected():
    """S3: the code's own box is behind the popup and inert, so a refused
    copy shows the code in the card and selects it there."""
    r = builder_page.run("""
    await advance(10);
    """ + _OCEAN + _NEWER + """
    clipboard.refuse = true;
    const before = $('notice-code').getAttribute('hidden') !== null;
    $('notice-copy').click();
    await flush();
    return { before, shown: $('notice-code').getAttribute('hidden') === null,
             text: $('notice-code').textContent, box: $('code').dataset.plain,
             selected: selection.node === $('notice-code'),
             label: $('notice-copy').querySelector('.lbl').textContent };
    """, SAVED_DARK)
    assert r["before"] is True and r["shown"] is True
    assert r["text"] == r["box"] and r["text"].startswith("blink theme set")
    assert r["selected"] is True
    assert r["label"] == "Selected"


def test_a_tab_with_nothing_to_copy_is_not_told_to_copy():
    """N1: a tab superseded before it heard its saved theme said "copy the
    share code" in the bar while nothing offered it. It still does
    not close, since it cannot know it holds nothing. The newer tab is
    heard from a ping asked on coming back into view, inside the 10 s that
    /api/state is now given (R4-N2); the 20 s timer's ping came after it,
    when the unanswered state had already ended the tab."""
    r = builder_page.run("""
    await advance(10);
    answer('/api/ping', () => ({ status: 200, body: { ok: true, newer: true } }));
    document.fire('visibilitychange'); await advance(10);
    """ + ENDED, {"/api/state": "hold"})
    assert r["status"] == SUPERSEDED
    assert r["offer"] is False
    assert r["closed"] == 0


def test_the_page_writes_no_markup_from_script():
    """The ending's words, like every other word the script writes, go in
    by textContent."""
    _, script = builder_page.page_parts()
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML",
                 "document.write"):
        assert sink not in script, sink


def test_the_popup_fades_only_for_those_who_allow_motion():
    page = theme_server.page()
    css = re.sub(r"/\*.*?\*/", "",
                 page[page.index("<style>"):page.index("</style>")], flags=re.S)
    assert re.search(r"\.notice\s*\{[^}]*animation:\s*notice-in", css)
    # Nothing in the page, markup, style or script, uses the phrase the
    # owner disliked (2026-10-31).
    assert _DISLIKED not in page.lower()
    assert "id=\"notice-close\"" in page and "Close tab" in page
    # Reduced motion still takes every animation away.
    css = re.sub(r"/\*.*?\*/", "",
                 page[page.index("<style>"):page.index("</style>")], flags=re.S)
    reduced = re.search(
        r"@media \(prefers-reduced-motion: reduce\)\s*\{(.*?)\}\s*\}", css,
        re.S)
    assert reduced and "animation: none !important" in reduced.group(1)


def test_a_preview_that_fails_with_the_builder_up_says_so():
    """R3-S1: a preview failing on a full disk asked a ping, the ping came
    back alive, and the bar went on saying the board showed each change.
    The theme is still unsent, so choosing it again sends it again."""
    r = builder_page.run("""
    await advance(10);
    answer('/api/preview', () => 'fail');
    preset('Ocean'); await advance(300);
    const said = $('status-text').textContent, bad = $('status').classList.contains('err');
    answer('/api/preview', () => ({ status: 200, body: { ok: true } }));
    preset('Ocean'); await advance(300);
    return { said, bad, ended: $('cancel').disabled,
             previews: requests.filter(q => q.path === '/api/preview').length,
             now: $('status-text').textContent };
    """, SAVED_DARK)
    assert r["said"] == "The preview did not reach your board."
    assert r["bad"] is True and r["ended"] is False
    assert r["previews"] == 2
    assert r["now"].startswith("Preview sent: Ocean")


def test_a_change_made_while_save_is_out_stays_unsaved():
    """R3-N2: savedKey took the page as it was when Save's reply came, so
    a colour changed in between counted as saved, and was never offered."""
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    const s = hold();
    answer('/api/save', () => s.p);
    $('save').click(); await advance(10);
    const sent = requests.filter(q => q.path === '/api/save')[0].body;
    pick('c-high', '#ff0000'); await advance(10);
    s.release({ status: 200, body: { ok: true } }); await advance(10);
    $('notice-copy').click(); await flush();
    """ + ENDED.replace("return {", "return { sent, copied: clipboard.writes,"), SAVED_DARK)
    assert r["sent"]["id"] != 12      # Ocean, a built-in, went to the server
    # Under "Saved" the usual "Your changes here are not saved." read as a
    # contradiction at a glance (review of fp/notice-title, NICE-3): this
    # line says which changes it means, and says the share code is there.
    assert r["status"] == "Saved: Ocean. Your board keeps it."
    assert r["keep"] == KEEP_AFTER_SAVE
    assert r["offer"] is True and r["live"] == []
    assert r["endShown"] is False and r["closeShown"] is False
    assert len(r["copied"]) == 1 and r["copied"][0].startswith("blink theme set BT1.")


@pytest.mark.parametrize("ending", [_NEWER, _NO_ANSWER],
                         ids=["newer", "stopped"])
def test_changes_that_were_never_saved_are_offered_as_not_saved(ending):
    r = builder_page.run(f"""
    await advance(10);
    {_OCEAN}
    {ending}
    """ + ENDED, SAVED_DARK)
    assert r["offer"] is True
    assert r["keep"] == KEEP_LINE


def test_a_server_that_never_answers_ends_the_tab():
    """R3-N3: a server that takes the connection and never answers held
    every ping forever, so the tab looked live for good. Each ping is given
    up on after 10 s, then its retry, then the end."""
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    answer('/api/ping', () => hold().p);
    await advance(29000);                       // the 20 s ping, 9 s in
    const at29 = !$('cancel').disabled;
    await advance(16000);                       // abort, retry, abort
    const limited = requests.filter(q => q.path === '/api/ping').every(q => q.limited);
    """ + ENDED.replace("return {", "return { at29, limited,"), SAVED_DARK)
    assert r["at29"] is True
    assert r["limited"] is True
    assert r["off"] is True and r["status"] == STOPPED and r["keep"] == KEEP_LINE
    assert r["offer"] is True


def test_a_save_is_not_given_up_on_by_the_request_limit():
    """Save keeps its own deadline, and its answer still counts after it:
    one stuck 15 s in the server still saved, in Chromium."""
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    const s = hold();
    answer('/api/save', () => s.p);
    $('save').click(); await advance(15000);
    s.release({ status: 200, body: { ok: true } }); await advance(10);
    """ + ENDED, SAVED_DARK)
    assert r["status"] == "Saved: Ocean. Your board keeps it."


def test_saving_shows_until_a_late_answer():
    """R3-N4: between Save's deadline and a late answer, Save was back on
    and the bar said something else, as if the click had been lost."""
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    const s = hold();
    answer('/api/save', () => s.p);
    $('save').click(); await advance(10);
    const click = $('status-text').textContent;
    preset('Forest'); await advance(300);       // a preview says its piece
    const preview = $('status-text').textContent;
    await advance(10000);                       // past the deadline
    const late = [$('status-text').textContent, $('save').disabled];
    s.release({ status: 200, body: { ok: true } }); await advance(10);
    return { click, preview, late,
             end: $('status-text').textContent,
             keep: $('notice-keep-text').textContent };
    """, SAVED_DARK)
    assert r["click"] == "Saving…"
    assert r["preview"].startswith("Preview sent: Forest")
    assert r["late"] == ["Saving…", False]
    # Forest was chosen after the save went out, so it is a change the
    # board does not have and the popup says where to take it from.
    assert r["end"] == "Saved: Ocean. Your board keeps it."
    assert r["keep"] == KEEP_AFTER_SAVE


def test_a_late_ping_from_a_failed_preview_does_not_undo_a_newer_one():
    """R4-N1, probe A: preview A failed and the ping it asked was slow;
    preview B went through; then A's ping came back alive and wrote "did
    not reach your board" over B's "Preview sent", though the board showed
    B. A's news is older than B's, so B's stands."""
    r = builder_page.run("""
    await advance(10);
    answer('/api/preview', () => 'fail');
    const slow = hold();
    answer('/api/ping', () => slow.p);
    preset('Ocean'); await advance(300);        // A fails, its ping is out
    answer('/api/preview', () => ({ status: 200, body: { ok: true } }));
    preset('Forest'); await advance(300);       // B goes through
    const sent = $('status-text').textContent;
    slow.release({ status: 200, body: { ok: true } }); await advance(10);
    return { sent, now: $('status-text').textContent,
             bad: $('status').classList.contains('err') };
    """, SAVED_DARK)
    assert r["sent"].startswith("Preview sent: Forest")
    assert r["now"] == r["sent"]
    assert r["bad"] is False


def test_a_late_ping_still_says_unsent_when_nothing_newer_went_through():
    """The other side of R4-N1: a slow ping with no preview through since
    still says the failed one did not reach the board."""
    r = builder_page.run("""
    await advance(10);
    answer('/api/preview', () => 'fail');
    const slow = hold();
    answer('/api/ping', () => slow.p);
    preset('Ocean'); await advance(300);
    preset('Forest'); await advance(300);       // fails too, no newer news
    slow.release({ status: 200, body: { ok: true } }); await advance(10);
    return $('status-text').textContent;
    """, SAVED_DARK)
    assert r == "The preview did not reach your board."


def test_a_state_that_never_answers_ends_the_tab():
    """R4-N2, probe E: a GET /api/state that never answered left the bar at
    "Loading your current theme." for good. It is given up on after 10 s,
    the same limit the posts have, and ends as a refused one does."""
    r = builder_page.run("""
    await advance(9000);
    const at9 = [!$('cancel').disabled,
                 $('status-text').textContent];
    await advance(1100);
    const limited = requests.filter(q => q.path === '/api/state').every(q => q.limited);
    """ + ENDED.replace("return {", "return { at9, limited,"),
                         {"/api/state": "hold"})
    assert r["at9"] == [True, "Loading your current theme. You can make"
                       " changes once it is here."]
    assert r["limited"] is True
    assert r["off"] is True and r["status"] == STOPPED
    assert r["offer"] is False      # it never had the owner's theme


# ------------------------------------------- nothing is sent before the state
#
# NN-3 of the review of fp/tab-notice-nice, probe P5: Save was live before
# GET /api/state answered, and a tab that never read the owner's theme saved
# the page's own default over it ("Saved: Dark"). A preview from then reached
# the board too, and the state landing next threw the edit away under a bar
# that said the board showed the saved theme. The state here is "held", so
# it answers when the test says, and the owner's theme is Synthwave, so a
# save of Dark, the page's default, cannot pass for it.

_RELEASE_SYNTHWAVE = ("held['/api/state'][0].release({ status: 200, body: "
                      "{ saved: { id: 5 }, draft: null } }); await advance(10);")
_FORM = "document.querySelectorAll('main button, main input, #copy-code')"


def test_save_is_off_until_the_state_answers():
    r = builder_page.run("""
    await advance(10);
    const before = $('save').disabled;
    $('save').fire('click');     // a click that arrives anyway is ignored
    await advance(10);
    const early = requests.filter(q => q.path === '/api/save').length;
    """ + _RELEASE_SYNTHWAVE + """
    const after = $('save').disabled;
    $('save').click(); await advance(10);
    return { before, early, after, status: $('status-text').textContent,
             sent: requests.filter(q => q.path === '/api/save').map(q => q.body) };
    """, {"/api/state": "held"})
    assert r["before"] is True and r["early"] == 0
    assert r["after"] is False
    assert r["sent"] == [{"id": 5}]
    assert r["status"] == "Saved: Synthwave. Your board keeps it."


def test_nothing_is_previewed_before_the_state_answers():
    """A preset click and a typed colour before the state are not sent, and
    the form is off and says it is waiting until the state is here."""
    r = builder_page.run("""
    await advance(10);
    const off = """ + _FORM + """.filter(e => e.id !== 'cancel').every(e => e.disabled);
    const busy = document.querySelector('main').getAttribute('aria-busy');
    const ocean = document.querySelectorAll('#presets button').find(b => b.querySelector('.nm').textContent === 'Ocean');
    ocean.fire('click');         // arriving past disabled, as Save's does
    $('t-low').value = '#123456'; $('t-low').fire('input');
    await advance(300);
    const early = requests.filter(q => q.path === '/api/preview').length;
    """ + _RELEASE_SYNTHWAVE + """
    const on = """ + _FORM + """.every(e => !e.disabled || e.dataset.soon);
    const busyAfter = document.querySelector('main').getAttribute('aria-busy');
    const bar = $('status-text').textContent;
    preset('Ocean'); await advance(300);
    return { off, busy, early, on, busyAfter, bar,
             previews: requests.filter(q => q.path === '/api/preview').map(q => q.body) };
    """, {"/api/state": "held"})
    assert r["off"] is True and r["busy"] == "true"
    assert r["early"] == 0
    assert r["on"] is True and r["busyAfter"] is None
    assert r["bar"] == ("This is the theme your board has now. Changes show"
                        " on it as a preview.")
    assert r["previews"] == [{"id": 4}]


@pytest.mark.parametrize("ending", [
    "held['/api/state'][0].release({ status: 500, body: {} }); await advance(10);",
    "await advance(10100);"], ids=["refused", "never answers"])
def test_a_tab_whose_state_never_came_never_turns_save_on(ending):
    """Stopped before the owner's theme was here: Save stays off, and a
    click that arrives anyway sends nothing."""
    r = builder_page.run("""
    await advance(10);
    const early = $('save').disabled;
    """ + ending + """
    $('save').fire('click'); await advance(10);
    return { early, now: $('save').disabled, status: $('status-text').textContent,
             saves: requests.filter(q => q.path === '/api/save').length };
    """, {"/api/state": "held"})
    assert r["early"] is True and r["now"] is True
    assert r["status"] == STOPPED
    assert r["saves"] == 0


def test_a_tab_taken_over_while_its_state_was_out_stays_off():
    """The state landing after the tab has ended does not turn its form
    back on after it has ended."""
    r = builder_page.run("""
    await advance(10);
    const early = $('save').disabled;
    answer('/api/ping', () => ({ status: 200, body: { ok: true, newer: true } }));
    document.fire('visibilitychange'); await advance(10);
    """ + _RELEASE_SYNTHWAVE + ENDED.replace("return {", "return { early,"),
                         {"/api/state": "held"})
    assert r["early"] is True
    assert r["status"] == SUPERSEDED
    assert r["live"] == []


def test_a_handler_dispatched_past_disabled_before_the_state_does_nothing():
    """Review of fp/save-before-load, N1 and S1: every control that
    changes the theme or copies it is fired by script before the state,
    past its disabled, the way an extension could. With saved: null the
    state leaves the page's colours as they are, so any change that got in
    would survive it and be what Save writes (probe P7), and a share code
    loaded then kept its "Loaded." over a page that no longer showed it
    (P6). Each handler is fired alone in effect: all the others are
    guarded, so any one unguarded changes what Save sends, the message
    under the share box, or the clipboard."""
    r = builder_page.run(f"""
    await advance(10);
    const by = (sel, key, v) => document.querySelectorAll(sel).find(b => b.dataset[key] === v);
    document.querySelectorAll('#presets button').find(b => b.querySelector('.nm').textContent === 'Ocean').fire('click');
    $('c-low').value = '#123456'; $('c-low').fire('input');
    $('t-mid').value = '#654321'; $('t-mid').fire('input');
    by('[data-m]', 'm', 'gauge').fire('click');
    by('[data-w]', 'w', '22').fire('click');
    by('[data-e]', 'e', 'flat').fire('click');
    by('[data-d]', 'd', 'off').fire('click');
    $('paste').value = '{_code(["4387df", "0da243", "0da243", "ba8107", "ff1900"], text="e6e8eb", bg="0e1116")}';
    $('load').fire('click');
    $('copy-cmd').fire('click'); $('copy-code').fire('click');
    await advance(300);
    held['/api/state'][0].release({{ status: 200, body: {{ saved: null, draft: null }} }}); await advance(10);
    const paste = $('m-paste').textContent, copied = clipboard.writes.slice();
    $('save').click(); await advance(10);
    return {{ paste, copied, sent: requests.filter(q => q.path === '/api/save').map(q => q.body),
             previews: requests.filter(q => q.path === '/api/preview').length }};
    """, {"/api/state": "held"})
    assert r["sent"] == [{"id": 0}]    # the page's default, untouched
    assert r["paste"] == ""
    assert r["copied"] == []
    assert r["previews"] == 0


def test_the_controls_dim_only_once_a_state_is_slow():
    """N3: dimmed from the first frame, a state answered on loopback in a
    few milliseconds flashed the controls dim. They dim at 150 ms, and
    come back when the state lands."""
    r = builder_page.run("""
    const cls = () => document.querySelector('main').classList.contains('waiting');
    await advance(100);
    const at100 = cls();
    await advance(100);
    const at200 = cls();
    """ + _RELEASE_SYNTHWAVE + """
    return { at100, at200, after: cls() };
    """, {"/api/state": "held"})
    assert r == {"at100": False, "at200": True, "after": False}


def test_a_tab_that_ends_before_the_dim_never_dims():
    """Review of fp/save-before-load r2, NICE 1: the 150 ms timer outlived
    a state refused at 10 ms, and dimmed the controls of a tab that had ended.
    gone() ends it with the tab."""
    r = builder_page.run("""
    const cls = () => document.querySelector('main').classList.contains('waiting');
    await advance(10);
    held['/api/state'][0].release({ status: 500, body: {} }); await advance(10);
    const ended = $('cancel').disabled;
    await advance(300);
    return { ended, dim: cls() };
    """, {"/api/state": "held"})
    assert r == {"ended": True, "dim": False}


def test_a_tab_that_ends_after_the_dim_takes_it_off():
    """Review of fp/docs-pass, N8: a state slower than 150 ms and then
    refused left the dim on, and main marked busy, on a tab that had ended. The
    tab has ended rather than still loading, so gone() takes both off."""
    r = builder_page.run("""
    const main = document.querySelector('main');
    await advance(200);
    const before = [main.classList.contains('waiting'), main.getAttribute('aria-busy')];
    held['/api/state'][0].release({ status: 500, body: {} }); await advance(10);
    return { before, dim: main.classList.contains('waiting'),
             busy: main.getAttribute('aria-busy'),
             ended: $('cancel').disabled };
    """, {"/api/state": "held"})
    assert r == {"before": [True, "true"], "dim": False, "busy": None,
                 "ended": True}


def test_the_loading_dim_leaves_the_words_readable():
    """N2: opacity .6 on the whole studio put the dim text, the lede and
    each description, at 2.6 to 2.9:1 in both schemes. The dim is on the
    controls alone, and never on .btn, which has its own disabled look."""
    page = theme_server.page()
    css = page[page.index("<style>"):page.index("</style>")]
    busy = [(sels, d) for sels, d in _rules(css)
            if any("waiting" in s or "aria-busy" in s for s in sels)]
    assert busy
    for sels, d in busy:
        for s in sels:
            assert re.search(r"(button:not\(\.btn\)|input)$", s), s


# ------------------------------------- a preview nothing is going to show
#
# Review of 1.4.0 (builder), S3. The daemon sends theme lines only to a board
# whose caps list "theme", and a preview waits in theme_preview.json for the
# daemon to take it. With a 1.3.4 board, or with no bridge running, every
# preview was accepted (200) and the bar still said "Preview sent: Ocean is
# on your board until you save or cancel", over a board that was never going
# to show it. This release is exactly that window: the notes say to run
# `blink update` and then tap to install the firmware, and advertise `blink
# theme` with "Every change shows on the board as you make it."

def _state(**more):
    body = {"saved": {"id": 0}, "draft": None}
    body.update(more)
    return {"/api/state": {"status": 200, "body": body}}


OLD_BOARD = _state(board={"themes": False})


def test_a_board_that_takes_no_themes_is_said_so_on_load():
    r = builder_page.run("""
    await advance(10);
    return $('status-text').textContent;
    """, OLD_BOARD)
    assert r == ("Your board's firmware does not show themes yet. Update it"
                 " to see previews.")


def test_a_preview_is_not_called_sent_to_a_board_that_takes_no_themes():
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    return { said: $('status-text').textContent,
             ok: $('status').classList.contains('ok'),
             sent: requests.filter(q => q.path === '/api/preview').length };
    """, OLD_BOARD)
    assert r["sent"] == 1                  # kept: a save is sent later
    assert r["ok"] is False
    assert r["said"] == ("Your board's firmware does not show themes yet, so"
                         " there is no preview. A saved theme is sent once"
                         " the board is updated.")


@pytest.mark.parametrize("board", [None, {"themes": None}, {"themes": True}],
                         ids=["no board key", "unknown", "takes themes"])
def test_a_board_that_may_take_themes_keeps_the_old_words(board):
    more = {} if board is None else {"board": board}
    r = builder_page.run("""
    await advance(10);
    const load = $('status-text').textContent;
    preset('Ocean'); await advance(300);
    return [load, $('status-text').textContent];
    """, _state(**more))
    assert r[0] == ("This is the theme your board has now. Changes show on it"
                    " as a preview.")
    assert r[1] == "Preview sent: Ocean is on your board until you save or cancel."


_TAKEN = """
    await advance(10);
    preset('Ocean'); await advance(300);
    const sent = $('status-text').textContent;
    answer('/api/state', () => ({ status: 200, body: { saved: { id: 0 }, draft: null, waiting_s: %s } }));
    await advance(6500);
    return [sent, $('status-text').textContent, $('status').classList.contains('err'),
            requests.filter(q => q.path === '/api/state').length];
"""


def test_a_preview_nothing_has_taken_is_said_not_to_be_on_the_board():
    sent, now, err, asked = builder_page.run(_TAKEN % "7", SAVED_DARK)
    assert sent.startswith("Preview sent: Ocean")
    assert now == ("Nothing has taken this preview yet. Is BLINK running and"
                   " the board plugged in? blink status tells you.")
    assert err is True
    assert asked == 2                      # the load, and this one


def test_a_preview_the_daemon_took_keeps_its_words():
    sent, now, err, asked = builder_page.run(_TAKEN % "null", SAVED_DARK)
    assert now == sent and err is False
    assert asked == 2


def test_the_check_does_not_write_over_a_newer_message():
    """The bar said something else by the time the answer came (the text
    went unreadable, say): that stands."""
    r = builder_page.run("""
    await advance(10);
    preset('Ocean'); await advance(300);
    answer('/api/state', () => ({ status: 200, body: { saved: { id: 0 }, draft: null, waiting_s: 9 } }));
    type('t-text', '#0e1116'); await advance(400);        // text on its ground
    const mid = $('status-text').textContent;
    await advance(6500);
    return [mid, $('status-text').textContent];
    """, SAVED_DARK)
    assert r[0] == r[1] and "Preview sent" not in r[1]


# ------------------------------- the contrast words match the floor enforced
#
# Review of 1.4.0 (builder), N2. The page rounded to one decimal and named a
# floor of 3:1, so 949494 on white (3.0335) read "Text is unreadable: 3.0:1.
# It needs at least 3:1" with Save off, and 777777 (4.478) read "Text is
# faint: 4.5:1 ... 4.5:1 or more is better". The floor is 3.05
# (MIN_CONTRAST), and a ratio is cut to two decimals, never rounded up to
# the number it fell short of.

def _text_on_white(colour):
    return builder_page.run(f"""
    await advance(10);
    type('t-text', '#{colour}');
    await advance(400);
    return {{ checks: document.querySelectorAll('#checks li').map(li => li.textContent)[0],
             field: $('m-text').textContent, save: $('save').disabled }};
    """, {"/api/state": {"status": 200, "body": {"saved": {
        "id": 12, "c": ["ffffff", "202020", "4387df", "0da243", "0da243",
                        "ba8107", "ff1900"],
        "w": 12, "ends": "round", "dot": 1, "by": "level"}, "draft": None}}})


@pytest.mark.parametrize("colour, shown", [("949494", "3.03"),
                                           ("8787fb", "3.04")])
def test_unreadable_text_names_the_floor_and_a_ratio_under_it(colour, shown):
    r = _text_on_white(colour)
    assert (f"Text is unreadable: {shown}:1. It needs at least 3.05:1"
            " before it can go to the board.") in r["checks"]
    assert r["field"] == f"Unreadable: text is {shown}:1 on the background."
    assert r["save"] is True


def test_faint_text_is_not_rounded_up_to_the_readable_mark():
    r = _text_on_white("777777")
    assert "Text is faint: 4.47:1." in r["checks"]
    assert r["field"] == "Faint: text is 4.47:1 on the background."
    assert r["save"] is False


@pytest.mark.parametrize("dot", [None, "1", "", [], [1], "0", False, True,
                                 0, 1])
def test_the_page_takes_the_share_codes_the_command_line_takes(dot):
    """Review of 1.4.0 (builder), N3. The page tested the dot with
    [0, 1].indexOf(+f.dot), and unary plus coerces: null, "" and [] loaded
    as off, "1" and [1] as on, where `blink theme set` refuses all five with
    "dot must be on or off". The board was never at risk, the page sends a
    clean 0 or 1, but a hand-made code worked in the builder and not in a
    terminal. Probe: five of six disagreed."""
    import base64
    import json
    from pc import theme
    fields = {"c": ["0e1116", "e6e8eb", "4387df", "0da243", "0da243",
                    "ba8107", "ff1900"], "w": 12, "ends": "round",
              "dot": dot, "by": "level"}
    raw = json.dumps(fields, separators=(",", ":")).encode()
    code = "BT1." + base64.urlsafe_b64encode(raw).decode().rstrip("=")
    try:
        theme.from_share_code(code)
        cli_takes = True
    except theme.ThemeError:
        cli_takes = False
    r = builder_page.run(f"""
    await advance(10);
    $('paste').focus(); $('paste').value = '{code}';
    $('load').click();
    await advance(400);
    return {{ msg: $('m-paste').textContent,
             sent: requests.filter(q => q.path === '/api/preview').map(q => q.body) }};
    """, SAVED_DARK)
    assert r["msg"].startswith("Loaded") == cli_takes
    if cli_takes:
        assert r["sent"][-1]["dot"] == (1 if dot in (1, True) else 0)


# ------------------------------------------- the preview's Focus mode
#
# Review of 1.4.0 (builder), N9. The page's Focus preview made the higher of
# the two windows big, drew the other as "week 91%" in the dim colour with no
# countdown, and captioned the big gauge "WEEK  1d 1h". The board (usage_view.c
# focus_big, countdown_colour, render_countdown, fmt_focus_line) makes big the
# window Settings > Focus names, writes the other as one dim line, "Weekly 91%
# <bullet> 1d 1h", in the theme's mid or high colour from 60 and 90 percent,
# and captions the big gauge with its own name and countdown ("WEEKLY 7d" over
# "1d 1h"). So a custom theme's mid and high, used as text, were never
# previewed where the board uses them most.

_FOCUS = """
    await advance(10);
    document.querySelectorAll('[data-v]').find(b => b.dataset.v === 'focus').click();
    {more}
    const t = $('scr').children.filter(n => n.tagName === 'TEXT')
        .map(n => [n.textContent, n.attrs.fill, +n.attrs.y]);
    return { t, f: document.querySelectorAll('[data-f]').map(b => [b.dataset.f, b.getAttribute('aria-pressed')]) };
"""
_BULLET = "•"


def _focus(more=""):
    return builder_page.run(_FOCUS.replace("{more}", more), SAVED_DARK)


def _by_text(r):
    return {t[0]: t for t in r["t"]}


def test_focus_makes_big_the_window_chosen_and_not_the_higher():
    r = _focus()
    texts = _by_text(r)
    # Session is the board's default, and it is the lower of 42 and 91.
    assert "42%" in texts and "91%" not in texts
    assert "SESSION 5h" in texts and "3h 40m" in texts
    assert r["f"] == [["session", "true"], ["weekly", "false"]]


def test_focus_weekly_swaps_which_window_is_big():
    r = _focus("document.querySelectorAll('[data-f]').find(b => b.dataset.f === 'weekly').click();")
    texts = _by_text(r)
    assert "91%" in texts and "WEEKLY 7d" in texts and "1d 1h" in texts
    assert f"Session 42% {_BULLET} 3h 40m" in texts
    assert r["f"] == [["session", "false"], ["weekly", "true"]]


def test_the_dim_line_is_the_boards_words():
    r = _focus()
    assert f"Weekly 91% {_BULLET} 1d 1h" in _by_text(r)
    assert not [t for t in r["t"] if t[0].startswith("week ")]


@pytest.mark.parametrize("pct, slot", [(91, "high"), (90, "high"),
                                       (75, "mid"), (60, "mid"),
                                       (59, "dim"), (0, "dim")])
def test_the_dim_line_wears_the_severity_colour_from_60(pct, slot):
    """countdown_colour(): the theme's high from 90, mid from 60, else dim."""
    r = _focus(f"$('p2').value = '{pct}'; $('p2').fire('input');"
               " await advance(10);")
    line = _by_text(r)[f"Weekly {pct}% {_BULLET} 1d 1h"]
    colours = builder_page.run("""
    await advance(10);
    document.querySelectorAll('[data-v]').find(b => b.dataset.v === 'focus').click();
    const t = $('scr').children.filter(n => n.tagName === 'TEXT');
    return { caption: t.find(n => n.textContent === 'SESSION 5h').attrs.fill,
             high: document.getElementById('t-high').value };
    """, SAVED_DARK)
    if slot == "dim":
        assert line[1] == "#" + colours["caption"].lstrip("#")  # the dim text
    else:
        assert line[1].lower() == {"high": "#ff1900", "mid": "#ba8107"}[slot]
    assert colours["high"].lower() == "#ff1900"


# ----------------------------------------------- the approved page (Task 4.2)
#
# One test per line of the design spec's section 4 (docs/design/settings-page.md).

PERSISTENT = {"/api/state": {"status": 200, "body": {
    "saved": {"id": 0}, "draft": None, "persistent": True}}}
_CHIPS = "document.querySelectorAll('[data-panel]')"
_SHOWN = "(id) => $(id).getAttribute('hidden') === null"


def test_opening_state_is_board_status_and_three_controls():
    markup, _ = builder_page.page_parts()
    r = builder_page.run(f"""
    await advance(300);
    const shown = {_SHOWN};
    const ctl = document.querySelectorAll('[aria-controls][aria-pressed]');
    return {{ h1: document.querySelectorAll('h1').length,
             ctl: ctl.map(b => [b.textContent, b.getAttribute('aria-pressed'), b.getAttribute('aria-controls')]),
             open: ['pLook', 'pCust', 'pConn', 'pBoard'].filter(shown),
             role: $('hero').getAttribute('role'), title: $('heroTitle').textContent }};
    """, SAVED_DARK)
    assert r["h1"] == 1
    assert r["ctl"] == [["Look", "false", "pLook pCust"],
                        ["Connect", "false", "pConn"],
                        ["Board", "false", "pBoard"]]
    assert r["open"] == [] and r["role"] == "img"
    assert r["title"].startswith("Board preview, Dark theme: Claude, session 42%")


def test_one_panel_at_a_time():
    r = builder_page.run(f"""
    await advance(300);
    const shown = {_SHOWN}, c = {_CHIPS};
    const open = () => ['pLook', 'pCust', 'pConn', 'pBoard'].filter(shown);
    const out = [];
    c[0].click(); out.push(open());
    c[1].click(); out.push(open());
    c[2].click(); out.push(open());
    return {{ out, pressed: c.map(b => b.getAttribute('aria-pressed')) }};
    """, SAVED_DARK)
    assert r["out"] == [["pLook", "pCust"], ["pConn"], ["pBoard"]]
    assert r["pressed"] == ["false", "false", "true"]


def test_control_toggles_and_escape_closes_and_returns_focus():
    r = builder_page.run(f"""
    await advance(300);
    const shown = {_SHOWN}, c = {_CHIPS};
    c[1].click(); const a = shown('pConn');
    c[1].click(); const b = shown('pConn');
    c[0].click(); $('t-low').focus();
    document.fire('keydown', {{ key: 'Escape' }});
    return {{ a, b, look: shown('pLook'), focus: document.activeElement === c[0],
             pressed: c[0].getAttribute('aria-pressed') }};
    """, SAVED_DARK)
    assert r == {"a": True, "b": False, "look": False, "focus": True,
                 "pressed": "false"}


def test_look_takes_both_sides_and_subtabs_roving_tabindex():
    r = builder_page.run(f"""
    await advance(300);
    const shown = {_SHOWN};
    {_CHIPS}[0].click();
    const tabs = $('tThemes-t').parentNode.querySelectorAll('[role=tab]');
    const state = () => tabs.map(t => [t.getAttribute('aria-selected'), t.getAttribute('tabindex')]);
    const first = state();
    $('tThemes-t').fire('keydown', {{ key: 'ArrowRight' }});
    const second = state();
    $('tLogo-t').fire('keydown', {{ key: 'ArrowRight' }});
    return {{ both: [shown('pLook'), shown('pCust')], first, second, back: state(),
             panels: [shown('tThemes'), shown('tLogo')],
             roles: ['tThemes', 'tLogo'].map(i => $(i).getAttribute('role')),
             screen: $('heroTitle').textContent }};
    """, SAVED_DARK)
    assert r["both"] == [True, True]
    assert r["first"] == [["true", "0"], ["false", "-1"]]
    assert r["second"] == [["false", "-1"], ["true", "0"]]
    assert r["back"] == r["first"]
    assert r["roles"] == ["tabpanel", "tabpanel"]
    assert r["panels"] == [True, False]


def test_logo_tab_shows_the_startup_screen_on_the_board():
    r = builder_page.run(f"""
    await advance(300);
    {_CHIPS}[0].click();
    $('tLogo-t').click();
    return $('heroTitle').textContent;
    """, SAVED_DARK)
    assert "start-up screen, no logo yet" in r


def test_theme_hover_and_focus_preview_and_click_commits():
    r = builder_page.run("""
    await advance(300);
    const tiles = document.querySelectorAll('#presets button');
    const ocean = tiles.find(b => b.querySelector('.nm').textContent === 'Ocean');
    const before = $('heroTitle').textContent;
    ocean.fire('pointerenter', { pointerType: 'mouse' });
    const hover = $('heroTitle').textContent;
    ocean.fire('pointerleave');
    const left = $('heroTitle').textContent;
    ocean.focus();
    const focus = $('heroTitle').textContent;
    $('t-low').focus();
    const blurred = $('heroTitle').textContent;
    ocean.fire('pointerenter', { pointerType: 'mouse' });
    ocean.click();
    ocean.fire('pointerleave');
    await advance(300);
    return { before, hover, left, focus, blurred, after: $('heroTitle').textContent,
             pressed: ocean.getAttribute('aria-pressed'),
             sent: requests.filter(q => q.path === '/api/preview').map(q => q.body) };
    """, SAVED_DARK)
    assert "Dark theme" in r["before"] and "Ocean theme" in r["hover"]
    assert r["left"] == r["before"] and r["blurred"] == r["before"]
    assert "Ocean theme" in r["focus"] and "Ocean theme" in r["after"]
    assert r["pressed"] == "true"
    # Pointing sent nothing; the click sent the one preview.
    assert r["sent"] == [{"id": 4}]


def test_settings_page_click_on_a_theme_saves_and_stays():
    r = builder_page.run("""
    await advance(300);
    const out = { done: $('done').getAttribute('hidden'), cancel: $('cancel').getAttribute('hidden') };
    preset('Ocean'); await advance(300);
    return Object.assign(out, {
      saves: requests.filter(q => q.path === '/api/save').map(q => q.body),
      previews: requests.filter(q => q.path === '/api/preview').length,
      popup: $('notice').getAttribute('hidden'), bar: $('status-text').textContent,
      save: $('save').disabled });
    """, PERSISTENT)
    assert r["done"] is None and r["cancel"] == ""
    assert r["saves"] == [{"id": 4}] and r["previews"] == 0
    assert r["popup"] == "" and r["bar"] == "Saved: Ocean. Your board keeps it."
    assert r["save"] is False


def test_blink_theme_page_keeps_its_save_and_cancel():
    r = builder_page.run("""
    await advance(300);
    preset('Ocean'); await advance(300);
    return { done: $('done').getAttribute('hidden'), cancel: $('cancel').getAttribute('hidden'),
             saves: requests.filter(q => q.path === '/api/save').length,
             previews: requests.filter(q => q.path === '/api/preview').length };
    """, SAVED_DARK)
    assert r == {"done": "", "cancel": None, "saves": 0, "previews": 1}


def test_done_ends_the_settings_session():
    r = builder_page.run("""
    await advance(300);
    $('done').click(); await advance(10);
    return { reqs: requests.filter(q => q.path === '/api/done').length,
             title: $('notice-title').textContent, shown: $('notice').getAttribute('hidden') };
    """, PERSISTENT)
    assert r == {"reqs": 1, "title": "Done.", "shown": None}


def test_customise_header_says_custom_changed_from_dark():
    r = builder_page.run("""
    await advance(300);
    const start = $('themeName').textContent;
    const resetHidden = $('resetBtn').getAttribute('hidden');
    pick('c-low', '#123456'); await advance(10);
    const edited = $('themeName').textContent;
    const reset = [$('resetBtn').getAttribute('hidden'), $('resetBtn').textContent];
    $('resetBtn').click(); await advance(10);
    return { start, resetHidden, edited, reset, after: $('themeName').textContent };
    """, SAVED_DARK)
    assert r["start"] == "Starting from Dark" and r["resetHidden"] == ""
    assert r["edited"] == "Custom, changed from Dark"
    assert r["reset"] == [None, "Reset to Dark"]
    assert r["after"] == "Starting from Dark"


def test_hex_field_invalid_outline_and_revert_on_blur():
    r = builder_page.run("""
    await advance(300);
    type('t-low', '#12345G');
    const bad = [$('t-low').getAttribute('aria-invalid'), $('m-low').textContent];
    $('t-mid').focus();
    return { bad, after: [$('t-low').getAttribute('aria-invalid'), $('t-low').value, $('m-low').textContent],
             accepted: (type('t-high', 'ABCDEF'), $('themeName').textContent) };
    """, SAVED_DARK)
    assert r["bad"] == ["true", "Use six hex digits, 0 to 9 and A to F."]
    assert r["after"] == ["false", "#0DA243", ""]
    assert r["accepted"] == "Custom, changed from Dark"


@pytest.mark.parametrize("panel", ["look", "connect", "board"])
def test_panel_query_opens_that_control(panel):
    r = builder_page.run(f"""
    await advance(300);
    const shown = {_SHOWN};
    return ['pLook', 'pCust', 'pConn', 'pBoard'].filter(shown);
    """, SAVED_DARK, search=f"?panel={panel}")
    assert r == {"look": ["pLook", "pCust"], "connect": ["pConn"],
                 "board": ["pBoard"]}[panel]


def test_an_unknown_panel_query_opens_nothing():
    r = builder_page.run("""
    await advance(300);
    return document.querySelectorAll('[aria-controls][aria-pressed]').map(b => b.getAttribute('aria-pressed'));
    """, SAVED_DARK, search="?panel=%3Cb%3E")
    assert r == ["false"] * 3


def test_settings_preview_draws_the_boards_six_tiles():
    r = builder_page.run("""
    await advance(300);
    const api = window.blinkSettings;
    api.board.show({ screen: 'settings', link: 'wifi' });
    const names = [...document.querySelectorAll('svg text')].map(t => t.textContent);
    return names;
    """, SAVED_DARK)
    for want in ("Brightness", "Open on PC", "In browser", "Focus", "Update",
                 "Connection", "WiFi", "About"):
        assert want in r
    assert "Open settings" not in r and "Keep the cable connected" not in r


def test_board_show_moves_the_board_and_status_says_its_steps():
    r = builder_page.run("""
    await advance(300);
    const api = window.blinkSettings, title = () => $('heroTitle').textContent;
    api.board.show({ screen: 'settings' }); const settings = title();
    api.board.show({ screen: 'usage', view: 'focus', focus: 'weekly', session_pct: 10, weekly_pct: 77 });
    const focus = title();
    api.board.show({ link: 'wifi' });
    api.status.say('Live over WiFi, encrypted', 'live');
    const line = [$('board-status-text').textContent, $('board-status').getAttribute('hidden'), $('board-dot').className];
    api.status.say('Board not found, check the USB cable', 'danger');
    const bad = $('board-dot').className;
    api.status.steps(1, 'active');
    const ticks = document.querySelectorAll('#hs li').map(li => li.className);
    const step = [$('hs-text').textContent, $('hs').getAttribute('hidden'), $('board-status').getAttribute('hidden')];
    api.status.steps(4, 'done');
    const all = [document.querySelectorAll('#hs li').map(li => li.className), $('hs-text').textContent];
    api.status.steps(null);
    return { settings, focus, line, bad, ticks, step, all, back: $('hs').getAttribute('hidden'),
             track: $('wifiTrack').getAttribute('class'), lock: $('lock').getAttribute('class') };
    """, SAVED_DARK)
    assert "Settings screen" in r["settings"]
    assert "weekly 77%" in r["focus"]
    assert r["line"] == ["Live over WiFi, encrypted", None, "dot"]
    assert r["bad"] == "dot danger"
    assert r["ticks"] == ["done", "active", "", ""]
    assert r["step"] == ["Board joins the network", None, ""]
    assert r["all"] == [["done"] * 4, "Connected. You can unplug the cable."]
    assert r["back"] == ""
    assert r["track"] == "track wifi live" and r["lock"] == "lock on"


def _css():
    page = theme_server.page()
    return re.sub(r"/\*.*?\*/", "",
                  page[page.index("<style>"):page.index("</style>")], flags=re.S)


def test_dark_override_and_color_scheme():
    css = _css()
    assert re.search(r"@media \(prefers-color-scheme: dark\)\s*\{\s*:root:not\(\[data-theme=\"light\"\]\)", css)
    assert ':root[data-theme="dark"]' in css
    assert css.count("color-scheme: dark") >= 2 and "color-scheme: light" in css
    for token, light, dark in (("--bg", "#e6e5e2", "#121110"),
                               ("--panel", "#fbfbfa", "#1b1a18"),
                               ("--accent", "#ff6a13", "#ff6a13"),
                               ("--accent-ink", "#a8400a", "#ff9152"),
                               ("--muted", "#5b5853", "#a29e97")):
        assert f"{token}: {light}" in css and f"{token}: {dark}" in css


def test_reduced_motion_disables_transitions():
    css = _css()
    m = re.search(r"@media \(prefers-reduced-motion: reduce\)\s*\{(.*?)\}\s*\}",
                  css, re.S)
    assert m
    assert "animation: none !important" in m.group(1)
    assert "transition: none !important" in m.group(1)
    assert "stroke-dasharray: none" in m.group(1)       # the pulse is a solid line


def test_no_browser_dialogs_in_script():
    _, script = builder_page.page_parts()
    for call in ("alert(", "confirm(", "prompt("):
        assert not re.search(r"(?<![\w.])" + re.escape(call), script), call


def test_confirm_replaces_the_button_with_keep_focused():
    r = builder_page.run("""
    await advance(300);
    const host = document.createElement('button'); host.textContent = 'Forget WiFi';
    const wrap = document.createElement('div'); wrap.appendChild(host);
    $('connect-body').appendChild(wrap);
    let ran = 0;
    const box = window.blinkSettings.confirm.ask(host, 'Forget it?', 'Forget it', () => { ran++; });
    const [yes, keep] = box.querySelectorAll('button');
    const open = { hostHidden: host.getAttribute('hidden'), focusKeep: document.activeElement === keep,
                   labels: [yes.textContent, keep.textContent], inPage: wrap.children.length };
    keep.click();
    const kept = { hostHidden: host.getAttribute('hidden'), ran, focusHost: document.activeElement === host,
                   inPage: wrap.children.length };
    const box2 = window.blinkSettings.confirm.ask(host, 'Forget it?', 'Forget it', () => { ran++; });
    box2.querySelectorAll('button')[0].click();
    return { open, kept, ran };
    """, SAVED_DARK)
    assert r["open"] == {"hostHidden": "", "focusKeep": True,
                         "labels": ["Forget it", "Keep"], "inPage": 2}
    assert r["kept"] == {"hostHidden": None, "ran": 0, "focusHost": True,
                         "inPage": 1}
    assert r["ran"] == 1


# The old renderer, moved and not rewritten: these three functions are the
# board's own drawing, reviewed as such, and their texts are pinned by hash
# of the commit before this page (24163b7). customDim and readableMix are
# develop's text as merged (1fb07bf put customDim on readableMix for the
# burn view's custom grey): the same bytes as on develop, not rewritten here.
_RENDERER_HASHES = {
    "gauge": "22f85fbb33ca5f32ca9ae11877596645ac4eb0571c3f67d5138fac1afc84a1f0",
    "arcPath": "6b59b7039f1e84f813f324414e46d7d2f79bc7a3ff4d89e9d13dea63d65cebb4",
    "customDim": "17ed250d247d12f0bd5c7ebff341f900045dd40831fe93cc2411dfd58b621ad0",
    "readableMix": "dfa30dcab19fb017dc139f8781b02b2520a8f9742315234b156c9ccb0bbade16",
}


def _function_text(script, name):
    i = script.index(f"function {name}(")
    depth = 0
    for k in range(script.index("{", i), len(script)):
        depth += script[k] == "{"
        depth -= script[k] == "}"
        if depth == 0:
            return script[i:k + 1]


def test_board_renderer_is_the_old_one():
    import hashlib
    _, script = builder_page.page_parts()
    for name, want in _RENDERER_HASHES.items():
        got = hashlib.sha256(_function_text(script, name).encode()).hexdigest()
        assert got == want, name


def test_every_target_in_the_markup_is_named():
    """Icon-only controls carry a label; decorative svg is hidden."""
    markup, _ = builder_page.page_parts()

    def walk(n):
        if isinstance(n, str):
            return
        yield n
        for c in n["children"]:
            yield from walk(c)
    for n in walk(markup):
        if n["tag"] == "svg" and n["attrs"].get("role") != "img":
            assert n["attrs"].get("aria-hidden") == "true", n["attrs"]
        if n["tag"] == "button":
            text = "".join(c if isinstance(c, str) else "x" for c in n["children"])
            assert text.strip() or n["attrs"].get("aria-label"), n["attrs"]


# ---------------------------------------------------------------- Connect (Task 4.4)
# The page as `blink settings` serves it: persistent, so it asks /api/wifi.

def _hex(s):
    return s.encode().hex()


EVIL = "<img src=x onerror=alert(1)>"


def _wifi(state=None, nets=None, join=None, scan=None):
    a = {"/api/state": {"status": 200, "body": {
             "saved": {"id": 0}, "draft": None, "persistent": True}},
         "/api/wifi": {"status": 200, "body": state or {
             "link": "usb", "usb": True}}}
    if nets is not None:
        a["/api/wifi/scan"] = {"status": 200, "body": {"nets": nets}}
    if scan is not None:
        a["/api/wifi/scan"] = scan
    if join is not None:
        a["/api/wifi/join"] = join
    return a


NETS = [{"s": _hex("Home-2G"), "r": -50, "sec": "wpa2"},
        {"s": _hex(EVIL), "r": -70, "sec": "mixed"},
        {"s": _hex("Office"), "r": -60, "sec": "eap"}]

OPEN_PICKER = """
await advance(300);
$('c-move').click(); await advance(10);
"""


def _enter(pw, ssid="Home-2G"):
    return f"""
    document.querySelectorAll('#c-nets input').find(i => i.getAttribute('value') === '{_hex(ssid)}').click();
    $('c-pw').value = {pw!r}; $('c-go').click(); await advance(10);
    """


def test_connect_disabled_without_usb():
    r = builder_page.run("""
    await advance(300);
    return [$('c-move').disabled, $('c-need').getAttribute('hidden'), $('c-need').textContent,
            $('c-title').textContent, $('c-state').textContent];
    """, _wifi({"link": "wifi", "s": _hex("Home-2G"), "usb": False}),
        search="?panel=connect")
    assert r == [True, None, "Plug the board in with its USB cable to set up WiFi.",
                 "Over WiFi", "Encrypted"]


def test_scan_list_renders_hex_ssids_as_text_safely():
    r = builder_page.run(OPEN_PICKER + """
    const rows = document.querySelectorAll('#c-nets label');
    const names = document.querySelectorAll('#c-nets b').map(b => b.textContent);
    const subs = document.querySelectorAll('#c-nets small').map(b => [b.textContent, b.className]);
    const ins = document.querySelectorAll('#c-nets input');
    return { names, subs, disabled: ins.map(i => i.disabled), types: ins.map(i => i.getAttribute('type')),
             imgs: document.querySelectorAll('#c-nets img').length, rows: rows.length,
             label: $('c-pwl').textContent };
    """, _wifi(nets=NETS), search="?panel=connect")
    # Strongest first; the 802.1X row is last of the listed, disabled, in danger text.
    assert r["names"] == ["Home-2G", "Office", EVIL]
    assert r["subs"][0] == ["WPA2, strong signal", ""]
    assert r["subs"][1] == ["802.1X, not supported", "no"]
    assert r["subs"][2] == ["WPA2/WPA3, fair signal", ""]
    assert r["disabled"] == [False, True, False] and set(r["types"]) == {"radio"}
    assert r["imgs"] == 0 and r["rows"] == 3
    assert r["label"] == "Password for Home-2G"


def test_a_name_that_is_not_utf8_is_shown_as_bytes_and_posted_as_hex():
    r = builder_page.run(OPEN_PICKER + """
    const b = document.querySelectorAll('#c-nets b').map(x => x.textContent);
    answer('/api/wifi/join', () => ({ status: 200, body: { state: {}, steps: [] , problem: 'x'} }));
    $('c-pw').value = 'longenough'; $('c-go').click(); await advance(10);
    return { b, body: requests.find(q => q.path === '/api/wifi/join').body };
    """, _wifi(nets=[{"s": "41ff42", "r": -40, "sec": "wpa2"}]),
        search="?panel=connect")
    assert r["b"] == ["A\\xff" + "B"]
    assert r["body"] == {"s": "41ff42", "p": "longenough"}


def test_an_empty_scan_says_so():
    r = builder_page.run(OPEN_PICKER + "return [$('c-nets').children.length, $('c-msg').textContent];",
                         _wifi(nets=[]), search="?panel=connect")
    assert r == [0, "The board heard no networks. Move it closer to the router and scan again."]


def test_password_field_is_mono_with_show_hide_and_not_autocompleted():
    markup, _ = builder_page.page_parts()

    def find(n, id):
        if isinstance(n, str):
            return None
        if n["attrs"].get("id") == id:
            return n
        for c in n["children"]:
            f = find(c, id)
            if f:
                return f
    pw = find(markup, "c-pw")
    assert pw["attrs"]["type"] == "password"
    assert pw["attrs"]["autocomplete"] == "off"
    assert pw["attrs"]["spellcheck"] == "false"
    assert re.search(r"\.pw input \{[^}]*font:[^}]*var\(--mono\)", _css())
    r = builder_page.run(OPEN_PICKER + """
    const t = $('c-show'); const a = [t.textContent, t.getAttribute('aria-pressed'), t.getAttribute('aria-label'), $('c-pw').getAttribute('type')];
    t.click();
    return [a, [t.textContent, t.getAttribute('aria-pressed'), t.getAttribute('aria-label'), $('c-pw').getAttribute('type')]];
    """, _wifi(nets=NETS), search="?panel=connect")
    assert r[0][:3] == ["Show", "false", "Show password"]
    assert r[1] == ["Hide", "true", "Hide password", "text"]


def test_password_validation_sentences():
    r = builder_page.run(OPEN_PICKER + """
    $('c-go').click(); const a = [$('c-msg').textContent, $('c-pwbox').getAttribute('aria-invalid')];
    const input = $('c-pw').getAttribute('aria-invalid');
    $('c-pw').value = 'short'; $('c-go').click(); const b = $('c-msg').textContent;
    $('c-pw').fire('input'); const cleared = $('c-pwbox').getAttribute('aria-invalid');
    return { a, input, b, cleared, joins: requests.filter(q => q.path === '/api/wifi/join').length };
    """, _wifi(nets=NETS), search="?panel=connect")
    assert r["a"] == ["Enter the password for Home-2G.", "true"]
    assert r["input"] == "true"       # the input is what a screen reader names
    assert r["b"] == "A WiFi password has at least 8 characters."
    assert r["cleared"] is None and r["joins"] == 0


def test_password_cleared_after_connect():
    ok = {"status": 200, "body": {"state": {"link": "usb"}, "steps": ["sent", "joined", "proved", "encrypted"]}}
    bad = {"status": 200, "body": {"state": {"link": "usb", "why": "Wrong WiFi password"}, "steps": ["sent"]}}
    scen = OPEN_PICKER + """
    $('c-pw').value = 'correct horse'; $('c-go').click();
    const during = $('c-pw').value; await advance(10);
    return [during, $('c-pw').value, JSON.stringify(window.localStorage || null)];
    """
    for join in (ok, bad, {"status": 409, "body": {"why": "The board did not answer."}}):
        r = builder_page.run(scen, _wifi(nets=NETS, join=join), search="?panel=connect")
        assert r[0] == "" and r[1] == ""


def test_the_password_is_in_the_one_join_body_only():
    r = builder_page.run(OPEN_PICKER + """
    $('c-pw').value = 'correct horse'; $('c-go').click(); await advance(10);
    const seen = JSON.stringify(requests.filter(q => q.path !== '/api/wifi/join'));
    return [seen.includes('correct horse'), requests.filter(q => JSON.stringify(q).includes('correct horse')).length,
            document.querySelectorAll('input').filter(i => i.value.includes('correct')).length];
    """, _wifi(nets=NETS, join={"status": 200, "body": {"state": {}, "steps": ["sent"]}}),
        search="?panel=connect")
    assert r == [False, 1, 0]
    _, script = builder_page.page_parts()
    assert not re.search(r"(localStorage|sessionStorage|console\.)", script)


FOUR = ["Pairing over the cable", "Board joins the network",
        "Both prove their keys over WiFi", "Encrypting the link"]


def test_handshake_steps_replace_the_status_line():
    full = {"status": 200, "body": {"state": {"link": "usb", "s": _hex("Home-2G")},
                                    "steps": ["sent", "joined", "proved", "encrypted"]}}
    r = builder_page.run(OPEN_PICKER + """
    const ticks = () => document.querySelectorAll('#hs li').map(li => li.className);
    const h = hold(); answer('/api/wifi/join', () => h.p);
    $('c-pw').value = 'correct horse'; $('c-go').click(); await advance(10);
    const during = [ticks(), $('hs-text').textContent, $('board-status').getAttribute('hidden'), $('c-go').textContent];
    h.release(%s); await advance(10);
    const after = [ticks(), $('hs-text').textContent, $('c-msg').textContent, $('heroTitle').textContent];
    await advance(4300);
    return { during, after, line: [$('hs').getAttribute('hidden'), $('board-status-text').textContent] };
    """ % __import__("json").dumps(full), _wifi(nets=NETS), search="?panel=connect")
    assert r["during"] == [["active", "", "", ""], FOUR[0], "", "Connecting…"]
    assert r["after"][0] == ["done"] * 4
    assert r["after"][1] == "Connected. You can unplug the cable."
    assert r["after"][2] == "Connected. You can unplug the cable."
    assert "connection screen" in r["after"][3]
    assert r["line"] == ["", "Live over WiFi, Home-2G, encrypted"]


@pytest.mark.parametrize("steps,ticks,text", [
    (["sent", "joined"], ["done", "done", "fail", ""], FOUR[2]),
    (["sent"], ["done", "fail", "", ""], FOUR[1])])
def test_a_short_steps_list_stops_at_the_step_that_failed(steps, ticks, text):
    body = {"state": {"link": "usb"}, "steps": steps}
    if len(steps) == 2:
        body["problem"] = "The board joined, but this computer could not reach it over WiFi."
    r = builder_page.run(OPEN_PICKER + _enter("correct horse") + """
    return [document.querySelectorAll('#hs li').map(li => li.className), $('hs-text').textContent, $('c-msg').textContent,
            $('c-pwbox').getAttribute('aria-invalid')];
    """, _wifi(nets=NETS, join={"status": 200, "body": body}), search="?panel=connect")
    assert r[0] == ticks and r[1] == text
    if len(steps) == 2:
        assert r[2] == ("The board joined Home-2G but could not be reached over WiFi. "
                        "Check that the network lets devices talk to each other.")
    else:
        assert r[2] == "The board could not join Home-2G. Check the password and try again."
        assert r[3] == "true"


def test_unreachable_card():
    r = builder_page.run("""
    await advance(300);
    const a = [$('c-problem').getAttribute('hidden'), $('connect-body').getAttribute('hidden'), $('c-retry').textContent,
               $('c-problem').textContent];
    answer('/api/wifi', () => ({ status: 200, body: { link: 'usb', usb: true } }));
    $('c-retry').click(); await advance(10);
    return [a, $('c-problem').getAttribute('hidden'), $('connect-body').getAttribute('hidden')];
    """, _wifi({"link": "none"}), search="?panel=connect")
    assert r[0][0] is None and r[0][1] == "" and r[0][2] == "Try again"
    assert "Can't reach the board" in r[0][3]
    assert r[1:] == ["", None]


def test_forget_uses_the_in_page_confirm():
    r = builder_page.run("""
    await advance(300);
    const f = $('c-forget'); f.click();
    const box = document.querySelector('.confirm');
    const [yes, keep] = box.querySelectorAll('button');
    const asked = [box.querySelector('p').textContent, yes.textContent, document.activeElement === keep,
                   requests.filter(q => q.path === '/api/wifi/forget').length];
    answer('/api/wifi/forget', () => ({ status: 200, body: { link: 'usb', usb: true } }));
    yes.click(); await advance(10);
    return [asked, requests.filter(q => q.path === '/api/wifi/forget').length, $('c-forget').getAttribute('hidden'),
            $('board-status-text').textContent];
    """, _wifi({"link": "usb", "usb": True, "s": _hex("Home-2G")}), search="?panel=connect")
    assert r[0] == ["Forget Home-2G? The board deletes the password and its key, and goes back to USB only.",
                    "Forget it", True, 0]
    assert r[1] == 1 and r[2] == "" and r[3] == "Live over USB"
    _, script = builder_page.page_parts()
    assert "confirm(" not in re.sub(r"confirm\.ask\(|function confirm|var confirm", "", script)


def test_status_line_sentences():
    cases = [({"link": "usb", "usb": True}, "Live over USB"),
             ({"link": "wifi", "s": _hex("Home-2G")}, "Live over WiFi, Home-2G, encrypted"),
             ({"link": "none"}, "Board not found, check the USB cable")]
    for state, want in cases:
        r = builder_page.run("await advance(300); return $('board-status-text').textContent;",
                             _wifi(state), search="?panel=connect")
        assert r == want


@pytest.mark.parametrize("join,want", [
    ({"status": 409, "body": {"why": "The board did not answer."}},
     "The board has not answered yet. If it joins the network late, the pairing is still saved. "
     "Give it a minute, then check the status line."),
    ({"status": 409, "body": {"why": "Plug the board in with the cable to change its WiFi."}},
     "Plug the board in with the cable to change its WiFi."),
    ({"status": 400, "body": {"why": "The password can only use ASCII characters."}},
     "The password can only use ASCII characters.")])
def test_refusals_are_said_in_the_boards_own_words(join, want):
    r = builder_page.run(OPEN_PICKER + _enter("correct horse") + """
    return [$('c-msg').textContent, $('hs').getAttribute('hidden'), $('c-go').disabled];
    """, _wifi(nets=NETS, join=join), search="?panel=connect")
    assert r == [want, "", False]


def test_board_shows_connection_screen_after_join():
    full = {"status": 200, "body": {"state": {"link": "usb"}, "steps": ["sent", "joined", "proved", "encrypted"]}}
    r = builder_page.run(OPEN_PICKER + _enter("correct horse") + """
    const now = $('heroTitle').textContent; await advance(4100);
    const still = $('heroTitle').textContent; await advance(200);
    return [now, still, $('heroTitle').textContent];
    """, _wifi(nets=NETS, join=full), search="?panel=connect")
    assert "connection screen" in r[0] and "connection screen" in r[1]
    assert "connection screen" not in r[2] and "Claude, session" in r[2]


# ---------------------------------------------------------------- Connect, review round
def test_zero_width_and_bidi_marks_in_a_name_show_as_question_marks():
    marks = "​‎‏؜﻿‮ "
    r = builder_page.run(OPEN_PICKER + "return document.querySelectorAll('#c-nets b').map(b => b.textContent);",
                         _wifi(nets=[{"s": _hex("A" + marks + "B"), "r": -40, "sec": "wpa2"}]),
                         search="?panel=connect")
    assert r == ["A" + "?" * len(marks) + "B"]


def test_a_refused_join_for_another_reason_does_not_mark_the_password():
    body = {"state": {"link": "usb", "why": "Network not found"}, "steps": ["sent"]}
    r = builder_page.run(OPEN_PICKER + _enter("correct horse") + "return [$('c-pwbox').getAttribute('aria-invalid'), $('c-msg').textContent];",
                         _wifi(nets=NETS, join={"status": 200, "body": body}), search="?panel=connect")
    assert r == [None, "The board could not join Home-2G. Network not found."]


def test_scanning_during_a_join_keeps_connect_disabled():
    r = builder_page.run(OPEN_PICKER + """
    const h = hold(); answer('/api/wifi/join', () => h.p);
    $('c-pw').value = 'correct horse'; $('c-go').click(); await advance(10);
    $('c-scan').click(); await advance(10);
    const during = $('c-go').disabled;
    h.release({ status: 200, body: { state: {}, steps: ['sent'] } }); await advance(10);
    return [during, $('c-go').disabled];
    """, _wifi(nets=NETS), search="?panel=connect")
    assert r == [True, False]


def test_show_toggle_returns_to_hidden_after_join_and_cancel():
    r = builder_page.run(OPEN_PICKER + """
    const st = () => [$('c-show').getAttribute('aria-pressed'), $('c-pw').getAttribute('type')];
    $('c-show').click(); const shown = st();
    $('c-pw').value = 'correct horse'; $('c-go').click(); await advance(10);
    const afterJoin = st();
    $('c-show').click(); $('c-cancel').click();
    return [shown, afterJoin, st()];
    """, _wifi(nets=NETS, join={"status": 200, "body": {"state": {}, "steps": ["sent"]}}),
        search="?panel=connect")
    assert r[0] == ["true", "text"]
    assert r[1] == ["false", "password"] and r[2] == ["false", "password"]


def _typed(name, pw="correct horse"):
    return f"""
    $('c-other').click(); const box = $('c-other-box').getAttribute('hidden');
    $('c-name').value = {name!r}; $('c-pw').value = {pw!r}; $('c-go').click(); await advance(10);
    return [box, requests.filter(q => q.path === '/api/wifi/join').map(q => q.body), $('c-msg').textContent];
    """


def test_a_hand_typed_name_is_sent_as_hex_like_a_scanned_one():
    r = builder_page.run(OPEN_PICKER + _typed("Café <b>"), _wifi(nets=[]), search="?panel=connect")
    assert r[0] is None
    assert r[1] == [{"s": "Café <b>".encode().hex(), "p": "correct horse"}]
    assert "Café <b>" in r[2] and "<b>" in r[2]       # said back as text, via textContent


@pytest.mark.parametrize("name,want", [
    ("x" * 33, "The network name can be at most 32 bytes."),
    ("é" * 17, "The network name can be at most 32 bytes."),    # 34 bytes
    ("", "Enter the network name.")])
def test_a_bad_hand_typed_name_is_refused_before_sending(name, want):
    r = builder_page.run(OPEN_PICKER + _typed(name), _wifi(nets=[]), search="?panel=connect")
    assert r[1] == [] and r[2] == want


def test_picking_a_listed_network_closes_the_name_field():
    r = builder_page.run(OPEN_PICKER + """
    $('c-other').click();
    document.querySelectorAll('#c-nets input')[0].click();
    return [$('c-other-box').getAttribute('hidden'), $('c-other').getAttribute('hidden')];
    """, _wifi(nets=NETS), search="?panel=connect")
    assert r == ["", None]


def test_save_shows_only_while_look_is_open():
    """Owner change 2026-11-07: Save theme to board sits under the tabs and
    is there only on Look; closed, Connect and Board hide it."""
    r = builder_page.run(f"""
    await advance(300);
    const c = {_CHIPS}, vis = () => $('save').getAttribute('hidden') === null;
    const out = [vis()];
    c[0].click(); out.push(vis());
    c[1].click(); out.push(vis());
    c[2].click(); out.push(vis());
    c[0].click(); out.push(vis());
    c[0].click(); out.push(vis());
    return {{ out, label: $('save').textContent }};
    """, SAVED_DARK)
    assert r["out"] == [False, True, False, False, True, False]
    assert r["label"] == "Save theme to board"


def test_the_drawn_link_icon_takes_glyph_and_colour_from_the_link_and_its_state():
    """Review of 19d432e. The mark is always drawn (USB unless the link is
    WiFi) and its stroke or fill is the theme's live colour, its stale
    colour, its high (the board's COL_RED) or its grey (COL_GREY): a swapped
    stale and live, or a red that is not the theme's high, fails here.
    Dark's colours: live 0DA243, stale BA8107, high FF1900, grey 6B7280."""
    r = builder_page.run("""
    await advance(300);
    const api = window.blinkSettings, out = {};
    const mark = () => {
      const all = [];
      const walk = (n) => { for (const c of n.children || []) { if (typeof c === 'string') continue; all.push(c); walk(c); } };
      walk($('scr'));
      const wifi = all.filter(n => n.tagName === 'PATH' && /a13 13/.test(n.getAttribute('d') || ''));
      const usb = all.filter(n => n.tagName === 'CIRCLE' && n.getAttribute('r') === '2.2');
      const m = wifi[0] || usb[0];
      return { glyph: wifi.length ? 'wifi' : usb.length ? 'usb' : 'none',
               colour: m ? (m.tagName === 'PATH' ? m.getAttribute('stroke') : m.getAttribute('fill')) : null };
    };
    out.fresh = mark();
    for (const link of ['usb', 'wifi'])
      for (const state of ['live', 'stale', 'error', 'none']) {
        api.board.show({ link, linkState: state });
        out[link + '-' + state] = mark();
      }
    return out;
    """, SAVED_DARK)
    assert r["fresh"] == {"glyph": "usb", "colour": "#6B7280"}
    want = {"live": "#0DA243", "stale": "#BA8107", "error": "#FF1900",
            "none": "#6B7280"}
    for link in ("usb", "wifi"):
        for state, col in want.items():
            assert r[f"{link}-{state}"] == {"glyph": link, "colour": col}, (link, state)


# ------------------------------------- Look's Customise and Logo, the Board panel
#
# Task 6.4. The page's own state is driven against a fake server (answers by
# path); the real handler is covered by tests/pc/test_settings_server.py.

def _live(**more):
    a = {"/api/state": {"status": 200, "body": {
             "saved": {"id": 0}, "draft": None, "persistent": True}},
         "/api/wifi": {"status": 200, "body": {"link": "usb", "usb": True}},
         "/api/device": {"status": 200, "body": {"id": "ab12", "fw": "1.5.0",
                                                 "app": "1.5.0"}},
         "/api/computer": {"status": 200, "body": {"status_page": False,
                                                   "auto_update": True}}}
    a.update(more)
    return a


_POSTS = "requests.filter(q => q.method === 'POST' && q.path !== '/api/ping')"
_PNG = "[137, 80, 78, 71, 1, 2, 3, 4]"
_GIF = "[71, 73, 70, 56, 57, 97, 1, 2, 3, 4, 5, 6]"
_PICK = """
    await advance(300);
    picture.w = 200; picture.h = 100;
    const pick = async (name, type, bytes) => {
      $('logoFile').files = [fakeFile(name, type, bytes)];
      $('logoFile').fire('change');
      await advance(400);
    };
"""


def test_screen_subtab_lists_view_focus_provider_and_no_weekly_scope():
    r = builder_page.run("""
    await advance(300);
    const cards = document.querySelectorAll('.vw');
    const names = cards.map(b => b.querySelector('b').textContent);
    const main = document.querySelectorAll('#segMain button').map(b => b.textContent);
    const click = (n) => cards.find(b => b.querySelector('b').textContent === n).click();
    click('Session big'); await advance(10);
    click('Weekly big'); await advance(10);
    click('Two gauges'); await advance(10);
    document.querySelectorAll('#segMain button')[1].click(); await advance(10);
    return { names, main, pressed: cards.map(b => b.getAttribute('aria-pressed')),
             posts: """ + _POSTS + """.map(q => [q.path, q.body]),
             text: $('tScreen').textContent };
    """, _live(**{"/api/pref": {"status": 200, "body": {"pref": {
        "provider": "codex", "focus": 0, "bright": 60, "view": 0}}}}))
    assert r["names"] == ["Two gauges", "Session big", "Weekly big", "Burn view"]
    assert r["main"] == ["Claude", "Codex"]
    # Weekly big is a preview: no pref goes out for it, and nothing anywhere
    # on the tab or the wire names a weekly scope (D61).
    assert r["posts"] == [["/api/pref", {"focus": 1}],
                          ["/api/pref", {"focus": 0}],
                          ["/api/pref", {"main_src": "codex"}]]
    assert "scope" not in r["text"].lower()
    assert r["pressed"] == ["true", "false", "false", "false"]


def test_burn_view_card_previews_and_sends_nothing():
    """develop's burn view is the board's own choice, made when the account
    has no five-hour window (docs/plans/burn-5h.md); there is no view enum
    for pref_set to carry. So the card is live but previews only, like
    Weekly big, and Two gauges takes the preview back."""
    r = builder_page.run("""
    await advance(300);
    const card = n => document.querySelectorAll('.vw').find(b => b.querySelector('b').textContent === n);
    const burn = card('Burn view');
    burn.click(); await advance(10);
    const on = { off: burn.disabled, pressed: burn.getAttribute('aria-pressed'),
                 posts: """ + _POSTS + """.length, title: $('heroTitle').textContent,
                 note: $('vNote').textContent,
                 words: $('scr').children.map(n => n.textContent) };
    card('Two gauges').click(); await advance(10);
    return { on, back: burn.getAttribute('aria-pressed'),
             words: $('scr').children.map(n => n.textContent) };
    """, _live())
    on = r["on"]
    assert on["off"] is False and on["pressed"] == "true" and on["posts"] == 0
    assert "BURN 5h" in on["words"] and "SESSION 5h" not in on["words"]
    assert "burn view" in on["title"].lower()
    assert "two-gauge screen by itself" in on["note"]
    assert r["back"] == "false"
    assert "SESSION 5h" in r["words"] and "BURN 5h" not in r["words"]


def test_preview_sliders_send_nothing():
    r = builder_page.run("""
    await advance(300);
    $('p1').value = '70'; $('p1').fire('input');
    $('p2').value = '12'; $('p2').fire('input');
    const slid = [$('o1').textContent, $('o2').textContent];
    $('sweep').click(); await advance(2000);
    return { slid, end: [$('p1').value, $('p2').value, $('o1').textContent],
             posts: """ + _POSTS + """.length, label: $('sweep').getAttribute('aria-label'),
             title: $('heroTitle').textContent };
    """, _live())
    assert r["slid"] == ["70%", "12%"]
    assert r["end"] == ["100", "100", "100%"] and r["posts"] == 0
    assert r["label"] == "Sweep both arcs from 0 to 100%"
    assert "session 100%" in r["title"]


def test_logo_picker_draws_to_canvas_and_posts_rgba():
    r = builder_page.run(_PICK + """
    await pick('mark.png', 'image/png', """ + _PNG + """);
    const sent = $('lSend').disabled;
    $('lSend').click(); await advance(10);
    const q = requests.find(x => x.path === '/api/logo');
    return { sent, bytes: q.bytes, h: q.headers, type: q.raw.constructor.name,
             drawn: canvasLog.drawn[canvasLog.drawn.length - 1], msg: $('lMsg').textContent };
    """, _live(**{"/api/logo?check=1": {"status": 200, "body": {"bytes": 51200}},
                  "/api/logo": {"status": 200, "body": {
                      "logo": {"present": 1}, "bytes": 51200}}}))
    assert r["sent"] is False and r["bytes"] == 320 * 240 * 4
    assert r["h"]["X-Blink-Logo"] == "rgba"
    assert r["h"]["Content-Type"] == "application/octet-stream"
    assert r["h"]["X-Blink-Hold-Ms"] == "3000" and r["h"]["X-Blink-Fit"] == "fill"
    assert r["h"]["X-Blink-Bg"] == "0a141e"          # the canvas corner's pixel
    # 200x100 fitted to 320x240 at scale 1: 320 wide, 160 high, centred.
    assert r["drawn"] == [320, 240, 0, 40, 320, 160]
    assert "on the board" in r["msg"]


def test_logo_picker_posts_a_gif_as_bytes():
    r = builder_page.run(_PICK + """
    await pick('spin.gif', 'image/gif', """ + _GIF + """);
    $('lHold').value = '10000'; $('lHold').fire('change');
    document.querySelectorAll('#lScale button').find(b => b.dataset.s === 'margin').click();
    await advance(400);
    $('lSend').click(); await advance(10);
    const q = requests.filter(x => x.path === '/api/logo').pop();
    return { n: q.bytes, h: q.headers, first: Array.from(q.raw.slice(0, 4)),
             canvasUsedForSend: canvasLog.drawn.some(d => d[0] === 320 && d[1] === 240) };
    """, _live(**{"/api/logo?check=1": {"status": 200, "body": {"bytes": 30000}},
                  "/api/logo": {"status": 200, "body": {"logo": {"present": 1}}}}))
    assert r["n"] == 12 and r["first"] == [71, 73, 70, 56]
    assert r["h"]["X-Blink-Logo"] == "gif"
    assert r["h"]["X-Blink-Hold-Ms"] == "10000" and r["h"]["X-Blink-Fit"] == "margin"
    assert r["canvasUsedForSend"] is False


def test_stays_up_for_offers_3_5_10_only():
    r = builder_page.run("""
    await advance(300);
    return document.querySelectorAll('#lHold option').map(o => [o.getAttribute('value'), o.textContent]);
    """, _live())
    assert r == [["3000", "3 seconds"], ["5000", "5 seconds"], ["10000", "10 seconds"]]


def test_logo_tab_shows_the_startup_screen_on_the_board():
    r = builder_page.run(_PICK + """
    document.querySelectorAll('[data-panel]')[0].click();
    $('tLogo-t').click();
    const empty = $('heroTitle').textContent;
    await pick('mark.png', 'image/png', """ + _PNG + """);
    const withLogo = $('heroTitle').textContent;
    $('tThemes-t').click();
    return { empty, withLogo, back: $('heroTitle').textContent,
             facts: $('tLogo').textContent };
    """, _live(**{"/api/logo?check=1": {"status": 200, "body": {"bytes": 2048}}}))
    assert "start-up screen, no logo yet" in r["empty"]
    assert "start-up screen with your logo" in r["withLogo"]
    assert "usage" not in r["back"] and "session" in r["back"]
    assert "for up to 15 seconds" in r["facts"]
    assert "30 seconds" not in r["facts"]


def test_logo_size_comes_from_the_real_encoder():
    r = builder_page.run(_PICK + """
    let n = 0;
    answer('/api/logo?check=1', () => ({ status: 200, body: { bytes: [40960, 70000][n++] } }));
    await pick('mark.png', 'image/png', """ + _PNG + """);
    const one = $('lSize').textContent;
    document.querySelectorAll('#lScale button').find(b => b.dataset.s === 'large').click();
    await advance(400);
    const two = $('lSize').textContent;
    answer('/api/logo?check=1', () => ({ status: 400, body: { why: 'The logo is too big for the board.' } }));
    document.querySelectorAll('#lScale button').find(b => b.dataset.s === 'margin').click();
    await advance(400);
    return { one, two, big: $('lMsg').textContent, off: $('lSend').disabled,
             checks: requests.filter(q => q.path === '/api/logo?check=1').length };
    """, _live())
    assert r["one"] == "About 40 KB of 512 KB on the board"
    assert r["two"] == "About 68 KB of 512 KB on the board"
    assert r["big"] == "Too big for the board. Pick a plainer background or a smaller size."
    assert r["off"] is True and r["checks"] == 3


def test_remove_logo_uses_the_in_page_confirm():
    r = builder_page.run("""
    await advance(300);
    const have = $('lHave').getAttribute('hidden');
    $('lRemoveB').click();
    const box = document.querySelector('.confirm');
    const asked = box.querySelector('p').textContent;
    const keep = document.activeElement.textContent;
    const none = requests.filter(q => q.path === '/api/logo/remove').length;
    box.querySelectorAll('button')[0].click(); await advance(10);
    return { have, asked, keep, none, sent: requests.filter(q => q.path === '/api/logo/remove').length,
             gone: $('lHave').getAttribute('hidden') };
    """, _live(**{"/api/device": {"status": 200, "body": {
        "id": "ab12", "fw": "1.5.0", "app": "1.5.0", "logo": {"present": 1}}},
        "/api/logo/remove": {"status": 200, "body": {"logo": {"present": 0}}}}))
    assert r["have"] is None
    assert r["asked"].startswith("Remove the logo from the board?")
    assert r["keep"] == "Keep" and r["none"] == 0 and r["sent"] == 1
    assert r["gone"] == ""


def test_board_show_it_on_the_board_switches_the_preview():
    r = builder_page.run("""
    await advance(300);
    const title = () => $('heroTitle').textContent;
    const before = title();
    $('showSet').click();
    const on = [title(), $('showSet').textContent, $('showSet').getAttribute('aria-pressed')];
    $('showSet').click();
    return { before, on, off: [title(), $('showSet').textContent] };
    """, _live(), search="?panel=board")
    assert "Settings screen" not in r["before"]
    assert "Settings screen" in r["on"][0]
    # One name, so a screen reader does not hear it flip under "pressed".
    assert r["on"][1:] == ["Show it on the board", "true"]
    assert "Settings screen" not in r["off"][0] and r["off"][1] == "Show it on the board"


def test_board_this_board_shows_id_firmware_and_details():
    r = builder_page.run("""
    await advance(300);
    $('detBtn').click();
    return [$('devId').textContent, $('devFw').textContent, $('devTagT').textContent,
            $('devAddr').textContent, $('savedNet').textContent, $('forgetBtn').getAttribute('hidden'),
            $('det').getAttribute('hidden')];
    """, _live(**{"/api/wifi": {"status": 200, "body": {
        "link": "usb", "usb": True, "s": _hex("Home-2G")}}}), search="?panel=board")
    assert r == ["ab12", "1.5.0", "Up to date", "USB", "Home-2G", None, None]


def test_brightness_posts_a_board_level():
    r = builder_page.run("""
    await advance(300);
    document.querySelectorAll('[data-b]').find(b => b.dataset.b === '40').click(); await advance(10);
    const ok = document.querySelectorAll('[data-b]').map(b => b.getAttribute('aria-pressed'));
    answer('/api/pref', () => ({ status: 409, body: { why: 'The board did not accept that setting.' } }));
    document.querySelectorAll('[data-b]').find(b => b.dataset.b === '80').click(); await advance(10);
    return { ok, posts: """ + _POSTS + """.map(q => q.body), msg: $('b-msg').textContent,
             pressed: document.querySelectorAll('[data-b]').map(b => b.getAttribute('aria-pressed')) };
    """, _live(**{"/api/pref": {"status": 200, "body": {"pref": {
        "provider": "claude", "focus": 0, "bright": 40, "view": 0}}}}),
        search="?panel=board")
    assert r["posts"] == [{"bright": 40}, {"bright": 80}]
    assert r["ok"] == ["false", "true", "false", "false", "false"]
    assert r["msg"] == "The board did not accept that setting."
    assert r["pressed"] == r["ok"]          # a refused level is not marked



def test_a_board_setting_on_a_theme_only_page_says_why():
    # It returned without a word: the owner's brightness click on the page
    # the board opened (not persistent, 2026-11-07) changed nothing and
    # said nothing.
    r = builder_page.run("""
    await advance(300);
    document.querySelectorAll('[data-b]').find(b => b.dataset.b === '40').click(); await advance(10);
    return { posts: """ + _POSTS + """.map(q => q.path), msg: $('b-msg').textContent };
    """, _live(**{"/api/state": {"status": 200, "body": {
        "saved": {"id": 0}, "draft": None, "persistent": False}}}),
        search="?panel=board")
    assert "/api/pref" not in r["posts"]
    assert r["msg"] == "Open this with blink settings while the app is running."

def test_computer_switches_round_trip():
    r = builder_page.run("""
    await advance(300);
    const sw = () => [$('cfgStatus').getAttribute('aria-checked'), $('cfgUpdate').getAttribute('aria-checked')];
    const first = sw();
    answer('/api/computer', (q) => q.method === 'POST'
      ? { status: 200, body: { status_page: true, auto_update: true } }
      : { status: 200, body: { status_page: false, auto_update: true } });
    $('cfgStatus').click(); await advance(10);
    const after = sw();
    answer('/api/computer', () => ({ status: 500, body: { why: 'This computer could not save that setting.' } }));
    $('cfgUpdate').click(); await advance(10);
    return { first, after, kept: sw(), msg: $('k-msg').textContent,
             posts: """ + _POSTS + """.map(q => q.body) };
    """, _live(), search="?panel=board")
    assert r["first"] == ["false", "true"] and r["after"] == ["true", "true"]
    assert r["kept"] == ["true", "true"]
    assert r["posts"] == [{"status_page": True}, {"auto_update": False}]
    assert r["msg"] == "This computer could not save that setting."


def test_refresh_row_is_live_and_doze_is_disabled_with_their_sentences():
    r = builder_page.run("""
    await advance(300);
    const row = (id) => [$(id).disabled, $(id).getAttribute('aria-checked'), $($(id).getAttribute('aria-describedby')).textContent];
    return { refresh: row('cfgRefresh'), doze: row('cfgDoze'),
             posts: """ + _POSTS + """.length };
    """, _live(), search="?panel=board")
    # Keep figures fresh is live since develop's usage refresh merged:
    # the usage_refresh key of /api/computer. Doze still waits.
    assert r["refresh"] == [False, "false", "Runs Claude Code's own /usage about every 10 minutes while you're at the computer, and soon after each Claude Code turn ends. Sends no messages and uses no quota."]
    assert r["doze"] == [True, "false", "Dims the board after 4 hours with nothing running"]
    assert r["posts"] == 0


def test_the_boards_current_pref_is_marked_at_load():
    r = builder_page.run("""
    await advance(300);
    return { b: document.querySelectorAll('[data-b]').map(x => x.getAttribute('aria-pressed')),
             src: document.querySelectorAll('[data-src]').map(x => x.getAttribute('aria-pressed')),
             cards: document.querySelectorAll('.vw').map(x => x.getAttribute('aria-pressed')),
             posts: """ + _POSTS + """.length };
    """, _live(**{"/api/device": {"status": 200, "body": {
        "id": "ab12", "fw": "1.5.0", "app": "1.5.0", "pref": {
            "provider": "codex", "focus": 1, "bright": 60, "view": 0}}}}))
    assert r["b"] == ["false", "false", "true", "false", "false"]
    assert r["src"] == ["false", "true"]
    assert r["cards"][1] == "true" and r["posts"] == 0


def test_a_newer_size_check_aborts_the_older_and_prefs_wait_for_a_logo_send():
    r = builder_page.run(_PICK + """
    await pick('mark.png', 'image/png', """ + _PNG + """);
    const fits = document.querySelectorAll('#lScale button');
    fits[1].click(); await advance(300);
    fits[2].click(); await advance(10);
    const aborted = requests.filter(q => q.path === '/api/logo?check=1' && q.limited).length;
    await advance(400);
    answer('/api/logo', () => 'hold');
    $('lSend').click(); await advance(10);
    document.querySelectorAll('[data-b]')[1].click(); await advance(10);
    return { aborted, msg: $('b-msg').textContent,
             prefs: requests.filter(q => q.path === '/api/pref').length };
    """, _live(**{"/api/logo?check=1": {"status": 200, "body": {"bytes": 2048}}}))
    assert r["aborted"] >= 2
    assert r["msg"] == "Wait for the logo to finish." and r["prefs"] == 0


def test_done_with_a_draft_nothing_was_saved_says_the_plain_line():
    r = builder_page.run("""
    await advance(300);
    pick('c-high', '#ff0000'); await advance(10);
    $('done').click(); await advance(10);
    return { keep: $('notice-keep-text').textContent };
    """, _live())
    assert r["keep"] == "Your changes here are not saved. Copy the share code to keep them."


# --- settings page fixes: pips on the drawing, Clear a chosen logo, scan spinner

def test_the_board_drawing_has_a_running_finished_and_stuck_pip_in_theme_colours():
    r = builder_page.run("""
    await advance(10);
    const pips = () => $('scr').children.filter(n => n.className === 'pip')
        .map(n => [+n.attrs.cx, +n.attrs.cy, +n.attrs.r, n.attrs.fill]);
    const first = pips();
    preset('Ocean'); await advance(10);
    return { first, second: pips(),
             legend: !!$('pipkey') };
    """, SAVED_DARK)
    first, second = r["first"], r["second"]
    # usage_layout.h: 8 px pips, 11 px apart from x 10, centred on y 14.
    assert [p[:3] for p in first] == [[14, 14, 4], [25, 14, 4], [36, 14, 4]]
    assert len({p[3] for p in first}) == 3                   # green, amber, red: three tones
    assert second[0][3] != first[0][3]                      # a new theme recolours them
    assert r["legend"] is False         # no word key beside the drawing, only the pips


def test_clear_drops_a_chosen_logo_without_touching_the_board():
    r = builder_page.run(_PICK + """
    await pick('mark.png', 'image/png', """ + _PNG + """);
    const had = [$('logoOn').hidden, $('logoOn').getAttribute('hidden')];
    const before = requests.length;
    $('lClear').click(); await advance(10);
    // The chosen image must really be gone: Send does nothing, and the name
    // is not left behind for the next paint.
    $('lSend').click(); await advance(10);
    return { had, on: $('logoOn').getAttribute('hidden'), empty: $('logoEmpty').getAttribute('hidden'),
             tag: $('lClear').tagName, name: $('lName').textContent,
             sends: requests.slice(before).filter(x => x.method === 'POST' && x.path === '/api/logo').length,
             removes: requests.slice(before).filter(x => x.path === '/api/logo/remove').length };
    """, _live(**{"/api/logo?check=1": {"status": 200, "body": {"bytes": 51200}}}))
    assert r["had"][1] is None and r["tag"] == "BUTTON"
    assert r["on"] == "" and r["empty"] is None and r["removes"] == 0
    assert r["sends"] == 0


def test_the_scan_shows_a_spinner_until_the_list_arrives():
    r = builder_page.run("""
    await advance(300);
    const h = hold(); answer('/api/wifi/scan', () => h.p);
    $('c-move').click(); await advance(10);
    const during = [$('c-scanning').getAttribute('hidden'), $('c-nets').getAttribute('aria-busy'), $('c-scanning').textContent];
    h.release({ status: 200, body: { nets: [] } }); await advance(10);
    return { during, after: [$('c-scanning').getAttribute('hidden'), $('c-nets').getAttribute('aria-busy')] };
    """, _wifi(nets=NETS), search="?panel=connect")
    assert r["during"] == [None, "true", "Looking for networks…"]
    assert r["after"] == ["", None]


def test_the_scan_spinner_goes_when_the_scan_fails():
    r = builder_page.run("""
    await advance(300);
    const h = hold(); answer('/api/wifi/scan', () => h.p);
    $('c-move').click(); await advance(10);
    const during = [$('c-scanning').getAttribute('hidden'), $('c-nets').getAttribute('aria-busy')];
    h.release({ status: 500, body: { why: 'The board did not answer.' } }); await advance(10);
    return { during, after: [$('c-scanning').getAttribute('hidden'), $('c-nets').getAttribute('aria-busy')],
             msg: $('c-msg').textContent };
    """, _wifi(scan={"status": 500, "body": {"why": "The board did not answer."}}), search="?panel=connect")
    # Shown while it waited, gone when it failed, and the reason on the page.
    assert r["during"] == [None, "true"]
    assert r["after"] == ["", None]
    assert "The board did not answer." in r["msg"]


def test_the_spinner_stops_for_reduced_motion_and_is_a_live_region():
    assert re.search(r'id="c-scanning" role="status" aria-live="polite"', theme_server.page())
    css = _css()
    assert "@keyframes spin" in css and "animation: spin" in css
    assert "animation: none !important" in re.search(
        r"@media \(prefers-reduced-motion: reduce\)\s*\{(.*?)\}\s*\}", css, re.S).group(1)


def _on_board(**more):
    return _live(**{"/api/device": {"status": 200, "body": {
        "id": "ab12", "fw": "1.5.0", "app": "1.5.0",
        "logo": {"present": 1, "bytes": 2048, "frames": 1}}}, **more})


def test_the_page_has_no_session_legend_words():
    html = (Path(__file__).resolve().parents[2] / "pc" / "theme_builder.html").read_text()
    assert "pipkey" not in html
    assert "<li><i></i>" not in html


def test_the_board_logo_shows_in_the_editor_and_on_the_start_up_screen():
    r = builder_page.run("""
    await advance(300);
    document.querySelectorAll('[data-panel]')[0].click();
    $('tLogo-t').click(); await advance(10);
    return { imgs: $('lBoardThumb').querySelectorAll('img').length,
             text: $('lBoardText').textContent, title: $('heroTitle').textContent,
             asked: requests.filter(q => q.path === '/api/logo/preview').length };
    """, _on_board(**{"/api/logo/preview": {"status": 200, "body": {}}}))
    assert r["imgs"] == 1 and r["asked"] == 1
    assert r["text"] == "The logo on the board."
    assert "start-up screen with your logo" in r["title"]


def test_a_logo_without_a_matching_copy_says_there_is_no_preview():
    r = builder_page.run("""
    await advance(300);
    document.querySelectorAll('[data-panel]')[0].click();
    $('tLogo-t').click(); await advance(10);
    return { imgs: $('lBoardThumb').querySelectorAll('img').length,
             text: $('lBoardText').textContent, hidden: $('lHave').getAttribute('hidden') };
    """, _on_board(**{"/api/logo/preview": {"status": 404, "body": {}}}))
    assert r["imgs"] == 0 and r["hidden"] is None
    assert "no preview of it on this computer" in r["text"]
    assert "another computer" not in r["text"]


def test_the_remove_confirm_sits_below_the_logo_note_not_beside_it():
    # The confirm is inserted into the .lhave flex row; unwrapped it took a
    # share of the row and squeezed the note to one word per line.
    html = (Path(__file__).resolve().parents[2] / "pc" / "theme_builder.html").read_text()
    assert re.search(r"\.lhave \{[^}]*flex-wrap: wrap", html)
    assert re.search(r"\.lhave \.confirm \{ flex: 1 0 100%", html)


# --- PR 9 review: a failed load says so; a changed logo is not left on show

def test_a_failed_computer_or_device_load_says_why_not_defaults():
    r = builder_page.run("""
    await advance(300);
    return { k: $('k-msg').textContent, b: $('b-msg').textContent,
             kc: $('k-msg').className, bc: $('b-msg').className };
    """, _live(**{"/api/computer": {"status": 500, "body": {
        "why": "This computer's settings file could not be read."}},
        "/api/device": {"status": 500, "body": {}}}), search="?panel=board")
    assert r["k"] == "This computer's settings file could not be read."
    assert r["b"] == "The app did not answer." and "bad" in r["kc"] + r["bc"]


def test_switches_ignore_taps_until_a_computer_load_succeeds():
    # M3: a failed /api/computer left the switches in their HTML defaults and
    # a tap posted the inverse of the owner's real value.
    r = builder_page.run("""
    await advance(300);
    const before = $('cfgStatus').getAttribute('aria-checked');
    $('cfgStatus').click(); await advance(10);
    return { before, posts: """ + _POSTS + """.length };
    """, _live(**{"/api/computer": {"status": 500, "body": {}}}),
        search="?panel=board")
    assert r["posts"] == 0


def test_a_load_error_goes_when_a_later_load_succeeds():
    # M4: the first /api/device timed out; coming back to the tab painted the
    # device but b-msg still said the app did not answer.
    r = builder_page.run("""
    await advance(300);
    const had = $('b-msg').textContent;
    answer('/api/device', () => ({ status: 200, body: { fw: '1.5.0', app: '1.5.0' } }));
    """ + _SEE_AGAIN + """
    return { had, now: $('b-msg').textContent };
    """, _live(**{"/api/device": {"status": 500, "body": {}}}),
        search="?panel=board")
    assert r["had"] == "The app did not answer." and r["now"] == ""


_SEE_AGAIN = """
    document.hidden = false;
    (document.listeners.visibilitychange || []).forEach(f => f()); await advance(10);
"""


def test_a_logo_removed_elsewhere_clears_the_preview():
    r = builder_page.run("""
    await advance(300);
    const had = $('lHave').getAttribute('hidden');
    answer('/api/device', () => ({ status: 200, body: { fw: '1.5.0', app: '1.5.0',
                                   logo: { present: 0 } } }));
    """ + _SEE_AGAIN + """
    return { had, now: $('lHave').getAttribute('hidden'),
             imgs: $('lBoardThumb').querySelectorAll('img').length };
    """, _on_board(**{"/api/logo/preview": {"status": 200, "body": {}}}))
    assert r["had"] is None and r["now"] == "" and r["imgs"] == 0


def test_a_logo_changed_elsewhere_refetches_the_preview():
    r = builder_page.run("""
    await advance(300);
    const asks = () => requests.filter(q => q.path === '/api/logo/preview').length;
    const first = asks();
    answer('/api/device', () => ({ status: 200, body: { fw: '1.5.0', app: '1.5.0',
                                   logo: { present: 1, bytes: 4096, frames: 1 } } }));
    """ + _SEE_AGAIN + """
    const second = asks();
    """ + _SEE_AGAIN + """
    return { first, second, third: asks() };
    """, _on_board(**{"/api/logo/preview": {"status": 200, "body": {}}}))
    # Refetched when the size changed, not again when it did not.
    assert (r["first"], r["second"], r["third"]) == (1, 2, 2)
