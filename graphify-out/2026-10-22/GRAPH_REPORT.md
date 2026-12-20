# Graph Report - MXSellBackend  (2026-10-22)

## Corpus Check
- 402 files · ~410,505 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5456 nodes · 16331 edges · 235 communities (167 shown, 68 thin omitted)
- Extraction: 91% EXTRACTED · 9% INFERRED · 0% AMBIGUOUS · INFERRED: 1396 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `b987d7e0`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- user/di.py
- User
- chart.umd.min.js
- main
- User
- Request
- sync/services.py
- app.py
- sync/routes.py
- branch_data/routes.py
- os
- typing
- notification/routes.py
- l
- company/routes.py
- is_superadmin
- _cid
- errors.py
- tn
- user/schemas.py
- fiscal/routes.py
- C2Manager
- product_history.py
- stock_analysis/routes.py
- re
- station/schemas.py
- minio_storage.py
- tenancy.py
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
- label_request/routes.py
- Ba
- mobile_routes.py
- Sale
- sms_providers.py
- branch/reset.py
- Triage
- tenant_middleware.py
- restock.py
- .isHorizontal
- station/service.py
- user/routes.py
- asyncio
- teach/SKILL.md
- AsyncSession
- n
- current_tenant_id
- Process
- product/schemas.py
- shift_reports.py
- cart_removal_export.py
- receipt_template/routes.py
- name
- clamp_limit
- working_session_tracking/routes.py
- fill.py
- mxik/service.py
- AppService
- MXSell Retail ↔ 1C integratsiya API
- API Endpoint'lar
- Codebase Design
- LoginTaken
- product/routes.py
- search_mxik
- product_export.py
- During the session
- analytics/routes.py
- config/__init__.py
- HTML Report Format
- stock_analysis/service.py
- low_stock/service.py
- UserRepository
- sn
- template.sh
- branch_setting/routes.py
- mobile_service.py
- routers/auth.py
- xt
- mxik/routes.py
- ActivityService
- Ma'lumotlar ombori xaritasi
- Ask Matt
- UserType
- sync/worker.py
- 2. Jadvallar ro'yxati
- alembic_version/routes.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- AppRepository
- pydantic
- Migrate to Shoehorn
- autofill.py
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- i
- bridge/routes.py
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- FastAPI
- low_stock/routes.py
- customer/routes.py
- Op
- list_sales
- emitter.py
- translit.py
- zt
- cart_removal/routes.py
- Qoldiq analizi (admin panel)
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- diagnostics.py
- sqlalchemy_ext_asyncio
- scope
- promotion/schemas.py
- <Questionnaire title>
- writing-shape/SKILL.md
- user_detail
- realtime/routes.py
- exp.py
- retail_admin/routes.py
- Process
- trace
- marking/routes.py
- ho
- writing-beats/SKILL.md
- loop-me/SKILL.md
- Reference
- Menejer hisobotlari — `/api/v1/analytics`
- Sections
- supervisor.py
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- Jonli ulanish (realtime)
- CustomerCompanyLink
- migrate.py
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- verify_access_token
- fill_for
- VersionService
- json
- effective_tenant_id
- mx-soft-distr
- run_async_migrations
- answer_html
- settings.py
- render_guide
- category.py
- Asosiy kassir — qaytarish va chekni bekor qilish
- _cashier_1c_id
- 2.6 STOCK — qoldiq
- sqlalchemy
- sale/services.py
- 3. B yo'nalish — MXSell → 1C (operatsiyalar)
- Filial chek shabloni — «Hammaga yuklash»
- k6f2c0d5e7a8_stock_history_any_increase.py
- _cashier_name
- Savatdan o'chirilganlar

## God Nodes (most connected - your core abstractions)
1. `User` - 351 edges
2. `tn` - 127 edges
3. `_redirect()` - 116 edges
4. `UserType` - 102 edges
5. `Base` - 77 edges
6. `is_superadmin()` - 72 edges
7. `Product` - 68 edges
8. `is_superadmin()` - 66 edges
9. `can_write()` - 65 edges
10. `Sale` - 64 edges

## Surprising Connections (you probably didn't know these)
- `Omborchi va IKPU (MXIK) kodi — 2026-10-05` --references--> `can_edit_mxik()`  [INFERRED]
  docs/RETAIL_ADMIN_ROLES.md → apps/retail_admin/di.py
- `Tashkiliy tuzilma` --references--> `name()`  [INFERRED]
  docs/DATABASE_MAP.md → apps/retail_admin/routes.py
- `Manba — Excel shabloni (`docs/shablon.xlsx`)` --references--> `name()`  [INFERRED]
  docs/MXIK_IMPORT.md → apps/retail_admin/routes.py
- `Why shoehorn?` --references--> `as()`  [INFERRED]
  .agents/skills/migrate-to-shoehorn/SKILL.md → static/vendor/chart.umd.min.js
- `Workflow` --references--> `as()`  [INFERRED]
  .agents/skills/migrate-to-shoehorn/SKILL.md → static/vendor/chart.umd.min.js

## Import Cycles
- None detected.

## Communities (235 total, 68 thin omitted)

### Community 0 - "user/di.py"
Cohesion: 0.12
Nodes (20): Branch, _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch(), account_block_reason() (+12 more)

### Community 1 - "User"
Cohesion: 0.06
Nodes (86): remember(), barcode_cache_key(), can_edit_mxik(), can_write(), ai_ask(), api_docs_ai_settings(), api_logs_clear(), app_create() (+78 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (70): 2.15 Qoldiq analizi — `POST /api/v1/stock-analysis/`, ai(), at(), average(), b(), beforeDraw(), beforeLayout(), beforeUpdate() (+62 more)

### Community 3 - "main"
Cohesion: 0.16
Nodes (15): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes, columns() (+7 more)

### Community 4 - "User"
Cohesion: 0.08
Nodes (37): company_branch_ids(), _own_branch_or_fallback(), scope_by_branch(), PosStation, _branch_names(), can_shift(), _check_branch(), _claim() (+29 more)

### Community 5 - "Request"
Cohesion: 0.07
Nodes (62): catalog_for(), guides_info(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page(), api_docs_category() (+54 more)

### Community 6 - "sync/services.py"
Cohesion: 0.04
Nodes (77): _apply_branch_fiscal(), _apply_inventory_audits(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), apply_stock_transfer(), warehouse_of(), _apply_write_offs() (+69 more)

### Community 7 - "app.py"
Cohesion: 0.04
Nodes (40): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+32 more)

### Community 8 - "sync/routes.py"
Cohesion: 0.05
Nodes (41): explain(), explain_sync_error(), translate_fragment(), scope_warehouses(), user_branch_id(), visible_price_cond(), visible_product_ids(), SaleCancelResponse (+33 more)

### Community 9 - "branch_data/routes.py"
Cohesion: 0.15
Nodes (20): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+12 more)

### Community 11 - "os"
Cohesion: 0.09
Nodes (19): _read_env(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest() (+11 more)

### Community 12 - "typing"
Cohesion: 0.09
Nodes (12): _build_db_map(), ResetAudit, _ext(), Base, Location, Brand, Price, AiAudit (+4 more)

### Community 13 - "notification/routes.py"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 14 - "l"
Cohesion: 0.07
Nodes (31): Ae(), Bn(), buildTicks(), _calculateBarIndexPixels(), _calculateBarValuePixels(), getBasePixel(), getLabelAndValue(), getLabelForValue() (+23 more)

### Community 15 - "company/routes.py"
Cohesion: 0.14
Nodes (17): Company, SecurityKey, create_company(), create_security_key(), delete_company(), delete_security_key(), get_company(), get_security_key() (+9 more)

### Community 16 - "is_superadmin"
Cohesion: 0.04
Nodes (60): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+52 more)

### Community 17 - "_cid"
Cohesion: 0.07
Nodes (22): resolve_config(), api_docs_ai_ask(), api_docs_ai_status(), api_docs_ai_test(), _cashboxes_in_scope(), _cid(), _company_branch_ids_subq(), _company_user_ids_subq() (+14 more)

### Community 18 - "errors.py"
Cohesion: 0.13
Nodes (13): _envelope(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error(), _request_id() (+5 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (25): addBox(), beforeDatasetDraw(), beforeDatasetsDraw(), configure(), d(), Di(), es(), generateLabels() (+17 more)

### Community 20 - "user/schemas.py"
Cohesion: 0.09
Nodes (19): BranchBase, BranchCreate, BranchFiscalFields, BranchResponse, BranchUpdate, CompanyBase, CompanyCreate, CompanyResponse (+11 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 23 - "product_history.py"
Cohesion: 0.09
Nodes (20): CartRemoval, ScaleSlot, _between(), _cart_query(), _count(), counts(), csv_table(), _dec() (+12 more)

### Community 25 - "stock_analysis/routes.py"
Cohesion: 0.06
Nodes (29): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), role_value() (+21 more)

### Community 26 - "re"
Cohesion: 0.19
Nodes (5): ai_query(), AIQueryRequest, _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 27 - "station/schemas.py"
Cohesion: 0.07
Nodes (29): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+21 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.10
Nodes (20): export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir(), _env_num() (+12 more)

### Community 29 - "tenancy.py"
Cohesion: 0.04
Nodes (50): text(), _default_engine_url(), _alembic_config_for(), alembic_head(), apply_indexes(), concurrent_index_statement(), ControlUser, create_database_if_missing() (+42 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.10
Nodes (27): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), company_for() (+19 more)

### Community 31 - "suggest.py"
Cohesion: 0.10
Nodes (22): is_real_gtin(), MxikCode, _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query() (+14 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 34 - "s"
Cohesion: 0.05
Nodes (21): ao(), bo, co(), da(), determineDataLimits(), Do(), getRange(), H() (+13 more)

### Community 35 - "sale/routes.py"
Cohesion: 0.04
Nodes (51): scope_returns(), scope_sales(), Cashbox, FiscalStatus, PaymentStatus, SaleReturn, _attach_returned(), cancel_sale_endpoint() (+43 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "a"
Cohesion: 0.10
Nodes (23): a(), aa(), afterDatasetsUpdate(), afterUpdate(), draw(), Ee(), fo(), ki() (+15 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "warehouse/routes.py"
Cohesion: 0.08
Nodes (33): scope_by_warehouse(), visible_warehouse_ids(), Warehouse, _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse(), delete_warehouse() (+25 more)

### Community 40 - "api_docs.py"
Cohesion: 0.11
Nodes (26): Body, build_catalog(), _build_op(), Catalog, Category, _core(), _deref(), _desc() (+18 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "Ba"
Cohesion: 0.14
Nodes (10): afterDraw(), afterEvent(), afterInit(), Ba, Bi(), Ci(), Fi(), f() (+2 more)

### Community 43 - "mobile_routes.py"
Cohesion: 0.16
Nodes (18): CustomerOrderItem, add_employee(), add_supplier(), admin_assign_delivery(), create_order(), DeliveryAssign, DeliveryLocationUpdate, DeliveryStatusUpdate (+10 more)

### Community 44 - "Sale"
Cohesion: 0.14
Nodes (25): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+17 more)

### Community 45 - "sms_providers.py"
Cohesion: 0.19
Nodes (5): get_provider(), LogProvider, provider_configured(), SmsProvider, XabarchiProvider

### Community 46 - "branch/reset.py"
Cohesion: 0.09
Nodes (15): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+7 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "tenant_middleware.py"
Cohesion: 0.19
Nodes (7): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, decode_token(), reset_current_tenant(), set_current_tenant()

### Community 49 - "restock.py"
Cohesion: 0.14
Nodes (14): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), list_dumps() (+6 more)

### Community 50 - ".isHorizontal"
Cohesion: 0.09
Nodes (13): ca, ea(), fa(), ga(), ia(), io(), ma(), na() (+5 more)

### Community 52 - "station/service.py"
Cohesion: 0.15
Nodes (14): ReturnPayment, _box_key(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), _merge_cashboxes(), _public_cashboxes(), shift_window() (+6 more)

### Community 53 - "user/routes.py"
Cohesion: 0.08
Nodes (34): authenticate(), _build_cache_data(), create_access_token(), create_jwt_tokens(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache() (+26 more)

### Community 54 - "asyncio"
Cohesion: 0.09
Nodes (22): extract_sale_movements(), dump_tenant_database(), find_tool(), install_status(), _run(), start_background_install(), tool_env(), tools_present() (+14 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "AsyncSession"
Cohesion: 0.25
Nodes (15): CustomerOrder, admin_accounts(), admin_deliveries(), cancel_order(), companies(), _courier(), delivery_location(), delivery_status() (+7 more)

### Community 57 - "n"
Cohesion: 0.06
Nodes (16): Be(), ei(), fn(), g(), gn(), je(), g(), n() (+8 more)

### Community 58 - "current_tenant_id"
Cohesion: 0.10
Nodes (16): after_delete_cleanup(), _company_db(), invalidate_user_caches(), invalidate_branch_sessions(), invalidate_user_session(), cache_delete(), current_tenant_id(), Admin panel (+8 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "product/schemas.py"
Cohesion: 0.13
Nodes (15): BarcodeCreate, BrandBase, BrandCreate, BrandResponse, BrandUpdate, CategoryBase, CategoryCreate, CategoryResponse (+7 more)

### Community 61 - "shift_reports.py"
Cohesion: 0.14
Nodes (16): Payment, SaleStatus, ShiftReport, compute(), create(), _d(), day_window(), _extra_fields() (+8 more)

### Community 62 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 63 - "receipt_template/routes.py"
Cohesion: 0.16
Nodes (10): BranchReceiptTemplate, branch_template_history(), get_branch_template(), _newest(), _out(), publish_branch_template(), _resolve_branch(), ReceiptTemplateIn (+2 more)

### Community 64 - "name"
Cohesion: 0.15
Nodes (19): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+11 more)

### Community 65 - "clamp_limit"
Cohesion: 0.11
Nodes (17): authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations(), unified_websocket_handler() (+9 more)

### Community 66 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (12): WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse (+4 more)

### Community 67 - "fill.py"
Cohesion: 0.13
Nodes (12): apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan (+4 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.15
Nodes (13): _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult, invalidate_count() (+5 more)

### Community 69 - "AppService"
Cohesion: 0.17
Nodes (4): admin_get_app(), admin_get_apps(), AppService, file_exists()

### Community 70 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.18
Nodes (8): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 4. Muhit sozlamalari (.env), 5. Monitoring va qayta yuborish, 6. Ishga tushirish tartibi, 7. 1C jamoasi uchun tekshiruv ro'yxati, MXSell Retail ↔ 1C integratsiya API

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "LoginTaken"
Cohesion: 0.14
Nodes (12): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+4 more)

### Community 74 - "product/routes.py"
Cohesion: 0.05
Nodes (66): _assigned_or(), assigned_warehouse_ids(), bind_company(), check_company_field(), company_ok(), company_product_ids(), company_user_ids(), is_superadmin() (+58 more)

### Community 75 - "search_mxik"
Cohesion: 0.32
Nodes (3): count_mxik(), search_mxik(), suggest_mxik()

### Community 76 - "product_export.py"
Cohesion: 0.18
Nodes (12): build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status(), _num() (+4 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 79 - "config/__init__.py"
Cohesion: 0.24
Nodes (5): accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff()

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "stock_analysis/service.py"
Cohesion: 0.11
Nodes (22): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+14 more)

### Community 82 - "low_stock/service.py"
Cohesion: 0.15
Nodes (12): BranchSetting, normalize_low_stock(), build_workbook(), _when(), branch_warehouses(), compute(), _f(), load_thresholds() (+4 more)

### Community 83 - "UserRepository"
Cohesion: 0.09
Nodes (15): UserRepository, admin_get_user(), admin_get_users(), admin_update_user(), get_me(), clear_data(), AuthService, _hash_password() (+7 more)

### Community 84 - "sn"
Cohesion: 0.09
Nodes (6): addElements(), en, kn(), ln(), qn(), sn

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "branch_setting/routes.py"
Cohesion: 0.16
Nodes (11): branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting(), BranchSettingIn (+3 more)

### Community 87 - "mobile_service.py"
Cohesion: 0.15
Nodes (11): CustomerAccount, CustomerOtp, CustomerSupplier, account_tokens(), ensure_account_and_link(), normalize_phone(), request_code(), _send_sms() (+3 more)

### Community 88 - "routers/auth.py"
Cohesion: 0.10
Nodes (14): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+6 more)

### Community 89 - "xt"
Cohesion: 0.11
Nodes (5): an(), as(), on, ts(), xt

### Community 90 - "mxik/routes.py"
Cohesion: 0.14
Nodes (10): fill_products(), import_mxik(), MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult (+2 more)

### Community 91 - "ActivityService"
Cohesion: 0.26
Nodes (3): get_activities(), ActivityService, JsonDB

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.12
Nodes (17): 1. Umumiy manzara, 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash (+9 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "UserType"
Cohesion: 0.19
Nodes (11): UserType, UserCreate, UserUpdate, create_user(), delete_user(), get_user(), list_users(), require_admin_or_manager() (+3 more)

### Community 95 - "sync/worker.py"
Cohesion: 0.27
Nodes (7): _config(), _mark_entity_synced(), process_pending_once(), one(), _process_tenant_once(), start_sync_worker(), sync_worker_loop()

### Community 96 - "2. Jadvallar ro'yxati"
Cohesion: 0.20
Nodes (8): 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), Katalog, Mijozlar, Qoldiq, Savdo, Tashkiliy tuzilma, Xizmat jadvallari

### Community 97 - "alembic_version/routes.py"
Cohesion: 0.17
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.15
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "AppRepository"
Cohesion: 0.10
Nodes (11): AppRepository, CategoryRepository, VersionRepository, admin_dashboard(), get_categories(), get_stats(), CategoryService, DashboardService (+3 more)

### Community 101 - "pydantic"
Cohesion: 0.13
Nodes (8): AppCreate, AppUpdate, VersionCreate, VersionUpdate, DeviceBase, DeviceCreate, DeviceResponse, DeviceUpdate

### Community 102 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 103 - "autofill.py"
Cohesion: 0.16
Nodes (11): _after_commit(), _collect(), _discard(), fill_later(), install(), schedule_sweep(), _tenant_of(), _track() (+3 more)

### Community 104 - "Steps"
Cohesion: 0.15
Nodes (12): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+4 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "dataclasses"
Cohesion: 0.15
Nodes (6): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms()

### Community 107 - "api_log/service.py"
Cohesion: 0.12
Nodes (20): _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled(), fetch() (+12 more)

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
Nodes (12): bs(), cs, ct(), ge(), hs, is(), ks(), ms() (+4 more)

### Community 114 - "bridge/routes.py"
Cohesion: 0.27
Nodes (8): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), cache_set()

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
Cohesion: 0.21
Nodes (4): ce(), de, dt(), he()

### Community 119 - "FastAPI"
Cohesion: 0.08
Nodes (33): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), admin_create_app(), admin_delete_app(), admin_toggle_publish(), admin_update_app(), _check_app_access() (+25 more)

### Community 120 - "low_stock/routes.py"
Cohesion: 0.14
Nodes (19): export_filename(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock(), get_thresholds(), list_low_stock() (+11 more)

### Community 122 - "customer/routes.py"
Cohesion: 0.07
Nodes (27): CustomerTransactionType, _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_transaction(), create_customer_via_1c(), delete_customer() (+19 more)

### Community 124 - "list_sales"
Cohesion: 0.19
Nodes (7): _debt_exists(), _filter_sales(), list_sales(), _naive(), sales_summary(), filtered(), mine()

### Community 125 - "emitter.py"
Cohesion: 0.21
Nodes (7): PromotionCategory, _collect(), _discard(), _emit(), install(), _on_execute(), _tenant_of()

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

### Community 134 - "diagnostics.py"
Cohesion: 0.11
Nodes (27): _ensure_on(), ensure_search_indexes(), _run_logged(), schedule(), Check, check_api_log(), check_background(), check_control_db() (+19 more)

### Community 135 - "sqlalchemy_ext_asyncio"
Cohesion: 0.13
Nodes (10): backfill_all(), backfill_session(), _canon(), count_choices(), remember_in(), _rows(), _run_backfill_logged(), schedule_backfill() (+2 more)

### Community 136 - "scope"
Cohesion: 0.25
Nodes (7): sales_agg(), scope(), API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 137 - "promotion/schemas.py"
Cohesion: 0.07
Nodes (21): DiscountType, PromotionKind, PromotionScope, dec(), money(), normalize_days(), normalize_kind(), normalize_scope() (+13 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "user_detail"
Cohesion: 0.09
Nodes (11): role_access(), _branch_names_for_prices(), _managers_for(), _products_export_data(), role_order(), user_detail(), _user_warehouse_links(), _uw_view() (+3 more)

### Community 141 - "realtime/routes.py"
Cohesion: 0.08
Nodes (16): _id_key(), last_id(), _memory_id(), _memory_put(), since(), stream_key(), subscribe_local(), unsubscribe_local() (+8 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (35): clean_overrides(), _admin_display_name(), analysis_template(), analysis_upload(), _back_to_products(), _billing_snapshot(), _company_choices(), _CompanyOption (+27 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "trace"
Cohesion: 0.21
Nodes (9): _mentions(), _name(), _q(), trace(), day(), flag(), pseudo(), sale_bits() (+1 more)

### Community 147 - "marking/routes.py"
Cohesion: 0.12
Nodes (12): scope_by_product(), ASLBelgisiService, MarkingCode, MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write() (+4 more)

### Community 150 - "ho"
Cohesion: 0.10
Nodes (7): _generate(), _getTimestampsForTable(), ho(), init(), nt(), rn(), Vo()

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "Menejer hisobotlari — `/api/v1/analytics`"
Cohesion: 0.20
Nodes (7): Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, API, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 156 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 157 - "supervisor.py"
Cohesion: 0.21
Nodes (5): verify_supervisor_grant(), approver_id(), approver_name(), read_grant(), use_grant()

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

### Community 163 - "CustomerCompanyLink"
Cohesion: 0.36
Nodes (5): CustomerCompanyLink, _company_role(), list_employees(), remove_employee(), remove_supplier()

### Community 164 - "migrate.py"
Cohesion: 0.24
Nodes (7): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), tenant_engine()

### Community 169 - "verify_access_token"
Cohesion: 0.25
Nodes (6): admin_account_update(), AdminAccountUpdate, ProfileUpdate, _superadmin(), update_me(), verify_access_token()

### Community 170 - "fill_for"
Cohesion: 0.14
Nodes (11): fill_for(), fill_in_session(), _run(), sweep_all(), Admin panel, API, Avtomatik to'ldirish (`apps/mxik/autofill.py`), Manba — Excel shabloni (`docs/shablon.xlsx`) (+3 more)

### Community 171 - "VersionService"
Cohesion: 0.12
Nodes (5): admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), VersionService

### Community 172 - "json"
Cohesion: 0.15
Nodes (14): publish(), ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries() (+6 more)

### Community 173 - "effective_tenant_id"
Cohesion: 0.25
Nodes (3): diagnostics_json(), get_control_session(), effective_tenant_id()

### Community 195 - "run_async_migrations"
Cohesion: 0.33
Nodes (3): do_run_migrations(), run_async_migrations(), run_migrations_online()

### Community 196 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 199 - "render_guide"
Cohesion: 0.33
Nodes (4): Guide, _guide_title(), render_guide(), _walk()

### Community 203 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 204 - "sqlalchemy"
Cohesion: 0.02
Nodes (56): upgrade(), downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade() (+48 more)

### Community 206 - "sale/services.py"
Cohesion: 0.05
Nodes (43): Customer, CustomerBalance, CustomerTransaction, accept_order(), apply_customer_balance(), SaleRevision, PaymentCreate, SaleCreate (+35 more)

### Community 207 - "3. B yo'nalish — MXSell → 1C (operatsiyalar)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 208 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 209 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 218 - "Savatdan o'chirilganlar"
Cohesion: 0.40
Nodes (4): API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1847 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **68 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `cart_removal/routes.py`, `User`, `3. B yo'nalish — MXSell → 1C (operatsiyalar)`, `retail_admin/routes.py`, `Savatdan o'chirilganlar`?**
  _High betweenness centrality (0.181) - this node is a cross-community bridge._
- **Are the 294 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 294 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `user/di.py` be split into smaller, more focused modules?**
  _Cohesion score 0.11861861861861862 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `chart.umd.min.js` to `scope`, `Savatdan o'chirilganlar`?**
  _High betweenness centrality (0.177) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.060154450616447634 - nodes in this community are weakly interconnected._
- **Why does `API` connect `Savatdan o'chirilganlar` to `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.171) - this node is a cross-community bridge._