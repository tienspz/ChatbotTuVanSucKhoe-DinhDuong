---
name: backend-review
description: Review backend code changes for correctness, reliability, maintainability, and common security pitfalls. Use for backend diff or PR reviews; do not use as a substitute for a requested security audit.
---

# Backend Review

Review the changed code in context. Prioritize concrete defects over style suggestions and report only findings that can be tied to code or a clear contract.

Check, when relevant:
- Incorrect behavior, boundary cases, data loss, and broken API or schema compatibility
- Authentication and authorization at server boundaries; tenant/data ownership
- Validation, unsafe query construction, secret exposure, and sensitive logging
- Transaction boundaries, races, retries, duplicate requests, and idempotency
- Resource exhaustion, timeouts, cleanup, and failure handling
- Missing tests for changed behavior and important regressions

Report findings from highest to lowest severity. For each, include severity, file and line, the failure scenario, impact, and a concise fix direction. Separate verified defects from assumptions. If none are found, say so and note any significant review limits. Do not edit code during a review unless asked.
