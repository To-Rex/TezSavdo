# Graph Report - MXSellBackend  (2026-10-15)

## Corpus Check
- 379 files · ~354,236 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 13 file(s) not represented in the graph (top: (none) 9, .ini 1, .mako 1)

## Summary
- 4428 nodes · 13523 edges · 194 communities (155 shown, 39 thin omitted)
- Extraction: 87% EXTRACTED · 13% INFERRED · 0% AMBIGUOUS · INFERRED: 1761 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `34ed366e`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- sqlalchemy
- User
- authentication.py
- Base
- station/routes.py
- Branch
- stock_analysis/routes.py
- app.py
- sale/services.py
- UserType
- sale/routes.py
- desktop_update/routes.py
- product/routes.py
- tenancy.py
- sale/schemas.py
- retail_admin/routes.py
- is_superadmin
- warehouse/routes.py
- ensure_tenant_database
- success_response
- Notification
- fiscal/routes.py
- sync/routes.py
- product_history.py
- UserWarehouse
- _delete_outgoing
- VersionRepository
- station/schemas.py
- minio_storage.py
- api_docs.py
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- routers/auth.py
- db_setup.py
- app_version/routes.py
- _norm_code
- Issue tracker: GitHub
- errors.py
- Tenant
- create_label_request
- low_stock/routes.py
- customer/routes.py
- control_session
- Promotion
- stock_analysis/service.py
- Triage
- analytics/service.py
- api_log/service.py
- no_barcode.py
- diagnostics.py
- sync/services.py
- error_response
- teach/SKILL.md
- location/routes.py
- api_docs_ai_ask
- station/service.py
- Process
- clamp_limit
- shift_reports.py
- branch_data/routes.py
- asyncio
- name
- json
- autofill.py
- fill.py
- mxik/service.py
- AppRepository
- pydantic
- API Endpoint'lar
- Codebase Design
- analytics/schemas.py
- bus.py
- apply_stock_transfer
- product_export.py
- During the session
- analytics/routes.py
- alembic_head
- HTML Report Format
- middleware/auth.py
- UserRepository
- reset_company
- url_with_database
- template.sh
- re
- marking/routes.py
- _engine_for
- Product
- build_catalog
- alembic_version/routes.py
- Ma'lumotlar ombori xaritasi
- Ask Matt
- text
- pg_tools.py
- fill_products
- LoginTaken
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- bridge/routes.py
- label_request/schemas.py
- cart_removal_export.py
- retail_admin/di.py
- Steps
- mxik/schemas.py
- dataclasses
- main
- C2Manager
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- JsonDB
- device/routes.py
- MXSell Retail ↔ 1C integratsiya API
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- fill_for
- emitter.py
- restock.py
- low_stock/schemas.py
- indexes.py
- Op
- env.py
- Migrate to Shoehorn
- translit.py
- use_grant
- 2. Jadvallar ro'yxati
- realtime_ws
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- BaseModel
- app_store/routes.py
- learn.py
- StockAnalysisRow
- cart_removal/schemas.py
- <Questionnaire title>
- writing-shape/SKILL.md
- Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash»
- list_cart_removals
- exp.py
- scope
- Process
- Jonli ulanish (realtime)
- _sales_export_data
- render_guide
- settings.py
- Qoldiq analizi (admin panel)
- Sections
- writing-beats/SKILL.md
- category.py
- loop-me/SKILL.md
- Reference
- Filial chek shabloni — «Hammaga yuklash»
- _warehouse_layer
- _apply_branch_fiscal
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- x_report
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- mx-soft-distr

## God Nodes (most connected - your core abstractions)
1. `User` - 539 edges
2. `UserType` - 110 edges
3. `_redirect()` - 95 edges
4. `Base` - 81 edges
5. `Product` - 80 edges
6. `Sale` - 77 edges
7. `Branch` - 71 edges
8. `is_superadmin()` - 65 edges
9. `clamp_limit()` - 61 edges
10. `can_write()` - 60 edges

## Surprising Connections (you probably didn't know these)
- `Ishlash rejimi va chegaralar (tezlik, katta ma'lumot)` --references--> `_shift_stock()`  [INFERRED]
  docs/DEPLOY.md → apps/sync/services.py
- `Hodisalar` --references--> `StationStatusResponse`  [INFERRED]
  docs/REALTIME.md → apps/station/schemas.py
- `Omborchi va IKPU (MXIK) kodi — 2026-10-05` --references--> `can_edit_mxik()`  [INFERRED]
  docs/RETAIL_ADMIN_ROLES.md → apps/retail_admin/di.py
- `Kompaniyalar va Filiallar sahifalari — 2026-10-06` --references--> `_company_db()`  [INFERRED]
  docs/MULTI_TENANT.md → apps/retail_admin/routes.py
- `Admin panel` --references--> `cached_tenants()`  [INFERRED]
  docs/MULTI_TENANT.md → config/tenancy.py

## Import Cycles
- None detected.

## Communities (194 total, 39 thin omitted)

### Community 0 - "sqlalchemy"
Cohesion: 0.02
Nodes (49): upgrade(), downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade() (+41 more)

### Community 1 - "User"
Cohesion: 0.07
Nodes (79): barcode_cache_key(), can_edit_mxik(), can_write(), role_value(), _admin_display_name(), ai_ask(), analysis_upload(), api_logs_clear() (+71 more)

### Community 2 - "authentication.py"
Cohesion: 0.07
Nodes (31): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, authenticate_websocket(), unified_websocket_handler(), authenticate(), _build_cache_data() (+23 more)

### Community 3 - "Base"
Cohesion: 0.06
Nodes (19): _cashier_1c_id(), _cashier_name(), _ext(), _ext_via_sale(), Base, Customer, CustomerBalance, ASLBelgisiService (+11 more)

### Community 4 - "station/routes.py"
Cohesion: 0.08
Nodes (33): company_branch_ids(), scope_by_branch(), PosStation, _branch_names(), can_shift(), _check_branch(), _claim(), close_station() (+25 more)

### Community 5 - "Branch"
Cohesion: 0.08
Nodes (62): Branch, backup_available(), ai_page(), analysis_detail(), analysis_page(), api_docs_guide(), api_docs_page(), apps_page() (+54 more)

### Community 6 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (17): StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses() (+9 more)

### Community 7 - "app.py"
Cohesion: 0.06
Nodes (20): CORSAnyOriginMiddleware, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), lifespan(), redirect_root(), _retail_admin_forbidden(), _retail_admin_login_redirect() (+12 more)

### Community 8 - "sale/services.py"
Cohesion: 0.07
Nodes (33): CustomerTransaction, apply_customer_balance(), _branch_external_id(), _branch_fiscal_configured(), cancel_sale(), _cashbox_code_map(), _cashbox_external_id(), cashier_may_cancel() (+25 more)

### Community 9 - "UserType"
Cohesion: 0.11
Nodes (26): company_product_ids(), is_superadmin(), scope_promotion_refs(), sees_every_warehouse(), Company, SecurityKey, create_security_key(), delete_company() (+18 more)

### Community 10 - "sale/routes.py"
Cohesion: 0.07
Nodes (37): _sale_field(), scope_returns(), scope_sales(), Cashbox, Sale, SaleReturn, _attach_returned(), cancel_sale_endpoint() (+29 more)

### Community 11 - "desktop_update/routes.py"
Cohesion: 0.08
Nodes (23): copy_tenant_versions_to_control(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url() (+15 more)

### Community 12 - "product/routes.py"
Cohesion: 0.06
Nodes (49): bind_company(), check_company_field(), price_row_visible(), scope_company(), scope_prices(), add_barcode(), _apply_product_update(), _clean_codes() (+41 more)

### Community 13 - "tenancy.py"
Cohesion: 0.06
Nodes (26): RealtimeEventsResponse, _branch_from_cache(), _branch_to_cache(), _cache_to_user(), control_user_to_user(), get_current_user(), get_current_user_by_token(), get_optional_current_user() (+18 more)

### Community 14 - "sale/schemas.py"
Cohesion: 0.06
Nodes (29): FiscalStatus, PaymentStatus, PaymentType, SaleStatus, CashboxBase, CashboxCreate, CashboxReorder, CashboxResponse (+21 more)

### Community 15 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (37): clean_overrides(), role_access(), _analysis_row_view(), analysis_template(), analysis_trace_page(), api_logs_page(), _back_to_products(), _company_db() (+29 more)

### Community 16 - "is_superadmin"
Cohesion: 0.08
Nodes (15): preview_restock(), is_superadmin(), api_docs_token(), branch_reset_apply(), branch_restock_apply(), branch_restock_page(), _company_choices(), _company_target() (+7 more)

### Community 17 - "warehouse/routes.py"
Cohesion: 0.08
Nodes (31): visible_warehouse_ids(), _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse(), delete_warehouse(), get_warehouse(), list_stock_movements() (+23 more)

### Community 18 - "ensure_tenant_database"
Cohesion: 0.15
Nodes (9): apply_indexes(), concurrent_index_statement(), drop_invalid_indexes(), ensure_tenant_database(), index_name_of(), missing_index_statements(), read_tenant_state(), TenantState (+1 more)

### Community 19 - "success_response"
Cohesion: 0.09
Nodes (18): get_activities(), admin_get_app(), admin_get_apps(), download_version(), get_app(), get_apps(), get_featured(), get_newest() (+10 more)

### Community 20 - "Notification"
Cohesion: 0.08
Nodes (28): Notification, NotificationUserStatus, _check_notification_access(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count(), get_user_notifications() (+20 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 22 - "sync/routes.py"
Cohesion: 0.06
Nodes (33): explain_sync_error(), scope_by_warehouse(), scope_products(), scope_warehouses(), user_branch_id(), visible_price_cond(), visible_product_ids(), correct_from_1c() (+25 more)

### Community 23 - "product_history.py"
Cohesion: 0.12
Nodes (19): CartRemoval, _between(), _cart_query(), _count(), counts(), csv_table(), _dec(), _in_cond() (+11 more)

### Community 24 - "UserWarehouse"
Cohesion: 0.40
Nodes (3): _assigned_or(), assigned_warehouse_ids(), UserWarehouse

### Community 25 - "_delete_outgoing"
Cohesion: 0.22
Nodes (4): _delete_outgoing(), delete_supplier_returns(), delete_write_offs(), _OutgoingKind

### Community 26 - "VersionRepository"
Cohesion: 0.12
Nodes (5): CategoryRepository, VersionRepository, get_categories(), CategoryService, MinioJsonDB

### Community 27 - "station/schemas.py"
Cohesion: 0.07
Nodes (29): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+21 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.09
Nodes (20): export_data(), import_data(), serve_upload(), delete_all(), delete_prefix(), download_to_dir(), _env_num(), _get_client() (+12 more)

### Community 29 - "api_docs.py"
Cohesion: 0.20
Nodes (17): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+9 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.09
Nodes (27): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), describe_table() (+19 more)

### Community 31 - "suggest.py"
Cohesion: 0.10
Nodes (21): MxikChoice, _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights() (+13 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.14
Nodes (16): item_of(), payment_of(), build_workbook(), export_filename(), ExportData, ExportFiscal, ExportItem, ExportMarking (+8 more)

### Community 34 - "routers/auth.py"
Cohesion: 0.12
Nodes (13): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+5 more)

### Community 35 - "db_setup.py"
Cohesion: 0.13
Nodes (16): DBSettings, setup_save(), setup_test(), setup_test_current(), bind_default_engine(), create_all_tables(), apply_and_reconnect(), build_db_url() (+8 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.12
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "_norm_code"
Cohesion: 0.11
Nodes (21): PaymentCreate, delete_promotions(), _get_by_external_id(), _norm_code(), _pick(), _resolve_branch_id(), _resolve_company_id(), _resolve_product_id() (+13 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "errors.py"
Cohesion: 0.11
Nodes (15): _envelope(), explain(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error() (+7 more)

### Community 40 - "Tenant"
Cohesion: 0.20
Nodes (6): one(), prepare_all_tenants(), _prepare_tenants(), stamp_tenant_schema(), Tenant, verify_tenants()

### Community 41 - "create_label_request"
Cohesion: 0.20
Nodes (11): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+3 more)

### Community 42 - "low_stock/routes.py"
Cohesion: 0.15
Nodes (14): build_workbook(), export_filename(), _when(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock() (+6 more)

### Community 43 - "customer/routes.py"
Cohesion: 0.08
Nodes (26): company_ok(), CustomerTransactionType, _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_transaction(), create_customer_via_1c() (+18 more)

### Community 44 - "control_session"
Cohesion: 0.04
Nodes (59): ActivityService, after_reset_cleanup(), normalize_scopes(), create_company(), backfill_all(), backfill_session(), remember(), company_delete_apply() (+51 more)

### Community 45 - "Promotion"
Cohesion: 0.05
Nodes (33): DiscountType, Promotion, PromotionCategory, PromotionKind, PromotionScope, create_promotion(), delete_promotion(), get_promotion() (+25 more)

### Community 46 - "stock_analysis/service.py"
Cohesion: 0.14
Nodes (19): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+11 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (28): Bad agent brief, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement), Good agent brief (PR) (+20 more)

### Community 48 - "analytics/service.py"
Cohesion: 0.23
Nodes (20): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+12 more)

### Community 49 - "api_log/service.py"
Cohesion: 0.12
Nodes (21): _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled(), fetch() (+13 more)

### Community 51 - "no_barcode.py"
Cohesion: 0.14
Nodes (14): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+6 more)

### Community 52 - "diagnostics.py"
Cohesion: 0.15
Nodes (22): Check, check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio(), check_mxik() (+14 more)

### Community 53 - "sync/services.py"
Cohesion: 0.06
Nodes (37): SaleCancelError, _apply_inventory_audits(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_names(), _apply_stock_snapshots(), _apply_write_offs(), _arr() (+29 more)

### Community 54 - "error_response"
Cohesion: 0.17
Nodes (13): admin_create_app(), admin_update_app(), admin_create_version(), admin_delete_version(), admin_update_version(), _check_app_access(), upload_apk(), upload_avatar() (+5 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "location/routes.py"
Cohesion: 0.14
Nodes (14): Location, batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations(), update_location() (+6 more)

### Community 57 - "api_docs_ai_ask"
Cohesion: 0.14
Nodes (8): company_for(), resolve_config(), catalog_for(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test(), api_docs_category()

### Community 58 - "station/service.py"
Cohesion: 0.18
Nodes (13): _box_key(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), _merge_cashboxes(), _public_cashboxes(), shift_window(), _staff_rows() (+5 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "clamp_limit"
Cohesion: 0.11
Nodes (14): _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch(), BranchBase, BranchCreate (+6 more)

### Community 61 - "shift_reports.py"
Cohesion: 0.15
Nodes (13): ShiftReport, create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut(), list_for_station() (+5 more)

### Community 62 - "branch_data/routes.py"
Cohesion: 0.18
Nodes (18): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+10 more)

### Community 63 - "asyncio"
Cohesion: 0.13
Nodes (15): _read_env(), dump_tenant_database(), tool_env(), _clean_schema(), database_tools_status(), _ensure_backups_dir(), export_database(), import_database() (+7 more)

### Community 64 - "name"
Cohesion: 0.11
Nodes (24): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+16 more)

### Community 65 - "json"
Cohesion: 0.07
Nodes (28): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), normalize_low_stock(), _normalize_settings_access(), _out() (+20 more)

### Community 66 - "autofill.py"
Cohesion: 0.18
Nodes (10): _after_commit(), _collect(), _discard(), drain(), fill_later(), install(), schedule_sweep(), _tenant_of() (+2 more)

### Community 67 - "fill.py"
Cohesion: 0.13
Nodes (12): apply_fill(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan, is_bad_mxik() (+4 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.13
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "AppRepository"
Cohesion: 0.15
Nodes (10): AppRepository, admin_delete_app(), admin_toggle_publish(), _check_app_access(), admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file() (+2 more)

### Community 70 - "pydantic"
Cohesion: 0.08
Nodes (24): JwtTokenResponse, LoginRequest, ManagerRead, RefreshTokenRequest, SupervisorVerifyRequest, SupervisorVerifyResponse, TokenResponse, UserBase (+16 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "analytics/schemas.py"
Cohesion: 0.20
Nodes (14): Bucket, Delta, Money, OverviewResponse, Period, ProductRow, ProductsResponse, Recommendation (+6 more)

### Community 74 - "bus.py"
Cohesion: 0.12
Nodes (13): _id_key(), last_id(), _memory_id(), _memory_put(), publish(), since(), stream_key(), realtime_events() (+5 more)

### Community 75 - "apply_stock_transfer"
Cohesion: 0.10
Nodes (13): apply_stock_transfer(), warehouse_of(), _correct_outgoing(), correct_supplier_returns(), correct_write_offs(), delete_stock_documents(), delete_stock_transfers(), warehouse_id_of() (+5 more)

### Community 76 - "product_export.py"
Cohesion: 0.16
Nodes (13): bad_mxik_reason(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status() (+5 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.25
Nodes (10): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+2 more)

### Community 79 - "alembic_head"
Cohesion: 0.15
Nodes (9): Config, _alembic_config(), _alembic_config_for(), alembic_head(), ensure_control_schema(), _apply(), migrate_database(), migration_lock() (+1 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "middleware/auth.py"
Cohesion: 0.14
Nodes (11): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), _hash_password(), _verify_password(), create_access_token(), create_refresh_token(), decode_token() (+3 more)

### Community 82 - "UserRepository"
Cohesion: 0.10
Nodes (11): UserRepository, admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), change_password(), get_me() (+3 more)

### Community 83 - "reset_company"
Cohesion: 0.31
Nodes (5): CompanyResetPreview, preview_company_reset(), count(), reset_company(), _restart_sequences()

### Community 84 - "url_with_database"
Cohesion: 0.15
Nodes (10): _default_engine_url(), _parse_db_url(), create_database_if_missing(), database_exists(), drop_tenant_database(), _existing_databases(), tenant_database_size(), tenant_db_name() (+2 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "re"
Cohesion: 0.18
Nodes (6): ai_query(), AIQueryRequest, _build_db_map(), _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 87 - "marking/routes.py"
Cohesion: 0.18
Nodes (10): scope_by_product(), MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), MarkingCodeReceive (+2 more)

### Community 88 - "_engine_for"
Cohesion: 0.18
Nodes (7): _drop_tenant_table(), _retire_tenant_tables(), _engine_for(), ensure_company_row(), forget_tenant_engine(), tenant_engine(), tenant_engine_sync()

### Community 89 - "Product"
Cohesion: 0.08
Nodes (29): branch_warehouses(), compute(), _f(), scope_warehouse_ids(), Category, Price, Product, ProductBarcode (+21 more)

### Community 90 - "build_catalog"
Cohesion: 0.09
Nodes (15): answer_html(), search_terms(), build_catalog(), _build_op(), Catalog, Category, _description_html(), _fallback_purpose() (+7 more)

### Community 91 - "alembic_version/routes.py"
Cohesion: 0.18
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.12
Nodes (17): 1. Umumiy manzara, 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash (+9 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "text"
Cohesion: 0.14
Nodes (9): BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch(), _steps(), text(), ensure_scale_indexes() (+1 more)

### Community 95 - "pg_tools.py"
Cohesion: 0.24
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 96 - "fill_products"
Cohesion: 0.20
Nodes (4): count_mxik(), fill_products(), import_mxik(), search_mxik()

### Community 97 - "LoginTaken"
Cohesion: 0.13
Nodes (12): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+4 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.09
Nodes (20): after_delete_cleanup(), Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`) (+12 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "bridge/routes.py"
Cohesion: 0.26
Nodes (7): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response()

### Community 101 - "label_request/schemas.py"
Cohesion: 0.25
Nodes (5): LabelRequestCreate, LabelRequestItemIn, LabelRequestItemOut, LabelRequestListResponse, LabelRequestResponse

### Community 102 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 103 - "retail_admin/di.py"
Cohesion: 0.10
Nodes (11): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), section_of() (+3 more)

### Community 104 - "Steps"
Cohesion: 0.14
Nodes (13): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+5 more)

### Community 105 - "mxik/schemas.py"
Cohesion: 0.22
Nodes (8): MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult, MxikImportResult, MxikSuggestionOut

### Community 106 - "dataclasses"
Cohesion: 0.18
Nodes (5): entities_for(), Entity, EntityExample, EntityKey, _k()

### Community 107 - "main"
Cohesion: 0.15
Nodes (16): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes, dispose_all() (+8 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 113 - "device/routes.py"
Cohesion: 0.18
Nodes (11): company_user_ids(), Device, create_device(), delete_device(), get_device(), list_devices(), update_device(), DeviceBase (+3 more)

### Community 114 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.12
Nodes (13): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar) (+5 more)

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.10
Nodes (20): cashier_name(), API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar, 1. Tizim qanday ishlaydi — bir qarashda (+12 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "fill_for"
Cohesion: 0.14
Nodes (11): fill_for(), fill_in_session(), _run(), sweep_all(), Admin panel, API, Avtomatik to'ldirish (`apps/mxik/autofill.py`), Manba — Excel shabloni (`docs/shablon.xlsx`) (+3 more)

### Community 119 - "emitter.py"
Cohesion: 0.29
Nodes (6): _collect(), _discard(), _emit(), install(), _on_execute(), _tenant_of()

### Community 120 - "restock.py"
Cohesion: 0.15
Nodes (13): list_keys(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements(), list_dumps() (+5 more)

### Community 121 - "low_stock/schemas.py"
Cohesion: 0.31
Nodes (8): LowStockItem, LowStockOut, LowStockThresholdsIn, LowStockThresholdsOut, LowStockWarehouse, MinStockIn, MinStockItem, MinStockOut

### Community 122 - "indexes.py"
Cohesion: 0.31
Nodes (5): Behavioral, not procedural, _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 124 - "env.py"
Cohesion: 0.22
Nodes (4): do_run_migrations(), run_async_migrations(), run_migrations_offline(), run_migrations_online()

### Community 125 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 126 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 127 - "use_grant"
Cohesion: 0.33
Nodes (3): approver_id(), approver_name(), use_grant()

### Community 128 - "2. Jadvallar ro'yxati"
Cohesion: 0.15
Nodes (11): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), Katalog, Mijozlar, Qoldiq (+3 more)

### Community 129 - "realtime_ws"
Cohesion: 0.24
Nodes (4): subscribe_local(), unsubscribe_local(), _authenticate(), realtime_ws()

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 133 - "BaseModel"
Cohesion: 0.22
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 134 - "app_store/routes.py"
Cohesion: 0.18
Nodes (5): admin_dashboard(), get_stats(), health_check(), DashboardService, StatsService

### Community 135 - "learn.py"
Cohesion: 0.25
Nodes (6): _canon(), count_choices(), remember_in(), _rows(), _run_backfill_logged(), schedule_backfill()

### Community 136 - "StockAnalysisRow"
Cohesion: 0.28
Nodes (3): StockAnalysisRow, run_analysis(), save_analysis()

### Community 137 - "cart_removal/schemas.py"
Cohesion: 0.31
Nodes (4): CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn, CartRemovalOut

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash»"
Cohesion: 0.22
Nodes (6): Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 141 - "list_cart_removals"
Cohesion: 0.19
Nodes (5): describe(), list_cart_removals(), _naive(), push_cart_removals(), apply()

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "scope"
Cohesion: 0.25
Nodes (7): scope(), 2.8 PROMOTION — aksiya, API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 145 - "Jonli ulanish (realtime)"
Cohesion: 0.25
Nodes (7): GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `negative_sale` — 2026-10-06, Oqim (Redis), WebSocket — `GET /api/v1/realtime/ws?token=<token>`

### Community 146 - "_sales_export_data"
Cohesion: 0.29
Nodes (4): _products_export_data(), _sales_export_data(), chunks(), names()

### Community 147 - "render_guide"
Cohesion: 0.33
Nodes (5): Guide, _guide_title(), guides_info(), render_guide(), _walk()

### Community 149 - "Qoldiq analizi (admin panel)"
Cohesion: 0.29
Nodes (6): 1C dan API orqali (faylsiz), Farqni izlash («Izlash»), Fayl, Natija sahifasi, Qoldiq analizi (admin panel), Solishtirish

### Community 150 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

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

### Community 162 - "x_report"
Cohesion: 0.29
Nodes (4): x_report(), Asosiy kassir — qaytarish va chekni bekor qilish, Chegirma huquqi (`can_discount`), Rahbar tasdig'i — bir martalik

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1652 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **39 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `User` connect `User` to `sqlalchemy`, `realtime_ws`, `authentication.py`, `Base`, `station/routes.py`, `Branch`, `stock_analysis/routes.py`, `sale/services.py`, `UserType`, `sale/routes.py`, `desktop_update/routes.py`, `product/routes.py`, `tenancy.py`, `list_cart_removals`, `retail_admin/routes.py`, `is_superadmin`, `warehouse/routes.py`, `_sales_export_data`, `Notification`, `fiscal/routes.py`, `sync/routes.py`, `product_history.py`, `UserWarehouse`, `_warehouse_layer`, `x_report`, `app_version/routes.py`, `create_label_request`, `low_stock/routes.py`, `customer/routes.py`, `control_session`, `Promotion`, `sync/services.py`, `location/routes.py`, `api_docs_ai_ask`, `station/service.py`, `clamp_limit`, `shift_reports.py`, `branch_data/routes.py`, `asyncio`, `json`, `pydantic`, `bus.py`, `analytics/routes.py`, `re`, `marking/routes.py`, `Product`, `alembic_version/routes.py`, `fill_products`, `bridge/routes.py`, `retail_admin/di.py`, `C2Manager`, `device/routes.py`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.178) - this node is a cross-community bridge._
- **Are the 484 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 484 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `sqlalchemy` be split into smaller, more focused modules?**
  _Cohesion score 0.022987012987012986 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `2. Jadvallar ro'yxati`, `User`, `tenancy.py`, `list_cart_removals`, `retail_admin/routes.py`?**
  _High betweenness centrality (0.024) - this node is a cross-community bridge._
- **Are the 71 inferred relationships involving `UserType` (e.g. with `create_alembic_version()` and `delete_alembic_version()`) actually correct?**
  _`UserType` has 71 INFERRED edges - model-reasoned connections that need verification._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.06836275527864313 - nodes in this community are weakly interconnected._