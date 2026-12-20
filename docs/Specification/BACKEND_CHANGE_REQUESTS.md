# Backend change request — complete the kitchen on a PAID table's release

Status: **requested; not edited in the client.** Contract re-read from the pulled
`C:\dev\savdo\MXSellBackend` at `ae311d6` (read-only; nothing there was changed).

## Owner's question (2026-11-12)

> `UNFINISHED_ITEMS` — buni olib tashlashning iloji yo'qmi, yoki backendchidan so'rasam yechim
> beradimi?

Short answer: **do not delete the guard.** Removing it would let an *unpaid* table be "closed" and
would leave the kitchen day ledger and ticket states half-written. The correct change is to make
release **auto-complete the kitchen only when the bill is `PAID`**. That is a small, additive,
migration-free change entirely on the server; the client needs no edit.

## Why the guard exists (evidence)

`apps/kitchen/v2/routes_orders.py::release` (`POST /kitchen/v2/orders/{id}/release`):

```python
unfinished = [i.id for i in order.items if q3(i.waiting_qty) + q3(i.preparing_qty) + q3(i.ready_qty) > 0]
if unfinished:
    raise E.conflict("UNFINISHED_ITEMS", "Tayyorlanayotgan yoki olib chiqilmagan taomlar bor",
                     {"item_ids": unfinished})
```

It is the only thing stopping an **unpaid** bill from being closed by releasing food nobody paid
for. If it is removed wholesale, `financial_status == "UNPAID"` orders with a non-zero total would
fall through to the `ORDER_UNPAID` check (fine) — but an unpaid order whose total is still being
built could also slip through the `handed/total == 0` branch and be `CANCELLED` while a cook is
still working. It also leaves `waiting/preparing/ready` non-zero forever, so `kitchen_status`
never becomes terminal and the day ledger (`CONSUME`) is never written.

The three writes are split across roles (`apps/kitchen/v2/transport.py::PERMISSIONS`):

| Permission | OWNER | MANAGER | CASHIER | WAITER | COOK |
|---|---|---|---|---|---|
| `tickets.start_ready` | yes | no | no | no | yes |
| `kitchen.handover` (table order) | yes | yes | **no** (takeaway only) | yes | no |
| `places.release` | yes | yes | yes | yes | no |

So a cashier/waiter cannot clear the kitchen, and `AGENTS.md` forbids release silently *becoming* a
handover inside the client. This is why the fix belongs on the server, where one transaction can do
all three consistently.

## Requested change (exact, drop-in)

### 1. Add a helper next to `_take` in `apps/kitchen/v2/routes_orders.py`

```python
async def _serve_remaining(session: AsyncSession, ctx: Ctx, order: KitchenOrder,
                           items: list[KitchenOrderItem], op: str) -> None:
    """Release-time completion for a PAID bill: mark the still-open portions as
    prepared and handed, and CONSUME the daily portions exactly like `handover`.

    Only called when `order.financial_status == "PAID"`; the caller guarantees it.
    """
    days: dict[int, D.KitchenDay] = {}
    tickets: set[int] = set()
    for item in items:
        q = q3(item.waiting_qty) + q3(item.preparing_qty) + q3(item.ready_qty)
        if q <= ZERO:
            continue
        item.waiting_qty = ZERO
        item.preparing_qty = ZERO
        item.ready_qty = ZERO
        item.handed_qty = q3(item.handed_qty) + q
        bump(item)
        O.sync_v1_status(item)
        if item.ticket_id is not None:
            tickets.add(item.ticket_id)
        if item.day_id is not None:
            day = days.get(item.day_id) or (
                await session.execute(select(D.KitchenDay).where(D.KitchenDay.id == item.day_id))
            ).scalar_one_or_none()
            if day is not None and day.status == "OPEN":
                days[item.day_id] = day
                await D.move(session, ctx, day, item.product_id, item.station_id, "CONSUME", q,
                             reason=f"Buyurtma #{order.id} (to'langan hisob bo'shatildi)",
                             order_id=order.id, item_id=item.id, operation_id=op,
                             finite=item.availability_mode == "FINITE")
    for tid in tickets:
        t = await O.get_ticket(session, ctx, tid, lock=True)
        t.status = O.ticket_status_of([i for i in order.items if i.ticket_id == tid])
        bump(t)
        emit(ctx, session, "ticket.changed", station_id=t.station_id, order_id=order.id,
             ticket_id=t.id, version=t.version, payload={"status": t.status})
```

### 2. Replace the guard inside `release.run`

```python
        unfinished = [i for i in order.items
                      if q3(i.waiting_qty) + q3(i.preparing_qty) + q3(i.ready_qty) > 0]
        if unfinished:
            if order.financial_status != "PAID":
                # An unpaid bill must never be closed by discarding food.
                raise E.conflict("UNFINISHED_ITEMS",
                                 "Tayyorlanayotgan yoki olib chiqilmagan taomlar bor",
                                 {"item_ids": [i.id for i in unfinished]})
            # PAID and the guest is leaving: completing the food IS the release.
            await _serve_remaining(session, ctx, order, unfinished, op)
        O.recompute_order(order)
```

Everything after this line in the route is unchanged: it already marks open tickets `COMPLETED`,
releases the seating, sets the place FREE/RESERVED, bumps the order and emits
`order.changed`/`occupancy.changed`. `expected_version`, `customer_departed: true`, the idempotency
key and the `orders.return`/`reversals` flows are untouched.

## Why this is safe

- **Only `PAID`.** An `UNPAID` order still gets exactly the old 409; no food can be written off
  before it is paid for. The `ORDER_UNPAID` branch below is unchanged.
- **Explicit operator intent.** The route still requires `customer_departed: true` and one
  `Idempotency-Key`; a release is never triggered by settle, a shift close or a timer.
- **Ledger stays exact.** `_serve_remaining` calls `D.move(..., "CONSUME")` per item, the same call
  `handover` makes, so `reserved/consumed` and `kitchen_day_movements` match a normal handover.
- **States stay consistent.** Each item's buckets are zeroed and `sync_v1_status` sets `SERVED`; each
  ticket is recomputed and the route then marks them `COMPLETED`. `kitchen_status` becomes
  `COMPLETED`, so `recompute_order` can close the order.
- **No schema, no migration, no new route, no changed request/response** — existing clients keep
  working. A device that used to show the 409 now simply gets the released order.
- **Reversible.** The helper is only additive; gating it on `PAID` can be switched off by restoring
  the three-line guard.

## Acceptance tests (add `tests/test_kitchen_release_autocomplete.py`)

```python
# Pseudocode of the test cases; use the existing kitchen v2 fixtures.
def test_paid_order_with_waiting_portions_releases_and_serves():
    # order PAID, item waiting=2, ticket PENDING
    resp = client.post(f"/api/v1/kitchen/v2/orders/{oid}/release",
                       json={"expected_version": v, "customer_departed": True},
                       headers={"Idempotency-Key": "rel-paid-1"})
    assert resp.status_code == 200
    body = resp.json()
    item = body["items"][0]
    assert item["waiting_quantity"] == "0.000"
    assert item["ready_quantity"] == "0.000"
    assert item["handed_quantity"] == "2.000"
    assert body["status"] == "CLOSED"
    assert body["occupancy_status"] == "RELEASED"
    assert all(t["status"] == "COMPLETED" for t in body["tickets"])
    # the day ledger recorded CONSUME, exactly like a normal handover
    assert movement(type="CONSUME", product=pid, quantity="2.000")

def test_unpaid_order_with_waiting_portions_still_refuses():
    # order UNPAID, item waiting=1
    resp = client.post(...release...)
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "UNFINISHED_ITEMS"
    # nothing written
    assert item.waiting_quantity == "1.000" and item.handed_qty == 0

def test_release_is_idempotent_after_completion():
    # same Idempotency-Key twice -> 200 replay, no second CONSUME movement
```

## Client impact (none)

- `LiveDiningV2Repository.releaseOrder` already shows whatever the server answers; after this lands a
  cashier/waiter release simply succeeds instead of showing `UNFINISHED_ITEMS`.
- The OWNER composite (`completeKitchenAndRelease`, shipped in F17) still works; it will just find no
  open portions on the second attempt. It can be simplified later if desired.
- The wait/403 and "no release before payment" rules are unchanged.

## Message to send to the backend developer (copy/paste)

> `POST /api/v1/kitchen/v2/orders/{id}/release` refuses a **PAID** bill with `409 UNFINISHED_ITEMS`
> whenever any line still has `waiting/preparing/ready > 0`. In our restaurants the cook often only
> reads the printed kitchen ticket and never taps the phone, so those quantities stay open and the
> table can never be freed — even though the guest has paid and left.
>
> Please add the release-time completion above: when `financial_status == "PAID"`, zero
> `waiting/preparing/ready`, add the total to `handed_qty`, `sync_v1_status`, `CONSUME` each portion in
> the open kitchen day (same call `handover` uses), recompute each ticket, and continue with the
> existing release body. **Keep the 409 exactly as-is for an `UNPAID` order.** No schema, route or
> response change is needed; the two code snippets and three tests are in
> `docs/BACKEND_CHANGE_REQUESTS.md`. Read-only reference: `apps/kitchen/v2/routes_orders.py::release`,
> `::handover`, `apps/kitchen/v2/days.py::move`, `apps/kitchen/v2/orders.py::sync_v1_status`.

## Files that would change (partner side)

- `apps/kitchen/v2/routes_orders.py` — add `_serve_remaining`, change the guard as above.
- `tests/test_kitchen_release_autocomplete.py` (new) — the three cases above.
