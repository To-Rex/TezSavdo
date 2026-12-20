# Graph Report - MXSellBackend  (2026-10-29)

## Corpus Check
- 488 files · ~554,522 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 7508 nodes · 24345 edges · 324 communities (193 shown, 131 thin omitted)
- Extraction: 91% EXTRACTED · 9% INFERRED · 0% AMBIGUOUS · INFERRED: 2248 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `a24187f9`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- get_current_user
- User
- chart.umd.min.js
- kitchen/routes.py
- kitchen_v2_pages.py
- Request
- analytics/service.py
- i
- product_export.py
- stock_analysis/routes.py
- sale/services.py
- sync/services.py
- sqlalchemy
- BaseModel
- images.py
- mobile_routes.py
- routes_orders.py
- app.py
- tn
- MXSell Retail ↔ 1C integratsiya API
- idempotent
- routes_images.py
- analytics/routes.py
- retail_admin/di.py
- logo.py
- places.py
- station/schemas.py
- minio_storage.py
- a
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- test_customer_picking.py
- promotion/routes.py
- app_version/routes.py
- text
- Issue tracker: GitHub
- days.py
- no_barcode.py
- label_request/routes.py
- station/service.py
- orders.py
- test_kitchen.py
- oo
- working_session_tracking/routes.py
- Triage
- UserService
- station/routes.py
- web_routes.py
- is_superadmin
- MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari
- picking_service.py
- company/reset.py
- teach/SKILL.md
- ensure_tenant_database
- n
- os
- Process
- success_response
- routes_attendance.py
- Ba
- .external_id
- sale/schemas.py
- MxikChoice
- stock_analysis/service.py
- mxik/service.py
- UserType
- Product
- API Endpoint'lar
- Codebase Design
- Sale
- transport.py
- base/errors.py
- warehouse/routes.py
- During the session
- product_history.py
- DesktopAppVersion
- HTML Report Format
- routers/auth.py
- sms_providers.py
- ro
- sn
- template.sh
- AppRepository
- apps/routes.py
- authentication.py
- xt
- kitchen_pages.py
- PostgresMigrationTests
- Ma'lumotlar ombori xaritasi
- Ask Matt
- ReturnDebtTests
- v2/errors.py
- JsonDB
- example_value
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- tenant_session
- mxik/schemas.py
- _cache_to_user
- bridge/routes.py
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- api_docs_1c.py
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- low_stock/routes.py
- printing.py
- last_id
- json
- Steps
- wayfinder/SKILL.md
- de
- fill.py
- cashback/service.py
- AppService
- branch_data/routes.py
- MarkingCode
- asyncio
- _alembic_config_for
- main
- zt
- PaymentsPullTests
- CustomerAccount
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- company/schemas.py
- AuthService
- user/jwt_handler.py
- <Questionnaire title>
- writing-shape/SKILL.md
- TenantIdTests
- diagnostics.py
- exp.py
- accept_order_endpoint
- Process
- customer/routes.py
- autofill.py
- answer_html
- Branch
- ho
- writing-beats/SKILL.md
- fill_products
- loop-me/SKILL.md
- Reference
- sync/routes.py
- C2Manager
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- AsyncSession
- API — `/api/v1/kitchen` (teg «Oshxona»)
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- .paid_amount
- url_with_database
- 3. Kompaniyalar va korporativ
- Jonli ulanish (realtime)
- mx-soft-distr
- pydantic
- AlembicVersion
- MXSell'dan ma'lumot olish — sodda qo'llanma
- restock.py
- validate_logo
- indexes.py
- Umumiy qoidalar
- realtime_ws
- list_cart_removals
- ProductMxikUpsertTests
- use_grant
- translit.py
- settings.py
- oo9f5a6b7c8d_kitchen_v2.py
- explain_sync_error
- shift_reports.py
- category.py
- sales_analytics_json
- kitchen/services.py
- Op
- routes_stations.py
- MemoryImageStore
- Retail admin — rollar va bo'limlar
- trace
- retail_admin/routes.py
- Kitchen v2 — restoran kontrakti (`/api/v1/kitchen/v2`)
- KitchenItemStatus
- 2.6 STOCK — qoldiq
- csv_table
- io
- database_backup/routes.py
- alembic
- sale/routes.py
- create_tenant
- _cid
- 2. Profil va balans
- Filial chek shabloni — «Hammaga yuklash»
- get_user_profile
- effective_prices
- Asosiy kassir — qaytarish va chekni bekor qilish
- Kitchen v2 — bajarilgan ishlar hisoboti (2026-10-29)
- inRange
- run_async_migrations
- api_docs.py
- tenancy.py

## God Nodes (most connected - your core abstractions)
1. `User` - 568 edges
2. `_redirect()` - 169 edges
3. `tn` - 127 edges
4. `UserType` - 118 edges
5. `can_write()` - 113 edges
6. `Product` - 111 edges
7. `text()` - 109 edges
8. `Branch` - 95 edges
9. `is_superadmin()` - 90 edges
10. `resolve_ctx()` - 84 edges

## Surprising Connections (you probably didn't know these)
- `Ekotizim (uchta repo birga ishlaydi)` --references--> `main()`  [INFERRED]
  CLAUDE.md → scripts/migrate_to_tenants.py
- `2.1. Mening profilim` --references--> `companies()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/customer/mobile_routes.py
- `3.1. Mening kompaniyalarim` --references--> `companies()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/customer/mobile_routes.py
- `2.3. Balanslar (qarz)` --references--> `balances()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/customer/mobile_routes.py
- `Omborchi va IKPU (MXIK) kodi — 2026-10-05` --references--> `can_edit_mxik()`  [INFERRED]
  docs/RETAIL_ADMIN_ROLES.md → apps/retail_admin/di.py

## Import Cycles
- None detected.

## Communities (324 total, 131 thin omitted)

### Community 0 - "get_current_user"
Cohesion: 0.13
Nodes (12): account_block_reason(), _api_key_user(), get_current_user(), get_optional_current_user(), _resolve_api_key_user(), _resolve_raw_api_key_user(), _resolve_user_by_id(), _resolve_user_by_legacy_token() (+4 more)

### Community 1 - "User"
Cohesion: 0.05
Nodes (101): remember(), can_write(), _admin_display_name(), analysis_trace_page(), analysis_upload(), api_keys_block(), api_keys_create(), api_keys_delete() (+93 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (74): at(), b(), beforeDatasetDraw(), beforeDatasetsDraw(), beforeLayout(), Bn(), _calculateBarIndexPixels(), _calculateBarValuePixels() (+66 more)

### Community 3 - "kitchen/routes.py"
Cohesion: 0.09
Nodes (32): KitchenOrder, add_items(), _branch_names(), cancel_order(), close_order(), create_hall(), create_table(), delete_hall() (+24 more)

### Community 4 - "kitchen_v2_pages.py"
Cohesion: 0.08
Nodes (58): effective_policy(), copy_job(), create_pairing_code(), run(), create_printer(), patch_printer(), put_station_routing(), resolve_job() (+50 more)

### Community 5 - "Request"
Cohesion: 0.06
Nodes (65): backup_available(), catalog_for(), ai_page(), analysis_detail(), analysis_page(), api_docs_category(), api_docs_guide(), api_docs_page() (+57 more)

### Community 6 - "analytics/service.py"
Cohesion: 0.22
Nodes (21): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+13 more)

### Community 7 - "i"
Cohesion: 0.09
Nodes (14): bs(), cs, ct(), es(), ge(), hs, is(), ks() (+6 more)

### Community 8 - "product_export.py"
Cohesion: 0.14
Nodes (14): bad_mxik_reason(), is_bad_mxik(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct (+6 more)

### Community 9 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (17): StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses() (+9 more)

### Community 11 - "sale/services.py"
Cohesion: 0.05
Nodes (47): CustomerBalance, CustomerTransaction, apply_customer_balance(), cashbox_external_id(), record_customer_transaction(), tx_balance_delta(), Payment, SaleRevision (+39 more)

### Community 12 - "sync/services.py"
Cohesion: 0.03
Nodes (81): delete_from_1c(), _apply_branch_fiscal(), apply_from_1c(), _apply_inventory_audits(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), apply_stock_transfer() (+73 more)

### Community 13 - "sqlalchemy"
Cohesion: 0.06
Nodes (20): ResetAudit, Base, TenantBilling, TenantPayment, SecurityKey, AiAudit, ShiftReport, StockAnalysisRow (+12 more)

### Community 14 - "BaseModel"
Cohesion: 0.08
Nodes (57): KitchenPrintRoute, agent_auth(), _agent_ctx(), _agent_job(), _agent_out(), begin_job(), _branch_doc(), claim_jobs() (+49 more)

### Community 15 - "images.py"
Cohesion: 0.07
Nodes (20): _product(), delete_product_image(), etag_of(), fetch(), image_url(), image_urls(), ImageStore, object_key() (+12 more)

### Community 16 - "mobile_routes.py"
Cohesion: 0.06
Nodes (62): public_base(), CustomerCompanyLink, CustomerFavorite, CustomerSupplier, add_address(), add_employee(), add_supplier(), AddressCreate (+54 more)

### Community 17 - "routes_orders.py"
Cohesion: 0.07
Nodes (51): explain(), accrue_after_sale(), assign_waiter(), cancel_item(), claim_ticket(), _display_name(), _financial_visible(), get_order() (+43 more)

### Community 18 - "app.py"
Cohesion: 0.05
Nodes (37): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+29 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (14): addBox(), Ae(), beforeUpdate(), configure(), d(), generateLabels(), initialize(), ke() (+6 more)

### Community 20 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.15
Nodes (13): 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0. Umumiy qoidalar, 1.1 A yo'nalish (1C → MXSell): JWT token, 1.1a A yo'nalish: API kalit bilan (tavsiya etiladi), 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya (+5 more)

### Community 21 - "idempotent"
Cohesion: 0.08
Nodes (51): KitchenFloor, include_optional(), branches(), context(), events(), operations_lookup(), station_ids_of(), cancel_reservation() (+43 more)

### Community 22 - "routes_images.py"
Cohesion: 0.05
Nodes (70): consume_challenge(), run(), run(), run(), verify_location(), run(), _assoc_out(), attach_image() (+62 more)

### Community 23 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 24 - "retail_admin/di.py"
Cohesion: 0.09
Nodes (14): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_edit_mxik(), can_view(), clean_overrides() (+6 more)

### Community 25 - "logo.py"
Cohesion: 0.21
Nodes (8): TenantLogo, delete_logo(), get_logo(), logo_url(), logo_url_for_tenant(), logo_urls(), save_logo(), version_of()

### Community 26 - "places.py"
Cohesion: 0.09
Nodes (34): KitchenHall, KitchenTable, KitchenReservation, KitchenSeating, active_seatings(), assert_no_overlap(), build_map(), create_seating() (+26 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (26): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+18 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.08
Nodes (19): export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir(), _env_num() (+11 more)

### Community 29 - "a"
Cohesion: 0.05
Nodes (31): a(), aa(), afterDatasetsUpdate(), afterUpdate(), bo, determineDataLimits(), Di(), draw() (+23 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.08
Nodes (31): ai_query(), _build_db_map(), _clean_sql(), LoggedAsyncClient, validate_sql(), AiConfig, _api_overview(), ask() (+23 more)

### Community 31 - "suggest.py"
Cohesion: 0.10
Nodes (21): MxikCode, _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights() (+13 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 34 - "test_customer_picking.py"
Cohesion: 0.10
Nodes (22): CustomerOrderItem, _accounts(), claim_order(), complete_order(), NoteIn, picking_detail(), picking_queue(), PickItemIn (+14 more)

### Community 35 - "promotion/routes.py"
Cohesion: 0.05
Nodes (36): DiscountType, Promotion, PromotionCategory, PromotionKind, PromotionProduct, PromotionScope, create_promotion(), delete_promotion() (+28 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "text"
Cohesion: 0.05
Nodes (12): text(), ensure_scale_indexes(), drop_invalid_indexes(), _apply(), _ensure_tenant_id_sequence(), migrate_database(), migration_lock(), _schema_is_empty() (+4 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "days.py"
Cohesion: 0.12
Nodes (16): KitchenOrderItem, availability_out(), balance(), check_step(), close_preview(), day_out(), get_day(), get_open_day() (+8 more)

### Community 40 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "station/service.py"
Cohesion: 0.12
Nodes (20): PosStation, _claim(), occupy_station(), release_station(), station_heartbeat(), _box_key(), broadcast_status(), _cashbox_rows() (+12 more)

### Community 43 - "orders.py"
Cohesion: 0.09
Nodes (28): assert_order_visible(), assert_station_scope(), billable_qty(), check_customer(), ensure_open(), ensure_unpaid(), get_order(), get_order_by_external() (+20 more)

### Community 44 - "test_kitchen.py"
Cohesion: 0.09
Nodes (19): HallBase, HallCreate, HallResponse, HallUpdate, MapHall, MapResponse, OrderCancel, OrderClose (+11 more)

### Community 45 - "oo"
Cohesion: 0.08
Nodes (19): ea(), ei(), fa(), ga(), ia(), Ie(), io(), je() (+11 more)

### Community 46 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (12): WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse (+4 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (28): Bad agent brief, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement), Good agent brief (PR) (+20 more)

### Community 48 - "UserService"
Cohesion: 0.22
Nodes (6): admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), UserService

### Community 49 - "station/routes.py"
Cohesion: 0.07
Nodes (30): company_branch_ids(), scope_by_branch(), _branch_names(), can_shift(), _check_branch(), close_station(), create_station(), delete_station() (+22 more)

### Community 50 - "web_routes.py"
Cohesion: 0.07
Nodes (50): CustomerAddress, account_by_refresh(), _active_account(), add_employee(), company_balances(), normalize_phone(), propagate_account_names(), request_code() (+42 more)

### Community 51 - "is_superadmin"
Cohesion: 0.04
Nodes (42): is_superadmin(), api_docs_token(), _api_keys_context(), _api_keys_scope(), branch_create(), _company_db(), _company_target(), customer_accounts_page() (+34 more)

### Community 52 - "MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari"
Cohesion: 0.08
Nodes (24): 10. Ilova uchun ish oqimi (xulosa), 11. Kassa uchun: QR bilan mijoz biriktirish (kassir tokeni), 1.1. Kod so'rash, 1.2. Kodni tasdiqlash (kirish), 1.3. Tokenni yangilash, 1. Kirish (Auth), 5.1. Manzillar ro'yxati, 5.2. Manzil qo'shish (+16 more)

### Community 53 - "picking_service.py"
Cohesion: 0.12
Nodes (21): CustomerOrder, accept_order(), claim(), complete(), customer_item_out(), display_name(), effective_line(), effective_lines() (+13 more)

### Community 54 - "company/reset.py"
Cohesion: 0.08
Nodes (17): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+9 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "ensure_tenant_database"
Cohesion: 0.08
Nodes (20): 7. Verify, alembic_head(), alembic_heads(), apply_indexes(), concurrent_index_statement(), _engine_for(), ensure_company_row(), ensure_tenant_database() (+12 more)

### Community 57 - "n"
Cohesion: 0.08
Nodes (12): Be(), getMaxOverflow(), gn(), n(), ne(), numeric(), parseArrayData(), parsePrimitiveData() (+4 more)

### Community 58 - "os"
Cohesion: 0.07
Nodes (7): _read_env(), _env_int(), ApiKeysScopeTests, _Control, _Result, _tenant(), _Upload

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 61 - "success_response"
Cohesion: 0.07
Nodes (29): get_activities(), admin_create_app(), admin_delete_app(), admin_get_app(), admin_get_apps(), admin_toggle_publish(), admin_update_app(), _check_app_access() (+21 more)

### Community 62 - "routes_attendance.py"
Cohesion: 0.06
Nodes (43): KitchenAttendanceChallenge, KitchenAttendanceCorrection, KitchenAttendancePolicy, KitchenAttendanceSession, KitchenDay, KitchenDayBalance, KitchenIdempotencyKey, KitchenImage (+35 more)

### Community 63 - "Ba"
Cohesion: 0.13
Nodes (12): afterDraw(), afterEvent(), afterInit(), Ba, Bi(), Ci(), Fi(), f() (+4 more)

### Community 64 - ".external_id"
Cohesion: 0.15
Nodes (25): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+17 more)

### Community 65 - "sale/schemas.py"
Cohesion: 0.04
Nodes (36): run(), FiscalStatus, PaymentStatus, PaymentType, SaleStatus, CashboxBase, CashboxCreate, CashboxReorder (+28 more)

### Community 66 - "MxikChoice"
Cohesion: 0.25
Nodes (5): _canon(), count_choices(), remember_in(), _rows(), MxikChoice

### Community 67 - "stock_analysis/service.py"
Cohesion: 0.09
Nodes (24): ScaleSlot, analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json() (+16 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.15
Nodes (13): _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult, invalidate_count() (+5 more)

### Community 69 - "UserType"
Cohesion: 0.07
Nodes (36): ActivityService, control_user_to_user(), create_supervisor_grant(), UserStatus, UserType, authenticate_any(), login(), login_legacy() (+28 more)

### Community 70 - "Product"
Cohesion: 0.06
Nodes (55): bind_company(), check_company_field(), company_ok(), price_row_visible(), Brand, Category, Product, add_barcode() (+47 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "Sale"
Cohesion: 0.06
Nodes (32): _cashier_1c_id(), _cashier_name(), _ext(), _ext_via_sale(), _sale_field(), scoped_sale_ids(), FiscalService, FiscalReceipt (+24 more)

### Community 74 - "transport.py"
Cohesion: 0.26
Nodes (6): canonical(), _dec(), money_in(), qty_in(), _to_json(), V2ErrorReplay

### Community 75 - "base/errors.py"
Cohesion: 0.17
Nodes (11): _envelope(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _pg_error(), _request_id(), _response() (+3 more)

### Community 76 - "warehouse/routes.py"
Cohesion: 0.07
Nodes (34): preview_restock(), MovementType, Stock, Warehouse, _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse() (+26 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "product_history.py"
Cohesion: 0.12
Nodes (18): CartRemoval, _between(), _cart_query(), _count(), counts(), _dec(), _fmt_money(), _fmt_qty() (+10 more)

### Community 79 - "DesktopAppVersion"
Cohesion: 0.08
Nodes (21): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), DesktopAppVersion, app_kind() (+13 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "routers/auth.py"
Cohesion: 0.11
Nodes (13): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+5 more)

### Community 82 - "sms_providers.py"
Cohesion: 0.15
Nodes (7): _send_sms(), _post(), get_provider(), LogProvider, provider_configured(), SmsProvider, XabarchiProvider

### Community 83 - "ro"
Cohesion: 0.10
Nodes (15): ao(), ca, co(), da(), Do(), getBasePixel(), ha(), inXRange() (+7 more)

### Community 84 - "sn"
Cohesion: 0.08
Nodes (6): addElements(), en, kn(), ln(), qn(), sn

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "AppRepository"
Cohesion: 0.10
Nodes (8): AppRepository, CategoryRepository, UserRepository, VersionRepository, CategoryService, DashboardService, StatsService, MinioJsonDB

### Community 88 - "authentication.py"
Cohesion: 0.17
Nodes (14): authenticate(), _build_cache_data(), create_access_token(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache(), cache_get() (+6 more)

### Community 89 - "xt"
Cohesion: 0.06
Nodes (22): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+14 more)

### Community 90 - "kitchen_pages.py"
Cohesion: 0.19
Nodes (23): table_name_taken(), KitchenEvent, _branch_ok(), _bump(), _floor_ok(), _hall(), hall_create(), hall_delete() (+15 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.07
Nodes (28): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring (+20 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 95 - "v2/errors.py"
Cohesion: 0.13
Nodes (11): bad(), conflict(), forbidden(), from_http(), install(), not_found(), unavailable(), v2_error_handler() (+3 more)

### Community 97 - "example_value"
Cohesion: 0.21
Nodes (15): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+7 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.11
Nodes (13): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+5 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "tenant_session"
Cohesion: 0.04
Nodes (47): TenantBillingAudit, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit(), billing_cycle_once(), after_delete_cleanup() (+39 more)

### Community 101 - "mxik/schemas.py"
Cohesion: 0.22
Nodes (8): MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult, MxikImportResult, MxikSuggestionOut

### Community 102 - "_cache_to_user"
Cohesion: 0.16
Nodes (7): business_context(), normalize(), _cache_to_user(), _company_from_cache(), _company_to_cache(), _user_to_cache(), SessionCacheTests

### Community 103 - "bridge/routes.py"
Cohesion: 0.11
Nodes (18): ApiKey, generate_key(), hash_key(), authenticate(), create_key(), decrypt_key(), encrypt_key(), _fernet() (+10 more)

### Community 104 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 8. Commit, Notes (+3 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "api_docs_1c.py"
Cohesion: 0.16
Nodes (6): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms()

### Community 107 - "api_log/service.py"
Cohesion: 0.09
Nodes (22): ApiLogMiddleware, _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled() (+14 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 112 - "low_stock/routes.py"
Cohesion: 0.07
Nodes (34): build_workbook(), export_filename(), _when(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock() (+26 more)

### Community 113 - "printing.py"
Cohesion: 0.15
Nodes (9): active_printer(), bill_document(), canonical_bytes(), enqueue(), job_out(), route_for(), sha256_of(), run() (+1 more)

### Community 114 - "last_id"
Cohesion: 0.12
Nodes (13): last_id(), realtime_events(), 4.1. Kompaniya katalogi, 4.1b. Tovar rasmi (rasm fayli), 4.2. Sevimlilar ro'yxati, 4.3. Sevimlini qo'shish / o'chirish, 4. Katalog va sevimlilar, 6.1. Buyurtma yaratish (+5 more)

### Community 115 - "json"
Cohesion: 0.05
Nodes (32): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), normalize_low_stock(), _normalize_settings_access(), _out() (+24 more)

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
Cohesion: 0.08
Nodes (20): fill_for(), fill_in_session(), apply_fill(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch (+12 more)

### Community 120 - "cashback/service.py"
Cohesion: 0.11
Nodes (9): CashbackRule, CustomerBonusTransaction, accrue_for_sale(), active_rules(), money(), qualifies(), rule_bonus(), list_expiring() (+1 more)

### Community 121 - "AppService"
Cohesion: 0.10
Nodes (14): download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated(), get_screenshots(), get_single_version() (+6 more)

### Community 122 - "branch_data/routes.py"
Cohesion: 0.07
Nodes (27): branch_cashboxes(), branch_customers(), branch_info(), branch_payments(), branch_prices(), branch_products(), branch_promotions(), branch_returns() (+19 more)

### Community 123 - "MarkingCode"
Cohesion: 0.10
Nodes (11): ASLBelgisiService, MarkingCode, MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code() (+3 more)

### Community 124 - "asyncio"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 125 - "_alembic_config_for"
Cohesion: 0.20
Nodes (6): Config, _alembic_config(), _alembic_config_for(), _create_all_and_stamp(), MigrationChainTests, _script_directory()

### Community 126 - "main"
Cohesion: 0.15
Nodes (16): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes, dispose_all() (+8 more)

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 129 - "CustomerAccount"
Cohesion: 0.20
Nodes (5): CustomerAccount, touch_account_customers(), _accounts_by_customer(), _customer_ids_by_account_filters(), _sync_customer_accounts()

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 135 - "company/schemas.py"
Cohesion: 0.21
Nodes (9): CompanyBase, CompanyCreate, CompanyResponse, CompanyUpdate, CompanyWithBranchesResponse, SecurityKeyBase, SecurityKeyCreate, SecurityKeyResponse (+1 more)

### Community 136 - "AuthService"
Cohesion: 0.12
Nodes (13): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), get_me(), clear_data(), AuthService, _hash_password(), _verify_password() (+5 more)

### Community 137 - "user/jwt_handler.py"
Cohesion: 0.13
Nodes (16): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, authenticate_websocket(), unified_websocket_handler(), create_jwt_tokens(), create_access_token() (+8 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 141 - "diagnostics.py"
Cohesion: 0.15
Nodes (23): Check, check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio(), probe() (+15 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "accept_order_endpoint"
Cohesion: 0.33
Nodes (5): accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff()

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "customer/routes.py"
Cohesion: 0.04
Nodes (35): _codes(), customer_history(), customer_summary(), CustomerHistoryEntry, CustomerSummary, HistoryItem, HistoryPayment, parse_kinds() (+27 more)

### Community 147 - "autofill.py"
Cohesion: 0.15
Nodes (11): _after_commit(), _collect(), _discard(), drain(), fill_later(), install(), schedule_sweep(), _run() (+3 more)

### Community 148 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 149 - "Branch"
Cohesion: 0.08
Nodes (20): Branch, _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), set_branch_location(), update_branch() (+12 more)

### Community 150 - "ho"
Cohesion: 0.05
Nodes (17): Evidence, Guidance, Merge Danger, Sections, Summary, buildLookupTable(), buildTicks(), _generate() (+9 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 152 - "fill_products"
Cohesion: 0.20
Nodes (4): count_mxik(), fill_products(), import_mxik(), search_mxik()

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 156 - "sync/routes.py"
Cohesion: 0.05
Nodes (40): _assigned_or(), assigned_warehouse_ids(), company_product_ids(), is_superadmin(), _own_branch_or_fallback(), scope_by_product(), scope_by_warehouse(), scope_company() (+32 more)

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

### Community 162 - "AsyncSession"
Cohesion: 0.16
Nodes (14): _attach_logo_urls(), create_company(), create_security_key(), delete_company(), delete_company_logo(), delete_security_key(), get_company(), get_security_key() (+6 more)

### Community 164 - "API — `/api/v1/kitchen` (teg «Oshxona»)"
Cohesion: 0.18
Nodes (10): Admin panel, API — `/api/v1/kitchen` (teg «Oshxona»), Jadvallar, Jonli kanal, JSON — ochish, JSON — yopish, Kassa oqimi, Kod (+2 more)

### Community 169 - ".paid_amount"
Cohesion: 0.17
Nodes (9): 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar), 5. Sotuvlarni olish, Qaytarishlar, Sotuvni bekor qilish (storno) (+1 more)

### Community 170 - "url_with_database"
Cohesion: 0.20
Nodes (7): create_database_if_missing(), database_exists(), drop_tenant_database(), _existing_databases(), tenant_database_size(), url_parts(), url_with_database()

### Community 171 - "3. Kompaniyalar va korporativ"
Cohesion: 0.22
Nodes (9): 3.1. Mening kompaniyalarim, 3.1b. Kompaniya logotipi (rasm), 3.2. Xodimlar ro'yxati, 3.3. Xodim qo'shish, 3.4. Xodimni o'chirish, 3.5. O'z yetkazib beruvchilarim, 3.6. Yetkazib beruvchi qo'shish, 3.7. Yetkazib beruvchini o'chirish (+1 more)

### Community 173 - "Jonli ulanish (realtime)"
Cohesion: 0.18
Nodes (10): `customer_order` — 2026-10-29 (mijoz buyurtmasi, yig'uvchi), GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `kitchen_order`, `kitchen_layout` — 2026-10-29 (oshxona), Kitchen v2 — `GET /api/v1/kitchen/v2/events` (outbox) + jonli signal, `negative_sale` — 2026-10-06 (+2 more)

### Community 195 - "pydantic"
Cohesion: 0.05
Nodes (20): AlembicVersionCreate, AlembicVersionResponse, AppCreate, AppUpdate, VersionCreate, VersionUpdate, VersionInfoResponse, VersionRecordResponse (+12 more)

### Community 196 - "AlembicVersion"
Cohesion: 0.21
Nodes (5): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions()

### Community 197 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.08
Nodes (23): cashier_name(), LoginTaken, 0.4 Xato formati (A yo'nalishda), API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, 10.1 Xato javobi qanday ko'rinadi (+15 more)

### Community 198 - "restock.py"
Cohesion: 0.14
Nodes (14): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+6 more)

### Community 201 - "validate_logo"
Cohesion: 0.22
Nodes (3): detect_mime(), validate_logo(), LogoValidationTests

### Community 204 - "indexes.py"
Cohesion: 0.31
Nodes (5): Behavioral, not procedural, _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 206 - "Umumiy qoidalar"
Cohesion: 0.22
Nodes (9): Buyurtma holatlari (`status`), Hisob rollari (`account.role`), Hisob turlari (`account.kind`), Korporativ xodim rollari (`link.role`), OTP qoidalari, Sahifalash (infinite scroll), Telefon formati, Umumiy qoidalar (+1 more)

### Community 207 - "realtime_ws"
Cohesion: 0.24
Nodes (4): subscribe_local(), unsubscribe_local(), _authenticate(), realtime_ws()

### Community 208 - "list_cart_removals"
Cohesion: 0.13
Nodes (9): describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn (+1 more)

### Community 213 - "use_grant"
Cohesion: 0.25
Nodes (4): SupervisorGrantUse, approver_id(), approver_name(), use_grant()

### Community 217 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 221 - "oo9f5a6b7c8d_kitchen_v2.py"
Cohesion: 0.29
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 222 - "explain_sync_error"
Cohesion: 0.33
Nodes (4): explain_sync_error(), _looks_uzbek(), _sync_reason(), translate_fragment()

### Community 225 - "shift_reports.py"
Cohesion: 0.18
Nodes (13): compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut(), list_for_station() (+5 more)

### Community 233 - "sales_analytics_json"
Cohesion: 0.33
Nodes (3): sales_analytics_json(), bucket(), scoped()

### Community 234 - "kitchen/services.py"
Cohesion: 0.07
Nodes (42): OrderBrief, OrderItemResponse, OrderResponse, TableResponse, active_items(), add_items(), brief(), build_map() (+34 more)

### Community 235 - "Op"
Cohesion: 0.11
Nodes (7): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 237 - "routes_stations.py"
Cohesion: 0.08
Nodes (40): adjustment(), run(), availability(), close_day(), close_preview(), _cook_scope(), current_day(), _ledger_write() (+32 more)

### Community 238 - "MemoryImageStore"
Cohesion: 0.09
Nodes (11): MemoryImageStore, Ekotizim (uchta repo birga ishlaydi), Ishga tushirish / tekshirish, Konvensiyalar, MXSellBackend — Claude uchun qisqa yo'riqnoma, Tuzilma — qayerga qarash, ensure_runtime_columns(), ensure_runtime_tables() (+3 more)

### Community 241 - "Retail admin — rollar va bo'limlar"
Cohesion: 0.29
Nodes (6): Foydalanuvchi uchun cheklash (faqat admin panel), Omborchi va aksiyalar — 2026-10-28, Omborchi va IKPU (MXIK) kodi — 2026-10-05, Oshxona — 2026-10-29 (v2 bilan kengaytirildi), Retail admin — rollar va bo'limlar, Yig'uvchi (PICKER) va mobil buyurtmalar — 2026-10-29

### Community 242 - "trace"
Cohesion: 0.10
Nodes (18): _dec(), _mentions(), _name(), _q(), trace(), day(), flag(), pseudo() (+10 more)

### Community 244 - "retail_admin/routes.py"
Cohesion: 0.03
Nodes (41): AIQueryRequest, ai_ask(), _analysis_row_view(), analysis_template(), _back_to_products(), _cashback_dt(), _cashback_num(), _company_choices() (+33 more)

### Community 245 - "Kitchen v2 — restoran kontrakti (`/api/v1/kitchen/v2`)"
Cohesion: 0.33
Nodes (5): 1. Transport kontrakti, 2.1 Admin panel, 2. Endpointlar, 4. Spec'dan farqlar (adapterlar), Kitchen v2 — restoran kontrakti (`/api/v1/kitchen/v2`)

### Community 246 - "KitchenItemStatus"
Cohesion: 0.40
Nodes (3): KitchenItemStatus, KitchenOrderStatus, QueueItem

### Community 247 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 249 - "io"
Cohesion: 0.29
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 250 - "database_backup/routes.py"
Cohesion: 0.11
Nodes (20): dump_tenant_database(), find_tool(), install_status(), _run(), start_background_install(), tool_env(), tools_present(), _version_key() (+12 more)

### Community 252 - "alembic"
Cohesion: 0.01
Nodes (47): upgrade(), upgrade(), upgrade(), upgrade(), upgrade(), upgrade(), upgrade(), upgrade() (+39 more)

### Community 253 - "sale/routes.py"
Cohesion: 0.07
Nodes (34): scope_returns(), scope_sales(), _attach_returned(), cancel_sale_endpoint(), cashbox_report(), _check_cashbox_branch(), create_cashbox(), create_return() (+26 more)

### Community 258 - "create_tenant"
Cohesion: 0.10
Nodes (6): create_tenant(), ensure_control_schema(), rebind_control(), MobileCatalogPriceTests, call(), ProductImageTests

### Community 259 - "_cid"
Cohesion: 0.05
Nodes (28): company_for(), resolve_config(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test(), _cashboxes_in_scope(), _cid() (+20 more)

### Community 263 - "2. Profil va balans"
Cohesion: 0.29
Nodes (7): 2.1. Mening profilim, 2.2. Profilni tahrirlash, 2.3. Balanslar (qarz), 2.3a. Qo'shimcha telefon (`phone_number1`), 2.4. QR kod (kassa skanerlashi uchun), 2.5. Kashbek, 2. Profil va balans

### Community 268 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 270 - "effective_prices"
Cohesion: 0.12
Nodes (9): active_branch_ids(), build_order_items(), catalog_products(), catalog_products_page(), default_branch_id(), effective_prices(), effective_prices_detailed(), cut_page() (+1 more)

### Community 273 - "Kitchen v2 — bajarilgan ishlar hisoboti (2026-10-29)"
Cohesion: 0.22
Nodes (8): 1. Xulosa, 2. Bosqichlar va commitlar, 4. Spec'dan farqlar — kelishib olish kerak, 5. Qamrovga kirmagan / keyingi ishlar, 6. Qanday tekshirish, 7. Integratsiya uchun eslatmalar (ilova dasturchilariga), 8. Hujjatlar, Kitchen v2 — bajarilgan ishlar hisoboti (2026-10-29)

### Community 274 - "inRange"
Cohesion: 0.08
Nodes (30): API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel, Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari) (+22 more)

### Community 275 - "run_async_migrations"
Cohesion: 0.33
Nodes (3): do_run_migrations(), run_async_migrations(), run_migrations_online()

### Community 288 - "api_docs.py"
Cohesion: 0.11
Nodes (19): build_catalog(), _build_op(), Catalog, Category, _description_html(), _fallback_purpose(), _first_paragraph(), Guide (+11 more)

### Community 294 - "tenancy.py"
Cohesion: 0.05
Nodes (33): company_user_ids(), Company, CustomerOtp, Device, create_device(), delete_device(), get_device(), list_devices() (+25 more)

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2499 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **131 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `User` connect `User` to `get_current_user`, `create_tenant`, `kitchen/routes.py`, `kitchen_v2_pages.py`, `Request`, `_cid`, `stock_analysis/routes.py`, `user/jwt_handler.py`, `sale/services.py`, `sync/services.py`, `sqlalchemy`, `BaseModel`, `accept_order_endpoint`, `get_user_profile`, `routes_orders.py`, `customer/routes.py`, `idempotent`, `routes_images.py`, `analytics/routes.py`, `fill_products`, `retail_admin/di.py`, `places.py`, `sync/routes.py`, `C2Manager`, `ai_assistant.py`, `sale_export.py`, `test_customer_picking.py`, `promotion/routes.py`, `app_version/routes.py`, `tenancy.py`, `label_request/routes.py`, `station/service.py`, `test_kitchen.py`, `working_session_tracking/routes.py`, `station/routes.py`, `is_superadmin`, `picking_service.py`, `os`, `routes_attendance.py`, `AlembicVersion`, `MXSell'dan ma'lumot olish — sodda qo'llanma`, `Product`, `UserType`, `Sale`, `transport.py`, `warehouse/routes.py`, `product_history.py`, `DesktopAppVersion`, `list_cart_removals`, `realtime_ws`, `authentication.py`, `kitchen_pages.py`, `shift_reports.py`, `tenant_session`, `_cache_to_user`, `bridge/routes.py`, `sales_analytics_json`, `database_backup/routes.py`, `kitchen/services.py`, `routes_stations.py`, `low_stock/routes.py`, `last_id`, `json`, `retail_admin/routes.py`, `trace`, `branch_data/routes.py`, `MarkingCode`, `asyncio`, `sale/routes.py`?**
  _High betweenness centrality (0.131) - this node is a cross-community bridge._
- **Are the 475 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 475 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `get_current_user` be split into smaller, more focused modules?**
  _Cohesion score 0.13405797101449277 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `inRange` to `.external_id`, `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.071) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.05254220357606633 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `User`, `tenancy.py`, `list_cart_removals`, `retail_admin/routes.py`, `Ma'lumotlar ombori xaritasi`?**
  _High betweenness centrality (0.068) - this node is a cross-community bridge._