# Graph Report - MXSellBackend  (2026-10-30)

## Corpus Check
- 499 files · ~565,831 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 7700 nodes · 25088 edges · 333 communities (194 shown, 139 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 2112 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `6ffbc489`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- user/di.py
- User
- chart.umd.min.js
- kitchen/routes.py
- kitchen_v2_pages.py
- Request
- Sale
- i
- product_export.py
- stock_analysis/routes.py
- sale/services.py
- upsert_products
- sqlalchemy
- sync/routes.py
- images.py
- mobile_routes.py
- BaseModel
- app.py
- tn
- MXSell Retail ↔ 1C integratsiya API
- idempotent
- routes_images.py
- analytics/routes.py
- is_superadmin
- logo.py
- places.py
- station/schemas.py
- minio_storage.py
- Ba
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- CustomerOrder
- upsert_promotions
- app_version/routes.py
- text
- Issue tracker: GitHub
- shift_reports.py
- no_barcode.py
- label_request/routes.py
- sale/schemas.py
- transport.py
- kitchen/schemas.py
- a
- working_session_tracking/routes.py
- Triage
- UserRepository
- station/routes.py
- web_routes.py
- telegram_pages.py
- MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari
- db_setup.py
- branch/reset.py
- teach/SKILL.md
- sync/worker.py
- n
- ApiKeysScopeTests
- Process
- AppRepository
- routes_attendance.py
- .external_id
- trace
- MxikChoice
- stock_analysis/service.py
- mxik/service.py
- UserType
- product/routes.py
- API Endpoint'lar
- Codebase Design
- fiscal/routes.py
- routes_print.py
- base/errors.py
- warehouse/routes.py
- During the session
- product_history.py
- desktop_update/routes.py
- HTML Report Format
- bus.py
- sms_providers.py
- s
- sn
- template.sh
- VersionRepository
- sqlalchemy_ext_asyncio
- _norm_code
- xt
- kitchen_pages.py
- PostgresMigrationTests
- Ma'lumotlar ombori xaritasi
- Ask Matt
- ReturnDebtTests
- v2/errors.py
- MXSell'dan ma'lumot olish — sodda qo'llanma
- api_docs.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- tenancy.py
- app_service.py
- history.py
- apikey/service.py
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- product/schemas.py
- telegram_courier/service.py
- last_id
- low_stock/routes.py
- Steps
- wayfinder/SKILL.md
- de
- fill.py
- cashback/service.py
- AppService
- branch_data/routes.py
- scoping.py
- User
- MigrationChainTests
- main
- zt
- PaymentsPullTests
- CustomerAccount
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- l
- routers/auth.py
- poller.py
- <Questionnaire title>
- writing-shape/SKILL.md
- DesktopAppVersion
- diagnostics.py
- exp.py
- Process
- CustomerHistoryTests
- fill_for
- success_response
- pydantic
- ho
- writing-beats/SKILL.md
- user/jwt_handler.py
- loop-me/SKILL.md
- Reference
- customer/routes.py
- C2Manager
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- bridge/routes.py
- update_branch
- API — `/api/v1/kitchen` (teg «Oshxona»)
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- oo
- .test_full_flow
- 3. Kompaniyalar va korporativ
- publish
- mx-soft-distr
- location/schemas.py
- JsonDB
- save_analysis
- restock.py
- KitchenTests
- station/service.py
- delete_from_1c
- FakeTelegram
- re
- cart_removal/routes.py
- ProductMxikUpsertTests
- supervisor.py
- translit.py
- settings.py
- k6f2c0d5e7a8_stock_history_any_increase.py
- UpsertResult
- Op
- category.py
- _cid
- kitchen/services.py
- reset_company
- resolve_ctx
- Product
- retail_admin/di.py
- build_catalog
- correct_from_1c
- Process
- TelegramApi
- 2.6 STOCK — qoldiq
- Retail admin — rollar va bo'limlar
- cart_removal_export.py
- pg_tools.py
- record_customer_transaction
- sale/routes.py
- catalog_service.py
- user_detail
- sales_analytics_json
- 2. Profil va balans
- Qoldiq analizi (admin panel)
- MxikPullTests
- Asosiy kassir — qaytarish va chekni bekor qilish
- Kitchen v2 — bajarilgan ishlar hisoboti (2026-10-29)
- inRange
- Kitchen v2 — restoran kontrakti (`/api/v1/kitchen/v2`)
- render_guide
- sync/services.py
- retail_admin/routes.py
- ProductExpiry
- is_superadmin

## God Nodes (most connected - your core abstractions)
1. `User` - 353 edges
2. `_redirect()` - 177 edges
3. `tn` - 127 edges
4. `can_write()` - 121 edges
5. `text()` - 115 edges
6. `Product` - 113 edges
7. `UserType` - 113 edges
8. `Branch` - 100 edges
9. `is_superadmin()` - 89 edges
10. `resolve_ctx()` - 84 edges

## Surprising Connections (you probably didn't know these)
- `2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish` --references--> `to()`  [INFERRED]
  docs/1C_RETAIL_API.md → static/vendor/chart.umd.min.js
- `4. Spec'dan farqlar — kelishib olish kerak` --references--> `OrderOpenIn`  [INFERRED]
  docs/KITCHEN_V2_IMPLEMENTATION.md → apps/kitchen/v2/schemas.py
- `Bandlik (kim kassada) va smena (ochish/yopish)` --references--> `StationStatusResponse`  [INFERRED]
  docs/STATIONS.md → apps/station/schemas.py
- `Omborchi va aksiyalar — 2026-10-28` --references--> `ro()`  [INFERRED]
  docs/RETAIL_ADMIN_ROLES.md → static/vendor/chart.umd.min.js
- `1. Transport kontrakti` --references--> `UserType`  [INFERRED]
  docs/KITCHEN_V2.md → apps/user/models.py

## Import Cycles
- None detected.

## Communities (333 total, 139 thin omitted)

### Community 0 - "user/di.py"
Cohesion: 0.10
Nodes (19): normalize(), account_block_reason(), _api_key_user(), _branch_from_cache(), _branch_to_cache(), _cache_to_user(), _company_from_cache(), _company_to_cache() (+11 more)

### Community 1 - "User"
Cohesion: 0.05
Nodes (106): onec_configured(), backfill_session(), remember(), can_edit_mxik(), can_write(), _admin_display_name(), analysis_upload(), api_keys_block() (+98 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (57): at(), b(), beforeLayout(), cn(), dn(), draw(), e(), ea() (+49 more)

### Community 3 - "kitchen/routes.py"
Cohesion: 0.07
Nodes (39): KitchenOrder, add_items(), _branch_names(), cancel_order(), close_order(), create_hall(), create_table(), delete_hall() (+31 more)

### Community 4 - "kitchen_v2_pages.py"
Cohesion: 0.09
Nodes (57): KitchenPrintPairingCode, effective_policy(), copy_job(), create_pairing_code(), run(), create_printer(), patch_printer(), put_branch_routing() (+49 more)

### Community 5 - "Request"
Cohesion: 0.07
Nodes (63): backup_available(), catalog_for(), guides_info(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page() (+55 more)

### Community 6 - "Sale"
Cohesion: 0.16
Nodes (23): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+15 more)

### Community 7 - "i"
Cohesion: 0.09
Nodes (12): bs(), cs, ct(), ge(), hs, is(), ks(), ms() (+4 more)

### Community 8 - "product_export.py"
Cohesion: 0.18
Nodes (12): build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status(), _num() (+4 more)

### Community 9 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (17): StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses() (+9 more)

### Community 11 - "sale/services.py"
Cohesion: 0.05
Nodes (41): CustomerTransaction, apply_customer_balance(), SaleRevision, _branch_external_id(), _branch_fiscal_configured(), cancel_sale(), _cashbox_code_map(), _cashbox_external_id() (+33 more)

### Community 12 - "upsert_products"
Cohesion: 0.10
Nodes (15): apply_scale_slots(), _arr(), _as_bool(), attach_barcodes(), _clean_barcodes(), detach_barcodes_outside(), _flag(), _in() (+7 more)

### Community 13 - "sqlalchemy"
Cohesion: 0.02
Nodes (68): _build_db_map(), ResetAudit, _ext(), Base, Company, Location, ASLBelgisiService, MarkingCode (+60 more)

### Community 14 - "sync/routes.py"
Cohesion: 0.05
Nodes (31): user_branch_id(), visible_price_cond(), visible_product_ids(), SyncDirection, SyncEntityType, SyncOperation, SyncStatus, ack_no_barcode() (+23 more)

### Community 15 - "images.py"
Cohesion: 0.05
Nodes (21): product_image(), delete_product_image(), etag_of(), fetch(), image_url(), image_urls(), ImageStore, MemoryImageStore (+13 more)

### Community 16 - "mobile_routes.py"
Cohesion: 0.05
Nodes (63): CustomerSupplier, add_address(), add_employee(), add_supplier(), AddressCreate, admin_account_update(), admin_accounts(), admin_assign_delivery() (+55 more)

### Community 17 - "BaseModel"
Cohesion: 0.07
Nodes (67): CustomerBalanceResponse, assign_waiter(), cancel_item(), claim_ticket(), _financial_visible(), get_order(), get_order_by_external(), get_ticket() (+59 more)

### Community 18 - "app.py"
Cohesion: 0.06
Nodes (17): CORSAnyOriginMiddleware, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden(), _retail_admin_login_redirect() (+9 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (20): beforeDatasetDraw(), beforeDatasetsDraw(), d(), Di(), es(), generateLabels(), Ie(), ke() (+12 more)

### Community 20 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.14
Nodes (14): 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 1.1 A yo'nalish (1C → MXSell): JWT token, 1.1a A yo'nalish: API kalit bilan (tavsiya etiladi), 1.2 B yo'nalish (MXSell → 1C): Basic Auth (+6 more)

### Community 21 - "idempotent"
Cohesion: 0.07
Nodes (52): KitchenFloor, KitchenIdempotencyKey, include_optional(), branches(), context(), events(), operations_lookup(), station_ids_of() (+44 more)

### Community 22 - "routes_images.py"
Cohesion: 0.08
Nodes (35): KitchenImage, _assoc_out(), attach_image(), run(), _attached(), complete_upload(), run(), create_upload() (+27 more)

### Community 23 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 24 - "is_superadmin"
Cohesion: 0.11
Nodes (25): is_superadmin(), SecurityKey, _attach_logo_urls(), create_company(), create_security_key(), delete_company(), delete_company_logo(), delete_security_key() (+17 more)

### Community 25 - "logo.py"
Cohesion: 0.11
Nodes (12): TenantLogo, delete_logo(), detect_mime(), get_logo(), logo_url(), logo_url_for_tenant(), logo_urls(), public_base() (+4 more)

### Community 26 - "places.py"
Cohesion: 0.09
Nodes (35): KitchenHall, KitchenTable, KitchenReservation, KitchenSeating, active_seatings(), assert_no_overlap(), build_map(), create_seating() (+27 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (25): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+17 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.09
Nodes (18): clear_data(), export_data(), import_data(), serve_upload(), delete_all(), delete_prefix(), download_to_dir(), _env_num() (+10 more)

### Community 29 - "Ba"
Cohesion: 0.13
Nodes (9): afterDraw(), afterEvent(), afterInit(), Ba, f(), lo(), Va(), wi() (+1 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.09
Nodes (29): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), company_for() (+21 more)

### Community 31 - "suggest.py"
Cohesion: 0.10
Nodes (20): _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights(), invalidate_cache() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 34 - "CustomerOrder"
Cohesion: 0.06
Nodes (48): CustomerOrder, CustomerOrderItem, accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff(), accept_order() (+40 more)

### Community 35 - "upsert_promotions"
Cohesion: 0.10
Nodes (13): dec(), money(), normalize_days(), normalize_kind(), normalize_scope(), normalize_time(), qty_text(), rule_text() (+5 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "text"
Cohesion: 0.05
Nodes (9): _ensure_on(), ensure_search_indexes(), text(), ensure_scale_indexes(), upgrade(), CompanyLogoTests, KitchenRuntimeGuardTests, KitchenV2AdminTests (+1 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "shift_reports.py"
Cohesion: 0.12
Nodes (17): _sale_field(), Cashbox, Payment, SaleReturn, compute(), create(), _d(), day_window() (+9 more)

### Community 40 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "sale/schemas.py"
Cohesion: 0.04
Nodes (32): run(), FiscalStatus, PaymentStatus, PaymentType, SaleStatus, CashboxBase, CashboxCreate, CashboxReorder (+24 more)

### Community 43 - "transport.py"
Cohesion: 0.04
Nodes (53): KitchenOrderItem, availability_out(), balance(), check_step(), close_preview(), day_out(), get_day(), get_open_day() (+45 more)

### Community 44 - "kitchen/schemas.py"
Cohesion: 0.12
Nodes (14): KitchenItemStatus, KitchenOrderStatus, MapResponse, OrderCloseResponse, OrderItemCreate, OrderItemUpdate, OrderOpen, OrderResponse (+6 more)

### Community 45 - "a"
Cohesion: 0.08
Nodes (23): a(), aa(), afterDatasetsUpdate(), afterUpdate(), determineDataLimits(), g(), g(), ki() (+15 more)

### Community 46 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (12): WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse (+4 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "UserRepository"
Cohesion: 0.16
Nodes (4): UserRepository, admin_create_user(), admin_update_user(), UserService

### Community 49 - "station/routes.py"
Cohesion: 0.07
Nodes (36): company_branch_ids(), scope_by_branch(), PosStation, _branch_names(), can_shift(), _check_branch(), _claim(), close_station() (+28 more)

### Community 50 - "web_routes.py"
Cohesion: 0.10
Nodes (40): company_logo_image(), _account(), _active_link(), addresses_add(), addresses_page(), addresses_remove(), balance_page(), _balances() (+32 more)

### Community 51 - "telegram_pages.py"
Cohesion: 0.19
Nodes (13): public_base(), _public_base(), telegram_code(), telegram_offer(), telegram_page(), telegram_start(), telegram_stop(), telegram_test() (+5 more)

### Community 52 - "MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari"
Cohesion: 0.08
Nodes (23): 10. Ilova uchun ish oqimi (xulosa), 1.1. Kod so'rash, 1.2. Kodni tasdiqlash (kirish), 1.3. Tokenni yangilash, 1. Kirish (Auth), 5.1. Manzillar ro'yxati, 5.2. Manzil qo'shish, 5.3. Manzilni o'chirish (+15 more)

### Community 53 - "db_setup.py"
Cohesion: 0.13
Nodes (18): DBSettings, setup_save(), setup_test(), setup_test_current(), bind_default_engine(), create_all_tables(), apply_and_reconnect(), build_db_url() (+10 more)

### Community 54 - "branch/reset.py"
Cohesion: 0.14
Nodes (9): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+1 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "sync/worker.py"
Cohesion: 0.22
Nodes (7): SyncLog, _config(), _mark_entity_synced(), process_pending_once(), _process_tenant_once(), start_sync_worker(), sync_worker_loop()

### Community 57 - "n"
Cohesion: 0.08
Nodes (11): beforeUpdate(), ei(), fn(), gn(), initialize(), je(), n(), Oe() (+3 more)

### Community 58 - "ApiKeysScopeTests"
Cohesion: 0.13
Nodes (4): ApiKeysScopeTests, _Control, _Result, _tenant()

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 61 - "AppRepository"
Cohesion: 0.14
Nodes (7): AppRepository, admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), delete_file(), MinioImageStore

### Community 62 - "routes_attendance.py"
Cohesion: 0.08
Nodes (30): KitchenAttendanceChallenge, KitchenAttendancePolicy, KitchenAttendanceSession, correct_session(), create_challenge(), run(), _date_bounds(), end_session() (+22 more)

### Community 64 - ".external_id"
Cohesion: 0.16
Nodes (25): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+17 more)

### Community 65 - "trace"
Cohesion: 0.10
Nodes (20): company_user_ids(), Device, create_device(), delete_device(), get_device(), list_devices(), update_device(), DeviceBase (+12 more)

### Community 66 - "MxikChoice"
Cohesion: 0.25
Nodes (5): _canon(), count_choices(), remember_in(), _rows(), MxikChoice

### Community 67 - "stock_analysis/service.py"
Cohesion: 0.15
Nodes (18): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+10 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.14
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "UserType"
Cohesion: 0.05
Nodes (55): get_activities(), ActivityService, authenticate(), _build_cache_data(), create_access_token(), create_jwt_tokens(), _update_fcm_bg(), _upgrade_hash_bg() (+47 more)

### Community 70 - "product/routes.py"
Cohesion: 0.09
Nodes (41): bind_company(), check_company_field(), price_row_visible(), scope_company(), scope_prices(), scope_products(), Brand, Category (+33 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 74 - "routes_print.py"
Cohesion: 0.04
Nodes (81): KitchenPrintAgent, KitchenPrinter, KitchenPrintJob, KitchenPrintRoute, active_printer(), bill_document(), canonical_bytes(), enqueue() (+73 more)

### Community 75 - "base/errors.py"
Cohesion: 0.12
Nodes (16): _envelope(), explain_sync_error(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error() (+8 more)

### Community 76 - "warehouse/routes.py"
Cohesion: 0.07
Nodes (33): explain(), scope_by_warehouse(), from_http(), _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse(), delete_warehouse() (+25 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "product_history.py"
Cohesion: 0.11
Nodes (21): _between(), _cart_query(), _count(), counts(), csv_table(), _dec(), _fmt_money(), _fmt_qty() (+13 more)

### Community 79 - "desktop_update/routes.py"
Cohesion: 0.09
Nodes (17): app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest(), list_desktop_app_versions(), object_key_for() (+9 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "bus.py"
Cohesion: 0.11
Nodes (10): _id_key(), _memory_id(), _memory_put(), since(), stream_key(), subscribe_local(), unsubscribe_local(), _authenticate() (+2 more)

### Community 82 - "sms_providers.py"
Cohesion: 0.19
Nodes (5): get_provider(), LogProvider, provider_configured(), SmsProvider, XabarchiProvider

### Community 83 - "s"
Cohesion: 0.07
Nodes (21): ao(), Be(), Bi(), bo, Ci(), co(), da(), Do() (+13 more)

### Community 84 - "sn"
Cohesion: 0.07
Nodes (12): addBox(), addElements(), configure(), en, kn(), ln(), qn(), removeBox() (+4 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "VersionRepository"
Cohesion: 0.10
Nodes (7): VersionRepository, admin_dashboard(), get_single_version(), get_versions(), DashboardService, VersionService, MinioJsonDB

### Community 87 - "sqlalchemy_ext_asyncio"
Cohesion: 0.03
Nodes (51): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse, dump_tenant_database() (+43 more)

### Community 88 - "_norm_code"
Cohesion: 0.12
Nodes (20): delete_promotions(), _get_by_external_id(), _money_or_none(), _norm_code(), _resolve_branch_id(), _resolve_cashier_id(), _resolve_company_id(), _resolve_product_id() (+12 more)

### Community 89 - "xt"
Cohesion: 0.07
Nodes (14): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+6 more)

### Community 90 - "kitchen_pages.py"
Cohesion: 0.19
Nodes (23): table_name_taken(), _branch_ok(), _bump(), _floor_ok(), _hall(), hall_create(), hall_delete(), hall_toggle() (+15 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.07
Nodes (28): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring (+20 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 95 - "v2/errors.py"
Cohesion: 0.21
Nodes (8): bad(), conflict(), forbidden(), install(), not_found(), unavailable(), v2_error_handler(), V2Error

### Community 96 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.09
Nodes (21): cashbox_external_id(), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar), 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar (+13 more)

### Community 97 - "api_docs.py"
Cohesion: 0.16
Nodes (21): Body, _build_op(), _core(), _deref(), _desc(), _description_html(), example_value(), _fallback_purpose() (+13 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.11
Nodes (13): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+5 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "tenancy.py"
Cohesion: 0.03
Nodes (83): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), next_due_after_payment(), parse_money(), _audit(), billing_cycle_once() (+75 more)

### Community 101 - "app_service.py"
Cohesion: 0.16
Nodes (6): _read_env(), CategoryRepository, get_categories(), get_stats(), CategoryService, StatsService

### Community 102 - "history.py"
Cohesion: 0.11
Nodes (11): _codes(), customer_history(), customer_summary(), CustomerHistoryEntry, CustomerSummary, HistoryItem, HistoryPayment, CustomerBase (+3 more)

### Community 103 - "apikey/service.py"
Cohesion: 0.17
Nodes (10): ApiKey, generate_key(), hash_key(), authenticate(), create_key(), decrypt_key(), encrypt_key(), _fernet() (+2 more)

### Community 104 - "Steps"
Cohesion: 0.15
Nodes (12): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+4 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "dataclasses"
Cohesion: 0.18
Nodes (5): entities_for(), Entity, EntityExample, EntityKey, _k()

### Community 107 - "api_log/service.py"
Cohesion: 0.11
Nodes (21): _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled(), fetch() (+13 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 112 - "product/schemas.py"
Cohesion: 0.10
Nodes (16): BarcodeCreate, BrandBase, BrandCreate, BrandResponse, BrandUpdate, CategoryBase, CategoryCreate, CategoryResponse (+8 more)

### Community 113 - "telegram_courier/service.py"
Cohesion: 0.15
Nodes (26): TelegramCourierLink, TelegramOrderMessage, _available_orders(), _branch_name(), create_pairing_code(), deliver_order(), drop_order(), _eligible_links() (+18 more)

### Community 114 - "last_id"
Cohesion: 0.07
Nodes (24): product_image_url(), last_id(), 4.1. Kompaniya katalogi, 4.1b. Tovar rasmi (rasm fayli), 4.2. Sevimlilar ro'yxati, 4.3. Sevimlini qo'shish / o'chirish, 4. Katalog va sevimlilar, 6.1. Buyurtma yaratish (+16 more)

### Community 115 - "low_stock/routes.py"
Cohesion: 0.04
Nodes (53): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), normalize_low_stock(), _normalize_settings_access(), _out() (+45 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "de"
Cohesion: 0.21
Nodes (4): ce(), de, dt(), he()

### Community 119 - "fill.py"
Cohesion: 0.12
Nodes (13): apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan (+5 more)

### Community 120 - "cashback/service.py"
Cohesion: 0.19
Nodes (8): CashbackRule, CustomerBonusTransaction, accrue_after_sale(), accrue_for_sale(), active_rules(), money(), qualifies(), rule_bonus()

### Community 121 - "AppService"
Cohesion: 0.15
Nodes (11): download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated(), get_screenshots(), search_suggestions() (+3 more)

### Community 122 - "branch_data/routes.py"
Cohesion: 0.10
Nodes (24): branch_cashboxes(), branch_customers(), branch_info(), branch_mxik(), _item(), branch_payments(), branch_prices(), branch_products() (+16 more)

### Community 123 - "scoping.py"
Cohesion: 0.05
Nodes (44): _assigned_or(), assigned_warehouse_ids(), company_product_ids(), _own_branch_or_fallback(), scope_by_product(), scope_promotion_refs(), scope_warehouses(), sees_every_warehouse() (+36 more)

### Community 124 - "User"
Cohesion: 0.04
Nodes (54): _cashier_1c_id(), _cashier_name(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations() (+46 more)

### Community 126 - "main"
Cohesion: 0.20
Nodes (12): Ekotizim (uchta repo birga ishlaydi), Ishga tushirish / tekshirish, Konvensiyalar, MXSellBackend — Claude uchun qisqa yo'riqnoma, columns(), copy_table(), main(), _pg() (+4 more)

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 129 - "CustomerAccount"
Cohesion: 0.06
Nodes (33): CustomerAccount, CustomerAddress, CustomerCompanyLink, CustomerFavorite, CustomerOtp, delete_me(), DeleteMe, deletion_check() (+25 more)

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 135 - "l"
Cohesion: 0.07
Nodes (28): Ae(), Bn(), buildTicks(), _calculateBarIndexPixels(), _calculateBarValuePixels(), getBasePixel(), getLabelAndValue(), getLabelForValue() (+20 more)

### Community 136 - "routers/auth.py"
Cohesion: 0.08
Nodes (23): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+15 more)

### Community 137 - "poller.py"
Cohesion: 0.12
Nodes (20): api_for(), TelegramBot, ensure(), is_running(), _loop(), start_all(), stop(), stop_all() (+12 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "DesktopAppVersion"
Cohesion: 0.20
Nodes (7): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), DesktopAppVersion

### Community 141 - "diagnostics.py"
Cohesion: 0.15
Nodes (24): Check, check_api_log(), check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio() (+16 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 147 - "fill_for"
Cohesion: 0.14
Nodes (11): fill_for(), fill_in_session(), _run(), sweep_all(), Admin panel, API, Avtomatik to'ldirish (`apps/mxik/autofill.py`), Manba — Excel shabloni (`docs/shablon.xlsx`) (+3 more)

### Community 148 - "success_response"
Cohesion: 0.09
Nodes (27): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), admin_create_app(), admin_delete_app(), admin_get_app(), admin_get_apps(), admin_toggle_publish() (+19 more)

### Community 149 - "pydantic"
Cohesion: 0.09
Nodes (13): AppCreate, AppUpdate, VersionCreate, VersionUpdate, BranchBase, BranchCreate, BranchFiscalFields, BranchLocationFields (+5 more)

### Community 150 - "ho"
Cohesion: 0.06
Nodes (17): Evidence, Guidance, Merge Danger, Sections, Summary, buildLookupTable(), ca, _generate() (+9 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 152 - "user/jwt_handler.py"
Cohesion: 0.11
Nodes (14): api_key_login(), ApiKeyLogin, _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, account_tokens(), create_access_token() (+6 more)

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 156 - "customer/routes.py"
Cohesion: 0.08
Nodes (25): company_ok(), parse_kinds(), attach_customer_by_qr(), AttachByQr, _basic_auth_header(), create_client_in_1c(), create_customer(), create_customer_transaction() (+17 more)

### Community 158 - "pg_tools.sh"
Cohesion: 0.60
Nodes (4): DEBIAN_FRONTEND, fail(), retry(), pg_tools.sh script

### Community 159 - "hitl-loop.template.sh"
Cohesion: 0.83
Nodes (3): capture(), hitl-loop.template.sh script, step()

### Community 160 - "GLOSSARY.md Format"
Cohesion: 0.50
Nodes (3): GLOSSARY.md Format, Rules, Structure

### Community 161 - "writing-fragments/SKILL.md"
Cohesion: 0.50
Nodes (3): File format, What is a fragment, Writing rhythm

### Community 162 - "bridge/routes.py"
Cohesion: 0.26
Nodes (8): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), cache_set()

### Community 163 - "update_branch"
Cohesion: 0.23
Nodes (7): _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), set_branch_location(), update_branch()

### Community 164 - "API — `/api/v1/kitchen` (teg «Oshxona»)"
Cohesion: 0.18
Nodes (10): Admin panel, API — `/api/v1/kitchen` (teg «Oshxona»), Jadvallar, Jonli kanal, JSON — ochish, JSON — yopish, Kassa oqimi, Kod (+2 more)

### Community 169 - "oo"
Cohesion: 0.18
Nodes (5): beforeDraw(), io(), no(), oo, zi()

### Community 170 - ".test_full_flow"
Cohesion: 0.13
Nodes (6): webhook(), handle_update(), edits_for(), req(), sent_to(), TelegramCourierTests

### Community 171 - "3. Kompaniyalar va korporativ"
Cohesion: 0.20
Nodes (10): 3.1. Mening kompaniyalarim, 3.1a. Kompaniya filiallari (do'konlar), 3.1b. Kompaniya logotipi (rasm), 3.2. Xodimlar ro'yxati, 3.3. Xodim qo'shish, 3.4. Xodimni o'chirish, 3.5. O'z yetkazib beruvchilarim, 3.6. Yetkazib beruvchi qo'shish (+2 more)

### Community 173 - "publish"
Cohesion: 0.10
Nodes (17): publish(), publish_negative_sale(), `customer_order` — 2026-10-29 (mijoz buyurtmasi, yig'uvchi), GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `kitchen_order`, `kitchen_layout` — 2026-10-29 (oshxona) (+9 more)

### Community 195 - "location/schemas.py"
Cohesion: 0.24
Nodes (6): LocationBase, LocationBatchItem, LocationBatchRequest, LocationCreate, LocationRead, LocationUpdate

### Community 197 - "save_analysis"
Cohesion: 0.21
Nodes (5): ScaleSlot, _load_catalog(), run_analysis(), save_analysis(), scope_warehouses()

### Community 198 - "restock.py"
Cohesion: 0.13
Nodes (14): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+6 more)

### Community 199 - "KitchenTests"
Cohesion: 0.29
Nodes (3): OrderClose, OrderItemsAdd, KitchenTests

### Community 201 - "station/service.py"
Cohesion: 0.15
Nodes (14): ReturnPayment, _box_key(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), _merge_cashboxes(), _public_cashboxes(), shift_window() (+6 more)

### Community 204 - "delete_from_1c"
Cohesion: 0.18
Nodes (6): delete_from_1c(), _delete_outgoing(), delete_stock_transfers(), warehouse_id_of(), delete_supplier_returns(), delete_write_offs()

### Community 207 - "re"
Cohesion: 0.27
Nodes (4): ai_query(), _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 208 - "cart_removal/routes.py"
Cohesion: 0.12
Nodes (11): CartRemoval, cashier_name(), describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch (+3 more)

### Community 213 - "supervisor.py"
Cohesion: 0.19
Nodes (6): verify_supervisor_grant(), SupervisorGrantUse, approver_id(), approver_name(), read_grant(), use_grant()

### Community 217 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 221 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 222 - "UpsertResult"
Cohesion: 0.08
Nodes (23): _apply_inventory_audits(), _apply_stock_documents(), _apply_stock_snapshots(), _apply_write_offs(), correct_inventory_audits(), _correct_outgoing(), correct_stocks(), delete_stock_documents() (+15 more)

### Community 225 - "Op"
Cohesion: 0.10
Nodes (8): Op, _postman_request(), Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 233 - "_cid"
Cohesion: 0.06
Nodes (27): api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test(), _cashboxes_in_scope(), _cid(), _company_branch_ids_subq(), _company_user_ids_subq() (+19 more)

### Community 234 - "kitchen/services.py"
Cohesion: 0.08
Nodes (40): MapHall, OrderBrief, OrderItemResponse, active_items(), add_items(), brief(), build_map(), cancel_item() (+32 more)

### Community 235 - "reset_company"
Cohesion: 0.25
Nodes (6): _audit_counts(), CompanyResetPreview, preview_company_reset(), count(), reset_company(), _restart_sequences()

### Community 237 - "resolve_ctx"
Cohesion: 0.06
Nodes (53): KitchenAttendanceCorrection, KitchenDay, KitchenDayBalance, KitchenEvent, KitchenOrderReturn, KitchenProductSetting, KitchenStation, KitchenStationMember (+45 more)

### Community 238 - "Product"
Cohesion: 0.06
Nodes (14): Branch, Customer, Price, Product, one(), _env_int(), create_tenant(), ensure_control_schema() (+6 more)

### Community 241 - "retail_admin/di.py"
Cohesion: 0.13
Nodes (9): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), role_value() (+1 more)

### Community 242 - "build_catalog"
Cohesion: 0.20
Nodes (7): search_terms(), build_catalog(), Catalog, Category, postman_collection(), Section, slugify()

### Community 244 - "correct_from_1c"
Cohesion: 0.20
Nodes (4): correct_from_1c(), apply_from_1c(), correct_supplier_returns(), correct_write_offs()

### Community 245 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

### Community 247 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 248 - "Retail admin — rollar va bo'limlar"
Cohesion: 0.25
Nodes (7): Foydalanuvchi uchun cheklash (faqat admin panel), Omborchi va aksiyalar — 2026-10-28, Omborchi va IKPU (MXIK) kodi — 2026-10-05, Oshxona — 2026-10-29 (v2 bilan kengaytirildi), Retail admin — rollar va bo'limlar, Telegram bot (kuryer) — 2026-10-29, Yig'uvchi (PICKER) va mobil buyurtmalar — 2026-10-29

### Community 249 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 250 - "pg_tools.py"
Cohesion: 0.24
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 253 - "sale/routes.py"
Cohesion: 0.08
Nodes (33): scope_returns(), scope_sales(), _attach_returned(), cancel_sale_endpoint(), cashbox_report(), _check_cashbox_branch(), create_cashbox(), create_return() (+25 more)

### Community 258 - "catalog_service.py"
Cohesion: 0.10
Nodes (10): active_branch_ids(), build_order_items(), catalog_products(), catalog_products_page(), default_branch_id(), effective_prices(), effective_prices_detailed(), company_catalog() (+2 more)

### Community 259 - "user_detail"
Cohesion: 0.07
Nodes (14): clean_overrides(), role_access(), _branch_names_for_prices(), _managers_for(), _products_export_data(), role_order(), user_admin_access(), user_detail() (+6 more)

### Community 263 - "sales_analytics_json"
Cohesion: 0.33
Nodes (3): sales_analytics_json(), bucket(), scoped()

### Community 268 - "2. Profil va balans"
Cohesion: 0.12
Nodes (15): LoginTaken, 2.1. Mening profilim, 2.2. Profilni tahrirlash, 2.3. Balanslar (qarz), 2.3a. Qo'shimcha telefon (`phone_number1`), 2.4. QR kod (kassa skanerlashi uchun), 2.4a. Hisobni o'chirish, 2.5. Kashbek (+7 more)

### Community 269 - "Qoldiq analizi (admin panel)"
Cohesion: 0.29
Nodes (6): 1C dan API orqali (faylsiz), Farqni izlash («Izlash»), Fayl, Natija sahifasi, Qoldiq analizi (admin panel), Solishtirish

### Community 273 - "Kitchen v2 — bajarilgan ishlar hisoboti (2026-10-29)"
Cohesion: 0.22
Nodes (8): 1. Xulosa, 2. Bosqichlar va commitlar, 4. Spec'dan farqlar — kelishib olish kerak, 5. Qamrovga kirmagan / keyingi ishlar, 6. Qanday tekshirish, 7. Integratsiya uchun eslatmalar (ilova dasturchilariga), 8. Hujjatlar, Kitchen v2 — bajarilgan ishlar hisoboti (2026-10-29)

### Community 274 - "inRange"
Cohesion: 0.09
Nodes (30): API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), ai() (+22 more)

### Community 275 - "Kitchen v2 — restoran kontrakti (`/api/v1/kitchen/v2`)"
Cohesion: 0.33
Nodes (5): 1. Transport kontrakti, 2.1 Admin panel, 2. Endpointlar, 4. Spec'dan farqlar (adapterlar), Kitchen v2 — restoran kontrakti (`/api/v1/kitchen/v2`)

### Community 288 - "render_guide"
Cohesion: 0.12
Nodes (10): answer_html(), Guide, _guide_title(), md(), render_guide(), _walk(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan) (+2 more)

### Community 319 - "sync/services.py"
Cohesion: 0.11
Nodes (12): _apply_branch_fiscal(), apply_stock_transfer(), warehouse_of(), _coord_or_none(), _dec_or_none(), _parse_document_date(), _parse_number(), _parse_sold_at() (+4 more)

### Community 321 - "retail_admin/routes.py"
Cohesion: 0.03
Nodes (50): AIQueryRequest, business_context(), ai_ask(), analysis_template(), _back_to_products(), _billing_snapshot(), _cashback_dt(), _cashback_num() (+42 more)

### Community 324 - "ProductExpiry"
Cohesion: 0.15
Nodes (4): list_expiring(), ProductExpiry, _parse_shelf_date(), upsert_shelf_life()

### Community 339 - "is_superadmin"
Cohesion: 0.04
Nodes (36): billing_state(), preview_restock(), after_reset_cleanup(), normalize_scopes(), is_superadmin(), api_docs_token(), _api_keys_context(), _api_keys_scope() (+28 more)

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2557 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **139 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `User` connect `User` to `user/di.py`, `User`, `kitchen/routes.py`, `kitchen_v2_pages.py`, `stock_analysis/routes.py`, `sale/services.py`, `sqlalchemy`, `sync/routes.py`, `BaseModel`, `pydantic`, `idempotent`, `analytics/routes.py`, `is_superadmin`, `routes_images.py`, `customer/routes.py`, `C2Manager`, `bridge/routes.py`, `CustomerOrder`, `app_version/routes.py`, `text`, `shift_reports.py`, `label_request/routes.py`, `transport.py`, `working_session_tracking/routes.py`, `station/routes.py`, `telegram_pages.py`, `routes_attendance.py`, `sync/services.py`, `trace`, `retail_admin/routes.py`, `UserType`, `product/routes.py`, `fiscal/routes.py`, `routes_print.py`, `station/service.py`, `warehouse/routes.py`, `product_history.py`, `re`, `cart_removal/routes.py`, `desktop_update/routes.py`, `bus.py`, `sqlalchemy_ext_asyncio`, `kitchen_pages.py`, `kitchen/services.py`, `resolve_ctx`, `Product`, `retail_admin/di.py`, `telegram_courier/service.py`, `low_stock/routes.py`, `branch_data/routes.py`, `scoping.py`, `sale/routes.py`?**
  _High betweenness centrality (0.106) - this node is a cross-community bridge._
- **Are the 255 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 255 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `user/di.py` be split into smaller, more focused modules?**
  _Cohesion score 0.10253699788583509 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `inRange` to `.external_id`, `_cid`, `chart.umd.min.js`?**
  _High betweenness centrality (0.089) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.04738562091503268 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `cart_removal/routes.py` to `MXSell'dan ma'lumot olish — sodda qo'llanma`, `retail_admin/routes.py`, `Ma'lumotlar ombori xaritasi`, `inRange`, `User`?**
  _High betweenness centrality (0.073) - this node is a cross-community bridge._