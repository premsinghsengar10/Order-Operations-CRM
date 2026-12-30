# Repository instructions

- Read `skills/order-lifecycle/SKILL.md` and `docs/PROJECT_CONTEXT.md` before changing code.
- Read `docs/BUSINESS_WORKFLOW.md` before changing order or shipment behavior.
- Inspect the implementation and its dependencies before proposing or making changes.
- Preserve working functionality and never silently change approved business rules.
- Update relevant architecture, API, database, workflow, and changelog documentation with meaningful changes.
- Keep secrets out of source control; use environment configuration and placeholders in examples.
- Enforce organization scoping and role permissions for tenant data.
- Run relevant tests before declaring a task complete; never claim tests passed unless run.
- Keep provider integrations behind adapters. An attempted request is not proof of successful booking, dispatch, billing, or delivery.

