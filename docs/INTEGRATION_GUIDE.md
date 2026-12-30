# Integration Guide

## Status

No provider adapter or credentials are configured. The architecture specification explicitly requires current provider versions, scopes, terms, rate limits, webhook behavior, and account capabilities to be verified before live implementation.

## Adapter contract

Each adapter should expose typed operations, normalize provider errors, attach a correlation/idempotency key, redact secrets, and distinguish confirmed success, retryable failure, permanent failure, and uncertain outcome. Reconcile uncertain outcomes before retrying create/book operations. Keep provider payloads for bounded audit/debug retention while minimizing PII.

## Required readiness checklist

1. Obtain official current API documentation and confirm permitted account access.
2. Confirm auth, scopes, credential expiry/rotation, rate limits, pagination, and timeouts.
3. Obtain sanitized request/response/webhook fixtures and verify signatures/retries.
4. Confirm booking idempotency and how courier/AWB assignment is returned.
5. Confirm bill generation/submission semantics and warehouse handoff data.
6. Confirm carrier tracking coverage and event correction/timestamp behavior.
7. Create adapter fixtures/contract tests for duplicate events, timeouts, invalid credentials, and unknown statuses.
8. Configure credentials through secret management; never commit actual values.

Shopify ingests orders and webhooks idempotently. Uniware and Shiprocket are used for COD booking only. Prepaid bypasses Uniware. Carrier tracking must use official/supported authorized APIs first. Any fallback requires provider-specific terms review and documentation; do not bypass access controls.

