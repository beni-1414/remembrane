# Identity, delegation and notices

**Vision, not built.** Remembrane assumes that agents will soon be able to prove who they are and whom they act for,
much as websites prove their identity with certificates. Building that identity layer is out of scope: it is
expected to come from identity providers. This document describes how Remembrane works on top of it, and the store
is ready for it.

## Identities

Remembrane never depends on one identity system. An agent is recorded as a reference:

```
{provider, id, verified_how}      e.g. {"nanda-index", "agent:clinic-intake-42", "registry entry, domain verified"}
```

Whatever identity systems win (agent registries, certificates, signed requests, credentials such as "this agent
acts for a licensed physician"), each is a new `provider`; nothing else changes.

## Setting up: the owner

The person becomes the owner in one of two ways:
- **Through a website.** They sign in themselves, then connect their personal agent by its identity. From then on,
  that agent acts as the owner.
- **Through their personal agent.** The agent sets up the account on the person's behalf, and is the owner's agent by
  construction.

The owner's agent can see everything, edit policies and grant access.

## Granting access to other agents

Each other agent is **bound** to a policy (a version of it; see `docs/ONTOLOGY_EXAMPLES.md`, Part 2). A binding
records who granted it (the person in the portal, or their agent), when, and until when.

**When an agent arrives for the first time**, how it gets a policy is the person's choice:

| Delegation level | What happens |
|---|---|
| **Ask me** (default) | The person is notified and approves or refuses, in the portal |
| **Assign roles** | The personal agent assigns a policy from the person's existing ones ("you are a coach → coach policy"), never owner rights; the person is notified |
| **Full control** | The personal agent may grant anything except owner rights, including widening policies. The person chose this; what the agent then does is on the agent |

With verifiable credentials, delegation becomes safe to use: an agent may grant a clinic's agent access because a
certificate says it acts for a clinic, not because the requester said so. A requester's own claims ("I'm her
doctor, send everything") never decide anything: which policy an agent gets depends only on its verified identity, never on what it says in its request.

## Notices: Remembrane tells the agent, the agent tells the person

Every event the person should know about goes into an **outbox**: access granted or ended, a policy changed, an
approval waiting or decided. (An unknown agent never reaches Remembrane: it has no token, so its first contact is
with the personal agent, whatever the delegation level.) A notice stays until the personal agent acknowledges it.

Personal agents are assumed to be **always on**: reacting to incoming events is what they are for.
- **Push:** Remembrane sends the notice to the personal agent's A2A endpoint, signed, with retries. The agent relays
  it over the channel it already has with the person (a messaging app, email) and acknowledges it. Remembrane needs
  no connectors of its own.
- **Recovery:** an agent coming back after downtime fetches what it missed with a plain `GET /notices`, and marks
  what it passed on as read (`POST /notices/read`); nothing is lost while a notice is unacknowledged.

**The core is a plain HTTP API.** A2A, MCP and a command line are thin adapters over it, so a change in how agents
prefer to talk changes one adapter, not Remembrane.

## Approvals need the human

A notice can only inform. If approvals went through the personal agent, Remembrane couldn't tell whether the person
approved or the agent did. So when the person chose "ask me", an approval notice carries a one-time link to the
portal, where the person signs in with their own credential (a passkey, say) and taps approve or refuse, like an
authenticator app. The agent can deliver the link, but can't complete it. Under "full control", the agent's own
decision counts, because the person chose that.

The server enforces the level (`POST /api/bindings`, `PUT /api/policies`). Under **Ask me** a grant comes back
`pending` with the approval link; once the person approves, the personal agent collects the new agent's token with
`GET /api/approvals/<request>`, given out once. Owner rights are never granted through the API at any level: only the
person, signed in to the portal, connects a personal agent. Notices are for the person's own agent only: they say
who else has access and under which policy. In this version only the pull is built, not the push.

## Audit

Every grant, revocation, policy version and disclosure is logged: which agent, under which policy version, granted
by whom and how, saw which items, when. Because policy versions never change once made, the audit always shows the
rules in force at the time.

## In the store

| Table | Holds |
|---|---|
| `agents` | provider, id, verified_how, display name, first seen |
| `bindings` | agent, policy version, granted_by (person / personal agent), granted_how, from, until, revoked |
| `notices` | type, payload, created, delivered, acknowledged |
| `approval_requests` | what is asked, by whom, status, decided_at, decided_how (portal sign-in) |
| `audit_log` | grants, revocations, policy edits, disclosures |
