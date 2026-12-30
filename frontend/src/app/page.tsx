"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

type Order = {
  id: string; source: string; external_order_id: string; customer_name: string;
  customer_email: string | null; customer_phone: string | null; currency: string;
  total_amount: string; payment_method: "COD" | "PREPAID"; support_status: string;
  status: string; bill_status: string; bill_reference: string | null;
  courier_name: string | null; tracking_number: string | null; created_at: string;
  bill_document: { id: string; filename: string; file_size: number; uploaded_at: string } | null;
  items: { id: string; name: string; sku?: string | null; quantity: number; unit_price: string }[];
};
type TimelineEvent = { id: string; action: string; actor_user_id: string | null; reason: string | null; changes: Record<string, unknown>; created_at: string };
type Actor = { full_name: string; email: string; organization_name: string; role: string; must_change_password: boolean };
type Member = { user_id: string; full_name: string; email: string; role: string; must_change_password: boolean };
type DashboardSummary = { total_orders: number; cod_orders: number; prepaid_orders: number; orders_by_status: Record<string, number>; shipments_by_status: Record<string, number> };
type Shipment = { id: string; order_id: string; status: string; courier_name: string; tracking_number: string };
type TrackingEvent = { id: string; raw_status: string; normalized_status: string; location: string | null; reason: string | null; source: string; occurred_at: string };
type ReturnRequest = { id: string; order_id: string; customer_reason: string; status: string; created_at: string; items: { product_name: string; quantity: number; reason: string }[] };
type AnalyticsSummary = { cohort: { from: string; to: string }; orders: { total: number; cod: number; prepaid: number; confirmation_rate: number; cancellation_rate: number; cod_to_prepaid_conversions: number }; billing: { pending_attachment_or_submission: number }; shipments: { total: number; delivery_success_rate: number; rto_rate: number } };

async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API}${path}`, { ...options, credentials: "include", headers: { "Content-Type": "application/json", ...(options.headers ?? {}) } });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : error.detail?.code ?? `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

const label = (value: string) => value.replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
const money = (order: Order) => new Intl.NumberFormat("en-IN", { style: "currency", currency: order.currency }).format(Number(order.total_amount));
const when = (value: string) => new Date(value).toLocaleString();

export default function Home() {
  const [actor, setActor] = useState<Actor | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [selected, setSelected] = useState<Order | null>(null);
  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [returnRequests, setReturnRequests] = useState<ReturnRequest[]>([]);
  const [activeView, setActiveView] = useState("orders");
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const [analyticsRows, setAnalyticsRows] = useState<Record<string, unknown>[]>([]);
  const [analyticsFrom, setAnalyticsFrom] = useState(new Date(Date.now() - 6 * 86400000).toISOString().slice(0, 10));
  const [analyticsTo, setAnalyticsTo] = useState(new Date().toISOString().slice(0, 10));
  const [returnItemId, setReturnItemId] = useState("");
  const [returnReason, setReturnReason] = useState("");
  const [shipment, setShipment] = useState<Shipment | null>(null);
  const [trackingEvents, setTrackingEvents] = useState<TrackingEvent[]>([]);
  const [trackingForm, setTrackingForm] = useState({ raw_status: "", normalized_status: "PICKED_UP", occurred_at: "", location: "", reason: "" });
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState("");
  const [paymentFilter, setPaymentFilter] = useState("");
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [showCreate, setShowCreate] = useState(false);
  const [showTeam, setShowTeam] = useState(false);
  const [members, setMembers] = useState<Member[]>([]);
  const [memberForm, setMemberForm] = useState({ full_name: "", email: "", role: "SUPPORT", initial_password: "" });
  const [newPassword, setNewPassword] = useState("");
  const [currentPassword, setCurrentPassword] = useState("");
  const [action, setAction] = useState("");
  const [reason, setReason] = useState("");
  const [billReference, setBillReference] = useState("");
  const [billPdf, setBillPdf] = useState<File | null>(null);
  const [billInputKey, setBillInputKey] = useState(0);
  const [uniwareReference, setUniwareReference] = useState("");
  const [shiprocketReference, setShiprocketReference] = useState("");
  const [courier, setCourier] = useState("");
  const [tracking, setTracking] = useState("");
  const [orderForm, setOrderForm] = useState({ external_order_id: "", customer_name: "", total_amount: "", payment_method: "COD" });

  const refreshOrders = useCallback(async () => {
    const query = new URLSearchParams({ limit: "100" });
    if (search.trim()) query.set("search", search.trim());
    if (paymentFilter) query.set("payment_method", paymentFilter);
    const [rows, metrics, returns] = await Promise.all([api<Order[]>(`/orders?${query}`), api<DashboardSummary>("/dashboard/summary"), api<ReturnRequest[]>("/returns?limit=100")]);
    setOrders(rows);
    setSummary(metrics);
    setReturnRequests(returns);
    setSelected((current) => current ? rows.find((order) => order.id === current.id) ?? current : null);
  }, [search, paymentFilter]);

  const refreshActor = useCallback(async () => {
    const data = await api<ActorResponseShape>("/auth/me");
    setActor(data);
    await refreshOrders();
  }, [refreshOrders]);

  useEffect(() => { refreshActor().catch(() => setActor(null)); }, [refreshActor]);
  useEffect(() => {
    if (showTeam) api<Member[]>("/auth/members").then(setMembers).catch((error) => setMessage(error.message));
  }, [showTeam]);
  useEffect(() => {
    if (!selected) { setTimeline([]); return; }
    api<TimelineEvent[]>(`/orders/${selected.id}/timeline`).then(setTimeline).catch((error) => setMessage(error.message));
  }, [selected?.id, orders]);
  useEffect(() => {
    let cancelled = false;
    setShipment(null); setTrackingEvents([]);
    if (!selected || selected.status !== "DISPATCHED") return;
    api<Shipment[]>("/shipments?limit=200").then((rows) => {
      const found = rows.find((item) => item.order_id === selected.id);
      if (!cancelled && found) {
        setShipment(found);
        api<TrackingEvent[]>(`/shipments/${found.id}/events`).then((events) => { if (!cancelled) setTrackingEvents(events); }).catch((error) => setMessage(error.message));
      }
    }).catch((error) => setMessage(error.message));
    return () => { cancelled = true; };
  }, [selected?.id, selected?.status]);
  useEffect(() => {
    if (activeView !== "analytics") return;
    const query = `from=${encodeURIComponent(analyticsFrom)}&to=${encodeURIComponent(analyticsTo)}`;
    Promise.all([api<AnalyticsSummary>(`/analytics/summary?${query}`), api<Record<string, unknown>[]>(`/analytics/daily-orders?${query}`), api<Record<string, unknown>[]>(`/analytics/couriers?${query}`), api<Record<string, unknown>[]>(`/analytics/team?${query}`)])
      .then(([data, daily, couriers, team]) => { setAnalytics(data); setAnalyticsRows([...daily.map((row) => ({ kind: "Daily orders", ...row })), ...couriers.map((row) => ({ kind: "Courier", ...row })), ...team.map((row) => ({ kind: "Team action", ...row }))]); })
      .catch((error) => setMessage(error.message));
  }, [activeView, analyticsFrom, analyticsTo]);

  const totals = useMemo(() => {
    const states = summary?.orders_by_status ?? {};
    return { all: summary?.total_orders ?? orders.length, cod: summary?.cod_orders ?? orders.filter((o) => o.payment_method === "COD").length,
      prepaid: summary?.prepaid_orders ?? orders.filter((o) => o.payment_method === "PREPAID").length,
      attention: (states.YET_TO_BOOK ?? 0) + (states.PENDING_FOLLOW_UP ?? 0) + (states.PENDING_BOOKING ?? 0) + (states.PENDING_BILL_ATTACHMENT ?? 0) + (states.PENDING_BILL_SUBMISSION ?? 0) };
  }, [orders, summary]);
  const visibleOrders = useMemo(() => activeView === "warehouse" ? orders.filter((order) => ["READY_FOR_WAREHOUSE_HANDOFF", "NOT_DISPATCHED"].includes(order.status))
    : activeView === "tracking" ? orders.filter((order) => order.status === "DISPATCHED") : orders, [activeView, orders]);
  const selectedStageIndex = !selected ? -1 : selected.status === "DISPATCHED" ? 3
    : ["READY_FOR_WAREHOUSE_HANDOFF", "NOT_DISPATCHED"].includes(selected.status) ? 2
    : ["PENDING_BILL_ATTACHMENT", "BOOKED_PENDING_BILL", "PENDING_BILL_SUBMISSION"].includes(selected.status) ? 1 : 0;

  async function authenticate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setMessage("");
    const data = new FormData(event.currentTarget);
    try {
      if (authMode === "register") {
        await api("/auth/register", { method: "POST", body: JSON.stringify({ organization_name: data.get("organization_name"), organization_slug: data.get("organization_slug"), full_name: data.get("full_name"), email: data.get("email"), password: data.get("password") }) });
      } else {
        await api("/auth/token", { method: "POST", body: JSON.stringify({ email: data.get("email"), password: data.get("password") }) });
      }
      await refreshActor(); setMessage("");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  async function signOut() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    setActor(null); setOrders([]); setSelected(null);
  }

  async function updatePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      await api<void>("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) });
      setCurrentPassword(""); setNewPassword(""); await refreshActor(); setMessage("Password updated.");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  async function addMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      await api<Member>("/auth/members", { method: "POST", body: JSON.stringify(memberForm) });
      setMembers(await api<Member[]>("/auth/members"));
      setMemberForm({ full_name: "", email: "", role: "SUPPORT", initial_password: "" });
      setMessage("Team member added. They must change the initial password after signing in.");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  async function createOrder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setMessage("");
    try {
      await api<Order>("/orders", { method: "POST", body: JSON.stringify({ ...orderForm, source: "MANUAL", currency: "INR", shipping_address: {}, items: [], total_amount: Number(orderForm.total_amount) }) });
      setShowCreate(false); setOrderForm({ external_order_id: "", customer_name: "", total_amount: "", payment_method: "COD" });
      await refreshOrders(); setMessage("Order added to the support queue.");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  function actionOptions(order: Order) {
    if (order.status === "YET_TO_BOOK") return ["confirm", "not_confirmed", "address_issue", "convert_to_prepaid", "cancel"];
    if (order.status === "PENDING_FOLLOW_UP") return ["retry_confirmed", "retry_failed", "address_resolved", "convert_to_prepaid", "cancel"];
    if (order.status === "PENDING_BOOKING") return ["booking_confirmed"];
    if (order.status === "PENDING_BILL_SUBMISSION") return ["bill_submitted"];
    return [];
  }

  async function submitSupportAction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!selected || !action) return; setBusy(true); setMessage("");
    try {
      const payload = { action, reason: reason || undefined,
        uniware_reference: uniwareReference || undefined, shiprocket_reference: shiprocketReference || undefined,
        courier_name: courier || undefined, tracking_number: tracking || undefined };
      const updated = await api<Order>(`/orders/${selected.id}/support`, { method: "POST", body: JSON.stringify(payload) });
      setSelected(updated); setAction(""); setReason(""); setUniwareReference(""); setShiprocketReference(""); setCourier(""); setTracking("");
      await refreshOrders(); setMessage("Order updated and recorded in its timeline.");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  async function uploadBillPdf(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!selected || !billPdf) return; setBusy(true); setMessage("");
    try {
      const form = new FormData(); form.append("file", billPdf); if (billReference.trim()) form.append("bill_reference", billReference.trim());
      const response = await fetch(`${API}/orders/${selected.id}/bill`, { method: "POST", credentials: "include", body: form });
      if (!response.ok) { const error = await response.json().catch(() => ({})); throw new Error(typeof error.detail === "string" ? error.detail : `Bill upload failed (${response.status})`); }
      const updated = await response.json() as Order; setSelected(updated); setBillPdf(null); setBillReference(""); setBillInputKey((value) => value + 1);
      await refreshOrders(); setMessage(updated.payment_method === "COD" ? "COD bill PDF uploaded. Submit it to clear the warehouse gate." : "Prepaid bill PDF attached. Order is ready for warehouse handoff.");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  async function dispatch(dispatched: boolean) {
    if (!selected) return; setBusy(true); setMessage("");
    try {
      const updated = await api<Order>(`/orders/${selected.id}/dispatch`, { method: "POST", body: JSON.stringify({ dispatched,
        reason: reason || undefined, courier_name: courier || undefined, tracking_number: tracking || undefined }) });
      setSelected(updated); setReason(""); setCourier(""); setTracking(""); await refreshOrders();
      setMessage(dispatched ? "Dispatch recorded. Pickup is now pending until a carrier scan arrives." : "Not dispatched; reason recorded.");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  async function addTrackingEvent(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!shipment) return; setBusy(true); setMessage("");
    try {
      const result = await api<{ duplicate: boolean; current_status: string }>(`/shipments/${shipment.id}/events`, { method: "POST", body: JSON.stringify({ raw_status: trackingForm.raw_status,
        normalized_status: trackingForm.normalized_status, occurred_at: new Date(trackingForm.occurred_at).toISOString(), location: trackingForm.location || undefined,
        reason: trackingForm.reason || undefined, source: "MANUAL" }) });
      setShipment({ ...shipment, status: result.current_status });
      setTrackingEvents(await api<TrackingEvent[]>(`/shipments/${shipment.id}/events`));
      await refreshOrders(); setMessage(result.duplicate ? "Duplicate tracking event ignored." : result.current_status === trackingForm.normalized_status ? "Tracking event recorded and shipment status updated." : "Event retained in history; current status did not change.");
      setTrackingForm({ raw_status: "", normalized_status: "PICKED_UP", occurred_at: "", location: "", reason: "" });
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  async function createReturnRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!selected || !returnItemId) return; setBusy(true); setMessage("");
    try {
      await api<ReturnRequest>("/returns", { method: "POST", body: JSON.stringify({ order_id: selected.id,
        customer_reason: returnReason, items: [{ order_item_id: returnItemId, quantity: 1, reason: returnReason }] }) });
      setReturnReason(""); setReturnItemId(""); await refreshOrders(); setMessage("Return request recorded for review.");
    } catch (error) { setMessage((error as Error).message); }
    finally { setBusy(false); }
  }

  if (!actor) return <main className="auth-shell">
    <section className="auth-card">
      <div className="brand"><span className="brand-mark">O</span><span>Order Operations</span></div>
      <p className="eyebrow">SECURE WORKSPACE</p><h1>{authMode === "login" ? "Sign in" : "Create your workspace"}</h1>
      <p className="subhead">Manage support decisions and warehouse handoff from one order timeline.</p>
      <form className="stack" onSubmit={authenticate}>
        {authMode === "register" && <>
          <label>Organization name<input name="organization_name" required minLength={2} /></label>
          <label>Workspace URL slug<input name="organization_slug" required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" placeholder="your-brand" /></label>
          <label>Your name<input name="full_name" required minLength={2} /></label>
        </>}
        <label>Work email<input name="email" type="email" autoComplete="email" required /></label>
        <label>Password<input name="password" type="password" autoComplete={authMode === "login" ? "current-password" : "new-password"} minLength={authMode === "register" ? 12 : 1} required /></label>
        {message && <p className="error" role="alert">{message}</p>}
        <button className="primary" disabled={busy}>{busy ? "Please waitâ€¦" : authMode === "login" ? "Sign in" : "Create workspace"}</button>
      </form>
      <button className="text-button" onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setMessage(""); }}>{authMode === "login" ? "Create a new workspace" : "Already have an account? Sign in"}</button>
      <p className="auth-foot">New registrations create an owner account. Ask your administrator for a team account.</p>
    </section>
  </main>;

  if (actor.must_change_password) return <main className="auth-shell"><section className="auth-card"><div className="brand"><span className="brand-mark">O</span><span>Order Operations</span></div><p className="eyebrow">ACCOUNT SECURITY</p><h1>Change your initial password</h1><p className="subhead">Your organization administrator provided a temporary password. Set a new password to continue.</p><form className="stack" onSubmit={updatePassword}><label>Current password<input type="password" autoComplete="current-password" minLength={12} value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label><label>New password<input type="password" autoComplete="new-password" minLength={12} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required /></label>{message && <p className="error" role="alert">{message}</p>}<button className="primary" disabled={busy}>Update password</button></form><button className="text-button" onClick={signOut}>Sign out</button></section></main>;

  return <main className="shell">
    <header className="topbar">
      <div className="brand"><span className="brand-mark">O</span><span>Order Operations</span></div>
      <div className="user-menu"><div><strong>{actor.organization_name}</strong><small>{actor.full_name} Â· {label(actor.role)}</small></div><button className="outline" onClick={signOut}>Sign out</button></div>
    </header>
    <section className="intro"><div><p className="eyebrow">ORDER MANAGEMENT</p><h1>Order lifecycle workspace</h1><p className="subhead">Support, billing, and warehouse handoff in one auditable queue.</p></div><div className="button-row">{["OWNER", "ADMIN"].includes(actor.role) && <button className="outline create-button" onClick={() => setShowTeam(true)}>Team access</button>}{["OWNER", "ADMIN", "SUPPORT"].includes(actor.role) && <button className="primary create-button" onClick={() => setShowCreate(true)}>+ Add order</button>}</div></section>
    {message && <div className="toast" role="status">{message}<button onClick={() => setMessage("")}>Ã—</button></div>}
    <section className="metrics">
      {[{ label: "Orders", value: totals.all, tone: "blue" }, { label: "COD", value: totals.cod, tone: "amber" }, { label: "Prepaid", value: totals.prepaid, tone: "green" }, { label: "Need attention", value: totals.attention, tone: "violet" }].map((metric) => <article className="metric" key={metric.label}><span className={`metric-dot ${metric.tone}`} /><span>{metric.label}</span><strong>{metric.value}</strong></article>)}
    </section>
    <nav className="view-tabs" aria-label="Operational dashboards">{[["orders", "Orders"], ["warehouse", "Warehouse"], ["tracking", "Tracking"], ["returns", "Returns"], ["analytics", "Analytics"], ["stages", "How stages work"]].map(([key, name]) => <button key={key} className={activeView === key ? "active" : ""} onClick={() => setActiveView(key)}>{name}</button>)}</nav>
    <div className={`workspace-grid ${activeView === "stages" ? "stages-active" : ""}`}>
      {activeView === "stages" && <section className="stage-guide"><div className="guide-heading"><div><p className="eyebrow">ORDER LIFECYCLE GUIDE</p><h2>How an order moves through the workspace</h2><p>Each stage records a real action. The next step appears only after its required evidence is saved.</p></div><button className="primary" onClick={() => setActiveView("orders")}>Open orders</button></div>
        <div className="stage-rail">{[{n:"01",title:"Support",body:"Confirm the customer and address, record a follow-up reason, convert eligible COD orders, or cancel with a reason."},{n:"02",title:"Bill document",body:"Attach the order bill as a PDF. Prepaid orders clear this gate when attached; COD orders still need submission."},{n:"03",title:"Warehouse",body:"After the correct bill gate, record dispatch. Prepaid dispatch needs a warehouse courier and tracking number."},{n:"04",title:"Pickup and tracking",body:"Dispatch starts at Pickup Pending. A carrier scan advances it; dispatch time alone never means In Transit."},{n:"05",title:"Delivery or return",body:"Record delivery or RTO from carrier evidence. Delivered orders can enter the return and inspection workflow."}].map((stage)=><article className="stage-card" key={stage.n}><span>{stage.n}</span><h3>{stage.title}</h3><p>{stage.body}</p></article>)}</div>
        <div className="payment-lanes"><article className="lane-card prepaid-lane"><div className="lane-tag">PREPAID</div><h3>Direct to bill attachment</h3><p>Yet To Book <b>→</b> Support confirms <b>→</b> Bill PDF attached <b>→</b> Ready for warehouse</p><small>Prepaid bypasses Uniware. Warehouse enters courier and tracking when dispatching.</small></article><article className="lane-card cod-lane"><div className="lane-tag">CASH ON DELIVERY</div><h3>Booking before bill submission</h3><p>Yet To Book <b>→</b> Support confirms <b>→</b> Provider booking confirmed <b>→</b> Bill PDF uploaded and submitted</p><small>COD requires confirmed Uniware and Shiprocket booking data before bill creation. Warehouse keeps the booked tracking details.</small></article></div>
        <div className="guide-note"><strong>Keep the evidence with the transition.</strong><span>Bill PDFs are stored with the tenant-scoped order record, and the upload is audited. Provider calls and carrier webhooks are not connected in this local MVP.</span></div>
      </section>}
      {activeView === "returns" && <section className="orders-panel"><div className="panel-heading"><div><h2>Returns & reverse logistics</h2><p>Return requests, inspection, refunds, and exchanges</p></div><button className="icon-button" onClick={() => refreshOrders().catch((error) => setMessage(error.message))}>â†»</button></div><div className="table-wrap"><table><thead><tr><th>Return</th><th>Order</th><th>Items</th><th>Customer reason</th><th>Status</th><th>Requested</th></tr></thead><tbody>{returnRequests.map((item) => <tr key={item.id} onClick={() => { const original = orders.find((order) => order.id === item.order_id); if (original) setSelected(original); }}><td><strong>{item.id.slice(0, 8)}</strong></td><td>{orders.find((order) => order.id === item.order_id)?.external_order_id ?? item.order_id.slice(0, 8)}</td><td>{item.items.map((line) => `${line.product_name} Ã— ${line.quantity}`).join(", ")}</td><td>{item.customer_reason}</td><td><span className="status-pill pending">{label(item.status)}</span></td><td>{new Date(item.created_at).toLocaleDateString()}</td></tr>)}{!returnRequests.length && <tr><td colSpan={6} className="empty">No return requests yet.</td></tr>}</tbody></table></div><p className="panel-footnote">Review, reverse-shipment, inspection, refund, and exchange commands are exposed in the API docs. Returns require carrier evidence of delivery.</p></section>}
      {activeView === "analytics" && <section className="orders-panel analytics-panel"><div className="panel-heading"><div><h2>Analytics & reports</h2><p>Order-created date cohort</p></div></div><div className="filters date-filters"><label>From<input type="date" value={analyticsFrom} onChange={(event) => setAnalyticsFrom(event.target.value)} /></label><label>To<input type="date" value={analyticsTo} onChange={(event) => setAnalyticsTo(event.target.value)} /></label></div>{analytics && <div className="analytics-cards">{[{name:"Orders",value:analytics.orders.total},{name:"Confirmation",value:`${Math.round(analytics.orders.confirmation_rate*100)}%`},{name:"Cancellation",value:`${Math.round(analytics.orders.cancellation_rate*100)}%`},{name:"COD â†’ prepaid",value:analytics.orders.cod_to_prepaid_conversions},{name:"Pending bills",value:analytics.billing.pending_attachment_or_submission},{name:"Delivery success",value:`${Math.round(analytics.shipments.delivery_success_rate*100)}%`},{name:"RTO rate",value:`${Math.round(analytics.shipments.rto_rate*100)}%`}].map((metric)=><article className="metric" key={metric.name}><span>{metric.name}</span><strong>{metric.value}</strong></article>)}</div>}<div className="table-wrap"><table><thead><tr><th>Report group</th><th>Details</th></tr></thead><tbody>{analyticsRows.map((row,index)=><tr key={`${String(row.kind)}-${index}`}><td>{String(row.kind)}</td><td>{Object.entries(row).filter(([key])=>key!=="kind").map(([key,value])=>`${label(key)}: ${String(value)}`).join(" Â· ")}</td></tr>)}</tbody></table></div></section>}
      {!(["returns", "analytics", "stages"].includes(activeView)) && <section className="orders-panel">

        <div className="panel-heading"><div><h2>Orders</h2><p>Search the current operational queue</p></div><button className="icon-button" onClick={() => refreshOrders().catch((error) => setMessage(error.message))} aria-label="Refresh orders">â†»</button></div>
        <div className="filters"><input aria-label="Search orders" placeholder="Search order, customer, phone, trackingâ€¦" value={search} onChange={(event) => setSearch(event.target.value)} /><select aria-label="Payment filter" value={paymentFilter} onChange={(event) => setPaymentFilter(event.target.value)}><option value="">All payments</option><option value="COD">COD</option><option value="PREPAID">Prepaid</option></select></div>
        <div className="table-wrap"><table><thead><tr><th>Order</th><th>Customer</th><th>Payment</th><th>Status</th><th>Amount</th></tr></thead><tbody>
          {visibleOrders.map((order) => <tr key={order.id} className={selected?.id === order.id ? "selected-row" : ""} onClick={() => { setSelected(order); setAction(""); }}><td><strong>#{order.external_order_id}</strong><small>{order.source} Â· {new Date(order.created_at).toLocaleDateString()}</small></td><td>{order.customer_name}<small>{order.customer_phone || order.customer_email || "â€”"}</small></td><td><span className={`payment-pill ${order.payment_method.toLowerCase()}`}>{order.payment_method}</span></td><td><span className={`status-pill ${order.status === "DISPATCHED" ? "good" : order.status === "CANCELLED" ? "muted" : "pending"}`}>{label(order.status)}</span></td><td>{money(order)}</td></tr>)}
          {!visibleOrders.length && <tr><td colSpan={5} className="empty">No orders in this queue.</td></tr>}
        </tbody></table></div>
      </section>}
      <aside className="detail-panel">
        {!selected ? <div className="detail-empty"><span>â†–</span><strong>Select an order</strong><p>Its details, timeline, and available workflow actions will appear here.</p></div> : <>
          <div className="detail-title"><div><p className="eyebrow">ORDER DETAIL</p><h2>#{selected.external_order_id}</h2></div><button className="icon-button" onClick={() => setSelected(null)} aria-label="Close order detail">Ã—</button></div>
          <div className="detail-customer"><strong>{selected.customer_name}</strong><span>{selected.customer_email || selected.customer_phone || "Customer contact not supplied"}</span><b>{money(selected)}</b></div>
          <div className="workflow-stepper" aria-label="Order stage">{["Support", "Bill", "Warehouse", "Tracking"].map((step, index) => <div key={step} className={index <= selectedStageIndex ? "complete" : ""}><span>{String(index + 1).padStart(2, "0")}</span><small>{step}</small></div>)}</div>
          <div className="detail-states"><div><small>Payment</small><strong>{selected.payment_method}</strong></div><div><small>Bill</small><strong>{label(selected.bill_status)}</strong></div><div><small>Order status</small><strong>{label(selected.status)}</strong></div></div>
          {selected.courier_name && <div className="tracking-card"><small>COURIER / TRACKING</small><strong>{selected.courier_name}</strong><span>{selected.tracking_number}</span><em>{shipment ? `Shipment: ${label(shipment.status)}` : "Shipment record loading"}</em></div>}
          {shipment && <section className="action-card"><h3>Shipment event timeline</h3>{trackingEvents.length ? trackingEvents.slice().reverse().map((event) => <div className="timeline-event" key={event.id}><span className="timeline-dot"/><div><strong>{label(event.normalized_status)} Â· {event.source}</strong><small>{when(event.occurred_at)}{event.location ? ` Â· ${event.location}` : ""}</small>{event.reason && <p>{event.reason}</p>}</div></div>) : <p className="hint">No carrier scan has been recorded. Pickup Pending is distinct from In Transit.</p>}
            {actor && ["OWNER", "ADMIN", "WAREHOUSE"].includes(actor.role) && <form className="stack tracking-entry" onSubmit={addTrackingEvent}><h3>Record a tracking correction</h3><label>Carrier status text<input value={trackingForm.raw_status} onChange={(event) => setTrackingForm({ ...trackingForm, raw_status: event.target.value })} required /></label><label>Normalized status<select value={trackingForm.normalized_status} onChange={(event) => setTrackingForm({ ...trackingForm, normalized_status: event.target.value })}>{["PICKED_UP", "IN_TRANSIT", "OUT_FOR_DELIVERY", "DELIVERED", "RTO_IN_TRANSIT", "RTO_DELIVERED", "EXCEPTION", "UNKNOWN"].map((status) => <option key={status} value={status}>{label(status)}</option>)}</select></label><label>Event time<input type="datetime-local" value={trackingForm.occurred_at} onChange={(event) => setTrackingForm({ ...trackingForm, occurred_at: event.target.value })} required /></label><label>Location<input value={trackingForm.location} onChange={(event) => setTrackingForm({ ...trackingForm, location: event.target.value })} /></label>{trackingForm.normalized_status === "RTO_DELIVERED" && <label>RTO reason<input value={trackingForm.reason} onChange={(event) => setTrackingForm({ ...trackingForm, reason: event.target.value })} required /></label>}<button className="outline" disabled={busy}>Record event</button></form>}
          </section>}
          {shipment?.status === "DELIVERED" && ["OWNER", "ADMIN", "SUPPORT"].includes(actor.role) && <form className="action-card" onSubmit={createReturnRequest}><h3>Request a return</h3><p className="hint">Return requests are limited to delivered orders and remaining item quantities.</p><label>Order item<select value={returnItemId} onChange={(event) => setReturnItemId(event.target.value)} required><option value="">Choose item</option>{selected.items.map((item) => <option key={item.id} value={item.id}>{item.name} × {item.quantity}</option>)}</select></label><label>Customer reason<input value={returnReason} onChange={(event) => setReturnReason(event.target.value)} required /></label><button className="outline" disabled={busy}>Submit return request</button></form>}
          {selected.bill_document && <section className="action-card bill-card"><div><h3>Bill PDF attached</h3><p className="hint">{selected.bill_document.filename} · {Math.max(1, Math.round(selected.bill_document.file_size / 1024))} KB</p></div><a className="outline link-button" href={`${API}/orders/${selected.id}/bill`} target="_blank" rel="noreferrer">Open PDF</a></section>}
          {["PENDING_BILL_ATTACHMENT", "BOOKED_PENDING_BILL"].includes(selected.status) && ["OWNER", "ADMIN", "SUPPORT"].includes(actor.role) && <form className="action-card bill-upload" onSubmit={uploadBillPdf}><h3>{selected.payment_method === "COD" ? "Upload COD bill PDF" : "Attach prepaid bill PDF"}</h3><p className="hint">PDF only, up to 10 MB. {selected.payment_method === "COD" ? "After upload, submit the bill to clear the warehouse gate." : "Attaching the PDF clears the prepaid bill gate."}</p><label>Bill PDF<input key={billInputKey} type="file" accept="application/pdf,.pdf" onChange={(event) => setBillPdf(event.target.files?.[0] ?? null)} required /></label><label>Bill reference <span className="optional-label">Optional</span><input value={billReference} onChange={(event) => setBillReference(event.target.value)} placeholder="Use the invoice number if available" /></label><button className="primary full" disabled={busy || !billPdf}>{busy ? "Uploading…" : "Upload bill PDF"}</button></form>}
          {returnRequests.filter((item) => item.order_id === selected.id).length > 0 && <section className="action-card"><h3>Return requests for this order</h3>{returnRequests.filter((item) => item.order_id === selected.id).map((item) => <p className="hint" key={item.id}>{label(item.status)} · {item.customer_reason}</p>)}</section>}          {actionOptions(selected).length > 0 && <form className="action-card" onSubmit={submitSupportAction}><h3>{selected.status === "PENDING_BILL_SUBMISSION" ? "Submit COD bill" : "Customer support action"}</h3><label>Action<select value={action} onChange={(event) => setAction(event.target.value)} required><option value="">Choose action</option>{actionOptions(selected).map((option) => <option key={option} value={option}>{label(option)}</option>)}</select></label>
            {action && ["cancel", "not_confirmed", "retry_failed", "address_issue"].includes(action) && <label>Reason<input value={reason} onChange={(event) => setReason(event.target.value)} required /></label>}
            {action && ["booking_confirmed"].includes(action) && <><p className="hint">Enter references after the booking is confirmed in both providers.</p><label>Uniware reference<input value={uniwareReference} onChange={(event) => setUniwareReference(event.target.value)} required /></label><label>Shiprocket reference<input value={shiprocketReference} onChange={(event) => setShiprocketReference(event.target.value)} required /></label><label>Courier<input value={courier} onChange={(event) => setCourier(event.target.value)} required /></label><label>Tracking number<input value={tracking} onChange={(event) => setTracking(event.target.value)} required /></label></>}
            {action && <button className="primary full" disabled={busy}>{busy ? "Savingâ€¦" : "Save action"}</button>}
          </form>}
          {["READY_FOR_WAREHOUSE_HANDOFF", "NOT_DISPATCHED"].includes(selected.status) && ["OWNER", "ADMIN", "WAREHOUSE"].includes(actor.role) && <div className="action-card"><h3>Warehouse dispatch</h3>{selected.payment_method === "COD" ? <p className="hint">COD courier and tracking are retained from the confirmed booking.</p> : <><label>Courier<input value={courier} onChange={(event) => setCourier(event.target.value)} /></label><label>Tracking number<input value={tracking} onChange={(event) => setTracking(event.target.value)} /></label></>}<label>Reason for not dispatching<input value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Required only when not dispatched" /></label><div className="button-row"><button className="outline" disabled={busy} onClick={() => dispatch(false)}>Not dispatched</button><button className="primary" disabled={busy} onClick={() => dispatch(true)}>Mark dispatched</button></div></div>}
          <div className="timeline"><div className="panel-heading"><div><h3>Activity timeline</h3><p>Audited by user and time</p></div></div>{timeline.length ? timeline.slice().reverse().map((event) => <div className="timeline-event" key={event.id}><span className="timeline-dot"/><div><strong>{label(event.action)}</strong><small>{when(event.created_at)}</small>{event.reason && <p>{event.reason}</p>}</div></div>) : <p className="hint">No activity recorded yet.</p>}</div>
        </>}
      </aside>
    </div>
    {showCreate && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowCreate(false); }}><form className="modal" onSubmit={createOrder}><div className="panel-heading"><div><p className="eyebrow">MANUAL ENTRY</p><h2>Add an order</h2></div><button type="button" className="icon-button" onClick={() => setShowCreate(false)}>Ã—</button></div><p className="hint">New orders enter Yet To Book. Store integration sync is not connected yet.</p><label>External order ID<input value={orderForm.external_order_id} onChange={(event) => setOrderForm({ ...orderForm, external_order_id: event.target.value })} required /></label><label>Customer name<input value={orderForm.customer_name} onChange={(event) => setOrderForm({ ...orderForm, customer_name: event.target.value })} required /></label><label>Order amount (INR)<input type="number" min="0" step="0.01" value={orderForm.total_amount} onChange={(event) => setOrderForm({ ...orderForm, total_amount: event.target.value })} required /></label><label>Payment method<select value={orderForm.payment_method} onChange={(event) => setOrderForm({ ...orderForm, payment_method: event.target.value })}><option value="COD">COD</option><option value="PREPAID">Prepaid</option></select></label><div className="button-row"><button type="button" className="outline" onClick={() => setShowCreate(false)}>Cancel</button><button className="primary" disabled={busy}>Create order</button></div></form></div>}
    {showTeam && <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowTeam(false); }}><section className="modal team-modal"><div className="panel-heading"><div><p className="eyebrow">ORGANIZATION</p><h2>Team access</h2></div><button className="icon-button" onClick={() => setShowTeam(false)}>Ã—</button></div><div className="member-list">{members.map((member) => <div className="member-row" key={member.user_id}><div><strong>{member.full_name}</strong><small>{member.email}{member.must_change_password ? " Â· password change required" : ""}</small></div><span className="status-pill pending">{label(member.role)}</span></div>)}</div><form className="stack member-form" onSubmit={addMember}><h3>Add a teammate</h3><label>Name<input value={memberForm.full_name} onChange={(event) => setMemberForm({ ...memberForm, full_name: event.target.value })} required /></label><label>Email<input type="email" value={memberForm.email} onChange={(event) => setMemberForm({ ...memberForm, email: event.target.value })} required /></label><label>Role<select value={memberForm.role} onChange={(event) => setMemberForm({ ...memberForm, role: event.target.value })}>{["SUPPORT", "WAREHOUSE", "VIEWER", ...(actor.role === "OWNER" ? ["ADMIN"] : [])].map((role) => <option key={role} value={role}>{label(role)}</option>)}</select></label><label>Initial password<input type="password" minLength={12} value={memberForm.initial_password} onChange={(event) => setMemberForm({ ...memberForm, initial_password: event.target.value })} required /></label><p className="hint">Share the initial password securely. Teammates must change it at first sign in.</p><button className="primary" disabled={busy}>Add team member</button></form></section></div>}
  </main>;
}

type ActorResponseShape = Actor & { user_id: string; organization_id: string };
