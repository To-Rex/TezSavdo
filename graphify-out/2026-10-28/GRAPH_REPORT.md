# Graph Report - MXSellBackend  (2026-10-28)

## Corpus Check
- 434 files · ~460,841 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 6041 nodes · 17989 edges · 312 communities (183 shown, 129 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 1283 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `19362a7c`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- User
- chart.umd.min.js
- station/service.py
- is_superadmin
- get
- app_store/routes.py
- i
- product_export.py
- branch_setting/routes.py
- sale/services.py
- mobile_routes.py
- receive_marking_codes
- .getParsed
- LoginTaken
- retail_admin/routes.py
- correct_from_1c
- app.py
- tn
- MXSell Retail ↔ 1C integratsiya API
- notification/routes.py
- sync/services.py
- analytics/routes.py
- UserRepository
- stock_analysis/routes.py
- product/schemas.py
- station/schemas.py
- minio_storage.py
- retail_admin/di.py
- ai_assistant.py
- suggest
- system_monitor/routes.py
- sale_export.py
- product/routes.py
- upsert_promotions
- app_version/routes.py
- bridge/routes.py
- Issue tracker: GitHub
- User
- no_barcode.py
- label_request/routes.py
- MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari
- mobile_service.py
- analytics/service.py
- last_id
- branch/routes.py
- Triage
- routers/auth.py
- station/routes.py
- web_routes.py
- VersionRepository
- a
- cart_removal/routes.py
- branch/reset.py
- teach/SKILL.md
- migrate.py
- n
- scoping.py
- Process
- success_response
- trace
- low_stock/routes.py
- .external_id
- text
- MxikChoice
- inRange
- MxikCode
- warehouse/routes.py
- accrue_after_sale
- API Endpoint'lar
- Codebase Design
- is_superadmin
- error_response
- errors.py
- product_history.py
- During the session
- UpsertResult
- sqlalchemy_ext_asyncio
- HTML Report Format
- tenancy.py
- user/routes.py
- asyncio
- sn
- template.sh
- ro
- api_docs_ai_ask
- xt
- receipt_template/routes.py
- PostgresMigrationTests
- Ma'lumotlar ombori xaritasi
- Ask Matt
- ReturnDebtTests
- bo
- company_ok
- ActivityService
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- _norm_code
- mxik/schemas.py
- Ba
- list_tenants
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- api_docs_1c.py
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- Qoldiq analizi (admin panel)
- authentication.py
- C2Manager
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- autofill.py
- json
- _get_branch
- example_value
- cart_removal_export.py
- company/routes.py
- main
- zt
- create_customer_via_1c
- build_order_items
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- _apply_branch_fiscal
- settings.py
- Multi-tenant: har kompaniyaga alohida baza
- cached_tenants
- <Questionnaire title>
- writing-shape/SKILL.md
- restock.py
- os
- exp.py
- hs
- Process
- customer/routes.py
- middleware/auth.py
- api_docs.py
- ho
- writing-beats/SKILL.md
- tenant_middleware.py
- loop-me/SKILL.md
- Reference
- AppRepository
- device/routes.py
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- desktop_update/routes.py
- analytics/schemas.py
- Sections
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- cache_delete
- Filial chek shabloni — «Hammaga yuklash»
- run_async_migrations
- PaymentsPullTests
- mx-soft-distr
- warehouse_quick_json
- ControlBase
- sqlalchemy
- import_template
- Op
- canon
- Asosiy kassir — qaytarish va chekni bekor qilish
- migrate_database
- _emit
- suggest.py
- answer_html
- compute
- user/di.py
- sync/routes.py
- apply_stock_change
- 3.1 SALE — sotuv (to'liq test tanasi)
- shift_reports.py
- _scope_sales
- CustomerHistoryTests
- category.py
- warehouse/schemas.py
- models/app.py
- accept_order_endpoint
- 2.6 STOCK — qoldiq
- apply_stock_transfer
- User
- explain
- typing
- AsyncSession
- 3. Kompaniyalar va korporativ
- Umumiy qoidalar
- Jonli ulanish (realtime)
- ASLBelgisiService
- csv_table
- _candidates
- _idf_weights
- StockTransferRequest
- 5. Manzillar
- preview_restock
- upsert_shelf_life
- k6f2c0d5e7a8_stock_history_any_increase.py
- sms_providers.py

## God Nodes (most connected - your core abstractions)
1. `User` - 277 edges
2. `_redirect()` - 129 edges
3. `tn` - 127 edges
4. `UserType` - 89 edges
5. `is_superadmin()` - 82 edges
6. `can_write()` - 77 edges
7. `text()` - 72 edges
8. `Sale` - 68 edges
9. `Product` - 67 edges
10. `is_superadmin()` - 66 edges

## Surprising Connections (you probably didn't know these)
- `Bandlik (kim kassada) va smena (ochish/yopish)` --references--> `StationStatusResponse`  [INFERRED]
  docs/STATIONS.md → apps/station/schemas.py
- `Omborchi va aksiyalar — 2026-10-28` --references--> `ro()`  [INFERRED]
  docs/RETAIL_ADMIN_ROLES.md → static/vendor/chart.umd.min.js
- `So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`` --references--> `since()`  [INFERRED]
  docs/REALTIME.md → apps/realtime/bus.py
- `1.2. Kodni tasdiqlash (kirish)` --references--> `companies()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/customer/mobile_routes.py
- `3.1. Mening kompaniyalarim` --references--> `companies()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/customer/mobile_routes.py

## Import Cycles
- None detected.

## Communities (312 total, 129 thin omitted)

### Community 1 - "User"
Cohesion: 0.05
Nodes (98): _basic_auth_header(), create_client_in_1c(), create_customer(), delete_client_in_1c(), delete_customer(), onec_configured(), _onec_credentials(), can_write() (+90 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (53): Hodisalar, Oqim (Redis), Ae(), at(), beforeLayout(), Bn(), _calculateBarIndexPixels(), _calculateBarValuePixels() (+45 more)

### Community 3 - "station/service.py"
Cohesion: 0.14
Nodes (17): PosStation, release_station(), _box_key(), broadcast_status(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), is_occupied() (+9 more)

### Community 4 - "is_superadmin"
Cohesion: 0.05
Nodes (46): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+38 more)

### Community 5 - "get"
Cohesion: 0.06
Nodes (69): guides_info(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page(), api_docs_category(), api_docs_guide() (+61 more)

### Community 6 - "app_store/routes.py"
Cohesion: 0.12
Nodes (8): CategoryRepository, admin_dashboard(), get_categories(), get_stats(), health_check(), CategoryService, DashboardService, StatsService

### Community 7 - "i"
Cohesion: 0.11
Nodes (19): bs(), ct(), et(), Fs(), ge(), is(), j(), ko() (+11 more)

### Community 8 - "product_export.py"
Cohesion: 0.14
Nodes (14): bad_mxik_reason(), is_bad_mxik(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct (+6 more)

### Community 9 - "branch_setting/routes.py"
Cohesion: 0.13
Nodes (13): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), normalize_low_stock(), _normalize_settings_access(), _out() (+5 more)

### Community 11 - "sale/services.py"
Cohesion: 0.04
Nodes (51): _ext_via_sale(), _sale_field(), CustomerBalance, CustomerTransaction, apply_customer_balance(), record_customer_transaction(), tx_balance_delta(), Cashbox (+43 more)

### Community 12 - "mobile_routes.py"
Cohesion: 0.07
Nodes (48): add_address(), add_employee(), add_supplier(), AddressCreate, admin_account_update(), admin_accounts(), admin_assign_delivery(), admin_deliveries() (+40 more)

### Community 13 - "receive_marking_codes"
Cohesion: 0.15
Nodes (8): get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), MarkingCodeReceive, MarkingCodeResponse, MarkingCodeUpdate

### Community 14 - ".getParsed"
Cohesion: 0.09
Nodes (17): beforeDatasetDraw(), beforeDatasetsDraw(), beforeDraw(), es(), generateLabels(), getMaxOverflow(), Ie(), Ni() (+9 more)

### Community 15 - "LoginTaken"
Cohesion: 0.15
Nodes (11): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+3 more)

### Community 16 - "retail_admin/routes.py"
Cohesion: 0.03
Nodes (48): AIQueryRequest, business_context(), normalize(), SecurityKey, _accounts_by_customer(), ai_ask(), analysis_template(), _billing_snapshot() (+40 more)

### Community 17 - "correct_from_1c"
Cohesion: 0.22
Nodes (6): correct_from_1c(), delete_from_1c(), _log_message(), _problems(), sync_from_1c(), apply_from_1c()

### Community 18 - "app.py"
Cohesion: 0.05
Nodes (35): DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden(), _retail_admin_login_redirect() (+27 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (17): addBox(), configure(), d(), Di(), f(), Gs(), ke(), onClick() (+9 more)

### Community 20 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.14
Nodes (12): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.1a A yo'nalish: API kalit bilan (tavsiya etiladi), 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 4. Muhit sozlamalari (.env), 5. Monitoring va qayta yuborish, 6. Ishga tushirish tartibi, 7. 1C jamoasi uchun tekshiruv ro'yxati (+4 more)

### Community 21 - "notification/routes.py"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 22 - "sync/services.py"
Cohesion: 0.08
Nodes (22): apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), _arr(), _as_bool(), attach_barcodes(), _blank_to_none(), _clean_barcodes() (+14 more)

### Community 23 - "analytics/routes.py"
Cohesion: 0.25
Nodes (10): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+2 more)

### Community 24 - "UserRepository"
Cohesion: 0.11
Nodes (10): UserRepository, admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), get_me(), clear_data() (+2 more)

### Community 25 - "stock_analysis/routes.py"
Cohesion: 0.05
Nodes (36): StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses() (+28 more)

### Community 26 - "product/schemas.py"
Cohesion: 0.12
Nodes (16): BarcodeCreate, BrandBase, BrandCreate, BrandResponse, BrandUpdate, CategoryBase, CategoryCreate, CategoryResponse (+8 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (26): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+18 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.09
Nodes (20): export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir(), _env_num() (+12 more)

### Community 29 - "retail_admin/di.py"
Cohesion: 0.08
Nodes (18): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_edit_mxik(), can_view(), clean_overrides() (+10 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.10
Nodes (26): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), describe_table() (+18 more)

### Community 31 - "suggest"
Cohesion: 0.23
Nodes (8): _by_barcode(), _cache_get(), _cache_put(), _learned(), suggest(), Suggestion, tokens(), _unit()

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 34 - "product/routes.py"
Cohesion: 0.06
Nodes (42): price_row_visible(), scope_company(), scope_prices(), scope_products(), user_branch_id(), visible_price_cond(), visible_product_ids(), add_barcode() (+34 more)

### Community 35 - "upsert_promotions"
Cohesion: 0.07
Nodes (19): DiscountType, PromotionKind, dec(), money(), normalize_days(), normalize_kind(), normalize_scope(), normalize_time() (+11 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "bridge/routes.py"
Cohesion: 0.10
Nodes (18): ApiKey, generate_key(), hash_key(), api_key_login(), authenticate(), create_key(), decrypt_key(), encrypt_key() (+10 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "User"
Cohesion: 0.12
Nodes (17): Location, authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations() (+9 more)

### Community 40 - "no_barcode.py"
Cohesion: 0.13
Nodes (14): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+6 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari"
Cohesion: 0.09
Nodes (21): 10. Ilova uchun ish oqimi (xulosa), 11.1. QR orqali mijozni kompaniyaga biriktirish, 11. Kassa uchun: QR bilan mijoz biriktirish (kassir tokeni), 1.1. Kod so'rash, 1.2. Kodni tasdiqlash (kirish), 1.3. Tokenni yangilash, 1. Kirish (Auth), 7.1. Yetkazib berishlar ro'yxati (+13 more)

### Community 43 - "mobile_service.py"
Cohesion: 0.09
Nodes (24): CustomerAccount, CustomerCompanyLink, refresh(), RefreshRequest, verify(), account_by_refresh(), account_tokens(), _active_account() (+16 more)

### Community 44 - "analytics/service.py"
Cohesion: 0.23
Nodes (20): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+12 more)

### Community 45 - "last_id"
Cohesion: 0.12
Nodes (13): last_id(), realtime_events(), 4.1. Kompaniya katalogi, 4.2. Sevimlilar ro'yxati, 4.3. Sevimlini qo'shish / o'chirish, 4. Katalog va sevimlilar, 6.1. Buyurtma yaratish, 6.2. Buyurtmalar ro'yxati (+5 more)

### Community 46 - "branch/routes.py"
Cohesion: 0.14
Nodes (12): bind_company(), _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch(), BranchBase (+4 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (28): Bad agent brief, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement), Good agent brief (PR) (+20 more)

### Community 48 - "routers/auth.py"
Cohesion: 0.10
Nodes (13): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+5 more)

### Community 49 - "station/routes.py"
Cohesion: 0.07
Nodes (33): company_branch_ids(), scope_by_branch(), _branch_names(), can_shift(), _check_branch(), _claim(), close_station(), create_station() (+25 more)

### Community 50 - "web_routes.py"
Cohesion: 0.11
Nodes (39): _account(), _active_link(), addresses_add(), addresses_page(), addresses_remove(), balance_page(), _balances(), _branch_names_for_orders() (+31 more)

### Community 52 - "a"
Cohesion: 0.07
Nodes (26): a(), aa(), afterDatasetsUpdate(), afterUpdate(), determineDataLimits(), draw(), Ee(), fo() (+18 more)

### Community 53 - "cart_removal/routes.py"
Cohesion: 0.13
Nodes (10): cashier_name(), describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult (+2 more)

### Community 54 - "branch/reset.py"
Cohesion: 0.09
Nodes (15): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+7 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "migrate.py"
Cohesion: 0.09
Nodes (15): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), ensure_runtime_columns(), ensure_runtime_tables() (+7 more)

### Community 57 - "n"
Cohesion: 0.06
Nodes (21): Be(), beforeUpdate(), dn(), e(), ei(), fe(), gi(), gn() (+13 more)

### Community 58 - "scoping.py"
Cohesion: 0.07
Nodes (29): _assigned_or(), assigned_warehouse_ids(), check_company_field(), company_product_ids(), _own_branch_or_fallback(), scope_by_product(), scope_by_warehouse(), scope_promotion_refs() (+21 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 61 - "success_response"
Cohesion: 0.09
Nodes (20): admin_delete_app(), admin_get_app(), admin_get_apps(), admin_toggle_publish(), _check_app_access(), download_version(), get_app(), get_apps() (+12 more)

### Community 62 - "trace"
Cohesion: 0.18
Nodes (10): _dec(), _mentions(), _name(), _q(), trace(), day(), flag(), pseudo() (+2 more)

### Community 63 - "low_stock/routes.py"
Cohesion: 0.13
Nodes (19): export_filename(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock(), get_thresholds(), list_low_stock() (+11 more)

### Community 64 - ".external_id"
Cohesion: 0.15
Nodes (23): _on_execute(), name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}` (+15 more)

### Community 65 - "text"
Cohesion: 0.10
Nodes (8): text(), ensure_scale_indexes(), drop_invalid_indexes(), _apply(), _ensure_tenant_id_sequence(), rebuild_user_index(), rebuild_user_index_logged(), TenantIdTests

### Community 66 - "MxikChoice"
Cohesion: 0.29
Nodes (4): _canon(), remember_in(), _rows(), MxikChoice

### Community 67 - "inRange"
Cohesion: 0.07
Nodes (34): API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor (+26 more)

### Community 68 - "MxikCode"
Cohesion: 0.21
Nodes (7): MxikCode, count_codes(), _count_codes_db(), get_code(), search_codes(), search_filter(), _word_condition()

### Community 69 - "warehouse/routes.py"
Cohesion: 0.17
Nodes (15): adjust_stock(), adjust_stock_batch(), create_warehouse(), delete_warehouse(), get_warehouse(), list_stock_movements(), list_warehouses(), make_main() (+7 more)

### Community 70 - "accrue_after_sale"
Cohesion: 0.22
Nodes (6): accrue_after_sale(), accrue_for_sale(), active_rules(), money(), qualifies(), rule_bonus()

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "is_superadmin"
Cohesion: 0.08
Nodes (28): is_superadmin(), scope_returns(), scope_sales(), scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal() (+20 more)

### Community 74 - "error_response"
Cohesion: 0.17
Nodes (13): admin_create_app(), admin_update_app(), admin_create_version(), admin_delete_version(), admin_update_version(), _check_app_access(), _update_profile_impl(), upload_apk() (+5 more)

### Community 75 - "errors.py"
Cohesion: 0.14
Nodes (11): _envelope(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _pg_error(), _request_id(), _response() (+3 more)

### Community 76 - "product_history.py"
Cohesion: 0.11
Nodes (21): CartRemoval, ScaleSlot, _between(), _cart_query(), _count(), counts(), _dec(), _fmt_money() (+13 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "UpsertResult"
Cohesion: 0.07
Nodes (26): _apply_inventory_audits(), _apply_write_offs(), correct_inventory_audits(), _correct_outgoing(), correct_stocks(), correct_supplier_returns(), correct_write_offs(), _delete_outgoing() (+18 more)

### Community 79 - "sqlalchemy_ext_asyncio"
Cohesion: 0.08
Nodes (11): CashbackRule, CustomerBonusTransaction, Customer, list_expiring(), backfill_all(), backfill_session(), count_choices(), _run_backfill_logged() (+3 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "tenancy.py"
Cohesion: 0.05
Nodes (41): _default_engine_url(), alembic_head(), alembic_heads(), apply_indexes(), concurrent_index_statement(), ControlUser, create_database_if_missing(), create_tenant() (+33 more)

### Community 82 - "user/routes.py"
Cohesion: 0.06
Nodes (36): account_block_reason(), control_user_to_user(), create_supervisor_grant(), verify_refresh_token(), UserStatus, authenticate_any(), get_user_profile(), login() (+28 more)

### Community 83 - "asyncio"
Cohesion: 0.07
Nodes (26): Behavioral, not procedural, extract_sale_movements(), dump_tenant_database(), find_tool(), install_status(), _run(), tool_env(), tools_present() (+18 more)

### Community 84 - "sn"
Cohesion: 0.07
Nodes (11): addElements(), cn(), en, hn(), kn(), ln(), qn(), removeBox() (+3 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "ro"
Cohesion: 0.05
Nodes (25): ao(), b(), Bi(), buildTicks(), ca, Ci(), co(), da() (+17 more)

### Community 88 - "api_docs_ai_ask"
Cohesion: 0.14
Nodes (8): company_for(), resolve_config(), catalog_for(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test(), api_docs_postman()

### Community 89 - "xt"
Cohesion: 0.07
Nodes (15): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+7 more)

### Community 90 - "receipt_template/routes.py"
Cohesion: 0.15
Nodes (12): BranchReceiptTemplate, branch_template_history(), can_publish(), get_branch_template(), _newest(), _out(), publish_branch_template(), _resolve_branch() (+4 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.12
Nodes (17): 1. Umumiy manzara, 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash (+9 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 95 - "bo"
Cohesion: 0.22
Nodes (3): bo, H(), xo()

### Community 96 - "company_ok"
Cohesion: 0.12
Nodes (17): company_ok(), list_customer_history(), list_customer_sales(), _resolve_cashbox(), UserResponse, WorkingSession, create_working_session(), delete_working_session() (+9 more)

### Community 97 - "ActivityService"
Cohesion: 0.24
Nodes (3): get_activities(), ActivityService, JsonDB

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.14
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "_norm_code"
Cohesion: 0.11
Nodes (21): delete_promotions(), _get_by_external_id(), _money_or_none(), _norm_code(), _pick(), _resolve_branch_id(), _resolve_cashier_id(), _resolve_company_id() (+13 more)

### Community 101 - "mxik/schemas.py"
Cohesion: 0.10
Nodes (13): count_mxik(), fill_products(), import_mxik(), search_mxik(), suggest_mxik(), MxikCodeOut, MxikFillAmbiguous, MxikFillBad (+5 more)

### Community 102 - "Ba"
Cohesion: 0.15
Nodes (8): afterDraw(), afterEvent(), afterInit(), Ba, lo(), Va(), wi(), za()

### Community 103 - "list_tenants"
Cohesion: 0.13
Nodes (12): sweep_all(), _config(), process_pending_once(), one(), list_tenants(), Admin panel, API, Avtomatik to'ldirish (`apps/mxik/autofill.py`) (+4 more)

### Community 104 - "Steps"
Cohesion: 0.15
Nodes (12): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+4 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "api_docs_1c.py"
Cohesion: 0.16
Nodes (6): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms()

### Community 107 - "api_log/service.py"
Cohesion: 0.07
Nodes (23): LoggedAsyncClient, ApiLogMiddleware, _capturable(), body_limit(), classify_source(), clear(), clip_body(), count() (+15 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 112 - "Qoldiq analizi (admin panel)"
Cohesion: 0.25
Nodes (6): 1C dan API orqali (faylsiz), Farqni izlash («Izlash»), Fayl, Natija sahifasi, Qoldiq analizi (admin panel), Solishtirish

### Community 113 - "authentication.py"
Cohesion: 0.12
Nodes (19): authenticate(), _build_cache_data(), create_access_token(), create_jwt_tokens(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache() (+11 more)

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.09
Nodes (21): cashbox_external_id(), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar), 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar (+13 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "de"
Cohesion: 0.21
Nodes (4): ce(), de, dt(), he()

### Community 119 - "autofill.py"
Cohesion: 0.09
Nodes (19): _after_commit(), _collect(), _discard(), fill_for(), fill_in_session(), fill_later(), install(), _tenant_of() (+11 more)

### Community 120 - "json"
Cohesion: 0.15
Nodes (9): _id_key(), _memory_id(), _memory_put(), publish(), since(), stream_key(), subscribe_local(), unsubscribe_local() (+1 more)

### Community 122 - "_get_branch"
Cohesion: 0.12
Nodes (17): branch_cashboxes(), branch_customers(), branch_info(), branch_payments(), branch_prices(), branch_products(), branch_promotions(), branch_returns() (+9 more)

### Community 123 - "example_value"
Cohesion: 0.18
Nodes (17): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+9 more)

### Community 124 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 125 - "company/routes.py"
Cohesion: 0.13
Nodes (13): delete_company(), list_companies(), update_company(), update_security_key(), CompanyBase, CompanyCreate, CompanyResponse, CompanyUpdate (+5 more)

### Community 126 - "main"
Cohesion: 0.12
Nodes (20): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes, Ekotizim (uchta repo birga ishlaydi) (+12 more)

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 128 - "create_customer_via_1c"
Cohesion: 0.15
Nodes (9): attach_customer_by_qr(), AttachByQr, create_customer_transaction(), create_customer_via_1c(), get_customer(), list_customer_transactions(), list_customers(), _require_write() (+1 more)

### Community 129 - "build_order_items"
Cohesion: 0.31
Nodes (4): build_order_items(), catalog_products(), catalog_products_page(), effective_prices()

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 136 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.12
Nodes (17): balances(), companies(), 2.1. Mening profilim, 2.2. Profilni tahrirlash, 2.3. Balanslar (qarz), 2.3a. Qo'shimcha telefon (`phone_number1`), 2.4. QR kod (kassa skanerlashi uchun), 2.5. Kashbek (+9 more)

### Community 137 - "cached_tenants"
Cohesion: 0.20
Nodes (5): _api_keys_context(), dashboard(), _nav_tenants(), _tenant_label(), cached_tenants()

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "restock.py"
Cohesion: 0.14
Nodes (13): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), list_dumps() (+5 more)

### Community 141 - "os"
Cohesion: 0.11
Nodes (30): _read_env(), _download_url(), _public_endpoint(), _url_mode(), _url_ttl(), Check, check_api_log(), check_background() (+22 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "customer/routes.py"
Cohesion: 0.08
Nodes (18): _payment_responses(), _codes(), customer_history(), customer_summary(), CustomerHistoryEntry, CustomerSummary, HistoryItem, HistoryPayment (+10 more)

### Community 147 - "middleware/auth.py"
Cohesion: 0.19
Nodes (10): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), _hash_password(), _verify_password(), create_access_token(), create_refresh_token(), decode_token() (+2 more)

### Community 148 - "api_docs.py"
Cohesion: 0.11
Nodes (15): build_catalog(), _build_op(), Catalog, Category, _description_html(), _fallback_purpose(), _first_paragraph(), Guide (+7 more)

### Community 150 - "ho"
Cohesion: 0.09
Nodes (9): buildLookupTable(), _generate(), _getTimestampsForTable(), ho(), initOffsets(), lt(), ma(), nt() (+1 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 152 - "tenant_middleware.py"
Cohesion: 0.16
Nodes (9): CORSAnyOriginMiddleware, _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, decode_token(), is_jwt_token(), reset_current_tenant() (+1 more)

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 156 - "AppRepository"
Cohesion: 0.22
Nodes (6): AppRepository, admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), slugify()

### Community 157 - "device/routes.py"
Cohesion: 0.18
Nodes (11): company_user_ids(), Device, create_device(), delete_device(), get_device(), list_devices(), update_device(), DeviceBase (+3 more)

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

### Community 162 - "desktop_update/routes.py"
Cohesion: 0.10
Nodes (14): DesktopAppVersion, app_kind(), download_desktop_app(), file_name_for(), get_desktop_app_version(), _latest(), list_desktop_app_versions(), object_key_for() (+6 more)

### Community 163 - "analytics/schemas.py"
Cohesion: 0.20
Nodes (14): Bucket, Delta, Money, OverviewResponse, Period, ProductRow, ProductsResponse, Recommendation (+6 more)

### Community 164 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 169 - "cache_delete"
Cohesion: 0.18
Nodes (12): remember(), _back_to_products(), _dec(), _log_product_action(), mxik_suggest_json(), product_create(), product_delete(), product_set_mxik() (+4 more)

### Community 170 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 171 - "run_async_migrations"
Cohesion: 0.33
Nodes (3): do_run_migrations(), run_async_migrations(), run_migrations_online()

### Community 196 - "ControlBase"
Cohesion: 0.17
Nodes (9): CustomerAddress, CustomerFavorite, CustomerOrder, CustomerOrderItem, CustomerOtp, CustomerSupplier, create_order(), OrderCreate (+1 more)

### Community 197 - "sqlalchemy"
Cohesion: 0.02
Nodes (56): upgrade(), downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade() (+48 more)

### Community 198 - "import_template"
Cohesion: 0.16
Nodes (10): schedule_sweep(), _run(), _track(), _cell(), _code(), import_template(), ImportResult, invalidate_count() (+2 more)

### Community 199 - "Op"
Cohesion: 0.11
Nodes (7): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 201 - "canon"
Cohesion: 0.26
Nodes (5): canon(), normalize(), to_cyrillic(), to_latin(), variants()

### Community 206 - "migrate_database"
Cohesion: 0.10
Nodes (11): Config, _alembic_config(), _alembic_config_for(), _create_all_and_stamp(), ensure_control_schema(), migrate_database(), migration_lock(), _schema_is_empty() (+3 more)

### Community 207 - "_emit"
Cohesion: 0.43
Nodes (5): _collect(), _discard(), _emit(), install(), _tenant_of()

### Community 208 - "suggest.py"
Cohesion: 0.19
Nodes (7): is_real_gtin(), invalidate_cache(), numbers(), rank_by_name(), _ratio(), _tok_match(), _tok_score()

### Community 211 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 213 - "compute"
Cohesion: 0.19
Nodes (9): build_workbook(), _when(), branch_warehouses(), compute(), _f(), load_thresholds(), LowStockResult, scope_warehouse_ids() (+1 more)

### Community 217 - "user/di.py"
Cohesion: 0.05
Nodes (33): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse, _authenticate() (+25 more)

### Community 219 - "sync/routes.py"
Cohesion: 0.03
Nodes (66): ApiKeyLogin, accept_order(), ProductResponse, PromotionScope, PromotionResponse, FiscalStatus, PaymentStatus, PaymentType (+58 more)

### Community 221 - "apply_stock_change"
Cohesion: 0.16
Nodes (6): _adjust_one(), _resolve_adjust_refs(), StockAdjust, StockAdjustResponse, StockResponse, apply_stock_change()

### Community 222 - "3.1 SALE — sotuv (to'liq test tanasi)"
Cohesion: 0.15
Nodes (11): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), Katalog, Mijozlar, Qoldiq (+3 more)

### Community 225 - "shift_reports.py"
Cohesion: 0.16
Nodes (13): ShiftReport, compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut() (+5 more)

### Community 233 - "_scope_sales"
Cohesion: 0.08
Nodes (18): _cashboxes_in_scope(), _company_branch_ids_subq(), _company_user_ids_subq(), _person_name(), scope(), sale_detail(), _sale_place_data(), sale_quick_json() (+10 more)

### Community 241 - "warehouse/schemas.py"
Cohesion: 0.20
Nodes (7): StockAdjustBatch, StockTransferItem, StockTransferStock, WarehouseBase, WarehouseCreate, WarehouseResponse, WarehouseUpdate

### Community 244 - "models/app.py"
Cohesion: 0.27
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 246 - "accept_order_endpoint"
Cohesion: 0.29
Nodes (5): accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff()

### Community 247 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 250 - "apply_stock_transfer"
Cohesion: 0.20
Nodes (6): apply_stock_transfer(), warehouse_of(), _dec_or_none(), _parse_number(), TransferResult, upsert_stock_transfers()

### Community 253 - "User"
Cohesion: 0.07
Nodes (28): _attach_returned(), cancel_sale_endpoint(), cashbox_report(), _check_cashbox_branch(), create_cashbox(), create_return(), create_sale(), delete_cashbox() (+20 more)

### Community 258 - "explain"
Cohesion: 0.28
Nodes (5): explain(), explain_sync_error(), _looks_uzbek(), _sync_reason(), translate_fragment()

### Community 259 - "typing"
Cohesion: 0.05
Nodes (27): ai_query(), _build_db_map(), _clean_sql(), validate_sql(), ResetAudit, _cashier_1c_id(), _cashier_name(), _ext() (+19 more)

### Community 263 - "AsyncSession"
Cohesion: 0.22
Nodes (6): create_company(), create_security_key(), delete_security_key(), get_company(), get_security_key(), list_security_keys()

### Community 267 - "3. Kompaniyalar va korporativ"
Cohesion: 0.22
Nodes (9): 3.1. Mening kompaniyalarim, 3.1a. Kompaniya filiallari (do'konlar), 3.2. Xodimlar ro'yxati, 3.3. Xodim qo'shish, 3.4. Xodimni o'chirish, 3.5. O'z yetkazib beruvchilarim, 3.6. Yetkazib beruvchi qo'shish, 3.7. Yetkazib beruvchini o'chirish (+1 more)

### Community 268 - "Umumiy qoidalar"
Cohesion: 0.25
Nodes (8): Buyurtma holatlari (`status`), Hisob rollari (`account.role`), Hisob turlari (`account.kind`), Korporativ xodim rollari (`link.role`), OTP qoidalari, Telefon formati, Umumiy qoidalar, Xatolar

### Community 269 - "Jonli ulanish (realtime)"
Cohesion: 0.29
Nodes (6): GoDex Manager, Jonli ulanish (realtime), Kassa dasturi, `negative_sale` — 2026-10-06, So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`, WebSocket — `GET /api/v1/realtime/ws?token=<token>`

### Community 274 - "_candidates"
Cohesion: 0.33
Nodes (3): _candidates(), _fts_query(), _words()

### Community 278 - "5. Manzillar"
Cohesion: 0.40
Nodes (5): 5.1. Manzillar ro'yxati, 5.2. Manzil qo'shish, 5.3. Manzilni o'chirish, 5. Manzillar, label()

### Community 285 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 313 - "sms_providers.py"
Cohesion: 0.19
Nodes (5): get_provider(), LogProvider, provider_configured(), SmsProvider, XabarchiProvider

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2109 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **129 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `User` connect `User` to `typing`, `is_superadmin`, `station/service.py`, `branch_setting/routes.py`, `sale/services.py`, `receive_marking_codes`, `retail_admin/routes.py`, `customer/routes.py`, `notification/routes.py`, `sync/services.py`, `analytics/routes.py`, `stock_analysis/routes.py`, `device/routes.py`, `retail_admin/di.py`, `product/routes.py`, `desktop_update/routes.py`, `app_version/routes.py`, `bridge/routes.py`, `label_request/routes.py`, `last_id`, `branch/routes.py`, `station/routes.py`, `cart_removal/routes.py`, `scoping.py`, `trace`, `low_stock/routes.py`, `warehouse/routes.py`, `is_superadmin`, `product_history.py`, `user/routes.py`, `asyncio`, `user/di.py`, `receipt_template/routes.py`, `sync/routes.py`, `company_ok`, `shift_reports.py`, `mxik/schemas.py`, `authentication.py`, `C2Manager`, `company/routes.py`?**
  _High betweenness centrality (0.099) - this node is a cross-community bridge._
- **Are the 218 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 218 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `apps/routes.py` be split into smaller, more focused modules?**
  _Cohesion score 0.058823529411764705 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `inRange` to `.external_id`, `chart.umd.min.js`?**
  _High betweenness centrality (0.075) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.05159301130524152 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `cart_removal/routes.py` to `inRange`, `User`, `retail_admin/routes.py`, `MXSell'dan ma'lumot olish — sodda qo'llanma`, `3.1 SALE — sotuv (to'liq test tanasi)`?**
  _High betweenness centrality (0.072) - this node is a cross-community bridge._