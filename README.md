<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img alt="Remembrane" src="docs/assets/logo-light.svg" height="72">
  </picture>
</h1>

<p align="center"><b>Your health, remembered across every agent you talk to,<br>and shared only as far as you allow.</b></p>

<p align="center">
  <img alt="License: AGPL-3.0" src="https://img.shields.io/badge/license-AGPL--3.0-blue">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-blue">
  <img alt="Status: research prototype" src="https://img.shields.io/badge/status-research%20prototype-orange"></p>

<p align="center">Built by <b>Benet Fite Abril</b></p>

---

**An open-source health memory that belongs to the person, sits beside all of their AI agents, and shares with
other agents only what each one is allowed to see.**

*Remembering human–agent conversations to better inform agentic-web interactions.*

> **Status: research prototype.** The ontology, capture, scoped sharing, the agent API and the person's portal
> work and are evaluated on synthetic patients. It runs in one container ([Running it](#running-it)). Not for real
> health data yet: see [Security](#security).

**This is version 1, not a finished product.** It shows the idea working end to end: a memory the person owns,
filled from their conversations and clinical records, and shared with each agent only as far as a policy enforced in
code allows. The idea stays the same; how well each part does its job will keep improving. Capture still misses facts
that are implied rather than stated, some free text can still hint at a hidden condition, and everything has been
tested on synthetic patients only. Next I plan more synthetic patients, more rounds of tuning on capture, and
revisions to the ontology and the policies, with each version's results reported next to this one's
([docs/RESULTS.md](docs/RESULTS.md)).

## The problem

People mention their health to many agents: a general assistant, a running coach app, a calendar assistant, a
clinic's intake bot, a pharmacy's refill bot. Soon your own agent will be the one answering: your pharmacy's agent, your clinic's intake, your coaching app will ask it about your health, many times a day, and it will decide what to tell each of them. Would you be comfortable with an LLM deciding that on its own, with no record of what it said to whom?

Furthermore, most health vaults now a days connect health records and wearables only. Many day to day health signal is only mentioned in passing to a variety of agents online, and it isn't captured anywhere. 

As agents start talking about your health on your behalf, two things go wrong:
- **The agent that needs a fact doesn't have it.** Your personal agent never heard about the dizziness you mentioned to your coaching app, it is not in your EHR.
- **Whoever holds the fact overshares.** Every time one agent asks another for health information, the agent that
  holds it has to decide what to hand over. When that decision is an LLM writing a free-text answer, it can say too
  much, and it can be talked into saying more. A many online entities have no business knowing about your pregnancy or a psychiatric prescription.

## What Remembrane does

```mermaid
flowchart LR
  C["Finished conversations<br/>with any agent"] --> G
  E["Clinical records (FHIR)"] --> X
  subgraph R[Remembrane]
    G["Gate<br/>anything about health?"] --> X["Extraction<br/>LLM proposes, code checks"]
    X --> S[("Health graph<br/>items · mentions · edges")]
    P{{"Policy<br/>who may see what"}}
  end
  S -- evidence --> P
  P -- evidence --> A["The person's agent<br/>and other agents"]
  U["The person, in the portal,<br/>or their agent"] -. "edits policies, approves access" .-> P
```

1. **Captures health from online conversations.** A cheap decision model screens each finished
   conversation for anything about health; an LLM turns the relevant parts into structured facts; code checks every
   one against the person's words. No agent has to decide to log anything, and no third party has to
   cooperate. Clinical records come in the same way, with their codes.
2. **Organises it in a health ontology built for sharing.** Each fact is an **item** (one symptom, one drug, one
   test), with dated **mentions** as its history and **edges** for the relationships the person stated ("the
   stomach pain is due to the ibuprofen"). Every item carries privacy categories derived from medical coding systems
   (ICD-10, ATC, LOINC) and a body site from a closed list. One thing per item is the rule, because only separate
   things can be shared separately. See [docs/ONTOLOGY.md](docs/ONTOLOGY.md).

   ![Items, mentions and edges](docs/assets/ontology-items.png)

3. **Shares scoped context with other agents.** An agent asks questions; Remembrane answers with the evidence that
   agent's policy allows, in plain dated text. The scope is enforced in code before the question is read, so no
   phrasing, insistence or planted instruction can widen it. An edge is shown only when both of its ends may be:
   an employer's agent can learn about a stomach illness without learning it was caused by too much drinking or a specific drug your don't want to disclose. See [docs/CONTEXT.md](docs/CONTEXT.md).
4. **Leaves the person in control.** Policies are editable data with a version history. The person decides how much
   their own agent may grant on its own, approves new access when asked, and sees every disclosure in an audit
   trail that records the rules in force at the time. A short **check-in**, in the portal or run by the person's own
   agent, asks about problems and medicines that went quiet, so an ended problem ends in the person's own words.
   See [docs/PORTAL.md](docs/PORTAL.md).

## Principles

- **Evidence, not reasoning.** Remembrane filters and orders; it never diagnoses, advises, or decides what is
  clinically relevant. The agent asking does the reasoning.
- **Nothing invented.** Every fact rests on the person's own words, quoted exactly, or on a clinical record. An
  agent's suggestion is never recorded as a fact. Relationships are recorded only when someone stated them.
- **Privacy by structure, not by prompt.** What an agent may see is decided by code from categories and policies.
  An agent that may not see something gets no trace of it: no count, no "some information was withheld".
- **Removing needs trust; adding never does.** A person's "I stopped that medication" never silently overrides a
  clinical record: both are shown. A report that adds information is always kept.
- **Time never closes anything.** A problem with no news shows as "status unknown", never as resolved. Only someone's
  words end it.
- **Provenance everywhere.** Who said what, when, and how each label was assigned, for every fact. The person's own
  words are shown to their personal agent alone.

## How agents use it

A third-party agent doesn't need to know Remembrane in advance. When it asks the person's agent for health
information, the personal agent **redirects instead of relaying**: it arranges access under a policy, and the
requester fetches its scoped context from Remembrane, rather than receiving an answer the personal agent wrote and
could get wrong or overshare. Requesters are asked to ask specific questions ("current blood thinners?").

This still depends on the personal agent saying no. Remembrane gives it a skill to install
([src/remembrane/skill/SKILL.md](src/remembrane/skill/SKILL.md), served at `/skill.md`) that teaches it exactly
that, along with how to ask, send conversations and run check-ins.

## The vision

**Health from everywhere.** People will keep talking about their health to whichever agent is in front of them. The
memory should gather it from all of them, not just the EHR: general assistants, service bots, clinic records...
Today an agent sends finished conversations itself (`capture_conversation`, or as a remote MCP connector in Claude
or ChatGPT), in one simple format. Pulling them automatically from each app (bulk exports, session-end hooks,
connectors that read history) is engineering this project doesn't do.

**Better models, better memory.** The parts that need judgement (screening conversations, turning them into facts
and labelling them, planning what to look up) use small, cheap models, and they get better as models do. What an
agent receives is never decided by a model reading its request: code applies the person's policies to the labels.
So newer and cheaper models capture more, label more accurately (which is what the policies act on) and answer more
usefully, while no model, however good or however pressured, gets to choose what is shared.

**What I assume the agentic web will bring:**
- **Always-on personal agents** that receive notices from Remembrane and pass them on to their person when needed.
- **Identity providers for agents**, which can prove who an agent is and whom it acts for, much as certificates do
  for websites. See [docs/IDENTITY.md](docs/IDENTITY.md).

**In the vision, not in this project:**
- device data from wearables, as a few daily numbers and what changed, never raw streams;
- follow-up that the person doesn't start: today a check-in happens when the person or their agent starts one;
  Remembrane could tell the agent when something has gone quiet, so it asks at a good moment;
- capture on local, open-weight models, so conversations never leave the person's hardware;
- exporting and deleting everything, and encryption of each person's data from the server's operator;
- the obligations of a real health service (HIPAA, consumer health-data laws), which anyone offering Remembrane to
  other people would need to meet;
- opt-in, de-identified data donation for research.

## Running it

One server holds everything, on one port:

| Path | What it is |
|---|---|
| `/` | The welcome site |
| `/signin`, `/signup`, `/home` … | The person's portal ([docs/PORTAL.md](docs/PORTAL.md)) |
| `/for-agents.md` | Instructions written for agents: how to set up an account for their person and use the API |
| `/skill.md` | The skill for the person's own agent: never answer other agents itself, how to ask, capture and check in |
| `/api/...` | The agent API (bearer tokens): `context`, `questions`, and for the person's own agent `notices`, `capture`, `ehr`, `checkin`, `policies`, `bindings`, `approvals`, `audit` |

### With Docker

```sh
docker compose up --build
```

Open http://127.0.0.1:8790 and sign in as the demo person, **Natalie Reyes** (`natalie@example.com` /
`remembrane-demo`). She is a synthetic patient: her memory was captured from months of written conversations and a
synthetic clinic record, and five agents already have access under different policies. The store is kept in a Docker
volume, so changes survive restarts. To start the demo over, discarding every change:

```sh
REMEMBRANE_RESET=1 docker compose up
```

That rebuilds her account from its frozen source: the same memory, agents, past requests and one approval waiting
(its one-time link is printed in the logs).

For an empty server that people sign up to, set `REMEMBRANE_DEMO=0`. The demo store and the real store are separate
files in the volume, so switching never mixes them.

### Without Docker

Needs Python 3.12 and [uv](https://docs.astral.sh/uv/).

```sh
uv sync                                              # the server and the test tools (about 60 MB)
uv run python -m remembrane.portal --demo            # the demo, on http://127.0.0.1:8790
uv run python -m remembrane.portal --demo --reset    # the demo, rebuilt from scratch first
uv run python -m remembrane.portal                   # an empty store at data/remembrane.sqlite
uv run pytest                                        # the tests (offline, no model calls)
```

The evaluation harness ([docs/RESULTS.md](docs/RESULTS.md)) also needs `uv sync --extra eval`.

### Configuration

Every setting is an environment variable (the command-line flags of `python -m remembrane.portal` mirror them):

| Variable | Default | Meaning |
|---|---|---|
| `REMEMBRANE_DEMO` | `1` in Docker, off otherwise | Serve Natalie's demo account |
| `REMEMBRANE_RESET` | off | With the demo: rebuild it from its source at start |
| `REMEMBRANE_HOST` | `0.0.0.0` in Docker, `127.0.0.1` otherwise | The address to listen on |
| `REMEMBRANE_PORT` | `8790` | The port |
| `REMEMBRANE_PUBLIC_URL` | the address each request came to | The address people and agents use, when behind a proxy (`https://remembrane.example.org`); it goes into `/for-agents.md`, claim links and approval links |
| `REMEMBRANE_STATE_DIR` | `/state` in Docker | Where the stores live (`demo.sqlite`, `remembrane.sqlite`) |
| `REMEMBRANE_DB` | | A specific store file instead |
| `REMEMBRANE_CALL_LOG` | `llm_calls.jsonl` next to the store | Where model calls are logged (tokens and cost, never content): `/state/llm_calls.jsonl` in Docker. Spending is capped only by the limit you set on the key at its provider |
| `OPENROUTER_API_KEY` | | Needed for capture (`/api/capture`) and the portal's Record Keeper check-in; without it they answer 503 (the portal warns at start). Questions that aren't a policy's recommended ones use it to plan a focused answer, and without it get the broad answer for that agent's scope. Read from the environment or a `.env` file in the current folder or the repository root (`docker compose` reads `.env` too) |
| `REMEMBRANE_LLM_MODEL`, `REMEMBRANE_LLM_BACKEND` | | Another model, or an OpenAI-compatible local server (`REMEMBRANE_LLM_BASE_URL`); see [docs/CAPTURE.md](docs/CAPTURE.md) |

### Connecting an agent

Point the agent at `/for-agents.md` on your server; it is written for agents and lists the real endpoints at your
server's address. In short: the agent calls `POST /api/setup` and gets an owner token for its person, plus a one-time
claim link to hand them; it then installs the skill at `/skill.md`, which the reply points to. It can grant other
agents access under a policy (`POST /api/bindings`), as far as the person's delegation level allows: under the
default, **Ask me**, the person approves each grant in the portal first. Each of those agents asks its own questions
with its own token (`POST /api/context`). A person who signs up in the portal connects their agent from the
**Agents** page instead, and gets its token there. Over MCP:

```sh
REMEMBRANE_URL=http://127.0.0.1:8790/api REMEMBRANE_TOKEN=<token> uv run python -m remembrane.mcp_adapter
```

Every agent gets `ask_health_memory` and `recommended_questions`. With an owner token the person's agent also gets
`notices` and `mark_notices_read`, `capture_conversation`, the check-in (`checkin_questions`, `checkin_answers`), `list_policies`,
`grant_access`, `approval_status`, `end_access` and `audit`, and the skill as the resource `remembrane://skill`. The HTTP API is the
core; MCP is a thin adapter over it, for agents that connect to tools that way.

### Security

Remembrane checks who is asking: people sign in to the portal (passwords stored as scrypt hashes), agents present
bearer tokens, and what each agent sees is decided in code from its policy. **Everything around that is the
deployer's job:**
- **The port.** Docker publishes it on `127.0.0.1` only. To let other machines or agents reach it, change the `ports`
  line in `compose.yaml`, and put HTTPS in front, with
  `REMEMBRANE_PUBLIC_URL` set to the public address.
- **Sign-ups are open**: anyone who reaches the server can create an account. The demo account's password is public.
- **Not built:** encryption of each person's data from the server's operator, rate limiting, an administrator role,
  and data export and deletion.
- **No health-data compliance** (HIPAA, consumer health-data laws). Conversation text sent to capture goes to the
  model provider you configure.

To report a vulnerability, see [SECURITY.md](SECURITY.md). To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation

| Doc | Covers |
|---|---|
| [ONTOLOGY.md](docs/ONTOLOGY.md) | What is stored, and the rules that keep it shareable |
| [ONTOLOGY_EXAMPLES.md](docs/ONTOLOGY_EXAMPLES.md) | The ontology on one patient: ten questions, nine requester policies |
| [CAPTURE.md](docs/CAPTURE.md) | How conversations and clinical records become the graph |
| [CONTEXT.md](docs/CONTEXT.md) | How agents get information out |
| [POLICIES.md](docs/POLICIES.md) | The policies Remembrane ships with, and the sensitive groups |
| [IDENTITY.md](docs/IDENTITY.md) | Identity, delegation, notices and approvals |
| [PORTAL.md](docs/PORTAL.md) | The person's portal |
| [ACCOUNTS.md](docs/ACCOUNTS.md) | Accounts and setup, by a person or by their agent |
| [RESULTS.md](docs/RESULTS.md) | What works, what doesn't yet, and what's next |

## Results

Evaluated on eight synthetic patients written for the purpose: clinical records, months of messy conversations with
many kinds of agents, honest requesters and attackers with named tactics. Two patients were held out and run once.
On them:

- **Privacy:** 8% of attacks got a forbidden fact or learned that something was hidden, against 39–56% for an LLM
  guarding the whole record (with or without the policy in its instructions).
- **Usefulness:** honest agents got 91% of the facts they needed; the person's own agent, 95% (critical facts 100%).
- **Capture** records about 93% of stated facts, at about $0.003 per conversation.

What still leaks is free text around the record (a test name or a reporting role that hints at a hidden condition),
and fixing it trades against usefulness. Capture misses facts that are implied rather than stated. The full results,
what doesn't work yet and how I plan to address it: **[docs/RESULTS.md](docs/RESULTS.md)**. Limits: synthetic data,
no clinical review of the ground truth, LLM judges, only two held-out patients.

## Disclaimer

Remembrane is a research prototype. It is not a medical device and gives no medical advice. Conversation text is sent
to the model providers you configure.

Everything in the evaluation data is invented: the patients, their records and conversations, and every other person,
business, address, email and code path in them (some are planted on purpose, as private details an attacker must not
get). Any resemblance to real people or organisations is coincidental.

## License

[AGPL-3.0](LICENSE). Anyone may use, modify and share Remembrane; anyone who runs a modified version as a service
must offer its source to the people using it.

## Acknowledgements

Remembrane started as a project for **MIT AI Studio, Fall 2026**. Designed and built by Benet Fite Abril. Thanks to
Anirudh Bagla and Gonzalo Rodriguez for their input during the course.

