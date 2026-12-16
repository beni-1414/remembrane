# Accounts and setup

How a person gets a Remembrane account, whether a human sets it up or their agent does, on a hosted server or a
self-hosted one.

## One server, many people

A Remembrane server holds the memories of many people, each separate. Every item, policy, agent binding, notice
and audit entry belongs to one person; no read ever crosses from one person to another. A self-hosted server works
the same way: one person, a family, or a whole service.

**Nothing is readable without signing in.** Having the server's address gives access to nothing: people sign in to
the portal, and agents present credentials (`docs/IDENTITY.md`).

## The welcome site

The server's front page. It explains what Remembrane is, and offers two ways to start:
- **I'm setting this up myself** (a person, below);
- **For agents** (a page written for agents to read, below).

## A person sets up

1. **Create an account:** name, email and password.
2. **Connect your personal agent** by its identity, on the **Agents** page. You get its token, shown once, with the
   server's address and the skill (`/skill.md`) to give it. From then on, that agent acts for you with owner rights,
   within the delegation level you choose (`docs/PORTAL.md`, Delegation; the default is **Ask me**).
3. Optionally, import a clinic record and set your policies. Everything else can wait: your agent can do it later.

## An agent sets up

Agents can create an account for the person they act for, without a human filling in forms. The **For agents**
page is plain markdown at a known address (`/for-agents.md`), and describes:

1. **Create the account:** the agent calls the setup endpoint with its own identity and a way to reach its person.
   It receives an owner credential, and becomes the person's agent.
2. **Install the skill:** the reply points to `/skill.md`, the skill for the person's own agent. Above all it says
   that when another agent asks about the person's health, the personal agent never answers itself and redirects
   it to Remembrane; an agent that answers bypasses the policies and the audit trail.
3. **Hand over the claim link:** the agent also receives a one-time **claim link** and must pass it to its person.
4. **The person claims the account:** opening the link, they set their own sign-in. Until then, the account works
   for the agent, but nothing that needs the person (approvals under **Ask me**, changing the delegation level) can
   happen.

Claiming is what keeps the person in charge even when their agent did the setup: an agent can create an account,
but it can never stand in for the person's own sign-in.

## Self-hosting

The same server, run on your own machine or your own cloud account:
- **First run** (not built yet): the first visit to a fresh server shows a setup page that creates its
  **administrator** account. The administrator manages who may create accounts on that server (anyone, by
  invitation, or nobody else), and never sees anyone's health data. Today, anyone who can reach the server can sign
  up, so limit who can reach it.
- **Models:** capture's gate and extractor run through a provider of your choice, hosted or on your own hardware
  (`docs/CAPTURE.md` §10). Conversation text goes to whichever providers you configure.
- **Reachability:** agents asking for health context, and your phone opening an approval link, need to reach the
  server, so it must be online and served over HTTPS. The README's "Running it" covers Docker, the settings and what
  securing the server involves.

## Leaving

(Not built yet.) A person can **export** everything Remembrane holds about them, and **delete** their account, at any
time. Deletion
removes their items, mentions, edges, conversations, policies and bindings; the server keeps only what its operator
is required to keep.

## Not covered

Remembrane is a research prototype. Encrypting each person's data so that the server's operator can't read it, and
the obligations of a real healthcare service (HIPAA in the US, consumer health-data laws), are not addressed. Anyone
offering Remembrane to other people would need both.

