# MX Food — backend change requests

Updated: 2026-11-21. Backendchiga yuboriladigan tanlangan talablar.

## Scope va holat

Ushbu hujjatda **2, 3, 4, 6, 7, 8, 9, 10 va 11**-so‘rovlar bor. Oldingi raqamlar
havolalar buzilmasligi uchun saqlandi. Bajarilgan 1-so‘rov va bu topshiriqqa
kiritilmagan 5-so‘rov chiqarildi.

| Request | Vazifa |
|---|---|
| 2 | Jobi yaratilmagan yopilgan sotuv uchun chek yaratish |
| 3 | Bo‘limsiz taom yo‘nalishi va bir stol/stansiya ticketlari |
| 4 | To‘lov vaqtida chek chiqarish tanlovi |
| 6 | Xato yopilgan oshxona kunini qayta ochish |
| 7 | Chek hujjatida birlik va tarixiy xizmat foizi |
| 8 | Windows reliziga SHA-256, size va immutable release URL |
| 9 | Bot uchun cheklangan read-only delegation |
| 10 | Tarkibi tanlanadigan taomlar: Bishteks |
| 11 | Kassirning stolli self-service sotuvi, oshxona ticketsiz |

**Muhim:** eski bo‘limlardagi kod/live misollar o‘sha tekshiruv paytidagi dalildir;
bugungi deploy holati qayta tekshirilmagan. `requested` — hujjatdagi holat,
backendda albatta yo‘q degani emas. Backendchi avval mavjud implementatsiyani
tekshirib, bajarilgan bandlarni qayta yozmasin. Endpoint va yangi maydonlar
kelishiladigan taklifdir; mavjud retail va oddiy taom oqimlari saqlansin.

Har band uchun kontrakt/OpenAPI, test natijasi va deploy holati alohida berilsin.
Backend tayyorligi Flutter integratsiyasi ham tayyor degani emas.

---
# Backend change request 2 � print a receipt for an already-closed sale

Status: **requested; not edited in the client.** Contract re-read from the pulled
`C:\dev\savdo\MXSellBackend` (read-only; nothing there was changed or run).

## The gap (evidence)

`apps/kitchen/v2/routes_orders.py::settle` enqueues the receipt **only if the branch route exists**:

```python
jobs = await PR.enqueue(session, ctx, branch_id=ctx.branch_id, document_type=PR.DOC_RECEIPT,
                        source_id=sale.id, document_version=1, order_id=order.id,
                        document=PR.bill_document(...))
```

`apps/kitchen/v2/printing.py::enqueue` returns `[]` when the route is missing, disabled, or the
printer is inactive:

```python
route = await route_for(session, branch_id, document_type, station_id)
if route is None or not route.enabled:
    return []
printer = await active_printer(session, branch_id, route.printer_id)
if printer is None:
    return []
```

So a bill can be paid while **no `SALE_RECEIPT` job is ever created**. After that:

- `POST /orders/{id}/prebill` cannot help: `orders.py::ensure_open` refuses a closed order with
  `409 ORDER_NOT_OPEN`, and a prebill is not a receipt anyway.
- `POST /print/jobs/{id}/copies` needs an **existing** job id, so it cannot help when none exists.
- `POST /print/jobs` does not exist; there is no route that creates a job from a sale.

The client therefore cannot print a receipt for that paid bill without inventing an endpoint, and it
does **not** reopen the order, fake a settlement or substitute a prebill. The receipt screen says so
plainly.

## Requested contract (additive, no change to existing behaviour)

`POST /api/v1/kitchen/v2/sales/{sale_id}/receipt-jobs` � create (or return the existing) `SALE_RECEIPT`
job for a closed sale from its stored snapshot.

- Permission: `print.manage` (a manager/owner may reprint on behalf; a cashier may be granted it).
- Branch: the sale's own branch; a foreign/unknown sale ? 404.
- Body: `{ "reason": string(1..500) }`.
- `Idempotency-Key` is required and used exactly as the other v2 mutations (`transport.idempotent`).
- Behaviour: read the sale and the order it belongs to; if a non-copy `SALE_RECEIPT` job already
  exists for `source_id = sale.id`, return it (`Idempotency-Replayed`-style) instead of creating a
  duplicate; otherwise build the document with the **same** `PR.bill_document(...)` the settlement
  used (`paid`/`debt` from the sale) and enqueue one job on the branch's `SALE_RECEIPT` route.
- Refusals: `PRINT_ROUTING_MISSING` when the branch route/printer is absent; `SALE_NOT_FOUND`; never
  touches `financial_status`, `status`, occupancy, kitchen state or the kitchen day. It takes no
  money and creates no sale.
- Answer: `{ "id", "branch_id", "printer_id", "document_type": "SALE_RECEIPT", "source_id",
  "document_version", "status", "attempt", "created_at", "copy_of": null, "version" }` � the same
  `PR.job_out` shape the client already parses.

Equivalent alternative: accept `POST /print/jobs` with `{document_type: "SALE_RECEIPT", source_id,
reason}` and the same guards. Any endpoint is fine as long as it is additive, keyed, versioned and
prints from the **stored sale snapshot** (never a recomputed total).

## What the client already does (no further work needed)

- COPY of an existing job: `POST /print/jobs/{id}/copies`, one key, reconcile, pending intent
  survives restart, blocked while a job is PENDING/SENDING.
- Missing-job state: stated in the receipt screen (`receipt.noJob`), with the exact reason above.
- The client will wire the new endpoint once it exists, keeping one key per intent and the server
  total untouched.

## Files (partner side)

- `apps/kitchen/v2/routes_print.py` � the new route.
- `apps/kitchen/v2/printing.py` � reuse `bill_document`/`enqueue` (already public).
- `tests/test_print_sale_receipt.py` (new) � paid sale with no job creates one; a second call with the
  same key returns the same job; a sale with an existing job returns it; a missing route answers
  `PRINT_ROUTING_MISSING`; the order/settlement is unchanged.


# Backend change request 3 - a dish without a kitchen section and one ticket per table

Status: **requested; not edited in the client.** Contract re-read from the pulled
`C:\dev\savdo\MXSellBackend` (read-only; nothing there was changed or run).

## Symptom (owner, 2026-11-13)

One table, two dishes sent together. The cook queue showed **two cards**: one for
`Oshxona` and one for `Umumiy`; only the `Oshxona` ticket printed. The owner expects
all of one table's kitchen dishes on **one** ticket that one cook can take.

## What the code does today (evidence)

`apps/kitchen/v2/routes_orders.py::send_items`:

```python
station_id = setting.station_id if setting else None      # dish with no setting -> None
...
if station_id not in tickets:
    t = KitchenTicket(..., station_id=station_id, course=course, ...)
```

- A dish whose `KitchenProductSetting.station_id` is `NULL` becomes a ticket with
  `station_id = None`. `printing.enqueue(..., station_id=None)` looks for a route
  with `station_id IS NULL`, and the client can only configure routes per real
  station id, so **no printer can ever match it**. The ticket still appears in the
  cook queue as `Umumiy` and cannot be printed. That is exactly the reported
  "shorva printed, osh did not".
- `course = max(course)+1` per send, and the ticket key is `(station_id, course)`.
  A second send to the same table is therefore a **new ticket for the same station**,
  which is the "two cards for one table" half of the report.

## Requested contract

1. **Reject an unroutable dish at send, or give it a destination.**
   Preferred: `POST /orders/{id}/items` answers `400 STATION_REQUIRED` with
   `{product_ids: [...]}` when a fresh line's product has no
   `KitchenProductSetting.station_id`, so the waiter learns before the guest waits.
   Alternative (if the restaurant wants a fallback): a branch-level
   `KITCHEN_TICKET` route with `station_id IS NULL` that the client can configure,
   printed by an explicitly chosen printer.

2. **One active ticket per order + station.** When a ticket for the same
   `order_id` and `station_id` is still `PENDING`/`READY` (not `COMPLETED`), append
   the new lines to it (bump its `document_version`) instead of opening a new
   `course` ticket. A genuinely new course can still be requested explicitly with a
   `new_course: true` flag in the body. This gives one document/card per table and
   section, which is what the cook sees on paper.

## Client behaviour until this lands (already shipped)

- The send's answer is inspected: a ticket the server built with `station_id: null`
  is reported by dish name on the waiter screen ("� printerga chiqmaydi").
- The cook card shows why an `Umumiy` ticket has no paper.
- The client never invents a station from a product or printer name.

## Files (partner side)

- `apps/kitchen/v2/routes_orders.py` - the station check and the ticket-reuse branch.
- `apps/kitchen/v2/schemas.py` - optional `new_course` flag.
- `tests/test_kitchen_send_station_required.py` and
  `tests/test_kitchen_send_ticket_reuse.py`.


# Backend change request 4 - a settle-time "print receipt" choice on `SettleIn`

Status: **requested; not edited in the client.** `SettleIn` was re-read READ-ONLY in the pulled
`C:\dev\savdo\MXSellBackend\apps\kitchen\v2\schemas.py` (nothing there was changed or run).

## The gap (evidence)

```python
class SettleIn(BaseModel):
    model_config = STRICT
    expected_version: int = Field(ge=0)
    sale_external_id: Optional[str] = Field(None, min_length=1, max_length=100)
    pos_station_id: Optional[int] = None
    customer_id: Optional[int] = None
    debt_due_date: Optional[date] = None
    payments: list[SettlePaymentIn] = Field(min_length=1, max_length=20)
    cash_received: Money = Field(default=Decimal("0.00"))
    change_amount: Money = Field(default=Decimal("0.00"))
```

There is no field that asks the server to **not** enqueue a `SALE_RECEIPT`. `settle` enqueues one
whenever the branch's KASSA route/printer exists, so the staff app cannot honestly offer a per-sale
"print receipt" switch: a client-side toggle would be a no-op. F23 therefore **removed** the
toggle (it was a lie) and the settlement sheet states the server owns the job. The reference
client's `_printReceipt` is a local per-sale flag gating its own dispatcher, not this contract.

## Requested contract (additive, default preserves today's behaviour)

Add one optional field to `SettleIn`:

```python
print_receipt: bool = Field(
    True,
    description="True (default) - enqueue the SALE_RECEIPT as today. False - settle normally but "
                "skip the receipt job for this sale.",
)
```

Semantics:
- `true` or omitted: **exactly today's behaviour** (enqueue when the route/printer exists). No
  existing caller changes.
- `false`: the sale, payments, debt, ledger and shift totals are written exactly as usual; the only
  difference is that `printing.enqueue(...)` is not called for `DOC_RECEIPT`. Do **not** suppress a
  `PREBILL` or kitchen document - only the sale receipt.
- Permission: unchanged from settle (`orders.settle` / the existing cashier rule). A role that may
  settle may choose.
- Idempotency: unchanged. On an `Idempotency-Key` replay the response must be identical, including
  `print_jobs`, and must not create a second job.
- The response's existing `print_jobs` array is the truth the client reads: it is empty when
  `print_receipt: false` (or no route), and holds the new job otherwise.

### Request/response examples

```http
POST /api/v1/kitchen/v2/orders/41/settle
Idempotency-Key: settle-41-1700000000
Content-Type: application/json

{ "expected_version": 7, "payments": [{ "payment_type": "CASH", "amount": "45000.00",
  "cashbox_id": 1 }], "print_receipt": false }
```

```json
200 OK
{ "sale": { "...": "..." }, "order": { "...": "..." }, "print_jobs": [], "operation_id": "..." }
```

A replay with the same key returns the same body and `print_jobs: []`; it never creates a job.

## Client impact after this lands

The settlement sheet will show one switch mapped 1:1 to this field (default on), keep reporting
`receiptJobCreated` from the returned `print_jobs`, and keep one `Idempotency-Key` per settlement so a
retry/reconcile cannot create a second job. Until then this band is **BACKEND DEPENDENCY**, not DONE:
the client must not show a switch the server ignores.

## Files (partner side)

- `apps/kitchen/v2/schemas.py` - the optional `print_receipt` field.
- `apps/kitchen/v2/routes_orders.py::settle` - skip the `DOC_RECEIPT` enqueue when it is `false`.
- `tests/test_settle_print_receipt.py` (new) - default unchanged; `false` writes the sale but no job;
  a replay with the same key is idempotent; a missing route still answers `print_jobs: []`.


# Backend change request 6 - reopen a kitchen day closed by mistake, same date

Status: **requested; not edited in the client.** Contract re-read READ-ONLY in
`C:\\dev\\savdo\\MXSellBackend\\apps\\kitchen\\v2\\{routes_days.py,models.py,days.py}`.

## Symptom and evidence

The owner closed the daily kitchen shift in the morning and could not reopen it the same day: "Kunlik
smenani yopdim, hali keyingi kun bo'lmagani uchun yana ocholmayapman."

The verified contract has **one day per branch + date**, enforced by a unique index
(`KitchenDay.__table_args__`: `uq_kitchen_days_branch_date`), and `POST /days` refuses when:

```python
if body.business_date > today_local(): raise E.bad("BUSINESS_DATE_FUTURE", ...)
if await D.get_open_day(session, ctx.branch_id) is not None:
    raise E.conflict("KITCHEN_DAY_ALREADY_OPEN", ...)
...
except IntegrityError: raise E.conflict("KITCHEN_DAY_EXISTS", ...)
```

`close_day` sets `status="CLOSED"` and there is **no** route to set it back to OPEN. So a day closed by
mistake on the current business date cannot be continued, and the operator is stuck until the next
date. Quantities, receipts, sales and the immutable movement history all still exist on the closed
day; nothing is lost, it is only unreachable for editing.

This is confirmed **separate** from the two other flows:
- **Kassa shift**: `POST /stations/{id}/open` has no date gate; a Z-closed station (or a plain closed
  one) can be opened again the same day, and the Z report stays frozen. No client or backend change
  needed.
- **Attendance**: `attendance/start` only refuses while an OPEN session exists
  (`ATTENDANCE_ALREADY_OPEN`); after `attendance/end` the same person can start again the same day.
  No change needed.

## Requested contract (additive, keeps Z/history immutable)

`POST /api/v1/kitchen/v2/days/{day_id}/reopen` — reopen a closed day **on its own business date only**.

- Permission: `days.manage` (same as open/close).
- Preconditions: the day's `business_date == today_local()` for the branch; the day `status == CLOSED`;
  no other OPEN day exists in the branch (the existing unique partial index already guarantees this).
  Otherwise `409 DAY_REOPEN_NOT_TODAY` / `409 DAY_ALREADY_OPEN` / `404 DAY_NOT_FOUND`.
- Body: `{ "expected_version": int, "reason": string(1..500) }` plus the usual `Idempotency-Key`.
- Behaviour: set `status="OPEN"`, clear `closed_at`/`closed_by`/`close_reason`, bump `version`, and
  write an audit row (a `KitchenDayMovement` of type `REOPEN`, or an audit entry) naming the actor and
  reason. **Do not** reset balances, delete movements, reverse a `WRITE_OFF`/`CARRY_OUT`, or change any
  sale. If the day was closed with write-off, the written-off quantities stay written off (they are
  real stock already removed); the reopened day simply continues from the same balance rows.
- The previous Z/shift reports and every movement remain exactly as recorded.
- Answer: the day object (`day_out`), like `POST /days`.
- A replay with the same key returns the same answer and does not reopen twice.

### Example

```http
POST /api/v1/kitchen/v2/days/88/reopen
Idempotency-Key: day-reopen-88-1700000000
Content-Type: application/json

{ "expected_version": 3, "reason": "Kun xato bilan yopildi" }
```

```json
200 OK
{ "id": 88, "branch_id": 5, "business_date": "2026-11-16", "status": "OPEN", "version": 4, ... }
```

## Client behaviour until this lands

The kitchen-day screen maps `KITCHEN_DAY_EXISTS` / `DAY_ALREADY_CLOSED` to a precise message: the
contract keeps one day per date and there is no reopen path, the closed day's quantities and history
are untouched, and the operator should contact the administrator (this request). The client never
flips a closed day to OPEN locally and never recomputes a closed report.

## Files (partner side)

- `apps/kitchen/v2/routes_days.py` - the new route.
- `apps/kitchen/v2/schemas.py` - `DayReopenIn`.
- `tests/test_kitchen_day_reopen.py` (new) - reopen today's closed day preserves balances/movements;
  a past/future date is refused; another open day blocks; replay is idempotent; a Z/closed report is
  unchanged.


# Backend change request 7 - the bill document needs the line unit and the historical service rate

Status: **requested; not edited in the client.** Contract re-read READ-ONLY in
`C:\\dev\\savdo\\MXSellBackend\\apps\\kitchen\\v2\\{printing.py,routes_orders.py,models.py,pricing.py}`.

## Symptoms and evidence

The printed KASSA receipt had no unit and no service percentage:

```python
def bill_document(order, items, *, place_name, paid, debt, title) -> dict:
    ...
    "lines": [{
        "product_name": i.product_name,
        "quantity": qty_str(...),
        "unit_price": money_str(i.price), "amount": money_str(i.amount),
        "returned_quantity": ..., "strike_through": ...,
    } ...],
    "totals": {"subtotal": ..., "discount": ..., "service": ..., "total": ..., "paid": ..., "debt": ...},
```

- **No `unit`.** `KitchenOrderItem` has no unit column, and `bill_document` does not read the
  product's unit (`GET /kitchen/v2/menu` exposes `unit`, but the job document does not carry it). The
  receipt must not guess "porsiya"/"dona" from a product name, so with this payload the quantity row
  prints the number only.
- **No rate.** `order.service_rate` and `pricing.totals_out` exist
  (`service_rate_percent`), but `bill_document` does not include them, so the receipt cannot print
  "Xizmat haqi (12%)" from the historical snapshot. The client prints the label and the server's
  exact amount, never an invented 12%.

## Requested additions (additive, no behaviour change)

1. Per line, add the product's unit as recorded:
   ```python
   "unit": <product.unit or "">,   # same value `item_out`/menu gives
   ```
   (Read it once per product for the items, not per line N+1.)
2. At the document root, add the historical rate and the frozen totals:
   ```python
   "service_rate": money_str(order.service_rate or 0),          # percent string, e.g. "12.00"
   "service_rate_percent": str(q2(order.service_rate or 0)),   # alias if you prefer one name
   ```
   `order.service_rate` is the snapshot written at first send
   (`pricing.snapshot`), so it is the rate actually applied to this order, not today's setting. A `0`
   or absent value must stay `0`/absent (the receipt then prints no percentage).

## Client behaviour until this lands

The receipt prints `qty` (and the unit only when a line carries one), the exact `unit_price` and
`amount`, and `Xizmat haqi` with the server's amount. When `service_rate` is present it prints
`Xizmat haqi (12%)` from that value; otherwise the plain label. No percentage is computed client-side.

## Files (partner side)

- `apps/kitchen/v2/printing.py::bill_document` - add `unit` per line and `service_rate` at the root.
- `tests/test_print_bill_document_units_rate.py` (new) - the document carries each product's unit and
  the frozen `order.service_rate`; a `0` rate stays `0`.

# Backend change request 8 - the desktop update endpoint needs app=food, an immutable URL, a checksum and a size

Status: **requested; the client works around it and documents the limits.** The public
`GET /api/v1/app/version` was read from the deployed OpenAPI
(`https://market.mxsoft.uz/openapi.json`) and from the pulled
`C:\dev\savdo\MXSellBackend\apps\desktop_update\{routes,schemas,models}.py` (READ-ONLY).
The deployed service already answers correctly:

```text
GET /api/v1/app/version            -> {"app":"pos",   "version":"1.6.4","url":"http://market.mxsoft.uz/api/v1/app/download", "mandatory":true}
GET /api/v1/app/version?app=godex  -> {"app":"godex", "version":"1.2.2","url":"http://market.mxsoft.uz/api/v1/app/download?app=godex","mandatory":true}
GET /api/v1/app/version?app=food   -> 404  (no release published yet - the normal first state)
GET /api/v1/app/version?app=foo    -> 400
```

The schema is `VersionInfoResponse { app, version, url, notes, mandatory }` and
`VersionRegister.app` is `^(pos|godex|food)$`, so the `food` slot is already accepted by the API.
`POST /api/v1/app/version/upload` (multipart: `version`, `notes`, `mandatory`, `app`, `file`)
is the SUPERADMIN publish route.

## What MX Food already does with this contract

- Calls only `?app=food`, unauthenticated, with no bearer token and no cookie. A `pos`/`godex`
  answer, or a body whose `app` is not `food`, is **refused** - there is no fallback to the till's
  release.
- Treats `404` as "reliz hali chiqarilmagan" (a normal state) and a transport failure as
  "serverga ulanib bo'lmadi"; neither is ever shown as "yangilanish yo'q".
- Compares version names numerically, then the `+build` number, and never installs an equal or
  older release.
- Upgrades the advertised `http://` download address to **https** on the same host (the deployed
  API still prints `http://`), follows at most 5 https redirects, and never sends the account token
  to the download host.
- Verifies the downloaded ZIP against `update-manifest.json` inside the package: app `food`,
  platform `windows`, arch `x64`, production channel, the exact EXE name, the exact version/build
  the server offered, and a SHA-256 + size for every file. This proves the package was not swapped
  for a different release between "latest" and the download.

## Remaining gaps (why a server change is still wanted)

1. **No checksum in the answer.** `VersionInfoResponse` carries no SHA-256, so the app cannot verify
   the ZIP against the server's own record; it can only verify the package against its own manifest.
   A manifest check is integrity, not authenticity: someone who can replace the ZIP can also replace
   the manifest.
2. **No size.** The app enforces its own 400 MB cap; the server cannot warn a 3G till before the
   transfer starts.
3. **`url` is not immutable per release.** In `proxy` mode the answer points at
   `/api/v1/app/download?app=food`, which always streams the *current latest* release. A release that
   is withdrawn or superseded while a download is running can serve different bytes than the one the
   user approved. The manifest version check catches the common "newer release published in between"
   case and refuses it, but the ideal is a URL that is pinned to the exact release id.

## Requested additions (additive, existing clients keep working)

Extend `VersionInfoResponse` with three optional fields:

```python
class VersionInfoResponse(BaseModel):
    app: str = "pos"
    version: str
    url: str
    notes: Optional[str] = None
    mandatory: bool = False
    # NEW - additive, all optional so pos/godex keep working unchanged:
    release_id: Optional[int] = None      # DesktopAppVersion.id
    sha256: Optional[str] = None          # SHA-256 of the exact ZIP served
    size_bytes: Optional[int] = None      # its exact size
```

Store `size_bytes`/`sha256` in `DesktopAppVersion` (two nullable columns; filled by
`/version/upload` from the bytes it already reads, and by `/version` when the CI object is
registered) and add a per-release download route:

```text
GET /api/v1/app/download?app=food&release_id=<id>
```

which streams that exact `object_key` (404 if the row is missing or was withdrawn). A request
without `release_id` keeps today's behaviour byte-for-byte.

The MX Food client already reads `version`, `url`, `notes`, `mandatory`; when `sha256` and
`size_bytes` appear it will check them first and only then the package manifest, and when
`release_id` appears it will request the pinned URL. None of that changes existing contracts.

## Files (partner side)

- `apps/desktop_update/schemas.py` - add the three optional fields to `VersionInfoResponse`.
- `apps/desktop_update/models.py` - add nullable `sha256`/`size_bytes` to `DesktopAppVersion`
  (plus a migration).
- `apps/desktop_update/routes.py` - compute/fill them on upload and register; accept `release_id`
  on `/app/download` and stream that object.
- `tests/test_desktop_update_immutable_release.py` (new) - `app=food` returns the new fields;
  `download?release_id=` serves that exact object; a request without `release_id` is unchanged.

## Owner-facing step (no code needed today)

Until this lands, publish MX Food's ZIP through the existing screen -
**Dastur yangilanishlari -> MX Food (Windows)** - with `app=food`, the version string
`1.0.1` (or `1.0.1+1` for a build-only bump), the notes, and the optional "majburiy" flag. The
client validates the package itself, so a correct upload works with today's API.


---

# Request 9 — Headless Companion Bot Report Delegation Contract (PROPOSAL)

Status: **PROPOSED / REQUESTED (Dependency for perpetual offline report delivery without interactive owner re-login).**

## Owner's problem statement
10–15 restaurant owners configure their individual Telegram bots in MX Food under
"Sozlamalar → Telegram hisobotlari". The companion bot runs as a single background daemon
to automatically deliver daily/weekly/monthly revenue and attendance summaries to Telegram.
Currently, the service relies on the owner's personal JWT session token captured during bot setup.

According to the MXSell contract (`apps/user/jwt_handler.py`):
- `ACCESS_TOKEN_EXPIRE_DAYS = 30`
- `REFRESH_TOKEN_EXPIRE_DAYS = 30`

If an owner does not open the MX Food staff app before their session expires (`exp`),
the bot cannot renew access headless because:
1. The existing Flutter client sends only `session.accessToken` and does not forward `refreshToken`.
2. The bot service deliberately refuses to ask for or store the owner's plaintext password.
3. Telegram bot tokens (`123456:ABC...`) do not grant access to MXSell REST APIs.

## Proposed backend contract (Architectural Proposal)
Provide a scoped, headless delegation mechanism for companion reporting bots:

### Proposed Endpoint (Proposal):
```text
POST /api/v1/kitchen/v2/bot-delegation
Authorization: Bearer <owner_access_token>
```
Request Body (optional):
```json
{
  "client_name": "MX Food Companion Bot",
  "validity_days": 365
}
```
Response:
```json
{
  "company_id": 17,
  "bot_client_token": "mxb_live_...",
  "token_id": "del_8f2a1b9c",
  "expires_at": "2027-11-18T10:00:00Z",
  "permissions": ["reports.read", "attendance.report", "catalog.read", "branches.list"]
}
```

### Strict Security & Governance Requirements:
1. **Company Scope & Least Privilege (Read-Only)**:
   - Scoped strictly to the authenticated owner's `company_id`.
   - Grants ONLY read-only report and menu permissions: `reports.read`, `attendance.report`, `catalog.read`, `branches.list`.
   - Never grants write, financial settlement (`billing.*`), order release (`places.release`), table completion, or user management permissions.
2. **Revocation & Key Rotation**:
   - The owner can revoke or rotate the delegation token at any time from MXSell web or staff app (`DELETE /api/v1/kitchen/v2/bot-delegation/{token_id}`).
   - Issuing a new token allows clean rotation without downtime.
3. **Owner Authority Binding**:
   - The delegation token must be bound to the creating owner's active status.
   - If the owner's role is demoted from `OWNER`, the account is deactivated, or the company is blocked in MXSell, the delegation token must be invalidated immediately.
4. **Audit Logging**:
   - Every request made with a delegation token must be logged in MXSell's `api_log` with `actor_type="BOT_DELEGATION"`, `token_id`, `company_id`, target endpoint, timestamp, and source IP.

## Impact & Current Workaround
- **Current state without Request 9**: Bot functions normally within the remaining validity of the owner's
  captured `access_token` (up to remaining `exp`, max 30 days). When expired or revoked, reports pause and the Telegram bot / app UI
  informs the owner: `"Ulanish muddati tugagan. Iltimos, ilovada qayta saqlang."`
- **With Request 9**: Headless report access within the delegation lifecycle, subject to expiry, renewal/rotation, revocation and service availability. This does not fix deployment storage persistence.

---

# Backend change request 10 — MX Food: tarkibi tanlanadigan taomlar

Status: **PROPOSED / REQUESTED — biznes qoidalari va kontrakt kelishiladi.**
Bu bajarilgan ishlar hisoboti emas. Mavjud backend imkoniyatlari avval tekshirilsin.

## 1. Biznes holati

Mijoz “Bishteks” tarkibini tanlaydi: guruch, grechka, kartoshka pyure,
turli kotletlar va sous. Masalan, guruch + grechka + 1 kotlet yoki
guruch + pyure + 3 kotlet. Narx tarkib va miqdorga bog‘liq.

Buyurtmada bitta asosiy taom va uning ostida tarkiblar saqlansin.
Har kombinatsiya uchun alohida katalog mahsuloti yaratish talab qilinmasin.
Bu oshxonaga yubormasdan sotish funksiyasi emas; mavjud kitchen oqimi saqlanadi.

## 2. Implementatsiyadan oldin kelishiladigan qoidalar

- Narx tarkiblar yig‘indisimi yoki asosiy narx + qo‘shimchalarmi?
- Guruch + grechka ikki to‘liq porsiyami yoki yarim-yarim bitta garnirmi?
- Sous bepulmi, asosiy narxdami yoki alohida pullimi?
- Kotlet, garnir va sousdan qaysilarida qoldiq yuritiladi?
- Majburiy guruhlar va minimal/maksimal miqdorlar qanday?

Bularni dasturchi taxmin qilmasin. Birinchi relizda kelishilgan bitta narxlash
modeli yetarli; keraksiz universal pricing engine qurish shart emas.

## 3. Katalog konfiguratsiyasi va menyu

Tarkibli mahsulot uchun quyidagilar kerak:
- asosiy product_id, konfiguratsiya versiyasi va narxlash modeli;
- Garnir / Kotlet / Sous guruhlari, majburiylik va tanlov chegaralari;
- option_id va haqiqiy katalog mahsulotiga bog‘lanish;
- birlik, quantity_step, min/max miqdor va dastlabki tanlov;
- narx yoki narxni olish qoidasi, faol/mavjud holati;
- filial va tayyorlash stansiyasi.

Mavjud katalog/narx mexanizmi qayta ishlatilsin; zid ikkita narx manbai yaratilmasin.
Konfiguratsiyani o‘qish/tahrirlash kontrakti va server ruxsatlari taqdim etilsin.
Menyu mahsulotning tarkibli ekanini, konfiguratsiya/revision va mavjudligini bersin.
Narx tanlovga bog‘liq bo‘lsa qat’iy narx deb ko‘rsatilmasin; minimal narx bo‘lsa
“boshlang‘ich narx” sifatida ajratilsin.

## 4. Narxni oldindan hisoblash — quote

Taklif: `POST /api/v1/kitchen/v2/orders/{order_id}/quote-items`.
Endpoint nomi kelishiladi. Buyurtma ochilmagan savat uchun ham filial-scoped quote
yoki mavjud preview yo‘li bo‘lsin; narx ko‘rish uchun bo‘sh order yaratish shart emas.

Mantiqiy request namunasi:

```json
{
  "product_id": 100,
  "quantity": "1.000",
  "configuration_version": 3,
  "selections": [
    {"option_id": 11, "quantity": "0.500"},
    {"option_id": 12, "quantity": "0.500"},
    {"option_id": 21, "quantity": "3.000"},
    {"option_id": 31, "quantity": "1.000"}
  ],
  "note": "Sous alohida"
}
```

Selections BITTA asosiy taom uchun. Asosiy quantity=2 bo‘lsa sarf ikki baravar.
Kompaniya/filial/ruxsat auth va order konteksti bilan tekshiriladi.
Klient narxi ishonchli manba emas.

Javob: tarkib nomi/birligi/miqdori, birlik narxi va summasi, asosiy narx (bo‘lsa),
taom birlik/umumiy summasi, quote/revision, mavjudlik va validatsiya xatolari.

Quote order/item, stock reserve/consume, ticket, print job, payment yoki sale
YOZUVINI YARATMASIN. Yakuniy yuborishda narx va qoldiq qayta tekshirilsin.
Narx/config o‘zgarsa yashirin yangi summada yuborilmasin: conflict + yangi quote
berilib, foydalanuvchining qayta tasdig‘i olinsin.

## 5. Buyurtmaga qo‘shish va snapshot

Mavjud items/send kontrakti additive kengaytiriladi yoki mos alohida operatsiya
kelishiladi. Product, quantity, selections, note, quote/revision hamda mavjud
expected_version va Idempotency-Key yuboriladi.

Server option aynan shu taom/filialniki, faol, step/min/max to‘g‘ri va qoldiq
etarli ekanini tekshiradi.

Saqlansin: asosiy va tarkib mahsulot ID/nomlari, birlik/miqdorlar, narxlar/summalar,
narxlash revision, izoh va stansiya. Keyingi narx/katalog o‘zgarishi eski chekni
o‘zgartirmasin. Asosiy qator–tarkib bog‘lanishi barqaror bo‘lsin.
Tarkibi yoki izohi farqli taomlar qo‘shilib ketmasin.

## 6. Qoldiq va atomiklik

Mavjud reserve/consume bosqichi tarkiblarga tatbiq etilsin va hujjatlashtirilsin.
2 ta bishteks × 3 kotlet = 6 kotlet sarfi.

- FINITE uchun mavjudlik tekshiriladi; ON_DEMAND uchun mavjud siyosat ishlaydi.
- Bitta tarkib yetishmasa yarim order/sarf qolmaydi.
- Parallel buyurtmalar oxirgi qoldiqni ikki marta ishlatmaydi.
- Retry ikkinchi sarf yaratmaydi.
- Asosiy taom va tarkiblardan ikki marta qoldiq ayirilmaydi.
- Klient `/adjustments` bilan sarfni qo‘lda yasamaydi.
- Order, stock movement, ticket va outbox mavjud transaction/idempotency
  kafolatlari bilan izchil yoziladi.

## 7. Oshxona navbati va chek hujjatlari

Ticket/read API/print document tarkiblarni guruhlangan holda bersin:

```text
BISHTEKS × 1
  Guruch — 0.5 porsiya
  Grechka — 0.5 porsiya
  Mol kotleti — 3 dona
  Sous — 1 porsiya
Izoh: sous alohida
```

Farqli komplektlar aralashmasin. Birinchi bosqich taklifi: bitta tarkibli taom
bitta stansiyada tayyorlanadi. Turli stansiyali tarkib zarur bo‘lsa alohida
kontrakt kelishilsin; qo‘llanmaydigan konfiguratsiya jim qabul qilinmasin.

Kassa/prebill hujjatida asosiy taom, tarkiblar, miqdor va summa bo‘lsin.
Asosiy summa + tarkib summalari ikki marta tushumga qo‘shilmasin.
Print retry yangi sale yoki stock movement yaratmasin.

## 8. To‘lov, xizmat haqi va komissiya

Mavjud settle imkon qadar o‘zgarmasin. Tarkibli taom moliyaviy hisobga bir marta
kiradi. Xizmat haqi/chegirma/komissiya mavjud siyosat bilan bir marta qo‘llansin.
Server total’ni hisoblaydi. Pul Decimal(2), miqdor aniq decimal; float ishlatilmasin.

## 9. Bekor qilish, qaytarish va hisobot

Yuborilmagan savat, yuborilgan/tayyorlanmagan, tayyor/topshirilgan va to‘lovdan
keyingi qaytarish holatlari ajratilsin. Quantity=2 dan 1 komplekt qaytarish qoidasi
bo‘lsin. Pul refund bilan stock restore alohida: yeb bo‘lingan/tayyorlangan taom
avtomatik sotiladigan qoldiqqa qaytmasin. Sabab/audit saqlansin, retry ikki marta
tiklamasin. Alohida tarkib qaytarilishi qo‘llanmasa aniq rad etilsin.

Hisobotlar:
- asosiy taom soni/tushumi/xizmat/chegirma/qaytarishlar;
- tarkib sarfi va uning bekor/qaytarish harakatlari.
Tarkib sarfi yana sotuv sifatida qo‘shilmasin; tarix snapshotga asoslansin.

## 10. Xatolar va orqaga moslik

Mavjud error formatida: selection required, wrong/inactive option, quantity step,
min/max, stock insufficient, price/config changed, version conflict, forbidden.
Yakuniy error kodlari kontraktda berilsin, muammoli tarkib aniqlansin.

Oddiy taomlar va retail oqimi saqlansin. Eski klient konfiguratsiyasiz noto‘g‘ri
sotolmasin: capability/version yoki menyuda yashirish qoidasi kelishilsin.
Kompaniya/filial izolyatsiyasi barcha o‘qish/yozish/quote yo‘llarida tekshirilsin.

## 11. Qabul testlari

- 1/3 kotlet narxlari va yarim porsiya aniq hisoblanadi.
- Quantity=2 sarfni ikki baravar qiladi.
- Quote biznes yozuvi yaratmaydi.
- Send atomik; yetishmovchilikda hech biri qisman yozilmaydi.
- Bir xil key/body replay; boshqa body bilan bir xil key rad etiladi.
- Parallel oxirgi porsiyalar ikki marta sotilmaydi.
- Narx/config o‘zgarsa qayta tasdiq talab qilinadi.
- Farqli tarkiblar ajratilgan, ticket va cheklarda to‘liq.
- Report tushumni ikki marta hisoblamaydi.
- Cancel/refund stock va pulni bir marta o‘zgartiradi.
- Foreign company/branch option rad etiladi.
- Oddiy taom/settle regressiyasi yo‘q.

## 12. Backenddan topshirish

Implementatsiyadan oldin mavjud imkoniyatlar, yangi endpoint/maydonlar,
request/response/error misollari, reserve/consume bosqichi, ochiq biznes savollar,
migration/backward compatibility va capability/version taqdim etilsin.
Yakunida test muhiti, test natijalari va deploy holati berilsin.
Lokal kodda mavjud / testdan o‘tgan / live deploy qilingan alohida qayd etilsin.
---

# Backend change request 11 — kassir uchun stolli self-service sotuv

Status: **PROPOSED / REQUESTED (2026-11-21).** Live kontrakt tekshirilmagan;
backendchi mavjud imkoniyatlarni tekshirib, additive kontraktni kelishsin.

## 1. Egasi tasdiqlagan ssenariy

Mijoz taomni o‘zi olib, stolda ovqatlanadi va kassirga nimalar yeganini aytadi.
Kassir stol uchun hisob ochadi, taom va miqdorlarni kiritadi, pulni qabul qilib
hisobni yopadi. Keyin faqat mijoz uchun KASSA cheki chiqadi. Ofitsiant yoki
oshpaz akkauntining aralashuvi talab qilinmaydi.

Qat’iy talablar:
- kassir stolli hisob ochishi va unga taom kiritishi mumkin;
- oshxona zakazi/ticket YARATILMAYDI;
- OSHXONA/KABOB print job YARATILMAYDI;
- kunlik porsiya bir marta sarflanadi;
- tasdiqlangan to‘lovdan keyin SALE_RECEIPT yaratiladi;
- mavjud ruxsatli release orqali stol bo‘shatiladi.

Klientda kitchen joblarni yashirish yoki printer worker’da tashlab yuborish
yechim emas: server ularni umuman yaratmasligi shart. Oddiy ofitsiant va olib
ketish oqimlari saqlansin. Bu faqat tezkor to‘lov UI rejimi emas.

## 2. Alohida server rejimi va ruxsat

Taklif: immutable `service_mode=SELF_SERVICE` yoki teng alohida order turi.
Yakuniy nom/endpoint kelishiladi: mavjud create/items kontrakti additive
kengaytirilishi yoki alohida endpoint bo‘lishi mumkin.

- Order haqiqiy stol/place bilan bog‘lanadi.
- Kassir faqat tegishli capability bilan shu rejimdagi stolli orderga yozadi.
- CASHIER uchun oddiy stolli send guard GLOBAL olib tashlanmasin.
- OWNER/MANAGER imkoniyati server ruxsatiga bog‘liq bo‘lsin.
- Company/branch/place scope, active shift va payment account tekshiruvlari saqlansin.
- Band, bron qilingan yoki boshqa order egallagan stol mavjud occupancy
  qoidalari bo‘yicha tekshirilsin; begona order o‘zlashtirilmasin.
- Oddiy order jim SELF_SERVICE’ga o‘tkazilmasin.
- Kassir/created_by/audit saqlansin; soxta waiter/cook tayinlanmasin.

## 3. Taom, summa va porsiya

Qatorlar allaqachon berilgan taom sifatida hisobga olinsin: mavjud modelga mos
handed yoki terminal holat. Prepare/ready/handover so‘rovlarini client sun’iy
ketma-ket yubormasin. Ticketsiz order status agregatsiyasi to‘g‘ri ishlasin.

Server narx va totals’ni hisoblaydi. Pul Decimal(2), quantity aniq decimal;
Idempotency-Key va expected_version saqlanadi.

Backend sarf bosqichini aniq kelishsin:
- savat/quote stock’ni o‘zgartirmaydi;
- tasdiqlangan iste’mol yozuvida porsiya bir marta sarflanadi;
- bu items tasdig‘idami yoki atomik finalizatsiyadami — kontraktda belgilanadi;
- to‘lov xatosi yeb bo‘lingan taom faktini yo‘qotmasin: unpaid order va stock
  harakati izchil, tiklanadigan bo‘lsin;
- qty tahriri/bekor qilish qayta sarf yoki avtomatik restock yaratmasin;
- FINITE/ON_DEMAND alohida siyosat bilan ishlasin;
- qoldiq yetmasa aniq xato va mas’ulning asosli tuzatish yo‘li bo‘lsin,
  jim manfiy qoldiq yoki soxta mavjudlik bo‘lmasin.

Klient /adjustments bilan sotuv sarfini yasamasin. Request 10 tarkibli taomlari
ham qo‘llansin: snapshot va component consumption bir marta, kitchen ticket yo‘q.

## 4. Xizmat haqi va komissiya

Ofitsiant yo‘q: waiter komissiyasi 0; kassirga waiter sifatida komissiya yozilmasin.
Xizmat haqi alohida biznes qarori: filial foizimi yoki self-service uchun 0mi —
egasi bilan kelishilsin. Klient o‘zi taxmin qilmasin.
Narxlash snapshot’i first-send’ga bog‘liq bo‘lsa, send bo‘lmagan bu rejim uchun
aniq snapshot bosqichi belgilansin. Keyingi sozlama eski hisobni o‘zgartirmasin.

## 5. To‘lov va chek

Mavjud settle: cash/card/mixed, cash_received/change, total va shift validation
qayta ishlatilsin. Nasiya qo‘llanishi/release sharti mavjud moliyaviy siyosatga
mos alohida hujjatlashtirilsin.

- Items qo‘shish hech qanday SALE_RECEIPT/kitchen print job yaratmaydi.
- Muvaffaqiyatli settle bitta sale va bitta mantiqiy SALE_RECEIPT yaratadi.
- Request 4 print_receipt bo‘lsa, bu oqimda client true yuboradi; boshqa
  oqimlarning defaulti o‘zgarmaydi.
- Print route/printer xatosi pulni qayta olishga sabab bo‘lmasin.
- Job bor bo‘lsa mavjud retry/COPY; job yo‘q bo‘lsa Request 2 tiklash yo‘li ishlasin.
- Chek stored snapshot’dan: stol, taomlar, quantity, narx, xizmat (bo‘lsa),
  jami, sana/vaqt, kassir. Soxta ofitsiant nomi bo‘lmasin;
  kerak bo‘lsa “O‘ziga xizmat” belgisi chiqsin.

## 6. Release, xatolar va qaytarish

Paid tasdiqlangach server release qoidalari bilan stol bo‘shatiladi.
Alohida release yoki atomik settle+release — kontraktda aniq belgilang;
oddiy order siyosatini o‘zgartirmang.

- To‘lanmagan order jim yopilmasin yoki stol bo‘shatilmasin.
- Paid + release failure: faqat release retry, settle takrorlanmaydi.
- Release qatorlarni ikkinchi marta CONSUME qilmasin.
- UNCERTAIN holat mavjud operation lookup/replay bilan aniqlansin.
- Offline’da client write bloklanadi, yangi savdo/payment queue qilinmaydi.
- Refund va stock restore alohida audit bilan; yeb bo‘lingan taom avtomatik
  sotiladigan qoldiqqa qaytmasin.

## 7. Hisobot va moslik

Sotuv kassir/filialga bog‘lanib tushum, to‘lov, smena va restoran hisobotlariga
bir marta kirsin. SELF_SERVICE bo‘yicha ajratilsin, waiter statistikasi oshmasin.
Porsiya sarfi aks etsin, oshxona ishlab chiqarish ticketi sifatida yozilmasin.
Oddiy stolli, ofitsiant va takeaway oqimlari buzilmasin.
Client uchun capability, schema va error/response misollari berilsin.
Kontrakt bo‘lmasa client bu rejimni ishlaydigan deb ko‘rsatmasin.

## 8. Qabul testlari

- Ruxsatli CASHIER bo‘sh stolga self-service hisob ochadi va taom kiritadi.
- Oddiy table send cheklovi saqlanadi; foreign scope/ruxsatsiz user rad etiladi.
- Band/bron/begona order stoli mavjud siyosat bilan himoyalangan.
- 35 000 lik taom → to‘lov → bitta sale va SALE_RECEIPT.
- Kitchen ticket va OSHXONA/KABOB job/navbatlari o‘zgarmaydi.
- FINITE sarfi bir marta, ON_DEMAND mavjud siyosat bilan.
- Tarkibli taom snapshot va component sarfi to‘g‘ri.
- Items/settle/release retry stock/sale/jobni takrorlamaydi.
- Boshqa key bilan qayta settle ikkinchi sotuv yaratmaydi.
- Payment failure/timeout’da order/stock/moliya izchil va reconcile qilinadi.
- Paid + release failure faqat release retry qilinadi.
- Print failure yangi to‘lov yaratmaydi.
- Komissiya 0, xizmat haqi kelishilgan snapshot bo‘yicha.
- Hisobot tushum/sarfni ikki marta hisoblamaydi; oddiy oqimlar regressiyasi yo‘q.

## 9. Backenddan javob

Mavjud imkoniyatlar, capability/endpoint/schema, consume bosqichi, xizmat haqi,
occupancy/release/return siyosati, idempotency/error misollari va migration
zarurati berilsin. Kodda mavjud / testdan o‘tgan / live deploy qilingan
holatlari alohida yozilsin.