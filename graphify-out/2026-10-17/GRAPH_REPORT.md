# Graph Report - MXSellBackend  (2026-10-17)

## Corpus Check
- 384 files · ~359,053 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 13 file(s) not represented in the graph (top: (none) 9, .ini 1, .mako 1)

## Summary
- 4501 nodes · 13344 edges · 226 communities (155 shown, 71 thin omitted)
- Extraction: 91% EXTRACTED · 9% INFERRED · 0% AMBIGUOUS · INFERRED: 1189 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `401b5e6d`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- sqlalchemy
- User
- bridge/routes.py
- Tenant
- station/routes.py
- Request
- stock_analysis/routes.py
- app.py
- sale/services.py
- company/routes.py
- sale/routes.py
- os
- product/routes.py
- clamp_limit
- customer/routes.py
- is_superadmin
- tenant_session
- warehouse/routes.py
- tenancy.py
- SyncQueue
- notification/routes.py
- fiscal/routes.py
- company_ok
- rows
- retail_admin/routes.py
- AppRepository
- station/schemas.py
- minio_storage.py
- sync/routes.py
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- User
- trace
- app_version/routes.py
- sync/services.py
- Issue tracker: GitHub
- errors.py
- _norm_code
- label_request/routes.py
- low_stock/routes.py
- _get_branch
- main
- db_setup.py
- stock_analysis/service.py
- Triage
- analytics/service.py
- api_log/service.py
- ensure_control_schema
- no_barcode.py
- diagnostics.py
- retail_admin/di.py
- reset_company
- teach/SKILL.md
- build_catalog
- marking/routes.py
- user/routes.py
- Process
- json
- shift_reports.py
- error_response
- VersionRepository
- name
- render_guide
- autofill.py
- fill.py
- mxik/service.py
- fastapi
- working_session_tracking/routes.py
- API Endpoint'lar
- Codebase Design
- AlembicVersion
- re
- api_docs.py
- product_export.py
- During the session
- analytics/routes.py
- station/service.py
- HTML Report Format
- location/routes.py
- UserRepository
- routers/auth.py
- promotion/schemas.py
- template.sh
- indexes.py
- get_control_session
- Multi-tenant: har kompaniyaga alohida baza
- _shift_stock
- branch/routes.py
- user/di.py
- Ma'lumotlar ombori xaritasi
- Ask Matt
- authentication.py
- pg_tools.py
- restock.py
- LoginTaken
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- user/schemas.py
- Process
- analytics/schemas.py
- category.py
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_logs_page
- C2Manager
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- JsonDB
- MXSell Retail ↔ 1C integratsiya API
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- typing
- asyncio
- current_tenant_id
- _perform_import
- Op
- Migrate to Shoehorn
- translit.py
- UserType
- user/jwt_handler.py
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- branch/reset.py
- AsyncSession
- MxikChoice
- migrate.py
- models/app.py
- <Questionnaire title>
- writing-shape/SKILL.md
- list_cart_removals
- exp.py
- summary
- Process
- 3. B yo'nalish — MXSell → 1C (operatsiyalar)
- Jonli ulanish (realtime)
- settings.py
- Qoldiq analizi (admin panel)
- Sections
- writing-beats/SKILL.md
- tenant_middleware.py
- loop-me/SKILL.md
- Reference
- use_grant
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- cashier_may_cancel
- SaleCancelError
- run_async_migrations
- mx-soft-distr
- 2.6 STOCK — qoldiq
- realtime_ws
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- Filial chek shabloni — «Hammaga yuklash»
- realtime_events
- analysis_trace_page
- process_pending_once
- PromotionCategory
- csv_table
- _apply_branch_fiscal
- _ext_via_sale
- SaleCreate
- ReturnCreate

## God Nodes (most connected - your core abstractions)
1. `User` - 333 edges
2. `UserType` - 97 edges
3. `_redirect()` - 96 edges
4. `Base` - 74 edges
5. `Product` - 67 edges
6. `is_superadmin()` - 66 edges
7. `Sale` - 62 edges
8. `clamp_limit()` - 61 edges
9. `can_write()` - 60 edges
10. `_render()` - 57 edges

## Surprising Connections (you probably didn't know these)
- `Tashkiliy tuzilma` --references--> `name()`  [INFERRED]
  docs/DATABASE_MAP.md → apps/retail_admin/routes.py
- `Manba — Excel shabloni (`docs/shablon.xlsx`)` --references--> `name()`  [INFERRED]
  docs/MXIK_IMPORT.md → apps/retail_admin/routes.py
- `1C dan API orqali (faylsiz)` --references--> `name()`  [INFERRED]
  docs/QOLDIQ_ANALIZ.md → apps/retail_admin/routes.py
- `Kompaniyalar va Filiallar sahifalari — 2026-10-06` --references--> `_company_db()`  [INFERRED]
  docs/MULTI_TENANT.md → apps/retail_admin/routes.py
- `Admin panel` --references--> `cached_tenants()`  [INFERRED]
  docs/MULTI_TENANT.md → config/tenancy.py

## Import Cycles
- None detected.

## Communities (226 total, 71 thin omitted)

### Community 0 - "sqlalchemy"
Cohesion: 0.02
Nodes (51): upgrade(), downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade() (+43 more)

### Community 1 - "User"
Cohesion: 0.07
Nodes (73): backfill_session(), remember(), can_write(), _admin_display_name(), analysis_upload(), api_logs_clear(), app_create(), app_delete() (+65 more)

### Community 2 - "bridge/routes.py"
Cohesion: 0.19
Nodes (9): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), cache_get() (+1 more)

### Community 3 - "Tenant"
Cohesion: 0.08
Nodes (22): Config, _alembic_config(), _alembic_config_for(), alembic_head(), apply_indexes(), concurrent_index_statement(), create_tenant(), _engine_for() (+14 more)

### Community 4 - "station/routes.py"
Cohesion: 0.10
Nodes (18): company_branch_ids(), scope_by_branch(), _branch_names(), can_shift(), _check_branch(), create_station(), delete_station(), is_main_cashier() (+10 more)

### Community 5 - "Request"
Cohesion: 0.11
Nodes (46): guides_info(), ai_page(), analysis_detail(), analysis_page(), api_docs_category(), api_docs_guide(), api_docs_page(), apps_page() (+38 more)

### Community 6 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (16): StockAnalysis, _by_external(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses(), list_stock_analysis_rows() (+8 more)

### Community 7 - "app.py"
Cohesion: 0.06
Nodes (20): CORSAnyOriginMiddleware, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), lifespan(), redirect_root(), _retail_admin_forbidden(), _retail_admin_login_redirect() (+12 more)

### Community 8 - "sale/services.py"
Cohesion: 0.07
Nodes (39): _sale_field(), CustomerTransaction, _returns_query(), Cashbox, Payment, PaymentStatus, PaymentType, ReturnPayment (+31 more)

### Community 9 - "company/routes.py"
Cohesion: 0.13
Nodes (13): BranchBase, BranchFiscalFields, BranchResponse, CompanyBase, CompanyCreate, CompanyResponse, CompanyUpdate, CompanyWithBranchesResponse (+5 more)

### Community 10 - "sale/routes.py"
Cohesion: 0.07
Nodes (35): scope_sales(), delete_customer(), get_customer(), list_customer_sales(), list_customer_transactions(), list_customers(), _attach_returned(), cancel_sale_endpoint() (+27 more)

### Community 11 - "os"
Cohesion: 0.09
Nodes (18): _read_env(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest() (+10 more)

### Community 12 - "product/routes.py"
Cohesion: 0.06
Nodes (52): check_company_field(), price_row_visible(), scope_products(), Brand, Category, Product, ProductBarcode, add_barcode() (+44 more)

### Community 13 - "clamp_limit"
Cohesion: 0.10
Nodes (15): list_desktop_app_versions(), count_mxik(), fill_products(), import_mxik(), search_mxik(), suggest_mxik(), MxikCodeOut, MxikFillAmbiguous (+7 more)

### Community 14 - "customer/routes.py"
Cohesion: 0.04
Nodes (39): CustomerTransactionType, _tx_balance_delta(), CustomerBalanceResponse, CustomerBase, CustomerCreate, CustomerResponse, CustomerTransactionCreate, CustomerTransactionResponse (+31 more)

### Community 15 - "is_superadmin"
Cohesion: 0.07
Nodes (21): ResetAudit, is_superadmin(), api_docs_token(), _company_choices(), _CompanyOption, _desktop_app(), _desktop_back(), _desktop_file() (+13 more)

### Community 16 - "tenant_session"
Cohesion: 0.08
Nodes (21): backup_available(), dump_tenant_database(), branch_create(), branch_reset_apply(), branch_reset_page(), company_delete_apply(), _company_delete_guard(), company_delete_page() (+13 more)

### Community 17 - "warehouse/routes.py"
Cohesion: 0.08
Nodes (29): MovementType, Stock, StockMovement, _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse(), make_main() (+21 more)

### Community 18 - "tenancy.py"
Cohesion: 0.06
Nodes (39): after_delete_cleanup(), sweep_all(), backfill_all(), text(), ensure_scale_indexes(), claim_login(), control_session(), ControlBase (+31 more)

### Community 19 - "SyncQueue"
Cohesion: 0.08
Nodes (18): Customer, CustomerBalance, _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_transaction(), create_customer_via_1c() (+10 more)

### Community 20 - "notification/routes.py"
Cohesion: 0.10
Nodes (29): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+21 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (23): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+15 more)

### Community 22 - "company_ok"
Cohesion: 0.16
Nodes (16): company_ok(), company_product_ids(), scope_promotion_refs(), Promotion, PromotionProduct, create_promotion(), delete_promotion(), get_promotion() (+8 more)

### Community 23 - "rows"
Cohesion: 0.16
Nodes (10): _count(), counts(), _dec(), _fmt_money(), _fmt_qty(), _query_for(), rows(), _sales_query() (+2 more)

### Community 25 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (42): AIQueryRequest, resolve_config(), role_access(), ai_ask(), analysis_template(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status() (+34 more)

### Community 26 - "AppRepository"
Cohesion: 0.13
Nodes (9): AppRepository, CategoryRepository, admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), get_categories(), CategoryService (+1 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.07
Nodes (29): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+21 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.10
Nodes (17): export_data(), import_data(), serve_upload(), delete_all(), delete_prefix(), download_to_dir(), _env_num(), _get_client() (+9 more)

### Community 29 - "sync/routes.py"
Cohesion: 0.07
Nodes (28): explain_sync_error(), ack_no_barcode(), correct_from_1c(), delete_from_1c(), _doc_ids_suffix(), get_catalog(), _scoped(), list_no_barcode() (+20 more)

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

### Community 34 - "User"
Cohesion: 0.09
Nodes (23): _cashier_1c_id(), _cashier_name(), _assigned_or(), assigned_warehouse_ids(), _own_branch_or_fallback(), scope_by_warehouse(), scope_prices(), scope_returns() (+15 more)

### Community 35 - "trace"
Cohesion: 0.16
Nodes (10): SaleRevision, _mentions(), _name(), _q(), trace(), day(), flag(), pseudo() (+2 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "sync/services.py"
Cohesion: 0.07
Nodes (37): apply_from_1c(), apply_scale_slots(), _apply_stock_snapshots(), correct_inventory_audits(), _correct_outgoing(), correct_supplier_returns(), correct_write_offs(), _delete_outgoing() (+29 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "errors.py"
Cohesion: 0.11
Nodes (15): _envelope(), explain(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error() (+7 more)

### Community 40 - "_norm_code"
Cohesion: 0.08
Nodes (23): PaymentCreate, apply_stock_transfer(), warehouse_of(), _arr(), attach_barcodes(), _clean_barcodes(), _dec_or_none(), detach_barcodes_outside() (+15 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "low_stock/routes.py"
Cohesion: 0.08
Nodes (32): Branch, BranchSetting, normalize_low_stock(), build_workbook(), export_filename(), _when(), _branch(), _can_read() (+24 more)

### Community 43 - "_get_branch"
Cohesion: 0.17
Nodes (16): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+8 more)

### Community 44 - "main"
Cohesion: 0.27
Nodes (10): _default_engine_url(), tenant_db_name(), columns(), copy_table(), main(), _pg(), reset_sequences(), table_exists() (+2 more)

### Community 45 - "db_setup.py"
Cohesion: 0.12
Nodes (19): DBSettings, setup_save(), setup_test(), setup_test_current(), bind_default_engine(), create_all_tables(), apply_and_reconnect(), build_db_url() (+11 more)

### Community 46 - "stock_analysis/service.py"
Cohesion: 0.10
Nodes (23): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+15 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (28): Bad agent brief, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement), Good agent brief (PR) (+20 more)

### Community 48 - "analytics/service.py"
Cohesion: 0.24
Nodes (19): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+11 more)

### Community 49 - "api_log/service.py"
Cohesion: 0.11
Nodes (20): _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled(), fetch() (+12 more)

### Community 50 - "ensure_control_schema"
Cohesion: 0.40
Nodes (3): ensure_control_schema(), _apply(), migration_lock()

### Community 51 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 52 - "diagnostics.py"
Cohesion: 0.12
Nodes (26): last_id(), Check, check_api_log(), check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins() (+18 more)

### Community 53 - "retail_admin/di.py"
Cohesion: 0.10
Nodes (13): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_edit_mxik(), can_view(), get_admin_user() (+5 more)

### Community 54 - "reset_company"
Cohesion: 0.17
Nodes (8): after_reset_cleanup(), _audit_counts(), CompanyResetPreview, normalize_scopes(), preview_company_reset(), count(), reset_company(), _restart_sequences()

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "build_catalog"
Cohesion: 0.22
Nodes (7): search_terms(), build_catalog(), Catalog, catalog_for(), Category, Section, slugify()

### Community 57 - "marking/routes.py"
Cohesion: 0.12
Nodes (12): scope_by_product(), ASLBelgisiService, MarkingCode, MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write() (+4 more)

### Community 58 - "user/routes.py"
Cohesion: 0.15
Nodes (15): ActivityService, create_jwt_tokens(), control_user_to_user(), create_supervisor_grant(), UserStatus, authenticate_any(), get_user_profile(), login() (+7 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "json"
Cohesion: 0.07
Nodes (27): branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting(), BranchSettingIn (+19 more)

### Community 61 - "shift_reports.py"
Cohesion: 0.16
Nodes (13): ShiftReport, compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut() (+5 more)

### Community 62 - "error_response"
Cohesion: 0.17
Nodes (14): admin_create_app(), admin_update_app(), admin_create_version(), admin_delete_version(), admin_update_version(), _check_app_access(), _update_profile_impl(), upload_apk() (+6 more)

### Community 63 - "VersionRepository"
Cohesion: 0.09
Nodes (7): VersionRepository, admin_dashboard(), get_stats(), DashboardService, StatsService, VersionService, MinioJsonDB

### Community 64 - "name"
Cohesion: 0.13
Nodes (20): _on_execute(), name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}` (+12 more)

### Community 65 - "render_guide"
Cohesion: 0.12
Nodes (10): answer_html(), Guide, _guide_title(), md(), render_guide(), _walk(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan) (+2 more)

### Community 66 - "autofill.py"
Cohesion: 0.11
Nodes (15): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+7 more)

### Community 67 - "fill.py"
Cohesion: 0.14
Nodes (11): apply_fill(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan, is_bad_mxik() (+3 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.15
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "fastapi"
Cohesion: 0.10
Nodes (20): admin_delete_app(), admin_get_app(), admin_get_apps(), admin_toggle_publish(), _check_app_access(), download_version(), get_app(), get_apps() (+12 more)

### Community 70 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (12): UserResponse, WorkingSession, create_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse (+4 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "AlembicVersion"
Cohesion: 0.22
Nodes (5): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions()

### Community 74 - "re"
Cohesion: 0.18
Nodes (8): ai_query(), _clean_sql(), LoggedAsyncClient, validate_sql(), _build_op(), _description_html(), _fallback_purpose(), _first_paragraph()

### Community 75 - "api_docs.py"
Cohesion: 0.20
Nodes (17): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+9 more)

### Community 76 - "product_export.py"
Cohesion: 0.16
Nodes (13): bad_mxik_reason(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status() (+5 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.25
Nodes (10): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+2 more)

### Community 79 - "station/service.py"
Cohesion: 0.14
Nodes (20): _q2(), PosStation, _claim(), list_stations(), _out(), _box_key(), _cashbox_rows(), _cashier_name() (+12 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "location/routes.py"
Cohesion: 0.14
Nodes (14): Location, batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations(), update_location() (+6 more)

### Community 82 - "UserRepository"
Cohesion: 0.08
Nodes (20): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), UserRepository, admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users() (+12 more)

### Community 83 - "routers/auth.py"
Cohesion: 0.11
Nodes (13): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+5 more)

### Community 84 - "promotion/schemas.py"
Cohesion: 0.07
Nodes (20): DiscountType, PromotionKind, PromotionScope, dec(), money(), normalize_days(), normalize_kind(), normalize_scope() (+12 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "indexes.py"
Cohesion: 0.31
Nodes (5): Behavioral, not procedural, _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 87 - "get_control_session"
Cohesion: 0.15
Nodes (5): get_control_session(), _TenantSessionMaker, forget_tenant_engine(), tenant_engine_sync(), tenant_session_maker_sync()

### Community 88 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.29
Nodes (7): Admin panel, Env, Eski bazadan ko'chirish, Kompaniyalar va Filiallar sahifalari — 2026-10-06, Multi-tenant: har kompaniyaga alohida baza, So'rov qaysi bazaga boradi, Testlar

### Community 89 - "_shift_stock"
Cohesion: 0.09
Nodes (14): _apply_inventory_audits(), _apply_stock_documents(), _apply_write_offs(), correct_stocks(), delete_stock_documents(), delete_stock_transfers(), warehouse_id_of(), _inventory_counted() (+6 more)

### Community 90 - "branch/routes.py"
Cohesion: 0.15
Nodes (11): bind_company(), scope_company(), _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch() (+3 more)

### Community 91 - "user/di.py"
Cohesion: 0.06
Nodes (23): AlembicVersionCreate, AlembicVersionResponse, push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn, CartRemovalOut (+15 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.08
Nodes (25): 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish (+17 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "authentication.py"
Cohesion: 0.18
Nodes (14): authenticate(), _build_cache_data(), create_access_token(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache(), cache_set_multi() (+6 more)

### Community 95 - "pg_tools.py"
Cohesion: 0.18
Nodes (8): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), database_tools_status(), _get_pg_tool()

### Community 96 - "restock.py"
Cohesion: 0.14
Nodes (15): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+7 more)

### Community 97 - "LoginTaken"
Cohesion: 0.20
Nodes (7): LoginTaken, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar, Foydalanuvchiga ombor biriktirish (kassa qaysi omborda ishlaydi), Qoldiqni tuzatish — uch yo'l, Tarozi sloti (`scale_plu`), Tovarni tahrirlash

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.11
Nodes (13): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+5 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "user/schemas.py"
Cohesion: 0.14
Nodes (10): JwtTokenResponse, ManagerRead, RefreshTokenRequest, SupervisorVerifyRequest, SupervisorVerifyResponse, TokenResponse, UserBase, UserPartialUpdate (+2 more)

### Community 101 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

### Community 102 - "analytics/schemas.py"
Cohesion: 0.20
Nodes (14): Bucket, Delta, Money, OverviewResponse, Period, ProductRow, ProductsResponse, Recommendation (+6 more)

### Community 104 - "Steps"
Cohesion: 0.15
Nodes (12): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+4 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "dataclasses"
Cohesion: 0.11
Nodes (11): entities_for(), Entity, EntityExample, EntityKey, _k(), build_workbook(), export_filename(), ExportData (+3 more)

### Community 107 - "api_logs_page"
Cohesion: 0.12
Nodes (9): api_logs_page(), _company_db(), _login_slug(), _nav_tenants(), _username_candidates(), _username_suggestions(), _username_taken(), compute() (+1 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 114 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.15
Nodes (13): 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya (+5 more)

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.10
Nodes (20): cashier_name(), API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar, 1. Tizim qanday ishlaydi — bir qarashda (+12 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "typing"
Cohesion: 0.07
Nodes (14): _build_db_map(), _ext(), Base, CartRemoval, Company, SecurityKey, Price, ScaleSlot (+6 more)

### Community 119 - "asyncio"
Cohesion: 0.12
Nodes (14): export_database(), _upload_to_minio(), _do_upload(), _collect(), _discard(), _emit(), install(), _tenant_of() (+6 more)

### Community 120 - "current_tenant_id"
Cohesion: 0.18
Nodes (6): clean_overrides(), branch_restock_page(), tenants_page(), user_admin_access(), invalidate_user_session(), current_tenant_id()

### Community 121 - "_perform_import"
Cohesion: 0.36
Nodes (5): tool_env(), _ensure_backups_dir(), import_database(), import_database_by_password(), _perform_import()

### Community 123 - "Op"
Cohesion: 0.10
Nodes (8): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, API, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 125 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 126 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 128 - "UserType"
Cohesion: 0.07
Nodes (32): company_user_ids(), is_superadmin(), create_company(), create_security_key(), delete_company(), delete_security_key(), get_company(), get_security_key() (+24 more)

### Community 129 - "user/jwt_handler.py"
Cohesion: 0.33
Nodes (7): create_refresh_token(), _create_token(), decode_token(), verify_access_token(), verify_refresh_token(), verify_supervisor_grant(), read_grant()

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 133 - "branch/reset.py"
Cohesion: 0.14
Nodes (9): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+1 more)

### Community 134 - "AsyncSession"
Cohesion: 0.12
Nodes (16): close_station(), occupy_station(), open_station(), release_station(), shift_report_detail(), _station_for(), station_heartbeat(), station_reports() (+8 more)

### Community 135 - "MxikChoice"
Cohesion: 0.25
Nodes (5): _canon(), count_choices(), remember_in(), _rows(), MxikChoice

### Community 136 - "migrate.py"
Cohesion: 0.29
Nodes (7): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), tenant_engine()

### Community 137 - "models/app.py"
Cohesion: 0.27
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 141 - "list_cart_removals"
Cohesion: 0.28
Nodes (3): describe(), list_cart_removals(), _naive()

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "summary"
Cohesion: 0.13
Nodes (14): _between(), _cart_query(), _in_cond(), _moves_query(), _out_cond(), summary(), sales_agg(), scope() (+6 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 145 - "3. B yo'nalish — MXSell → 1C (operatsiyalar)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 147 - "Jonli ulanish (realtime)"
Cohesion: 0.22
Nodes (8): GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `negative_sale` — 2026-10-06, Oqim (Redis), So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`, WebSocket — `GET /api/v1/realtime/ws?token=<token>`

### Community 149 - "Qoldiq analizi (admin panel)"
Cohesion: 0.29
Nodes (6): 1C dan API orqali (faylsiz), Farqni izlash («Izlash»), Fayl, Natija sahifasi, Qoldiq analizi (admin panel), Solishtirish

### Community 150 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 152 - "tenant_middleware.py"
Cohesion: 0.16
Nodes (9): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, authenticate_websocket(), unified_websocket_handler(), is_jwt_token(), reset_current_tenant() (+1 more)

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 157 - "use_grant"
Cohesion: 0.33
Nodes (3): approver_id(), approver_name(), use_grant()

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

### Community 172 - "run_async_migrations"
Cohesion: 0.33
Nodes (3): do_run_migrations(), run_async_migrations(), run_migrations_online()

### Community 194 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 198 - "realtime_ws"
Cohesion: 0.24
Nodes (4): subscribe_local(), unsubscribe_local(), _authenticate(), realtime_ws()

### Community 209 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 211 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 215 - "process_pending_once"
Cohesion: 0.50
Nodes (3): _config(), process_pending_once(), one()

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1699 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **71 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `User` connect `User` to `UserType`, `User`, `bridge/routes.py`, `station/routes.py`, `AsyncSession`, `stock_analysis/routes.py`, `sale/services.py`, `company/routes.py`, `sale/routes.py`, `os`, `product/routes.py`, `list_cart_removals`, `customer/routes.py`, `clamp_limit`, `is_superadmin`, `tenant_session`, `warehouse/routes.py`, `notification/routes.py`, `fiscal/routes.py`, `company_ok`, `retail_admin/routes.py`, `sync/routes.py`, `trace`, `app_version/routes.py`, `sync/services.py`, `label_request/routes.py`, `low_stock/routes.py`, `retail_admin/di.py`, `marking/routes.py`, `user/routes.py`, `json`, `shift_reports.py`, `realtime_ws`, `working_session_tracking/routes.py`, `AlembicVersion`, `re`, `analytics/routes.py`, `station/service.py`, `location/routes.py`, `realtime_events`, `branch/routes.py`, `user/di.py`, `authentication.py`, `pg_tools.py`, `C2Manager`, `MXSell'dan ma'lumot olish — sodda qo'llanma`, `typing`, `asyncio`, `_perform_import`?**
  _High betweenness centrality (0.098) - this node is a cross-community bridge._
- **Are the 277 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 277 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `sqlalchemy` be split into smaller, more focused modules?**
  _Cohesion score 0.021784593935169048 - nodes in this community are weakly interconnected._
- **Why does `ReturnPayment` connect `sale/services.py` to `typing`, `station/service.py`?**
  _High betweenness centrality (0.018) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.06964152352501866 - nodes in this community are weakly interconnected._
- **Why does `Product` connect `product/routes.py` to `User`, `sale/services.py`, `customer/routes.py`, `warehouse/routes.py`, `fiscal/routes.py`, `company_ok`, `retail_admin/routes.py`, `sync/routes.py`, `User`, `trace`, `sync/services.py`, `low_stock/routes.py`, `stock_analysis/service.py`, `analytics/service.py`, `no_barcode.py`, `marking/routes.py`, `shift_reports.py`, `autofill.py`, `fill.py`, `station/service.py`, `user/di.py`, `restock.py`, `typing`?**
  _High betweenness centrality (0.017) - this node is a cross-community bridge._