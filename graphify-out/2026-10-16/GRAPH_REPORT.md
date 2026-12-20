# Graph Report - MXSellBackend  (2026-10-16)

## Corpus Check
- 379 files · ~355,734 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 13 file(s) not represented in the graph (top: (none) 9, .ini 1, .mako 1)

## Summary
- 4444 nodes · 13316 edges · 213 communities (157 shown, 56 thin omitted)
- Extraction: 90% EXTRACTED · 10% INFERRED · 0% AMBIGUOUS · INFERRED: 1324 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `34346e8f`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- sqlalchemy
- User
- authentication.py
- typing
- station/routes.py
- Request
- stock_analysis/routes.py
- app.py
- sale/services.py
- UserType
- sale/routes.py
- os
- product/routes.py
- user/di.py
- sale/schemas.py
- retail_admin/routes.py
- is_superadmin
- warehouse/routes.py
- Tenant
- success_response
- notification/routes.py
- fiscal/routes.py
- sync/routes.py
- product_history.py
- asyncio
- correct_from_1c
- AppRepository
- station/schemas.py
- json
- api_docs.py
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- routers/auth.py
- db_setup.py
- app_version/routes.py
- sync/services.py
- Issue tracker: GitHub
- errors.py
- pydantic
- label_request/routes.py
- low_stock/routes.py
- customer/routes.py
- user_manager_routes.py
- rules.py
- stock_analysis/service.py
- Triage
- analytics/service.py
- api_log/service.py
- apps/routes.py
- no_barcode.py
- diagnostics.py
- _correct_outgoing
- VersionService
- teach/SKILL.md
- _cid
- tenancy.py
- station/service.py
- Process
- branch_setting/routes.py
- shift_reports.py
- branch_data/routes.py
- location/routes.py
- name
- receipt_template/routes.py
- autofill.py
- fill.py
- mxik/service.py
- error_response
- company_ok
- API Endpoint'lar
- Codebase Design
- promotion/routes.py
- Decimal
- example_value
- product_export.py
- During the session
- analytics/routes.py
- analytics/schemas.py
- HTML Report Format
- app_store/routes.py
- UserService
- middleware/auth.py
- prepare_all_tenants
- template.sh
- api_logs_page
- User
- Multi-tenant: har kompaniyaga alohida baza
- trace
- answer_html
- alembic_version/routes.py
- Ma'lumotlar ombori xaritasi
- Ask Matt
- company/reset.py
- database.py
- _resolve_stock_items
- LoginTaken
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- bridge/routes.py
- tenant_middleware.py
- cart_removal_export.py
- retail_admin/di.py
- Steps
- sqlalchemy_ext_asyncio
- dataclasses
- main
- C2Manager
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- ActivityService
- device/routes.py
- MXSell Retail ↔ 1C integratsiya API
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- emitter.py
- restock.py
- re
- tasks.py
- Op
- run_async_migrations
- Migrate to Shoehorn
- translit.py
- supervisor.py
- 3. B yo'nalish — MXSell → 1C (operatsiyalar)
- save_analysis
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- text
- pg_tools.py
- learn.py
- migrate.py
- models/app.py
- <Questionnaire title>
- writing-shape/SKILL.md
- 1C_RETAIL_API.md
- cart_removal/routes.py
- exp.py
- scope
- Process
- _company_choices
- analysis_trace_page
- Process
- settings.py
- Qoldiq analizi (admin panel)
- Sections
- writing-beats/SKILL.md
- category.py
- loop-me/SKILL.md
- Reference
- 2f6b49a41d09_normalize_external_ids.py
- run_migrations_offline
- Branch
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- Asosiy kassir — qaytarish va chekni bekor qilish
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- mx-soft-distr
- ASLBelgisiService
- 2.6 STOCK — qoldiq
- bus.py
- UpsertResult
- apply_indexes

## God Nodes (most connected - your core abstractions)
1. `User` - 381 edges
2. `UserType` - 105 edges
3. `_redirect()` - 95 edges
4. `Base` - 81 edges
5. `Product` - 68 edges
6. `is_superadmin()` - 65 edges
7. `clamp_limit()` - 61 edges
8. `Sale` - 60 edges
9. `can_write()` - 60 edges
10. `_render()` - 56 edges

## Surprising Connections (you probably didn't know these)
- `Hodisalar` --references--> `StationStatusResponse`  [INFERRED]
  docs/REALTIME.md → apps/station/schemas.py
- `Omborchi va IKPU (MXIK) kodi — 2026-10-05` --references--> `can_edit_mxik()`  [INFERRED]
  docs/RETAIL_ADMIN_ROLES.md → apps/retail_admin/di.py
- `1. Pin the fixed point` --references--> `main()`  [INFERRED]
  .agents/skills/code-review/SKILL.md → scripts/migrate_to_tenants.py
- `Behavioral, not procedural` --references--> `schedule()`  [INFERRED]
  .agents/skills/triage/AGENT-BRIEF.md → apps/mxik/indexes.py
- `3. Author the wizard` --references--> `ask()`  [INFERRED]
  .agents/skills/wizard/SKILL.md → apps/retail_admin/ai_assistant.py

## Import Cycles
- None detected.

## Communities (213 total, 56 thin omitted)

### Community 0 - "sqlalchemy"
Cohesion: 0.02
Nodes (48): downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade(), upgrade() (+40 more)

### Community 1 - "User"
Cohesion: 0.07
Nodes (75): can_edit_mxik(), can_write(), api_docs_ai_settings(), api_logs_clear(), app_create(), app_delete(), app_version_create(), app_version_delete() (+67 more)

### Community 2 - "authentication.py"
Cohesion: 0.22
Nodes (14): authenticate(), _build_cache_data(), create_access_token(), create_jwt_tokens(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache() (+6 more)

### Community 3 - "typing"
Cohesion: 0.10
Nodes (11): _build_db_map(), Base, CartRemoval, Company, SecurityKey, Location, MarkingCode, AiAudit (+3 more)

### Community 4 - "station/routes.py"
Cohesion: 0.08
Nodes (28): _branch_names(), can_shift(), _check_branch(), close_station(), create_station(), delete_station(), is_main_cashier(), _name_taken() (+20 more)

### Community 5 - "Request"
Cohesion: 0.10
Nodes (49): guides_info(), ai_page(), analysis_detail(), analysis_page(), api_docs_category(), api_docs_guide(), api_docs_page(), apps_page() (+41 more)

### Community 6 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (17): StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses() (+9 more)

### Community 7 - "app.py"
Cohesion: 0.07
Nodes (16): CORSAnyOriginMiddleware, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), lifespan(), redirect_root(), _retail_admin_forbidden(), _retail_admin_login_redirect() (+8 more)

### Community 8 - "sale/services.py"
Cohesion: 0.06
Nodes (35): CustomerBalance, CustomerTransaction, apply_customer_balance(), Payment, _branch_external_id(), _branch_fiscal_configured(), cancel_sale(), _cashbox_code_map() (+27 more)

### Community 9 - "UserType"
Cohesion: 0.08
Nodes (29): create_company(), create_security_key(), delete_company(), delete_security_key(), get_company(), get_security_key(), list_companies(), list_security_keys() (+21 more)

### Community 10 - "sale/routes.py"
Cohesion: 0.07
Nodes (35): _sale_field(), scope_returns(), scope_sales(), list_cart_removals(), Sale, SaleReturn, _attach_returned(), cancel_sale_endpoint() (+27 more)

### Community 11 - "os"
Cohesion: 0.09
Nodes (20): _read_env(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest() (+12 more)

### Community 12 - "product/routes.py"
Cohesion: 0.05
Nodes (55): _ext(), _ext_via_sale(), bind_company(), Brand, Category, Price, Product, ProductBarcode (+47 more)

### Community 13 - "user/di.py"
Cohesion: 0.20
Nodes (13): _branch_from_cache(), _branch_to_cache(), _cache_to_user(), get_current_user(), get_current_user_by_token(), get_optional_current_user(), _resolve_user_by_id(), _resolve_user_by_legacy_token() (+5 more)

### Community 14 - "sale/schemas.py"
Cohesion: 0.06
Nodes (27): FiscalStatus, PaymentStatus, PaymentType, SaleStatus, CashboxBase, CashboxResponse, CashboxUpdate, PaymentCreate (+19 more)

### Community 15 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (29): AIQueryRequest, PromotionCategory, clean_overrides(), role_access(), ai_ask(), analysis_template(), _back_to_products(), _desktop_app() (+21 more)

### Community 16 - "is_superadmin"
Cohesion: 0.06
Nodes (29): backup_available(), is_superadmin(), api_docs_token(), branch_reset_apply(), branch_reset_page(), branch_restock_page(), company_delete_apply(), _company_delete_guard() (+21 more)

### Community 17 - "warehouse/routes.py"
Cohesion: 0.08
Nodes (30): scope_by_warehouse(), visible_warehouse_ids(), list_cashboxes(), scope_warehouses(), Stock, Warehouse, _adjust_one(), adjust_stock() (+22 more)

### Community 18 - "Tenant"
Cohesion: 0.14
Nodes (12): _default_engine_url(), create_database_if_missing(), create_tenant(), database_exists(), ensure_company_row(), ensure_tenant_database(), stamp_tenant_schema(), Tenant (+4 more)

### Community 19 - "success_response"
Cohesion: 0.10
Nodes (19): admin_delete_app(), admin_get_app(), admin_get_apps(), admin_toggle_publish(), _check_app_access(), download_version(), get_app(), get_apps() (+11 more)

### Community 20 - "notification/routes.py"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 22 - "sync/routes.py"
Cohesion: 0.05
Nodes (36): _assigned_or(), assigned_warehouse_ids(), company_branch_ids(), is_superadmin(), _own_branch_or_fallback(), price_row_visible(), scope_by_branch(), scope_company() (+28 more)

### Community 23 - "product_history.py"
Cohesion: 0.11
Nodes (19): _between(), _cart_query(), _count(), counts(), csv_table(), _dec(), _fmt_money(), _fmt_qty() (+11 more)

### Community 24 - "asyncio"
Cohesion: 0.11
Nodes (18): control_user_to_user(), create_supervisor_grant(), verify_refresh_token(), UserStatus, authenticate_any(), get_user_profile(), login(), login_legacy() (+10 more)

### Community 25 - "correct_from_1c"
Cohesion: 0.13
Nodes (11): correct_from_1c(), delete_from_1c(), _log_message(), _problems(), sync_from_1c(), From1CRequest, From1CResponse, apply_from_1c() (+3 more)

### Community 26 - "AppRepository"
Cohesion: 0.12
Nodes (7): AppRepository, CategoryRepository, UserRepository, VersionRepository, get_categories(), CategoryService, MinioJsonDB

### Community 27 - "station/schemas.py"
Cohesion: 0.07
Nodes (29): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+21 more)

### Community 28 - "json"
Cohesion: 0.09
Nodes (21): export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir(), _env_num() (+13 more)

### Community 29 - "api_docs.py"
Cohesion: 0.13
Nodes (15): build_catalog(), _build_op(), Catalog, catalog_for(), Category, _description_html(), _fallback_purpose(), _first_paragraph() (+7 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.10
Nodes (28): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), company_for() (+20 more)

### Community 31 - "suggest.py"
Cohesion: 0.10
Nodes (20): MxikChoice, _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 34 - "routers/auth.py"
Cohesion: 0.09
Nodes (15): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+7 more)

### Community 35 - "db_setup.py"
Cohesion: 0.12
Nodes (18): DBSettings, setup_save(), setup_test(), setup_test_current(), bind_default_engine(), create_all_tables(), apply_and_reconnect(), build_db_url() (+10 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "sync/services.py"
Cohesion: 0.09
Nodes (30): _apply_branch_fiscal(), apply_stock_transfer(), warehouse_of(), _dec_or_none(), delete_promotions(), _get_by_external_id(), _norm_code(), _parse_sold_at() (+22 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "errors.py"
Cohesion: 0.11
Nodes (16): _envelope(), explain(), explain_sync_error(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek() (+8 more)

### Community 40 - "pydantic"
Cohesion: 0.12
Nodes (16): DiscountType, PromotionKind, PromotionScope, PromotionBase, PromotionCategoryResponse, PromotionProductResponse, PromotionResponse, PromotionUpdate (+8 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "low_stock/routes.py"
Cohesion: 0.07
Nodes (32): BranchSetting, normalize_low_stock(), build_workbook(), export_filename(), _when(), _branch(), _can_read(), _can_write() (+24 more)

### Community 43 - "customer/routes.py"
Cohesion: 0.08
Nodes (28): Customer, CustomerTransactionType, _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_transaction(), create_customer_via_1c() (+20 more)

### Community 44 - "user_manager_routes.py"
Cohesion: 0.12
Nodes (15): UserCreate, create_user(), delete_user(), get_user(), list_users(), require_admin_or_manager(), require_manager_may_touch(), update_user() (+7 more)

### Community 45 - "rules.py"
Cohesion: 0.09
Nodes (11): dec(), money(), normalize_days(), normalize_kind(), normalize_scope(), normalize_time(), qty_text(), rule_text() (+3 more)

### Community 46 - "stock_analysis/service.py"
Cohesion: 0.19
Nodes (13): analyze(), _d(), _db_price(), _dec(), _flag(), _json(), _kind(), norm_code() (+5 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "analytics/service.py"
Cohesion: 0.22
Nodes (21): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+13 more)

### Community 49 - "api_log/service.py"
Cohesion: 0.12
Nodes (20): _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled(), fetch() (+12 more)

### Community 51 - "no_barcode.py"
Cohesion: 0.14
Nodes (14): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+6 more)

### Community 52 - "diagnostics.py"
Cohesion: 0.14
Nodes (24): Check, check_api_log(), check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio() (+16 more)

### Community 53 - "_correct_outgoing"
Cohesion: 0.11
Nodes (12): _apply_write_offs(), _correct_outgoing(), correct_supplier_returns(), correct_write_offs(), delete_stock_documents(), delete_stock_transfers(), warehouse_id_of(), _inventory_note() (+4 more)

### Community 54 - "VersionService"
Cohesion: 0.17
Nodes (5): admin_create_version(), admin_delete_version(), admin_update_version(), _check_app_access(), VersionService

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "_cid"
Cohesion: 0.08
Nodes (17): _admin_display_name(), analysis_upload(), api_docs_ai_ask(), api_docs_ai_status(), api_docs_ai_test(), _branch_names_for_prices(), _cashboxes_in_scope(), _cid() (+9 more)

### Community 57 - "tenancy.py"
Cohesion: 0.09
Nodes (23): sweep_all(), claim_login(), control_session(), ControlBase, ControlUser, get_control_user(), get_control_user_by_id(), index_token() (+15 more)

### Community 58 - "station/service.py"
Cohesion: 0.11
Nodes (21): ReturnPayment, PosStation, _claim(), list_stations(), _out(), station_heartbeat(), _box_key(), broadcast_status() (+13 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "branch_setting/routes.py"
Cohesion: 0.17
Nodes (10): branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting(), BranchSettingIn (+2 more)

### Community 61 - "shift_reports.py"
Cohesion: 0.16
Nodes (13): ShiftReport, compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut() (+5 more)

### Community 62 - "branch_data/routes.py"
Cohesion: 0.10
Nodes (30): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+22 more)

### Community 63 - "location/routes.py"
Cohesion: 0.13
Nodes (15): authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations(), unified_websocket_handler() (+7 more)

### Community 64 - "name"
Cohesion: 0.14
Nodes (20): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+12 more)

### Community 65 - "receipt_template/routes.py"
Cohesion: 0.16
Nodes (10): BranchReceiptTemplate, branch_template_history(), can_publish(), get_branch_template(), _newest(), _out(), publish_branch_template(), ReceiptTemplateIn (+2 more)

### Community 66 - "autofill.py"
Cohesion: 0.11
Nodes (15): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+7 more)

### Community 67 - "fill.py"
Cohesion: 0.14
Nodes (11): apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan (+3 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.15
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "error_response"
Cohesion: 0.14
Nodes (13): admin_create_app(), admin_update_app(), admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), _update_profile_impl(), upload_apk() (+5 more)

### Community 70 - "company_ok"
Cohesion: 0.18
Nodes (13): company_ok(), WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions() (+5 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "promotion/routes.py"
Cohesion: 0.17
Nodes (15): company_product_ids(), scope_promotion_refs(), Promotion, PromotionProduct, create_promotion(), delete_promotion(), get_promotion(), list_promotions() (+7 more)

### Community 74 - "Decimal"
Cohesion: 0.15
Nodes (9): _apply_inventory_audits(), _apply_stock_documents(), _apply_stock_snapshots(), _arr(), _insert_rows(), _inventory_counted(), _stock_order(), _unnest() (+1 more)

### Community 75 - "example_value"
Cohesion: 0.18
Nodes (17): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+9 more)

### Community 76 - "product_export.py"
Cohesion: 0.16
Nodes (13): is_bad_mxik(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status() (+5 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.25
Nodes (10): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+2 more)

### Community 79 - "analytics/schemas.py"
Cohesion: 0.20
Nodes (14): Bucket, Delta, Money, OverviewResponse, Period, ProductRow, ProductsResponse, Recommendation (+6 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "app_store/routes.py"
Cohesion: 0.17
Nodes (5): admin_dashboard(), get_stats(), health_check(), DashboardService, StatsService

### Community 82 - "UserService"
Cohesion: 0.16
Nodes (7): admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), clear_data(), UserService

### Community 83 - "middleware/auth.py"
Cohesion: 0.23
Nodes (10): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), _hash_password(), _verify_password(), create_access_token(), create_refresh_token(), decode_token() (+2 more)

### Community 84 - "prepare_all_tenants"
Cohesion: 0.12
Nodes (12): Config, _alembic_config(), _alembic_config_for(), alembic_head(), ensure_control_schema(), _apply(), _existing_databases(), migrate_database() (+4 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "api_logs_page"
Cohesion: 0.12
Nodes (9): api_logs_page(), _company_db(), _login_slug(), _nav_tenants(), _username_candidates(), _username_suggestions(), _username_taken(), compute() (+1 more)

### Community 87 - "User"
Cohesion: 0.09
Nodes (18): _cashier_1c_id(), _cashier_name(), scope_by_product(), MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write() (+10 more)

### Community 88 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.12
Nodes (13): after_delete_cleanup(), delete_tenant(), drop_tenant_database(), forget_tenant_engine(), refresh_tenants(), Admin panel, Env, Eski bazadan ko'chirish (+5 more)

### Community 89 - "trace"
Cohesion: 0.16
Nodes (10): SaleRevision, _mentions(), _name(), _q(), trace(), day(), flag(), pseudo() (+2 more)

### Community 90 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 91 - "alembic_version/routes.py"
Cohesion: 0.17
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.08
Nodes (25): 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish (+17 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "company/reset.py"
Cohesion: 0.11
Nodes (13): after_reset_cleanup(), CompanyResetPreview, dump_tenant_database(), normalize_scopes(), preview_company_reset(), count(), reset_company(), _restart_sequences() (+5 more)

### Community 95 - "database.py"
Cohesion: 0.11
Nodes (9): _clean_schema(), _ensure_backups_dir(), import_database(), import_database_by_password(), _perform_import(), dispose_engine(), get_control_session(), _no_tenant_error() (+1 more)

### Community 96 - "_resolve_stock_items"
Cohesion: 0.18
Nodes (7): correct_inventory_audits(), _resolve_stock_items(), upsert_inventory_audits(), _upsert_outgoing(), upsert_supplier_returns(), upsert_write_offs(), _write_off_reason()

### Community 97 - "LoginTaken"
Cohesion: 0.20
Nodes (7): LoginTaken, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar, Foydalanuvchiga ombor biriktirish (kassa qaysi omborda ishlaydi), Qoldiqni tuzatish — uch yo'l, Tarozi sloti (`scale_plu`), Tovarni tahrirlash

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.20
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "bridge/routes.py"
Cohesion: 0.19
Nodes (9): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), cache_get() (+1 more)

### Community 101 - "tenant_middleware.py"
Cohesion: 0.19
Nodes (7): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, decode_token(), reset_current_tenant(), set_current_tenant()

### Community 102 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 103 - "retail_admin/di.py"
Cohesion: 0.10
Nodes (12): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), role_value() (+4 more)

### Community 104 - "Steps"
Cohesion: 0.12
Nodes (14): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+6 more)

### Community 105 - "sqlalchemy_ext_asyncio"
Cohesion: 0.20
Nodes (8): MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult, MxikImportResult, MxikSuggestionOut

### Community 106 - "dataclasses"
Cohesion: 0.15
Nodes (6): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms()

### Community 107 - "main"
Cohesion: 0.32
Nodes (9): dispose_all(), columns(), copy_table(), main(), _pg(), reset_sequences(), table_exists(), tenant_is_empty() (+1 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 112 - "ActivityService"
Cohesion: 0.27
Nodes (3): get_activities(), ActivityService, JsonDB

### Community 113 - "device/routes.py"
Cohesion: 0.18
Nodes (11): company_user_ids(), Device, create_device(), delete_device(), get_device(), list_devices(), update_device(), DeviceBase (+3 more)

### Community 114 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.15
Nodes (13): 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya (+5 more)

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.10
Nodes (21): cashier_name(), API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar, 1. Tizim qanday ishlaydi — bir qarashda (+13 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 119 - "emitter.py"
Cohesion: 0.19
Nodes (8): _collect(), _discard(), _emit(), install(), _on_execute(), _tenant_of(), Cashbox, delete_cashbox()

### Community 120 - "restock.py"
Cohesion: 0.14
Nodes (14): stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements(), list_dumps() (+6 more)

### Community 121 - "re"
Cohesion: 0.27
Nodes (4): ai_query(), _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 122 - "tasks.py"
Cohesion: 0.27
Nodes (4): _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 123 - "Op"
Cohesion: 0.10
Nodes (8): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, API, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 124 - "run_async_migrations"
Cohesion: 0.33
Nodes (3): do_run_migrations(), run_async_migrations(), run_migrations_online()

### Community 125 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 126 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 127 - "supervisor.py"
Cohesion: 0.16
Nodes (7): pos_sync(), verify_supervisor_grant(), SupervisorGrantUse, approver_id(), approver_name(), read_grant(), use_grant()

### Community 128 - "3. B yo'nalish — MXSell → 1C (operatsiyalar)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 129 - "save_analysis"
Cohesion: 0.17
Nodes (8): _item_keys(), _norm_header(), parse_items(), parse_workbook(), cell(), ParseResult, run_analysis(), save_analysis()

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 133 - "text"
Cohesion: 0.16
Nodes (8): BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch(), _steps(), text(), ensure_scale_indexes()

### Community 134 - "pg_tools.py"
Cohesion: 0.24
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 135 - "learn.py"
Cohesion: 0.19
Nodes (10): backfill_all(), backfill_session(), _canon(), count_choices(), remember(), remember_in(), _rows(), _run_backfill_logged() (+2 more)

### Community 136 - "migrate.py"
Cohesion: 0.18
Nodes (10): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), _engine_for(), tenant_engine() (+2 more)

### Community 137 - "models/app.py"
Cohesion: 0.27
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 141 - "cart_removal/routes.py"
Cohesion: 0.13
Nodes (8): describe(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn, CartRemovalOut

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "scope"
Cohesion: 0.25
Nodes (7): sales_agg(), scope(), API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 147 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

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

### Community 157 - "Branch"
Cohesion: 0.13
Nodes (14): check_company_field(), Branch, _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch() (+6 more)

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

### Community 196 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 198 - "bus.py"
Cohesion: 0.06
Nodes (25): _id_key(), last_id(), _memory_id(), _memory_put(), publish(), since(), stream_key(), subscribe_local() (+17 more)

### Community 201 - "UpsertResult"
Cohesion: 0.15
Nodes (11): apply_scale_slots(), attach_barcodes(), _clean_barcodes(), correct_stocks(), detach_barcodes_outside(), _flag(), _in(), _invalidate_barcode_cache() (+3 more)

### Community 212 - "apply_indexes"
Cohesion: 0.15
Nodes (8): apply_indexes(), concurrent_index_statement(), drop_invalid_indexes(), index_name_of(), missing_index_statements(), read_tenant_state(), TenantState, verify()

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1668 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **56 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `User` connect `User` to `User`, `authentication.py`, `typing`, `station/routes.py`, `stock_analysis/routes.py`, `sale/services.py`, `UserType`, `sale/routes.py`, `os`, `product/routes.py`, `cart_removal/routes.py`, `user/di.py`, `retail_admin/routes.py`, `is_superadmin`, `warehouse/routes.py`, `notification/routes.py`, `fiscal/routes.py`, `sync/routes.py`, `product_history.py`, `asyncio`, `Branch`, `app_version/routes.py`, `sync/services.py`, `label_request/routes.py`, `low_stock/routes.py`, `customer/routes.py`, `user_manager_routes.py`, `apps/routes.py`, `station/service.py`, `branch_setting/routes.py`, `shift_reports.py`, `branch_data/routes.py`, `location/routes.py`, `receipt_template/routes.py`, `company_ok`, `bus.py`, `promotion/routes.py`, `analytics/routes.py`, `trace`, `alembic_version/routes.py`, `company/reset.py`, `database.py`, `bridge/routes.py`, `retail_admin/di.py`, `sqlalchemy_ext_asyncio`, `C2Manager`, `device/routes.py`, `MXSell'dan ma'lumot olish — sodda qo'llanma`, `emitter.py`, `re`?**
  _High betweenness centrality (0.140) - this node is a cross-community bridge._
- **Are the 325 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 325 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `sqlalchemy` be split into smaller, more focused modules?**
  _Cohesion score 0.023374288282888823 - nodes in this community are weakly interconnected._
- **Why does `Sale` connect `sale/routes.py` to `typing`, `sync/services.py`, `sale/services.py`, `customer/routes.py`, `product/routes.py`, `cart_removal/routes.py`, `retail_admin/routes.py`, `analytics/service.py`, `fiscal/routes.py`, `sync/routes.py`, `product_history.py`, `trace`, `station/service.py`, `Ma'lumotlar ombori xaritasi`, `shift_reports.py`, `branch_data/routes.py`?**
  _High betweenness centrality (0.018) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.07106227106227106 - nodes in this community are weakly interconnected._
- **Why does `Product` connect `product/routes.py` to `User`, `typing`, `learn.py`, `sale/services.py`, `retail_admin/routes.py`, `warehouse/routes.py`, `fiscal/routes.py`, `sync/routes.py`, `sync/services.py`, `low_stock/routes.py`, `stock_analysis/service.py`, `analytics/service.py`, `no_barcode.py`, `station/service.py`, `shift_reports.py`, `branch_data/routes.py`, `autofill.py`, `fill.py`, `promotion/routes.py`, `User`, `trace`, `emitter.py`, `restock.py`?**
  _High betweenness centrality (0.014) - this node is a cross-community bridge._