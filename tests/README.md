# Test suite

Run the backend tests from the repository root:

```powershell
py -m pytest -q tests
```

`test_workflow.py` covers domain transition rules, and `test_bill_documents.py`
covers PDF validation. `test_flow_api.py` exercises the implemented HTTP
workflows against an isolated SQLite database: COD booking and bill submission,
prepaid billing and warehouse dispatch, support follow-up/cancellation/payment
conversion, shipment tracking and RTO, returns/reverse logistics, refunds, and
exchange completion. The flow tests also cover key role checks, idempotency,
late tracking events, and workflow gates.

