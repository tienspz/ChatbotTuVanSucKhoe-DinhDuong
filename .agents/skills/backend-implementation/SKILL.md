---
name: backend-implementation
description: Implement or refactor backend features, APIs, services, and persistence safely. Use for backend coding tasks and bug fixes that require a code change; use backend-debugging first for unexplained failures.
---

# Backend Implementation

1. Trace the relevant request or event path and read nearby tests, contracts, and project conventions before editing.
2. For behavior changes, add or update a focused test first when practical; confirm it fails for the expected reason, then make the smallest change that passes.
3. Enforce validation and authorization at trusted server boundaries. Preserve tenant/user ownership, transaction integrity, concurrency safety, and idempotency where applicable.
4. Keep API and data changes compatible. If a migration is needed, follow the repository's migration and rollout patterns; do not silently change existing contracts.
5. Return explicit, actionable errors without leaking secrets or internal details. Never log credentials, tokens, or sensitive payloads.
6. Run focused tests, then relevant project checks. Report commands and outcomes accurately; identify any checks that could not run.

Prefer existing patterns and direct solutions over new layers, dependencies, or unrelated cleanup.
