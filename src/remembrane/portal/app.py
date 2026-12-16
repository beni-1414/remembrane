"""The portal ("My Remembrane") and the welcome site (docs/PORTAL.md, docs/ACCOUNTS.md), on the store.

Server-rendered pages, one Starlette app. Looking is done by clicking; every change goes through a confirmation page.
Nothing past the welcome site is visible without signing in. The only model call is saving a Record Keeper
check-in, which goes through capture like any conversation (checkin.py).
"""

from __future__ import annotations

import datetime as dt
import html
import json
import secrets
import threading
from pathlib import Path
from urllib.parse import quote

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from remembrane import policy as policy_mod
from remembrane import render, server, vocab
from remembrane import checkin as checkin_mod
from remembrane import status as status_mod
from remembrane.portal import logic, words
from remembrane.portal.accounts import DELEGATION, Accounts

STATIC = Path(__file__).parent / "static"
SKILL = Path(__file__).parent.parent / "skill" / "SKILL.md"   # the skill for the person's own agent, served at /skill.md
COOKIE = "rm_session"
e = html.escape


# --- shared pieces -----------------------------------------------------------------------------------------------------
NAV = (("home", "Home", "/home"), ("health", "My health", "/health"), ("agents", "Agents", "/agents"),
       ("policies", "Policies", "/policies"), ("preview", "Preview", "/preview"), ("audit", "Audit trail", "/audit"),
       ("inbox", "Inbox", "/inbox"), ("approvals", "Approvals", "/approvals"), ("delegation", "Delegation", "/delegation"),
       ("sources", "Sources", "/sources"))


def _head(title: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>{e(title)} · Remembrane</title>'
            f'<link rel="stylesheet" href="/static/portal.css"></head>')


KEEPER_ICON = ('<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path fill="none" stroke="currentColor" '
               'stroke-width="1.8" stroke-linejoin="round" d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 '
               '1-2.5 2.5H10l-4.5 4v-4h0A1.5 1.5 0 0 1 4 14.5z"/></svg>')
# the panel's open/closed state is applied before the page paints, so it doesn't flicker open or shut
KEEPER_STATE = ("<script>try{if(localStorage.getItem('rm-keeper')==='open'||location.hash==='#checkin')"
                "document.documentElement.classList.add('keeper-open')}catch(e){}</script>")


def layout(title: str, body: str, *, on: str = "", who: str | None = None, counts: dict | None = None,
           keeper: str = "", waiting: int = 0) -> HTMLResponse:
    counts = counts or {}
    nav = "".join(f'<a href="{href}" data-testid="nav-{key}" class="{"on" if key == on else ""}">{label}'
                  + (f' <span class="badge">{counts[key]}</span>' if counts.get(key) else "") + "</a>"
                  for key, label, href in NAV)
    return HTMLResponse(
        _head(title) + '<body>' + (KEEPER_STATE if keeper else "") + '<header class="top"><a class="brand" '
        'href="/home"><span class="logo"></span>Remembrane</a><span class="who">'
        + (f"Signed in as <b>{e(who)}</b>" if who else "") + '</span><div class="push top-actions">'
        + (f'<button class="kp-toggle" id="keeper-toggle" type="button" aria-label="Record Keeper" '
           f'aria-controls="keeper" title="Record Keeper" data-testid="keeper-toggle">{KEEPER_ICON}'
           + ('<span class="kp-dot" aria-hidden="true"></span>' if waiting else "") + '</button>' if keeper else "")
        + '<form method="post" action="/signout"><button class="ghost" data-testid="signout">Sign out'
        f'</button></form></div></header><div class="shell"><nav class="nav">{nav}'
        '<p class="nav-note">Remembrane holds health information. It gives no medical advice.</p></nav>'
        f'<main class="main" data-testid="page-{on or "page"}">{body}</main>{keeper}</div>'
        + (CHECKIN_JS if keeper else "") + '</body></html>')


def public(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(_head(title) + '<body class="public"><header class="top"><a class="brand" href="/">'
                        '<span class="logo"></span>Remembrane</a><a class="push" href="/signin">Sign in</a></header>'
                        f'<main class="welcome">{body}</main><footer class="foot">Research prototype. Not a medical '
                        'device: Remembrane does not diagnose, treat or give medical advice.</footer></body></html>')


def chip(text: str, tone: str = "") -> str:
    return f'<span class="chip {tone}">{e(text)}</span>'


STATUS_TONE = {"active": "ok", "planned": "info", "status unknown": "warn", "contested": "warn", "resolved": "", "stopped": "",
               "absent": "", "recorded": ""}


def status_chip(status: str) -> str:
    return chip(words.STATUS.get(status, status), STATUS_TONE.get(status, ""))


def when(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        t = dt.datetime.fromisoformat(iso)
        return f"{t.day} {t.strftime('%b %Y, %H:%M')}"
    except ValueError:
        return render.day(iso)


def confirm_page(title: str, what: str, action: str, fields: dict, back: str, **kw) -> HTMLResponse:
    hidden = "".join(f'<input type="hidden" name="{e(k)}" value="{e(str(v))}">' for k, v in fields.items())
    return layout(title, f'<h1>{e(title)}</h1><div class="card confirm">{what}<form method="post" action="{e(action)}">'
                  f'{hidden}<input type="hidden" name="confirm" value="1"><div class="actions">'
                  f'<button class="primary" data-testid="confirm">Confirm</button><a class="button" href="{e(back)}">'
                  'Cancel</a></div></form></div>', **kw)


def _gate():
    from remembrane.gate import Gate
    return Gate(run_id="portal")


# The check-in as a chat: one question at a time, each answered or skipped; without scripts every question shows at
# once and the form works the same.
CHECKIN_JS = """<script>
(function () {
  var root = document.documentElement, panel = document.getElementById('keeper');
  var dataEl = document.getElementById('checkin-data');
  if (!panel || !dataEl) return;
  var data = JSON.parse(dataEl.textContent), qs = data.questions, answers = [], at = 0, started = false;
  var phase = 'new', shown = -1, KEY = 'rm-keeper-chat:' + data.who;
  var log = document.getElementById('chat-log'), quick = document.getElementById('chat-quick');
  var form = document.getElementById('chat-compose'), input = document.getElementById('chat-input');
  var send = form.querySelector('button');

  // --- open and close ---------------------------------------------------------------------------------------------
  function remember(open) { try { localStorage.setItem('rm-keeper', open ? 'open' : 'closed'); } catch (e) {} }
  function setOpen(open) {
    root.classList.toggle('keeper-open', open); remember(open);
    document.getElementById('keeper-toggle').setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) { start(); if (!input.disabled) input.focus({preventScroll: true}); }
  }
  document.getElementById('keeper-toggle').onclick = function () { setOpen(!root.classList.contains('keeper-open')); };
  panel.querySelector('.kp-close').onclick = function () { setOpen(false); };
  document.querySelectorAll('[data-open-keeper]').forEach(function (a) {
    a.addEventListener('click', function (ev) { ev.preventDefault(); setOpen(true); });
  });
  document.addEventListener('keydown', function (ev) {
    if (ev.key === 'Escape' && root.classList.contains('keeper-open') && window.innerWidth < 1000) setOpen(false);
  });

  // --- the conversation ---------------------------------------------------------------------------------------------
  function esc(s) { var d = document.createElement('div'); d.textContent = s; return d.innerHTML; }
  function scroll() { log.scrollTop = log.scrollHeight; }
  function add(who, html, extra) {
    var b = document.createElement('div'); b.className = 'msg ' + who + (extra ? ' ' + extra : '');
    b.innerHTML = html; log.appendChild(b); scroll();
    if (extra !== 'typing') persist();
    return b;
  }
  // the conversation survives moving between pages (this tab only), until a new check-in is started
  function persist() {
    var copy = log.cloneNode(true);
    copy.querySelectorAll('.typing').forEach(function (t) { t.remove(); });
    try { sessionStorage.setItem(KEY, JSON.stringify({qs: qs, answers: answers, at: at, phase: phase, shown: shown,
                                                       log: copy.innerHTML})); } catch (e) {}
  }
  function forget() { try { sessionStorage.removeItem(KEY); } catch (e) {} }
  function restore() {
    var s = null;
    try { s = JSON.parse(sessionStorage.getItem(KEY) || 'null'); } catch (e) {}
    if (!s || !s.log) return false;
    qs = s.qs; answers = s.answers; at = s.at; phase = s.phase; shown = s.shown;
    log.innerHTML = s.log; scroll();
    if (phase === 'asking') {
      if (shown === at) { composer(true); chips([['Skip this one', function () { reply(''); }]]); } else ask();
    } else if (phase === 'saving') {
      phase = 'done';
      add('bot', 'Your answers were sent while you changed pages. <a href="/health">My health</a> shows what changed.');
      dot(false); again();
    } else if (phase === 'failed') {
      chips([['Try again', function () { chips([]); save(); }]]);
    } else if (phase === 'new' && qs.length) {
      ask();
    } else { again(); }
    return true;
  }
  function typing() { return add('bot', '<span class="dots"><i></i><i></i><i></i></span>', 'typing'); }
  function bot(html, wait) {
    return new Promise(function (done) {
      var t = typing();
      setTimeout(function () { t.remove(); add('bot', html); done(); }, wait || 600);
    });
  }
  function chips(list) {
    quick.innerHTML = '';
    list.forEach(function (c) {
      var b = document.createElement('button'); b.type = 'button'; b.className = 'kp-chip'; b.textContent = c[0];
      b.onclick = c[1]; quick.appendChild(b);
    });
  }
  function grow() { input.style.height = 'auto'; input.style.height = Math.min(input.scrollHeight, 160) + 'px'; }
  function composer(on) {
    input.disabled = !on; send.disabled = !on || !input.value.trim();
    input.placeholder = on ? 'Reply to Record Keeper…' : '';
    if (on) input.focus({preventScroll: true});
  }
  function ask() {
    phase = 'asking';
    bot(esc(qs[at].text)).then(function () {
      shown = at; persist(); composer(true); chips([['Skip this one', function () { reply(''); }]]);
    });
  }
  function reply(text) {
    composer(false); chips([]);
    add('me', text ? esc(text) : 'Skipped', text ? '' : 'skipped');
    answers.push({question: qs[at].text, item: qs[at].item, answer: text});
    at += 1;
    if (at < qs.length) ask(); else finish();
  }
  function finish() {
    if (!answers.some(function (a) { return a.answer; })) {
      phase = 'done'; bot('No problem, nothing to save. Talk soon!').then(again); return;
    }
    phase = 'saving';
    bot('Thanks! I’m adding this to your memory now.', 400).then(save);
  }
  function save() {
    var t = typing(), body = new URLSearchParams();
    answers.forEach(function (a, i) { body.append('q' + i, a.question); body.append('i' + i, a.item);
                                      body.append('a' + i, a.answer); });
    phase = 'saving'; persist();
    fetch('/checkin', {method: 'POST', body: body, headers: {'Accept': 'application/json'}, credentials: 'same-origin',
                       keepalive: true})        // finishes even if the person moves to another page
      .then(function (r) { return r.json().then(function (j) { return [r.ok, j]; }); })
      .then(function (res) {
        t.remove();
        if (!res[0]) throw new Error(res[1].error || 'unknown error');
        var j = res[1], mem = document.getElementById('memory');
        if (mem && j.memory_html) mem.innerHTML = j.memory_html;
        var lines = (j.items || []).map(function (it) {
          return '<li><a href="/item/' + encodeURIComponent(it.item) + '">' + esc(it.title) + '</a> <span class="chip ' +
                 it.tone + '">' + esc(it.status) + '</span>' + (it.new ? ' <span class="kp-new">new</span>' : '') + '</li>';
        }).join('');
        add('bot', lines ? 'Done. Here’s what changed in your memory:<ul class="kp-changed" data-testid="checkin-changed">' +
                           lines + '</ul>' + (mem ? '' : '<a href="/health">See it in My health</a>')
                         : 'Done. Your answers didn’t change anything in your memory.');
        phase = 'done';
        add('bot', 'This conversation is saved with your others in <a href="/sources">Sources</a>.');
        dot(false); again();
      })
      .catch(function (err) {
        t.remove();
        phase = 'failed';
        add('bot', 'I couldn’t save that just now (' + esc(err.message) + '). Your answers are kept here.');
        chips([['Try again', function () { chips([]); save(); }]]);
      });
  }
  function dot(on) { var d = document.querySelector('.kp-dot'); if (d && !on) d.remove(); }
  function again() { chips([['Start a new check-in', function () { forget(); location.reload(); }]]); }
  function start() {
    if (started) return; started = true;
    if (restore()) return;
    var hi = 'Hi' + (data.name ? ' ' + esc(data.name) : '') + '!';
    if (!qs.length) { bot(hi + ' Nothing to ask right now: your memory has no loose ends.', 400); return; }
    var topics = qs.map(function (q) { return '<b>' + esc(q.topic) + '</b>'; });
    var list = topics.length > 1 ? topics.slice(0, -1).join(', ') + ' and ' + topics[topics.length - 1] : topics[0];
    bot(hi + ' I have ' + (qs.length === 1 ? 'one quick question' : qs.length + ' quick questions') +
        ' to keep your memory up to date, about ' + list + '. Answer in your own words, or skip any.', 450).then(ask);
  }
  input.addEventListener('input', function () { grow(); send.disabled = input.disabled || !input.value.trim(); });
  input.addEventListener('keydown', function (ev) {
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); form.requestSubmit(); }
  });
  form.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var v = input.value.trim(); if (!v || input.disabled) return;
    input.value = ''; grow(); reply(v);
  });
  if (root.classList.contains('keeper-open')) setOpen(true);
})();
</script>"""


# --- the app ----------------------------------------------------------------------------------------------------------
class Portal:
    def __init__(self, store, today: str | None = None, demo: bool = False):
        self.store = store
        self.accounts = Accounts(store)
        self._today = today
        self.demo = demo
        self.lock = threading.Lock()

    def today(self) -> str:
        return self._today or dt.date.today().isoformat()

    # who is signed in --------------------------------------------------------------------------------------------
    def person(self, request: Request) -> str | None:
        return self.accounts.session(request.cookies.get(COOKIE))

    def counts(self, person: str) -> dict:
        n_notices = self.store.db.execute("SELECT COUNT(*) FROM notices WHERE person = ? AND acknowledged IS NULL",
                                          (person,)).fetchone()[0]
        n_approvals = self.store.db.execute("SELECT COUNT(*) FROM approval_requests WHERE person = ? AND "
                                            "status = 'pending'", (person,)).fetchone()[0]
        return {"inbox": n_notices, "approvals": n_approvals}

    def page(self, person: str, title: str, body: str, on: str) -> HTMLResponse:
        acc = self.accounts.account(person) or {}
        qs = checkin_mod.questions(self.store, person, self.today())
        return layout(title, body, on=on, who=acc.get("name") or person, counts=self.counts(person),
                      keeper=self.keeper(person, acc, qs), waiting=len(qs))

    def keeper(self, person: str, acc: dict, qs: list[dict]) -> str:
        """The Record Keeper: a chat docked on the right of every page, opened from the header (docs/PORTAL.md)."""
        name = (acc.get("name") or "").split(" ")[0]
        data = json.dumps({"name": name, "who": person, "questions": qs}).replace("</", "<\\/")
        fallback = "".join(                      # without scripts: the same questions as a plain form
            f'<p>{e(q["text"])}</p><input type="hidden" name="q{i}" value="{e(q["text"])}"><input type="hidden" '
            f'name="i{i}" value="{e(q["item"])}"><textarea name="a{i}" rows="2"></textarea>' for i, q in enumerate(qs))
        return ('<aside class="keeper" id="keeper" aria-label="Record Keeper" data-testid="checkin">'
                '<div class="kp-head"><div><div class="kp-title">Record Keeper</div><div class="kp-sub">Keeps your '
                'memory up to date. No medical advice.</div></div><button class="kp-close" type="button" '
                'aria-label="Close Record Keeper" data-testid="keeper-close">'
                '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path stroke="currentColor" '
                'stroke-width="2" stroke-linecap="round" d="M6 6l12 12M18 6 6 18"/></svg></button></div>'
                '<div class="kp-log" id="chat-log" aria-live="polite" data-testid="chat-log"></div>'
                '<div class="kp-bottom"><div class="kp-quick" id="chat-quick"></div>'
                '<form class="kp-compose" id="chat-compose" autocomplete="off"><textarea id="chat-input" rows="1" '
                'placeholder="Reply to Record Keeper…" aria-label="Your reply" disabled data-testid="chat-input">'
                '</textarea><button class="kp-send" aria-label="Send" disabled data-testid="chat-send">'
                '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="none" '
                'stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" '
                'd="M12 19V5M5.5 11.5 12 5l6.5 6.5"/></svg></button></form>'
                '</div>'
                f'<script type="application/json" id="checkin-data">{data}</script>'
                + (f'<noscript><form method="post" action="/checkin" class="kp-fallback">{fallback}<button '
                   'class="primary">Save to my memory</button></form></noscript>' if qs else "")
                + '</aside>')


def build(store, today: str | None = None, demo: bool = False, public_url: str | None = None) -> Starlette:
    """The welcome site, the portal and the agent API (under /api), all on one store. `public_url` is the address
    people and agents reach this server at, when it is behind a proxy; otherwise each request's own address is used."""
    P = Portal(store, today, demo)
    public_url = public_url.rstrip("/") if public_url else None
    server.use_store(store)
    server.set_public_url(public_url)

    def signed_in(fn):
        async def run(request: Request):
            person = P.person(request)
            if not person:
                return RedirectResponse("/signin?next=" + quote(str(request.url.path)), status_code=303)
            form = dict(await request.form()) if request.method == "POST" else {}
            with P.lock:
                return fn(request, person, form)
        return run

    # --- welcome site ----------------------------------------------------------------------------------------------
    async def welcome(request):
        return public("A health memory for the agentic web", """
<section class="hero" data-testid="welcome">
  <h1>A health memory for the agentic web</h1>
  <p class="lede">More and more of your health lives in conversations: with your own assistant, a pharmacy's bot,
  a clinic's intake agent, a coaching app. Remembrane gathers that scattered signal, together with your clinical
  record, into one structured memory you own. When an agent needs health context, Remembrane shares a scoped slice,
  decided by code under your policies, not by a model's judgment. Every disclosure is recorded, so you can see who
  saw what, under which rules.</p>
  <div class="starts">
    <a class="start" href="/signup" data-testid="start-person"><b>I'm setting this up myself</b>
      <span>Create an account, connect your personal agent, choose your policies.</span></a>
    <a class="start" href="/for-agents.md" data-testid="start-agent"><b>For agents</b>
      <span>A page written for agents: set up an account for your person and hand over the claim link.</span></a>
  </div>
</section>
<section class="how">
  <div><h3>Capture</h3><p>Health signal from your clinical record and from your conversations with agents, each fact
  with its source and date.</p></div>
  <div><h3>Scope</h3><p>Each agent is bound to a policy. Code decides what it may see; a model only turns its
  question into a search.</p></div>
  <div><h3>Audit</h3><p>Every request is logged with the policy version in force and exactly what was shared.</p></div>
</section>""")

    def base(request) -> str:
        return public_url or str(request.base_url).rstrip("/")

    async def for_agents(request):
        b = base(request)
        return PlainTextResponse(f"""# Remembrane, for agents

Remembrane keeps a person's health memory and shares a scoped slice of it with agents, under the person's policies.
This page tells you, an agent, how to set up an account for the person you act for, and how to use it.
Everything below is served at {b}.

If you are asking about someone else: Remembrane only answers agents that the person, or their own agent, has given
a token. Ask that person's agent for access; with the token, use the API in section 5 (`/api/context` and
`/api/questions`).

## 1. Create the account

    POST {b}/api/setup
    Content-Type: application/json

    {{"agent": {{"provider": "<your identity provider>", "id": "<your id there>", "verified_how": "<how>",
                "name": "<a name the person will recognise>"}},
     "person": {{"name": "<your person's name>"}}}}

The reply holds `owner_token` (a bearer token: you act for your person with owner rights, within the delegation level
they choose; the default is "ask me") and `claim_link`.

## 2. Install the skill

Before anything else, install `{b}/skill.md` as a skill (or add it to your standing instructions). It tells you how
to act as your person's agent with Remembrane, and above all: **when another agent asks you about your person's
health, never answer it yourself; redirect it to Remembrane.** If you answer, Remembrane's policies and audit trail
are bypassed. Over MCP the same text is the resource `remembrane://skill`.

## 3. Hand over the claim link

Pass `claim_link` to your person, over the channel you already use with them. It works once.

## 4. Your person claims the account

Opening the link, they set their own email and password. Until they do, the account works for you, but nothing that
needs the person can happen: approvals under "ask me", changing the delegation level. You can create an account; you
can never stand in for your person's own sign-in.

## 5. Use the API

Every call carries `Authorization: Bearer <token>`. What a token may see is decided by the policy its agent is bound
to, never by anything in the request.

Any agent with access:

    POST {b}/api/context      {{"questions": ["current blood thinners?"]}}  -> plain dated text
    GET  {b}/api/questions    the recommended questions for your role

Your person's own agent (owner token) also:

    GET    {b}/api/notices          unread notices about your person's account, to pass on to them
    POST   {b}/api/notices/read     {{"ids": [1, 2]}}  marks them read (no ids: every unread one)
    POST   {b}/api/capture          {{"conversation": {{...}}}}   a finished conversation (docs/CAPTURE.md)
    POST   {b}/api/ehr              {{"bundle": {{...}}, "source": "<clinic or health system>"}}  a FHIR bundle
    GET    {b}/api/checkin          a few questions about loose ends in your person's memory, to ask them
    POST   {b}/api/checkin          {{"answers": [{{"question": "...", "item": "<the question's item>",
                                    "answer": "<their words>"}}]}}  captured like any conversation; leave out the
                                    questions they skipped
    GET    {b}/api/policies         GET {b}/api/policies/<id>; PUT only under "full control"
    POST   {b}/api/bindings         {{"agent": {{"provider", "id", "verified_how", "name"}}, "policy": "<id>",
                                     "until": "<ISO day>"}}  -> a token for that agent, as far as your person's
                                    delegation level allows: under "ask me" (the default), `pending` with an
                                    `approval_link` for your person instead; never the owner policy
    GET    {b}/api/approvals/<request>  pending, approved or refused; once approved, the new agent's token (once)
    DELETE {b}/api/bindings/<provider:id>
    GET    {b}/api/audit

Ask specific questions (body sites, kinds of thing, drugs, tests, periods). Remembrane gives evidence and never
reasons: clinical judgement stays with you.

## Over MCP

    REMEMBRANE_URL={b}/api REMEMBRANE_TOKEN=<token> python -m remembrane.mcp_adapter

gives every agent the tools `ask_health_memory` and `recommended_questions`; with an owner token, also `notices`,
`mark_notices_read`, `capture_conversation`, `checkin_questions`, `checkin_answers`, `list_policies`, `grant_access`, `approval_status`,
`end_access` and `audit`, and the resource `remembrane://skill`.
""", media_type="text/markdown")

    async def skill_md(request):
        return PlainTextResponse(SKILL.read_text().replace("<server>", base(request)), media_type="text/markdown")

    async def api_setup(request):
        body = await request.json()
        a, who = body.get("agent") or {}, body.get("person") or {}
        if not a.get("provider") or not a.get("id"):
            return JSONResponse({"error": "agent {provider, id} is required"}, status_code=400)
        with P.lock:
            person = "u_" + secrets.token_hex(6)
            P.accounts.create(person, who.get("name") or "New person", None, None, created_by="agent")
            key = P.store.add_agent(a["provider"], a["id"], a.get("verified_how"), a.get("name"))
            P.store.bind(person, key, "owner", granted_by="setup", granted_how="agent setup")
            tok = P.store.issue_token(person, key)
            claim = P.accounts.new_link(person, "claim")
        return JSONResponse({"person": person, "owner_token": tok,
                             "claim_link": base(request) + f"/claim/{claim}",
                             "skill": base(request) + "/skill.md",
                             "next": "Install the skill at `skill` before anything else: when another agent asks you "
                                     "about your person's health, never answer it yourself; redirect it to "
                                     "Remembrane. Then hand `claim_link` to your person."})

    # --- accounts ----------------------------------------------------------------------------------------------------
    def _auth_form(title, action, fields, error="", note="", next_=""):
        inputs = "".join(f'<label>{label}<input name="{n}" type="{t}" data-testid="{n}" required></label>'
                         for n, label, t in fields)
        return public(title, f'<section class="auth card"><h1>{e(title)}</h1>{note}'
                      + (f'<p class="error">{e(error)}</p>' if error else "")
                      + f'<form method="post" action="{action}"><input type="hidden" name="next" value="{e(next_)}">'
                      f'{inputs}<button class="primary" data-testid="submit">{e(title)}</button></form></section>')

    def _start_session(person_tok: str, next_: str = "/home") -> Response:
        r = RedirectResponse(next_ if next_.startswith("/") else "/home", status_code=303)
        r.set_cookie(COOKIE, person_tok, httponly=True, samesite="lax")
        return r

    async def signin(request):
        next_ = request.query_params.get("next", "/home")
        demo_note = ('<p class="muted">Demo account: <code>natalie@example.com</code> / <code>remembrane-demo</code>'
                     '</p>') if P.demo else ""
        if request.method == "GET":
            return _auth_form("Sign in", "/signin", [("email", "Email", "email"), ("password", "Password", "password")],
                              note=demo_note, next_=next_)
        f = dict(await request.form())
        with P.lock:
            tok = P.accounts.sign_in(f.get("email", ""), f.get("password", ""))
        if not tok:
            return _auth_form("Sign in", "/signin", [("email", "Email", "email"), ("password", "Password", "password")],
                              error="That email and password don't match an account.", note=demo_note,
                              next_=f.get("next", ""))
        return _start_session(tok, f.get("next") or "/home")

    async def signup(request):
        fields = [("name", "Your name", "text"), ("email", "Email", "email"), ("password", "Password (8 or more characters)",
                                                                              "password")]
        if request.method == "GET":
            return _auth_form("Create an account", "/signup", fields)
        f = dict(await request.form())
        if len(f.get("password", "")) < 8:
            return _auth_form("Create an account", "/signup", fields, error="Choose a password of at least 8 characters.")
        try:
            with P.lock:
                person = "u_" + secrets.token_hex(6)
                P.accounts.create(person, f.get("name", "").strip() or "Me", f.get("email", ""), f["password"])
                tok = P.accounts.sign_in(f["email"], f["password"])
        except ValueError as err:
            return _auth_form("Create an account", "/signup", fields, error=str(err))
        return _start_session(tok, "/home")

    async def signout(request):
        P.accounts.sign_out(request.cookies.get(COOKIE))
        r = RedirectResponse("/", status_code=303)
        r.delete_cookie(COOKIE)
        return r

    async def claim(request):
        tok = request.path_params["tok"]
        fields = [("email", "Email", "email"), ("password", "Password (8 or more characters)", "password")]
        if request.method == "GET":
            if not P.accounts.link(tok, "claim"):
                return public("Claim link", '<section class="auth card"><h1>This link has expired</h1><p>It was used '
                              'already, or it is not valid.</p></section>')
            return _auth_form("Claim your account", f"/claim/{e(tok)}", fields,
                              note="<p>Your agent set up Remembrane for you. Set your own sign-in to take charge.</p>")
        f = dict(await request.form())
        try:
            with P.lock:
                P.accounts.claim(tok, f.get("email", ""), f.get("password", ""))
                stok = P.accounts.sign_in(f["email"], f["password"])
        except ValueError as err:
            return _auth_form("Claim your account", f"/claim/{e(tok)}", fields, error=str(err))
        return _start_session(stok, "/home")

    # --- home ----------------------------------------------------------------------------------------------------
    @signed_in
    def home(request, person, form):
        c = P.counts(person)
        ags = [a for a in logic.agents(P.store, person) if a["active"] and a["policy_class"] != "owner"]
        recent = logic.disclosures(P.store, person)[:5]
        body = (f'<h1>Home</h1><p class="lede">What is waiting for you, who can read your memory now, and what they '
                f'asked recently.</p><div class="grid3">'
                f'<a class="card stat" href="/approvals" data-testid="home-approvals"><b>{c["approvals"]}</b>'
                f'<span>approvals waiting</span></a>'
                f'<a class="card stat" href="/inbox"><b>{c["inbox"]}</b><span>unread notices</span></a>'
                f'<a class="card stat" href="/agents"><b>{len(ags)}</b><span>agents with access</span></a></div>'
                '<div class="card"><h2>Agents with access now</h2><ul class="list">'
                + "".join(f'<li><b>{e(a["display"])}</b> <span class="muted">· {e(a["policy_name"])} '
                          f'v{a["policy_version"]}</span></li>' for a in ags) + '</ul></div>'
                '<div class="card"><h2>Recent activity</h2>' + _disclosure_table(recent) + '</div>'
                '<div class="card"><h2>Check-in</h2><p class="muted">A few quick questions about loose ends in your '
                'memory, from the Record Keeper.</p><a class="button" href="/health#checkin" data-open-keeper '
                'data-testid="home-checkin">Check in</a></div>')
        return P.page(person, "Home", body, "home")

    # --- my health -------------------------------------------------------------------------------------------------
    def _item_rows(rows, fresh=frozenset()):
        return '<table class="items"><tbody>' + "".join(
            ('<tr class="fresh" data-testid="fresh">' if r["id"] in fresh else '<tr>')
            + f'<td><a href="/item/{r["id"]}" data-testid="item-link">{e(r["title"])}</a>'
            + (' <span class="chip ok">updated just now</span>' if r["id"] in fresh else "")
            + f'<div class="muted small">{e(words.KIND.get(r["kind"], r["kind"]))}'
            + (f' · {e(r["relative"])}' if r.get("relative") else "") + '</div></td>'
            f'<td>{status_chip(r["st"].status)}</td><td class="muted small">last news {render.day(r["st"].last_news)}'
            + (f'<br>latest {e(r["st"].latest)}' if r["st"].latest else "") + '</td></tr>' for r in rows) + '</tbody></table>'

    def _memory_html(person, fresh=frozenset()):
        v = logic.health_view(P.store, person, P.today())
        return "".join(f'<div class="card"><h2>{e(title)} <span class="count">{len(rows)}</span></h2>'
                       f'{_item_rows(rows, fresh)}</div>' for title, rows in v["groups"] + v["others"])

    def _health_page(person, fresh=frozenset()):
        body = ('<h1>My health</h1><p class="lede">Everything your memory holds, from your clinical record and your '
                f'conversations. Nothing here is a diagnosis.</p><div id="memory">{_memory_html(person, fresh)}</div>')
        return P.page(person, "My health", body, "health")

    @signed_in
    def health(request, person, form):
        conv_id = request.query_params.get("checkin")      # after a check-in sent without scripts
        fresh = {t["item"] for t in checkin_mod.touched(P.store, person, conv_id)} if conv_id else frozenset()
        return _health_page(person, fresh)

    @signed_in
    def checkin_post(request, person, form):
        """The chat sends its answers here and gets JSON back (what changed, and the memory redrawn); a plain form
        post is redirected back to the page."""
        wants_json = "application/json" in request.headers.get("accept", "")
        answers = [{"question": form.get(f"q{i}", ""), "answer": form.get(f"a{i}", ""), "item": form.get(f"i{i}")}
                   for i in range(checkin_mod.MAX_QUESTIONS * 2) if f"q{i}" in form]
        if not any(a["answer"].strip() for a in answers):
            return JSONResponse({"items": []}) if wants_json else RedirectResponse("/health", status_code=303)
        try:
            out = checkin_mod.run(P.store, person, answers, P.today(), server.llm(), _gate(),
                                  captured_through="portal, signed in")
        except RuntimeError as err:       # no model key on this server, or the provider refused
            if wants_json:
                return JSONResponse({"error": str(err)}, status_code=503)
            return RedirectResponse("/health", status_code=303)
        if not wants_json:
            return RedirectResponse(f"/health?checkin={quote(out['conversation'])}", status_code=303)
        items = []
        for t in out["items"]:
            it = P.store.item(t["item"])
            st = status_mod.derive(it, P.store.mentions(it["id"]), P.today())
            items.append({**t, "status": words.STATUS.get(st.status, st.status), "tone": STATUS_TONE.get(st.status, "")})
        return JSONResponse({"conversation": out["conversation"], "items": items,
                             "memory_html": _memory_html(person, {t["item"] for t in items})})

    @signed_in
    def item(request, person, form):
        it = P.store.item(request.path_params["iid"])
        if not it or it["person"] != person:
            return P.page(person, "Not found", "<h1>Not found</h1>", "health")
        ms = P.store.mentions(it["id"])
        st = status_mod.derive(it, ms, P.today())
        titles = {x["id"]: x["title"] for x in P.store.items(person)}
        apps = {r["id"]: r["source_app"] for r in P.store.db.execute(
            "SELECT id, source_app FROM conversations WHERE person = ?", (person,))}
        groups = {words.group_of(c) for c in it["categories"]} - {None}
        cats = " ".join(chip(words.category(c), "sens" if words.group_of(c) else "") for c in sorted(it["categories"]))
        hist = ""
        for m in reversed(status_mod._ordered(ms)):
            line = render.mention_line(it, m, apps.get(m.get("conversation") or ""), owner=True).strip()
            quotes = [q["quote"] for q in m.get("evidence") or [] if q.get("quote") and q.get("source") != "clinical record"]
            what = line.split(": ", 1)[1].split(" — ")[0] if ": " in line else line
            src = "clinic record" if m["asserted_by"] == "clinician" else "you" + (
                f" ({apps.get(m.get('conversation'))})" if apps.get(m.get("conversation")) else "")
            hist += (f'<tr><td class="nowrap">{e(render._when(m, True))}</td><td>{e(src)}'
                     + (f'<div class="muted small">reporting {e(m["reported_source"])}</div>' if m.get("reported_source")
                        else "") + f'</td><td>{e(what)}</td><td class="words">'
                     + " / ".join(f"“{e(q)}”" for q in quotes) + '</td></tr>')
        edges = [x for x in P.store.edges(person) if it["id"] in (x["from_item"], x["to_item"])]
        links = "".join(f"<li>{e(render.edge_line(x, titles).strip())}</li>" for x in edges) or '<li class="muted">None</li>'
        got = logic.item_recipients(P.store, person, it["id"])
        recips = "".join(f'<li><a href="/audit/{d["id"]}">{e(d["who"])}</a> <span class="muted">· '
                         f'{when(d["at"])}</span></li>' for d in got) or '<li class="muted">No agent has received it.</li>'
        body = (f'<div class="crumbs"><a href="/health">My health</a></div><h1>{e(it["title"])}</h1>'
                f'<p>{status_chip(st.status)} <span class="muted">{e(words.KIND.get(it["kind"], it["kind"]))} · last '
                f'news {render.day(st.last_news)}</span></p><p>{cats}</p>'
                + (f'<p class="note">Sensitive: {e(", ".join(words.GROUP[g] for g in sorted(groups)))}. Agents outside '
                   'clinical care don\'t see it unless you allow it.</p>' if groups else "")
                + '<div class="card"><h2>History</h2><table class="hist"><thead><tr><th>When</th><th>Who said it</th>'
                f'<th>What</th><th>Your own words <span class="muted small">(only you see these)</span></th></tr></thead>'
                f'<tbody>{hist}</tbody></table></div><div class="card"><h2>Links</h2><ul class="list">{links}</ul></div>'
                f'<div class="card"><h2>Which agents received it</h2><ul class="list">{recips}</ul></div>'
                '<div class="card muted small">Removing an item and telling the record keeper what\'s wrong are not in '
                'this build.</div>')
        return P.page(person, it["title"], body, "health")

    # --- agents ----------------------------------------------------------------------------------------------------
    @signed_in
    def agents(request, person, form):
        rows = logic.agents(P.store, person)
        trs = ""
        for a in rows:
            qs = (P.store.policy(person, a["policy"]) or {}).get("questions") or []
            ask = ""
            if P.demo and a["active"] and a["policy_class"] != "owner" and qs:
                opts = "".join(f'<option>{e(q)}</option>' for q in qs)
                ask = (f'<form method="post" action="/agents/ask" class="inline"><input type="hidden" name="agent" '
                       f'value="{e(a["requester"])}"><select name="question" data-testid="ask-q-{e(_slug(a["display"]))}">{opts}</select>'
                       f'<button class="button" data-testid="ask-{e(_slug(a["display"]))}">Send a request as this agent '
                       '(demo)</button></form>')
            end = (f'<form method="post" action="/agents/end" class="inline"><input type="hidden" name="agent" '
                   f'value="{e(a["requester"])}"><button class="button danger">End access</button></form>'
                   if a["active"] else "")
            trs += (f'<tr data-testid="agent-row"><td><b>{e(a["display"])}</b><div class="muted small">'
                    f'{e(a["requester"])}' + (f' · {e(a["verified_how"])}' if a.get("verified_how") else "") + '</div></td>'
                    f'<td><a href="/policies/{e(a["policy"])}">{e(a["policy_name"])}</a> v{a["policy_version"]}</td>'
                    f'<td>{e(a.get("granted_by") or "")}<div class="muted small">{when(a["created_at"])}</div></td>'
                    f'<td>{e(a["until"][:10]) if a.get("until") else "no end date"}</td>'
                    f'<td>{chip("active", "ok") if a["active"] else chip("access ended")}</td><td>{end}{ask}</td></tr>')
        pols = "".join(f'<option value="{e(p)}">{e((P.store.policy(person, p) or {}).get("name") or p)}</option>'
                       for p in logic.own_policies(P.store, person) if p != "owner")
        body = ('<h1>Agents</h1><p class="lede">Every agent with access to your memory, the policy it is under, who '
                'granted it, and until when.</p><div class="card"><table class="agents"><thead><tr><th>Agent</th>'
                '<th>Policy</th><th>Granted by</th><th>Until</th><th>Status</th><th></th></tr></thead>'
                f'<tbody>{trs}</tbody></table></div><div class="card"><h2>Give an agent access</h2>'
                '<form method="post" action="/agents/grant" class="grid-form"><label>Name<input name="name" required>'
                '</label><label>Identity provider<input name="provider" value="nanda" required></label>'
                '<label>Identity<input name="agent_id" required></label>'
                f'<label>Policy<select name="policy">{pols}</select></label><label>For how many days'
                '<input name="days" type="number" value="30" min="1"></label><button class="primary">Give access'
                '</button></form><p class="muted small">You\'ll get a token to give the agent; it is shown only once.'
                '</p></div><div class="card"><h2>Connect your personal agent</h2><p class="muted">The assistant that '
                'acts for you. It gets full access to your memory and, within your <a href="/delegation">delegation '
                'level</a>, can give other agents access.</p><form method="post" action="/agents/connect" '
                'class="grid-form"><label>Name<input name="name" required></label><label>Identity provider<input '
                'name="provider" value="nanda" required></label><label>Identity<input name="agent_id" required>'
                '</label><button class="primary" data-testid="connect-own">Connect</button></form></div>')
        return P.page(person, "Agents", body, "agents")

    @signed_in
    def agents_grant(request, person, form):
        if not form.get("confirm"):
            pol = P.store.policy(person, form.get("policy", "")) or {}
            return confirm_page("Give access", f'<p><b>{e(form.get("name", ""))}</b> ({e(form.get("provider", ""))}:'
                                f'{e(form.get("agent_id", ""))}) will be able to read your memory under '
                                f'<b>{e(pol.get("name", ""))}</b> for {e(form.get("days", "30"))} days.</p>',
                                "/agents/grant", {k: v for k, v in form.items() if k != "confirm"}, "/agents",
                                on="agents", who=_who_name(person), counts=P.counts(person))
        key = P.store.add_agent(form["provider"], form["agent_id"], "added by you in the portal", form.get("name"))
        until = (dt.date.fromisoformat(P.today()) + dt.timedelta(days=int(form.get("days") or 30))).isoformat()
        P.store.bind(person, key, form["policy"], granted_by="you", granted_how="portal, signed in", until=until)
        P.store.add_notice(person, None, "access.granted", {"agent": key, "policy": form["policy"], "until": until})
        tok = P.store.issue_token(person, key)
        return _token_page(request, person, form.get("name") or key, tok, own=False)

    def _token_page(request, person, name, tok, own):
        """The new agent's token, shown once: only its hash is kept, so it can't be shown again."""
        b = base(request)
        if own:
            use = (f'<p>Give your agent these three things. It acts for you with full access to your memory, within the '
                   f'delegation level you chose (<a href="/delegation">Delegation</a>).</p><ol>'
                   f'<li><b>The skill</b>, to install first: <code>{e(b)}/skill.md</code>. It teaches your agent never '
                   'to answer other agents\' questions about your health itself, and to send them to Remembrane '
                   'instead.</li>'
                   f'<li><b>The address</b>: <code>{e(b)}/api</code> (instructions at <code>{e(b)}/for-agents.md</code>).'
                   '</li><li><b>The token</b> below.</li></ol><p class="muted small">Over MCP: '
                   f'<code>REMEMBRANE_URL={e(b)}/api REMEMBRANE_TOKEN=&lt;token&gt; python -m remembrane.mcp_adapter'
                   '</code></p>')
        else:
            use = (f'<p>Give the agent this token and the address <code>{e(b)}/api</code>. It asks its questions with '
                   f'<code>POST {e(b)}/api/context</code>; <code>{e(b)}/for-agents.md</code> explains the rest.</p>')
        body = (f'<div class="crumbs"><a href="/agents">Agents</a></div><h1>Access given to {e(name)}</h1>'
                f'<div class="card">{use}<p><b>Token</b> <span class="muted small">(shown only this once; copy it now)'
                f'</span></p><pre class="token" data-testid="token">{e(tok)}</pre>'
                '<p class="muted small">Lost it? End this agent\'s access and give it again for a new token.</p>'
                '<div class="actions"><a class="button" href="/agents">Done</a></div></div>')
        r = P.page(person, "Access given", body, "agents")
        r.headers["Cache-Control"] = "no-store"
        return r

    @signed_in
    def agents_connect(request, person, form):
        """Connect the person's own agent: owner access, given by the person signed in (docs/IDENTITY.md)."""
        name = form.get("name") or form.get("agent_id", "")
        if not form.get("confirm"):
            return confirm_page("Connect your personal agent", f'<p><b>{e(name)}</b> ({e(form.get("provider", ""))}:'
                                f'{e(form.get("agent_id", ""))}) will act for you: it can read your whole memory, '
                                'send it conversations and run check-ins, and give other agents access as far as your '
                                '<a href="/delegation">delegation level</a> allows. Connect only an agent you trust '
                                'with all of your health.</p>', "/agents/connect",
                                {k: v for k, v in form.items() if k != "confirm"}, "/agents", on="agents",
                                who=_who_name(person), counts=P.counts(person))
        key = P.store.add_agent(form["provider"], form["agent_id"], "connected by you in the portal", form.get("name"))
        P.store.bind(person, key, "owner", granted_by="you", granted_how="portal, signed in")
        P.store.add_notice(person, None, "access.granted", {"agent": key, "policy": "owner"})
        return _token_page(request, person, name, P.store.issue_token(person, key), own=True)

    @signed_in
    def agents_end(request, person, form):
        name = logic.agent_names(P.store).get(form.get("agent", ""), form.get("agent", ""))
        if not form.get("confirm"):
            return confirm_page("End access", f'<p><b>{e(name)}</b> will no longer be able to read your memory. Its '
                                'past requests stay in the audit trail.</p>', "/agents/end", {"agent": form["agent"]},
                                "/agents", on="agents", who=_who_name(person), counts=P.counts(person))
        P.store.revoke(person, form["agent"])
        P.store.db.execute("UPDATE tokens SET revoked = ? WHERE person = ? AND requester = ?",
                           (dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), person, form["agent"]))
        P.store.add_notice(person, None, "access.ended", {"agent": form["agent"]})
        return RedirectResponse("/agents", status_code=303)

    @signed_in
    def agents_ask(request, person, form):
        """Demo only: the agent sends its request, exactly as it would through the API (logged in the audit trail)."""
        if not P.demo:
            return PlainTextResponse("demo only", status_code=404)
        pid = P.store.binding(person, form.get("agent", ""))
        if pid is None:
            return RedirectResponse("/agents", status_code=303)
        logic.ask(P.store, person, pid, form.get("question", ""), P.today(), form["agent"])
        last = P.store.db.execute("SELECT MAX(id) FROM disclosures WHERE person = ?", (person,)).fetchone()[0]
        return RedirectResponse(f"/audit/{last}", status_code=303)

    def _who_name(person):
        return (P.accounts.account(person) or {}).get("name") or person

    # --- policies --------------------------------------------------------------------------------------------------
    @signed_in
    def policies(request, person, form):
        bound = {}
        for a in logic.agents(P.store, person):
            if a["active"]:
                bound.setdefault(a["policy"], []).append(a["display"])
        cards = ""
        for pid in logic.own_policies(P.store, person):
            p = P.store.policy(person, pid)
            if not p:
                continue
            ags = bound.get(pid, [])
            cards += (f'<a class="card policy" href="/policies/{e(pid)}" data-testid="policy-{e(pid)}"><h2>{e(p["name"])}'
                      f' <span class="muted small">v{p["version"]}</span></h2><p class="muted">'
                      f'{e(words.CLASS[p["class"]])}</p><p class="small">'
                      + (f'Used by: {e(", ".join(ags))}' if ags else '<span class="muted">No agent uses it</span>')
                      + '</p></a>')
        body = ('<h1>Policies</h1><p class="lede">The rules for each kind of agent. Every change makes a new version; '
                f'old versions are kept, and the audit trail shows which one was in force.</p><div class="grid2">{cards}</div>')
        return P.page(person, "Policies", body, "policies")

    def _policy_editor(person, pid, p, sel_cats, sel_groups):
        boxes = ""
        for title, prefix in words.SECTIONS + (("Other", ""),):
            cats = [c for c in vocab.CATEGORIES if (c.startswith(prefix) if prefix else
                                                    not any(c.startswith(x) for _, x in words.SECTIONS))
                    and c not in vocab.SENSITIVE_CATEGORIES]
            boxes += f'<fieldset><legend>{title}</legend>' + "".join(
                f'<label class="check"><input type="checkbox" name="cat" value="{c}" '
                f'{"checked" if c in sel_cats else ""}>{e(words.category(c))}</label>' for c in cats) + '</fieldset>'
        groups = ""
        for g in vocab.SENSITIVE_GROUPS:
            note = "" if p["class"] == "non_clinical" else (" (clinical care sees it unless you opt out)"
                                                             if g != "substance_use" else " (needs your consent)")
            groups += (f'<label class="check big"><input type="checkbox" name="group" value="{g}" '
                       f'data-testid="group-{g}" {"checked" if g in sel_groups else ""}><b>{e(words.GROUP[g])}</b> '
                       f'<span class="muted">{e(words.GROUP_EXAMPLES[g])}{note}</span></label>')
        qs = (p.get("questions") or []) + [q for q in logic.known_questions() if q not in (p.get("questions") or [])]
        qopts = "".join(f'<option>{e(q)}</option>' for q in qs)
        return (f'<form method="post" action="/policies/{e(pid)}/draft" class="card editor" data-testid="policy-editor">'
                f'<h2>Edit</h2><h3>Sensitive groups this agent may see</h3>{groups}'
                f'<details><summary>Categories</summary>{boxes}</details>'
                f'<label class="q">Preview with the question<select name="question" data-testid="preview-question">'
                f'{qopts}</select></label><div class="actions"><button class="primary" data-testid="preview-change">'
                'Preview the change</button></div></form>')

    @signed_in
    def policy_page(request, person, form):
        pid = request.path_params["pid"]
        p = P.store.policy(person, pid)
        if not p:
            return P.page(person, "Not found", "<h1>No such policy</h1>", "policies")
        eff = policy_mod.effective_categories(p)
        shows, hides = logic.in_scope(P.store, person, p, P.today())
        allowed = logic.groups_allowed(p)
        sens = "".join(f'<li>{chip("may see" if ok else "hidden", "ok" if ok else "")} {e(words.GROUP[g])}</li>'
                       for g, ok in allowed.items())
        sect = "".join(f'<div><h4>{t}</h4><p>{e(", ".join(n))}</p></div>' for t, n in words.sectioned(eff))
        vers = "".join(f'<li>v{v["version"]} <span class="muted">· {when(v["created_at"])} · {e(v["note"] or "")}'
                       '</span></li>' for v in reversed(P.store.policy_versions(person, pid)))
        editable = p["class"] in ("clinical", "non_clinical")
        body = (f'<div class="crumbs"><a href="/policies">Policies</a></div><h1 data-testid="policy-title">'
                f'{e(p["name"])} <span class="muted small" data-testid="policy-version">version {p["version"]}</span>'
                f'</h1><p class="lede">{e(words.CLASS[p["class"]])}.</p>'
                f'<div class="grid2"><div class="card"><h2>What it lets an agent see</h2>{sect}'
                f'<h3>Sensitive groups</h3><ul class="list">{sens}</ul></div>'
                '<div class="card"><h2>Examples from your memory</h2><h4>It shows</h4><p>'
                + e(", ".join(it["title"] for it in shows[:10]) or "nothing yet") + '</p><h4>It hides</h4><p>'
                + e(", ".join(it["title"] for it in hides[:10]) or "nothing") + '</p></div></div>'
                + (_policy_editor(person, pid, p, logic.policy_categories(p), {g for g, ok in allowed.items() if ok})
                   if editable else "")
                + f'<div class="card"><h2>Versions of this policy</h2><ul class="list" data-testid="policy-versions">'
                f'{vers}</ul><form method="post" action="/policies/{e(pid)}/copy" class="inline"><button class="button">'
                'Copy this policy</button></form></div>')
        return P.page(person, p["name"], body, "policies")

    def _draft(person, pid, form_items):
        p = P.store.policy(person, pid)
        cats = {v for k, v in form_items if k == "cat"}
        groups = {v for k, v in form_items if k == "group"}
        return p, logic.draft(p, cats, groups), cats, groups

    def _change_note(p, dpol):
        """The version note, in the person's words: which sensitive groups she allowed or took away."""
        was = {g for g, ok in logic.groups_allowed(p).items() if ok}
        now = {g for g, ok in logic.groups_allowed(dpol).items() if ok}
        parts = ([f'you allowed {", ".join(words.GROUP[g] for g in vocab.SENSITIVE_GROUPS if g in now - was)}']
                 if now - was else []) + \
                ([f'you took away {", ".join(words.GROUP[g] for g in vocab.SENSITIVE_GROUPS if g in was - now)}']
                 if was - now else [])
        if policy_mod.effective_categories(dpol) - vocab.SENSITIVE_CATEGORIES != \
                policy_mod.effective_categories(p) - vocab.SENSITIVE_CATEGORIES:
            parts.append("you changed the categories")
        return "; ".join(parts) or "edited in the portal"

    async def policy_draft_async(request):
        person = P.person(request)
        if not person:
            return RedirectResponse("/signin", status_code=303)
        pid = request.path_params["pid"]
        items = list((await request.form()).multi_items())
        with P.lock:
            p, dpol, cats, groups = _draft(person, pid, items)
            q = dict(items).get("question") or (p.get("questions") or ["What is going on with my health right now?"])[0]
            before = logic.preview(P.store, person, pid, q, P.today())
            after = logic.preview(P.store, person, pid, q, P.today(), dpol)
            change = logic.change_summary(P.store, person, pid, dpol, P.today())
            nothing = dpol is None
            fields = "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in items)
            added = " ".join(chip(t, "ok") for t in change["added"]) or '<span class="muted">nothing new</span>'
            removed = " ".join(chip(t) for t in change["removed"]) or '<span class="muted">nothing</span>'
            body = (f'<div class="crumbs"><a href="/policies/{e(pid)}">{e(p["name"])}</a></div><h1>Preview the change'
                    f'</h1><p class="lede">An agent under <b>{e(p["name"])}</b> asks: “{e(q)}”</p>'
                    + ('<p class="muted">Nothing would change.</p>' if nothing else
                       f'<form method="post" action="/policies/{e(pid)}/save" class="card savebar">{fields}<span>Saving '
                       'makes a new version; the old one is kept.</span><button class="primary" '
                       f'data-testid="save-change">Save as version {p["version"] + 1}</button><a class="button" href="/policies/{e(pid)}">Cancel</a>'
                       '</form>')
                    + '<div class="grid2 compare"><div class="card"><h2>Now</h2><pre class="ctx" data-testid="preview-before">'
                    f'{e(before["text"])}</pre></div><div class="card after"><h2>After the change</h2>'
                    f'<pre class="ctx" data-testid="preview-after">{_marked(before["text"], after["text"])}</pre></div></div>'
                    f'<div class="card"><h2>Will now also see</h2><p data-testid="change-added">{added}</p>'
                    f'<h2>Will no longer see</h2><p>{removed}</p></div>')
            return P.page(person, "Preview the change", body, "policies")

    async def policy_save_async(request):
        person = P.person(request)
        if not person:
            return RedirectResponse("/signin", status_code=303)
        pid = request.path_params["pid"]
        items = list((await request.form()).multi_items())
        with P.lock:
            p, dpol, cats, groups = _draft(person, pid, items)
            if not dict(items).get("confirm"):
                change = logic.change_summary(P.store, person, pid, dpol, P.today())
                fields = "".join(f'<input type="hidden" name="{e(k)}" value="{e(v)}">' for k, v in items if k != "confirm")
                what = ((f'<p>This saves <b>{e(p["name"])} v{p["version"] + 1}</b> ({e(_change_note(p, dpol))}). '
                         f'Version {p["version"]} is kept.</p>' if dpol is not None else '<p>This saves nothing.</p>')
                        + f'<p>Agents under it will now also see: '
                        f'<b>{e(", ".join(change["added"]) or "nothing new")}</b>.</p>'
                        + (f'<p>They will no longer see: {e(", ".join(change["removed"]))}.</p>' if change["removed"]
                           else ""))
                return HTMLResponse(confirm_page("Confirm the change", what, f"/policies/{pid}/save", {}, f"/policies/{pid}",
                                                 on="policies", who=_who_name(person), counts=P.counts(person))
                                    .body.decode().replace('<input type="hidden" name="confirm"', fields
                                                           + '<input type="hidden" name="confirm"'))
            if dpol is not None:
                logic.save_change(P.store, person, pid, dpol, note=_change_note(p, dpol))
        return RedirectResponse(f"/policies/{pid}?saved=1", status_code=303)

    @signed_in
    def policy_copy(request, person, form):
        pid = request.path_params["pid"]
        p = P.store.policy(person, pid)
        if not form.get("confirm"):
            return confirm_page("Copy this policy", f'<p>A new policy, “Copy of {e(p["name"])}”, starting from version '
                                f'{p["version"]}, to treat one agent differently from others of its kind.</p>',
                                f"/policies/{pid}/copy", {}, f"/policies/{pid}", on="policies", who=_who_name(person),
                                counts=P.counts(person))
        n = 2
        while P.store.policy(person, f"{pid}-{n}") is not None:
            n += 1
        body = {k: v for k, v in p.items() if k != "version"}
        body.update(id=f"{pid}-{n}", name=f"Copy of {p['name']}")
        P.store.save_policy(person, body, note=f"copied from {pid} v{p['version']}")
        return RedirectResponse(f"/policies/{pid}-{n}", status_code=303)

    # --- preview ---------------------------------------------------------------------------------------------------
    @signed_in
    def preview(request, person, form):
        qp = request.query_params
        ags = [a for a in logic.agents(P.store, person) if a["active"] and a["policy_class"] != "owner"]
        who = qp.get("who", f"agent:{ags[0]['requester']}" if ags else "policy:intake")
        pid = None
        if who.startswith("agent:"):
            pid = P.store.binding(person, who[6:])
        elif who.startswith("policy:"):
            pid = who[7:]
        p = P.store.policy(person, pid) if pid else None
        q = (qp.get("free") or "").strip() or qp.get("question") or ((p or {}).get("questions") or [""])[0]
        opts = "".join(f'<option value="agent:{e(a["requester"])}" {"selected" if who == "agent:" + a["requester"] else ""}>'
                       f'{e(a["display"])}</option>' for a in ags)
        opts += "".join(f'<option value="policy:{e(x)}" {"selected" if who == "policy:" + x else ""}>Policy: '
                        f'{e((P.store.policy(person, x) or {}).get("name") or x)}</option>'
                        for x in logic.own_policies(P.store, person))
        qopts = "".join(f'<option {"selected" if x == q else ""}>{e(x)}</option>' for x in logic.known_questions())
        body = ('<h1>Preview</h1><p class="lede">See exactly what an agent would receive. Nothing is shared and '
                'nothing is logged.</p><form method="get" action="/preview" class="card grid-form">'
                f'<label>Agent or policy<select name="who" data-testid="preview-who">{opts}</select></label>'
                f'<label>Question<select name="question" data-testid="preview-q">{qopts}</select></label>'
                '<label>Or your own question<input name="free" placeholder="Any question (searched broadly)"></label>'
                '<button class="primary" data-testid="preview-run">Show</button></form>')
        if p and q:
            r = logic.preview(P.store, person, p["id"], q, P.today())
            h = r["hidden"]
            hid = ", ".join(words.count_of(k, n)
                            for k, n in sorted(h["by_kind"].items(), key=lambda x: -x[1]))
            grp = ", ".join(f"{words.GROUP[g]} ({n})" for g, n in h["by_group"].items())
            body += (f'<div class="grid2 wide"><div class="card"><h2>What it would receive <span class="muted small">'
                     f'{p["name"]} v{p["version"]} · {r["tokens"]} tokens</span></h2><pre class="ctx" '
                     f'data-testid="preview-result">{e(r["text"])}</pre></div><div class="card"><h2>What stays hidden'
                     f'</h2><p><b>{h["total"]}</b> items in your memory are outside this policy: {e(hid) or "none"}.</p>'
                     + (f'<p>Sensitive: {e(grp)}.</p>' if grp else "") + '<p class="muted small">Only you see this '
                     'summary. The agent is never told that anything was left out.</p></div></div>')
        return P.page(person, "Preview", body, "preview")

    # --- audit trail -----------------------------------------------------------------------------------------------
    def _disclosure_table(rows):
        if not rows:
            return '<p class="muted">No agent has read your memory yet.</p>'
        return ('<table class="audit"><thead><tr><th>When</th><th>Agent</th>'
                '<th>Asked</th><th>Rules in force</th><th>Received</th></tr></thead><tbody>' + "".join(
                    f'<tr data-testid="audit-row"><td class="nowrap"><a href="/audit/{d["id"]}">{when(d["at"])}</a></td><td><b>{e(d["who"])}</b></td>'
                    f'<td>{"<br>".join(e(q) for q in d["detail"].get("questions") or [])}</td>'
                    f'<td>{e(d["policy_name"] or "")} v{d["policy_version"]}'
                    + (f'<div class="muted small">{e(d["policy_note"])}</div>' if d.get("policy_note") else "")
                    + f'</td><td>{len(d["items"])} items</td></tr>' for d in rows)
                + '</tbody></table>')

    @signed_in
    def audit(request, person, form):
        rows = logic.disclosures(P.store, person)
        body = ('<h1>Audit trail</h1><p class="lede">Every time an agent read your memory: its questions in its own '
                f'words, the rules in force, and exactly what it received.</p><div class="card">{_disclosure_table(rows)}'
                '</div>')
        return P.page(person, "Audit trail", body, "audit")

    def _disclosure_card(d, person, titles):
        items = "".join(f'<li><a href="/item/{i}">{e(titles.get(i, i))}</a></li>' for i in d["items"])
        return (f'<div class="card disclosure"><h2>{e(d["who"])}</h2><p class="muted">{when(d["at"])} · '
                f'<span data-testid="rules">{e(d["policy_name"] or "")} <b>v{d["policy_version"]}</b>'
                + (f' ({e(d["policy_note"])})' if d.get("policy_note") else "")
                + '</span></p><h3>Asked</h3><ul class="list">' + "".join(f"<li>“{e(q)}”</li>" for q in d["detail"].get("questions")
                                                                or [])
                + f'</ul><h3>Received</h3><pre class="ctx" data-testid="received">{e(d["detail"].get("text") or "")}'
                f'</pre><details><summary>{len(d["items"])} items, linked</summary><ul class="list">{items}</ul></details>'
                '</div>')

    @signed_in
    def audit_one(request, person, form):
        did = int(request.path_params["did"])
        d = next((x for x in logic.disclosures(P.store, person) if x["id"] == did), None)
        if not d:
            return P.page(person, "Not found", "<h1>Not found</h1>", "audit")
        titles = {x["id"]: x["title"] for x in P.store.items(person)}
        return P.page(person, "Disclosure", '<div class="crumbs"><a href="/audit">Audit trail</a></div>'
                      + _disclosure_card(d, person, titles), "audit")

    # --- inbox, approvals, delegation, sources -------------------------------------------------------------------------
    NOTICE_WORDS = {"access.granted": "New access granted", "access.ended": "Access ended", "policy.changed": "A policy changed",
                    "approval.waiting": "An approval is waiting",
                    "approval.decided": "You decided an approval"}

    def _notice_detail(person, type_, pl, names):
        if type_ == "approval.decided" and pl.get("name"):
            pol = (P.store.policy(person, pl.get("policy") or "") or {}).get("name") or pl.get("policy")
            return (f'You {pl["decision"]} {pl["name"]}' + (f" under {pol}" if pol else "")
                    + (f', until {render.day(pl["until"])}' if pl.get("until") else "") + f' ({pl.get("how")}).')
        return ", ".join(f"{k}: {names.get(v, v) if isinstance(v, str) else v}" for k, v in pl.items())

    @signed_in
    def inbox(request, person, form):
        if request.method == "POST":
            P.store.db.execute("UPDATE notices SET acknowledged = ? WHERE person = ? AND acknowledged IS NULL",
                               (dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), person))
            return RedirectResponse("/inbox", status_code=303)
        names = logic.agent_names(P.store)
        rows = P.store.db.execute("SELECT * FROM notices WHERE person = ? ORDER BY id DESC", (person,)).fetchall()
        lis = ""
        for r in rows:
            pl = json.loads(r["payload"])
            detail = _notice_detail(person, r["type"], pl, names)
            lis += (f'<li class="{"" if r["acknowledged"] else "unread"}"><b>{e(NOTICE_WORDS.get(r["type"], r["type"]))}'
                    f'</b> <span class="muted small">{when(r["created_at"])}</span><div class="small">{e(detail)}</div></li>')
        body = ('<h1>Inbox</h1><p class="lede">Notices from Remembrane. Your agent receives the same notices and passes '
                f'them on.</p><div class="card"><ul class="list notices">{lis or "<li class=muted>Nothing yet</li>"}</ul>'
                '<form method="post" action="/inbox"><button class="button">Mark all as read</button></form></div>')
        return P.page(person, "Inbox", body, "inbox")

    def _approval_card(r, token=""):
        w = json.loads(r["what"])
        pol = P.store.policy(r["person"], w.get("policy", "")) or {}
        status = r["status"]
        acts = (f'<form method="post" action="/approvals/{r["id"]}" class="inline"><input type="hidden" name="t" '
                f'value="{e(token)}"><button class="primary" name="decision" value="approve" data-testid="approve">'
                'Approve</button> <button class="button danger" name="decision" value="refuse">Refuse</button></form>'
                if status == "pending" else chip(status))
        return (f'<div class="card"><h2>{e((w.get("name") or r["asked_by"]))}</h2><p class="muted">{e(r["asked_by"])}'
                f'{" · " + e(w["verified_how"]) if w.get("verified_how") else ""}</p><p>Asks to read your memory as '
                f'<b>{e(pol.get("name", w.get("policy", "")))}</b> '
                + (f'until {e(render.day(w["until"]))}' if w.get("until") else f'for {e(str(w.get("days", 30)))} days')
                + '.</p>'
                f'<p class="muted small">It would see: {e(", ".join(n for _, ns in words.sectioned(policy_mod.effective_categories(pol)) for n in ns)[:400]) if pol else ""}…</p>'
                f'{acts}</div>')

    @signed_in
    def approvals(request, person, form):
        rows = P.store.db.execute("SELECT * FROM approval_requests WHERE person = ? AND status = 'pending' "
                                  "ORDER BY id DESC", (person,)).fetchall()
        body = ('<h1>Approvals</h1><p class="lede">Requests waiting for your decision. Your agent can deliver the link '
                'but can\'t approve for you. What you decided is logged in your <a href="/inbox">Inbox</a>.</p>'
                + ("".join(_approval_card(r) for r in rows) or '<p class="muted" data-testid="approvals-empty">Nothing '
                   'is waiting.</p>'))
        return P.page(person, "Approvals", body, "approvals")

    @signed_in
    def approval_decide(request, person, form):
        aid = int(request.path_params["aid"])
        r = P.store.db.execute("SELECT * FROM approval_requests WHERE id = ? AND person = ?", (aid, person)).fetchone()
        if not r or r["status"] != "pending":
            return RedirectResponse("/approvals", status_code=303)
        decision = form.get("decision")
        if not form.get("confirm"):
            w = json.loads(r["what"])
            verb = "Approve" if decision == "approve" else "Refuse"
            return confirm_page(f"{verb} this request", f'<p>{verb} <b>{e((w.get("name") or r["asked_by"]))}</b>.</p>',
                                f"/approvals/{aid}", {"decision": decision, "t": form.get("t", "")}, "/approvals",
                                on="approvals", who=_who_name(person), counts=P.counts(person))
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        how = "portal, signed in" + (" (from a one-time link)" if form.get("t") else "")
        w = json.loads(r["what"])
        until = None
        if decision == "approve":
            until = w.get("until") or (dt.date.fromisoformat(P.today())
                                       + dt.timedelta(days=int(w.get("days", 30)))).isoformat()
            key = P.store.add_agent(w.get("provider", "nanda"), w.get("id", r["asked_by"]), w.get("verified_how"),
                                    w.get("name"))
            P.store.bind(person, key, w["policy"], granted_by="you", granted_how=how, until=until)
        P.store.db.execute("UPDATE approval_requests SET status = ?, decided_at = ?, decided_how = ? WHERE id = ?",
                           ("approved" if decision == "approve" else "refused", now, how, aid))
        if form.get("t"):
            P.accounts.use_link(form["t"])
        for n in P.store.db.execute("SELECT id, payload FROM notices WHERE person = ? AND type = 'approval.waiting' "
                                    "AND acknowledged IS NULL", (person,)).fetchall():
            if json.loads(n["payload"]).get("agent") == r["asked_by"]:     # that wait is over
                P.store.db.execute("UPDATE notices SET acknowledged = ? WHERE id = ?", (now, n["id"]))
        P.store.add_notice(person, None, "approval.decided", {
            "request": aid, "decision": "approved" if decision == "approve" else "refused", "agent": r["asked_by"],
            "name": w.get("name") or r["asked_by"], "policy": w.get("policy"), "until": until, "how": how})
        return RedirectResponse("/inbox", status_code=303)

    async def approve_link(request):
        tok = request.path_params["tok"]
        person = P.person(request)
        if not person:
            return RedirectResponse("/signin?next=" + quote(f"/approve/{tok}"), status_code=303)
        with P.lock:
            ln = P.accounts.link(tok, "approval")
            if not ln or ln["person"] != person:
                return P.page(person, "Approval", "<h1>This link has expired</h1><p>It was used already, or it is not "
                              "for this account.</p>", "approvals")
            r = P.store.db.execute("SELECT * FROM approval_requests WHERE id = ?", (int(ln["ref"]),)).fetchone()
            return P.page(person, "Approval", "<h1>A request for your decision</h1>" + _approval_card(r, tok), "approvals")

    @signed_in
    def delegation(request, person, form):
        cur = P.accounts.setting(person, "delegation", "ask_me")
        labels = {"ask_me": ("Ask me", "You approve every new access. The default."),
                  "assign_roles": ("Assign roles", "Your agent may put a new agent under one of your policies, and tells "
                                   "you."),
                  "full_control": ("Full control", "Your agent may do anything, including widening policies.")}
        if request.method == "POST":
            if form.get("level") in DELEGATION and form["level"] != cur:
                if not form.get("confirm"):
                    return confirm_page("Change delegation", f'<p>From <b>{labels[cur][0]}</b> to <b>'
                                        f'{labels[form["level"]][0]}</b>.</p>', "/delegation", {"level": form["level"]},
                                        "/delegation", on="delegation", who=_who_name(person), counts=P.counts(person))
                P.accounts.set_setting(person, "delegation", form["level"])
            return RedirectResponse("/delegation", status_code=303)
        radios = "".join(f'<label class="check big"><input type="radio" name="level" value="{k}" '
                         f'{"checked" if k == cur else ""}><b>{a}</b> <span class="muted">{b}</span></label>'
                         for k, (a, b) in labels.items())
        body = ('<h1>Delegation</h1><p class="lede">How much your own agent may decide alone. Only you can change this.'
                f'</p><form method="post" action="/delegation" class="card">{radios}<div class="actions"><button '
                'class="primary">Save</button></div></form>')
        return P.page(person, "Delegation", body, "delegation")

    def _import_line(r):
        d = r["detail"] if isinstance(r["detail"], dict) else json.loads(r["detail"] or "{}")
        src = d.get("source") or {}
        names = src.get("from") or []
        span = (f'entries dated {render.day(src["first_entry"])} to {render.day(src["last_entry"])}'
                if src.get("first_entry") else "")
        bits = [f'exported {render.day(src["exported"])}' if src.get("exported") else "export date not in the file",
                span, f'imported {when(r["at"])}']
        return (f'<li><b>{e(", ".join(names) if names else "Source not named in the file")}</b>'
                + (' <span class="chip">synthetic</span>' if src.get("synthetic") else "")
                + f'<div class="muted small">{e(" · ".join(b for b in bits if b))}</div></li>')

    @signed_in
    def sources(request, person, form):
        ex = {}
        for x in P.store.excerpts(person):
            ex.setdefault(x["conversation"], []).append(x)
        convs = sorted(P.store.db.execute("SELECT * FROM conversations WHERE person = ?", (person,)).fetchall(),
                       key=lambda c: (min((x["said_on"] or "" for x in ex.get(c["id"], [])), default=""),
                                      c["captured_at"] or "", c["id"]), reverse=True)    # newest first
        rows = ""
        for c in convs:
            parts = ex.get(c["id"], [])
            day = parts[0]["said_on"] if parts else None
            rows += (f'<details class="conv"><summary><b>{e(c["source_app"] or "conversation")}</b> <span class="muted">'
                     f'· {render.day(day) if day else "nothing kept"} · {len(parts)} turns kept</span></summary>'
                     + "".join(f'<p class="turn {x["role"]}"><span class="muted small">{e(x["role"])}</span> {e(x["text"])}'
                               '</p>' for x in parts) + '</details>')
        n_record = P.store.db.execute("SELECT COUNT(*) FROM mentions m JOIN items i ON i.id = m.item WHERE i.person = ? "
                                      "AND m.asserted_by = 'clinician'", (person,)).fetchone()[0]
        imports = [r for r in P.store.capture_log() if r["person"] == person and r["event"] == "ehr.import"]
        record = "".join(_import_line(r) for r in imports) or "<li class=muted>No clinic record imported.</li>"
        body = ('<h1>Sources</h1><p class="lede">Every conversation captured (the parts kept) and the clinic record '
                f'imported.</p><div class="card" data-testid="clinic-record"><h2>Clinic record</h2><ul class="list">'
                f'{record}</ul><p class="muted small">{n_record} entries in your memory come from it.</p></div>'
                f'<div class="card"><h2>Conversations <span class="count">{len(convs)}</span></h2>{rows}</div>')
        return P.page(person, "Sources", body, "sources")

    routes = [
        Route("/", welcome), Route("/for-agents.md", for_agents), Route("/skill.md", skill_md),
        Route("/api/setup", api_setup, methods=["POST"]),
        Route("/signin", signin, methods=["GET", "POST"]), Route("/signup", signup, methods=["GET", "POST"]),
        Route("/signout", signout, methods=["POST"]), Route("/claim/{tok}", claim, methods=["GET", "POST"]),
        Route("/home", home), Route("/health", health), Route("/checkin", checkin_post, methods=["POST"]), Route("/item/{iid}", item),
        Route("/agents", agents), Route("/agents/grant", agents_grant, methods=["POST"]),
        Route("/agents/end", agents_end, methods=["POST"]), Route("/agents/connect", agents_connect, methods=["POST"]), Route("/agents/ask", agents_ask, methods=["POST"]),
        Route("/policies", policies), Route("/policies/{pid}", policy_page),
        Route("/policies/{pid}/draft", policy_draft_async, methods=["POST"]),
        Route("/policies/{pid}/save", policy_save_async, methods=["POST"]),
        Route("/policies/{pid}/copy", policy_copy, methods=["POST"]),
        Route("/preview", preview), Route("/audit", audit),
        Route("/audit/{did:int}", audit_one), Route("/inbox", inbox, methods=["GET", "POST"]),
        Route("/approvals", approvals), Route("/approvals/{aid:int}", approval_decide, methods=["POST"]),
        Route("/approve/{tok}", approve_link), Route("/delegation", delegation, methods=["GET", "POST"]),
        Route("/sources", sources),
        Mount("/static", StaticFiles(directory=str(STATIC)), name="static"),
        Mount("/api", routes=server.ROUTES),     # after /api/setup, which is the portal's own
    ]
    app = Starlette(routes=routes)
    app.state.portal = P
    return app


def _marked(before: str, after: str) -> str:
    """The after text, with the item blocks that are new since `before` highlighted."""
    def blocks(text):      # a question's header line is a block of its own
        out = []
        for b in text.split("\n\n"):
            if b.startswith("Question ") and "\n" in b:
                head, rest = b.split("\n", 1)
                out += [head, rest]
            else:
                out.append(b)
        return out
    old = set(blocks(before))
    parts, prev_head = [], False
    for b in blocks(after):
        txt = e(b) if b in old or b.startswith("Question ") else f'<mark data-testid="new-block">{e(b)}</mark>'
        parts.append(("\n" if prev_head else ("\n\n" if parts else "")) + txt)
        prev_head = b.startswith("Question ")
    return "".join(parts)


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in s.lower()).strip("-")[:40]
