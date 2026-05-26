"""
Comprehensive Odoo topic definitions for fine-tuning.
Organized by domain — imported by generate_synthetic.py.
"""

# ── KNOWLEDGE TOPICS ─────────────────────────────────────────────────────────
# Each entry generates one Q&A training pair via Claude/Gemini.

TOPICS = [

    # ── ORM & Models ─────────────────────────────────────────────────────────
    "Odoo 19 ORM: _inherit vs _name — when to use each, with examples",
    "Odoo 19 ORM: store=True vs compute without store — performance tradeoffs",
    "Odoo 19 ORM: @api.depends vs @api.onchange — differences and correct usage",
    "Odoo 19 ORM: Many2many fields — create/write/unlink with (4,id), (6,0,[ids]) commands",
    "Odoo 19 ORM: One2many + inverse_name pattern with full working example",
    "Odoo 19 ORM: @api.constrains — validation with UserError, full example",
    "Odoo 19 ORM: SQL constraints vs Python constraints — when to use each",
    "Odoo 19 ORM: _order, _rec_name, _description — model meta attributes",
    "Odoo 19 ORM: search() vs search_read() vs browse() — when to use each",
    "Odoo 19 ORM: sudo() — correct usage, security implications, avoid misuse",
    "Odoo 19 ORM: with_context() and with_company() — passing context correctly",
    "Odoo 19 ORM: Delegated inheritance (_inherits) with full example",
    "Odoo 19 ORM: Selection fields with dynamic values via _fields_get",
    "Odoo 19 ORM: Custom model with sequence number (ir.sequence) — complete implementation",
    "Odoo 19 ORM: company_ids (multi-company) vs company_id — migration and usage",

    # ── Views & UI ───────────────────────────────────────────────────────────
    "Odoo 19 Views: form view with groups, pages, notebooks — complete XML",
    "Odoo 19 Views: list view with optional columns, decoration-*, editable — complete XML",
    "Odoo 19 Views: kanban view with groupby, quick_create, color field — complete XML",
    "Odoo 19 Views: search view with filters, group_by, domain — complete XML",
    "Odoo 19 Views: pivot and graph views — setup for reporting",
    "Odoo 19 Views: xpath position=after/before/replace/inside — patterns with examples",
    "Odoo 19 Views: attrs and invisible/required/readonly domain expressions",
    "Odoo 19 Views: statusbar with states and tracking — full pattern",
    "Odoo 19 Views: many2many_tags, many2many_checkboxes widget usage",
    "Odoo 19 Views: action buttons in form header — confirm dialogs, JS actions",

    # ── OWL / JavaScript ─────────────────────────────────────────────────────
    "Odoo 19 OWL: patch() to extend an existing component without replacing it",
    "Odoo 19 OWL: useState, useRef, useService hooks — real examples",
    "Odoo 19 OWL: custom field widget — extending a CharField with extra behavior",
    "Odoo 19 OWL: calling a Python controller from OWL via jsonrpc service",
    "Odoo 19 OWL: t-if / t-foreach / t-on-click in templates",
    "Odoo 19 OWL: adding a button to list view action bar with JS",

    # ── QWeb Reports ─────────────────────────────────────────────────────────
    "Odoo 19 QWeb: complete custom PDF report for sale.order — layout, logo, lines",
    "Odoo 19 QWeb: inherit and override account.move (invoice) PDF report with xpath",
    "Odoo 19 QWeb: avoid-page-break-inside, page break control",
    "Odoo 19 QWeb: d-flex layout for two-column sections in PDF",
    "Odoo 19 QWeb: t-field with t-options for currency, date, float formatting",
    "Odoo 19 QWeb: conditional blocks based on field values — t-if/t-elif/t-else",
    "Odoo 19 QWeb: custom paper format — page size, margins, header/footer",
    "Odoo 19 QWeb: multi-language report rendering and translation",
    "Odoo 19 QWeb: QR code and barcode embedding in PDF reports",
    "Odoo 19 QWeb: rendering Many2many / One2many lines in PDF with totals",

    # ── Controllers & Portal ─────────────────────────────────────────────────
    "Odoo 19: http.route controller — GET/POST, auth types, CSRF, JSON response",
    "Odoo 19: portal.mixin — access_token workflow, portal_ensure_token, complete example",
    "Odoo 19: portal controller with Qweb template — full working example",
    "Odoo 19: JSON-RPC controller returning paginated data",
    "Odoo 19: file upload endpoint — handling ir.attachment from portal",

    # ── Sales ────────────────────────────────────────────────────────────────
    "Odoo 19 Sales: sale.order lifecycle — draft → confirm → invoice → done",
    "Odoo 19 Sales: pricelists (product.pricelist) — setup and programmatic usage",
    "Odoo 19 Sales: sale.order.line computed fields — margin, discount, price computation",
    "Odoo 19 Sales: quotation template (sale.order.template) — setup and usage",
    "Odoo 19 Sales: custom sale order validation with multi-level approval",
    "Odoo 19 Sales: delivery methods and carrier integration on sale.order",
    "Odoo 19 Sales: recurring sales (subscription) — sale.subscription basics",
    "Odoo 19 Sales: customer portal — customizing the order view for portal users",

    # ── Purchase ─────────────────────────────────────────────────────────────
    "Odoo 19 Purchase: purchase.order lifecycle — RFQ → PO → receipt → bill",
    "Odoo 19 Purchase: vendor pricelists and multiple vendors on product.supplierinfo",
    "Odoo 19 Purchase: purchase order approval workflow — multi-level",
    "Odoo 19 Purchase: landed costs (stock.landed.cost) — setup and application",
    "Odoo 19 Purchase: blanket orders — setup, call-offs, remaining qty",
    "Odoo 19 Purchase: 3-way matching — PO, receipt, vendor bill reconciliation",

    # ── Inventory ────────────────────────────────────────────────────────────
    "Odoo 19 Inventory: stock.picking lifecycle — confirm → validate, backorders",
    "Odoo 19 Inventory: lot and serial number tracking — full setup and usage",
    "Odoo 19 Inventory: multi-warehouse routing — procurement rules, push/pull routes",
    "Odoo 19 Inventory: reordering rules (stock.warehouse.orderpoint) — min/max",
    "Odoo 19 Inventory: inventory adjustments (stock.quant) — programmatic updates",
    "Odoo 19 Inventory: landed costs allocation to stock moves",
    "Odoo 19 Inventory: package and pallet tracking (stock.quant.package)",
    "Odoo 19 Inventory: cross-dock and dropshipping routes — configuration",
    "Odoo 19 Inventory: stock valuation methods — FIFO, AVCO, standard",

    # ── Accounting ───────────────────────────────────────────────────────────
    "Odoo 19 Accounting: account.move types — out_invoice, in_invoice, entry, differences",
    "Odoo 19 Accounting: reconciliation — account.move.line, partial reconciliation",
    "Odoo 19 Accounting: tax groups, tax computation, tax lines on invoices",
    "Odoo 19 Accounting: journal entries (account.move type=entry) — complete example",
    "Odoo 19 Accounting: payment terms (account.payment.term) — setup and effect",
    "Odoo 19 Accounting: bank statement import and reconciliation workflow",
    "Odoo 19 Accounting: analytic accounts (account.analytic.account) — usage on moves",
    "Odoo 19 Accounting: SKR04 chart of accounts — account_type mapping in Odoo 19",
    "Odoo 19 Accounting: DATEV export — configuration and field mapping",
    "Odoo 19 Accounting: German VAT (Umsatzsteuer) — tax setup for 19% and 7%",
    "Odoo 19 Accounting: year-end closing entries — automated and manual",
    "Odoo 19 Accounting: multi-currency — currency revaluation, exchange diff entries",
    "Odoo 19 Accounting: aged receivables/payables — programmatic report generation",

    # ── CRM ──────────────────────────────────────────────────────────────────
    "Odoo 19 CRM: crm.lead lifecycle — new → qualified → proposal → won/lost",
    "Odoo 19 CRM: pipeline stages — custom stages, team-specific stages",
    "Odoo 19 CRM: lead scoring and automation rules on crm.lead",
    "Odoo 19 CRM: email alias — automatic lead creation from incoming mail",
    "Odoo 19 CRM: activities (mail.activity) — schedule, done, overdue",
    "Odoo 19 CRM: converting a lead to opportunity and creating a quotation",

    # ── HR & Payroll ─────────────────────────────────────────────────────────
    "Odoo 19 HR: hr.employee — key fields, contracts, archiving",
    "Odoo 19 HR: hr.contract — wage structures, contract types, dates",
    "Odoo 19 HR: hr.leave (time off) — allocation, request, approval workflow",
    "Odoo 19 HR: hr.attendance — check-in/out, overtime computation",
    "Odoo 19 Payroll: hr.payslip — compute sheet, salary rules, line types",
    "Odoo 19 Payroll: salary rule categories and structures — complete setup",
    "Odoo 19 Payroll: German payroll (DATEV Lohn) — integration patterns",
    "Odoo 19 HR: employee onboarding workflow — activities and checklists",

    # ── Manufacturing ─────────────────────────────────────────────────────────
    "Odoo 19 MRP: mrp.production lifecycle — confirm → produce → done",
    "Odoo 19 MRP: Bill of Materials (mrp.bom) — components, variants, by-products",
    "Odoo 19 MRP: work orders (mrp.workorder) — workcenter routing",
    "Odoo 19 MRP: replenishment from MO — make-to-order vs make-to-stock",
    "Odoo 19 MRP: unbuild orders — reversing a production",

    # ── Project & Helpdesk ───────────────────────────────────────────────────
    "Odoo 19 Project: project.task — stages, kanban, timesheet integration",
    "Odoo 19 Project: timesheets (account.analytic.line) — linking to tasks and invoicing",
    "Odoo 19 Project: project billing — time and material vs fixed price",
    "Odoo 19 Helpdesk: helpdesk.ticket — team routing, SLA, escalation",
    "Odoo 19 Helpdesk: SLA policy — setup, deadline computation",

    # ── Website & eCommerce ──────────────────────────────────────────────────
    "Odoo 19 eCommerce: product.template website fields — published, SEO, variants",
    "Odoo 19 eCommerce: website.sale order flow — cart → checkout → payment",
    "Odoo 19 eCommerce: payment provider integration — Stripe, PayPal setup",
    "Odoo 19 Website: website.page controller — custom page with QWeb template",
    "Odoo 19 eCommerce: pricelists and customer-specific pricing on website",

    # ── PostgreSQL & SQL ─────────────────────────────────────────────────────
    "Odoo 19 SQL: essential diagnostic queries — ir_model_data, ir_ui_view, res_groups",
    "Odoo 19 SQL: account_move + account_move_line — reconciliation diagnostics",
    "Odoo 19 SQL: stock_quant — inventory level queries with location filter",
    "Odoo 19 SQL: sale_order + sale_order_line — revenue aggregation queries",
    "Odoo 19 SQL: find and fix duplicate res_partner records — detection + merge",
    "Odoo 19 SQL: slow query diagnosis — EXPLAIN ANALYZE, index usage",
    "Odoo 19 SQL: missing indexes — identifying and creating for common Odoo queries",
    "Odoo 19 SQL: ir_config_parameter — read/write system parameters via SQL",
    "Odoo 19 SQL: check module state in ir_module_module — installed, to upgrade",
    "Odoo 19 SQL: CTE and window functions for complex Odoo reporting",
    "Odoo 19 SQL: JSON field queries — jsonb operators for Odoo 19 JSON fields",
    "Odoo 19 SQL: hr_attendance join with hr_employee for overtime report",
    "Odoo 19 SQL: mrp_production + stock_move for production cost analysis",

    # ── DevOps & Deployment ──────────────────────────────────────────────────
    "Odoo 19 DevOps: Docker Compose setup — odoo + postgres + nginx services",
    "Odoo 19 DevOps: odoo.conf — all important parameters explained (workers, memory, proxy_mode)",
    "Odoo 19 DevOps: Nginx reverse proxy for Odoo — config with SSL, longpolling",
    "Odoo 19 DevOps: PostgreSQL backup and restore — pg_dump, pg_restore for Odoo DB",
    "Odoo 19 DevOps: module installation via CLI — odoo-bin -u / -i, with database",
    "Odoo 19 DevOps: Odoo shell — env, sudo, commit patterns for data fixes",
    "Odoo 19 DevOps: log analysis — common Odoo error patterns and solutions",
    "Odoo 19 DevOps: performance tuning — workers, max_cron_threads, memory limits",
    "Odoo 19 DevOps: multi-database setup — db_filter, separate configs per client",
    "Odoo 19 DevOps: zero-downtime deployment — staging → production promotion",
    "Odoo 19 DevOps: SSL certificate setup with Let's Encrypt for Odoo",
    "Odoo 19 DevOps: Odoo SaaS / Odoo.sh — differences from self-hosted",
    "Odoo 19 DevOps: database migration from 16/17/18 to 19 — OpenUpgrade process",
    "Odoo 19 DevOps: scheduled actions (ir.cron) — setup, debugging stuck crons",
    "Odoo 19 DevOps: email configuration — SMTP outgoing, incoming mail server",

    # ── API Integrations ─────────────────────────────────────────────────────
    # Amazon
    "Odoo 19 Amazon Integration: SP-API authentication — LWA OAuth2 flow, credentials setup",
    "Odoo 19 Amazon Integration: sync orders from Amazon to Odoo sale.order — full Python script",
    "Odoo 19 Amazon Integration: update inventory/stock to Amazon FBA via SP-API",
    "Odoo 19 Amazon Integration: product catalog sync — ASIN mapping to product.template",
    "Odoo 19 Amazon Integration: handling Amazon order status — pending, shipped, cancelled",
    "Odoo 19 Amazon Integration: FBA vs FBM fulfillment — routing to correct Odoo warehouse",
    "Odoo 19 Amazon Integration: Amazon VAT invoice generation requirements",

    # Shopify
    "Odoo 19 Shopify Integration: REST Admin API authentication — API key + secret, webhooks",
    "Odoo 19 Shopify Integration: sync Shopify orders to Odoo sale.order — complete script",
    "Odoo 19 Shopify Integration: product and variant sync — Shopify SKU to product.template",
    "Odoo 19 Shopify Integration: inventory sync — update Shopify stock from Odoo",
    "Odoo 19 Shopify Integration: webhook handling — order/create, order/paid, order/fulfilled",
    "Odoo 19 Shopify Integration: customer sync — Shopify customer to res.partner",
    "Odoo 19 Shopify Integration: Shopify POS orders to Odoo — mapping and reconciliation",

    # SendCloud
    "Odoo 19 SendCloud Integration: API authentication and shipment creation",
    "Odoo 19 SendCloud Integration: generate shipping label from stock.picking",
    "Odoo 19 SendCloud Integration: tracking webhook — update delivery status in Odoo",
    "Odoo 19 SendCloud Integration: return shipment workflow — generate return label",
    "Odoo 19 SendCloud Integration: carrier selection rules based on weight/destination",

    # Other Marketplaces
    "Odoo 19 eBay Integration: Trading API — listing products, order sync",
    "Odoo 19 WooCommerce Integration: REST API — order and product sync",
    "Odoo 19 Marketplace: idempotent order import pattern — external_id dedup",
    "Odoo 19 Marketplace: unified customer dedup — matching res.partner by email/VAT",
    "Odoo 19 Marketplace: currency and tax handling for international marketplace orders",
    "Odoo 19 Marketplace: webhook receiver endpoint in Odoo — auth, signature verify",
    "Odoo 19 REST API: building a generic Odoo ↔ external system sync with ir.model.data",

    # ── Data Import & Migration ───────────────────────────────────────────────
    "Odoo 19 Import: res.partner from CSV — dedup by email/VAT, full script",
    "Odoo 19 Import: product.template + supplierinfo from Excel — full script",
    "Odoo 19 Import: sale.order with order lines from Excel — full script",
    "Odoo 19 Import: account.account (chart of accounts) from Excel — full script",
    "Odoo 19 Import: hr.employee from Excel with department/job resolution — full script",
    "Odoo 19 Import: idempotent pattern — ir.model.data external IDs, re-run safe",
    "Odoo 19 Import: pre-import validation — field existence check, domain parsing",
    "Odoo 19 Import: batch commit pattern — commit every 100 records, rollback on error",
    "Odoo 19 Migration: Odoo 17→19 field renames — company_ids, group_ids patterns",
    "Odoo 19 Migration: XML ID conflicts — finding and resolving duplicates",

    # ── Mixins & Messaging ───────────────────────────────────────────────────
    "Odoo 19 Mixin: mail.thread — adding chatter, tracking field changes, message_post",
    "Odoo 19 Mixin: mail.activity.mixin — scheduling activities, marking done, overdue logic",
    "Odoo 19 Mixin: mail.alias.mixin — incoming email → record creation via alias",
    "Odoo 19 Mixin: message_post() — posting messages, attachments, subtypes, partner_ids",
    "Odoo 19 Mixin: tracking= on fields — what gets tracked, how to read tracking values",
    "Odoo 19 Mixin: mail.thread.blacklist — unsubscribe/blacklist for mass mailing",

    # ── TransientModel / Wizards ─────────────────────────────────────────────
    "Odoo 19 Wizard: TransientModel — complete wizard with form view, action, return",
    "Odoo 19 Wizard: multi-record wizard — launching from list action, active_ids pattern",
    "Odoo 19 Wizard: wizard with file download — returning a binary attachment from action",
    "Odoo 19 Wizard: _transient_max_hours and cleanup — TransientModel lifecycle",

    # ── Module Structure & Hooks ─────────────────────────────────────────────
    "Odoo 19 Module: __manifest__.py — all keys explained (depends, data, demo, assets, installable)",
    "Odoo 19 Module: pre_init_hook, post_init_hook, uninstall_hook — when and how to use",
    "Odoo 19 Module: assets bundles — adding JS/CSS to web.assets_backend or website assets",
    "Odoo 19 Module: ir.model.data external IDs — naming conventions and cross-module refs",
    "Odoo 19 Module: models.AbstractModel — shared behavior without a database table",

    # ── Testing ──────────────────────────────────────────────────────────────
    "Odoo 19 Testing: TransactionCase — setUp, env, rollback semantics, full example",
    "Odoo 19 Testing: HttpCase — authenticate, url_open, browser_js, tour testing",
    "Odoo 19 Testing: @tagged decorator — selecting and skipping test sets",
    "Odoo 19 Testing: mocking external calls in Odoo tests — patch, MagicMock patterns",
    "Odoo 19 Testing: running tests via odoo-bin — --test-enable, --test-tags, --stop-after-init",
    "Odoo 19 Testing: creating test fixtures — partner, product, sale.order in setUp",

    # ── Automated Actions & Server Actions ───────────────────────────────────
    "Odoo 19 Automation: base.automation — trigger on create/write/time, domain filter, action",
    "Odoo 19 Automation: ir.actions.server — code action, multi-record, Python code field",
    "Odoo 19 Automation: scheduled cron (ir.cron) — interval, numbercall, code, debugging",
    "Odoo 19 Automation: send email from server action — mail.template + action_send_mail",

    # ── Translations / i18n ──────────────────────────────────────────────────
    "Odoo 19 i18n: _() and _lt() — marking strings for translation in Python and XML",
    "Odoo 19 i18n: generating and updating .pot/.po files — odoo-bin --i18n-export",
    "Odoo 19 i18n: loading translations in __manifest__ — 'i18n/' convention",
    "Odoo 19 i18n: translatable fields — translate=True, ir.translation model",
    "Odoo 19 i18n: multi-language PDF reports — lang on partner, report rendering locale",
]


# ── TOOL-USE SCENARIOS ────────────────────────────────────────────────────────
# Each entry: (user_question, hint for the assistant answer with tool tags)

TOOL_SCENARIOS = [

    # ── Sales ────────────────────────────────────────────────────────────────
    ("Show me all confirmed sale orders from this month.",
     "ODOO_SEARCH sale.order domain state=sale + date_order this month, fields name/partner_id/amount_total/date_order"),
    ("What is the total revenue from confirmed orders this year?",
     "ODOO_SEARCH sale.order state=sale + date_order this year, sum amount_total from results"),
    ("Show the order lines of sale order id 42.",
     "ODOO_READ sale.order id=42 fields order_line, then ODOO_SEARCH sale.order.line domain order_id=42"),
    ("Which customers have unpaid invoices older than 60 days?",
     "ODOO_SEARCH account.move move_type=out_invoice + payment_state=not_paid + invoice_date_due < 60 days ago, fields partner_id/amount_residual/invoice_date_due"),
    ("Update the internal note on sale order id 15 to 'Approved by manager'.",
     "ODOO_WRITE sale.order id=15 values note='Approved by manager'. Execute immediately."),
    ("Confirm sale order id 20.",
     "ODOO_CALL sale.order method=action_confirm ids=[20]. Execute immediately."),

    # ── Purchase ─────────────────────────────────────────────────────────────
    ("Show me all draft purchase orders.",
     "ODOO_SEARCH purchase.order domain state=draft, fields name/partner_id/amount_total/date_order"),
    ("What are the open vendor bills right now?",
     "ODOO_SEARCH account.move move_type=in_invoice + payment_state=not_paid, fields name/partner_id/amount_residual/invoice_date_due"),
    ("Confirm purchase order id 8.",
     "ODOO_CALL purchase.order method=button_confirm ids=[8]. Execute immediately."),

    # ── Inventory ────────────────────────────────────────────────────────────
    ("What is the current stock level of product id 55?",
     "ODOO_SEARCH stock.quant domain product_id=55, fields location_id/quantity/reserved_quantity"),
    ("Show me all pending delivery orders.",
     "ODOO_SEARCH stock.picking domain state in [confirmed,assigned] + picking_type_code=outgoing, fields name/partner_id/scheduled_date/state"),
    ("Validate stock picking id 12.",
     "ODOO_CALL stock.picking method=button_validate ids=[12]. Warn if backorder needed."),

    # ── Accounting ───────────────────────────────────────────────────────────
    ("Show me all posted invoices from last month.",
     "ODOO_SEARCH account.move move_type=out_invoice + state=posted + invoice_date last month, fields name/partner_id/amount_total/payment_state"),
    ("Post (confirm) invoice id 99.",
     "ODOO_CALL account.move method=action_post ids=[99]. Execute immediately."),
    ("What is the balance of account id 14?",
     "ODOO_SEARCH account.move.line domain account_id=14 + parent_state=posted, sum debit-credit from results"),
    ("Show me unreconciled journal items for account 1200.",
     "ODOO_SQL: SELECT aml.id, aml.name, aml.debit, aml.credit, aml.date FROM account_move_line aml JOIN account_account aa ON aa.id=aml.account_id WHERE aa.code='1200' AND aml.reconciled=false AND aml.parent_state='posted'"),

    # ── CRM ──────────────────────────────────────────────────────────────────
    ("Show me all open CRM opportunities assigned to me.",
     "ODOO_SEARCH crm.lead domain type=opportunity + stage_id.is_won=false + user_id=uid, fields name/partner_id/expected_revenue/date_deadline"),
    ("Move lead id 33 to the 'Proposal' stage.",
     "First ODOO_SEARCH crm.stage domain name ilike Proposal to get id, then ODOO_WRITE crm.lead id=33 values stage_id=<id>"),
    ("How many leads were created this month?",
     "ODOO_SEARCH crm.lead domain create_date this month, count results"),

    # ── HR ────────────────────────────────────────────────────────────────────
    ("List all active employees and their departments.",
     "ODOO_SEARCH hr.employee domain active=True, fields name/department_id/job_id/work_email"),
    ("How many days of leave does employee id 7 have remaining?",
     "ODOO_SEARCH hr.leave.allocation domain employee_id=7 + state=validate, fields holiday_status_id/number_of_days_display/number_of_days"),
    ("Show attendance records for employee id 7 this week.",
     "ODOO_SEARCH hr.attendance domain employee_id=7 + check_in this week, fields check_in/check_out/worked_hours"),

    # ── Manufacturing ─────────────────────────────────────────────────────────
    ("Show all manufacturing orders in progress.",
     "ODOO_SEARCH mrp.production domain state in [confirmed,progress], fields name/product_id/product_qty/date_planned_start"),
    ("What components are needed for production order id 5?",
     "ODOO_SEARCH mrp.move domain raw_material_production_id=5, fields product_id/product_uom_qty/quantity_done/state"),

    # ── PostgreSQL / SQL ─────────────────────────────────────────────────────
    ("Check how many sale orders are in draft state directly in the database.",
     "ODOO_SQL: SELECT COUNT(*) FROM sale_order WHERE state='draft'"),
    ("Check if external ID psrag.partner_001 exists in ir_model_data.",
     "ODOO_SQL: SELECT id, module, name, model, res_id FROM ir_model_data WHERE module='psrag' AND name='partner_001'"),
    ("Find the top 10 customers by total invoiced amount.",
     "ODOO_SQL: SELECT rp.name, SUM(am.amount_total) AS total FROM account_move am JOIN res_partner rp ON rp.id=am.partner_id WHERE am.move_type='out_invoice' AND am.state='posted' GROUP BY rp.name ORDER BY total DESC LIMIT 10"),
    ("Check for duplicate partner names in the database.",
     "ODOO_SQL: SELECT name, COUNT(*) AS cnt FROM res_partner WHERE active=true GROUP BY name HAVING COUNT(*)>1 ORDER BY cnt DESC LIMIT 20"),
    ("Show current stock levels per location for product id 55.",
     "ODOO_SQL: SELECT sl.complete_name, sq.quantity FROM stock_quant sq JOIN stock_location sl ON sl.id=sq.location_id WHERE sq.product_id=55 AND sl.usage='internal'"),
    ("Which Odoo modules are installed?",
     "ODOO_SQL: SELECT name, state, latest_version FROM ir_module_module WHERE state='installed' ORDER BY name"),

    # ── Amazon Integration ───────────────────────────────────────────────────
    ("Show me all sale orders that came from Amazon (source=amazon).",
     "ODOO_SEARCH sale.order domain source_id.name ilike amazon, fields name/partner_id/amount_total/state/date_order"),
    ("Find Amazon orders that have not been shipped yet.",
     "ODOO_SEARCH sale.order domain source_id.name ilike amazon + delivery_status != done, fields name/partner_id/state"),

    # ── Shopify Integration ──────────────────────────────────────────────────
    ("Show me Shopify orders imported today.",
     "ODOO_SEARCH sale.order domain source_id.name ilike shopify + create_date today, fields name/partner_id/amount_total/state"),

    # ── Fields lookup ────────────────────────────────────────────────────────
    ("What fields are available on the sale.order model?",
     "ODOO_FIELDS model=sale.order"),
    ("What fields does res.partner have?",
     "ODOO_FIELDS model=res.partner"),
    ("Show available fields on account.move.",
     "ODOO_FIELDS model=account.move"),

    # ── Security inspection ──────────────────────────────────────────────────
    ("Why can't user id 5 see records in model sale.order?",
     "ODOO_SEARCH ir.model.access domain model_id.model=sale.order → check groups. ODOO_SEARCH ir.rule domain model_id.model=sale.order → inspect domain. Explain which rule blocks user."),
    ("What access rights does group base.group_user have on account.move?",
     "ODOO_SEARCH ir.model.access domain model_id.model=account.move + group_id.full_name ilike base.group_user, fields perm_read/perm_write/perm_create/perm_unlink"),
    ("Show all record rules active for model stock.picking.",
     "ODOO_SEARCH ir.rule domain model_id.model=stock.picking, fields name/domain_force/groups/global"),

    # ── View / XML inspection ────────────────────────────────────────────────
    ("Show me the form view XML for sale.order.",
     "ODOO_SEARCH ir.ui.view domain model=sale.order + type=form + active=True, get arch of the base view (no inherit_id). Return formatted XML."),
    ("Which views inherit the base sale.order form view?",
     "ODOO_SEARCH ir.ui.view domain model=sale.order + type=form + inherit_id != False, fields name/module/inherit_id/priority"),
    ("Find the external ID for view id 450.",
     "ODOO_SQL: SELECT module || '.' || name AS xml_id FROM ir_model_data WHERE model='ir.ui.view' AND res_id=450"),

    # ── Module inspection ────────────────────────────────────────────────────
    ("Is module sale_management installed?",
     "ODOO_SQL: SELECT name, state, latest_version FROM ir_module_module WHERE name='sale_management'"),
    ("Which modules depend on account?",
     "ODOO_SQL: SELECT im.name, im.state FROM ir_module_module im JOIN ir_module_module_dependency d ON d.module_id=im.id JOIN ir_module_module dep ON dep.id=d.depend_id WHERE dep.name='account' ORDER BY im.name"),

    # ── Multi-step debugging ─────────────────────────────────────────────────
    ("A user gets Access Denied on stock.picking. Debug why.",
     "Step 1: ODOO_SEARCH res.users id=<user_id> fields groups_id. Step 2: ODOO_SEARCH ir.model.access model=stock.picking. Step 3: ODOO_SEARCH ir.rule model=stock.picking. Compare user groups against required groups. Report exact blocking rule."),
    ("Find all sale orders where the delivered qty is less than ordered qty.",
     "ODOO_SQL: SELECT so.name, sol.product_id, sol.product_uom_qty, sol.qty_delivered FROM sale_order_line sol JOIN sale_order so ON so.id=sol.order_id WHERE so.state='sale' AND sol.qty_delivered < sol.product_uom_qty ORDER BY so.name"),

    # ── Knowledge — no tool needed ───────────────────────────────────────────
    ("How do I configure payment terms in Odoo 19?",
     "Answer from knowledge. No tool call. Explain steps in Accounting > Configuration."),
    ("Explain how Odoo's ir.rule works for multi-company access.",
     "Answer from knowledge. No tool call. Explain domain-based record rules."),
    ("How do I set up SendCloud in Odoo?",
     "Answer from knowledge. No tool call. Explain SendCloud module configuration."),
    ("What is the difference between FBA and FBM in Amazon integration?",
     "Answer from knowledge. No tool call. Explain fulfillment routing to warehouses."),

    # ── Multi-step autonomous ─────────────────────────────────────────────────
    ("Get the most recent confirmed sale order with all its lines.",
     "ODOO_SEARCH sale.order state=sale limit=1 order date_order desc → get id → ODOO_READ with order_line → ODOO_SEARCH sale.order.line order_id=<id>. Act immediately."),
    ("Create a new partner ACME GmbH, email info@acme.de, mark as company.",
     "ODOO_CREATE res.partner name/email/is_company=True. Execute immediately, report new id."),
    ("How many open invoices do we have and what is the total overdue amount?",
     "ODOO_SEARCH account.move out_invoice + not_paid, count and sum amount_residual. Act immediately."),
]