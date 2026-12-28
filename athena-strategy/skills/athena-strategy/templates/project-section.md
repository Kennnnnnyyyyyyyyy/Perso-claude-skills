<!-- athena-strategy:project:begin -->
## Engineering workflow: project specifics
This section applies only in sessions where `/athena-strategy` has been invoked; otherwise treat it as reference. It gives the facts the agents need in this repository. Keep it short and factual.

Layout and boundaries
- <module or package map: path → responsibility, one line each>
- <how the boundaries are enforced: architecture test, dependency rules, workspace constraints; or "not enforced">

Build and test (use these exact commands; literal paths in `export`)
- Build: `<command>`
- Fast tests: `<command>`. Full suite: `<command>`. Boundary or architecture test: `<command>`
- Lint and type check: `<command>`
- Environment: <runtime versions, Docker or Testcontainers, services, required env vars, with literal values>
- Concurrency limit: <for example, "one full test run per checkout; at most N concurrent across worktrees">

Specifications and traceability
- Authoritative specs: <paths>. ID conventions: <patterns>. Decision log or findings register: <path>.

Lead-owned paths (only the main session edits them; enforced for `module-builder` through `.claude/agent-guard.json`)
- <migrations, shared kernel, public interfaces, generated code, CI, agent config>

High-risk areas (an Opus review is required before done)
- <auth, crypto or keys, tenancy or data isolation, payments, personal data, audit trail: paths>

Done means: the global checklist, plus
- <project-specific gates, for example "regenerate migrations and check that the diff is clean", "architecture test passes">
<!-- athena-strategy:project:end -->
