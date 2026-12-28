---
paths:
  - "<migrations-dir>/**"
---
# Schema migration discipline

- Never edit a migration that is already on the main branch. Fix forward with a new one.
- Only the main session creates migrations, and it allocates their version or timestamp so parallel branches never collide.
- <generated migrations: how they are generated, and that they must never be edited by hand>
- <role, grant or ownership conventions the project requires>
- Any schema change gets an Opus review (advisor or `architecture-reviewer`), and its migration impact is stated in the done-checklist.
