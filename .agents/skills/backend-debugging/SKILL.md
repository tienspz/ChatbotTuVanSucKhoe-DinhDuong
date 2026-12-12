---
name: backend-debugging
description: Diagnose backend bugs, failing tests, build/runtime errors, integration problems, and unexpected behavior before changing code.
---

# Backend Debugging

1. Reproduce the issue or capture the exact error, inputs, environment, and observed behavior. Read the full relevant trace and logs.
2. Trace the request/data flow across boundaries and compare with a known-good path. Check recent changes, configuration, and dependency assumptions.
3. State one evidence-based root-cause hypothesis and test it with the smallest safe experiment. Do not stack speculative fixes or treat symptoms as causes.
4. Add a focused regression test or reproducible check when possible; make the minimal root-cause fix.
5. Re-run the reproduction, focused tests, and relevant broader checks. If evidence is insufficient or the issue is not reproducible, report that rather than guessing.
