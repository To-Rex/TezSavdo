# Graph Report - MXSellBackend  (2026-10-26)

## Corpus Check
- 419 files · ~438,389 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5776 nodes · 17115 edges · 279 communities (174 shown, 105 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 1240 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `1d0a09ec`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- CategoryRepository
- retail_admin/routes.py
- chart.umd.min.js
- inRange
- user/routes.py
- Request
- receipt_template/routes.py
- main
- product_export.py
- working_session_tracking/routes.py
- sale/services.py
- sync/services.py
- branch_data/routes.py
- l
- apps/routes.py
- cached_tenants
- user_manager_routes.py
- app.py
- tn
- MXSell Retail ↔ 1C integratsiya API
- VersionRepository
- tenant_middleware.py
- apikey/service.py
- user/di.py
- stock_analysis/routes.py
- restock.py
- station/schemas.py
- minio_storage.py
- tenancy.py
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- .getDatasetMeta
- app_version/routes.py
- a
- Issue tracker: GitHub
- no_barcode.py
- label_request/routes.py
- MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari
- mobile_routes.py
- Sale
- compute
- yn
- Triage
- product/routes.py
- user_detail
- web_routes.py
- retail_admin/di.py
- Sections
- User
- promotion/routes.py
- teach/SKILL.md
- UserType
- n
- company/routes.py
- Process
- catalog_service.py
- error_response
- UserRepository
- notification/routes.py
- name
- text
- rules.py
- fill.py
- mxik/service.py
- success_response
- alembic_version/routes.py
- API Endpoint'lar
- Codebase Design
- fiscal/routes.py
- sale/routes.py
- BaseModel
- sqlalchemy
- During the session
- analytics/routes.py
- ro
- HTML Report Format
- stock_analysis/service.py
- re
- Branch
- sn
- template.sh
- routers/auth.py
- customer/routes.py
- activity_service.py
- xt
- Asosiy kassir — qaytarish va chekni bekor qilish
- CartRemoval
- Ma'lumotlar ombori xaritasi
- Ask Matt
- middleware/auth.py
- BaseModel
- autofill.py
- station/service.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- sqlalchemy_ext_asyncio
- mxik/routes.py
- BaseModel
- AppRepository
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- s
- customer/schemas.py
- delete_tenant
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- pg_tools.py
- is_superadmin
- authentication.py
- cashback/service.py
- DesktopAppVersion
- branch/reset.py
- ControlBase
- zt
- bridge/routes.py
- C2Manager
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- diagnostics.py
- device/routes.py
- Umumiy qoidalar
- settings.py
- <Questionnaire title>
- writing-shape/SKILL.md
- _apply_product_update
- api_docs.py
- exp.py
- sync/routes.py
- Process
- mobile_service.py
- scope_sales
- ho
- writing-beats/SKILL.md
- product_history.py
- loop-me/SKILL.md
- Reference
- process_pending_once
- 3. Kompaniyalar va korporativ
- learn.py
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- trace
- _cid
- database_backup/routes.py
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- Op
- _emit
- mx-soft-distr
- os
- example_value
- Process
- scope_returns
- translit.py
- answer_html
- current_tenant_id
- indexes.py
- 3. B yo'nalish — MXSell → 1C (operatsiyalar)
- _price_branch_view
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- marking/routes.py
- category.py
- asyncio
- _company_choices
- 2.6 STOCK — qoldiq
- mxik/models.py
- update_sale_endpoint
- _cashier_1c_id
- _analysis_row_view
- _cashier_name
- bus.py
- csv_table
- Multi-tenant: har kompaniyaga alohida baza
- update_device
- apply_indexes
- low_stock/routes.py
- _qty
- user/jwt_handler.py
- User
- sms_providers.py

## God Nodes (most connected - your core abstractions)
1. `User` - 301 edges
2. `tn` - 127 edges
3. `_redirect()` - 127 edges
4. `UserType` - 93 edges
5. `is_superadmin()` - 81 edges
6. `can_write()` - 74 edges
7. `Base` - 69 edges
8. `is_superadmin()` - 66 edges
9. `_render()` - 64 edges
10. `Product` - 63 edges

## Surprising Connections (you probably didn't know these)
- `Startup va migratsiya` --references--> `create_all_tables()`  [INFERRED]
  docs/MULTI_TENANT.md → config/database.py
- `Kompaniyalar va Filiallar sahifalari — 2026-10-06` --references--> `_company_db()`  [INFERRED]
  docs/MULTI_TENANT.md → apps/retail_admin/routes.py
- `Bandlik (kim kassada) va smena (ochish/yopish)` --references--> `StationStatusResponse`  [INFERRED]
  docs/STATIONS.md → apps/station/schemas.py
- `2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish` --references--> `to()`  [INFERRED]
  docs/1C_RETAIL_API.md → static/vendor/chart.umd.min.js
- `Ishlash rejimi va chegaralar (tezlik, katta ma'lumot)` --references--> `_shift_stock()`  [INFERRED]
  docs/DEPLOY.md → apps/sync/services.py

## Import Cycles
- None detected.

## Communities (279 total, 105 thin omitted)

### Community 0 - "CategoryRepository"
Cohesion: 0.15
Nodes (7): CategoryRepository, admin_dashboard(), get_categories(), get_stats(), CategoryService, DashboardService, StatsService

### Community 1 - "retail_admin/routes.py"
Cohesion: 0.05
Nodes (112): remember(), can_write(), _admin_display_name(), ai_ask(), analysis_template(), analysis_trace_page(), analysis_upload(), api_keys_block() (+104 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (60): Hodisalar, Oqim (Redis), ai(), at(), b(), beforeLayout(), beforeUpdate(), ca (+52 more)

### Community 3 - "inRange"
Cohesion: 0.12
Nodes (22): Qoldiqni tuzatish — uch yo'l, API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel, average(), dataset() (+14 more)

### Community 4 - "user/routes.py"
Cohesion: 0.10
Nodes (19): get_activities(), ActivityService, create_jwt_tokens(), account_block_reason(), control_user_to_user(), authenticate_any(), get_user_profile(), login() (+11 more)

### Community 5 - "Request"
Cohesion: 0.07
Nodes (64): backup_available(), guides_info(), ai_page(), analysis_detail(), analysis_page(), api_docs_category(), api_docs_guide(), api_docs_page() (+56 more)

### Community 6 - "receipt_template/routes.py"
Cohesion: 0.08
Nodes (21): branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting(), BranchSettingIn (+13 more)

### Community 7 - "main"
Cohesion: 0.22
Nodes (12): ControlUser, dispose_all(), get_control_user(), get_control_user_by_id(), columns(), copy_table(), main(), _pg() (+4 more)

### Community 8 - "product_export.py"
Cohesion: 0.16
Nodes (13): bad_mxik_reason(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status() (+5 more)

### Community 9 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (11): create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse, WorkingSessionBase (+3 more)

### Community 11 - "sale/services.py"
Cohesion: 0.04
Nodes (48): CustomerTransaction, accept_order(), apply_customer_balance(), FiscalStatus, PaymentStatus, PaymentType, ReturnPayment, SaleRevision (+40 more)

### Community 12 - "sync/services.py"
Cohesion: 0.03
Nodes (78): _apply_branch_fiscal(), _apply_inventory_audits(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), apply_stock_transfer(), warehouse_of(), _apply_write_offs() (+70 more)

### Community 13 - "branch_data/routes.py"
Cohesion: 0.09
Nodes (30): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+22 more)

### Community 14 - "l"
Cohesion: 0.08
Nodes (29): Ae(), Bn(), buildTicks(), _calculateBarIndexPixels(), _calculateBarValuePixels(), getLabelAndValue(), getLabelForValue(), getMaxOverflow() (+21 more)

### Community 16 - "cached_tenants"
Cohesion: 0.10
Nodes (13): _api_keys_context(), api_logs_page(), branch_update(), _company_db(), customer_account_detail(), _login_slug(), _nav_tenants(), _tenant_label() (+5 more)

### Community 17 - "user_manager_routes.py"
Cohesion: 0.08
Nodes (22): user_update(), invalidate_user_caches(), create_user(), delete_user(), get_user(), list_users(), require_admin_or_manager(), require_manager_may_touch() (+14 more)

### Community 18 - "app.py"
Cohesion: 0.05
Nodes (33): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+25 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (16): addBox(), configure(), d(), Ie(), ke(), Ni(), Pn(), Qs() (+8 more)

### Community 20 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.13
Nodes (13): 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya (+5 more)

### Community 21 - "VersionRepository"
Cohesion: 0.12
Nodes (4): VersionRepository, VersionService, MinioJsonDB, slugify()

### Community 22 - "tenant_middleware.py"
Cohesion: 0.17
Nodes (7): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, is_jwt_token(), reset_current_tenant(), set_current_tenant()

### Community 23 - "apikey/service.py"
Cohesion: 0.17
Nodes (10): ApiKey, generate_key(), hash_key(), authenticate(), create_key(), decrypt_key(), encrypt_key(), _fernet() (+2 more)

### Community 24 - "user/di.py"
Cohesion: 0.23
Nodes (11): _branch_from_cache(), _branch_to_cache(), _cache_to_user(), get_current_user(), get_current_user_by_token(), get_optional_current_user(), _resolve_api_key_user(), _resolve_user_by_id() (+3 more)

### Community 25 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (17): StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses() (+9 more)

### Community 26 - "restock.py"
Cohesion: 0.14
Nodes (13): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), list_dumps() (+5 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (25): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+17 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.10
Nodes (17): export_data(), import_data(), serve_upload(), delete_all(), delete_prefix(), download_to_dir(), _env_num(), _get_client() (+9 more)

### Community 29 - "tenancy.py"
Cohesion: 0.06
Nodes (34): Config, _alembic_config(), _default_engine_url(), _alembic_config_for(), alembic_head(), create_database_if_missing(), create_tenant(), database_exists() (+26 more)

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

### Community 35 - ".getDatasetMeta"
Cohesion: 0.10
Nodes (12): beforeDatasetDraw(), beforeDatasetsDraw(), beforeDraw(), da(), getBasePixel(), io(), no(), oa() (+4 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.06
Nodes (36): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+28 more)

### Community 37 - "a"
Cohesion: 0.07
Nodes (26): a(), aa(), afterDatasetsUpdate(), afterDraw(), afterEvent(), afterInit(), afterUpdate(), Ba (+18 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 40 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari"
Cohesion: 0.06
Nodes (33): 10. Ilova uchun ish oqimi (xulosa), 11.1. QR orqali mijozni kompaniyaga biriktirish, 11. Kassa uchun: QR bilan mijoz biriktirish (kassir tokeni), 1.1. Kod so'rash, 1.2. Kodni tasdiqlash (kirish), 1.3. Tokenni yangilash, 1. Kirish (Auth), 4.1. Kompaniya katalogi (+25 more)

### Community 43 - "mobile_routes.py"
Cohesion: 0.09
Nodes (46): add_address(), add_employee(), add_supplier(), AddressCreate, admin_account_update(), admin_accounts(), admin_assign_delivery(), admin_deliveries() (+38 more)

### Community 44 - "Sale"
Cohesion: 0.18
Nodes (20): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+12 more)

### Community 45 - "compute"
Cohesion: 0.16
Nodes (11): compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut(), _name() (+3 more)

### Community 46 - "yn"
Cohesion: 0.10
Nodes (7): determineDataLimits(), es(), generateLabels(), j(), pt(), So, yn()

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "product/routes.py"
Cohesion: 0.11
Nodes (27): bind_company(), is_superadmin(), price_row_visible(), scope_company(), scope_prices(), scope_products(), add_barcode(), barcode_cache_key() (+19 more)

### Community 49 - "user_detail"
Cohesion: 0.07
Nodes (14): clean_overrides(), role_access(), _branch_names_for_prices(), _managers_for(), _products_export_data(), role_order(), user_admin_access(), user_detail() (+6 more)

### Community 50 - "web_routes.py"
Cohesion: 0.18
Nodes (35): _account(), _active_link(), addresses_add(), addresses_page(), addresses_remove(), _balances(), _branch_names_for_orders(), cashback_page() (+27 more)

### Community 51 - "retail_admin/di.py"
Cohesion: 0.11
Nodes (13): access_of(), AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_edit_mxik(), can_view(), get_admin_user() (+5 more)

### Community 52 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 53 - "User"
Cohesion: 0.07
Nodes (38): company_branch_ids(), scope_by_branch(), PosStation, _branch_names(), can_shift(), _check_branch(), _claim(), close_station() (+30 more)

### Community 54 - "promotion/routes.py"
Cohesion: 0.10
Nodes (23): company_product_ids(), scope_promotion_refs(), DiscountType, Promotion, PromotionCategory, PromotionKind, PromotionScope, create_promotion() (+15 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "UserType"
Cohesion: 0.12
Nodes (17): BranchBase, BranchCreate, BranchFiscalFields, BranchResponse, CompanyResponse, UserStatus, UserType, JwtTokenResponse (+9 more)

### Community 57 - "n"
Cohesion: 0.08
Nodes (14): Be(), ei(), fn(), gn(), je(), n(), ne(), numeric() (+6 more)

### Community 58 - "company/routes.py"
Cohesion: 0.13
Nodes (20): Company, SecurityKey, create_company(), create_security_key(), delete_company(), delete_security_key(), get_company(), get_security_key() (+12 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "catalog_service.py"
Cohesion: 0.31
Nodes (3): build_order_items(), catalog_products(), effective_prices()

### Community 61 - "error_response"
Cohesion: 0.17
Nodes (14): admin_create_app(), admin_update_app(), admin_create_version(), admin_delete_version(), admin_update_version(), _check_app_access(), _update_profile_impl(), upload_apk() (+6 more)

### Community 62 - "UserRepository"
Cohesion: 0.08
Nodes (17): UserRepository, admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), get_me(), clear_data() (+9 more)

### Community 63 - "notification/routes.py"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 64 - "name"
Cohesion: 0.10
Nodes (25): sales_agg(), name(), scope(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno) (+17 more)

### Community 65 - "text"
Cohesion: 0.10
Nodes (7): text(), ensure_scale_indexes(), ensure_control_schema(), _apply(), _ensure_tenant_id_sequence(), rebuild_user_index_logged(), TenantIdTests

### Community 66 - "rules.py"
Cohesion: 0.09
Nodes (12): dec(), money(), normalize_days(), normalize_kind(), normalize_scope(), normalize_time(), qty_text(), rule_text() (+4 more)

### Community 67 - "fill.py"
Cohesion: 0.14
Nodes (11): apply_fill(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan, is_bad_mxik() (+3 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.15
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "success_response"
Cohesion: 0.12
Nodes (17): admin_get_app(), admin_get_apps(), download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated() (+9 more)

### Community 70 - "alembic_version/routes.py"
Cohesion: 0.18
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 74 - "sale/routes.py"
Cohesion: 0.11
Nodes (11): cashbox_report(), _debt_exists(), delete_cashbox(), _filter_sales(), _naive(), sales_summary(), filtered(), SaleCancelRequest (+3 more)

### Community 75 - "BaseModel"
Cohesion: 0.09
Nodes (13): BarcodeCreate, BrandBase, BrandCreate, BrandResponse, BrandUpdate, CategoryBase, CategoryCreate, CategoryResponse (+5 more)

### Community 76 - "sqlalchemy"
Cohesion: 0.02
Nodes (80): _build_db_map(), ResetAudit, _ext(), _sale_field(), Base, Customer, CustomerBalance, Device (+72 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 79 - "ro"
Cohesion: 0.08
Nodes (11): ao(), Bi(), Ci(), co(), cs, Do(), Fi(), hs (+3 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "stock_analysis/service.py"
Cohesion: 0.12
Nodes (21): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+13 more)

### Community 82 - "re"
Cohesion: 0.19
Nodes (5): ai_query(), AIQueryRequest, _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 83 - "Branch"
Cohesion: 0.20
Nodes (9): check_company_field(), Branch, _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch() (+1 more)

### Community 84 - "sn"
Cohesion: 0.09
Nodes (5): addElements(), en, removeBox(), sn, stop()

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "routers/auth.py"
Cohesion: 0.11
Nodes (13): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+5 more)

### Community 87 - "customer/routes.py"
Cohesion: 0.09
Nodes (21): company_ok(), ensure_account_and_link(), attach_customer_by_qr(), AttachByQr, _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer() (+13 more)

### Community 89 - "xt"
Cohesion: 0.06
Nodes (21): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+13 more)

### Community 91 - "CartRemoval"
Cohesion: 0.11
Nodes (10): CartRemoval, describe(), list_cart_removals(), _naive(), push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult (+2 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.08
Nodes (25): 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish (+17 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "middleware/auth.py"
Cohesion: 0.24
Nodes (4): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), health_check()

### Community 95 - "BaseModel"
Cohesion: 0.22
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 96 - "autofill.py"
Cohesion: 0.10
Nodes (16): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+8 more)

### Community 97 - "station/service.py"
Cohesion: 0.17
Nodes (16): _q2(), _q3(), _box_key(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), _merge_cashboxes(), _public_cashboxes() (+8 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.14
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "sqlalchemy_ext_asyncio"
Cohesion: 0.06
Nodes (22): Location, authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations() (+14 more)

### Community 101 - "mxik/routes.py"
Cohesion: 0.11
Nodes (13): count_mxik(), fill_products(), import_mxik(), search_mxik(), suggest_mxik(), MxikCodeOut, MxikFillAmbiguous, MxikFillBad (+5 more)

### Community 102 - "BaseModel"
Cohesion: 0.04
Nodes (53): explain(), OrderItemCreate, PackageCodeItem, CashboxReorder, CashboxUpdate, PaymentResponse, RestoredStock, ReturnItemCreate (+45 more)

### Community 103 - "AppRepository"
Cohesion: 0.14
Nodes (9): AppRepository, admin_delete_app(), admin_toggle_publish(), _check_app_access(), admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file() (+1 more)

### Community 104 - "Steps"
Cohesion: 0.15
Nodes (12): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+4 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "dataclasses"
Cohesion: 0.10
Nodes (12): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms(), build_workbook(), export_filename() (+4 more)

### Community 107 - "api_log/service.py"
Cohesion: 0.10
Nodes (20): ApiLogMiddleware, _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled() (+12 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 112 - "s"
Cohesion: 0.07
Nodes (27): Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), bo, bs(), ct(), g(), ge() (+19 more)

### Community 113 - "customer/schemas.py"
Cohesion: 0.15
Nodes (9): CustomerTransactionType, CustomerBalanceResponse, CustomerBase, CustomerCreate, CustomerResponse, CustomerTransactionCreate, CustomerTransactionResponse, CustomerUpdate (+1 more)

### Community 114 - "delete_tenant"
Cohesion: 0.10
Nodes (11): delete_tenant(), drop_tenant_database(), ensure_runtime_columns(), ensure_runtime_tables(), ensure_tenant_runtime(), forget_tenant_engine(), missing_runtime_columns(), _runtime_tables() (+3 more)

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.08
Nodes (24): cashier_name(), API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar, 1. Tizim qanday ishlaydi — bir qarashda (+16 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "de"
Cohesion: 0.21
Nodes (4): ce(), de, dt(), he()

### Community 119 - "pg_tools.py"
Cohesion: 0.24
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 120 - "is_superadmin"
Cohesion: 0.04
Nodes (45): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+37 more)

### Community 122 - "authentication.py"
Cohesion: 0.22
Nodes (12): authenticate(), _build_cache_data(), create_access_token(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache(), get_expiration_date() (+4 more)

### Community 123 - "cashback/service.py"
Cohesion: 0.24
Nodes (7): CashbackRule, CustomerBonusTransaction, accrue_for_sale(), active_rules(), money(), qualifies(), rule_bonus()

### Community 124 - "DesktopAppVersion"
Cohesion: 0.20
Nodes (8): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), DesktopAppVersion, tenant_engine()

### Community 125 - "branch/reset.py"
Cohesion: 0.14
Nodes (9): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+1 more)

### Community 126 - "ControlBase"
Cohesion: 0.17
Nodes (9): CustomerAddress, CustomerCompanyLink, CustomerFavorite, CustomerOrder, CustomerOrderItem, CustomerSupplier, create_order(), OrderCreate (+1 more)

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 128 - "bridge/routes.py"
Cohesion: 0.15
Nodes (12): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), after_delete_cleanup() (+4 more)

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
Cohesion: 0.14
Nodes (24): Check, check_api_log(), check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio() (+16 more)

### Community 135 - "device/routes.py"
Cohesion: 0.20
Nodes (8): create_device(), delete_device(), get_device(), list_devices(), DeviceBase, DeviceCreate, DeviceResponse, DeviceUpdate

### Community 136 - "Umumiy qoidalar"
Cohesion: 0.25
Nodes (8): Buyurtma holatlari (`status`), Hisob rollari (`account.role`), Hisob turlari (`account.kind`), Korporativ xodim rollari (`link.role`), OTP qoidalari, Telefon formati, Umumiy qoidalar, Xatolar

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "_apply_product_update"
Cohesion: 0.15
Nodes (7): _apply_product_update(), _clean_codes(), _resolve_ref_by_external(), update_brand(), update_category(), update_product(), update_product_by_external()

### Community 141 - "api_docs.py"
Cohesion: 0.10
Nodes (18): build_catalog(), _build_op(), Catalog, catalog_for(), Category, _description_html(), _fallback_purpose(), _first_paragraph() (+10 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "sync/routes.py"
Cohesion: 0.04
Nodes (43): explain_sync_error(), _assigned_or(), assigned_warehouse_ids(), _own_branch_or_fallback(), scope_by_warehouse(), scope_warehouses(), sees_every_warehouse(), user_branch_id() (+35 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "mobile_service.py"
Cohesion: 0.14
Nodes (13): CustomerAccount, CustomerOtp, verify(), VerifyRequest, account_tokens(), add_employee(), links_for(), normalize_phone() (+5 more)

### Community 147 - "scope_sales"
Cohesion: 0.25
Nodes (9): scope_sales(), _attach_returned(), get_sale(), get_sale_by_external(), list_cashboxes(), list_sales(), lookup_sale(), sale_history() (+1 more)

### Community 150 - "ho"
Cohesion: 0.06
Nodes (13): buildLookupTable(), _generate(), getDecimalForValue(), _getTimestampsForTable(), getValueForPixel(), ho(), init(), initOffsets() (+5 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 152 - "product_history.py"
Cohesion: 0.05
Nodes (36): BranchSetting, normalize_low_stock(), list_expiring(), branch_warehouses(), compute(), _f(), load_thresholds(), save_thresholds() (+28 more)

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "process_pending_once"
Cohesion: 0.29
Nodes (5): _config(), process_pending_once(), one(), start_sync_worker(), sync_worker_loop()

### Community 156 - "3. Kompaniyalar va korporativ"
Cohesion: 0.22
Nodes (9): 3.1. Mening kompaniyalarim, 3.1a. Kompaniya filiallari (do'konlar), 3.2. Xodimlar ro'yxati, 3.3. Xodim qo'shish, 3.4. Xodimni o'chirish, 3.5. O'z yetkazib beruvchilarim, 3.6. Yetkazib beruvchi qo'shish, 3.7. Yetkazib beruvchini o'chirish (+1 more)

### Community 157 - "learn.py"
Cohesion: 0.22
Nodes (8): backfill_all(), backfill_session(), _canon(), count_choices(), remember_in(), _rows(), _run_backfill_logged(), schedule_backfill()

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

### Community 162 - "trace"
Cohesion: 0.18
Nodes (10): _dec(), _mentions(), _name(), _q(), trace(), day(), flag(), pseudo() (+2 more)

### Community 163 - "_cid"
Cohesion: 0.06
Nodes (26): company_for(), resolve_config(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test(), _cashboxes_in_scope(), _cid() (+18 more)

### Community 164 - "database_backup/routes.py"
Cohesion: 0.36
Nodes (6): _clean_schema(), _ensure_backups_dir(), import_database(), import_database_by_password(), _perform_import(), dispose_engine()

### Community 169 - "Op"
Cohesion: 0.10
Nodes (8): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, API, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 170 - "_emit"
Cohesion: 0.31
Nodes (6): _collect(), _discard(), _emit(), install(), _on_execute(), _tenant_of()

### Community 195 - "os"
Cohesion: 0.08
Nodes (19): _read_env(), app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest(), list_desktop_app_versions() (+11 more)

### Community 196 - "example_value"
Cohesion: 0.21
Nodes (15): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+7 more)

### Community 198 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

### Community 200 - "scope_returns"
Cohesion: 0.29
Nodes (6): company_user_ids(), scope_returns(), get_return(), list_returns(), _mark_returns_pulled(), _return_query()

### Community 201 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 202 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 203 - "current_tenant_id"
Cohesion: 0.19
Nodes (8): accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff(), branch_restock_page(), tenants_page(), current_tenant_id()

### Community 204 - "indexes.py"
Cohesion: 0.36
Nodes (4): _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 206 - "3. B yo'nalish — MXSell → 1C (operatsiyalar)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 207 - "_price_branch_view"
Cohesion: 0.29
Nodes (4): _accept(), _money(), _price_branch_view(), _price_texts()

### Community 209 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 211 - "marking/routes.py"
Cohesion: 0.12
Nodes (12): scope_by_product(), ASLBelgisiService, MarkingCode, MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write() (+4 more)

### Community 217 - "asyncio"
Cohesion: 0.09
Nodes (16): extract_sale_movements(), _audit_counts(), CompanyResetPreview, dump_tenant_database(), preview_company_reset(), count(), reset_company(), _restart_sequences() (+8 more)

### Community 219 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 238 - "bus.py"
Cohesion: 0.06
Nodes (26): _id_key(), last_id(), _memory_id(), _memory_put(), publish(), since(), stream_key(), subscribe_local() (+18 more)

### Community 241 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.14
Nodes (15): companies(), 2.1. Mening profilim, 2.2. Profilni tahrirlash, 2.3. Balanslar (qarz), 2.4. QR kod (kassa skanerlashi uchun), 2.5. Kashbek, 2. Profil va balans, Admin panel (+7 more)

### Community 245 - "apply_indexes"
Cohesion: 0.15
Nodes (8): apply_indexes(), concurrent_index_statement(), drop_invalid_indexes(), index_name_of(), missing_index_statements(), read_tenant_state(), TenantState, verify()

### Community 246 - "low_stock/routes.py"
Cohesion: 0.11
Nodes (22): build_workbook(), export_filename(), _when(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock() (+14 more)

### Community 251 - "user/jwt_handler.py"
Cohesion: 0.16
Nodes (11): create_access_token(), create_refresh_token(), create_supervisor_grant(), _create_token(), decode_token(), verify_refresh_token(), verify_supervisor_grant(), approver_id() (+3 more)

### Community 253 - "User"
Cohesion: 0.14
Nodes (9): cancel_sale_endpoint(), _check_cashbox_branch(), create_cashbox(), create_return(), create_sale(), is_main_cashier(), reorder_cashboxes(), _require_sale_role() (+1 more)

### Community 313 - "sms_providers.py"
Cohesion: 0.21
Nodes (4): get_provider(), LogProvider, SmsProvider, XabarchiProvider

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2007 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **105 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `q()` connect `inRange` to `name`, `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.201) - this node is a cross-community bridge._
- **Are the 242 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 242 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `retail_admin/routes.py` be split into smaller, more focused modules?**
  _Cohesion score 0.049922360248447206 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `retail_admin/routes.py`, `sqlalchemy_ext_asyncio`, `3. B yo'nalish — MXSell → 1C (operatsiyalar)`, `User`, `CartRemoval`?**
  _High betweenness centrality (0.191) - this node is a cross-community bridge._
- **Should `chart.umd.min.js` be split into smaller, more focused modules?**
  _Cohesion score 0.028343023255813952 - nodes in this community are weakly interconnected._
- **Why does `API` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `inRange`?**
  _High betweenness centrality (0.188) - this node is a cross-community bridge._