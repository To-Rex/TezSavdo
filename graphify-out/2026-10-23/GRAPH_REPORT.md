# Graph Report - MXSellBackend  (2026-10-23)

## Corpus Check
- 404 files · ~418,820 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5516 nodes · 16607 edges · 254 communities (177 shown, 77 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 1406 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `bc87ff85`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- user/di.py
- User
- chart.umd.min.js
- main
- station/routes.py
- Request
- sync/services.py
- app.py
- warehouse/routes.py
- branch_data/routes.py
- os
- typing
- notification/routes.py
- s
- UserType
- is_superadmin
- _cid
- accept_order
- tn
- user/schemas.py
- fiscal/routes.py
- C2Manager
- product_history.py
- stock_analysis/routes.py
- re
- station/schemas.py
- minio_storage.py
- Tenant
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- ro
- sale/routes.py
- app_version/routes.py
- a
- Issue tracker: GitHub
- errors.py
- example_value
- label_request/routes.py
- Ba
- mobile_routes.py
- Sale
- sms_providers.py
- company/reset.py
- Triage
- tenant_middleware.py
- restock.py
- web_routes.py
- station/service.py
- asyncio
- database_backup/routes.py
- teach/SKILL.md
- current_tenant_id
- n
- Multi-tenant: har kompaniyaga alohida baza
- Process
- .isHorizontal
- shift_reports.py
- cart_removal_export.py
- receipt_template/routes.py
- name
- sqlalchemy_ext_asyncio
- working_session_tracking/routes.py
- fill.py
- mxik/service.py
- AppService
- MXSell Retail ↔ 1C integratsiya API
- API Endpoint'lar
- Codebase Design
- LoginTaken
- product/routes.py
- retail_admin/di.py
- product_export.py
- During the session
- analytics/routes.py
- order_routes.py
- HTML Report Format
- stock_analysis/service.py
- trace
- UserRepository
- sn
- template.sh
- branch_setting/routes.py
- mobile_service.py
- FastAPI
- xt
- mxik/routes.py
- activity_service.py
- Ma'lumotlar ombori xaritasi
- Ask Matt
- admin_screenshots.py
- Migrate to Shoehorn
- 2. Jadvallar ro'yxati
- alembic_version/routes.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- AppRepository
- BaseModel
- User
- fill_for
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- i
- db_setup.py
- spawn
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- error_response
- low_stock/routes.py
- create_customer
- Op
- customer/routes.py
- emitter.py
- translit.py
- zt
- cart_removal/routes.py
- label_request/schemas.py
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- diagnostics.py
- learn.py
- Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel
- promotion/schemas.py
- <Questionnaire title>
- writing-shape/SKILL.md
- warehouse_quick_json
- bus.py
- exp.py
- retail_admin/routes.py
- Process
- middleware/auth.py
- marking/routes.py
- ho
- writing-beats/SKILL.md
- loop-me/SKILL.md
- Reference
- tenancy.py
- Sections
- authentication.py
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- pg_tools.py
- DesktopAppVersion
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- device/routes.py
- draw
- save_analysis
- no_barcode.py
- sync/routes.py
- mx-soft-distr
- env.py
- answer_html
- settings.py
- branch/reset.py
- category.py
- Asosiy kassir — qaytarish va chekni bekor qilish
- text
- 2.6 STOCK — qoldiq
- sqlalchemy
- sale/services.py
- 3. B yo'nalish — MXSell → 1C (operatsiyalar)
- hs
- k6f2c0d5e7a8_stock_history_any_increase.py
- api_docs.py
- tenant_engine_sync
- _after_commit
- realtime_ws
- api_logs_page
- Process
- build_order_items
- Jonli ulanish (realtime)
- sales_analytics_json
- MarkingCode
- apply_fill
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- render_guide
- Filial chek shabloni — «Hammaga yuklash»
- get_user_profile
- csv_table

## God Nodes (most connected - your core abstractions)
1. `User` - 351 edges
2. `tn` - 127 edges
3. `_redirect()` - 116 edges
4. `UserType` - 102 edges
5. `Base` - 77 edges
6. `is_superadmin()` - 72 edges
7. `Product` - 69 edges
8. `is_superadmin()` - 66 edges
9. `can_write()` - 65 edges
10. `Sale` - 64 edges

## Surprising Connections (you probably didn't know these)
- `Bandlik (kim kassada) va smena (ochish/yopish)` --references--> `StationStatusResponse`  [INFERRED]
  docs/STATIONS.md → apps/station/schemas.py
- `Why shoehorn?` --references--> `as()`  [INFERRED]
  .agents/skills/migrate-to-shoehorn/SKILL.md → static/vendor/chart.umd.min.js
- `Workflow` --references--> `as()`  [INFERRED]
  .agents/skills/migrate-to-shoehorn/SKILL.md → static/vendor/chart.umd.min.js
- `Kompaniyalar va Filiallar sahifalari — 2026-10-06` --references--> `_company_db()`  [INFERRED]
  docs/MULTI_TENANT.md → apps/retail_admin/routes.py
- `Startup va migratsiya` --references--> `create_all_tables()`  [INFERRED]
  docs/MULTI_TENANT.md → config/database.py

## Import Cycles
- None detected.

## Communities (254 total, 77 thin omitted)

### Community 0 - "user/di.py"
Cohesion: 0.12
Nodes (15): Branch, Company, account_block_reason(), _branch_from_cache(), _branch_to_cache(), _cache_to_user(), get_current_user(), get_current_user_by_token() (+7 more)

### Community 1 - "User"
Cohesion: 0.07
Nodes (79): resolve_config(), can_write(), _admin_display_name(), analysis_upload(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test() (+71 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (48): at(), b(), beforeDatasetDraw(), beforeDatasetsDraw(), beforeLayout(), beforeUpdate(), Bn(), ca (+40 more)

### Community 3 - "main"
Cohesion: 0.33
Nodes (9): dispose_all(), columns(), copy_table(), main(), _pg(), reset_sequences(), table_exists(), tenant_is_empty() (+1 more)

### Community 4 - "station/routes.py"
Cohesion: 0.08
Nodes (29): PosStation, _branch_names(), can_shift(), _check_branch(), close_station(), create_station(), delete_station(), is_main_cashier() (+21 more)

### Community 5 - "Request"
Cohesion: 0.08
Nodes (56): catalog_for(), guides_info(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page(), api_docs_category() (+48 more)

### Community 6 - "sync/services.py"
Cohesion: 0.04
Nodes (72): SaleItemCreate, _apply_branch_fiscal(), _apply_inventory_audits(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), apply_stock_transfer(), warehouse_of() (+64 more)

### Community 7 - "app.py"
Cohesion: 0.06
Nodes (19): CORSAnyOriginMiddleware, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden(), _retail_admin_login_redirect() (+11 more)

### Community 8 - "warehouse/routes.py"
Cohesion: 0.04
Nodes (53): CashboxBase, CashboxCreate, CashboxReorder, CashboxResponse, CashboxUpdate, PaymentResponse, RestoredStock, ReturnItemCreate (+45 more)

### Community 9 - "branch_data/routes.py"
Cohesion: 0.08
Nodes (35): _sale_field(), branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns() (+27 more)

### Community 11 - "os"
Cohesion: 0.09
Nodes (18): _read_env(), app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest(), object_key_for() (+10 more)

### Community 12 - "typing"
Cohesion: 0.07
Nodes (14): _build_db_map(), ResetAudit, _cashier_1c_id(), _cashier_name(), _ext(), Base, AiAudit, Cashbox (+6 more)

### Community 13 - "notification/routes.py"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 14 - "s"
Cohesion: 0.08
Nodes (27): Ae(), _calculateBarIndexPixels(), fn(), getPixelForTick(), getPixelForValue(), getRange(), _getRuler(), _getStackCount() (+19 more)

### Community 15 - "UserType"
Cohesion: 0.23
Nodes (12): SecurityKey, create_company(), create_security_key(), delete_company(), delete_security_key(), get_company(), get_security_key(), list_companies() (+4 more)

### Community 16 - "is_superadmin"
Cohesion: 0.05
Nodes (44): TenantBilling, TenantBillingAudit, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit(), billing_cycle_once() (+36 more)

### Community 17 - "_cid"
Cohesion: 0.05
Nodes (28): role_access(), _branch_names_for_prices(), _cashboxes_in_scope(), _cid(), _company_branch_ids_subq(), _company_user_ids_subq(), dashboard(), _managers_for() (+20 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (19): addBox(), configure(), d(), Di(), es(), generateLabels(), ke(), kn() (+11 more)

### Community 20 - "user/schemas.py"
Cohesion: 0.07
Nodes (24): BranchBase, BranchCreate, BranchFiscalFields, BranchResponse, BranchUpdate, CompanyBase, CompanyCreate, CompanyResponse (+16 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.09
Nodes (24): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+16 more)

### Community 23 - "product_history.py"
Cohesion: 0.12
Nodes (19): ScaleSlot, _between(), _cart_query(), _count(), counts(), _dec(), _fmt_money(), _fmt_qty() (+11 more)

### Community 25 - "stock_analysis/routes.py"
Cohesion: 0.10
Nodes (18): StockAnalysis, StockAnalysisRow, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis() (+10 more)

### Community 26 - "re"
Cohesion: 0.27
Nodes (4): ai_query(), _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (26): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+18 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.10
Nodes (20): clear_data(), export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir() (+12 more)

### Community 29 - "Tenant"
Cohesion: 0.09
Nodes (18): 7. Verify, apply_indexes(), concurrent_index_statement(), create_tenant(), _engine_for(), ensure_company_row(), ensure_tenant_database(), index_name_of() (+10 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.10
Nodes (27): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), company_for() (+19 more)

### Community 31 - "suggest.py"
Cohesion: 0.10
Nodes (20): _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights(), invalidate_cache() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 34 - "ro"
Cohesion: 0.08
Nodes (16): ao(), Bi(), Ci(), co(), da(), Do(), Fi(), getBasePixel() (+8 more)

### Community 35 - "sale/routes.py"
Cohesion: 0.09
Nodes (28): scope_by_branch(), scope_returns(), scope_sales(), list_desktop_app_versions(), SaleStatus, _attach_returned(), _check_cashbox_branch(), create_cashbox() (+20 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "a"
Cohesion: 0.08
Nodes (24): a(), aa(), afterDatasetsUpdate(), afterUpdate(), determineDataLimits(), Ee(), g(), g() (+16 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "errors.py"
Cohesion: 0.11
Nodes (16): _envelope(), explain(), explain_sync_error(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek() (+8 more)

### Community 40 - "example_value"
Cohesion: 0.21
Nodes (14): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+6 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.22
Nodes (11): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+3 more)

### Community 42 - "Ba"
Cohesion: 0.14
Nodes (9): afterDraw(), afterEvent(), afterInit(), Ba, f(), lo(), Va(), wi() (+1 more)

### Community 43 - "mobile_routes.py"
Cohesion: 0.12
Nodes (39): add_employee(), add_supplier(), admin_account_update(), admin_accounts(), admin_assign_delivery(), admin_deliveries(), AdminAccountUpdate, cancel_order() (+31 more)

### Community 44 - "Sale"
Cohesion: 0.17
Nodes (23): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+15 more)

### Community 45 - "sms_providers.py"
Cohesion: 0.19
Nodes (5): get_provider(), LogProvider, provider_configured(), SmsProvider, XabarchiProvider

### Community 46 - "company/reset.py"
Cohesion: 0.16
Nodes (8): after_reset_cleanup(), _audit_counts(), CompanyResetPreview, normalize_scopes(), preview_company_reset(), count(), reset_company(), _restart_sequences()

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "tenant_middleware.py"
Cohesion: 0.19
Nodes (7): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, is_jwt_token(), reset_current_tenant(), set_current_tenant()

### Community 49 - "restock.py"
Cohesion: 0.14
Nodes (15): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+7 more)

### Community 50 - "web_routes.py"
Cohesion: 0.20
Nodes (35): CustomerAddress, CustomerOrder, _account(), _active_link(), addresses_add(), addresses_page(), addresses_remove(), _balances() (+27 more)

### Community 52 - "station/service.py"
Cohesion: 0.12
Nodes (20): PaymentType, _claim(), occupy_station(), release_station(), station_heartbeat(), _box_key(), broadcast_status(), _cashbox_rows() (+12 more)

### Community 53 - "asyncio"
Cohesion: 0.09
Nodes (27): ActivityService, drain(), control_user_to_user(), UserStatus, authenticate_any(), login(), login_legacy(), _LoginResult (+19 more)

### Community 54 - "database_backup/routes.py"
Cohesion: 0.19
Nodes (13): dump_tenant_database(), tool_env(), _clean_schema(), database_tools_status(), _ensure_backups_dir(), export_database(), import_database(), import_database_by_password() (+5 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "current_tenant_id"
Cohesion: 0.08
Nodes (22): remember(), can_edit_mxik(), _back_to_products(), branch_restock_page(), _dec(), _log_product_action(), mxik_suggest_json(), product_create() (+14 more)

### Community 57 - "n"
Cohesion: 0.13
Nodes (5): Be(), gn(), n(), ne(), numeric()

### Community 58 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.09
Nodes (19): after_delete_cleanup(), _default_engine_url(), create_database_if_missing(), database_exists(), drop_tenant_database(), _existing_databases(), tenant_database_size(), tenant_db_name() (+11 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - ".isHorizontal"
Cohesion: 0.11
Nodes (7): bo, H(), ha(), la(), ma(), Ta(), xo()

### Community 61 - "shift_reports.py"
Cohesion: 0.16
Nodes (13): ShiftReport, compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut() (+5 more)

### Community 62 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 63 - "receipt_template/routes.py"
Cohesion: 0.13
Nodes (14): BranchReceiptTemplate, branch_template_history(), can_publish(), get_branch_template(), _newest(), _out(), publish_branch_template(), _resolve_branch() (+6 more)

### Community 64 - "name"
Cohesion: 0.16
Nodes (18): name(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan), 2.16 SALE — 1C'dan sotuv importi (tarixiy) (+10 more)

### Community 65 - "sqlalchemy_ext_asyncio"
Cohesion: 0.07
Nodes (17): Location, authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations() (+9 more)

### Community 66 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (12): WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse (+4 more)

### Community 67 - "fill.py"
Cohesion: 0.16
Nodes (11): bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, is_bad_mxik(), is_real_gtin() (+3 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.14
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "AppService"
Cohesion: 0.10
Nodes (14): download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated(), get_screenshots(), get_single_version() (+6 more)

### Community 70 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.17
Nodes (12): 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0. Umumiy qoidalar, 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 4. Muhit sozlamalari (.env) (+4 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "LoginTaken"
Cohesion: 0.20
Nodes (8): LoginTaken, 0.4 Xato formati (A yo'nalishda), 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar, Foydalanuvchiga ombor biriktirish (kassa qaysi omborda ishlaydi), Qoldiqni tuzatish — uch yo'l, Tarozi sloti (`scale_plu`), Tovarni tahrirlash

### Community 74 - "product/routes.py"
Cohesion: 0.06
Nodes (54): price_row_visible(), scope_company(), scope_products(), _collect(), _wants_fill(), Brand, Category, Product (+46 more)

### Community 75 - "retail_admin/di.py"
Cohesion: 0.11
Nodes (12): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), role_value() (+4 more)

### Community 76 - "product_export.py"
Cohesion: 0.18
Nodes (11): build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, _num(), product_headers() (+3 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 79 - "order_routes.py"
Cohesion: 0.29
Nodes (5): accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff()

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "stock_analysis/service.py"
Cohesion: 0.14
Nodes (18): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _kind(), norm_code() (+10 more)

### Community 82 - "trace"
Cohesion: 0.12
Nodes (11): _mentions(), _name(), _q(), trace(), day(), flag(), pseudo(), sale_bits() (+3 more)

### Community 83 - "UserRepository"
Cohesion: 0.12
Nodes (8): UserRepository, admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), AuthService, UserService

### Community 84 - "sn"
Cohesion: 0.13
Nodes (3): addElements(), en, sn

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "branch_setting/routes.py"
Cohesion: 0.15
Nodes (11): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting() (+3 more)

### Community 87 - "mobile_service.py"
Cohesion: 0.10
Nodes (15): CustomerAccount, CustomerCompanyLink, CustomerFavorite, CustomerOrderItem, CustomerOtp, CustomerSupplier, account_tokens(), add_employee() (+7 more)

### Community 88 - "FastAPI"
Cohesion: 0.08
Nodes (18): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+10 more)

### Community 89 - "xt"
Cohesion: 0.07
Nodes (13): 2.15 Qoldiq analizi — `POST /api/v1/stock-analysis/`, 1C dan API orqali (faylsiz), ai(), an(), as(), ln(), on, q() (+5 more)

### Community 90 - "mxik/routes.py"
Cohesion: 0.11
Nodes (13): count_mxik(), fill_products(), import_mxik(), search_mxik(), suggest_mxik(), MxikCodeOut, MxikFillAmbiguous, MxikFillBad (+5 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.12
Nodes (17): 1. Umumiy manzara, 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash (+9 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "admin_screenshots.py"
Cohesion: 0.24
Nodes (4): admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file()

### Community 95 - "Migrate to Shoehorn"
Cohesion: 0.12
Nodes (14): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+6 more)

### Community 96 - "2. Jadvallar ro'yxati"
Cohesion: 0.20
Nodes (8): 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), Katalog, Mijozlar, Qoldiq, Savdo, Tashkiliy tuzilma, Xizmat jadvallari

### Community 97 - "alembic_version/routes.py"
Cohesion: 0.18
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.12
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "AppRepository"
Cohesion: 0.11
Nodes (10): AppRepository, CategoryRepository, VersionRepository, admin_dashboard(), get_categories(), CategoryService, DashboardService, StatsService (+2 more)

### Community 101 - "BaseModel"
Cohesion: 0.22
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 102 - "User"
Cohesion: 0.06
Nodes (44): _assigned_or(), assigned_warehouse_ids(), bind_company(), check_company_field(), company_branch_ids(), company_ok(), company_product_ids(), is_superadmin() (+36 more)

### Community 103 - "fill_for"
Cohesion: 0.22
Nodes (6): fill_for(), fill_in_session(), fill_later(), _run(), sweep_all(), Avtomatik to'ldirish (`apps/mxik/autofill.py`)

### Community 104 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 8. Commit, Notes (+3 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "dataclasses"
Cohesion: 0.15
Nodes (6): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms()

### Community 107 - "api_log/service.py"
Cohesion: 0.12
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

### Community 112 - "i"
Cohesion: 0.07
Nodes (30): bs(), ct(), dn(), e(), ei(), et(), fe(), Fs() (+22 more)

### Community 113 - "db_setup.py"
Cohesion: 0.13
Nodes (17): DBSettings, setup_save(), setup_test(), setup_test_current(), bind_default_engine(), create_all_tables(), apply_and_reconnect(), build_db_url() (+9 more)

### Community 114 - "spawn"
Cohesion: 0.16
Nodes (10): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), cache_get() (+2 more)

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
Cohesion: 0.12
Nodes (17): admin_create_app(), admin_delete_app(), admin_get_app(), admin_get_apps(), admin_toggle_publish(), admin_update_app(), _check_app_access(), admin_create_version() (+9 more)

### Community 120 - "low_stock/routes.py"
Cohesion: 0.08
Nodes (31): normalize_low_stock(), build_workbook(), export_filename(), _when(), _branch(), _can_read(), _can_write(), _compute() (+23 more)

### Community 122 - "create_customer"
Cohesion: 0.10
Nodes (18): ensure_account_and_link(), _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_transaction(), create_customer_via_1c(), delete_customer() (+10 more)

### Community 123 - "Op"
Cohesion: 0.12
Nodes (5): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Jadval

### Community 124 - "customer/routes.py"
Cohesion: 0.12
Nodes (12): Customer, CustomerBalance, CustomerTransactionType, CustomerBalanceResponse, CustomerBase, CustomerCreate, CustomerResponse, CustomerTransactionCreate (+4 more)

### Community 125 - "emitter.py"
Cohesion: 0.29
Nodes (6): _collect(), _discard(), _emit(), install(), _on_execute(), _tenant_of()

### Community 126 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 128 - "cart_removal/routes.py"
Cohesion: 0.13
Nodes (10): CartRemoval, describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult (+2 more)

### Community 129 - "label_request/schemas.py"
Cohesion: 0.25
Nodes (5): LabelRequestCreate, LabelRequestItemIn, LabelRequestItemOut, LabelRequestListResponse, LabelRequestResponse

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
Cohesion: 0.12
Nodes (23): Check, check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio(), probe() (+15 more)

### Community 135 - "learn.py"
Cohesion: 0.20
Nodes (9): backfill_all(), backfill_session(), _canon(), count_choices(), remember_in(), _rows(), _run_backfill_logged(), schedule_backfill() (+1 more)

### Community 136 - "Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel"
Cohesion: 0.33
Nodes (5): API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 137 - "promotion/schemas.py"
Cohesion: 0.07
Nodes (20): DiscountType, PromotionKind, PromotionScope, dec(), money(), normalize_days(), normalize_kind(), normalize_scope() (+12 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 141 - "bus.py"
Cohesion: 0.13
Nodes (12): _id_key(), last_id(), _memory_id(), _memory_put(), publish(), since(), stream_key(), realtime_events() (+4 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (33): AIQueryRequest, TenantPayment, clean_overrides(), ai_ask(), analysis_template(), _billing_snapshot(), _company_choices(), _CompanyOption (+25 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "middleware/auth.py"
Cohesion: 0.20
Nodes (10): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), _hash_password(), _verify_password(), create_access_token(), create_refresh_token(), decode_token() (+2 more)

### Community 147 - "marking/routes.py"
Cohesion: 0.19
Nodes (9): MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), MarkingCodeReceive, MarkingCodeResponse (+1 more)

### Community 150 - "ho"
Cohesion: 0.08
Nodes (11): buildLookupTable(), buildTicks(), _generate(), _getTimestampsForTable(), ho(), init(), initOffsets(), lt() (+3 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "tenancy.py"
Cohesion: 0.09
Nodes (22): claim_login(), ControlBase, ControlUser, get_control_user(), get_control_user_by_id(), index_token(), index_user(), list_tenants() (+14 more)

### Community 156 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 157 - "authentication.py"
Cohesion: 0.14
Nodes (18): authenticate(), _build_cache_data(), create_access_token(), create_jwt_tokens(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache() (+10 more)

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

### Community 162 - "pg_tools.py"
Cohesion: 0.25
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 164 - "DesktopAppVersion"
Cohesion: 0.20
Nodes (8): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), DesktopAppVersion, tenant_engine()

### Community 169 - "device/routes.py"
Cohesion: 0.18
Nodes (11): company_user_ids(), Device, create_device(), delete_device(), get_device(), list_devices(), update_device(), DeviceBase (+3 more)

### Community 170 - "draw"
Cohesion: 0.09
Nodes (28): Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), average(), beforeDraw(), dataset(), draw(), fo() (+20 more)

### Community 171 - "save_analysis"
Cohesion: 0.25
Nodes (5): _json(), _load_catalog(), run_analysis(), save_analysis(), scope_warehouses()

### Community 172 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 173 - "sync/routes.py"
Cohesion: 0.06
Nodes (33): is_main_cashier(), publish_negative_sale(), ack_no_barcode(), correct_from_1c(), delete_from_1c(), _doc_ids_suffix(), list_no_barcode(), list_sync_logs() (+25 more)

### Community 195 - "env.py"
Cohesion: 0.20
Nodes (4): do_run_migrations(), run_async_migrations(), run_migrations_offline(), run_migrations_online()

### Community 196 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 199 - "branch/reset.py"
Cohesion: 0.14
Nodes (9): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+1 more)

### Community 202 - "text"
Cohesion: 0.09
Nodes (17): _ensure_on(), ensure_search_indexes(), _run_logged(), schedule(), check_tenant_db(), text(), Config, _alembic_config() (+9 more)

### Community 203 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 204 - "sqlalchemy"
Cohesion: 0.02
Nodes (56): upgrade(), downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade() (+48 more)

### Community 206 - "sale/services.py"
Cohesion: 0.05
Nodes (45): CustomerTransaction, apply_customer_balance(), Payment, cancel_sale_endpoint(), create_return(), create_sale(), _require_sale_role(), update_sale_endpoint() (+37 more)

### Community 207 - "3. B yo'nalish — MXSell → 1C (operatsiyalar)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 209 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 215 - "api_docs.py"
Cohesion: 0.17
Nodes (12): build_catalog(), _build_op(), Catalog, Category, _description_html(), _fallback_purpose(), _first_paragraph(), md() (+4 more)

### Community 217 - "tenant_engine_sync"
Cohesion: 0.18
Nodes (4): _TenantSessionMaker, forget_tenant_engine(), tenant_engine_sync(), tenant_session_maker_sync()

### Community 218 - "_after_commit"
Cohesion: 0.27
Nodes (6): _after_commit(), _discard(), install(), schedule_sweep(), _tenant_of(), _track()

### Community 219 - "realtime_ws"
Cohesion: 0.24
Nodes (4): subscribe_local(), unsubscribe_local(), _authenticate(), realtime_ws()

### Community 220 - "api_logs_page"
Cohesion: 0.20
Nodes (6): api_logs_page(), _company_db(), customer_account_detail(), _nav_tenants(), _tenant_label(), cached_tenants()

### Community 221 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

### Community 222 - "build_order_items"
Cohesion: 0.38
Nodes (3): build_order_items(), catalog_products(), effective_prices()

### Community 237 - "Jonli ulanish (realtime)"
Cohesion: 0.22
Nodes (8): GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `negative_sale` — 2026-10-06, Oqim (Redis), So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`, WebSocket — `GET /api/v1/realtime/ws?token=<token>`

### Community 238 - "sales_analytics_json"
Cohesion: 0.33
Nodes (3): sales_analytics_json(), bucket(), scoped()

### Community 240 - "apply_fill"
Cohesion: 0.25
Nodes (3): apply_fill(), FillPlan, is_valid_mxik()

### Community 241 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 242 - "render_guide"
Cohesion: 0.33
Nodes (4): Guide, _guide_title(), render_guide(), _walk()

### Community 243 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1862 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **77 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `cart_removal/routes.py`, `3. B yo'nalish — MXSell → 1C (operatsiyalar)`, `User`, `retail_admin/routes.py`?**
  _High betweenness centrality (0.165) - this node is a cross-community bridge._
- **Are the 294 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 294 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `user/di.py` be split into smaller, more focused modules?**
  _Cohesion score 0.11895161290322581 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `xt` to `Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel`, `draw`, `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.163) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.06502866502866503 - nodes in this community are weakly interconnected._
- **Why does `API` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `xt`?**
  _High betweenness centrality (0.155) - this node is a cross-community bridge._