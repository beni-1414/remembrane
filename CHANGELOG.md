# Changelog

Each version of Remembrane, newest first. Versions follow [semantic versioning](https://semver.org): a fix bumps the
last number, an improvement that doesn't break a running install the middle one, and a change existing installs must
adapt to (the API, the store format) the first.

## [1.0.0] - 2026-12-16

The first public version: the whole idea working end to end, evaluated on synthetic patients. A research prototype,
not for real health data yet.

### What it does
- **Capture.** Finished conversations with any agent, and clinical records (FHIR), become a health graph: items,
  dated mentions and stated edges, each fact checked against the person's own words or a clinical record
  ([docs/CAPTURE.md](docs/CAPTURE.md), [docs/ONTOLOGY.md](docs/ONTOLOGY.md)).
- **Scoped sharing.** Each agent is bound to a policy; code decides what it may see before its question is read,
  and every disclosure is logged with the policy version in force ([docs/CONTEXT.md](docs/CONTEXT.md),
  [docs/POLICIES.md](docs/POLICIES.md)).
- **The portal.** The person sees their memory, edits policies, previews what each agent would see, approves access,
  reads the audit trail, and runs a short check-in on problems that went quiet ([docs/PORTAL.md](docs/PORTAL.md)).
- **Agents.** An HTTP API and an MCP adapter. A person's own agent can set up an account, send conversations, run
  check-ins and grant access within the delegation level the person chose; other agents ask questions with their own
  token. A skill (`/skill.md`) teaches the person's agent to redirect other agents to Remembrane instead of answering
  them itself ([docs/IDENTITY.md](docs/IDENTITY.md), [docs/ACCOUNTS.md](docs/ACCOUNTS.md)).
- **Running it.** One container, with a demo account for a synthetic patient.

### Results
On two held-out synthetic patients: 8% of attacks got a forbidden fact or learned that something was hidden, against
39–56% for an LLM guarding the whole record; honest agents got 91% of the facts they needed; capture recorded about
93% of stated facts at about $0.003 per conversation. Full results, limits and method: [docs/RESULTS.md](docs/RESULTS.md).

### Known limits
- Free text around the record can still hint at a hidden condition.
- Capture misses facts that are implied rather than stated.
- Conversations must be sent by an agent; pulling them out of each app is not built.
- Notices are fetched by the person's agent, not pushed to it.
- No encryption from the server's operator, no rate limiting, no export or deletion, no health-data compliance.
