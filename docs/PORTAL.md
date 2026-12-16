# The portal ("My Remembrane")

The portal is where a person sees and controls their own health memory: what it holds and where each thing came
from, which agents may read it and under which rules, what each agent asked and received, and what is waiting for
their decision. Most day-to-day work happens through the person's own agent; the portal is for seeing everything at
once, and for the decisions that need the person themselves.

Looking is done by clicking. Every change goes through a confirmation. Remembrane holds health information; it gives
no medical advice.

## Signing in

Each person has their own account on the server (see `docs/ACCOUNTS.md`). Nothing in the portal is visible without
signing in, with a password.

## The pages

| Page | What it shows and what you can do |
|---|---|
| **Home** | Approvals waiting for you, unread notices, which agents can read your memory now, recent activity, and a **Check in** button |
| **My health** | Your memory grouped by status: **Ongoing**, **Needs an update** (no news for a while, shown as "status unknown", never as gone), **Your record and your words disagree** (contested: for example, the clinic record lists a medicine you said you stopped), **Past** (resolved or stopped), and **What you said you don't have**. Then medicines, allergies, tests and measurements (as series), daily life, and family history |
| **Item** | One thing in your memory: its title, its categories in plain words, its status, and its **history**: every mention, newest first, with its date, who said it (you, or a clinic record) and where. The links you made ("you think this is due to ibuprofen"). **Your own words**, which only you see. Which agents received it, and when. **Remove this item** (items from your conversations only) and **Tell the record keeper what's wrong** |
| **Agents** | Every agent with access: who it is (its identity and how it was verified), which policy and version it is under, who granted access (you, or your agent), and until when. **Give an agent access** by its identity, choosing a policy; you get a token to give the agent, shown only once. **Connect your personal agent**: the same, with owner rights, plus the skill and address to give it. **End access** at any time, your personal agent's included |
| **Policies** | The rules for each kind of agent: the defaults Remembrane ships with, and your own. Each policy shows, in plain words, what it lets an agent see, with examples from your memory and what it would hide. **Copy** a policy (to treat one agent differently from others of its kind), **edit** it, or **delete** it. Every edit makes a new version; the history of versions is kept |
| **Delegation** | How much your own agent may decide alone: **Ask me** (the default: you approve every new access), **Assign roles** (your agent may put a new agent under one of your policies, and tells you), or **Full control** (your agent may do anything, including widening policies) |
| **Inbox** | Notices from Remembrane: access granted or ended, a policy changed, an approval waiting or decided. Your agent receives the same notices and passes them on |
| **Approvals** | Requests waiting for your decision, with what is asked and by whom. **Approve** or **Refuse** |
| **Preview** | See exactly what an agent would receive: choose one of your agents, or a policy, and a question; the page shows the context it would get, and what it would not. Open it from a policy you're editing to check the change before saving |
| **Audit trail** | Every time an agent read your memory: when, the agent's questions in its own words, the policy version it was under, and what it received, topic by topic, each linked to its items |
| **Sources** | Every conversation captured (the parts kept, with the words that became each item and those set aside) and every clinic record imported |

## The record keeper

A panel on the side ("I keep your record up to date. I don't give medical advice."):
- **Questions and changes.** It answers questions about your own memory and proposes changes one at a time (a policy,
  an access, a correction). A card shows exactly what would change; only **Confirm** applies it.
- **Check-in.** Press **Check in** and it asks a few short questions about loose ends: problems still ongoing, things
  with no news for a while, places where your record and your words disagree. You type the answers or skip them. The
  check-in is saved as a conversation and goes through the same capture as any other, so an ended problem ends from
  your own words.

## Approvals: from a message to a decision

When an agent asks for access and your delegation is **Ask me**:

1. Remembrane notifies your personal agent, which messages you over the channel you already use with it.
2. The message carries a one-time link. Open it on any device, your phone included.
3. If you're not signed in, you sign in.
4. The approval page shows who is asking, what they would see (in plain words, from the policy), and for how long.
5. **Approve** or **Refuse**. The decision is recorded, with how it was made ("portal, signed in"), and appears in
   the audit trail.
6. Once you approve, your agent collects the new agent's token (`GET /api/approvals/<request>`) and hands it over.
   The token is given out once.

Your agent can deliver the link but can't approve for you: an approval needs your own sign-in. Under **Full
control**, your agent decides alone, because you chose that.

## What your agent does, and what only you do

| Your personal agent can (through Remembrane's API) | Only you can (in the portal) |
|---|---|
| Send conversations to capture; ask questions of your memory | Approve or refuse access under **Ask me** |
| Receive notices and pass them on to you | Change your delegation level |
| Grant access under your policies, never owner rights: under **Ask me** only once you approve, under **Assign roles** on its own (you're notified) | Claim the account if your agent created it (`docs/ACCOUNTS.md`) |
| End access; read the audit trail | Connect a personal agent (owner rights) |
| Edit policies, under **Full control** only | |

With **Full control**, your agent can do everything in the left column without asking; the right column stays
yours. The server enforces this from your delegation level, whatever the agent's own instructions say.

## Limits

- Remembrane holds and shares health information. It does not diagnose, advise, or judge what is right for you.
- Identities of agents are only as good as the identity system behind them (`docs/IDENTITY.md`).

## This version

`python -m remembrane.portal --demo --reset` serves the demo account (Natalie, a synthetic patient whose memory was
captured from her written conversations); `python -m remembrane.portal --db <store>` serves a real store. The same
server serves the agent API under `/api` and `/for-agents.md`, on the same store; `docker compose up` runs it in a
container (README, "Running it"). Where it differs from the pages above:
- **Policies:** the sensitive groups and the categories an agent sees are both part of its policy
  (`docs/POLICIES.md` §3); any edit saves one new version of that policy, with a note in the person's words ("you
  allowed Pregnancy and reproductive health"). The audit trail shows the policy and version in force, and that note.
- **Preview:** recommended questions use their stored plans; any other question is searched broadly (no model is
  called). Editing a policy always goes through **Preview the change** (now and after, side by side, and what an agent
  would newly see or no longer see) before **Save** and its confirmation.
- **Check-in:** the Record Keeper is a chat panel docked on the right of every page, opened and closed with the icon
  beside **Sign out** (or **Check in** on Home); it stays open across pages until closed. It names its questions up
  front, then asks up to three, one at a time; you type a reply and press Enter, or skip. The questions come from the
  record alone (no model): problems, medicines and habits that went quiet, with news in the last year. Disagreements
  with the clinic record are not asked about (your words can't settle them; only a later clinic record can), nor
  plans whose date has passed (a cancelled visit can't be recorded yet). After the last question the answers go
  through capture as one conversation ("Remembrane check-in"); the chat lists what changed and, on **My health**, the
  memory is redrawn with those items marked. An answer that says something is still going on joins the item asked
  about, not a new one. The person's own agent gets the same questions with `GET /api/checkin` and sends the answers
  with `POST /api/checkin` (over MCP, `checkin_questions` and `checkin_answers`; the skill at `/skill.md` says when
  and how to ask). Saving the answers runs capture, so it needs the model key (README, Configuration);
  asking the questions doesn't.
- **Demo only:** on the Agents page, **Send a request as this agent** makes the request the agent would make through
  the API (logged like any other).

**Not built yet:**
- pushing notices to your agent as they happen; today it fetches them (`docs/IDENTITY.md`, Notices);
- the record keeper's questions and proposed changes (only its check-in is built);
- removing an item, and telling the record keeper what's wrong;
- deleting a policy (its versions are kept anyway);
- exporting everything and deleting the account (`docs/ACCOUNTS.md`, Leaving);
- the administrator's first-run setup page (`docs/ACCOUNTS.md`, Self-hosting).
