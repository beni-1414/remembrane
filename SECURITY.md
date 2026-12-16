# Security

Remembrane is a research prototype maintained by one person, not a supported product. It handles health
information, so security reports are welcome; read what it does and doesn't protect against (below, and README,
"Security") before deploying it.

## Supported versions

Only the latest version, when fixes are made.

## Reporting a vulnerability

Please report privately, not in a public issue: use **Report a vulnerability** under this repository's **Security**
tab (GitHub's private vulnerability reporting). Include what you found, how to reproduce it, and what an attacker
could do with it.

Never include real health information in a report. Use the demo account (Natalie, synthetic) or data you made up.

There is no response-time commitment: reports are read and fixed as time allows.

## What counts

In scope, for example:
- an agent seeing information outside its policy, or learning that something was withheld;
- a token, session or one-time link that grants more than it should, or outlives its revocation;
- the portal acting for someone who isn't signed in, or across accounts;
- capture recording an agent's words as the person's own;
- secrets or personal data exposed through the API, the portal or logs.

Known limits, documented and not vulnerabilities in themselves (README, "Security"; docs/RESULTS.md):
- free text around the record can hint at a withheld condition (measured in docs/RESULTS.md);
- no encryption of a person's data from the server's operator, no rate limiting, no administrator role, no data
  export or deletion yet;
- open sign-up, and the demo account's published password;
- no health-data compliance (HIPAA or similar): conversation text sent to capture goes to the model provider you
  configure;
- securing the deployment (HTTPS, the port, the host) is the deployer's job.

A way to make one of these worse than documented is still worth reporting.
