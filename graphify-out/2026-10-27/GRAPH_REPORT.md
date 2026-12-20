# Graph Report - MXSellBackend  (2026-10-27)

## Corpus Check
- 423 files · ~449,418 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 25 file(s) not represented in the graph (top: .woff2 12, (none) 9, .ini 1)

## Summary
- 5855 nodes · 17357 edges · 280 communities (187 shown, 93 thin omitted)
- Extraction: 93% EXTRACTED · 7% INFERRED · 0% AMBIGUOUS · INFERRED: 1249 edges (avg confidence: 0.93)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `b9754900`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- branch_data/routes.py
- User
- chart.umd.min.js
- product/routes.py
- retail_admin/routes.py
- Request
- user/di.py
- i
- product_export.py
- oo
- sale/routes.py
- mobile_routes.py
- AsyncSession
- s
- _norm_code
- cache_delete
- LoginTaken
- app.py
- tn
- MXSell Retail ↔ 1C integratsiya API
- notification/schemas.py
- analytics/schemas.py
- bridge/routes.py
- success_response
- stock_analysis/routes.py
- asyncio
- station/schemas.py
- minio_storage.py
- access_of
- ai_assistant.py
- suggest.py
- system_monitor/routes.py
- sale_export.py
- pos_sync
- app_version/routes.py
- tenancy.py
- Issue tracker: GitHub
- typing
- no_barcode.py
- label_request/routes.py
- MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari
- mobile_service.py
- analytics/routes.py
- sync/schemas.py
- station_report
- Triage
- routers/auth.py
- cached_tenants
- web_routes.py
- UserType
- a
- FiscalReceiptStatus
- stock_analysis/service.py
- teach/SKILL.md
- Branch
- n
- apps/routes.py
- Process
- catalog_service.py
- AppService
- UserRepository
- fill_products
- name
- text
- db_setup.py
- inRange
- mxik/service.py
- BaseModel
- promotion/routes.py
- API Endpoint'lar
- Codebase Design
- fiscal/routes.py
- admin_screenshots.py
- list_cart_removals
- analytics/service.py
- During the session
- AppRepository
- _shift_stock
- HTML Report Format
- Tenant
- url_with_database
- Ba
- sn
- template.sh
- errors.py
- alembic_version/routes.py
- _cid
- xt
- json
- bo
- Ma'lumotlar ombori xaritasi
- Ask Matt
- Jonli ulanish (realtime)
- learn.py
- working_session_tracking/routes.py
- sync/services.py
- Multi-tenant: har kompaniyaga alohida baza
- Diagnosing Bugs
- _in
- mxik/schemas.py
- User
- cashbox_report
- Steps
- Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?
- dataclasses
- api_log/service.py
- Test-Driven Development
- Process
- writing-for-agents/SKILL.md
- DesktopAppVersion
- low_stock/service.py
- C2Manager
- MXSell'dan ma'lumot olish — sodda qo'llanma
- Steps
- wayfinder/SKILL.md
- de
- fill.py
- ensure_runtime_columns
- middleware/auth.py
- cashback/service.py
- _check_cashbox_branch
- branch/reset.py
- main
- zt
- 3.1 SALE — sotuv (to'liq test tanasi)
- trace
- Steps
- Scaffold Exercises
- to-spec/SKILL.md
- spawn
- settings.py
- Migrate to Shoehorn
- customer/services.py
- <Questionnaire title>
- writing-shape/SKILL.md
- BaseModel
- diagnostics.py
- exp.py
- reset_company
- Process
- customer/routes.py
- pg_tools.py
- re
- ho
- writing-beats/SKILL.md
- product_history.py
- loop-me/SKILL.md
- Reference
- cart_removal_export.py
- restock.py
- pg_tools.sh
- hitl-loop.template.sh
- GLOSSARY.md Format
- writing-fragments/SKILL.md
- Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`
- sqlalchemy
- Sections
- block-dangerous-git.sh
- implement-spec/SKILL.md
- CREDITS.md
- Op
- category.py
- prepare_all_tenants
- indexes.py
- mx-soft-distr
- desktop_update/routes.py
- api_docs.py
- api_docs_ai_ask
- Process
- ProductExpiry
- JsonDB
- translit.py
- answer_html
- marking/routes.py
- sales_analytics_json
- render_guide
- k6f2c0d5e7a8_stock_history_any_increase.py
- Umumiy qoidalar
- user_detail
- use_grant
- Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel
- Qoldiq analizi (admin panel)
- MXSellBackend — Claude uchun qisqa yo'riqnoma
- 3. Kompaniyalar va korporativ
- 2. Profil va balans
- Product
- autofill.py
- low_stock/routes.py
- 2.6 STOCK — qoldiq
- Filial chek shabloni — «Hammaga yuklash»
- User
- _correct_outgoing
- x_report
- Base
- desktop_update_download
- 9. Xodimlar uchun buyurtma boshqaruvi (boshqa API)
- sms_providers.py

## God Nodes (most connected - your core abstractions)
1. `User` - 300 edges
2. `_redirect()` - 129 edges
3. `tn` - 127 edges
4. `UserType` - 93 edges
5. `is_superadmin()` - 82 edges
6. `can_write()` - 77 edges
7. `Base` - 69 edges
8. `is_superadmin()` - 66 edges
9. `_render()` - 63 edges
10. `Product` - 61 edges

## Surprising Connections (you probably didn't know these)
- `2.2. Profilni tahrirlash` --references--> `name()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/retail_admin/routes.py
- `3.3. Xodim qo'shish` --references--> `name()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/retail_admin/routes.py
- `3.6. Yetkazib beruvchi qo'shish` --references--> `name()`  [INFERRED]
  docs/CUSTOMER_MOBILE_API.md → apps/retail_admin/routes.py
- `Yangi mijozni 1C orqali ochish` --references--> `name()`  [INFERRED]
  docs/DATA_READ_API.md → apps/retail_admin/routes.py
- `Tashkiliy tuzilma` --references--> `name()`  [INFERRED]
  docs/DATABASE_MAP.md → apps/retail_admin/routes.py

## Import Cycles
- None detected.

## Communities (280 total, 93 thin omitted)

### Community 0 - "branch_data/routes.py"
Cohesion: 0.14
Nodes (20): branch_cashboxes(), branch_customers(), branch_info(), branch_prices(), branch_products(), branch_promotions(), branch_returns(), branch_sales() (+12 more)

### Community 1 - "User"
Cohesion: 0.05
Nodes (108): can_write(), is_superadmin(), _admin_display_name(), ai_ask(), analysis_upload(), api_keys_block(), api_keys_create(), api_keys_delete() (+100 more)

### Community 2 - "chart.umd.min.js"
Cohesion: 0.03
Nodes (81): ai(), ao(), at(), b(), beforeDatasetDraw(), beforeDatasetsDraw(), beforeDraw(), beforeLayout() (+73 more)

### Community 3 - "product/routes.py"
Cohesion: 0.06
Nodes (52): bind_company(), check_company_field(), company_ok(), price_row_visible(), add_barcode(), _apply_product_update(), barcode_cache_key(), _clean_codes() (+44 more)

### Community 4 - "retail_admin/routes.py"
Cohesion: 0.03
Nodes (56): TenantBilling, TenantBillingAudit, TenantPayment, add_months(), billing_state(), next_due_after_payment(), parse_money(), _audit() (+48 more)

### Community 5 - "Request"
Cohesion: 0.06
Nodes (66): backup_available(), guides_info(), ai_page(), analysis_detail(), analysis_page(), _analysis_row_view(), analysis_trace_page(), api_docs_category() (+58 more)

### Community 6 - "user/di.py"
Cohesion: 0.11
Nodes (19): accept_order_endpoint(), list_tenant_orders(), _order_for_tenant(), reject_order(), _require_staff(), account_block_reason(), _branch_from_cache(), _branch_to_cache() (+11 more)

### Community 7 - "i"
Cohesion: 0.08
Nodes (15): bs(), cs, ct(), ge(), getRange(), hs, _i(), is() (+7 more)

### Community 8 - "product_export.py"
Cohesion: 0.18
Nodes (12): build_workbook(), price_rows(), stock_rows(), export_filename(), ExportData, ExportProduct, mxik_status(), _num() (+4 more)

### Community 9 - "oo"
Cohesion: 0.21
Nodes (4): io(), no(), oo, zi()

### Community 11 - "sale/routes.py"
Cohesion: 0.07
Nodes (38): accept_order(), PaymentType, SaleRevision, ReturnCreate, SaleCreate, _branch_external_id(), _branch_fiscal_configured(), cancel_sale() (+30 more)

### Community 12 - "mobile_routes.py"
Cohesion: 0.08
Nodes (50): add_address(), add_employee(), add_supplier(), AddressCreate, admin_account_update(), admin_accounts(), admin_assign_delivery(), admin_deliveries() (+42 more)

### Community 13 - "AsyncSession"
Cohesion: 0.09
Nodes (27): _branch_names(), _claim(), close_station(), create_station(), delete_station(), list_stations(), _name_taken(), occupy_station() (+19 more)

### Community 14 - "s"
Cohesion: 0.06
Nodes (35): Ae(), Bn(), _calculateBarIndexPixels(), _calculateBarValuePixels(), da(), fn(), getBasePixel(), getLabelAndValue() (+27 more)

### Community 15 - "_norm_code"
Cohesion: 0.12
Nodes (22): _delete_outgoing(), delete_promotions(), delete_supplier_returns(), delete_write_offs(), _get_by_external_id(), _norm_code(), _resolve_branch_id(), _resolve_cashier_id() (+14 more)

### Community 16 - "cache_delete"
Cohesion: 0.12
Nodes (15): remember(), _back_to_products(), _cashback_num(), _dec(), _log_product_action(), mxik_suggest_json(), product_create(), product_delete() (+7 more)

### Community 17 - "LoginTaken"
Cohesion: 0.14
Nodes (12): LoginTaken, 0.1 Ulanish, 0.2 Ma'lumot tiplari, 0.3 Idempotentlik — eng muhim qoida, 0.4 Xato formati (A yo'nalishda), 0. Umumiy qoidalar, 10.1 Xato javobi qanday ko'rinadi, 8. Alohida ro'yxatlar (+4 more)

### Community 18 - "app.py"
Cohesion: 0.05
Nodes (19): CORSAnyOriginMiddleware, DBSetupMiddleware, favicon_ico(), _get_firebase_credentials(), _landing_page(), lifespan(), _retail_admin_forbidden(), _retail_admin_login_redirect() (+11 more)

### Community 19 - "tn"
Cohesion: 0.04
Nodes (15): d(), Di(), es(), generateLabels(), ke(), kn(), onClick(), Pn() (+7 more)

### Community 20 - "MXSell Retail ↔ 1C integratsiya API"
Cohesion: 0.13
Nodes (11): 1.1 A yo'nalish (1C → MXSell): JWT token, 1.2 B yo'nalish (MXSell → 1C): Basic Auth, 1. Autentifikatsiya, 4. Muhit sozlamalari (.env), 5. Monitoring va qayta yuborish, 6. Ishga tushirish tartibi, 7. 1C jamoasi uchun tekshiruv ro'yxati, MXSell Retail ↔ 1C integratsiya API (+3 more)

### Community 21 - "notification/schemas.py"
Cohesion: 0.12
Nodes (13): AdminNotificationBy1cIdCreate, AdminNotificationCreate, NotificationBase, NotificationCreate, NotificationResponse, NotificationStatusResponse, NotificationUpdate, NotificationUserStatusBase (+5 more)

### Community 22 - "analytics/schemas.py"
Cohesion: 0.20
Nodes (14): Bucket, Delta, Money, OverviewResponse, Period, ProductRow, ProductsResponse, Recommendation (+6 more)

### Community 23 - "bridge/routes.py"
Cohesion: 0.11
Nodes (17): ApiKey, generate_key(), hash_key(), authenticate(), create_key(), decrypt_key(), encrypt_key(), _fernet() (+9 more)

### Community 24 - "success_response"
Cohesion: 0.12
Nodes (20): get_activities(), admin_delete_app(), admin_get_app(), admin_toggle_publish(), admin_update_app(), _check_app_access(), admin_delete_user(), admin_create_version() (+12 more)

### Community 25 - "stock_analysis/routes.py"
Cohesion: 0.11
Nodes (15): _by_external(), create_stock_analysis(), _display_name(), _get_head(), get_stock_analysis(), list_stock_analyses(), list_stock_analysis_rows(), _naive() (+7 more)

### Community 26 - "asyncio"
Cohesion: 0.13
Nodes (21): Notification, NotificationUserStatus, _check_notification_access(), create_notification(), delete_notification(), get_company_notifications(), get_notification(), get_unread_count() (+13 more)

### Community 27 - "station/schemas.py"
Cohesion: 0.08
Nodes (26): ShiftCashboxRow, ShiftHourRow, ShiftLineRow, ShiftPaymentRow, ShiftProductRow, ShiftReceiptPayment, ShiftReceiptRow, ShiftReportListResponse (+18 more)

### Community 28 - "minio_storage.py"
Cohesion: 0.09
Nodes (21): clear_data(), export_data(), import_data(), serve_upload(), delete_all(), delete_prefix(), download_to_dir(), _env_num() (+13 more)

### Community 29 - "access_of"
Cohesion: 0.14
Nodes (12): access_of(), allowed_sections(), apply_overrides(), can_edit_mxik(), can_view(), get_admin_user(), role_value(), section_of() (+4 more)

### Community 30 - "ai_assistant.py"
Cohesion: 0.09
Nodes (29): AiConfig, _api_overview(), ask(), dispatch(), AskResult, audit(), _cell(), company_for() (+21 more)

### Community 31 - "suggest.py"
Cohesion: 0.11
Nodes (20): _by_barcode(), _cache_get(), _cache_put(), _candidates(), canon(), _fts_query(), _idf_weights(), invalidate_cache() (+12 more)

### Community 32 - "system_monitor/routes.py"
Cohesion: 0.12
Nodes (21): _collect_cpu_info(), _collect_processes(), _collect_system_info(), get_cpu_info(), get_database_info(), get_disk_info(), get_memory_info(), get_network_info() (+13 more)

### Community 33 - "sale_export.py"
Cohesion: 0.12
Nodes (19): _sales_export_data(), chunks(), item_of(), names(), payment_of(), build_workbook(), export_filename(), ExportData (+11 more)

### Community 35 - "pos_sync"
Cohesion: 0.12
Nodes (12): ack_no_barcode(), correct_from_1c(), delete_from_1c(), _doc_ids_suffix(), _log_message(), pos_sync(), _problems(), retry_sync_queue_item() (+4 more)

### Community 36 - "app_version/routes.py"
Cohesion: 0.12
Nodes (20): create_app(), create_version(), delete_app(), delete_version(), get_app(), get_latest_version(), get_version(), list_apps() (+12 more)

### Community 37 - "tenancy.py"
Cohesion: 0.05
Nodes (30): _as_int(), resolve_request_tenant(), tenant_from_token(), TenantMiddleware, authenticate_websocket(), unified_websocket_handler(), decode_token(), verify_supervisor_grant() (+22 more)

### Community 38 - "Issue tracker: GitHub"
Cohesion: 0.06
Nodes (30): Before exploring, read these, Domain Docs, File structure, Flag ADR conflicts, Use the glossary's vocabulary, Conventions, Issue tracker: GitHub, Pull requests as a triage surface (+22 more)

### Community 39 - "typing"
Cohesion: 0.04
Nodes (32): CartRemovalBatch, CartRemovalBatchResult, CartRemovalIn, CartRemovalOut, CustomerBalanceResponse, CustomerBase, CustomerCreate, CustomerTransactionResponse (+24 more)

### Community 40 - "no_barcode.py"
Cohesion: 0.16
Nodes (13): ack(), all_entries(), count(), entry_key(), _existing_keys(), _key(), list_entries(), public() (+5 more)

### Community 41 - "label_request/routes.py"
Cohesion: 0.14
Nodes (16): LabelRequest, LabelRequestStatus, _announce(), create_label_request(), _get(), get_label_request(), list_label_requests(), mark_label_request_printed() (+8 more)

### Community 42 - "MXSell Mijoz Ilovasi (Mobil) — API Hujjatlari"
Cohesion: 0.06
Nodes (30): 10. Ilova uchun ish oqimi (xulosa), 11.1. QR orqali mijozni kompaniyaga biriktirish, 11. Kassa uchun: QR bilan mijoz biriktirish (kassir tokeni), 1.1. Kod so'rash, 1.2. Kodni tasdiqlash (kirish), 1.3. Tokenni yangilash, 1. Kirish (Auth), 4.1. Kompaniya katalogi (+22 more)

### Community 43 - "mobile_service.py"
Cohesion: 0.07
Nodes (28): CustomerAccount, CustomerCompanyLink, CustomerFavorite, CustomerOrder, CustomerOtp, CustomerSupplier, verify(), VerifyRequest (+20 more)

### Community 44 - "analytics/routes.py"
Cohesion: 0.25
Nodes (10): analytics_overview(), analytics_products(), analytics_recommendations(), analytics_seasonality(), analytics_stock(), analytics_top_products(), _period(), _period_dict() (+2 more)

### Community 45 - "sync/schemas.py"
Cohesion: 0.08
Nodes (21): CustomerResponse, SyncDirection, SyncEntityType, SyncLog, SyncOperation, SyncStatus, From1CRequest, NoBarcodeAckRequest (+13 more)

### Community 46 - "station_report"
Cohesion: 0.21
Nodes (9): _q2(), _box_key(), _cashbox_rows(), _finish_cashboxes(), _merge_cashboxes(), _public_cashboxes(), _staff_rows(), station_report() (+1 more)

### Community 47 - "Triage"
Cohesion: 0.06
Nodes (28): Bad agent brief, Complete acceptance criteria, Durability over precision, Examples, Explicit scope boundaries, Good agent brief (bug), Good agent brief (enhancement), Good agent brief (PR) (+20 more)

### Community 48 - "routers/auth.py"
Cohesion: 0.10
Nodes (13): ChangePasswordRequest, LoginRequest, ProfileUpdate, UserBase, UserCreate, UserDetail, UserResponse, UserUpdate (+5 more)

### Community 49 - "cached_tenants"
Cohesion: 0.12
Nodes (10): _api_keys_context(), customer_account_detail(), _login_slug(), _nav_tenants(), _username_candidates(), _username_suggestions(), _username_taken(), users_suggest_username() (+2 more)

### Community 50 - "web_routes.py"
Cohesion: 0.12
Nodes (40): CustomerAddress, CustomerOrderItem, _account(), _active_link(), addresses_add(), addresses_page(), addresses_remove(), balance_page() (+32 more)

### Community 51 - "UserType"
Cohesion: 0.05
Nodes (59): ActivityService, authenticate(), _build_cache_data(), create_access_token(), create_jwt_tokens(), _update_fcm_bg(), _upgrade_hash_bg(), _user_cache_key() (+51 more)

### Community 52 - "a"
Cohesion: 0.06
Nodes (24): a(), aa(), afterDatasetsUpdate(), afterUpdate(), determineDataLimits(), g(), g(), ki() (+16 more)

### Community 53 - "FiscalReceiptStatus"
Cohesion: 0.21
Nodes (8): FiscalReceiptStatus, FiscalReceiptBrief, FiscalReceiptManualUpdate, FiscalReceiptResponse, FiscalResultIn, OriginalReceipt, PendingReturnLine, ReturnFiscalResponse

### Community 54 - "stock_analysis/service.py"
Cohesion: 0.12
Nodes (21): analyze(), _d(), _db_price(), _dec(), _flag(), _item_keys(), _json(), _kind() (+13 more)

### Community 55 - "teach/SKILL.md"
Cohesion: 0.07
Nodes (25): Learning Record Format, Numbering, Optional sections, Supersession, Template, What does _not_ qualify, When to write a learning record, MISSION.md Format (+17 more)

### Community 56 - "Branch"
Cohesion: 0.07
Nodes (33): Branch, _check_branch_external_id(), create_branch(), delete_branch(), get_branch(), list_branches(), update_branch(), BranchBase (+25 more)

### Community 57 - "n"
Cohesion: 0.07
Nodes (9): Be(), beforeUpdate(), gn(), initialize(), n(), ne(), numeric(), xn() (+1 more)

### Community 59 - "Process"
Cohesion: 0.07
Nodes (25): 1. State the question, 2. Isolate the logic in a portable module, 3. Build the shareable HTML file, 4. Hand it over, 5. Capture the answer and the prototype, Anti-patterns, Logic Prototype, Process (+17 more)

### Community 60 - "catalog_service.py"
Cohesion: 0.31
Nodes (3): build_order_items(), catalog_products(), effective_prices()

### Community 61 - "AppService"
Cohesion: 0.10
Nodes (16): admin_get_apps(), download_version(), get_app(), get_apps(), get_featured(), get_newest(), get_recently_updated(), get_screenshots() (+8 more)

### Community 62 - "UserRepository"
Cohesion: 0.10
Nodes (10): UserRepository, admin_create_app(), admin_create_user(), admin_get_user(), admin_get_users(), admin_update_user(), change_password(), get_me() (+2 more)

### Community 63 - "fill_products"
Cohesion: 0.18
Nodes (5): count_mxik(), fill_products(), import_mxik(), search_mxik(), suggest_mxik()

### Community 64 - "name"
Cohesion: 0.14
Nodes (20): name(), pending(), 2.10 BRANCH — filial, 2.11 Muhim semantika, 2.12.1 Bitta sotuv — `POST /api/v1/sales/{id}/cancel`, 2.12 SALE_CANCEL — sotuvni bekor qilish (storno), 2.13.1 Bitta sotuv — `PATCH /api/v1/sales/{id}`, 2.13 SALE_UPDATE — sotuvni tahrirlash (tarix bilan) (+12 more)

### Community 65 - "text"
Cohesion: 0.18
Nodes (4): text(), ensure_scale_indexes(), drop_invalid_indexes(), TenantIdTests

### Community 66 - "db_setup.py"
Cohesion: 0.12
Nodes (17): DBSettings, setup_save(), setup_test(), setup_test_current(), create_all_tables(), apply_and_reconnect(), build_db_url(), get_current_db_params() (+9 more)

### Community 67 - "inRange"
Cohesion: 0.15
Nodes (18): Admin panel: ro'yxat va nuqta sahifasi, Bandlik (kim kassada) va smena (ochish/yopish), Sotuv nuqtalari (kassa stansiyalari), average(), dataset(), getCenterPoint(), index(), inRange() (+10 more)

### Community 68 - "mxik/service.py"
Cohesion: 0.14
Nodes (14): MxikCode, _cell(), _code(), count_codes(), _count_codes_db(), get_code(), import_template(), ImportResult (+6 more)

### Community 69 - "BaseModel"
Cohesion: 0.04
Nodes (56): explain(), OrderItemCreate, PackageCodeItem, FiscalStatus, PaymentStatus, SaleStatus, CashboxBase, CashboxCreate (+48 more)

### Community 70 - "promotion/routes.py"
Cohesion: 0.06
Nodes (35): company_product_ids(), scope_promotion_refs(), DiscountType, Promotion, PromotionCategory, PromotionKind, PromotionProduct, PromotionScope (+27 more)

### Community 71 - "API Endpoint'lar"
Cohesion: 0.08
Nodes (24): Admin Panel, API Endpoint'lar, Autentifikatsiya, Autentifikatsiya (`/api/v1/authentication`), Benchmark'lar, Benchmark natijalari namunasi, Boshlang'ich sozlash, Boshqa endpoint'lar (+16 more)

### Community 72 - "Codebase Design"
Cohesion: 0.09
Nodes (21): 1. In-process, 2. Local-substitutable, 3. Remote but owned (Ports & Adapters), 4. True external (Mock), Deepening, Dependency categories, Seam discipline, Testing strategy: replace, don't layer (+13 more)

### Community 73 - "fiscal/routes.py"
Cohesion: 0.13
Nodes (14): scoped_sale_ids(), FiscalService, FiscalReceipt, get_sale_fiscal(), list_fiscal_receipts(), pending_fiscal_externals(), pending_fiscal_returns(), report_return_fiscal() (+6 more)

### Community 74 - "admin_screenshots.py"
Cohesion: 0.19
Nodes (5): admin_delete_screenshot(), admin_upload_screenshots(), _check_app_access(), _delete_screenshot_file(), delete_file()

### Community 75 - "list_cart_removals"
Cohesion: 0.19
Nodes (5): describe(), list_cart_removals(), _naive(), push_cart_removals(), apply()

### Community 76 - "analytics/service.py"
Cohesion: 0.24
Nodes (18): _all_keys(), _branch_warehouses(), _bucket_expr(), _d(), _label(), money(), overview(), _pct() (+10 more)

### Community 77 - "During the session"
Cohesion: 0.09
Nodes (19): ADR Format, Numbering, Optional sections, Template, What qualifies, When to offer an ADR, CONTEXT.md Format, Rules (+11 more)

### Community 78 - "AppRepository"
Cohesion: 0.09
Nodes (12): _read_env(), AppRepository, CategoryRepository, VersionRepository, admin_dashboard(), get_categories(), get_stats(), CategoryService (+4 more)

### Community 79 - "_shift_stock"
Cohesion: 0.10
Nodes (16): _apply_inventory_audits(), _apply_stock_documents(), _apply_stock_snapshots(), _apply_write_offs(), delete_stock_documents(), delete_stock_transfers(), warehouse_id_of(), _insert_rows() (+8 more)

### Community 80 - "HTML Report Format"
Cohesion: 0.10
Nodes (18): Call-graph collapse, Candidate card, Cross-section (good for layered shallowness), Diagram patterns, Hand-built boxes-and-arrows (when Mermaid's layout fights you), Header, HTML Report Format, Mass diagram (good for "interface as wide as implementation") (+10 more)

### Community 81 - "Tenant"
Cohesion: 0.11
Nodes (14): apply_indexes(), concurrent_index_statement(), create_tenant(), _engine_for(), ensure_company_row(), ensure_tenant_database(), index_name_of(), missing_index_statements() (+6 more)

### Community 82 - "url_with_database"
Cohesion: 0.20
Nodes (8): _default_engine_url(), create_database_if_missing(), database_exists(), drop_tenant_database(), tenant_database_size(), tenant_db_name(), url_parts(), url_with_database()

### Community 83 - "Ba"
Cohesion: 0.14
Nodes (10): afterDraw(), afterEvent(), afterInit(), Ba, Bi(), Ci(), Fi(), f() (+2 more)

### Community 84 - "sn"
Cohesion: 0.09
Nodes (9): addBox(), addElements(), configure(), en, removeBox(), sn, start(), stop() (+1 more)

### Community 85 - "template.sh"
Cohesion: 0.23
Nodes (17): ask(), ask_secret(), banner(), _clear(), _existing(), finish(), note(), open_url() (+9 more)

### Community 86 - "errors.py"
Cohesion: 0.11
Nodes (15): _envelope(), explain_sync_error(), friendly_validation_message(), http_exception_handler(), install_error_handlers(), integrity_error_handler(), _looks_uzbek(), _pg_error() (+7 more)

### Community 87 - "alembic_version/routes.py"
Cohesion: 0.17
Nodes (7): AlembicVersion, PureBase, create_alembic_version(), delete_alembic_version(), list_alembic_versions(), AlembicVersionCreate, AlembicVersionResponse

### Community 88 - "_cid"
Cohesion: 0.05
Nodes (27): api_docs_ai_settings(), api_docs_ai_status(), api_docs_ai_test(), _cashboxes_in_scope(), _cid(), _company_branch_ids_subq(), _company_user_ids_subq(), _accept() (+19 more)

### Community 89 - "xt"
Cohesion: 0.09
Nodes (7): an(), as(), ln(), on, rs(), ts(), xt

### Community 90 - "json"
Cohesion: 0.06
Nodes (33): BranchSetting, branch_setting_history(), _check_key(), get_branch_setting(), _newest(), normalize_low_stock(), _normalize_settings_access(), _out() (+25 more)

### Community 91 - "bo"
Cohesion: 0.22
Nodes (3): bo, H(), xo()

### Community 92 - "Ma'lumotlar ombori xaritasi"
Cohesion: 0.08
Nodes (25): 1. Umumiy manzara, 2. Jadvallar ro'yxati, 3. Kim kimga bog'langan (o'chirish tartibi uchun), 4. Tekshirish uchun tayyor so'rovlar, 5.1. Avval nima o'chishini ko'ring, 5.2. Filialning sotuvlari va qoldig'ini tozalash, 5.3. Faqat narxlarni tozalash (tovarlarni filialdan uzish), 5.4. Faqat qoldiqni nolga tushirish (+17 more)

### Community 93 - "Ask Matt"
Cohesion: 0.12
Nodes (14): Phase boundaries, Primary and secondary sources, The five options, The tree, These are judgement calls, Ask Matt, Codebase health, Context hygiene (+6 more)

### Community 94 - "Jonli ulanish (realtime)"
Cohesion: 0.22
Nodes (8): GoDex Manager, Hodisalar, Jonli ulanish (realtime), Kassa dasturi, `negative_sale` — 2026-10-06, Oqim (Redis), So'rov bilan — `GET /api/v1/realtime/events?since=<cursor>&limit=200`, WebSocket — `GET /api/v1/realtime/ws?token=<token>`

### Community 95 - "learn.py"
Cohesion: 0.20
Nodes (9): backfill_all(), backfill_session(), _canon(), count_choices(), remember_in(), _rows(), _run_backfill_logged(), schedule_backfill() (+1 more)

### Community 96 - "working_session_tracking/routes.py"
Cohesion: 0.18
Nodes (13): UserResponse, WorkingSession, create_working_session(), delete_working_session(), get_user_work_start_time(), get_user_working_sessions(), get_working_session(), list_working_sessions() (+5 more)

### Community 97 - "sync/services.py"
Cohesion: 0.08
Nodes (16): PaymentCreate, SaleItemCreate, _apply_branch_fiscal(), apply_stock_transfer(), warehouse_of(), _dec_or_none(), _parse_document_date(), _parse_number() (+8 more)

### Community 98 - "Multi-tenant: har kompaniyaga alohida baza"
Cohesion: 0.11
Nodes (17): Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali, Bazalar (multi-tenant), Deploy — Dokploy + Railpack, GitHub Actions orqali deploy (tavsiya etilgan yo'l), Ishlash rejimi va chegaralar (tezlik, katta ma'lumot), Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda, PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`), Redis (+9 more)

### Community 99 - "Diagnosing Bugs"
Cohesion: 0.13
Nodes (14): Completion criterion: a tight loop that goes red, Diagnosing Bugs, Minimise, Non-deterministic bugs, Phase 1: Build a feedback loop, Phase 2: Reproduce + minimise, Phase 3: Hypothesise, Phase 4: Instrument (+6 more)

### Community 100 - "_in"
Cohesion: 0.10
Nodes (14): apply_scale_slots(), _arr(), _as_bool(), attach_barcodes(), _blank_to_none(), _clean_barcodes(), detach_barcodes_outside(), _flag() (+6 more)

### Community 101 - "mxik/schemas.py"
Cohesion: 0.22
Nodes (8): MxikCodeOut, MxikFillAmbiguous, MxikFillBad, MxikFillCandidate, MxikFillMatch, MxikFillResult, MxikImportResult, MxikSuggestionOut

### Community 102 - "User"
Cohesion: 0.05
Nodes (47): _assigned_or(), assigned_warehouse_ids(), company_branch_ids(), company_user_ids(), is_superadmin(), _own_branch_or_fallback(), scope_by_branch(), scope_by_warehouse() (+39 more)

### Community 103 - "cashbox_report"
Cohesion: 0.22
Nodes (5): cashbox_report(), _naive(), sales_summary(), filtered(), mine()

### Community 104 - "Steps"
Cohesion: 0.12
Nodes (14): 1. Detect package manager, 2. Install dependencies, 3. Initialize Husky, 4. Create `.husky/pre-commit`, 5. Create `.lintstagedrc`, 6. Create `.prettierrc` (if missing), 7. Verify, 8. Commit (+6 more)

### Community 105 - "Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
Cohesion: 0.50
Nodes (3): Answer, Outcome, Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

### Community 106 - "dataclasses"
Cohesion: 0.15
Nodes (6): entities_for(), Entity, EntityExample, EntityKey, _k(), search_terms()

### Community 107 - "api_log/service.py"
Cohesion: 0.09
Nodes (24): _capturable(), body_limit(), classify_source(), clear(), clip_body(), count(), enabled(), fetch() (+16 more)

### Community 109 - "Test-Driven Development"
Cohesion: 0.15
Nodes (10): Designing for Mockability, When to Mock, Anti-patterns, Rules of the loop, Seams: where tests go, Test-Driven Development, What a good test is, Bad Tests (+2 more)

### Community 110 - "Process"
Cohesion: 0.15
Nodes (12): 1. Gather context, 2. Explore the codebase (optional), 3. Draft vertical slices, 4. Quiz the user, 5. Publish the tickets to the configured tracker, Acceptance criteria, Blocked by, <NN>: <Ticket title> (+4 more)

### Community 111 - "writing-for-agents/SKILL.md"
Cohesion: 0.15
Nodes (11): Context pointers, Information hierarchy, Leading words, Invocation, Router skills, Skill mechanics, Splitting by invocation, Pruning (+3 more)

### Community 112 - "DesktopAppVersion"
Cohesion: 0.20
Nodes (7): copy_tenant_versions_to_control(), _drop_tenant_table(), _has_tenant_table(), _merge_into_control(), _read_tenant_rows(), _retire_tenant_tables(), DesktopAppVersion

### Community 113 - "low_stock/service.py"
Cohesion: 0.11
Nodes (14): CustomerTransactionType, branch_warehouses(), compute(), _f(), scope_warehouse_ids(), _collect(), _discard(), _emit() (+6 more)

### Community 115 - "MXSell'dan ma'lumot olish — sodda qo'llanma"
Cohesion: 0.10
Nodes (21): cashier_name(), API, Qachon yoziladi (kassa dasturi), Qayerda ko'rinadi, Savatdan o'chirilganlar, 10. To'liq nusxa olish, 11. Ko'p so'raladigan savollar, 1. Tizim qanday ishlaydi — bir qarashda (+13 more)

### Community 116 - "Steps"
Cohesion: 0.17
Nodes (11): 1. Detect the environment, 2. Install dependency-cruiser, 3. Write the config, 4. Wire it into the checks, 5. Scaffold the example package, 6. Prove the rules bite, 7. Document the convention, Notes (+3 more)

### Community 117 - "wayfinder/SKILL.md"
Cohesion: 0.17
Nodes (11): Chart the map, Fog of war, Invocation, Out of scope, Plan, don't do, Refer by name, The Map, The map body (+3 more)

### Community 118 - "de"
Cohesion: 0.26
Nodes (4): ce(), de, dt(), he()

### Community 119 - "fill.py"
Cohesion: 0.11
Nodes (14): _wants_fill(), apply_fill(), bad_mxik_reason(), _fillable_products(), FillAmbiguous, FillBad, FillCandidate, FillMatch (+6 more)

### Community 120 - "ensure_runtime_columns"
Cohesion: 0.20
Nodes (5): ensure_runtime_columns(), ensure_runtime_tables(), forget_tenant_engine(), missing_runtime_columns(), _runtime_tables()

### Community 122 - "middleware/auth.py"
Cohesion: 0.19
Nodes (10): get_current_user(), _get_user_from_main_api_jwt(), require_admin(), _hash_password(), _verify_password(), create_access_token(), create_refresh_token(), decode_token() (+2 more)

### Community 123 - "cashback/service.py"
Cohesion: 0.18
Nodes (8): CashbackRule, CustomerBonusTransaction, accrue_after_sale(), accrue_for_sale(), active_rules(), money(), qualifies(), rule_bonus()

### Community 124 - "_check_cashbox_branch"
Cohesion: 0.20
Nodes (4): _check_cashbox_branch(), create_cashbox(), reorder_cashboxes(), update_cashbox()

### Community 125 - "branch/reset.py"
Cohesion: 0.14
Nodes (9): capture_sales(), _iso(), record_reset(), BranchResetPreview, normalize_scopes(), preview_branch_reset(), count(), reset_branch() (+1 more)

### Community 126 - "main"
Cohesion: 0.32
Nodes (9): dispose_all(), columns(), copy_table(), main(), _pg(), reset_sequences(), table_exists(), tenant_is_empty() (+1 more)

### Community 127 - "zt"
Cohesion: 0.09
Nodes (15): Bt(), color(), Ee(), Ft(), Gt(), It(), jt(), kt() (+7 more)

### Community 128 - "3.1 SALE — sotuv (to'liq test tanasi)"
Cohesion: 0.25
Nodes (8): 3.1.1 SALE bekor qilindi — `operation: "CANCEL"`, 3.1.2 SALE tahrirlandi — `operation: "UPDATE"`, 3.1 SALE — sotuv (to'liq test tanasi), 3.2 RETURN — qaytarish (to'liq test tanasi), 3.3 PAYMENT — mijozning qarz to'lovi, 3.4 1C nima qaytarishi kerak, 3.4 1C servisini lokal test qilish, 3. B yo'nalish — MXSell → 1C (operatsiyalar)

### Community 129 - "trace"
Cohesion: 0.18
Nodes (10): scope_warehouses(), _mentions(), _name(), _q(), trace(), day(), flag(), pseudo() (+2 more)

### Community 130 - "Steps"
Cohesion: 0.22
Nodes (8): 1. Ask scope, 2. Copy the hook script, 3. Add hook to settings, 4. Ask about customization, 5. Verify, Setup Git Guardrails, Steps, What Gets Blocked

### Community 131 - "Scaffold Exercises"
Cohesion: 0.22
Nodes (8): Directory naming, Example: stubbing from a plan, Exercise variants, Lint rules summary, Moving/renaming exercises, Required files, Scaffold Exercises, Workflow

### Community 132 - "to-spec/SKILL.md"
Cohesion: 0.22
Nodes (8): Further Notes, Implementation Decisions, Out of Scope, Problem Statement, Process, Solution, Testing Decisions, User Stories

### Community 134 - "spawn"
Cohesion: 0.10
Nodes (18): dump_tenant_database(), tool_env(), _clean_schema(), database_tools_status(), _ensure_backups_dir(), export_database(), import_database(), import_database_by_password() (+10 more)

### Community 136 - "Migrate to Shoehorn"
Cohesion: 0.20
Nodes (9): `as Type` → `fromPartial()`, `as unknown as Type` → `fromAny()`, Install, Large objects with few needed properties, Migrate to Shoehorn, Migration patterns, When to use each, Why shoehorn? (+1 more)

### Community 137 - "customer/services.py"
Cohesion: 0.18
Nodes (7): CustomerBalance, CustomerTransaction, apply_customer_balance(), cashbox_external_id(), record_customer_transaction(), tx_balance_delta(), 2.16 SALE — 1C'dan sotuv importi (tarixiy)

### Community 138 - "<Questionnaire title>"
Cohesion: 0.25
Nodes (7): Anything else?, Context, Document structure, How to answer, <Questionnaire title>, <Theme heading>, What load is the system expected to handle at launch?

### Community 139 - "writing-shape/SKILL.md"
Cohesion: 0.25
Nodes (7): Conversational feel, Format arguments to actually have, Grounding, Out of scope, Pulling from the pile, The loop, Writing rhythm

### Community 140 - "BaseModel"
Cohesion: 0.22
Nodes (4): AppCreate, AppUpdate, VersionCreate, VersionUpdate

### Community 141 - "diagnostics.py"
Cohesion: 0.15
Nodes (23): Check, check_background(), check_control_db(), check_desktop(), check_firebase(), check_logins(), check_minio(), probe() (+15 more)

### Community 142 - "exp.py"
Cohesion: 0.32
Nodes (3): Company, populate_users(), User

### Community 143 - "reset_company"
Cohesion: 0.25
Nodes (6): _audit_counts(), CompanyResetPreview, preview_company_reset(), count(), reset_company(), _restart_sequences()

### Community 144 - "Process"
Cohesion: 0.29
Nodes (6): 1. Scope the procedure, 2. Map each stage's journey, 3. Author the wizard, 4. Verify and hand off, Process, Wizard

### Community 146 - "customer/routes.py"
Cohesion: 0.12
Nodes (22): add_employee(), ensure_account_and_link(), Customer, attach_customer_by_qr(), AttachByQr, _basic_auth_header(), create_client_in_1c(), create_customer() (+14 more)

### Community 147 - "pg_tools.py"
Cohesion: 0.24
Nodes (7): find_tool(), install_status(), _run(), start_background_install(), tools_present(), _version_key(), _get_pg_tool()

### Community 148 - "re"
Cohesion: 0.18
Nodes (6): ai_query(), AIQueryRequest, _build_db_map(), _clean_sql(), LoggedAsyncClient, validate_sql()

### Community 150 - "ho"
Cohesion: 0.07
Nodes (10): ei(), _generate(), ho(), init(), je(), lt(), nt(), qe() (+2 more)

### Community 151 - "writing-beats/SKILL.md"
Cohesion: 0.33
Nodes (5): Ending the journey, Grounding, Pulling from the pile, What is a beat, Writing rhythm

### Community 152 - "product_history.py"
Cohesion: 0.09
Nodes (24): CartRemoval, ProductBarcode, ScaleSlot, _between(), _cart_query(), _count(), counts(), csv_table() (+16 more)

### Community 153 - "loop-me/SKILL.md"
Cohesion: 0.40
Nodes (4): Definition of done, The loop lens, The workspace, Vocabulary

### Community 154 - "Reference"
Cohesion: 0.40
Nodes (4): Files, Implementation vs Review, Reference, Steps

### Community 156 - "cart_removal_export.py"
Cohesion: 0.31
Nodes (6): build_workbook(), export_filename(), ExportData, ExportRow, _num(), _when()

### Community 157 - "restock.py"
Cohesion: 0.14
Nodes (15): list_keys(), stream_object(), apply_restock(), backups_dir(), DumpInfo, ensure_local(), _download(), extract_sale_movements() (+7 more)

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

### Community 162 - "Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`"
Cohesion: 0.29
Nodes (6): Admin panel, API, Manba — Excel shabloni (`docs/shablon.xlsx`), Qidiruv (API `GET /api/v1/mxik?q=`, admin tanlagichi «Tasnif ▾»), Tasnif (MXIK/IKPU) ma'lumotnomasi — `mxik_codes`, Tovarlarga MXIK'ni Tasnif'dan to'ldirish (shtrix-kod bo'yicha)

### Community 163 - "sqlalchemy"
Cohesion: 0.02
Nodes (55): downgrade(), upgrade(), upgrade(), downgrade(), upgrade(), upgrade(), upgrade(), upgrade() (+47 more)

### Community 164 - "Sections"
Cohesion: 0.33
Nodes (5): Evidence, Guidance, Merge Danger, Sections, Summary

### Community 169 - "Op"
Cohesion: 0.11
Nodes (7): Op, Kassa tez tanlovi — `GET /api/v1/analytics/top-products`, Menejer hisobotlari — `/api/v1/analytics`, Omborchi hisobi (GoDexManager) — 2026-10-05, Filial bo'ylab umumiy kassa sozlamalari — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 171 - "prepare_all_tenants"
Cohesion: 0.12
Nodes (10): _alembic_config_for(), alembic_head(), ensure_control_schema(), _apply(), _ensure_tenant_id_sequence(), _existing_databases(), migrate_database(), migration_lock() (+2 more)

### Community 173 - "indexes.py"
Cohesion: 0.31
Nodes (5): Behavioral, not procedural, _ensure_on(), ensure_search_indexes(), _run_logged(), schedule()

### Community 195 - "desktop_update/routes.py"
Cohesion: 0.11
Nodes (13): app_kind(), download_desktop_app(), file_name_for(), get_desktop_app_version(), _latest(), list_desktop_app_versions(), object_key_for(), register_desktop_app_version() (+5 more)

### Community 196 - "api_docs.py"
Cohesion: 0.10
Nodes (28): Body, build_catalog(), _build_op(), Catalog, Category, _core(), _deref(), _desc() (+20 more)

### Community 197 - "api_docs_ai_ask"
Cohesion: 0.33
Nodes (3): catalog_for(), api_docs_ai_ask(), api_docs_postman()

### Community 198 - "Process"
Cohesion: 0.25
Nodes (7): 1. Pin the fixed point, 2. Identify the spec source, 3. Identify the standards sources, 4. Spawn both sub-agents in parallel, 5. Aggregate, Process, Why two axes

### Community 199 - "ProductExpiry"
Cohesion: 0.15
Nodes (4): list_expiring(), ProductExpiry, _parse_shelf_date(), upsert_shelf_life()

### Community 201 - "translit.py"
Cohesion: 0.31
Nodes (4): normalize(), to_cyrillic(), to_latin(), variants()

### Community 202 - "answer_html"
Cohesion: 0.29
Nodes (5): answer_html(), AI yordamchi (admin API hujjat sahifasi), Endpointlar (admin sessiyasi bilan), Nega o'zgartira olmaydi (texnik kafolat), Sozlash

### Community 203 - "marking/routes.py"
Cohesion: 0.18
Nodes (10): scope_by_product(), MarkingCodeStatus, get_marking_code(), list_marking_codes(), receive_marking_codes(), _require_write(), update_marking_code(), MarkingCodeReceive (+2 more)

### Community 204 - "sales_analytics_json"
Cohesion: 0.33
Nodes (3): sales_analytics_json(), bucket(), scoped()

### Community 206 - "render_guide"
Cohesion: 0.33
Nodes (4): Guide, _guide_title(), render_guide(), _walk()

### Community 207 - "k6f2c0d5e7a8_stock_history_any_increase.py"
Cohesion: 0.83
Nodes (3): downgrade(), _replace_update_trigger(), upgrade()

### Community 208 - "Umumiy qoidalar"
Cohesion: 0.25
Nodes (8): Buyurtma holatlari (`status`), Hisob rollari (`account.role`), Hisob turlari (`account.kind`), Korporativ xodim rollari (`link.role`), OTP qoidalari, Telefon formati, Umumiy qoidalar, Xatolar

### Community 209 - "user_detail"
Cohesion: 0.09
Nodes (11): role_access(), _branch_names_for_prices(), _managers_for(), _products_export_data(), role_order(), user_detail(), _user_warehouse_links(), _uw_view() (+3 more)

### Community 211 - "use_grant"
Cohesion: 0.33
Nodes (3): approver_id(), approver_name(), use_grant()

### Community 212 - "Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel"
Cohesion: 0.33
Nodes (5): API (`/api/v1/low-stock`), Chegara, GoDexManager, Qaysi tovarlar, qaysi ombor, Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel

### Community 213 - "Qoldiq analizi (admin panel)"
Cohesion: 0.29
Nodes (6): 1C dan API orqali (faylsiz), Farqni izlash («Izlash»), Fayl, Natija sahifasi, Qoldiq analizi (admin panel), Solishtirish

### Community 215 - "MXSellBackend — Claude uchun qisqa yo'riqnoma"
Cohesion: 0.40
Nodes (4): Ekotizim (uchta repo birga ishlaydi), Ishga tushirish / tekshirish, Konvensiyalar, MXSellBackend — Claude uchun qisqa yo'riqnoma

### Community 217 - "3. Kompaniyalar va korporativ"
Cohesion: 0.22
Nodes (9): 3.1. Mening kompaniyalarim, 3.1a. Kompaniya filiallari (do'konlar), 3.2. Xodimlar ro'yxati, 3.3. Xodim qo'shish, 3.4. Xodimni o'chirish, 3.5. O'z yetkazib beruvchilarim, 3.6. Yetkazib beruvchi qo'shish, 3.7. Yetkazib beruvchini o'chirish (+1 more)

### Community 220 - "2. Profil va balans"
Cohesion: 0.33
Nodes (6): 2.1. Mening profilim, 2.2. Profilni tahrirlash, 2.3. Balanslar (qarz), 2.4. QR kod (kassa skanerlashi uchun), 2.5. Kashbek, 2. Profil va balans

### Community 225 - "Product"
Cohesion: 0.13
Nodes (17): Product, PosStation, ShiftReport, station_reports(), compute(), create(), _d(), day_window() (+9 more)

### Community 238 - "autofill.py"
Cohesion: 0.12
Nodes (14): _after_commit(), _collect(), _discard(), drain(), fill_for(), fill_in_session(), fill_later(), install() (+6 more)

### Community 246 - "low_stock/routes.py"
Cohesion: 0.12
Nodes (21): export_filename(), _branch(), _can_read(), _can_write(), _compute(), export_low_stock(), get_thresholds(), list_low_stock() (+13 more)

### Community 247 - "2.6 STOCK — qoldiq"
Cohesion: 0.40
Nodes (5): 2.6.1 Hujjatni tuzatish — `PATCH /api/v1/sync/from-1c`, 2.6.2 STOCK_TRANSFER — ombordan omborga ko'chirish, 2.6.3 WRITE_OFF — hisobdan chiqarish (yaroqsiz, muddati o'tgan tovar), 2.6.4 INVENTORY_AUDIT — reviziya (inventarizatsiya), 2.6 STOCK — qoldiq

### Community 249 - "Filial chek shabloni — «Hammaga yuklash»"
Cohesion: 0.40
Nodes (4): API, Filial chek shabloni — «Hammaga yuklash», Jadval, Kassa dasturi

### Community 253 - "User"
Cohesion: 0.09
Nodes (22): scope_sales(), _attach_returned(), cancel_sale_endpoint(), create_return(), create_sale(), _debt_exists(), delete_cashbox(), _filter_sales() (+14 more)

### Community 255 - "_correct_outgoing"
Cohesion: 0.10
Nodes (12): correct_inventory_audits(), _correct_outgoing(), correct_stocks(), correct_supplier_returns(), correct_write_offs(), _OutgoingKind, _resolve_stock_items(), upsert_inventory_audits() (+4 more)

### Community 258 - "x_report"
Cohesion: 0.29
Nodes (4): x_report(), Asosiy kassir — qaytarish va chekni bekor qilish, Chegirma huquqi (`can_discount`), Rahbar tasdig'i — bir martalik

### Community 259 - "Base"
Cohesion: 0.04
Nodes (28): App, Version, ResetAudit, _cashier_1c_id(), _cashier_name(), _ext(), _ext_via_sale(), _sale_field() (+20 more)

### Community 263 - "9. Xodimlar uchun buyurtma boshqaruvi (boshqa API)"
Cohesion: 0.50
Nodes (4): 9.1. Kompaniya buyurtmalari ro'yxati, 9.2. Buyurtmani qabul qilish (sotuv + qarz), 9.3. Buyurtmani rad etish, 9. Xodimlar uchun buyurtma boshqaruvi (boshqa API)

### Community 313 - "sms_providers.py"
Cohesion: 0.21
Nodes (4): get_provider(), LogProvider, SmsProvider, XabarchiProvider

## Knowledge Gaps
- **2 isolated node(s):** `DEBIAN_FRONTEND`, `mx-soft-distr`
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 2042 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **93 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `q()` connect `chart.umd.min.js` to `name`, `inRange`, `MXSell'dan ma'lumot olish — sodda qo'llanma`, `Tugayotgan tovarlar — chegara, ro'yxat, xabar, Excel`?**
  _High betweenness centrality (0.164) - this node is a cross-community bridge._
- **Are the 241 inferred relationships involving `User` (e.g. with `ai_query()` and `create_alembic_version()`) actually correct?**
  _`User` has 241 INFERRED edges - model-reasoned connections that need verification._
- **What connects `DEBIAN_FRONTEND`, `mx-soft-distr` to the rest of the system?**
  _2 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `branch_data/routes.py` be split into smaller, more focused modules?**
  _Cohesion score 0.1361344537815126 - nodes in this community are weakly interconnected._
- **Why does `cashier_name()` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `3.1 SALE — sotuv (to'liq test tanasi)`, `retail_admin/routes.py`, `User`, `typing`, `list_cart_removals`?**
  _High betweenness centrality (0.154) - this node is a cross-community bridge._
- **Should `User` be split into smaller, more focused modules?**
  _Cohesion score 0.04953560371517028 - nodes in this community are weakly interconnected._
- **Why does `API` connect `MXSell'dan ma'lumot olish — sodda qo'llanma` to `chart.umd.min.js`?**
  _High betweenness centrality (0.151) - this node is a cross-community bridge._