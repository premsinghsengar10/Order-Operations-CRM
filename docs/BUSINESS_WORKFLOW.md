# Approved Business Workflow

The corrected Mermaid source below is retained from the supplied architecture files without changing its business rules. It is also available at `architecture/Corrected_Operational_Workflow.mmd`.

```mermaid
flowchart TD
    A[Shopify Orders Sync] --> P{Payment Method?}
    P -->|Prepaid| PRE[Prepaid: Yet-To-Book]
    P -->|COD| COD[COD: Yet-To-Book]
    subgraph CS[1. CUSTOMER SUPPORT TEAM]
      PRE --> PRE_DEC{Support decision}
      PRE_DEC -->|Cancel| PRE_CAN[Cancel + reason recorded]
      PRE_DEC -->|Confirm| PRE_BILL[Generate bill directly<br/>No Uniware]
      PRE_BILL --> PRE_ATT{Bill attached?}
      PRE_ATT -->|No| PRE_HOLD[Pending bill attachment]
      PRE_ATT -->|Yes| PRE_READY[Ready for warehouse handoff]
      COD --> COD_DEC{Support outcome}
      COD_DEC -->|Not confirmed| NC[Record reason]
      NC --> RETRY[Retry call]
      RETRY --> RETRY_OK{Confirmed on retry?}
      RETRY_OK -->|Yes| COD_CONF[COD confirmed]
      RETRY_OK -->|No| RETRY_HOLD[Record outcome reason<br/>Pending follow-up]
      COD_DEC -->|Cancel| COD_CAN[Cancel + reason recorded]
      COD_DEC -->|Confirm checks| CHECKS{Check result}
      CHECKS -->|Address issue| ADDR[Call again]
      ADDR --> ADDR_OK{Address resolved?}
      ADDR_OK -->|Yes| COD_CONF
      ADDR_OK -->|No| ADDR_HOLD[Record reason<br/>Pending follow-up]
      CHECKS -->|High amount to book| HIGH{Customer decision}
      HIGH -->|Cancel| HIGH_CAN[Cancel + reason recorded]
      HIGH -->|Agrees to prepaid| CONVERT[Convert payment mode to prepaid]
      CONVERT --> PRE_BILL
      CHECKS -->|All clear| COD_CONF
      COD_CONF --> BOOK[Day 1 - same day:<br/>Book in Uniware + Shiprocket]
      BOOK --> ASSIGN[Shiprocket assigns courier<br/>Tracking ID auto-added]
      ASSIGN --> COD_BILL[Generate COD bill]
      COD_BILL --> SUBMIT{Bill submitted?}
      SUBMIT -->|No| COD_HOLD[Pending bill submission]
      SUBMIT -->|Yes| COD_READY[Ready for warehouse handoff]
    end
    subgraph WH[2. WAREHOUSE TEAM]
      COD_READY --> COD_GATE{COD gate:<br/>bill submitted}
      COD_GATE -->|Not dispatched| COD_ND[Not dispatched<br/>Reason recorded]
      COD_GATE -->|Dispatched| COD_DONE[Dispatched<br/>Tracking ID from Uniware/Shiprocket]
      PRE_READY --> PRE_GATE{Prepaid gate:<br/>bill attached}
      PRE_GATE -->|Not dispatched| PRE_ND[Not dispatched<br/>Reason recorded]
      PRE_GATE -->|Dispatched| PRE_TRACK{Courier + tracking ID<br/>added by Warehouse?}
      PRE_TRACK -->|No| PRE_TRACK_NO[Record reason<br/>Tracking incomplete]
      PRE_TRACK -->|Yes| PRE_DONE[Dispatched<br/>Courier + tracking ID saved]
    end
    subgraph CRM[3. PICKUP SERVICE & CRM AUTO-TRACKING]
      COD_DONE --> COD_PICK[Next day: assigned courier<br/>expected to collect product]
      PRE_DONE --> PRE_PICK[Courier pickup / handover]
      COD_PICK --> PICK_GATE{Pickup scan received<br/>within expected window?}
      PRE_PICK --> PICK_GATE
      PICK_GATE -->|No| PICK_PENDING[Not picked up / pickup pending<br/>Missed-pickup alert]
      PICK_GATE -->|Yes| CRM_FETCH[CRM tracking engine<br/>auto-fetches by courier + tracking ID]
      PICK_PENDING --> CRM_FETCH
      CRM_FETCH --> IN_TRANSIT[In-transit]
      CRM_FETCH --> OFD[Out for delivery]
      CRM_FETCH --> DELIVERED[Delivered to customer]
      CRM_FETCH --> RTO_TRANSIT[RTO in-transit]
      RTO_TRANSIT --> RTO_DONE[RTO delivered<br/>RTO reason recorded]
    end
```

## Workflow notes

- “Yet To Book” is the initial support queue label for both payment methods, although only confirmed COD enters carrier booking.
- Failed confirmation and unresolved address issues remain follow-up work with reasons retained.
- High-value COD conversion changes payment method to prepaid before direct bill generation.
- Warehouse dispatch requires the payment-specific bill gate. A not-dispatched outcome requires a reason.
- Pickup is an independently observed operational state. Never infer In Transit from dispatch or elapsed time.
- Returns and reverse logistics are broader PRD scope and do not replace this forward-order workflow.

