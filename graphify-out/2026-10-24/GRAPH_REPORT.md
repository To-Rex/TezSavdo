# Graph Report - MXSellBackend  (2026-10-24)

## Corpus Check
- 409 files · ~427,670 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5662 nodes · 16805 edges · 274 communities (176 shown, 98 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 1203 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `40a19e19`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- AsyncSession
- User
- chart.umd.min.js
- sale/routes.py
- station/routes.py
- Request
- errors.py
- main
- product_export.py
- sync/services.py
- success_response
- sale/services.py
- pos_sync
- da
- control_session
- product/routes.py
- low_stock/service.py
- tn
- 2. Jadvallar ro'yxati
- fiscal/routes.py
- branch_data/routes.py
- AppRepository
- UserType
- stock_analysis/routes.py
- retail_admin/di.py
- station/schemas.py
- minio_storage.py
- tenancy.py
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- app.py
- app_version/routes.py
- a
- Issue tracker: GitHub
- product/schemas.py
- ro
- label_request/routes.py
- MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari
- mobile_routes.py
- analytics/service.py
- promotion/routes.py
- notification/schemas.py
- Triage
- cancel_sale_endpoint
- _cid
- web_routes.py
- indexes.py
- bus.py
- rules.py
- asyncio
- teach/SKILL.md
- answer_html
- n
- 3. Kompaniyalar va korporativ
- Process
- customer/control_models.py
- shift_reports.py
- routers/auth.py
- User
- name
- settings.py
- analytics/schemas.py
- fill.py
- mxik/service.py
- AppService
- MXSell Retail ↔ 1C integratsiya API
- API Endpoint'lar
- Codebase Design
- working_session_tracking/routes.py
- UserService
- location/routes.py
- category.py
- During the session
- analytics/routes.py
- oo
- HTML Report Format
- stock_analysis/service.py
- s
- example_value
- sn
- template.sh
- build_order_items
- alembic_version/routes.py
- claim_login
- update
- fill_products
- low_stock/routes.py
- Ma'lumotlar ombori xaritasi
- Ask Matt
- VersionRepository
- models/app.py
- Product
- app_store/routes.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- JsonDB
- mxik/schemas.py
- apikey/service.py
- station_report
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- api_docs_1c.py
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- i
- sqlalchemy
- MarkingCodeStatus
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- C2Manager
- _company_target
- create_customer
- list_cart_removals
- pg_tools.py
- x_report
- ai_query
- zt
- trace
- migrate.py
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- diagnostics.py
- learn.py
- Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel
- restock.py
- <Questionnaire title>
- writing-shape/SKILL.md
- api_docs_ai_ask
- Migrate to Shoehorn
- exp.py
- typing
- Process
- Multi-tenant: har kompaniyaga alohida baza
- cart_removal_export.py
- ho
- writing-beats/SKILL.md
- loop-me/SKILL.md
- Reference
- tenant_middleware.py
- device/schemas.py
- fill_for
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- sync/routes.py
- Umumiy qoidalar
- warehouse_quick_json
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- Op
- sales_product_analytics_json
- sales_analytics_json
- json
- o
- mx-soft-distr
- apply_stock_transfer
- os
- api_docs.py
- 2.6 STOCK — qoldiq
- text
- current_tenant_id
- translit.py
- 5. Manzillar
- Qoldiq analizi (admin panel)
- Sale
- bind_default_engine
- Savatdan o'chirilganlar
- Filial chek shabloni — «Hammaga yuklash»
- cashbox_report
- _apply_branch_fiscal
- env.py
- retail_admin/routes.py
- LoginTaken
- _resolve_branch
- 2. Profil va balans
- k6f2c0d5e7a8_stock_history_any_increase.py
- mobile_service.py
- warehouse/routes.py

## God Nodes (most connected - your core abstractions)
1. `User` - 300 edges
2. `tn` - 127 edges
3. `_redirect()` - 121 edges
4. `UserType` - 92 edges
5. `is_superadmin()` - 79 edges
6. `Base` - 77 edges
7. `can_write()` - 70 edges
8. `is_superadmin()` - 66 edges
9. `_render()` - 63 edges
10. `clamp_limit()` - 61 edges

## Surprising Connections (you probably didn't know these)
- `2.2. Profilni tahrirlash` --references--> `name()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/retail_admin/routes.py
- `3.3. Xodim qo'shish` --references--> `name()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/retail_admin/routes.py
- `3.6. Yetkazib beruvchi qo'shish` --references--> `name()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/retail_admin/routes.py
- `Tashkiliy tuzilma` --references--> `name()`  [INFERRED]
  docs/DATABASE_MAP.md → apps/retail_admin/routes.py
- `Kompaniyalar va Filiallar sahifalari — 2026-10-06` --references--> `_company_db()`  [INFERRED]
  docs/MULTI_TENANT.md → apps/retail_admin/routes.py

## Import Cycles
- None detected.

## Communities (274 total, 98 thin omitted)

### Community 0 - "AsyncSession"
Cohesion: 0.12
Nodes (19): _claim(), close_station(), occupy_station(), open_station(), release_station(), _shift_actor(), _station_for(), station_heartbeat() (+11 more)

### Community 1 - "User"
Cohesion: 0.05
Nodes (99): remember(), barcode_cache_key(), delete_product(), can_edit_mxik(), can_write(), api_keys_block(), api_keys_create(), api_keys_delete() (+91 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (80): API (`/api/v1/low-stock`), Hodisalar, Oqim (Redis), ai(), at(), average(), b(), beforeLayout() (+72 more)

### Community 3 - "sale/routes.py"
Cohesion: 0.05
Nodes (27): accept_order(), Cashbox, FiscalStatus, PaymentStatus, PaymentType, ReturnPayment, SaleRevision, SaleStatus (+19 more)

### Community 4 - "station/routes.py"
Cohesion: 0.11
Nodes (19): company_branch_ids(), scope_by_branch(), PosStation, _branch_names(), can_shift(), _check_branch(), create_station(), delete_station() (+11 more)

### Community 5 - "Request"
Cohesion: 0.06
Nodes (44): backup_available(), catalog_for(), is_superadmin(), ai_ask(), ai_page(), analysis_page(), analysis_trace_page(), api_docs_category() (+36 more)

### Community 6 - "errors.py"
Cohesion: 0.11
Nodes (14): _envelope(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error(), _request_id() (+6 more)

### Community 7 - "main"
Cohesion: 0.13
Nodes (18): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes, dispose_all() (+10 more)

### Community 8 - "product_export.py"
Cohesion: 0.16
Nodes (13): is_bad_mxik(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status() (+5 more)

### Community 9 - "sync/services.py"
Cohesion: 0.04
Nodes (71): PaymentCreate, delete_from_1c(), _apply_inventory_audits(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), _apply_write_offs(), _arr() (+63 more)

### Community 11 - "success_response"
Cohesion: 0.10
Nodes (20): admin_create_app(), admin_update_app(), admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), admin_create_version(), admin_delete_version() (+12 more)

### Community 12 - "sale/services.py"
Cohesion: 0.04
Nodes (51): Customer, CustomerTransaction, CustomerTransactionType, attach_customer_by_qr(), AttachByQr, _cashbox_external_id(), create_customer_transaction(), create_customer_via_1c() (+43 more)

### Community 13 - "pos_sync"
Cohesion: 0.06
Nodes (23): explain_sync_error(), scope_by_warehouse(), ack_no_barcode(), correct_from_1c(), _doc_ids_suffix(), get_catalog(), _scoped(), list_sync_logs() (+15 more)

### Community 14 - "da"
Cohesion: 0.09
Nodes (21): Ae(), Bn(), _calculateBarIndexPixels(), _calculateBarValuePixels(), da(), getBasePixel(), getLabelAndValue(), getLabelForValue() (+13 more)

### Community 16 - "control_session"
Cohesion: 0.05
Nodes (35): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+27 more)

### Community 17 - "product/routes.py"
Cohesion: 0.06
Nodes (43): bind_company(), check_company_field(), company_ok(), is_superadmin(), price_row_visible(), scope_company(), scope_prices(), scope_products() (+35 more)

### Community 18 - "low_stock/service.py"
Cohesion: 0.13
Nodes (11): BranchSetting, normalize_low_stock(), branch_warehouses(), compute(), _f(), load_thresholds(), save_thresholds(), scope_warehouse_ids() (+3 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (18): addBox(), configure(), d(), Di(), dt(), f(), ke(), Ni() (+10 more)

### Community 20 - "2. Jadvallar ro'yxati"
Cohesion: 0.15
Nodes (11): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), Katalog, Mijozlar, Qoldiq (+3 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.08
Nodes (18): FiscalService, FiscalReceipt, FiscalReceiptStatus, pending_fiscal_returns(), report_sale_fiscal(), _require_write(), retry_fiscal_receipt(), update_fiscal_receipt() (+10 more)

### Community 22 - "branch_data/routes.py"
Cohesion: 0.07
Nodes (32): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+24 more)

### Community 23 - "AppRepository"
Cohesion: 0.18
Nodes (8): AppRepository, CategoryRepository, UserRepository, admin_delete_app(), admin_toggle_publish(), _check_app_access(), get_categories(), CategoryService

### Community 24 - "UserType"
Cohesion: 0.05
Nodes (50): get_activities(), ActivityService, BranchBase, BranchCreate, BranchFiscalFields, BranchResponse, BranchUpdate, create_company() (+42 more)

### Community 25 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (16): _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses(), list_stock_analysis_rows() (+8 more)

### Community 26 - "retail_admin/di.py"
Cohesion: 0.11
Nodes (12): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), role_value() (+4 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (25): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+17 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.09
Nodes (21): clear_data(), export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir() (+13 more)

### Community 29 - "tenancy.py"
Cohesion: 0.05
Nodes (45): _config(), process_pending_once(), one(), _default_engine_url(), _alembic_config_for(), alembic_head(), apply_indexes(), concurrent_index_statement() (+37 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.10
Nodes (26): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), describe_table() (+18 more)

### Community 31 - "suggest.py"
Cohesion: 0.10
Nodes (20): _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights(), invalidate_cache() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 35 - "app.py"
Cohesion: 0.04
Nodes (36): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+28 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "a"
Cohesion: 0.08
Nodes (20): a(), aa(), afterDatasetsUpdate(), afterDraw(), afterEvent(), afterInit(), afterUpdate(), Ba (+12 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "product/schemas.py"
Cohesion: 0.12
Nodes (16): BarcodeCreate, BrandBase, BrandCreate, BrandResponse, BrandUpdate, CategoryBase, CategoryCreate, CategoryResponse (+8 more)

### Community 40 - "ro"
Cohesion: 0.12
Nodes (11): ao(), Bi(), Ci(), co(), Do(), Fi(), inXRange(), inYRange() (+3 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari"
Cohesion: 0.06
Nodes (30): 10. Ilova uchun ish oqimi (xulosa), 11.1. QR orqali mijozni kompaniyaga biriktirish, 11. Kassa uchun: QR bilan mijoz biriktirish (kassir tokeni), 1.1. Kod so'rash, 1.2. Kodni tasdiqlash (kirish), 1.3. Tokenni yangilash, 1. Kirish (Auth), 4.1. Kompaniya katalogi (+22 more)

### Community 43 - "mobile_routes.py"
Cohesion: 0.09
Nodes (49): add_address(), add_employee(), add_supplier(), AddressCreate, admin_account_update(), admin_accounts(), admin_assign_delivery(), admin_deliveries() (+41 more)

### Community 44 - "analytics/service.py"
Cohesion: 0.23
Nodes (20): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+12 more)

### Community 45 - "promotion/routes.py"
Cohesion: 0.18
Nodes (14): company_product_ids(), scope_promotion_refs(), Promotion, create_promotion(), delete_promotion(), get_promotion(), list_promotions(), _promotion_query() (+6 more)

### Community 46 - "notification/schemas.py"
Cohesion: 0.12
Nodes (13): AdminNotificationBy1cIdCreate, AdminNotificationCreate, NotificationBase, NotificationCreate, NotificationResponse, NotificationStatusResponse, NotificationUpdate, NotificationUserStatusBase (+5 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (28): Bad agent brief, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement), Good agent brief (PR) (+20 more)

### Community 48 - "cancel_sale_endpoint"
Cohesion: 0.09
Nodes (14): _attach_returned(), cancel_sale_endpoint(), create_return(), create_sale(), get_return(), get_sale(), get_sale_by_external(), list_returns() (+6 more)

### Community 49 - "_cid"
Cohesion: 0.08
Nodes (47): analysis_detail(), apps_page(), _branch_names_for_prices(), _branches_for(), branches_page(), cart_removals_page(), _cashboxes_in_scope(), cashboxes_page() (+39 more)

### Community 50 - "web_routes.py"
Cohesion: 0.19
Nodes (33): _account(), _active_link(), addresses_add(), addresses_page(), addresses_remove(), _balances(), company_order(), company_page() (+25 more)

### Community 51 - "indexes.py"
Cohesion: 0.31
Nodes (5): Behavioral, not procedural, _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 52 - "bus.py"
Cohesion: 0.07
Nodes (21): _id_key(), last_id(), _memory_id(), _memory_put(), since(), stream_key(), subscribe_local(), unsubscribe_local() (+13 more)

### Community 53 - "rules.py"
Cohesion: 0.07
Nodes (17): DiscountType, PromotionScope, dec(), money(), normalize_days(), normalize_kind(), normalize_scope(), normalize_time() (+9 more)

### Community 54 - "asyncio"
Cohesion: 0.05
Nodes (53): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), dump_tenant_database() (+45 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 57 - "n"
Cohesion: 0.05
Nodes (20): Be(), beforeUpdate(), ei(), fn(), g(), gn(), initialize(), je() (+12 more)

### Community 58 - "3. Kompaniyalar va korporativ"
Cohesion: 0.25
Nodes (8): 3.1. Mening kompaniyalarim, 3.2. Xodimlar ro'yxati, 3.3. Xodim qo'shish, 3.4. Xodimni o'chirish, 3.5. O'z yetkazib beruvchilarim, 3.6. Yetkazib beruvchi qo'shish, 3.7. Yetkazib beruvchini o'chirish, 3. Kompaniyalar va korporativ

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "customer/control_models.py"
Cohesion: 0.16
Nodes (8): CustomerAccount, CustomerAddress, CustomerCompanyLink, CustomerFavorite, CustomerOrder, CustomerOrderItem, CustomerOtp, CustomerSupplier

### Community 61 - "shift_reports.py"
Cohesion: 0.16
Nodes (13): ShiftReport, compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut() (+5 more)

### Community 62 - "routers/auth.py"
Cohesion: 0.06
Nodes (25): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate (+17 more)

### Community 63 - "User"
Cohesion: 0.07
Nodes (42): company_user_ids(), scope_by_product(), scope_returns(), scope_sales(), scoped_sale_ids(), Company, SecurityKey, create_security_key() (+34 more)

### Community 64 - "name"
Cohesion: 0.10
Nodes (26): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+18 more)

### Community 66 - "analytics/schemas.py"
Cohesion: 0.20
Nodes (14): Bucket, Delta, Money, OverviewResponse, Period, ProductRow, ProductsResponse, Recommendation (+6 more)

### Community 67 - "fill.py"
Cohesion: 0.13
Nodes (12): apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan (+4 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.14
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "AppService"
Cohesion: 0.15
Nodes (14): admin_get_app(), admin_get_apps(), download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated() (+6 more)

### Community 70 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.13
Nodes (13): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar) (+5 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (12): WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse (+4 more)

### Community 74 - "UserService"
Cohesion: 0.15
Nodes (6): admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), UserService

### Community 75 - "location/routes.py"
Cohesion: 0.12
Nodes (16): Location, authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations() (+8 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.22
Nodes (11): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+3 more)

### Community 79 - "oo"
Cohesion: 0.10
Nodes (11): beforeDatasetDraw(), beforeDatasetsDraw(), beforeDraw(), es(), generateLabels(), Ie(), io(), no() (+3 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "stock_analysis/service.py"
Cohesion: 0.08
Nodes (25): ScaleSlot, StockAnalysis, StockAnalysisRow, analyze(), _d(), _db_price(), _dec(), _flag() (+17 more)

### Community 82 - "s"
Cohesion: 0.13
Nodes (14): buildTicks(), getRange(), l(), _i(), ii(), ji(), mo(), s() (+6 more)

### Community 83 - "example_value"
Cohesion: 0.21
Nodes (15): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+7 more)

### Community 84 - "sn"
Cohesion: 0.08
Nodes (8): addElements(), en, kn(), ln(), qn(), removeBox(), sn, stop()

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "build_order_items"
Cohesion: 0.38
Nodes (3): build_order_items(), catalog_products(), effective_prices()

### Community 87 - "alembic_version/routes.py"
Cohesion: 0.20
Nodes (6): AlembicVersion, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 88 - "claim_login"
Cohesion: 0.14
Nodes (12): filtered(), claim_login(), index_user(), login_conflict(), mine(), _norm_login(), rebuild_user_index(), rebuild_user_index_logged() (+4 more)

### Community 89 - "update"
Cohesion: 0.09
Nodes (9): an(), as(), ns(), on, os(), rs(), ts(), update() (+1 more)

### Community 90 - "fill_products"
Cohesion: 0.18
Nodes (5): count_mxik(), fill_products(), import_mxik(), search_mxik(), suggest_mxik()

### Community 91 - "low_stock/routes.py"
Cohesion: 0.11
Nodes (22): build_workbook(), export_filename(), _when(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock() (+14 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.12
Nodes (17): 1. Umumiy manzara, 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash (+9 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "VersionRepository"
Cohesion: 0.12
Nodes (3): VersionRepository, MinioJsonDB, slugify()

### Community 95 - "models/app.py"
Cohesion: 0.27
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 96 - "Product"
Cohesion: 0.14
Nodes (13): _after_commit(), _collect(), _discard(), drain(), fill_later(), install(), schedule_sweep(), _run() (+5 more)

### Community 97 - "app_store/routes.py"
Cohesion: 0.18
Nodes (5): admin_dashboard(), get_stats(), health_check(), DashboardService, StatsService

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.14
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 101 - "mxik/schemas.py"
Cohesion: 0.22
Nodes (8): MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult, MxikImportResult, MxikSuggestionOut

### Community 102 - "apikey/service.py"
Cohesion: 0.12
Nodes (12): ApiKey, generate_key(), hash_key(), api_key_login(), ApiKeyLogin, authenticate(), create_key(), decrypt_key() (+4 more)

### Community 103 - "station_report"
Cohesion: 0.22
Nodes (7): _box_key(), _cashbox_rows(), _finish_cashboxes(), _merge_cashboxes(), _public_cashboxes(), _staff_rows(), station_report()

### Community 104 - "Steps"
Cohesion: 0.14
Nodes (13): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+5 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "api_docs_1c.py"
Cohesion: 0.16
Nodes (6): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms()

### Community 107 - "api_log/service.py"
Cohesion: 0.11
Nodes (22): _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled(), fetch() (+14 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 112 - "i"
Cohesion: 0.07
Nodes (17): Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), bs(), cs, ct(), ge(), hs (+9 more)

### Community 113 - "sqlalchemy"
Cohesion: 0.02
Nodes (56): upgrade(), downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade() (+48 more)

### Community 114 - "MarkingCodeStatus"
Cohesion: 0.33
Nodes (4): MarkingCodeStatus, MarkingCodeReceive, MarkingCodeResponse, MarkingCodeUpdate

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.13
Nodes (16): cashier_name(), 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar, 1. Tizim qanday ishlaydi — bir qarashda, 2. To'rtta oddiy qoida, 3. Kirish (token olish), 5. Sotuvlarni olish, 6. Mijozlar va qarz (+8 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "de"
Cohesion: 0.29
Nodes (3): ce(), de, he()

### Community 120 - "_company_target"
Cohesion: 0.17
Nodes (7): _company_target(), _login_slug(), _username_candidates(), _username_suggestions(), _username_taken(), users_suggest_username(), compute()

### Community 122 - "create_customer"
Cohesion: 0.22
Nodes (5): _basic_auth_header(), create_client_in_1c(), create_customer(), onec_configured(), _blank_to_none()

### Community 123 - "list_cart_removals"
Cohesion: 0.12
Nodes (9): describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn (+1 more)

### Community 124 - "pg_tools.py"
Cohesion: 0.27
Nodes (6): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key()

### Community 125 - "x_report"
Cohesion: 0.18
Nodes (7): shift_report_detail(), station_reports(), x_report(), to_dict(), Asosiy kassir — qaytarish va chekni bekor qilish, Chegirma huquqi (`can_discount`), Rahbar tasdig'i — bir martalik

### Community 126 - "ai_query"
Cohesion: 0.18
Nodes (5): ai_query(), AIQueryRequest, _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 128 - "trace"
Cohesion: 0.21
Nodes (9): _mentions(), _name(), _q(), trace(), day(), flag(), pseudo(), sale_bits() (+1 more)

### Community 129 - "migrate.py"
Cohesion: 0.24
Nodes (7): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), tenant_engine()

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 134 - "diagnostics.py"
Cohesion: 0.15
Nodes (23): Check, check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio(), probe() (+15 more)

### Community 135 - "learn.py"
Cohesion: 0.20
Nodes (9): backfill_all(), backfill_session(), _canon(), count_choices(), remember_in(), _rows(), _run_backfill_logged(), schedule_backfill() (+1 more)

### Community 136 - "Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel"
Cohesion: 0.40
Nodes (4): Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 137 - "restock.py"
Cohesion: 0.14
Nodes (14): stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements(), list_dumps() (+6 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "api_docs_ai_ask"
Cohesion: 0.20
Nodes (6): company_for(), resolve_config(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test()

### Community 141 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "typing"
Cohesion: 0.06
Nodes (20): _build_db_map(), PureBase, ResetAudit, _cashier_1c_id(), _cashier_name(), _ext(), Base, CustomerBalance (+12 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.20
Nodes (9): after_delete_cleanup(), Admin panel, Env, Eski bazadan ko'chirish, Kompaniyalar va Filiallar sahifalari — 2026-10-06, Kompaniyani o'chirish — 2026-10-06, Multi-tenant: har kompaniyaga alohida baza, So'rov qaysi bazaga boradi (+1 more)

### Community 147 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 150 - "ho"
Cohesion: 0.08
Nodes (12): Evidence, Guidance, Merge Danger, Sections, Summary, _generate(), _getTimestampsForTable(), ho() (+4 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "tenant_middleware.py"
Cohesion: 0.19
Nodes (7): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, is_jwt_token(), reset_current_tenant(), set_current_tenant()

### Community 156 - "device/schemas.py"
Cohesion: 0.36
Nodes (4): DeviceBase, DeviceCreate, DeviceResponse, DeviceUpdate

### Community 157 - "fill_for"
Cohesion: 0.32
Nodes (4): fill_for(), fill_in_session(), sweep_all(), Avtomatik to'ldirish (`apps/mxik/autofill.py`)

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

### Community 162 - "sync/routes.py"
Cohesion: 0.05
Nodes (40): _assigned_or(), assigned_warehouse_ids(), _own_branch_or_fallback(), scope_warehouses(), sees_every_warehouse(), user_branch_id(), visible_price_cond(), visible_product_ids() (+32 more)

### Community 163 - "Umumiy qoidalar"
Cohesion: 0.25
Nodes (8): Buyurtma holatlari (`status`), Hisob rollari (`account.role`), Hisob turlari (`account.kind`), Korporativ xodim rollari (`link.role`), OTP qoidalari, Telefon formati, Umumiy qoidalar, Xatolar

### Community 169 - "Op"
Cohesion: 0.11
Nodes (7): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 170 - "sales_product_analytics_json"
Cohesion: 0.40
Nodes (4): sales_product_analytics_json(), all_items(), bucket(), scoped_items()

### Community 171 - "sales_analytics_json"
Cohesion: 0.33
Nodes (3): sales_analytics_json(), bucket(), scoped()

### Community 172 - "json"
Cohesion: 0.13
Nodes (15): publish(), payload_hash(), ack(), all_entries(), count(), entry_key(), _existing_keys(), _key() (+7 more)

### Community 173 - "o"
Cohesion: 0.09
Nodes (8): bo, determineDataLimits(), H(), j(), o(), pt(), So, xo()

### Community 194 - "apply_stock_transfer"
Cohesion: 0.33
Nodes (4): apply_stock_transfer(), warehouse_of(), _parse_document_date(), TransferResult

### Community 195 - "os"
Cohesion: 0.09
Nodes (20): _read_env(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest() (+12 more)

### Community 196 - "api_docs.py"
Cohesion: 0.11
Nodes (18): build_catalog(), _build_op(), Catalog, Category, _description_html(), _fallback_purpose(), _first_paragraph(), Guide (+10 more)

### Community 198 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 199 - "text"
Cohesion: 0.09
Nodes (17): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+9 more)

### Community 200 - "current_tenant_id"
Cohesion: 0.14
Nodes (11): accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff(), invalidate_user_caches(), invalidate_branch_sessions(), invalidate_user_session() (+3 more)

### Community 201 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 202 - "5. Manzillar"
Cohesion: 0.33
Nodes (6): 2.4 PRODUCT — tovar, 5.1. Manzillar ro'yxati, 5.2. Manzil qo'shish, 5.3. Manzilni o'chirish, 5. Manzillar, label()

### Community 203 - "Qoldiq analizi (admin panel)"
Cohesion: 0.33
Nodes (5): Farqni izlash («Izlash»), Fayl, Natija sahifasi, Qoldiq analizi (admin panel), Solishtirish

### Community 204 - "Sale"
Cohesion: 0.08
Nodes (26): _ext_via_sale(), _sale_field(), CartRemoval, _between(), _cart_query(), _count(), counts(), csv_table() (+18 more)

### Community 206 - "bind_default_engine"
Cohesion: 0.22
Nodes (4): bind_default_engine(), _TenantSessionMaker, tenant_engine_sync(), tenant_session_maker_sync()

### Community 207 - "Savatdan o'chirilganlar"
Cohesion: 0.40
Nodes (4): API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar

### Community 208 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 224 - "env.py"
Cohesion: 0.22
Nodes (4): do_run_migrations(), run_async_migrations(), run_migrations_offline(), run_migrations_online()

### Community 238 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (41): clean_overrides(), role_access(), _admin_display_name(), _analysis_row_view(), analysis_template(), analysis_upload(), _back_to_products(), _company_choices() (+33 more)

### Community 239 - "LoginTaken"
Cohesion: 0.14
Nodes (12): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+4 more)

### Community 246 - "_resolve_branch"
Cohesion: 0.07
Nodes (22): branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting(), BranchSettingIn (+14 more)

### Community 249 - "2. Profil va balans"
Cohesion: 0.40
Nodes (5): 2.1. Mening profilim, 2.2. Profilni tahrirlash, 2.3. Balanslar (qarz), 2.4. QR kod (kassa skanerlashi uchun), 2. Profil va balans

### Community 257 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 259 - "mobile_service.py"
Cohesion: 0.09
Nodes (20): account_tokens(), add_employee(), ensure_account_and_link(), normalize_phone(), request_code(), _send_sms(), _post(), verify_code() (+12 more)

### Community 260 - "warehouse/routes.py"
Cohesion: 0.04
Nodes (50): explain(), visible_warehouse_ids(), PackageCodeItem, PaymentResponse, RestoredStock, ReturnItemCreate, ReturnItemResponse, ReturnPaymentCreate (+42 more)

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1959 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **98 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `q()` connect `chart.umd.min.js` to `name`, `Savatdan o'chirilganlar`?**
  _High betweenness centrality (0.170) - this node is a cross-community bridge._
- **Are the 242 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 242 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `AsyncSession` be split into smaller, more focused modules?**
  _Cohesion score 0.12162162162162163 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `sync/routes.py`, `retail_admin/routes.py`, `Savatdan o'chirilganlar`, `2. Jadvallar ro'yxati`, `list_cart_removals`, `User`?**
  _High betweenness centrality (0.167) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.04964539007092199 - nodes in this community are weakly interconnected._
- **Why does `API` connect `Savatdan o'chirilganlar` to `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.165) - this node is a cross-community bridge._