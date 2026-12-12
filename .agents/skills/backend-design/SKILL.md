---
name: backend-design
description: Design backend services, APIs, data models, and integrations. Use for system design, API contracts, service boundaries, persistence choices, or architecture decisions; not for frontend-only design.
---

# Backend Design

1. Ground the design in the repository, consumers, existing contracts, and stated constraints. Separate known facts from assumptions.
2. Define the key use cases, request/response or event contracts, ownership boundaries, and expected failure behavior before choosing components.
3. Consider authorization, validation, data integrity, transactions, concurrency, idempotency, privacy, and observability at the relevant boundaries.
4. Address compatibility and evolution: API versioning, schema migrations, retries, and rollback where they affect the design.
5. Compare only viable options, state material trade-offs, and choose the simplest design that meets the requirements. Avoid speculative infrastructure and unnecessary abstractions.
6. Present a concise design with boundaries, data flow, failure handling, and decisions that need confirmation. Do not implement unless asked.
