# Graph Report - MXSellBackend  (2026-10-18)

## Corpus Check
- 394 files · ~401,304 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5306 nodes · 16024 edges · 203 communities (157 shown, 46 thin omitted)
- Extraction: 90% EXTRACTED · 10% INFERRED · 0% AMBIGUOUS · INFERRED: 1656 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `5f886175`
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
- typing
- notification/routes.py
- da
- clamp_limit
- is_superadmin
- use_grant
- errors.py
- tn
- Branch
- fiscal/routes.py
- location/routes.py
- product_history.py
- stock_analysis/service.py
- api_docs.py
- station/schemas.py
- minio_storage.py
- inRange
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- .read
- sale/routes.py
- UserType
- a
- Issue tracker: GitHub
- warehouse/routes.py
- example_value
- label_request/routes.py
- Ba
- sale/schemas.py
- VersionRepository
- oo
- company/reset.py
- Triage
- analytics/service.py
- restock.py
- User
- no_barcode.py
- station/service.py
- user/di.py
- pg_tools.py
- teach/SKILL.md
- admin_apps.py
- n
- working_session_tracking/routes.py
- Process
- list_cart_removals
- shift_reports.py
- cart_removal_export.py
- indexes.py
- name
- branch_data/routes.py
- retail_admin/di.py
- fill.py
- mxik/service.py
- AppService
- 3. B yo'nalish — MXSell → 1C (operatsiyalar)
- API Endpoint'lar
- Codebase Design
- LoginTaken
- product/routes.py
- ro
- product_export.py
- During the session
- analytics/routes.py
- CustomerBase
- HTML Report Format
- C2Manager
- UserRepository
- sn
- template.sh
- get_user_profile
- tenancy.py
- routers/auth.py
- xt
- get_async_session
- JsonDB
- Ma'lumotlar ombori xaritasi
- Ask Matt
- mxik/schemas.py
- AppRepository
- SaleReturn
- low_stock/routes.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- MXSell Retail ↔ 1C integratsiya API
- models/app.py
- trace
- autofill.py
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- s
- _perform_import
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- success_response
- json
- customer/routes.py
- Op
- _cid
- Product
- translit.py
- zt
- CartRemoval
- Qoldiq analizi (admin panel)
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- asyncio
- learn.py
- scope
- promotion/routes.py
- <Questionnaire title>
- writing-shape/SKILL.md
- Process
- user_detail
- exp.py
- api_logs_page
- Process
- ASLBelgisiService
- pydantic
- o
- writing-beats/SKILL.md
- loop-me/SKILL.md
- Reference
- retail_admin/routes.py
- Sections
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- 2. Jadvallar ro'yxati
- ai_query/routes.py
- text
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
- answer_html
- tenant_engine_sync
- Multi-tenant: har kompaniyaga alohida baza
- k6f2c0d5e7a8_stock_history_any_increase.py
- Asosiy kassir — qaytarish va chekni bekor qilish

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
- `Admin panel` --references--> `cached_tenants()`  [INFERRED]
  docs/MULTI_TENANT.md → config/tenancy.py
- `Startup va migratsiya` --references--> `create_all_tables()`  [INFERRED]
  docs/MULTI_TENANT.md → config/database.py

## Import Cycles
- None detected.

## Communities (203 total, 46 thin omitted)

### Community 0 - "sqlalchemy"
Cohesion: 0.02
Nodes (53): downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade(), upgrade() (+45 more)

### Community 1 - "User"
Cohesion: 0.05
Nodes (90): barcode_cache_key(), can_write(), _admin_display_name(), ai_ask(), analysis_upload(), api_logs_clear(), app_create(), app_delete() (+82 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (53): at(), b(), beforeDatasetDraw(), beforeDatasetsDraw(), buildLookupTable(), cn(), dn(), ea() (+45 more)

### Community 3 - "main"
Cohesion: 0.21
Nodes (12): _default_engine_url(), create_tenant(), dispose_all(), tenant_db_name(), columns(), copy_table(), main(), _pg() (+4 more)

### Community 4 - "station/routes.py"
Cohesion: 0.08
Nodes (29): _branch_names(), can_shift(), _check_branch(), close_station(), create_station(), delete_station(), is_main_cashier(), list_stations() (+21 more)

### Community 5 - "Request"
Cohesion: 0.08
Nodes (54): catalog_for(), guides_info(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page(), api_docs_category() (+46 more)

### Community 6 - "sync/services.py"
Cohesion: 0.04
Nodes (75): SaleItemCreate, _apply_branch_fiscal(), _apply_inventory_audits(), apply_scale_slots(), _apply_stock_documents(), _apply_stock_snapshots(), apply_stock_transfer(), warehouse_of() (+67 more)

### Community 7 - "app.py"
Cohesion: 0.05
Nodes (33): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+25 more)

### Community 8 - "sync/routes.py"
Cohesion: 0.06
Nodes (35): explain(), explain_sync_error(), _looks_uzbek(), _sync_reason(), translate_fragment(), CustomerResponse, ProductResponse, SaleCreate (+27 more)

### Community 9 - "Tenant"
Cohesion: 0.08
Nodes (23): 7. Verify, _alembic_config_for(), alembic_head(), apply_indexes(), concurrent_index_statement(), drop_invalid_indexes(), _engine_for(), ensure_company_row() (+15 more)

### Community 10 - "sale/services.py"
Cohesion: 0.06
Nodes (38): CustomerTransaction, CustomerTransactionType, apply_customer_balance(), MarkingCode, ReturnPayment, SaleReturnItem, _branch_external_id(), _branch_fiscal_configured() (+30 more)

### Community 11 - "os"
Cohesion: 0.09
Nodes (18): _read_env(), DesktopAppVersion, app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest() (+10 more)

### Community 12 - "typing"
Cohesion: 0.09
Nodes (9): App, Version, ResetAudit, Base, CustomerBalance, CustomerBalanceResponse, SaleRevision, ShiftReport (+1 more)

### Community 13 - "notification/routes.py"
Cohesion: 0.10
Nodes (29): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+21 more)

### Community 14 - "da"
Cohesion: 0.08
Nodes (25): Ae(), beforeLayout(), Bn(), buildTicks(), ca, _calculateBarIndexPixels(), _calculateBarValuePixels(), da() (+17 more)

### Community 15 - "clamp_limit"
Cohesion: 0.08
Nodes (19): list_desktop_app_versions(), StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis() (+11 more)

### Community 16 - "is_superadmin"
Cohesion: 0.06
Nodes (42): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+34 more)

### Community 17 - "use_grant"
Cohesion: 0.33
Nodes (3): approver_id(), approver_name(), use_grant()

### Community 18 - "errors.py"
Cohesion: 0.15
Nodes (11): _envelope(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _pg_error(), _request_id(), _response() (+3 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (18): d(), Di(), es(), f(), generateLabels(), Ie(), ke(), kn() (+10 more)

### Community 20 - "Branch"
Cohesion: 0.16
Nodes (12): Branch, _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch(), BranchBase (+4 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 22 - "location/routes.py"
Cohesion: 0.13
Nodes (16): Location, authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations() (+8 more)

### Community 23 - "product_history.py"
Cohesion: 0.11
Nodes (19): _between(), _cart_query(), _count(), counts(), csv_table(), _dec(), _fmt_money(), _fmt_qty() (+11 more)

### Community 25 - "stock_analysis/service.py"
Cohesion: 0.12
Nodes (21): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+13 more)

### Community 26 - "api_docs.py"
Cohesion: 0.15
Nodes (14): build_catalog(), _build_op(), Catalog, Category, _description_html(), _fallback_purpose(), _first_paragraph(), Guide (+6 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (26): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+18 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.09
Nodes (19): clear_data(), export_data(), import_data(), serve_upload(), delete_all(), delete_prefix(), download_to_dir(), _env_num() (+11 more)

### Community 29 - "inRange"
Cohesion: 0.12
Nodes (23): 2.15 Qoldiq analizi — `POST /api/v1/stock-analysis/`, ai(), average(), dataset(), getCenterPoint(), ha(), hi(), index() (+15 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.09
Nodes (27): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), describe_table() (+19 more)

### Community 31 - "suggest.py"
Cohesion: 0.11
Nodes (20): MxikCode, _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 35 - "sale/routes.py"
Cohesion: 0.07
Nodes (33): scope_by_branch(), scope_sales(), Cashbox, Sale, _attach_returned(), cancel_sale_endpoint(), _check_cashbox_branch(), create_cashbox() (+25 more)

### Community 36 - "UserType"
Cohesion: 0.08
Nodes (29): AlembicVersion, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse, create_app(), create_version() (+21 more)

### Community 37 - "a"
Cohesion: 0.11
Nodes (21): a(), aa(), afterDatasetsUpdate(), afterUpdate(), draw(), Ee(), fo(), l() (+13 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "warehouse/routes.py"
Cohesion: 0.06
Nodes (37): scope_warehouses(), visible_product_ids(), Customer, get_catalog(), _scoped(), Stock, Warehouse, _adjust_one() (+29 more)

### Community 40 - "example_value"
Cohesion: 0.18
Nodes (17): Body, _core(), _deref(), _desc(), example_value(), flatten(), _fmt_example(), _is_decimal() (+9 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.08
Nodes (29): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+21 more)

### Community 42 - "Ba"
Cohesion: 0.17
Nodes (6): afterDraw(), afterEvent(), afterInit(), Ba, Va(), za()

### Community 43 - "sale/schemas.py"
Cohesion: 0.06
Nodes (30): FiscalStatus, PaymentStatus, PaymentType, SaleStatus, CashboxBase, CashboxReorder, CashboxResponse, CashboxUpdate (+22 more)

### Community 44 - "VersionRepository"
Cohesion: 0.12
Nodes (8): CategoryRepository, VersionRepository, admin_dashboard(), get_categories(), get_stats(), CategoryService, DashboardService, StatsService

### Community 45 - "oo"
Cohesion: 0.18
Nodes (5): beforeDraw(), io(), no(), oo, zi()

### Community 46 - "company/reset.py"
Cohesion: 0.07
Nodes (18): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+10 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "analytics/service.py"
Cohesion: 0.24
Nodes (19): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+11 more)

### Community 49 - "restock.py"
Cohesion: 0.14
Nodes (14): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+6 more)

### Community 50 - "User"
Cohesion: 0.06
Nodes (46): _assigned_or(), assigned_warehouse_ids(), company_branch_ids(), company_user_ids(), is_superadmin(), _own_branch_or_fallback(), price_row_visible(), scope_by_warehouse() (+38 more)

### Community 51 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 52 - "station/service.py"
Cohesion: 0.12
Nodes (22): _q2(), Payment, PosStation, _claim(), occupy_station(), station_heartbeat(), _box_key(), broadcast_status() (+14 more)

### Community 53 - "user/di.py"
Cohesion: 0.04
Nodes (71): get_activities(), ActivityService, _as_int(), resolve_request_tenant(), tenant_from_token(), _basic_auth_header(), bridge_to_1c(), _cache_key() (+63 more)

### Community 54 - "pg_tools.py"
Cohesion: 0.24
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "admin_apps.py"
Cohesion: 0.17
Nodes (8): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), admin_get_app(), admin_get_apps(), admin_get_users(), health_check(), paginated_response()

### Community 57 - "n"
Cohesion: 0.04
Nodes (27): Be(), beforeUpdate(), e(), ei(), fn(), g(), gn(), ii() (+19 more)

### Community 58 - "working_session_tracking/routes.py"
Cohesion: 0.08
Nodes (26): CompanyResponse, JwtTokenResponse, LoginRequest, ManagerRead, RefreshTokenRequest, SupervisorVerifyRequest, SupervisorVerifyResponse, TokenResponse (+18 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "list_cart_removals"
Cohesion: 0.28
Nodes (3): describe(), list_cart_removals(), _naive()

### Community 61 - "shift_reports.py"
Cohesion: 0.18
Nodes (12): compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut(), list_for_station() (+4 more)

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
Cohesion: 0.19
Nodes (16): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+8 more)

### Community 66 - "retail_admin/di.py"
Cohesion: 0.11
Nodes (10): AdminForbidden, AdminLoginRequired, allowed_sections(), apply_overrides(), can_view(), get_admin_user(), section_of(), Foydalanuvchi uchun cheklash (faqat admin panel) (+2 more)

### Community 67 - "fill.py"
Cohesion: 0.12
Nodes (13): apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan (+5 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.14
Nodes (13): _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult, invalidate_count() (+5 more)

### Community 69 - "AppService"
Cohesion: 0.13
Nodes (13): download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated(), get_screenshots(), get_single_version() (+5 more)

### Community 70 - "3. B yo'nalish — MXSell → 1C (operatsiyalar)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "LoginTaken"
Cohesion: 0.18
Nodes (8): LoginTaken, 0.4 Xato formati (A yo'nalishda), 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar, Foydalanuvchiga ombor biriktirish (kassa qaysi omborda ishlaydi), Qoldiqni tuzatish — uch yo'l, Tarozi sloti (`scale_plu`), Tovarni tahrirlash

### Community 74 - "product/routes.py"
Cohesion: 0.07
Nodes (42): bind_company(), check_company_field(), company_ok(), add_barcode(), create_brand(), create_category(), create_product(), delete_category() (+34 more)

### Community 75 - "ro"
Cohesion: 0.07
Nodes (13): ao(), Bi(), Ci(), co(), cs, Do(), Fi(), hs (+5 more)

### Community 76 - "product_export.py"
Cohesion: 0.18
Nodes (12): build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status(), _num() (+4 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 83 - "UserRepository"
Cohesion: 0.09
Nodes (14): UserRepository, admin_create_user(), admin_get_user(), admin_update_user(), get_me(), AuthService, _hash_password(), _verify_password() (+6 more)

### Community 84 - "sn"
Cohesion: 0.08
Nodes (10): addBox(), addElements(), configure(), en, init(), removeBox(), sn, start() (+2 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 87 - "tenancy.py"
Cohesion: 0.09
Nodes (22): build_url(), claim_login(), control_session(), ControlBase, ControlUser, get_control_user(), get_control_user_by_id(), index_token() (+14 more)

### Community 88 - "routers/auth.py"
Cohesion: 0.11
Nodes (13): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+5 more)

### Community 89 - "xt"
Cohesion: 0.07
Nodes (14): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+6 more)

### Community 90 - "get_async_session"
Cohesion: 0.07
Nodes (17): scope_by_product(), get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), count_mxik(), fill_products() (+9 more)

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.12
Nodes (17): 1. Umumiy manzara, 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash (+9 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "mxik/schemas.py"
Cohesion: 0.22
Nodes (8): MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult, MxikImportResult, MxikSuggestionOut

### Community 95 - "AppRepository"
Cohesion: 0.18
Nodes (9): AppRepository, admin_delete_app(), admin_toggle_publish(), _check_app_access(), admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file() (+1 more)

### Community 96 - "SaleReturn"
Cohesion: 0.11
Nodes (19): _sale_field(), scope_returns(), create_customer_transaction(), _tx_balance_delta(), CustomerTransactionCreate, SaleReturn, get_return(), list_returns() (+11 more)

### Community 97 - "low_stock/routes.py"
Cohesion: 0.08
Nodes (31): BranchSetting, normalize_low_stock(), build_workbook(), export_filename(), _when(), _branch(), _can_read(), _can_write() (+23 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.12
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.17
Nodes (12): 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0. Umumiy qoidalar, 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 4. Muhit sozlamalari (.env) (+4 more)

### Community 101 - "models/app.py"
Cohesion: 0.27
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 102 - "trace"
Cohesion: 0.18
Nodes (10): _dec(), _mentions(), _name(), _q(), trace(), day(), flag(), pseudo() (+2 more)

### Community 103 - "autofill.py"
Cohesion: 0.12
Nodes (15): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+7 more)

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
Cohesion: 0.10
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

### Community 112 - "s"
Cohesion: 0.09
Nodes (23): Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), bs(), ct(), ge(), getRange(), _i() (+15 more)

### Community 114 - "_perform_import"
Cohesion: 0.19
Nodes (11): dump_tenant_database(), tool_env(), _clean_schema(), _ensure_backups_dir(), export_database(), import_database(), import_database_by_password(), _parse_db_url() (+3 more)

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

### Community 119 - "success_response"
Cohesion: 0.16
Nodes (16): admin_create_app(), admin_update_app(), admin_delete_user(), admin_create_version(), admin_delete_version(), admin_update_version(), _check_app_access(), _update_profile_impl() (+8 more)

### Community 120 - "json"
Cohesion: 0.08
Nodes (23): branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting(), BranchSettingIn (+15 more)

### Community 122 - "customer/routes.py"
Cohesion: 0.12
Nodes (16): _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_via_1c(), delete_customer(), get_customer(), list_customer_sales() (+8 more)

### Community 123 - "Op"
Cohesion: 0.11
Nodes (7): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 124 - "_cid"
Cohesion: 0.07
Nodes (23): company_for(), resolve_config(), access_of(), can_edit_mxik(), role_value(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status() (+15 more)

### Community 125 - "Product"
Cohesion: 0.06
Nodes (23): _cashier_1c_id(), _cashier_name(), _ext(), _ext_via_sale(), preview_restock(), Brand, Category, Price (+15 more)

### Community 126 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 127 - "zt"
Cohesion: 0.09
Nodes (14): Bt(), color(), Ft(), Gt(), It(), jt(), kt(), mt() (+6 more)

### Community 128 - "CartRemoval"
Cohesion: 0.17
Nodes (7): CartRemoval, push_cart_removals(), apply(), CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn, CartRemovalOut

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
Cohesion: 0.15
Nodes (23): Check, check_api_log(), check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio() (+15 more)

### Community 135 - "learn.py"
Cohesion: 0.18
Nodes (11): backfill_all(), backfill_session(), _canon(), count_choices(), remember(), remember_in(), _rows(), _run_backfill_logged() (+3 more)

### Community 136 - "scope"
Cohesion: 0.25
Nodes (7): sales_agg(), scope(), API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 137 - "promotion/routes.py"
Cohesion: 0.05
Nodes (37): company_product_ids(), scope_promotion_refs(), DiscountType, Promotion, PromotionCategory, PromotionKind, PromotionProduct, PromotionScope (+29 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

### Community 141 - "user_detail"
Cohesion: 0.09
Nodes (11): role_access(), _branch_names_for_prices(), _managers_for(), _products_export_data(), role_order(), user_detail(), _user_warehouse_links(), _uw_view() (+3 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "api_logs_page"
Cohesion: 0.12
Nodes (9): api_logs_page(), _company_db(), _login_slug(), _nav_tenants(), _username_candidates(), _username_suggestions(), _username_taken(), compute() (+1 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 147 - "pydantic"
Cohesion: 0.07
Nodes (12): CategoryResponse, StatsResponse, DeviceBase, DeviceCreate, DeviceResponse, DeviceUpdate, MarkingCodeStatus, MarkingCodeReceive (+4 more)

### Community 150 - "o"
Cohesion: 0.06
Nodes (13): bo, determineDataLimits(), _generate(), _getTimestampsForTable(), H(), ho(), lt(), nt() (+5 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "retail_admin/routes.py"
Cohesion: 0.03
Nodes (35): clean_overrides(), analysis_template(), api_docs_token(), _back_to_products(), _company_choices(), _CompanyOption, _desktop_app(), _desktop_file() (+27 more)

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

### Community 162 - "2. Jadvallar ro'yxati"
Cohesion: 0.20
Nodes (8): 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), Katalog, Mijozlar, Qoldiq, Savdo, Tashkiliy tuzilma, Xizmat jadvallari

### Community 163 - "ai_query/routes.py"
Cohesion: 0.14
Nodes (7): ai_query(), AIQueryRequest, _build_db_map(), _clean_sql(), LoggedAsyncClient, validate_sql(), PureBase

### Community 164 - "text"
Cohesion: 0.13
Nodes (13): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), text(), ensure_scale_indexes() (+5 more)

### Community 169 - ".dispatch"
Cohesion: 0.29
Nodes (3): TenantMiddleware, reset_current_tenant(), set_current_tenant()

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
Cohesion: 0.22
Nodes (4): do_run_migrations(), run_async_migrations(), run_migrations_offline(), run_migrations_online()

### Community 196 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 198 - "tenant_engine_sync"
Cohesion: 0.29
Nodes (3): forget_tenant_engine(), tenant_engine_sync(), tenant_session_maker_sync()

### Community 199 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.10
Nodes (17): create_database_if_missing(), database_exists(), delete_tenant(), drop_tenant_database(), _existing_databases(), tenant_database_size(), url_parts(), url_with_database() (+9 more)

### Community 203 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1797 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **46 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `3. B yo'nalish — MXSell → 1C (operatsiyalar)`, `clamp_limit`, `User`, `retail_admin/routes.py`, `list_cart_removals`?**
  _High betweenness centrality (0.201) - this node is a cross-community bridge._
- **Are the 342 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 342 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `sqlalchemy` be split into smaller, more focused modules?**
  _Cohesion score 0.021231422505307854 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `inRange` to `scope`, `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.200) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.05355077492482073 - nodes in this community are weakly interconnected._
- **Why does `API` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `inRange`?**
  _High betweenness centrality (0.190) - this node is a cross-community bridge._