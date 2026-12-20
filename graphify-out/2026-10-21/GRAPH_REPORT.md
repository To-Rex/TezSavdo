# Graph Report - MXSellBackend  (2026-10-20)

## Corpus Check
- 394 files · ~402,897 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5321 nodes · 15972 edges · 221 communities (168 shown, 53 thin omitted)
- Extraction: 90% EXTRACTED · 10% INFERRED · 0% AMBIGUOUS · INFERRED: 1571 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `24bdcacf`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- sqlalchemy
- User
- chart.umd.min.js
- main
- station/routes.py
- Request
- sync/services.py
- app.py
- sync/routes.py
- Tenant
- sale/services.py
- os
- Base
- notification/routes.py
- o
- promotion/routes.py
- billing/worker.py
- use_grant
- errors.py
- tn
- company/schemas.py
- UserType
- location/routes.py
- product_history.py
- stock_analysis/routes.py
- re
- station/schemas.py
- minio_storage.py
- inRange
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- s
- sale/routes.py
- app_version/routes.py
- a
- Issue tracker: GitHub
- warehouse/routes.py
- api_docs.py
- create_label_request
- authentication.py
- sale/schemas.py
- app_store/routes.py
- AlembicVersion
- company/reset.py
- Triage
- analytics/service.py
- restock.py
- company/routes.py
- no_barcode.py
- station/service.py
- user_manager_routes.py
- pg_tools.py
- teach/SKILL.md
- bridge/routes.py
- n
- is_superadmin
- Process
- Warehouse
- shift_reports.py
- io
- user/routes.py
- name
- branch_data/routes.py
- retail_admin/di.py
- fill.py
- mxik/service.py
- success_response
- MXSell Retail ↔ 1C integratsiya API
- API Endpoint'lar
- Codebase Design
- LoginTaken
- User
- ro
- product_export.py
- During the session
- analytics/routes.py
- json
- HTML Report Format
- stock_analysis/service.py
- C2Manager
- UserRepository
- sn
- template.sh
- device/schemas.py
- tenancy.py
- routers/auth.py
- update
- mxik/schemas.py
- ActivityService
- Ma'lumotlar ombori xaritasi
- Ask Matt
- UploadService
- Product
- trace.py
- low_stock/routes.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- VersionRepository
- models/app.py
- Migrate to Shoehorn
- autofill.py
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- api_docs_1c.py
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- i
- database_backup/routes.py
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- error_response
- receipt_template/routes.py
- customer/routes.py
- Op
- _cid
- emitter.py
- translit.py
- zt
- cart_removal/routes.py
- Qoldiq analizi (admin panel)
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- asyncio
- learn.py
- scope
- Decimal
- <Questionnaire title>
- writing-shape/SKILL.md
- current_tenant_id
- _products_export_data
- exp.py
- retail_admin/routes.py
- Process
- create_customer_transaction
- marking/routes.py
- ho
- writing-beats/SKILL.md
- loop-me/SKILL.md
- Reference
- middleware/auth.py
- Sections
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- Jonli ulanish (realtime)
- StockAnalysisRow
- text
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- tenant_middleware.py
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- typing
- bus.py
- 2.6 STOCK — qoldiq
- mx-soft-distr
- env.py
- answer_html
- AppSettings
- Multi-tenant: har kompaniyaga alohida baza
- category.py
- 5. Bitta filialni tozalash
- get_current_user
- k6f2c0d5e7a8_stock_history_any_increase.py
- tenant_engine_sync
- user/jwt_handler.py
- 3. B yo'nalish — MXSell → 1C (operatsiyalar)
- Filial chek shabloni — «Hammaga yuklash»
- Asosiy kassir — qaytarish va chekni bekor qilish

## God Nodes (most connected - your core abstractions)
1. `User` - 388 edges
2. `tn` - 127 edges
3. `_redirect()` - 108 edges
4. `UserType` - 105 edges
5. `Sale` - 82 edges
6. `Product` - 82 edges
7. `Base` - 80 edges
8. `is_superadmin()` - 66 edges
9. `is_superadmin()` - 65 edges
10. `can_write()` - 62 edges

## Surprising Connections (you probably didn't know these)
- `Kassa dasturi` --references--> `publish()`  [INFERRED]
  docs/RECEIPT_TEMPLATE.md → apps/realtime/bus.py
- `So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`` --references--> `since()`  [INFERRED]
  docs/REALTIME.md → apps/realtime/bus.py
- `Tashkiliy tuzilma` --references--> `name()`  [INFERRED]
  docs/DATABASE_MAP.md → apps/retail_admin/routes.py
- `Manba — Excel shabloni (`docs/shablon.xlsx`)` --references--> `name()`  [INFERRED]
  docs/MXIK_IMPORT.md → apps/retail_admin/routes.py
- `Kompaniyalar va Filiallar sahifalari — 2026-10-06` --references--> `_company_db()`  [INFERRED]
  docs/MULTI_TENANT.md → apps/retail_admin/routes.py

## Import Cycles
- None detected.

## Communities (221 total, 53 thin omitted)

### Community 0 - "sqlalchemy"
Cohesion: 0.02
Nodes (54): SupervisorGrantUse, downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade() (+46 more)

### Community 1 - "User"
Cohesion: 0.06
Nodes (78): barcode_cache_key(), can_edit_mxik(), can_write(), _admin_display_name(), analysis_upload(), api_docs_ai_settings(), api_logs_clear(), app_create() (+70 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (62): at(), b(), beforeDatasetDraw(), beforeDatasetsDraw(), ca, cn(), dn(), ea() (+54 more)

### Community 3 - "main"
Cohesion: 0.15
Nodes (16): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes, dispose_all() (+8 more)

### Community 4 - "station/routes.py"
Cohesion: 0.07
Nodes (36): company_branch_ids(), scope_by_branch(), PosStation, _branch_names(), can_shift(), _check_branch(), _claim(), close_station() (+28 more)

### Community 5 - "Request"
Cohesion: 0.08
Nodes (54): catalog_for(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page(), api_docs_category(), api_docs_guide() (+46 more)

### Community 6 - "sync/services.py"
Cohesion: 0.05
Nodes (54): ProductBarcode, SaleItemCreate, _apply_branch_fiscal(), _apply_stock_documents(), _arr(), attach_barcodes(), _blank_to_none(), _clean_barcodes() (+46 more)

### Community 7 - "app.py"
Cohesion: 0.05
Nodes (33): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+25 more)

### Community 8 - "sync/routes.py"
Cohesion: 0.06
Nodes (35): explain(), explain_sync_error(), _looks_uzbek(), _sync_reason(), translate_fragment(), SyncLog, ack_no_barcode(), correct_from_1c() (+27 more)

### Community 9 - "Tenant"
Cohesion: 0.08
Nodes (22): Config, _alembic_config(), _alembic_config_for(), alembic_head(), apply_indexes(), concurrent_index_statement(), create_tenant(), _engine_for() (+14 more)

### Community 10 - "sale/services.py"
Cohesion: 0.07
Nodes (35): CustomerTransaction, SaleCreate, _branch_external_id(), _branch_fiscal_configured(), cancel_sale(), _cashbox_code_map(), _cashbox_external_id(), _cashier_ref() (+27 more)

### Community 11 - "os"
Cohesion: 0.09
Nodes (20): _read_env(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest() (+12 more)

### Community 12 - "Base"
Cohesion: 0.07
Nodes (13): Base, Customer, CustomerBalance, apply_customer_balance(), FiscalService, FiscalReceipt, LabelRequest, LabelRequestStatus (+5 more)

### Community 13 - "notification/routes.py"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 14 - "o"
Cohesion: 0.07
Nodes (24): Ae(), Bn(), _calculateBarIndexPixels(), _calculateBarValuePixels(), determineDataLimits(), g(), getLabelAndValue(), getLabelForValue() (+16 more)

### Community 15 - "promotion/routes.py"
Cohesion: 0.22
Nodes (12): company_product_ids(), scope_promotion_refs(), create_promotion(), delete_promotion(), get_promotion(), list_promotions(), _promotion_query(), _require_write() (+4 more)

### Community 16 - "billing/worker.py"
Cohesion: 0.09
Nodes (18): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+10 more)

### Community 17 - "use_grant"
Cohesion: 0.33
Nodes (3): approver_id(), approver_name(), use_grant()

### Community 18 - "errors.py"
Cohesion: 0.13
Nodes (11): _envelope(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _pg_error(), _request_id(), _response() (+3 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (17): addBox(), configure(), d(), Di(), es(), generateLabels(), ke(), onClick() (+9 more)

### Community 20 - "company/schemas.py"
Cohesion: 0.16
Nodes (12): BranchBase, BranchCreate, BranchFiscalFields, BranchResponse, CompanyBase, CompanyCreate, CompanyResponse, CompanyUpdate (+4 more)

### Community 21 - "UserType"
Cohesion: 0.04
Nodes (55): _assigned_or(), assigned_warehouse_ids(), company_user_ids(), is_superadmin(), _own_branch_or_fallback(), scope_returns(), scope_sales(), scope_warehouses() (+47 more)

### Community 22 - "location/routes.py"
Cohesion: 0.10
Nodes (15): Location, batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations(), update_location() (+7 more)

### Community 23 - "product_history.py"
Cohesion: 0.11
Nodes (20): CartRemoval, _between(), _cart_query(), _count(), counts(), csv_table(), _dec(), _fmt_money() (+12 more)

### Community 25 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (17): StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses() (+9 more)

### Community 26 - "re"
Cohesion: 0.09
Nodes (17): ai_query(), _build_db_map(), _clean_sql(), LoggedAsyncClient, validate_sql(), build_catalog(), _build_op(), Catalog (+9 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (26): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+18 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.08
Nodes (20): export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir(), _env_num() (+12 more)

### Community 29 - "inRange"
Cohesion: 0.09
Nodes (27): 2.15 Qoldiq analizi — `POST /api/v1/stock-analysis/`, Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), ai(), average(), beforeDraw(), dataset() (+19 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.08
Nodes (30): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), company_for() (+22 more)

### Community 31 - "suggest.py"
Cohesion: 0.11
Nodes (20): MxikCode, _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 34 - "s"
Cohesion: 0.08
Nodes (20): an(), bo, buildTicks(), fn(), H(), l(), ii(), label() (+12 more)

### Community 35 - "sale/routes.py"
Cohesion: 0.06
Nodes (37): _sale_field(), Cashbox, Sale, SaleReturn, _attach_returned(), cancel_sale_endpoint(), _check_cashbox_branch(), create_cashbox() (+29 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.12
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "a"
Cohesion: 0.08
Nodes (23): a(), aa(), afterDatasetsUpdate(), afterDraw(), afterEvent(), afterInit(), afterUpdate(), Ba (+15 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "warehouse/routes.py"
Cohesion: 0.08
Nodes (31): scope_by_warehouse(), visible_warehouse_ids(), _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse(), delete_warehouse(), get_warehouse() (+23 more)

### Community 40 - "api_docs.py"
Cohesion: 0.18
Nodes (19): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), Guide (+11 more)

### Community 41 - "create_label_request"
Cohesion: 0.12
Nodes (14): _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed(), reopen_label_request(), _require() (+6 more)

### Community 42 - "authentication.py"
Cohesion: 0.15
Nodes (14): authenticate(), _build_cache_data(), create_access_token(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache(), AccessToken (+6 more)

### Community 43 - "sale/schemas.py"
Cohesion: 0.06
Nodes (31): FiscalStatus, PaymentStatus, PaymentType, SaleStatus, CashboxBase, CashboxCreate, CashboxReorder, CashboxResponse (+23 more)

### Community 44 - "app_store/routes.py"
Cohesion: 0.12
Nodes (8): CategoryRepository, admin_dashboard(), get_categories(), get_stats(), health_check(), CategoryService, DashboardService, StatsService

### Community 45 - "AlembicVersion"
Cohesion: 0.15
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 46 - "company/reset.py"
Cohesion: 0.07
Nodes (19): ResetAudit, capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count() (+11 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (28): Bad agent brief, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement), Good agent brief (PR) (+20 more)

### Community 48 - "analytics/service.py"
Cohesion: 0.24
Nodes (19): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+11 more)

### Community 49 - "restock.py"
Cohesion: 0.13
Nodes (15): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+7 more)

### Community 50 - "company/routes.py"
Cohesion: 0.18
Nodes (14): Company, SecurityKey, create_company(), create_security_key(), delete_company(), delete_security_key(), get_company(), get_security_key() (+6 more)

### Community 51 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 52 - "station/service.py"
Cohesion: 0.18
Nodes (13): _q2(), _box_key(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), _merge_cashboxes(), _public_cashboxes(), shift_window() (+5 more)

### Community 53 - "user_manager_routes.py"
Cohesion: 0.09
Nodes (21): UserStatus, JwtTokenResponse, RefreshTokenRequest, SupervisorVerifyRequest, SupervisorVerifyResponse, TokenResponse, UserBase, UserCreate (+13 more)

### Community 54 - "pg_tools.py"
Cohesion: 0.24
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "bridge/routes.py"
Cohesion: 0.27
Nodes (8): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), cache_set()

### Community 57 - "n"
Cohesion: 0.06
Nodes (18): Be(), beforeUpdate(), e(), ei(), gi(), gn(), initialize(), je() (+10 more)

### Community 58 - "is_superadmin"
Cohesion: 0.05
Nodes (36): backup_available(), dump_tenant_database(), is_superadmin(), api_docs_token(), api_logs_page(), branch_create(), branch_reset_apply(), branch_reset_page() (+28 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "Warehouse"
Cohesion: 0.08
Nodes (26): branch_warehouses(), compute(), _f(), scope_warehouse_ids(), _apply_inventory_audits(), _apply_stock_snapshots(), apply_stock_transfer(), warehouse_of() (+18 more)

### Community 61 - "shift_reports.py"
Cohesion: 0.14
Nodes (15): ShiftReport, station_reports(), compute(), create(), _d(), day_window(), _extra_fields(), _json_ready() (+7 more)

### Community 62 - "io"
Cohesion: 0.20
Nodes (9): build_workbook(), _when(), LowStockResult, build_workbook(), export_filename(), ExportData, ExportRow, _num() (+1 more)

### Community 63 - "user/routes.py"
Cohesion: 0.11
Nodes (17): create_jwt_tokens(), control_user_to_user(), create_supervisor_grant(), authenticate_any(), get_user_profile(), login(), login_legacy(), _LoginResult (+9 more)

### Community 64 - "name"
Cohesion: 0.16
Nodes (18): name(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan), 2.14 NO_BARCODE — shtrixsiz tovarlar (GoDexManager etiketka navbati) (+10 more)

### Community 65 - "branch_data/routes.py"
Cohesion: 0.19
Nodes (16): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+8 more)

### Community 66 - "retail_admin/di.py"
Cohesion: 0.10
Nodes (12): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), role_value() (+4 more)

### Community 67 - "fill.py"
Cohesion: 0.11
Nodes (14): _wants_fill(), apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch (+6 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.12
Nodes (15): count_mxik(), search_mxik(), _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template() (+7 more)

### Community 69 - "success_response"
Cohesion: 0.11
Nodes (15): admin_delete_app(), admin_get_app(), admin_get_apps(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated() (+7 more)

### Community 70 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.17
Nodes (8): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 4. Muhit sozlamalari (.env), 5. Monitoring va qayta yuborish, 6. Ishga tushirish tartibi, 7. 1C jamoasi uchun tekshiruv ro'yxati, MXSell Retail ↔ 1C integratsiya API

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "LoginTaken"
Cohesion: 0.13
Nodes (12): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+4 more)

### Community 74 - "User"
Cohesion: 0.06
Nodes (52): bind_company(), check_company_field(), price_row_visible(), scope_company(), scope_prices(), scope_products(), visible_price_cond(), visible_product_ids() (+44 more)

### Community 75 - "ro"
Cohesion: 0.08
Nodes (16): ao(), Bi(), Ci(), co(), da(), Do(), Fi(), getBasePixel() (+8 more)

### Community 76 - "product_export.py"
Cohesion: 0.18
Nodes (12): build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status(), _num() (+4 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 79 - "json"
Cohesion: 0.10
Nodes (16): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), normalize_low_stock(), _normalize_settings_access(), _out() (+8 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "stock_analysis/service.py"
Cohesion: 0.14
Nodes (19): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+11 more)

### Community 83 - "UserRepository"
Cohesion: 0.13
Nodes (9): require_admin(), UserRepository, admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), clear_data() (+1 more)

### Community 84 - "sn"
Cohesion: 0.10
Nodes (3): addElements(), en, sn

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "device/schemas.py"
Cohesion: 0.36
Nodes (4): DeviceBase, DeviceCreate, DeviceResponse, DeviceUpdate

### Community 87 - "tenancy.py"
Cohesion: 0.09
Nodes (24): sweep_all(), claim_login(), control_session(), ControlBase, ControlUser, get_control_user(), get_control_user_by_id(), index_token() (+16 more)

### Community 88 - "routers/auth.py"
Cohesion: 0.09
Nodes (16): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+8 more)

### Community 89 - "update"
Cohesion: 0.10
Nodes (9): as(), beforeLayout(), Go(), ns(), os(), rs(), ts(), update() (+1 more)

### Community 90 - "mxik/schemas.py"
Cohesion: 0.14
Nodes (10): fill_products(), import_mxik(), MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult (+2 more)

### Community 91 - "ActivityService"
Cohesion: 0.27
Nodes (3): get_activities(), ActivityService, JsonDB

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.10
Nodes (19): 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 6. Butun bazani "noldan boshlash", 7. Nimaga tegmaslik kerak, 8. Tez-tez uchraydigan holatlar, Bitta filial nechta tovar ko'radi (+11 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "UploadService"
Cohesion: 0.18
Nodes (10): admin_create_app(), admin_update_app(), upload_apk(), upload_avatar(), upload_icon(), upload_screenshot(), file_exists(), get_object_stat() (+2 more)

### Community 95 - "Product"
Cohesion: 0.08
Nodes (14): _cashier_1c_id(), _cashier_name(), _ext(), _ext_via_sale(), Brand, Category, Price, Product (+6 more)

### Community 96 - "trace.py"
Cohesion: 0.10
Nodes (22): SaleRevision, _dec(), _mentions(), _name(), _q(), trace(), day(), flag() (+14 more)

### Community 97 - "low_stock/routes.py"
Cohesion: 0.14
Nodes (19): export_filename(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock(), get_thresholds(), list_low_stock() (+11 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.17
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 101 - "models/app.py"
Cohesion: 0.27
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 102 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 103 - "autofill.py"
Cohesion: 0.12
Nodes (13): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+5 more)

### Community 104 - "Steps"
Cohesion: 0.15
Nodes (12): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+4 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "api_docs_1c.py"
Cohesion: 0.20
Nodes (5): entities_for(), Entity, EntityExample, EntityKey, _k()

### Community 107 - "api_log/service.py"
Cohesion: 0.11
Nodes (21): ApiLogMiddleware, _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled() (+13 more)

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
Cohesion: 0.09
Nodes (13): bs(), cs, ct(), ge(), hs, is(), ks(), ms() (+5 more)

### Community 114 - "database_backup/routes.py"
Cohesion: 0.22
Nodes (10): tool_env(), _clean_schema(), database_tools_status(), _ensure_backups_dir(), export_database(), import_database(), import_database_by_password(), _parse_db_url() (+2 more)

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.10
Nodes (20): cashier_name(), API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar, 1. Tizim qanday ishlaydi — bir qarashda (+12 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "de"
Cohesion: 0.21
Nodes (4): ce(), de, dt(), he()

### Community 119 - "error_response"
Cohesion: 0.13
Nodes (14): AppRepository, admin_toggle_publish(), _check_app_access(), admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), admin_create_version() (+6 more)

### Community 120 - "receipt_template/routes.py"
Cohesion: 0.14
Nodes (13): user_branch_id(), BranchReceiptTemplate, branch_template_history(), can_publish(), get_branch_template(), _newest(), _out(), publish_branch_template() (+5 more)

### Community 122 - "customer/routes.py"
Cohesion: 0.07
Nodes (31): company_ok(), _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_via_1c(), delete_customer(), get_customer() (+23 more)

### Community 123 - "Op"
Cohesion: 0.11
Nodes (7): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 124 - "_cid"
Cohesion: 0.07
Nodes (23): resolve_config(), api_docs_ai_ask(), api_docs_ai_status(), api_docs_ai_test(), _cashboxes_in_scope(), _cid(), _company_branch_ids_subq(), _company_user_ids_subq() (+15 more)

### Community 125 - "emitter.py"
Cohesion: 0.18
Nodes (8): PromotionCategory, PromotionProduct, _collect(), _discard(), _emit(), install(), _on_execute(), _tenant_of()

### Community 126 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 128 - "cart_removal/routes.py"
Cohesion: 0.14
Nodes (9): describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn (+1 more)

### Community 129 - "Qoldiq analizi (admin panel)"
Cohesion: 0.29
Nodes (6): 1C dan API orqali (faylsiz), Farqni izlash («Izlash»), Fayl, Natija sahifasi, Qoldiq analizi (admin panel), Solishtirish

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 134 - "asyncio"
Cohesion: 0.10
Nodes (29): Behavioral, not procedural, _ensure_on(), ensure_search_indexes(), _run_logged(), schedule(), Check, check_api_log(), check_background() (+21 more)

### Community 135 - "learn.py"
Cohesion: 0.18
Nodes (11): backfill_all(), backfill_session(), _canon(), count_choices(), remember(), remember_in(), _rows(), _run_backfill_logged() (+3 more)

### Community 136 - "scope"
Cohesion: 0.29
Nodes (6): scope(), API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 137 - "Decimal"
Cohesion: 0.07
Nodes (21): DiscountType, Promotion, PromotionKind, PromotionScope, dec(), money(), normalize_days(), normalize_kind() (+13 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "current_tenant_id"
Cohesion: 0.09
Nodes (14): clean_overrides(), role_access(), branch_restock_page(), _managers_for(), role_order(), user_admin_access(), user_detail(), _user_warehouse_links() (+6 more)

### Community 141 - "_products_export_data"
Cohesion: 0.17
Nodes (5): _branch_names_for_prices(), _products_export_data(), warehouse_quick_json(), _warehouse_summary(), _warehouses_for_admin()

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (34): AIQueryRequest, ai_ask(), analysis_template(), _back_to_products(), _billing_snapshot(), _company_choices(), _CompanyOption, _desktop_app() (+26 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "create_customer_transaction"
Cohesion: 0.16
Nodes (9): CustomerTransactionType, create_customer_transaction(), _tx_balance_delta(), CustomerBalanceResponse, CustomerBase, CustomerCreate, CustomerResponse, CustomerTransactionCreate (+1 more)

### Community 147 - "marking/routes.py"
Cohesion: 0.18
Nodes (10): scope_by_product(), MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), MarkingCodeReceive (+2 more)

### Community 150 - "ho"
Cohesion: 0.07
Nodes (10): buildLookupTable(), _generate(), _getTimestampsForTable(), ho(), init(), initOffsets(), lt(), ma() (+2 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "middleware/auth.py"
Cohesion: 0.23
Nodes (9): get_current_user(), _get_user_from_main_api_jwt(), _hash_password(), _verify_password(), create_access_token(), create_refresh_token(), decode_token(), verify_access_token() (+1 more)

### Community 156 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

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

### Community 162 - "Jonli ulanish (realtime)"
Cohesion: 0.22
Nodes (8): GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `negative_sale` — 2026-10-06, Oqim (Redis), So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`, WebSocket — `GET /api/v1/realtime/ws?token=<token>`

### Community 163 - "StockAnalysisRow"
Cohesion: 0.22
Nodes (4): StockAnalysisRow, run_analysis(), save_analysis(), scope_warehouses()

### Community 164 - "text"
Cohesion: 0.11
Nodes (14): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), text(), ensure_scale_indexes() (+6 more)

### Community 169 - "tenant_middleware.py"
Cohesion: 0.17
Nodes (7): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, is_jwt_token(), reset_current_tenant(), set_current_tenant()

### Community 170 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 172 - "bus.py"
Cohesion: 0.09
Nodes (15): _id_key(), last_id(), _memory_id(), _memory_put(), since(), stream_key(), subscribe_local(), unsubscribe_local() (+7 more)

### Community 173 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 195 - "env.py"
Cohesion: 0.20
Nodes (4): do_run_migrations(), run_async_migrations(), run_migrations_offline(), run_migrations_online()

### Community 196 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 199 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.09
Nodes (19): _default_engine_url(), create_database_if_missing(), database_exists(), delete_tenant(), drop_tenant_database(), _existing_databases(), tenant_database_size(), tenant_db_name() (+11 more)

### Community 201 - "5. Bitta filialni tozalash"
Cohesion: 0.33
Nodes (6): 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash

### Community 202 - "get_current_user"
Cohesion: 0.31
Nodes (7): authenticate_websocket(), unified_websocket_handler(), account_block_reason(), get_current_user(), _resolve_user_by_id(), _resolve_user_by_legacy_token(), _resolve_user_cached()

### Community 203 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 204 - "tenant_engine_sync"
Cohesion: 0.20
Nodes (4): _TenantSessionMaker, forget_tenant_engine(), tenant_engine_sync(), tenant_session_maker_sync()

### Community 206 - "user/jwt_handler.py"
Cohesion: 0.33
Nodes (7): create_refresh_token(), _create_token(), decode_token(), verify_access_token(), verify_refresh_token(), verify_supervisor_grant(), read_grant()

### Community 207 - "3. B yo'nalish — MXSell → 1C (operatsiyalar)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 208 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 209 - "Asosiy kassir — qaytarish va chekni bekor qilish"
Cohesion: 0.50
Nodes (3): Asosiy kassir — qaytarish va chekni bekor qilish, Chegirma huquqi (`can_discount`), Rahbar tasdig'i — bir martalik

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1811 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **53 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `cart_removal/routes.py`, `User`, `3. B yo'nalish — MXSell → 1C (operatsiyalar)`, `retail_admin/routes.py`?**
  _High betweenness centrality (0.188) - this node is a cross-community bridge._
- **Are the 332 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 332 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `sqlalchemy` be split into smaller, more focused modules?**
  _Cohesion score 0.020484171322160148 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `inRange` to `scope`, `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.186) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.06224256292906179 - nodes in this community are weakly interconnected._
- **Why does `API` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `inRange`?**
  _High betweenness centrality (0.176) - this node is a cross-community bridge._