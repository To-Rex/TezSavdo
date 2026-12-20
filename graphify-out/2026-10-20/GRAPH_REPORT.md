# Graph Report - MXSellBackend  (2026-10-19)

## Corpus Check
- 394 files · ~402,743 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5314 nodes · 15999 edges · 216 communities (161 shown, 55 thin omitted)
- Extraction: 90% EXTRACTED · 10% INFERRED · 0% AMBIGUOUS · INFERRED: 1618 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `ff8c4365`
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
- tenancy.py
- sale/services.py
- os
- typing
- clamp_limit
- o
- User
- retail_admin/routes.py
- supervisor.py
- errors.py
- tn
- Branch
- fiscal/routes.py
- location/routes.py
- product_history.py
- stock_analysis/service.py
- build_catalog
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
- label_request/routes.py
- authentication.py
- sale/models.py
- AppRepository
- database.py
- text
- Triage
- analytics/service.py
- restock.py
- is_superadmin
- json
- station/service.py
- UserType
- pg_tools.py
- teach/SKILL.md
- user/di.py
- n
- working_session_tracking/routes.py
- Process
- StockMovement
- shift_reports.py
- cart_removal_export.py
- indexes.py
- name
- branch_data/routes.py
- retail_admin/di.py
- fill.py
- mxik/service.py
- AppService
- MXSell Retail ↔ 1C integratsiya API
- API Endpoint'lar
- Codebase Design
- LoginTaken
- product/routes.py
- ro
- product_export.py
- During the session
- analytics/routes.py
- branch_setting/routes.py
- HTML Report Format
- C2Manager
- UserRepository
- sn
- template.sh
- device/routes.py
- control_session
- user.py
- update
- mxik/routes.py
- JsonDB
- Ma'lumotlar ombori xaritasi
- Ask Matt
- low_stock/service.py
- external_refs.py
- trace.py
- low_stock/routes.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- billing/worker.py
- models/app.py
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
- database_backup/routes.py
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- FastAPI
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
- diagnostics.py
- learn.py
- Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel
- promotion/routes.py
- <Questionnaire title>
- writing-shape/SKILL.md
- current_tenant_id
- user_detail
- exp.py
- cached_tenants
- Process
- ASLBelgisiService
- marking/routes.py
- ho
- writing-beats/SKILL.md
- loop-me/SKILL.md
- Reference
- _price_branch_view
- Sections
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- Jonli ulanish (realtime)
- ai_query
- migrate.py
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- .dispatch
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- 2f6b49a41d09_normalize_external_ids.py
- bus.py
- 2.6 STOCK — qoldiq
- mx-soft-distr
- env.py
- render_guide
- settings.py
- Multi-tenant: har kompaniyaga alohida baza
- category.py
- 5. Bitta filialni tozalash
- Savatdan o'chirilganlar
- k6f2c0d5e7a8_stock_history_any_increase.py
- alembic_version/models.py
- PromotionCategory
- desktop_updates_page
- Asosiy kassir — qaytarish va chekni bekor qilish
- diagnostics_json

## God Nodes (most connected - your core abstractions)
1. `User` - 398 edges
2. `tn` - 127 edges
3. `_redirect()` - 108 edges
4. `UserType` - 105 edges
5. `Product` - 84 edges
6. `Sale` - 82 edges
7. `Base` - 80 edges
8. `is_superadmin()` - 66 edges
9. `is_superadmin()` - 65 edges
10. `can_write()` - 62 edges

## Surprising Connections (you probably didn't know these)
- `Tashkiliy tuzilma` --references--> `name()`  [INFERRED]
  docs/DATABASE_MAP.md → apps/retail_admin/routes.py
- `Manba — Excel shabloni (`docs/shablon.xlsx`)` --references--> `name()`  [INFERRED]
  docs/MXIK_IMPORT.md → apps/retail_admin/routes.py
- `Kompaniyalar va Filiallar sahifalari — 2026-10-06` --references--> `_company_db()`  [INFERRED]
  docs/MULTI_TENANT.md → apps/retail_admin/routes.py
- `Bandlik (kim kassada) va smena (ochish/yopish)` --references--> `StationStatusResponse`  [INFERRED]
  docs/STATIONS.md → apps/station/schemas.py
- `Why shoehorn?` --references--> `as()`  [INFERRED]
  .agents/skills/migrate-to-shoehorn/SKILL.md → static/vendor/chart.umd.min.js

## Import Cycles
- None detected.

## Communities (216 total, 55 thin omitted)

### Community 0 - "sqlalchemy"
Cohesion: 0.02
Nodes (53): downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade(), upgrade() (+45 more)

### Community 1 - "User"
Cohesion: 0.05
Nodes (93): remember(), can_write(), _admin_display_name(), ai_ask(), analysis_template(), analysis_upload(), api_docs_ai_settings(), api_logs_clear() (+85 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (62): at(), b(), beforeDatasetDraw(), beforeDatasetsDraw(), ca, cn(), dn(), ea() (+54 more)

### Community 3 - "main"
Cohesion: 0.17
Nodes (15): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes, columns() (+7 more)

### Community 4 - "station/routes.py"
Cohesion: 0.07
Nodes (31): PosStation, _branch_names(), can_shift(), _claim(), close_station(), create_station(), delete_station(), is_main_cashier() (+23 more)

### Community 5 - "Request"
Cohesion: 0.07
Nodes (57): catalog_for(), guides_info(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page(), api_docs_category() (+49 more)

### Community 6 - "sync/services.py"
Cohesion: 0.05
Nodes (57): PaymentCreate, SaleItemCreate, _apply_branch_fiscal(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), _apply_write_offs(), _arr() (+49 more)

### Community 7 - "app.py"
Cohesion: 0.04
Nodes (35): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+27 more)

### Community 8 - "sync/routes.py"
Cohesion: 0.07
Nodes (23): explain_sync_error(), correct_from_1c(), delete_from_1c(), _doc_ids_suffix(), _log_message(), _problems(), sync_from_1c(), CatalogResponse (+15 more)

### Community 9 - "tenancy.py"
Cohesion: 0.05
Nodes (40): _default_engine_url(), _alembic_config_for(), alembic_head(), apply_indexes(), concurrent_index_statement(), create_database_if_missing(), create_tenant(), database_exists() (+32 more)

### Community 10 - "sale/services.py"
Cohesion: 0.07
Nodes (38): CustomerTransaction, apply_customer_balance(), MarkingCode, SaleReturnItem, _branch_external_id(), _branch_fiscal_configured(), cancel_sale(), _cashbox_code_map() (+30 more)

### Community 11 - "os"
Cohesion: 0.09
Nodes (18): _read_env(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest() (+10 more)

### Community 12 - "typing"
Cohesion: 0.17
Nodes (4): ResetAudit, Base, Company, CustomerBalance

### Community 13 - "clamp_limit"
Cohesion: 0.08
Nodes (32): list_desktop_app_versions(), Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification() (+24 more)

### Community 14 - "o"
Cohesion: 0.07
Nodes (24): Ae(), Bn(), _calculateBarIndexPixels(), _calculateBarValuePixels(), determineDataLimits(), g(), getLabelAndValue(), getLabelForValue() (+16 more)

### Community 15 - "User"
Cohesion: 0.07
Nodes (28): _assigned_or(), assigned_warehouse_ids(), company_branch_ids(), company_product_ids(), _own_branch_or_fallback(), price_row_visible(), scope_by_branch(), scope_by_product() (+20 more)

### Community 16 - "retail_admin/routes.py"
Cohesion: 0.04
Nodes (47): TenantBillingAudit, add_months(), billing_state(), next_due_after_payment(), parse_money(), backup_available(), is_superadmin(), api_docs_token() (+39 more)

### Community 17 - "supervisor.py"
Cohesion: 0.21
Nodes (5): SupervisorGrantUse, approver_id(), approver_name(), read_grant(), use_grant()

### Community 18 - "errors.py"
Cohesion: 0.11
Nodes (15): _envelope(), explain(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error() (+7 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (17): addBox(), configure(), d(), Di(), es(), generateLabels(), ke(), onClick() (+9 more)

### Community 20 - "Branch"
Cohesion: 0.16
Nodes (11): Branch, _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch(), BranchBase (+3 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 22 - "location/routes.py"
Cohesion: 0.14
Nodes (14): Location, batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations(), update_location() (+6 more)

### Community 23 - "product_history.py"
Cohesion: 0.10
Nodes (21): _between(), _cart_query(), _count(), counts(), csv_table(), _dec(), _fmt_money(), _fmt_qty() (+13 more)

### Community 25 - "stock_analysis/service.py"
Cohesion: 0.05
Nodes (41): ScaleSlot, StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis() (+33 more)

### Community 26 - "build_catalog"
Cohesion: 0.15
Nodes (10): search_terms(), build_catalog(), _build_op(), Catalog, Category, _description_html(), _fallback_purpose(), _first_paragraph() (+2 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (25): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+17 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.09
Nodes (20): export_data(), import_data(), serve_upload(), delete_all(), delete_file(), delete_prefix(), download_to_dir(), _env_num() (+12 more)

### Community 29 - "inRange"
Cohesion: 0.09
Nodes (27): 2.15 Qoldiq analizi — `POST /api/v1/stock-analysis/`, Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), ai(), average(), beforeDraw(), dataset() (+19 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.09
Nodes (28): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), company_for() (+20 more)

### Community 31 - "suggest.py"
Cohesion: 0.11
Nodes (20): _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights(), invalidate_cache() (+12 more)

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
Cohesion: 0.07
Nodes (36): scope_returns(), scope_sales(), Cashbox, Sale, SaleReturn, _attach_returned(), cancel_sale_endpoint(), create_cashbox() (+28 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "a"
Cohesion: 0.08
Nodes (23): a(), aa(), afterDatasetsUpdate(), afterDraw(), afterEvent(), afterInit(), afterUpdate(), Ba (+15 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "warehouse/routes.py"
Cohesion: 0.09
Nodes (29): Warehouse, _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse(), get_warehouse(), list_stock_movements(), list_warehouses() (+21 more)

### Community 40 - "api_docs.py"
Cohesion: 0.20
Nodes (17): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+9 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "authentication.py"
Cohesion: 0.09
Nodes (28): _as_int(), resolve_request_tenant(), tenant_from_token(), authenticate_websocket(), unified_websocket_handler(), authenticate(), _build_cache_data(), create_access_token() (+20 more)

### Community 43 - "sale/models.py"
Cohesion: 0.06
Nodes (28): FiscalStatus, PaymentStatus, PaymentType, SaleStatus, CashboxBase, CashboxResponse, CashboxUpdate, PaymentResponse (+20 more)

### Community 44 - "AppRepository"
Cohesion: 0.11
Nodes (9): AppRepository, CategoryRepository, VersionRepository, admin_dashboard(), get_stats(), CategoryService, DashboardService, StatsService (+1 more)

### Community 45 - "database.py"
Cohesion: 0.08
Nodes (11): AlembicVersion, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse, Config, _alembic_config() (+3 more)

### Community 46 - "text"
Cohesion: 0.08
Nodes (20): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+12 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "analytics/service.py"
Cohesion: 0.24
Nodes (18): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+10 more)

### Community 49 - "restock.py"
Cohesion: 0.13
Nodes (14): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+6 more)

### Community 50 - "is_superadmin"
Cohesion: 0.11
Nodes (25): is_superadmin(), BranchResponse, SecurityKey, create_company(), create_security_key(), delete_company(), delete_security_key(), get_company() (+17 more)

### Community 51 - "json"
Cohesion: 0.15
Nodes (14): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+6 more)

### Community 52 - "station/service.py"
Cohesion: 0.14
Nodes (18): _q2(), occupy_station(), _box_key(), broadcast_status(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), is_occupied() (+10 more)

### Community 53 - "UserType"
Cohesion: 0.07
Nodes (36): ActivityService, control_user_to_user(), create_supervisor_grant(), UserStatus, UserType, authenticate_any(), get_user_profile(), login() (+28 more)

### Community 54 - "pg_tools.py"
Cohesion: 0.27
Nodes (6): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key()

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "user/di.py"
Cohesion: 0.07
Nodes (27): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), subscribe_local() (+19 more)

### Community 57 - "n"
Cohesion: 0.06
Nodes (18): Be(), beforeUpdate(), e(), ei(), gi(), gn(), initialize(), je() (+10 more)

### Community 58 - "working_session_tracking/routes.py"
Cohesion: 0.18
Nodes (13): UserResponse, WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions() (+5 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "StockMovement"
Cohesion: 0.09
Nodes (17): preview_restock(), _apply_inventory_audits(), apply_stock_transfer(), warehouse_of(), _delete_outgoing(), delete_stock_documents(), delete_stock_transfers(), warehouse_id_of() (+9 more)

### Community 61 - "shift_reports.py"
Cohesion: 0.16
Nodes (14): ShiftReport, compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut() (+6 more)

### Community 62 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 63 - "indexes.py"
Cohesion: 0.36
Nodes (4): _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 64 - "name"
Cohesion: 0.15
Nodes (19): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+11 more)

### Community 65 - "branch_data/routes.py"
Cohesion: 0.15
Nodes (19): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+11 more)

### Community 66 - "retail_admin/di.py"
Cohesion: 0.08
Nodes (16): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_edit_mxik(), can_view(), clean_overrides() (+8 more)

### Community 67 - "fill.py"
Cohesion: 0.14
Nodes (11): apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan (+3 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.15
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "AppService"
Cohesion: 0.07
Nodes (18): admin_get_apps(), admin_delete_screenshot(), _check_app_access(), _delete_screenshot_file(), download_version(), get_app(), get_apps(), get_featured() (+10 more)

### Community 70 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.12
Nodes (16): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi (+8 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "LoginTaken"
Cohesion: 0.13
Nodes (12): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+4 more)

### Community 74 - "product/routes.py"
Cohesion: 0.06
Nodes (54): bind_company(), check_company_field(), scope_company(), scope_products(), Brand, Category, Product, ProductBarcode (+46 more)

### Community 75 - "ro"
Cohesion: 0.08
Nodes (16): ao(), Bi(), Ci(), co(), da(), Do(), Fi(), getBasePixel() (+8 more)

### Community 76 - "product_export.py"
Cohesion: 0.16
Nodes (13): is_bad_mxik(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status() (+5 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 79 - "branch_setting/routes.py"
Cohesion: 0.15
Nodes (11): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting() (+3 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 83 - "UserRepository"
Cohesion: 0.10
Nodes (14): UserRepository, admin_get_user(), admin_get_users(), get_me(), clear_data(), AuthService, _hash_password(), _verify_password() (+6 more)

### Community 84 - "sn"
Cohesion: 0.10
Nodes (3): addElements(), en, sn

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "device/routes.py"
Cohesion: 0.18
Nodes (11): company_user_ids(), Device, create_device(), delete_device(), get_device(), list_devices(), update_device(), DeviceBase (+3 more)

### Community 87 - "control_session"
Cohesion: 0.11
Nodes (17): claim_login(), control_session(), ControlUser, delete_tenant(), get_control_user(), get_control_user_by_id(), index_user(), login_conflict() (+9 more)

### Community 88 - "user.py"
Cohesion: 0.16
Nodes (8): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate

### Community 89 - "update"
Cohesion: 0.10
Nodes (9): as(), beforeLayout(), Go(), ns(), os(), rs(), ts(), update() (+1 more)

### Community 90 - "mxik/routes.py"
Cohesion: 0.11
Nodes (13): count_mxik(), fill_products(), import_mxik(), search_mxik(), suggest_mxik(), MxikCodeOut, MxikFillAmbiguous, MxikFillBad (+5 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.10
Nodes (19): 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 6. Butun bazani "noldan boshlash", 7. Nimaga tegmaslik kerak, 8. Tez-tez uchraydigan holatlar, Bitta filial nechta tovar ko'radi (+11 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "low_stock/service.py"
Cohesion: 0.17
Nodes (11): normalize_low_stock(), build_workbook(), _when(), branch_warehouses(), compute(), _f(), load_thresholds(), LowStockResult (+3 more)

### Community 95 - "external_refs.py"
Cohesion: 0.12
Nodes (7): _cashier_1c_id(), _cashier_name(), _ext(), _ext_via_sale(), _sale_field(), Payment, ReturnPayment

### Community 96 - "trace.py"
Cohesion: 0.08
Nodes (26): SaleRevision, _dec(), _mentions(), _name(), _q(), trace(), day(), flag() (+18 more)

### Community 97 - "low_stock/routes.py"
Cohesion: 0.13
Nodes (19): export_filename(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock(), get_thresholds(), list_low_stock() (+11 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.12
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "billing/worker.py"
Cohesion: 0.22
Nodes (7): TenantBilling, TenantPayment, _audit(), billing_cycle_once(), billing_worker_loop(), start_billing_worker(), ControlBase

### Community 101 - "models/app.py"
Cohesion: 0.27
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 102 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 103 - "autofill.py"
Cohesion: 0.10
Nodes (16): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+8 more)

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
Nodes (13): bs(), cs, ct(), ge(), hs, is(), ks(), ms() (+5 more)

### Community 114 - "database_backup/routes.py"
Cohesion: 0.16
Nodes (14): dump_tenant_database(), tool_env(), _clean_schema(), database_tools_status(), _ensure_backups_dir(), export_database(), _get_pg_tool(), import_database() (+6 more)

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
Cohesion: 0.07
Nodes (33): get_activities(), get_current_user(), _get_user_from_main_api_jwt(), require_admin(), admin_create_app(), admin_delete_app(), admin_get_app(), admin_toggle_publish() (+25 more)

### Community 120 - "receipt_template/routes.py"
Cohesion: 0.13
Nodes (14): BranchReceiptTemplate, branch_template_history(), can_publish(), get_branch_template(), _newest(), _out(), publish_branch_template(), _resolve_branch() (+6 more)

### Community 122 - "customer/routes.py"
Cohesion: 0.08
Nodes (28): company_ok(), Customer, CustomerTransactionType, _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_transaction() (+20 more)

### Community 123 - "Op"
Cohesion: 0.12
Nodes (5): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Jadval

### Community 124 - "_cid"
Cohesion: 0.06
Nodes (24): resolve_config(), api_docs_ai_ask(), api_docs_ai_status(), api_docs_ai_test(), _cashboxes_in_scope(), _cid(), _company_branch_ids_subq(), _company_user_ids_subq() (+16 more)

### Community 125 - "emitter.py"
Cohesion: 0.26
Nodes (6): _collect(), _discard(), _emit(), install(), _on_execute(), _tenant_of()

### Community 126 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 128 - "cart_removal/routes.py"
Cohesion: 0.09
Nodes (11): CartRemoval, describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult (+3 more)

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
Cohesion: 0.16
Nodes (22): Check, check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio(), check_mxik() (+14 more)

### Community 135 - "learn.py"
Cohesion: 0.18
Nodes (9): backfill_all(), backfill_session(), _canon(), count_choices(), remember_in(), _rows(), _run_backfill_logged(), schedule_backfill() (+1 more)

### Community 136 - "Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel"
Cohesion: 0.33
Nodes (5): API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 137 - "promotion/routes.py"
Cohesion: 0.06
Nodes (33): DiscountType, Promotion, PromotionKind, PromotionProduct, PromotionScope, create_promotion(), delete_promotion(), get_promotion() (+25 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "current_tenant_id"
Cohesion: 0.24
Nodes (6): branch_restock_page(), invalidate_user_caches(), invalidate_branch_sessions(), invalidate_user_session(), cache_delete(), current_tenant_id()

### Community 141 - "user_detail"
Cohesion: 0.10
Nodes (10): _branch_names_for_prices(), _managers_for(), _products_export_data(), role_order(), user_detail(), _user_warehouse_links(), _uw_view(), warehouse_quick_json() (+2 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "cached_tenants"
Cohesion: 0.15
Nodes (8): _login_slug(), _nav_tenants(), _username_candidates(), _username_suggestions(), _username_taken(), users_suggest_username(), compute(), cached_tenants()

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 147 - "marking/routes.py"
Cohesion: 0.19
Nodes (9): MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), MarkingCodeReceive, MarkingCodeResponse (+1 more)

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

### Community 155 - "_price_branch_view"
Cohesion: 0.33
Nodes (3): _money(), _price_branch_view(), _price_texts()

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

### Community 163 - "ai_query"
Cohesion: 0.17
Nodes (6): ai_query(), AIQueryRequest, _build_db_map(), _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 164 - "migrate.py"
Cohesion: 0.14
Nodes (10): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), forget_tenant_engine(), tenant_engine() (+2 more)

### Community 169 - ".dispatch"
Cohesion: 0.29
Nodes (3): TenantMiddleware, reset_current_tenant(), set_current_tenant()

### Community 170 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 172 - "bus.py"
Cohesion: 0.10
Nodes (16): _id_key(), last_id(), _memory_id(), _memory_put(), publish(), since(), stream_key(), realtime_events() (+8 more)

### Community 173 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 195 - "env.py"
Cohesion: 0.22
Nodes (4): do_run_migrations(), run_async_migrations(), run_migrations_offline(), run_migrations_online()

### Community 196 - "render_guide"
Cohesion: 0.12
Nodes (10): answer_html(), Guide, _guide_title(), md(), render_guide(), _walk(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan) (+2 more)

### Community 199 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.20
Nodes (9): after_delete_cleanup(), Admin panel, Env, Eski bazadan ko'chirish, Kompaniyalar va Filiallar sahifalari — 2026-10-06, Kompaniyani o'chirish — 2026-10-06, Multi-tenant: har kompaniyaga alohida baza, So'rov qaysi bazaga boradi (+1 more)

### Community 201 - "5. Bitta filialni tozalash"
Cohesion: 0.33
Nodes (6): 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash

### Community 202 - "Savatdan o'chirilganlar"
Cohesion: 0.40
Nodes (4): API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar

### Community 203 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1804 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **55 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `cart_removal/routes.py`, `MXSell Retail ↔ 1C integratsiya API`, `Savatdan o'chirilganlar`, `User`, `retail_admin/routes.py`?**
  _High betweenness centrality (0.176) - this node is a cross-community bridge._
- **Are the 342 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 342 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `sqlalchemy` be split into smaller, more focused modules?**
  _Cohesion score 0.021231422505307854 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `inRange` to `Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel`, `Savatdan o'chirilganlar`, `chart.umd.min.js`?**
  _High betweenness centrality (0.175) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.050762527233115466 - nodes in this community are weakly interconnected._
- **Why does `API` connect `Savatdan o'chirilganlar` to `MXSell'dan ma'lumot olish — sodda qo'llanma`, `inRange`?**
  _High betweenness centrality (0.167) - this node is a cross-community bridge._