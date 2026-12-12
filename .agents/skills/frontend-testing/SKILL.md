---
name: frontend-testing
description: Test web UI behavior in a real browser with Playwright. Use for E2E tests, browser regressions, forms, navigation, responsive behavior, accessibility smoke checks, or visual verification.
---

# Frontend Testing with Playwright

1. Inspect the existing test runner, scripts, fixtures, and Playwright version first; follow repository conventions and avoid adding dependencies without need.
2. Test user-observable behavior and important flows, not implementation details. Keep each test independent and make setup and cleanup explicit.
3. Prefer accessible locators (`getByRole`, `getByLabel`, `getByText`) and Playwright's auto-waiting assertions. Avoid arbitrary sleeps, brittle CSS/XPath selectors, and shared mutable test state.
4. Cover meaningful success, validation, empty, loading, and failure states. Check keyboard interaction and responsive layouts when relevant.
5. Run the focused test first, then the appropriate broader suite and checks. Diagnose failures from evidence; do not mask flakiness with retries or longer timeouts.
6. Use available browser tools for visual verification when appropriate. Do not claim a browser run or screenshot that was not actually performed.
