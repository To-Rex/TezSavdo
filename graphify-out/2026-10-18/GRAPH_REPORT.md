# Graph Report - MXSellBackend  (2026-10-18)

## Corpus Check
- 394 files · ~401,304 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5285 nodes · 16246 edges · 207 communities (167 shown, 40 thin omitted)
- Extraction: 87% EXTRACTED · 13% INFERRED · 0% AMBIGUOUS · INFERRED: 2103 edges (avg confidence: 0.94)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `c46d7804`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- sqlalchemy
- User
- chart.umd.min.js
- main
- station/routes.py
- Branch
- _norm_code
- app.py
- sync/routes.py
- tenancy.py
- sale/services.py
- desktop_update/routes.py
- typing
- notification/routes.py
- s
- stock_analysis/routes.py
- is_superadmin
- supervisor.py
- errors.py
- tn
- clamp_limit
- fiscal/routes.py
- location/routes.py
- product_history.py
- stock_analysis/service.py
- api_docs.py
- station/schemas.py
- minio_storage.py
- json
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- VersionRepository
- Sale
- app_version/routes.py
- a
- Issue tracker: GitHub
- Warehouse
- Stock
- label_request/routes.py
- branch/schemas.py
- sale/routes.py
- UserRepository
- _resolve_stock_items
- company/reset.py
- Triage
- analytics/service.py
- restock.py
- company/routes.py
- no_barcode.py
- PosStation
- authentication.py
- pg_tools.py
- teach/SKILL.md
- fastapi
- n
- working_session_tracking/routes.py
- Process
- UserType
- shift_reports.py
- _sales_export_data
- scoping.py
- name
- branch_data/routes.py
- retail_admin/di.py
- fill.py
- mxik/service.py
- success_response
- bridge/routes.py
- API Endpoint'lar
- Codebase Design
- LoginTaken
- Product
- ro
- product_export.py
- During the session
- analytics/routes.py
- branch/reset.py
- HTML Report Format
- sync/services.py
- C2Manager
- UserService
- sn
- template.sh
- user/routes.py
- control_session
- routers/auth.py
- update
- marking/routes.py
- ActivityService
- Ma'lumotlar ombori xaritasi
- Ask Matt
- mxik/routes.py
- AppRepository
- SaleReturn
- low_stock/routes.py
- Deploy — Dokploy + Railpack
- Diagnosing Bugs
- MXSell Retail ↔ 1C integratsiya API
- pydantic
- trace.py
- autofill.py
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_log/service.py
- o
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- i
- Menejer hisobotlari — `/api/v1/analytics`
- asyncio
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- error_response
- receipt_template/routes.py
- Migrate to Shoehorn
- customer/routes.py
- Op
- sale_detail
- emitter.py
- translit.py
- zt
- cart_removal/routes.py
- Qoldiq analizi (admin panel)
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- category.py
- diagnostics.py
- learn.py
- scope
- promotion/schemas.py
- <Questionnaire title>
- writing-shape/SKILL.md
- Process
- warehouse_quick_json
- exp.py
- dashboard
- Process
- upsert_promotions
- ASLBelgisiService
- device/routes.py
- settings.py
- alembic_version/routes.py
- ho
- writing-beats/SKILL.md
- publish
- loop-me/SKILL.md
- Reference
- retail_admin/routes.py
- Sections
- branch_setting/routes.py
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
- user/di.py
- .dispatch
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- 2f6b49a41d09_normalize_external_ids.py
- bus.py
- 2.6 STOCK — qoldiq
- mx-soft-distr
- audit/service.py
- env.py
- answer_html
- api_docs_ai_ask
- tenant_session_maker_sync
- Multi-tenant: har kompaniyaga alohida baza
- _cashier_1c_id
- _ext
- k6f2c0d5e7a8_stock_history_any_increase.py
- _ext_via_sale
- Asosiy kassir — qaytarish va chekni bekor qilish

## God Nodes (most connected - your core abstractions)
1. `User` - 576 edges
2. `tn` - 127 edges
3. `UserType` - 110 edges
4. `_redirect()` - 108 edges
5. `Product` - 102 edges
6. `Sale` - 99 edges
7. `Branch` - 86 edges
8. `Base` - 83 edges
9. `Warehouse` - 74 edges
10. `is_superadmin()` - 66 edges

## Surprising Connections (you probably didn't know these)
- `Behavioral, not procedural` --references--> `schedule()`  [INFERRED]
  .agents/skills/triage/AGENT-BRIEF.md → apps/mxik/indexes.py
- `So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`` --references--> `since()`  [INFERRED]
  docs/REALTIME.md → apps/realtime/bus.py
- `3. Author the wizard` --references--> `ask()`  [INFERRED]
  .agents/skills/wizard/SKILL.md → apps/retail_admin/ai_assistant.py
- `Omborchi va IKPU (MXIK) kodi — 2026-10-05` --references--> `can_edit_mxik()`  [INFERRED]
  docs/RETAIL_ADMIN_ROLES.md → apps/retail_admin/di.py
- `Tashkiliy tuzilma` --references--> `name()`  [INFERRED]
  docs/DATABASE_MAP.md → apps/retail_admin/routes.py

## Import Cycles
- None detected.

## Communities (207 total, 40 thin omitted)

### Community 0 - "sqlalchemy"
Cohesion: 0.02
Nodes (53): downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade(), upgrade() (+45 more)

### Community 1 - "User"
Cohesion: 0.06
Nodes (82): can_edit_mxik(), can_write(), role_value(), ai_ask(), api_logs_clear(), app_create(), app_delete(), app_version_create() (+74 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (69): ai(), at(), b(), beforeDraw(), buildLookupTable(), ca, cn(), dn() (+61 more)

### Community 3 - "main"
Cohesion: 0.20
Nodes (11): dispose_all(), index_token(), TokenIndex, columns(), copy_table(), main(), _pg(), reset_sequences() (+3 more)

### Community 4 - "station/routes.py"
Cohesion: 0.07
Nodes (32): company_branch_ids(), scope_by_branch(), _branch_names(), can_shift(), _check_branch(), _claim(), close_station(), create_station() (+24 more)

### Community 5 - "Branch"
Cohesion: 0.08
Nodes (61): Branch, guides_info(), ai_page(), analysis_detail(), analysis_page(), api_docs_category(), api_docs_guide(), api_docs_page() (+53 more)

### Community 6 - "_norm_code"
Cohesion: 0.08
Nodes (29): apply_scale_slots(), _arr(), attach_barcodes(), _clean_barcodes(), _delete_outgoing(), delete_promotions(), delete_supplier_returns(), delete_write_offs() (+21 more)

### Community 7 - "app.py"
Cohesion: 0.05
Nodes (36): CORSAnyOriginMiddleware, DBSettings, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden() (+28 more)

### Community 8 - "sync/routes.py"
Cohesion: 0.09
Nodes (24): CustomerResponse, ProductResponse, PromotionResponse, SyncDirection, ack_no_barcode(), _doc_ids_suffix(), list_no_barcode(), list_sync_logs() (+16 more)

### Community 9 - "tenancy.py"
Cohesion: 0.07
Nodes (30): _default_engine_url(), _alembic_config_for(), alembic_head(), apply_indexes(), concurrent_index_statement(), create_database_if_missing(), create_tenant(), database_exists() (+22 more)

### Community 10 - "sale/services.py"
Cohesion: 0.07
Nodes (38): CustomerTransaction, MarkingCode, MarkingCodeStatus, Cashbox, SaleReturnItem, _branch_external_id(), _branch_fiscal_configured(), cancel_sale() (+30 more)

### Community 11 - "desktop_update/routes.py"
Cohesion: 0.10
Nodes (17): app_kind(), download_desktop_app(), _download_url(), file_name_for(), get_desktop_app_version(), _latest(), list_desktop_app_versions(), object_key_for() (+9 more)

### Community 12 - "typing"
Cohesion: 0.12
Nodes (10): _cashier_name(), Base, CustomerBalance, Device, PromotionProduct, AiAudit, Payment, ReturnPayment (+2 more)

### Community 13 - "notification/routes.py"
Cohesion: 0.10
Nodes (30): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+22 more)

### Community 14 - "s"
Cohesion: 0.06
Nodes (34): Ae(), Bn(), buildTicks(), _calculateBarIndexPixels(), _calculateBarValuePixels(), da(), getBasePixel(), getLabelAndValue() (+26 more)

### Community 15 - "stock_analysis/routes.py"
Cohesion: 0.10
Nodes (20): access_of(), allowed_sections(), apply_overrides(), StockAnalysis, _by_external(), _cid(), create_stock_analysis(), _display_name() (+12 more)

### Community 16 - "is_superadmin"
Cohesion: 0.06
Nodes (42): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+34 more)

### Community 17 - "supervisor.py"
Cohesion: 0.12
Nodes (15): _as_int(), resolve_request_tenant(), tenant_from_token(), _authenticate(), create_access_token(), create_refresh_token(), _create_token(), decode_token() (+7 more)

### Community 18 - "errors.py"
Cohesion: 0.10
Nodes (15): _envelope(), explain_sync_error(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error() (+7 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (20): beforeDatasetDraw(), beforeDatasetsDraw(), d(), es(), f(), generateLabels(), Ie(), ke() (+12 more)

### Community 20 - "clamp_limit"
Cohesion: 0.08
Nodes (29): bind_company(), check_company_field(), company_ok(), company_product_ids(), scope_promotion_refs(), _check_branch_external_id(), create_branch(), delete_branch() (+21 more)

### Community 21 - "fiscal/routes.py"
Cohesion: 0.10
Nodes (22): scoped_sale_ids(), FiscalService, FiscalReceipt, FiscalReceiptStatus, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns() (+14 more)

### Community 22 - "location/routes.py"
Cohesion: 0.12
Nodes (16): Location, authenticate_websocket(), batch_create_locations(), create_location(), delete_location(), get_location(), get_user_location_history(), list_all_locations() (+8 more)

### Community 23 - "product_history.py"
Cohesion: 0.11
Nodes (20): CartRemoval, _between(), _cart_query(), _count(), counts(), csv_table(), _dec(), _fmt_money() (+12 more)

### Community 25 - "stock_analysis/service.py"
Cohesion: 0.10
Nodes (23): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+15 more)

### Community 26 - "api_docs.py"
Cohesion: 0.09
Nodes (31): Body, build_catalog(), _build_op(), Catalog, catalog_for(), Category, _core(), _deref() (+23 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (25): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+17 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.11
Nodes (17): export_data(), import_data(), serve_upload(), delete_all(), delete_prefix(), download_to_dir(), _env_num(), _get_client() (+9 more)

### Community 29 - "json"
Cohesion: 0.17
Nodes (11): normalize_low_stock(), build_workbook(), _when(), branch_warehouses(), compute(), _f(), load_thresholds(), LowStockResult (+3 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.10
Nodes (26): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), describe_table() (+18 more)

### Community 31 - "suggest.py"
Cohesion: 0.11
Nodes (20): MxikCode, _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.14
Nodes (16): item_of(), payment_of(), build_workbook(), export_filename(), ExportData, ExportFiscal, ExportItem, ExportMarking (+8 more)

### Community 34 - "VersionRepository"
Cohesion: 0.12
Nodes (6): VersionRepository, admin_dashboard(), get_stats(), DashboardService, StatsService, MinioJsonDB

### Community 35 - "Sale"
Cohesion: 0.07
Nodes (27): scope_sales(), Sale, _attach_returned(), cancel_sale_endpoint(), create_return(), create_sale(), _debt_exists(), delete_cashbox() (+19 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.13
Nodes (22): App, Version, create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version() (+14 more)

### Community 37 - "a"
Cohesion: 0.06
Nodes (28): a(), aa(), afterDatasetsUpdate(), afterDraw(), afterEvent(), afterInit(), afterUpdate(), Ba (+20 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "Warehouse"
Cohesion: 0.08
Nodes (32): explain(), Warehouse, _adjust_one(), adjust_stock(), adjust_stock_batch(), create_warehouse(), delete_warehouse(), get_warehouse() (+24 more)

### Community 40 - "Stock"
Cohesion: 0.09
Nodes (20): _apply_inventory_audits(), _apply_stock_documents(), _apply_stock_snapshots(), apply_stock_transfer(), warehouse_of(), _apply_write_offs(), correct_stocks(), delete_stock_documents() (+12 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "branch/schemas.py"
Cohesion: 0.31
Nodes (5): BranchBase, BranchCreate, BranchFiscalFields, BranchResponse, BranchUpdate

### Community 43 - "sale/routes.py"
Cohesion: 0.06
Nodes (33): FiscalStatus, PaymentStatus, PaymentType, SaleStatus, _check_cashbox_branch(), create_cashbox(), update_cashbox(), CashboxBase (+25 more)

### Community 45 - "_resolve_stock_items"
Cohesion: 0.07
Nodes (16): correct_from_1c(), delete_from_1c(), _log_message(), _problems(), apply_from_1c(), correct_inventory_audits(), _correct_outgoing(), correct_supplier_returns() (+8 more)

### Community 46 - "company/reset.py"
Cohesion: 0.14
Nodes (9): after_delete_cleanup(), after_reset_cleanup(), _audit_counts(), CompanyResetPreview, normalize_scopes(), preview_company_reset(), count(), reset_company() (+1 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (29): Bad agent brief, Behavioral, not procedural, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement) (+21 more)

### Community 48 - "analytics/service.py"
Cohesion: 0.21
Nodes (21): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+13 more)

### Community 49 - "restock.py"
Cohesion: 0.14
Nodes (15): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+7 more)

### Community 50 - "company/routes.py"
Cohesion: 0.13
Nodes (20): SecurityKey, create_company(), create_security_key(), delete_company(), delete_security_key(), get_company(), get_security_key(), list_companies() (+12 more)

### Community 51 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 52 - "PosStation"
Cohesion: 0.14
Nodes (17): PosStation, release_station(), _box_key(), broadcast_status(), _cashbox_rows(), _cashier_name(), _finish_cashboxes(), is_occupied() (+9 more)

### Community 53 - "authentication.py"
Cohesion: 0.15
Nodes (14): authenticate(), _build_cache_data(), create_access_token(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key(), _user_from_cache(), cache_set_multi() (+6 more)

### Community 54 - "pg_tools.py"
Cohesion: 0.25
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "fastapi"
Cohesion: 0.16
Nodes (8): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), admin_get_apps(), get_categories(), health_check(), CategoryService, paginated_response()

### Community 57 - "n"
Cohesion: 0.06
Nodes (13): Be(), beforeUpdate(), fn(), g(), gn(), initialize(), g(), lt() (+5 more)

### Community 58 - "working_session_tracking/routes.py"
Cohesion: 0.19
Nodes (12): WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions(), WorkerSessionResponse (+4 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "UserType"
Cohesion: 0.23
Nodes (9): UserType, UserUpdate, delete_user(), get_user(), list_users(), require_admin_or_manager(), require_manager_may_touch(), update_user() (+1 more)

### Community 61 - "shift_reports.py"
Cohesion: 0.18
Nodes (13): compute(), create(), _d(), day_window(), _extra_fields(), _json_ready(), last_cut(), list_for_station() (+5 more)

### Community 62 - "_sales_export_data"
Cohesion: 0.17
Nodes (6): Brand, ScaleSlot, _products_export_data(), _sales_export_data(), chunks(), names()

### Community 63 - "scoping.py"
Cohesion: 0.09
Nodes (21): _assigned_or(), assigned_warehouse_ids(), is_superadmin(), _own_branch_or_fallback(), price_row_visible(), scope_by_warehouse(), scope_company(), scope_prices() (+13 more)

### Community 64 - "name"
Cohesion: 0.14
Nodes (20): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+12 more)

### Community 65 - "branch_data/routes.py"
Cohesion: 0.16
Nodes (19): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+11 more)

### Community 66 - "retail_admin/di.py"
Cohesion: 0.12
Nodes (8): AdminForbidden, AdminLoginRequired, can_view(), get_admin_user(), section_of(), Foydalanuvchi uchun cheklash (faqat admin panel), Omborchi va IKPU (MXIK) kodi — 2026-10-05, Retail admin — rollar va bo'limlar

### Community 67 - "fill.py"
Cohesion: 0.13
Nodes (12): _wants_fill(), apply_fill(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch, FillPlan (+4 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.11
Nodes (16): count_mxik(), search_mxik(), suggest_mxik(), _cell(), _code(), count_codes(), _count_codes_db(), get_code() (+8 more)

### Community 69 - "success_response"
Cohesion: 0.11
Nodes (15): admin_get_app(), download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated(), get_screenshots() (+7 more)

### Community 70 - "bridge/routes.py"
Cohesion: 0.27
Nodes (8): _basic_auth_header(), bridge_to_1c(), _cache_key(), _fetch_from_1c(), _from_cached_response(), _revalidate_bg(), _to_cached_response(), cache_set()

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "LoginTaken"
Cohesion: 0.13
Nodes (12): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+4 more)

### Community 74 - "Product"
Cohesion: 0.07
Nodes (47): Category, Product, ProductBarcode, add_barcode(), _apply_product_update(), barcode_cache_key(), _clean_codes(), create_brand() (+39 more)

### Community 75 - "ro"
Cohesion: 0.07
Nodes (26): 2.15 Qoldiq analizi — `POST /api/v1/stock-analysis/`, ao(), average(), Bi(), Ci(), co(), dataset(), Do() (+18 more)

### Community 76 - "product_export.py"
Cohesion: 0.14
Nodes (14): bad_mxik_reason(), is_bad_mxik(), build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct (+6 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "analytics/routes.py"
Cohesion: 0.12
Nodes (24): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+16 more)

### Community 79 - "branch/reset.py"
Cohesion: 0.14
Nodes (9): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+1 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "sync/services.py"
Cohesion: 0.09
Nodes (16): PaymentCreate, SaleCreate, SaleItemCreate, _apply_branch_fiscal(), _dec_or_none(), _flag(), _parse_sold_at(), _parse_when() (+8 more)

### Community 83 - "UserService"
Cohesion: 0.12
Nodes (7): admin_create_user(), admin_delete_user(), admin_get_user(), admin_get_users(), admin_update_user(), clear_data(), UserService

### Community 84 - "sn"
Cohesion: 0.07
Nodes (10): addBox(), addElements(), configure(), en, ln(), removeBox(), sn, start() (+2 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "user/routes.py"
Cohesion: 0.08
Nodes (27): create_jwt_tokens(), account_block_reason(), control_user_to_user(), create_supervisor_grant(), verify_refresh_token(), UserStatus, authenticate_any(), get_user_profile() (+19 more)

### Community 87 - "control_session"
Cohesion: 0.13
Nodes (16): register(), create_user(), claim_login(), control_session(), ControlUser, effective_tenant_id(), get_control_user(), get_control_user_by_id() (+8 more)

### Community 88 - "routers/auth.py"
Cohesion: 0.07
Nodes (23): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+15 more)

### Community 89 - "update"
Cohesion: 0.09
Nodes (9): an(), as(), beforeLayout(), Go(), on, rs(), ts(), update() (+1 more)

### Community 90 - "marking/routes.py"
Cohesion: 0.18
Nodes (9): scope_by_product(), get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), MarkingCodeReceive, MarkingCodeResponse (+1 more)

### Community 91 - "ActivityService"
Cohesion: 0.26
Nodes (3): get_activities(), ActivityService, JsonDB

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.12
Nodes (17): 1. Umumiy manzara, 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish, 5.5. Filialni butunlay yopish (arxivlash), 5. Bitta filialni tozalash (+9 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "mxik/routes.py"
Cohesion: 0.16
Nodes (9): import_mxik(), MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult, MxikImportResult (+1 more)

### Community 95 - "AppRepository"
Cohesion: 0.15
Nodes (10): AppRepository, admin_delete_app(), admin_toggle_publish(), _check_app_access(), admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file() (+2 more)

### Community 96 - "SaleReturn"
Cohesion: 0.13
Nodes (15): _sale_field(), scope_returns(), SaleReturn, get_return(), list_returns(), _mark_returns_pulled(), _return_query(), SyncQueue (+7 more)

### Community 97 - "low_stock/routes.py"
Cohesion: 0.13
Nodes (19): export_filename(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock(), get_thresholds(), list_low_stock() (+11 more)

### Community 98 - "Deploy — Dokploy + Railpack"
Cohesion: 0.14
Nodes (10): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+2 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.13
Nodes (13): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar) (+5 more)

### Community 101 - "pydantic"
Cohesion: 0.18
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 102 - "trace.py"
Cohesion: 0.11
Nodes (13): SaleRevision, ShiftReport, StockAnalysisRow, _dec(), _mentions(), _name(), _q(), trace() (+5 more)

### Community 103 - "autofill.py"
Cohesion: 0.12
Nodes (13): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+5 more)

### Community 104 - "Steps"
Cohesion: 0.14
Nodes (13): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+5 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "dataclasses"
Cohesion: 0.10
Nodes (12): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms(), build_workbook(), export_filename() (+4 more)

### Community 107 - "api_log/service.py"
Cohesion: 0.09
Nodes (22): ApiLogMiddleware, _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled() (+14 more)

### Community 108 - "o"
Cohesion: 0.10
Nodes (8): bo, determineDataLimits(), H(), j(), o(), pt(), So, xo()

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
Cohesion: 0.08
Nodes (17): Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), bs(), cs, ct(), ge(), hs (+9 more)

### Community 113 - "Menejer hisobotlari — `/api/v1/analytics`"
Cohesion: 0.22
Nodes (6): Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 114 - "asyncio"
Cohesion: 0.11
Nodes (18): dump_tenant_database(), tool_env(), _clean_schema(), database_tools_status(), _ensure_backups_dir(), export_database(), import_database(), import_database_by_password() (+10 more)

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
Cohesion: 0.17
Nodes (13): admin_create_app(), admin_update_app(), admin_create_version(), admin_delete_version(), admin_update_version(), _check_app_access(), upload_apk(), upload_avatar() (+5 more)

### Community 120 - "receipt_template/routes.py"
Cohesion: 0.15
Nodes (11): BranchReceiptTemplate, branch_template_history(), get_branch_template(), _newest(), _out(), publish_branch_template(), _resolve_branch(), ReceiptTemplateIn (+3 more)

### Community 121 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 122 - "customer/routes.py"
Cohesion: 0.08
Nodes (21): Customer, CustomerTransactionType, _basic_auth_header(), _cashbox_external_id(), create_client_in_1c(), create_customer(), create_customer_transaction(), create_customer_via_1c() (+13 more)

### Community 124 - "sale_detail"
Cohesion: 0.09
Nodes (16): _company_user_ids_subq(), _person_name(), sale_detail(), _sale_place_data(), sale_quick_json(), person_name(), sales_analytics_json(), bucket() (+8 more)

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
Cohesion: 0.14
Nodes (25): _read_env(), Check, check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio() (+17 more)

### Community 135 - "learn.py"
Cohesion: 0.14
Nodes (12): backfill_all(), backfill_session(), _canon(), count_choices(), remember(), remember_in(), _rows(), _run_backfill_logged() (+4 more)

### Community 136 - "scope"
Cohesion: 0.29
Nodes (6): scope(), API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 137 - "promotion/schemas.py"
Cohesion: 0.10
Nodes (12): DiscountType, PromotionKind, PromotionScope, normalize_days(), normalize_time(), schedule_text(), PromotionBase, PromotionCategoryResponse (+4 more)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "dashboard"
Cohesion: 0.10
Nodes (12): api_logs_page(), branch_update(), _company_db(), dashboard(), _login_slug(), _nav_tenants(), _tenant_label(), _username_candidates() (+4 more)

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 145 - "upsert_promotions"
Cohesion: 0.16
Nodes (10): dec(), money(), normalize_kind(), normalize_scope(), qty_text(), rule_text(), validate_rule(), _resolve_product_id() (+2 more)

### Community 147 - "device/routes.py"
Cohesion: 0.18
Nodes (10): company_user_ids(), create_device(), delete_device(), get_device(), list_devices(), update_device(), DeviceBase, DeviceCreate (+2 more)

### Community 149 - "alembic_version/routes.py"
Cohesion: 0.17
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 150 - "ho"
Cohesion: 0.09
Nodes (7): _generate(), _getTimestampsForTable(), ho(), init(), nt(), rn(), Vo()

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 152 - "publish"
Cohesion: 0.12
Nodes (13): publish(), GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `negative_sale` — 2026-10-06, Oqim (Redis), So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200` (+5 more)

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 155 - "retail_admin/routes.py"
Cohesion: 0.03
Nodes (42): DesktopAppVersion, PromotionCategory, clean_overrides(), role_access(), _admin_display_name(), _analysis_row_view(), analysis_template(), analysis_trace_page() (+34 more)

### Community 156 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 157 - "branch_setting/routes.py"
Cohesion: 0.15
Nodes (12): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), _normalize_settings_access(), _out(), publish_branch_setting() (+4 more)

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
Cohesion: 0.15
Nodes (11): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), Katalog, Mijozlar, Qoldiq (+3 more)

### Community 163 - "ai_query/routes.py"
Cohesion: 0.17
Nodes (6): ai_query(), AIQueryRequest, _build_db_map(), _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 164 - "text"
Cohesion: 0.08
Nodes (19): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), sweep_all(), text() (+11 more)

### Community 168 - "user/di.py"
Cohesion: 0.09
Nodes (17): RealtimeEventsResponse, _branch_from_cache(), _branch_to_cache(), _cache_to_user(), get_current_user(), get_current_user_by_token(), get_optional_current_user(), _resolve_user_by_id() (+9 more)

### Community 169 - ".dispatch"
Cohesion: 0.29
Nodes (3): TenantMiddleware, reset_current_tenant(), set_current_tenant()

### Community 170 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 172 - "bus.py"
Cohesion: 0.09
Nodes (14): _id_key(), last_id(), _memory_id(), _memory_put(), since(), stream_key(), subscribe_local(), unsubscribe_local() (+6 more)

### Community 173 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 195 - "env.py"
Cohesion: 0.22
Nodes (4): do_run_migrations(), run_async_migrations(), run_migrations_offline(), run_migrations_online()

### Community 196 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 197 - "api_docs_ai_ask"
Cohesion: 0.20
Nodes (6): company_for(), resolve_config(), api_docs_ai_ask(), api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test()

### Community 199 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.14
Nodes (12): delete_tenant(), drop_tenant_database(), forget_tenant_engine(), Admin panel, Env, Eski bazadan ko'chirish, Kompaniyalar va Filiallar sahifalari — 2026-10-06, Kompaniyani o'chirish — 2026-10-06 (+4 more)

### Community 203 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

## Knowledge Gaps
- **2 isolated node(s):** `mx-soft-distr`, `DEBIAN_FRONTEND`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1779 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **40 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `User` connect `User` to `cart_removal/routes.py`, `station/routes.py`, `Branch`, `sync/routes.py`, `sale/services.py`, `desktop_update/routes.py`, `typing`, `notification/routes.py`, `warehouse_quick_json`, `stock_analysis/routes.py`, `is_superadmin`, `supervisor.py`, `dashboard`, `device/routes.py`, `clamp_limit`, `alembic_version/routes.py`, `fiscal/routes.py`, `location/routes.py`, `product_history.py`, `retail_admin/routes.py`, `branch_setting/routes.py`, `ai_query/routes.py`, `app_version/routes.py`, `Sale`, `Warehouse`, `user/di.py`, `label_request/routes.py`, `sale/routes.py`, `bus.py`, `_resolve_stock_items`, `company/routes.py`, `PosStation`, `authentication.py`, `working_session_tracking/routes.py`, `UserType`, `shift_reports.py`, `_sales_export_data`, `scoping.py`, `branch_data/routes.py`, `retail_admin/di.py`, `mxik/service.py`, `api_docs_ai_ask`, `bridge/routes.py`, `_cashier_1c_id`, `Product`, `analytics/routes.py`, `sync/services.py`, `C2Manager`, `user/routes.py`, `control_session`, `marking/routes.py`, `mxik/routes.py`, `SaleReturn`, `low_stock/routes.py`, `trace.py`, `asyncio`, `MXSell'dan ma'lumot olish — sodda qo'llanma`, `receipt_template/routes.py`, `customer/routes.py`, `sale_detail`?**
  _High betweenness centrality (0.177) - this node is a cross-community bridge._
- **Are the 521 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 521 INFERRED edges - model-reasoned connections that need verification._
- **What connects `mx-soft-distr`, `DEBIAN_FRONTEND` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `sqlalchemy` be split into smaller, more focused modules?**
  _Cohesion score 0.020676100628930816 - nodes in this community are weakly interconnected._
- **Why does `q()` connect `ro` to `scope`, `chart.umd.min.js`, `MXSell'dan ma'lumot olish — sodda qo'llanma`?**
  _High betweenness centrality (0.138) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.06206896551724138 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `cart_removal/routes.py`, `User`, `2. Jadvallar ro'yxati`, `retail_admin/routes.py`?**
  _High betweenness centrality (0.136) - this node is a cross-community bridge._