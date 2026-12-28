---
paths:
  - "<high-risk-path>/**"
---
# High-risk area

A change here is high-risk by default. Before you call it done, it needs an Opus review: an advisor consult or an `architecture-reviewer` run, not both, and you say which one happened.

Never weaken these controls, even temporarily or "for tests":
- <the project's controls in this area, for example authorisation checks, data-isolation scoping, key handling, audit logging>

A change to a public interface here is an interface change. Run `callsite-tracer` on it first.
