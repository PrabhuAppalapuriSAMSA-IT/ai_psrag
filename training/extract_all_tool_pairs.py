"""
Comprehensive Odoo 19.0 Tool-Use Training Pairs Generator
==========================================================
Generates synthetic training pairs for ALL tool tags supported by OdooAgent:
  ODOO_SEARCH, ODOO_READ, ODOO_WRITE, ODOO_CREATE, ODOO_DELETE,
  ODOO_CALL, ODOO_FIELDS, ODOO_SQL, ODOO_EXPORT,
  FILE_GREP, FILE_FIND, FILE_READ

No database connection required — all pairs are static synthetic examples
based on real Odoo 19.0 models, fields, and workflows.

Output (auto-discovered by merge_data.py via tool_use_*.jsonl pattern):
    ai_psrag/training/data/tool_use_odoo19.jsonl

Usage:
    python3 ai_psrag/training/extract_all_tool_pairs.py
"""

import json
from pathlib import Path

OUTPUT = Path(__file__).parent / "data" / "tool_use_odoo19.jsonl"


def pair(user: str, assistant: str) -> dict:
    return {
        "text": (
            f"<|im_start|>user\n{user.strip()}<|im_end|>\n"
            f"<|im_start|>assistant\n{assistant.strip()}<|im_end|>"
        )
    }


# ===========================================================================
# ODOO_SEARCH  — search_read via JSON-RPC
# ===========================================================================
SEARCH_PAIRS = [
    pair(
        "Show me all confirmed sale orders.",
        '<ODOO_SEARCH model="sale.order" domain="[[\'state\',\'=\',\'sale\']]" '
        'fields="[\'name\',\'partner_id\',\'amount_total\',\'date_order\']" limit="80"/>\n\n'
        "Here are all confirmed sale orders with reference, customer, total, and order date.",
    ),
    pair(
        "List all draft purchase orders.",
        '<ODOO_SEARCH model="purchase.order" domain="[[\'state\',\'=\',\'draft\']]" '
        'fields="[\'name\',\'partner_id\',\'amount_total\',\'date_order\']" limit="80"/>\n\n'
        "These are all purchase orders currently in draft/RFQ status.",
    ),
    pair(
        "Which invoices are overdue?",
        '<ODOO_SEARCH model="account.move" '
        'domain="[[\'move_type\',\'=\',\'out_invoice\'],[\'payment_state\',\'!=\',\'paid\'],[\'invoice_date_due\',\'<\',\'2026-05-15\']]" '
        'fields="[\'name\',\'partner_id\',\'amount_residual\',\'invoice_date_due\']" limit="80"/>\n\n'
        "These invoices are past their due date and still have an outstanding balance.",
    ),
    pair(
        "Find all active products in the All category.",
        '<ODOO_SEARCH model="product.template" '
        'domain="[[\'active\',\'=\',True],[\'sale_ok\',\'=\',True]]" '
        'fields="[\'name\',\'default_code\',\'list_price\',\'categ_id\',\'type\']" limit="100"/>\n\n'
        "Here are all active saleable products with their internal reference and price.",
    ),
    pair(
        "Show me all company-type partners in Germany.",
        '<ODOO_SEARCH model="res.partner" '
        'domain="[[\'is_company\',\'=\',True],[\'country_id.code\',\'=\',\'DE\'],[\'active\',\'=\',True]]" '
        'fields="[\'name\',\'city\',\'vat\',\'email\',\'phone\']" limit="80"/>\n\n'
        "These are all German company partners in the system.",
    ),
    pair(
        "List stock pickings that are ready to validate.",
        '<ODOO_SEARCH model="stock.picking" '
        'domain="[[\'state\',\'=\',\'assigned\']]" '
        'fields="[\'name\',\'partner_id\',\'picking_type_id\',\'scheduled_date\',\'state\']" limit="80"/>\n\n'
        "These transfers are in 'ready' state — all stock has been reserved and they can be validated.",
    ),
    pair(
        "Which employees are in the Sales department?",
        '<ODOO_SEARCH model="hr.employee" '
        'domain="[[\'department_id.name\',\'=\',\'Sales\'],[\'active\',\'=\',True]]" '
        'fields="[\'name\',\'job_id\',\'work_email\',\'coach_id\']" limit="100"/>\n\n'
        "Here are all active employees in the Sales department.",
    ),
    pair(
        "Show me all helpdesk tickets that are still open.",
        '<ODOO_SEARCH model="helpdesk.ticket" '
        'domain="[[\'stage_id.is_close\',\'=\',False]]" '
        'fields="[\'name\',\'partner_id\',\'team_id\',\'user_id\',\'priority\',\'create_date\']" limit="80"/>\n\n'
        "These helpdesk tickets have not yet been closed.",
    ),
    pair(
        "Find all manufacturing orders in progress.",
        '<ODOO_SEARCH model="mrp.production" '
        'domain="[[\'state\',\'=\',\'progress\']]" '
        'fields="[\'name\',\'product_id\',\'product_qty\',\'date_start\',\'workcenter_id\']" limit="50"/>\n\n'
        "These manufacturing orders are currently in progress on the shop floor.",
    ),
    pair(
        "List all CRM leads assigned to me (user id 7).",
        '<ODOO_SEARCH model="crm.lead" '
        'domain="[[\'user_id\',\'=\',7],[\'active\',\'=\',True]]" '
        'fields="[\'name\',\'partner_id\',\'expected_revenue\',\'stage_id\',\'date_deadline\']" limit="80"/>\n\n'
        "These are all active CRM leads/opportunities assigned to user 7.",
    ),
    pair(
        "Which stock lots are about to expire within 30 days?",
        '<ODOO_SEARCH model="stock.lot" '
        'domain="[[\'expiration_date\',\'>=\',\'2026-05-15\'],[\'expiration_date\',\'<=\',\'2026-06-14\']]" '
        'fields="[\'name\',\'product_id\',\'expiration_date\',\'product_qty\']" limit="80"/>\n\n'
        "These lot/serial numbers have an expiration date within the next 30 days.",
    ),
    pair(
        "Show all journal entries posted in May 2026.",
        '<ODOO_SEARCH model="account.move" '
        'domain="[[\'state\',\'=\',\'posted\'],[\'date\',\'>=\',\'2026-05-01\'],[\'date\',\'<=\',\'2026-05-31\']]" '
        'fields="[\'name\',\'date\',\'journal_id\',\'amount_total\',\'move_type\']" limit="200"/>\n\n'
        "These are all posted journal entries for May 2026 across all journals.",
    ),
    pair(
        "Find all project tasks that are overdue.",
        '<ODOO_SEARCH model="project.task" '
        'domain="[[\'date_deadline\',\'<\',\'2026-05-15\'],[\'stage_id.is_closed\',\'=\',False]]" '
        'fields="[\'name\',\'project_id\',\'user_ids\',\'date_deadline\',\'priority\']" limit="80"/>\n\n'
        "These tasks have a deadline in the past and are not yet in a closed stage.",
    ),
    pair(
        "List all installed modules.",
        '<ODOO_SEARCH model="ir.module.module" '
        'domain="[[\'state\',\'=\',\'installed\']]" '
        'fields="[\'name\',\'shortdesc\',\'author\',\'latest_version\']" limit="300"/>\n\n'
        "Here are all installed modules with their technical name, description, and version.",
    ),
    pair(
        "Show me all active internal users.",
        '<ODOO_SEARCH model="res.users" '
        'domain="[[\'active\',\'=\',True],[\'share\',\'=\',False]]" '
        'fields="[\'name\',\'login\',\'company_id\']" limit="100"/>\n\n'
        "These are the active internal (non-portal, non-public) users.",
    ),
    pair(
        "Find all accounts of type payable.",
        '<ODOO_SEARCH model="account.account" '
        'domain="[[\'account_type\',\'=\',\'liability_payable\'],[\'deprecated\',\'=\',False]]" '
        'fields="[\'code\',\'name\',\'company_ids\',\'reconcile\']" limit="50"/>\n\n'
        "These are the configured payable accounts (Kreditoren) in the chart of accounts.",
    ),
]


# ===========================================================================
# ODOO_READ  — read a specific record by id
# ===========================================================================
READ_PAIRS = [
    pair(
        "Show me the full details of sale order id 23.",
        '<ODOO_READ model="sale.order" id="23" '
        'fields="[\'name\',\'state\',\'partner_id\',\'partner_invoice_id\',\'partner_shipping_id\','
        '\'amount_untaxed\',\'amount_tax\',\'amount_total\',\'date_order\',\'commitment_date\',\'note\']"/>\n\n'
        "Here are the complete header details for sale order id 23.",
    ),
    pair(
        "Read the details of account.move (invoice) id 87.",
        '<ODOO_READ model="account.move" id="87" '
        'fields="[\'name\',\'move_type\',\'state\',\'partner_id\',\'invoice_date\',\'invoice_date_due\','
        '\'amount_untaxed\',\'amount_tax\',\'amount_total\',\'amount_residual\',\'payment_state\']"/>\n\n'
        "Full invoice details for document id 87.",
    ),
    pair(
        "Get the res.partner record for partner id 15.",
        '<ODOO_READ model="res.partner" id="15" '
        'fields="[\'name\',\'email\',\'phone\',\'mobile\',\'street\',\'city\',\'zip\',\'country_id\','
        '\'vat\',\'customer_rank\',\'supplier_rank\',\'comment\']"/>\n\n'
        "Full contact details for partner id 15.",
    ),
    pair(
        "Show me the stock picking id 44.",
        '<ODOO_READ model="stock.picking" id="44" '
        'fields="[\'name\',\'partner_id\',\'picking_type_id\',\'state\',\'scheduled_date\','
        '\'date_done\',\'origin\',\'location_id\',\'location_dest_id\']"/>\n\n'
        "Full transfer details for stock.picking id 44.",
    ),
    pair(
        "Read product.template id 12.",
        '<ODOO_READ model="product.template" id="12" '
        'fields="[\'name\',\'default_code\',\'type\',\'categ_id\',\'list_price\',\'standard_price\','
        '\'uom_id\',\'description_sale\',\'active\',\'sale_ok\',\'purchase_ok\']"/>\n\n'
        "Full product information for product template id 12.",
    ),
    pair(
        "Get purchase order id 9 with all details.",
        '<ODOO_READ model="purchase.order" id="9" '
        'fields="[\'name\',\'state\',\'partner_id\',\'date_order\',\'date_planned\','
        '\'amount_untaxed\',\'amount_tax\',\'amount_total\',\'currency_id\',\'notes\']"/>\n\n'
        "Full details for purchase order id 9.",
    ),
    pair(
        "Show me project id 3.",
        '<ODOO_READ model="project.project" id="3" '
        'fields="[\'name\',\'partner_id\',\'user_id\',\'date_start\',\'date\','
        '\'description\',\'privacy_visibility\',\'allow_timesheets\']"/>\n\n'
        "Full project details for project id 3.",
    ),
    pair(
        "Read hr.employee id 5.",
        '<ODOO_READ model="hr.employee" id="5" '
        'fields="[\'name\',\'job_id\',\'department_id\',\'work_email\',\'work_phone\','
        '\'coach_id\',\'parent_id\',\'company_id\',\'address_id\']"/>\n\n'
        "Full employee record for hr.employee id 5.",
    ),
]


# ===========================================================================
# ODOO_WRITE  — update existing record
# ===========================================================================
WRITE_PAIRS = [
    pair(
        "Set the delivery date on sale order id 20 to 2026-06-01.",
        '<ODOO_WRITE model="sale.order" id="20" values="{\'commitment_date\': \'2026-06-01 00:00:00\'}"/>\n\n'
        "Done. The commitment (delivery) date on sale order id 20 has been updated to 1 June 2026.",
    ),
    pair(
        "Update the note on invoice id 33 to 'Please pay within 14 days'.",
        '<ODOO_WRITE model="account.move" id="33" values="{\'narration\': \'Please pay within 14 days\'}"/>\n\n'
        "The narration (internal note) on invoice id 33 has been updated.",
    ),
    pair(
        "Change the salesperson on sale order id 11 to user id 8.",
        '<ODOO_WRITE model="sale.order" id="11" values="{\'user_id\': 8}"/>\n\n'
        "Sale order id 11 is now assigned to user id 8.",
    ),
    pair(
        "Set partner id 42 phone to +49 89 123456.",
        '<ODOO_WRITE model="res.partner" id="42" values="{\'phone\': \'+49 89 123456\'}"/>\n\n'
        "Phone number updated for partner id 42.",
    ),
    pair(
        "Mark product template id 7 as inactive (archived).",
        '<ODOO_WRITE model="product.template" id="7" values="{\'active\': False}"/>\n\n'
        "Product template id 7 has been archived (active set to False).",
    ),
    pair(
        "Update the description of project task id 55 to 'Pending review by team lead'.",
        '<ODOO_WRITE model="project.task" id="55" values="{\'description\': \'<p>Pending review by team lead</p>\'}"/>\n\n'
        "Task id 55 description updated.",
    ),
    pair(
        "Change the priority of helpdesk ticket id 18 to urgent (3).",
        '<ODOO_WRITE model="helpdesk.ticket" id="18" values="{\'priority\': \'3\'}"/>\n\n'
        "Helpdesk ticket id 18 priority set to urgent.",
    ),
    pair(
        "Set the purchase order id 14 notes to 'Approved by management on 2026-05-10'.",
        '<ODOO_WRITE model="purchase.order" id="14" values="{\'notes\': \'Approved by management on 2026-05-10\'}"/>\n\n'
        "Notes updated on purchase order id 14.",
    ),
]


# ===========================================================================
# ODOO_CREATE  — create new record
# ===========================================================================
CREATE_PAIRS = [
    pair(
        "Create a new customer partner called Mustermann GmbH with email info@mustermann.de.",
        '<ODOO_CREATE model="res.partner" '
        'values="{\'name\': \'Mustermann GmbH\', \'email\': \'info@mustermann.de\', '
        '\'is_company\': True, \'customer_rank\': 1, \'country_id\': 82}"/>\n\n'
        "Created. Mustermann GmbH has been added as a company-type customer partner. country_id 82 = Germany.",
    ),
    pair(
        "Create a helpdesk ticket: title 'Login button not working', partner id 35, team id 1.",
        '<ODOO_CREATE model="helpdesk.ticket" '
        'values="{\'name\': \'Login button not working\', \'partner_id\': 35, \'team_id\': 1}"/>\n\n'
        "Helpdesk ticket created and assigned to team id 1.",
    ),
    pair(
        "Create a new product template: name 'Steel Bracket', type storable, list price 24.90.",
        '<ODOO_CREATE model="product.template" '
        'values="{\'name\': \'Steel Bracket\', \'type\': \'consu\', '
        '\'list_price\': 24.90, \'sale_ok\': True, \'purchase_ok\': True}"/>\n\n'
        "Product template 'Steel Bracket' created. Note: storable product type is 'consu' in Odoo 19.",
    ),
    pair(
        "Add a new project task: 'Write API documentation', project id 3, assign to user id 6.",
        '<ODOO_CREATE model="project.task" '
        'values="{\'name\': \'Write API documentation\', \'project_id\': 3, \'user_ids\': [6]}"/>\n\n'
        "Task 'Write API documentation' created in project id 3 and assigned to user id 6.",
    ),
    pair(
        "Create a new sale order for partner id 12.",
        '<ODOO_CREATE model="sale.order" '
        'values="{\'partner_id\': 12}"/>\n\n'
        "Sale order created in draft state for partner id 12. Add order lines next with ODOO_CREATE on sale.order.line.",
    ),
    pair(
        "Add an order line to sale order id 50: product id 8, quantity 5, price 120.00.",
        '<ODOO_CREATE model="sale.order.line" '
        'values="{\'order_id\': 50, \'product_id\': 8, \'product_uom_qty\': 5, \'price_unit\': 120.00}"/>\n\n'
        "Order line added to sale order id 50.",
    ),
    pair(
        "Create a vendor bill draft: partner id 20, invoice date 2026-05-15.",
        '<ODOO_CREATE model="account.move" '
        'values="{\'move_type\': \'in_invoice\', \'partner_id\': 20, \'invoice_date\': \'2026-05-15\'}"/>\n\n'
        "Vendor bill (in_invoice) created in draft for partner id 20.",
    ),
    pair(
        "Create a new internal note activity on sale order id 30.",
        '<ODOO_CREATE model="mail.activity" '
        'values="{\'res_model\': \'sale.order\', \'res_id\': 30, '
        '\'activity_type_id\': 4, \'summary\': \'Follow-up call\', \'date_deadline\': \'2026-05-20\'}"/>\n\n'
        "Activity 'Follow-up call' scheduled on sale order id 30 for 2026-05-20. activity_type_id 4 = Phone Call.",
    ),
]


# ===========================================================================
# ODOO_DELETE  — unlink records
# ===========================================================================
DELETE_PAIRS = [
    pair(
        "Delete draft sale order id 99.",
        '<ODOO_DELETE model="sale.order" ids="[99]"/>\n\n'
        "Sale order id 99 has been deleted. Note: only draft (quotation) orders can be deleted; confirmed orders must be cancelled first.",
    ),
    pair(
        "Remove test partner ids 200 and 201.",
        '<ODOO_DELETE model="res.partner" ids="[200, 201]"/>\n\n'
        "Partners 200 and 201 have been deleted.",
    ),
    pair(
        "Delete project task id 77 that was created by mistake.",
        '<ODOO_DELETE model="project.task" ids="[77]"/>\n\n'
        "Project task id 77 has been deleted.",
    ),
    pair(
        "Remove mail activity id 45.",
        '<ODOO_DELETE model="mail.activity" ids="[45]"/>\n\n'
        "Activity id 45 has been removed.",
    ),
]


# ===========================================================================
# ODOO_CALL  — execute any public Odoo method
# ===========================================================================
CALL_PAIRS = [
    pair(
        "Confirm sale order id 15.",
        '<ODOO_CALL model="sale.order" method="action_confirm" ids="[15]"/>\n\n'
        "Sale order id 15 has been confirmed. State changed from draft/sent to sale.",
    ),
    pair(
        "Confirm sale orders 20, 21 and 22 at once.",
        '<ODOO_CALL model="sale.order" method="action_confirm" ids="[20, 21, 22]"/>\n\n'
        "Sale orders 20, 21, and 22 have all been confirmed in one call.",
    ),
    pair(
        "Post (validate) invoice id 42.",
        '<ODOO_CALL model="account.move" method="action_post" ids="[42]"/>\n\n'
        "Invoice id 42 has been posted. State changed from draft to posted.",
    ),
    pair(
        "Reset invoice id 42 back to draft.",
        '<ODOO_CALL model="account.move" method="button_draft" ids="[42]"/>\n\n'
        "Invoice id 42 is now back in draft state.",
    ),
    pair(
        "Validate the stock transfer (picking) id 30.",
        '<ODOO_CALL model="stock.picking" method="button_validate" ids="[30]"/>\n\n'
        "Stock picking id 30 has been validated. Stock moves have been posted.",
    ),
    pair(
        "Confirm purchase order id 8.",
        '<ODOO_CALL model="purchase.order" method="button_confirm" ids="[8]"/>\n\n'
        "Purchase order id 8 has been confirmed. State changed from draft to purchase.",
    ),
    pair(
        "Cancel purchase order id 10.",
        '<ODOO_CALL model="purchase.order" method="button_cancel" ids="[10]"/>\n\n'
        "Purchase order id 10 has been cancelled.",
    ),
    pair(
        "Search for a partner named 'Maier' using name_search.",
        '<ODOO_CALL model="res.partner" method="name_search" args="[\'Maier\']" kwargs="{\'limit\': 10}"/>\n\n'
        "name_search returns matching partner records as [(id, display_name), ...] — useful for autocomplete.",
    ),
    pair(
        "Search for a product named 'Bolt' using name_search.",
        '<ODOO_CALL model="product.product" method="name_search" args="[\'Bolt\']" kwargs="{\'limit\': 10}"/>\n\n'
        "Returns product variants matching 'Bolt'. Use the id from the result to set product_id on order lines.",
    ),
    pair(
        "Post the vendor bill id 55 (account.move).",
        '<ODOO_CALL model="account.move" method="action_post" ids="[55]"/>\n\n'
        "Vendor bill id 55 posted. It can now be matched against payments.",
    ),
    pair(
        "Mark manufacturing order id 12 as done (produce).",
        '<ODOO_CALL model="mrp.production" method="button_mark_done" ids="[12]"/>\n\n'
        "Manufacturing order id 12 has been marked as done. Finished product stock has been updated.",
    ),
    pair(
        "Confirm manufacturing order id 7.",
        '<ODOO_CALL model="mrp.production" method="action_confirm" ids="[7]"/>\n\n'
        "Manufacturing order id 7 is now confirmed and ready for production.",
    ),
    pair(
        "Send the quotation email for sale order id 18.",
        '<ODOO_CALL model="sale.order" method="action_quotation_send" ids="[18]"/>\n\n'
        "This opens the email composition wizard. The action returns a window action dict — the email is sent when the wizard is confirmed.",
    ),
    pair(
        "Get the default values for a new sale.order using default_get.",
        '<ODOO_CALL model="sale.order" method="default_get" args="[[\'partner_id\',\'pricelist_id\',\'currency_id\',\'date_order\']]"/>\n\n'
        "Returns the default field values Odoo would set when opening a new sale order form.",
    ),
    pair(
        "Cancel sale order id 25.",
        '<ODOO_CALL model="sale.order" method="action_cancel" ids="[25]"/>\n\n'
        "Sale order id 25 has been cancelled.",
    ),
    pair(
        "Register payment for invoice id 60.",
        '<ODOO_CALL model="account.move" method="action_register_payment" ids="[60]"/>\n\n'
        "Returns a window action for the payment registration wizard. Complete the wizard to post the payment.",
    ),
    pair(
        "Compute the stock forecasted quantity for product id 5.",
        '<ODOO_CALL model="product.product" method="action_product_forecast_report" ids="[5]"/>\n\n'
        "Returns an action to open the forecast report for product id 5.",
    ),
    pair(
        "Reserve stock for picking id 22.",
        '<ODOO_CALL model="stock.picking" method="action_assign" ids="[22]"/>\n\n'
        "Stock has been reserved (check availability) for picking id 22. State may change to 'assigned'.",
    ),
    pair(
        "Get fields_get metadata for account.move.",
        '<ODOO_CALL model="account.move" method="fields_get" kwargs="{\'attributes\': [\'string\',\'type\',\'required\']}"/>\n\n'
        "Returns full field metadata dict for account.move — same as ODOO_FIELDS but you can customise attributes.",
    ),
]


# ===========================================================================
# ODOO_FIELDS  — list field metadata
# ===========================================================================
FIELDS_PAIRS = [
    pair(
        "What fields are on sale.order?",
        '<ODOO_FIELDS model="sale.order"/>\n\n'
        "Above are all fields on sale.order. Key fields: name (sequence), state, partner_id (customer), "
        "amount_total (total incl. tax), date_order, commitment_date (delivery date), user_id (salesperson).",
    ),
    pair(
        "List fields on account.move.",
        '<ODOO_FIELDS model="account.move"/>\n\n'
        "account.move covers both invoices and journal entries. Key fields: move_type (out_invoice/in_invoice/entry), "
        "state, partner_id, invoice_date, invoice_date_due, amount_total, payment_state.",
    ),
    pair(
        "What fields does res.partner have?",
        '<ODOO_FIELDS model="res.partner"/>\n\n'
        "Key partner fields: name, is_company, parent_id, email, phone, mobile, street/city/zip/country_id, "
        "vat, customer_rank, supplier_rank.",
    ),
    pair(
        "Show me the fields on stock.picking.",
        '<ODOO_FIELDS model="stock.picking"/>\n\n'
        "Key picking fields: name, picking_type_id (operation type), state, partner_id, "
        "location_id/location_dest_id, scheduled_date, date_done, origin.",
    ),
    pair(
        "Which fields does product.template have?",
        '<ODOO_FIELDS model="product.template"/>\n\n'
        "Key product fields: name, default_code, type (consu/service), categ_id, list_price, standard_price, "
        "uom_id, sale_ok, purchase_ok, active.",
    ),
    pair(
        "List fields for account.account.",
        '<ODOO_FIELDS model="account.account"/>\n\n'
        "Key chart-of-accounts fields: code, name, account_type, company_ids (Many2many in Odoo 19 — "
        "replaces company_id from 18), deprecated, reconcile, tax_ids.",
    ),
    pair(
        "Show me the fields of hr.employee.",
        '<ODOO_FIELDS model="hr.employee"/>\n\n'
        "Key employee fields: name, job_id, job_title, department_id, parent_id (manager), "
        "work_email, work_phone, company_id, address_id, coach_id.",
    ),
    pair(
        "What fields does project.task have?",
        '<ODOO_FIELDS model="project.task"/>\n\n'
        "Key task fields: name, project_id, stage_id, user_ids (assignees, plural in Odoo 19), "
        "date_deadline, priority, tag_ids, description, depend_on_ids.",
    ),
    pair(
        "Which fields are available on mrp.production?",
        '<ODOO_FIELDS model="mrp.production"/>\n\n'
        "Key manufacturing order fields: name, product_id, product_qty, bom_id, workcenter_id, "
        "state, date_start, date_finished, qty_producing.",
    ),
    pair(
        "List crm.lead fields.",
        '<ODOO_FIELDS model="crm.lead"/>\n\n'
        "Key CRM fields: name, partner_id, user_id, team_id, stage_id, expected_revenue, "
        "probability, date_deadline, tag_ids, active.",
    ),
]


# ===========================================================================
# ODOO_SQL  — direct PostgreSQL queries (read-only)
# ===========================================================================
SQL_PAIRS = [
    pair(
        "What is the total revenue from confirmed sale orders this year?",
        '<ODOO_SQL query="SELECT SUM(amount_total) AS total_revenue, COUNT(*) AS order_count '
        "FROM sale_order WHERE state = 'sale' "
        "AND date_order >= '2026-01-01' AND date_order < '2027-01-01'\"/>\n\n"
        "Aggregates the total revenue and count of confirmed sale orders for 2026.",
    ),
    pair(
        "Show me the top 10 customers by total invoiced amount.",
        '<ODOO_SQL query="SELECT rp.name, SUM(am.amount_total) AS total '
        "FROM account_move am JOIN res_partner rp ON rp.id = am.partner_id "
        "WHERE am.move_type = 'out_invoice' AND am.state = 'posted' "
        'GROUP BY rp.name ORDER BY total DESC LIMIT 10"/>\n\n'
        "Returns the top 10 customers ranked by total posted invoice amount.",
    ),
    pair(
        "Which products have never been sold?",
        '<ODOO_SQL query="SELECT pt.name, pt.default_code FROM product_template pt '
        "LEFT JOIN product_product pp ON pp.product_tmpl_id = pt.id "
        "LEFT JOIN sale_order_line sol ON sol.product_id = pp.id "
        "WHERE sol.id IS NULL AND pt.active = true AND pt.sale_ok = true "
        'ORDER BY pt.name LIMIT 50"/>\n\n'
        "LEFT JOIN finds products with no matching sale order lines — i.e., never sold.",
    ),
    pair(
        "Show me the monthly revenue trend for the past 12 months.",
        '<ODOO_SQL query="SELECT DATE_TRUNC(\'month\', date_order) AS month, '
        "SUM(amount_total) AS revenue, COUNT(*) AS orders "
        "FROM sale_order WHERE state = 'sale' "
        "AND date_order >= NOW() - INTERVAL '12 months' "
        "GROUP BY month ORDER BY month\"/>\n\n"
        "DATE_TRUNC groups orders by month. Useful for a revenue trend chart.",
    ),
    pair(
        "Find duplicate partner records with the same VAT number.",
        '<ODOO_SQL query="SELECT vat, COUNT(*) AS cnt, ARRAY_AGG(id) AS partner_ids '
        "FROM res_partner WHERE vat IS NOT NULL AND vat != '' "
        'GROUP BY vat HAVING COUNT(*) > 1 ORDER BY cnt DESC"/>\n\n'
        "ARRAY_AGG collects all partner ids sharing the same VAT — useful for deduplication.",
    ),
    pair(
        "What is the open AR (accounts receivable) balance per customer?",
        '<ODOO_SQL query="SELECT rp.name, SUM(am.amount_residual) AS open_balance '
        "FROM account_move am JOIN res_partner rp ON rp.id = am.partner_id "
        "WHERE am.move_type = 'out_invoice' AND am.payment_state != 'paid' AND am.state = 'posted' "
        'GROUP BY rp.name ORDER BY open_balance DESC LIMIT 20"/>\n\n'
        "Sums the residual (unpaid) amount per customer for all open posted invoices.",
    ),
    pair(
        "Show me a window-function ranking of products by revenue.",
        '<ODOO_SQL query="WITH ranked AS ('
        "SELECT pp.default_code, pt.name, SUM(sol.price_subtotal) AS revenue, "
        "RANK() OVER (ORDER BY SUM(sol.price_subtotal) DESC) AS rnk "
        "FROM sale_order_line sol "
        "JOIN product_product pp ON pp.id = sol.product_id "
        "JOIN product_template pt ON pt.id = pp.product_tmpl_id "
        "JOIN sale_order so ON so.id = sol.order_id WHERE so.state = 'sale' "
        "GROUP BY pp.default_code, pt.name) "
        'SELECT * FROM ranked WHERE rnk <= 20"/>\n\n'
        "CTE + RANK() window function to find the top 20 products by revenue.",
    ),
    pair(
        "EXPLAIN ANALYZE the slowest query on sale_order.",
        '<ODOO_SQL query="EXPLAIN ANALYZE SELECT * FROM sale_order WHERE state = \'sale\' '
        "AND date_order >= '2026-01-01' ORDER BY date_order DESC LIMIT 100\"/>\n\n"
        "EXPLAIN ANALYZE runs the query and shows the actual execution plan — useful for index tuning.",
    ),
    pair(
        "Check if the ir.config_parameter for the base URL is set.",
        '<ODOO_SQL query="SELECT key, value FROM ir_config_parameter '
        "WHERE key IN ('web.base.url','web.base.url.freeze','mail.catchall.domain') "
        'ORDER BY key"/>\n\n'
        "Direct lookup of system parameters by key — faster than ODOO_SEARCH for known keys.",
    ),
    pair(
        "Show all installed module names and their versions from the DB.",
        '<ODOO_SQL query="SELECT name, latest_version, state FROM ir_module_module '
        "WHERE state = 'installed' ORDER BY name\"/>\n\n"
        "Direct SQL on ir_module_module — same as ODOO_SEARCH but avoids ORM overhead.",
    ),
    pair(
        "Find all tables in the database that have more than 1 million rows.",
        '<ODOO_SQL query="SELECT relname AS table_name, n_live_tup AS estimated_rows '
        "FROM pg_stat_user_tables WHERE n_live_tup > 1000000 "
        'ORDER BY estimated_rows DESC"/>\n\n'
        "pg_stat_user_tables provides row-count estimates for all user tables — useful for DB sizing.",
    ),
    pair(
        "Show account moves that have journal items but no tax lines (potential data issue).",
        '<ODOO_SQL query="SELECT am.name, am.move_type, am.amount_total '
        "FROM account_move am "
        "WHERE am.state = 'posted' AND am.move_type = 'out_invoice' "
        "AND am.amount_tax = 0 AND am.amount_total > 0 "
        'ORDER BY am.name LIMIT 20"/>\n\n'
        "Finds posted customer invoices with a positive total but zero tax — possible misconfiguration.",
    ),
]


# ===========================================================================
# ODOO_EXPORT  — export to Excel
# ===========================================================================
EXPORT_PAIRS = [
    pair(
        "Export all confirmed sale orders to Excel.",
        '<ODOO_EXPORT model="sale.order" domain="[[\'state\',\'=\',\'sale\']]" '
        'fields="[\'name\',\'date_order\',\'partner_id\',\'user_id\',\'amount_untaxed\',\'amount_tax\',\'amount_total\',\'state\']" '
        'filename="sale_orders_confirmed.xlsx" limit="500"/>\n\n'
        "Export ready. The file contains one row per confirmed sale order with the most useful columns.",
    ),
    pair(
        "Export the open AR report to Excel with a pivot by customer.",
        '<ODOO_EXPORT model="account.move" '
        'domain="[[\'move_type\',\'=\',\'out_invoice\'],[\'payment_state\',\'!=\',\'paid\'],[\'state\',\'=\',\'posted\']]" '
        'fields="[\'name\',\'partner_id\',\'invoice_date\',\'invoice_date_due\',\'amount_residual\']" '
        'filename="open_ar.xlsx" limit="500" '
        'pivot="true" pivot_index="partner_id" pivot_values="amount_residual" pivot_aggfunc="sum" chart="bar"/>\n\n'
        "Export ready. Sheet 1: raw data. Sheet 2: pivot summarising open balance per customer, plus a bar chart.",
    ),
    pair(
        "Export the product catalogue to Excel.",
        '<ODOO_EXPORT model="product.template" '
        'domain="[[\'active\',\'=\',True],[\'sale_ok\',\'=\',True]]" '
        'fields="[\'default_code\',\'name\',\'categ_id\',\'list_price\',\'standard_price\',\'type\',\'uom_id\']" '
        'filename="product_catalogue.xlsx" limit="1000"/>\n\n'
        "Product catalogue exported with internal reference, name, category, prices, and type.",
    ),
    pair(
        "Export installed modules list to Excel.",
        '<ODOO_EXPORT model="ir.module.module" '
        'domain="[[\'state\',\'=\',\'installed\']]" '
        'fields="[\'name\',\'shortdesc\',\'author\',\'latest_version\']" '
        'filename="installed_modules.xlsx" limit="500"/>\n\n'
        "Installed modules exported to Excel — useful for documentation or audits.",
    ),
]


# ===========================================================================
# FILE_GREP  — search codebase by pattern
# ===========================================================================
GREP_PAIRS = [
    pair(
        "Where is action_confirm defined for sale.order?",
        '<FILE_GREP pattern="def action_confirm" path="c19.0/addons/sale"/>\n\n'
        "Greps for the method definition in the sale addon. This shows the file and line where action_confirm is implemented.",
    ),
    pair(
        "Find all views that inherit sale.order form view.",
        '<FILE_GREP pattern="inherit_id.*sale.order.view_order_form" path=""/>\n\n'
        "Searches all XML files in the entire project for views that extend the sale order form.",
    ),
    pair(
        "Which files reference the field commitment_date?",
        '<FILE_GREP pattern="commitment_date" path="samsa"/>\n\n'
        "Finds all usages of the commitment_date field in the samsa custom modules.",
    ),
    pair(
        "Find the SKR04 account definitions.",
        '<FILE_GREP pattern="10[0-9]{3}" path="c19.0/addons/l10n_de"/>\n\n'
        "Searches the German localisation addon for account codes starting with 10xx (assets in SKR04).",
    ),
    pair(
        "Where is the portal_url method defined in the codebase?",
        '<FILE_GREP pattern="def _get_share_url|def portal_url" path=""/>\n\n'
        "Finds where portal URL methods are defined across all modules.",
    ),
    pair(
        "Find all security rules (ir.rule) in the psrag module.",
        '<FILE_GREP pattern="<record model=\"ir.rule\"" path="psrag"/>\n\n'
        "Lists all record-level access rules defined in psrag custom addons.",
    ),
    pair(
        "Search for onchange handlers on partner_id in all Python files.",
        '<FILE_GREP pattern="@api.onchange.*partner_id|onchange_partner_id" path=""/>\n\n'
        "Finds all onchange methods triggered by partner_id changes across the entire codebase.",
    ),
    pair(
        "Find where account.account company_ids is used in custom modules.",
        '<FILE_GREP pattern="company_ids" path="psrag"/>\n\n'
        "Searches for usage of the new Odoo 19 company_ids field on account.account in psrag modules.",
    ),
]


# ===========================================================================
# FILE_FIND  — find files by name pattern
# ===========================================================================
FIND_PAIRS = [
    pair(
        "Find all res.partner model files in the project.",
        '<FILE_FIND name="res_partner*.py" path=""/>\n\n'
        "Finds all Python files that likely contain res.partner model definitions or extensions.",
    ),
    pair(
        "Where is the sale order form view XML file in the community addons?",
        '<FILE_FIND name="sale_order_views.xml" path="c19.0/addons/sale"/>\n\n'
        "Locates the main sale order view XML file.",
    ),
    pair(
        "Find all ir.model.access.csv files in the psrag module.",
        '<FILE_FIND name="ir.model.access.csv" path="psrag"/>\n\n'
        "Lists all access control CSV files in psrag — needed to verify model permissions.",
    ),
    pair(
        "Find the German chart of accounts data file.",
        '<FILE_FIND name="account_chart_template_data*.xml" path="c19.0/addons/l10n_de"/>\n\n'
        "Locates the XML file containing the SKR04 chart of accounts template.",
    ),
    pair(
        "Find all manifest files in samsa custom modules.",
        '<FILE_FIND name="__manifest__.py" path="samsa"/>\n\n'
        "Lists all module manifests — useful for checking addon names, dependencies, and data files.",
    ),
]


# ===========================================================================
# FILE_READ  — read a file
# ===========================================================================
READ_FILE_PAIRS = [
    pair(
        "Show me the content of the sale module manifest.",
        '<FILE_READ path="c19.0/addons/sale/__manifest__.py"/>\n\n'
        "Here is the manifest for the sale module. It shows version, dependencies, and all data/view files.",
    ),
    pair(
        "Read the ir.model.access.csv for the psrag_sale module.",
        '<FILE_READ path="psrag/psrag_sale/security/ir.model.access.csv"/>\n\n'
        "Here are the model access rules for psrag_sale. Each line grants read/write/create/unlink on a model for a group.",
    ),
    pair(
        "Show me the account.move model Python file.",
        '<FILE_READ path="c19.0/addons/account/models/account_move.py"/>\n\n'
        "This is the account.move model. It is very large — showing the first 300 lines.",
    ),
    pair(
        "Read the main sale order form view XML.",
        '<FILE_READ path="c19.0/addons/sale/views/sale_order_views.xml"/>\n\n'
        "Here is the sale order form view XML. Use this as a reference for xpath-based inheritance.",
    ),
    pair(
        "Show me the German l10n_de module manifest.",
        '<FILE_READ path="c19.0/addons/l10n_de/__manifest__.py"/>\n\n'
        "Manifest for l10n_de — shows dependencies on account, l10n_de_skr03/skr04, and data file list.",
    ),
]


# ===========================================================================
# Multi-tool pairs  — combinations used together
# ===========================================================================
MULTI_PAIRS = [
    pair(
        "Confirm sale order id 18 and then show me its updated state.",
        '<ODOO_CALL model="sale.order" method="action_confirm" ids="[18]"/>\n\n'
        "Sale order 18 confirmed.\n\n"
        '<ODOO_READ model="sale.order" id="18" fields="[\'name\',\'state\',\'amount_total\']"/>\n\n'
        "State is now 'sale'. The order is confirmed and ready for delivery.",
    ),
    pair(
        "Find all overdue invoices and export them to Excel.",
        '<ODOO_SEARCH model="account.move" '
        'domain="[[\'move_type\',\'=\',\'out_invoice\'],[\'payment_state\',\'!=\',\'paid\'],[\'invoice_date_due\',\'<\',\'2026-05-15\']]" '
        'fields="[\'name\',\'partner_id\',\'amount_residual\',\'invoice_date_due\']" limit="200"/>\n\n'
        "Found the overdue invoices. Now exporting:\n\n"
        '<ODOO_EXPORT model="account.move" '
        'domain="[[\'move_type\',\'=\',\'out_invoice\'],[\'payment_state\',\'!=\',\'paid\'],[\'invoice_date_due\',\'<\',\'2026-05-15\']]" '
        'fields="[\'name\',\'partner_id\',\'invoice_date\',\'invoice_date_due\',\'amount_residual\']" '
        'filename="overdue_invoices.xlsx" limit="200"/>\n\n'
        "Export ready. The file contains all overdue invoices sorted by due date.",
    ),
    pair(
        "Look up the field definition for commitment_date in sale.order and then find where it is used in templates.",
        '<ODOO_FIELDS model="sale.order"/>\n\n'
        "commitment_date is a Datetime field — the confirmed delivery date. Now finding it in templates:\n\n"
        '<FILE_GREP pattern="commitment_date" path="c19.0/addons/sale"/>\n\n'
        "The field is referenced in sale_order_views.xml and the quotation PDF template.",
    ),
    pair(
        "Search for where action_confirm is defined in sale then read that file.",
        '<FILE_GREP pattern="def action_confirm" path="c19.0/addons/sale"/>\n\n'
        "Found in c19.0/addons/sale/models/sale_order.py. Reading that file:\n\n"
        '<FILE_READ path="c19.0/addons/sale/models/sale_order.py"/>\n\n'
        "Here is the sale_order.py model file. The action_confirm method confirms the order and triggers stock procurement.",
    ),
    pair(
        "Post invoice id 88 and register a payment for it.",
        '<ODOO_CALL model="account.move" method="action_post" ids="[88]"/>\n\n'
        "Invoice 88 posted.\n\n"
        '<ODOO_CALL model="account.move" method="action_register_payment" ids="[88]"/>\n\n'
        "Returns the payment registration wizard action. Fill in the journal and date to complete the payment.",
    ),
    pair(
        "Create a sale order for partner 10, add a line for product 5 qty 3, then confirm it.",
        '<ODOO_CREATE model="sale.order" values="{\'partner_id\': 10}"/>\n\n'
        "Order created — assume id=120.\n\n"
        '<ODOO_CREATE model="sale.order.line" values="{\'order_id\': 120, \'product_id\': 5, \'product_uom_qty\': 3}"/>\n\n'
        "Line added.\n\n"
        '<ODOO_CALL model="sale.order" method="action_confirm" ids="[120]"/>\n\n'
        "Sale order confirmed. Note: in practice, verify the created id from each step before proceeding.",
    ),
]


# ===========================================================================
# No-tool pairs  — answer from knowledge, no tag needed
# ===========================================================================
NO_TOOL_PAIRS = [
    pair(
        "What is the difference between sale.order state 'draft' and 'sent'?",
        "Both are pre-confirmation states.\n\n"
        "- **draft**: quotation created, not yet emailed to the customer.\n"
        "- **sent**: the quotation email has been sent (action_quotation_send called). "
        "Functionally identical for order processing — both can be confirmed with action_confirm.\n\n"
        "In Odoo 19 the state machine: draft → sent → sale → done / cancel.",
    ),
    pair(
        "How does Odoo 19 handle company_ids on account.account differently from Odoo 18?",
        "In Odoo 18, `account.account` had a `company_id` Many2one field — one account per company.\n\n"
        "In Odoo 19, this was replaced by `company_ids` (Many2many) to support multi-company "
        "shared charts of accounts. An account can now belong to multiple companies.\n\n"
        "Migration impact:\n"
        "- Domain filters: `[('company_id','=', cid)]` → `[('company_ids','in', cid)]`\n"
        "- Data files: `<field name='company_id' ref='...'/>` → `<field name='company_ids' eval='...'/>'\n"
        "- `company_id` still exists as a computed alias for backward compatibility but logs a warning.",
    ),
    pair(
        "What is the purpose of ir.rule vs ir.model.access in Odoo?",
        "Both are access control mechanisms but operate at different levels:\n\n"
        "**ir.model.access** — model-level: grants or denies create/read/write/unlink on a whole model for a group. "
        "If a group has no read access on sale.order, those users can't see any orders at all.\n\n"
        "**ir.rule** — record-level: filters which records a user can see/edit within a model they already "
        "have model-level access to. Example: a salesperson can only see their own orders "
        "(`[('user_id','=',user.id)]`).\n\n"
        "Evaluation order: ir.model.access is checked first; if it fails the query never reaches ir.rule.",
    ),
    pair(
        "Explain how @api.depends and stored compute fields work in Odoo ORM.",
        "A stored compute field has a real DB column. Odoo recomputes it whenever any dependency changes.\n\n"
        "```python\nclass SaleOrder(models.Model):\n    _inherit = 'sale.order'\n\n"
        "    margin_pct = fields.Float(compute='_compute_margin_pct', store=True)\n\n"
        "    @api.depends('margin', 'amount_untaxed')\n"
        "    def _compute_margin_pct(self):\n"
        "        for rec in self:\n"
        "            rec.margin_pct = (rec.margin / rec.amount_untaxed * 100) if rec.amount_untaxed else 0.0\n```\n\n"
        "Key rules:\n"
        "- `@api.depends` must list every field read inside the method.\n"
        "- `store=True` enables use in `domain`, `group_by`, and list views.\n"
        "- Without `store=True` the field is recomputed on every read — no DB column.",
    ),
    pair(
        "How do I add a new field to a model without modifying core Odoo?",
        "Use `_inherit` in a custom module:\n\n"
        "```python\n# models/sale_order.py\nfrom odoo import models, fields\n\n"
        "class SaleOrder(models.Model):\n    _inherit = 'sale.order'\n\n"
        "    x_customer_ref = fields.Char(string='Customer Reference')\n```\n\n"
        "Then add the field to the view with `inherit_id` + `xpath`:\n\n"
        "```xml\n<record id='sale_order_form_inherit_x_customer_ref' model='ir.ui.view'>\n"
        "    <field name='name'>sale.order.form.x_customer_ref</field>\n"
        "    <field name='model'>sale.order</field>\n"
        "    <field name='inherit_id' ref='sale.view_order_form'/>\n"
        "    <field name='arch' type='xml'>\n"
        "        <xpath expr=\"//field[@name='client_order_ref']\" position='after'>\n"
        "            <field name='x_customer_ref'/>\n"
        "        </xpath>\n"
        "    </field>\n"
        "</record>\n```\n\n"
        "Never edit core files in `odoo/` or `c19.0/`.",
    ),
]


# ===========================================================================
# Main
# ===========================================================================

def main():
    all_pairs = (
        SEARCH_PAIRS
        + READ_PAIRS
        + WRITE_PAIRS
        + CREATE_PAIRS
        + DELETE_PAIRS
        + CALL_PAIRS
        + FIELDS_PAIRS
        + SQL_PAIRS
        + EXPORT_PAIRS
        + GREP_PAIRS
        + FIND_PAIRS
        + READ_FILE_PAIRS
        + MULTI_PAIRS
        + NO_TOOL_PAIRS
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        for p in all_pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    counts = {
        "ODOO_SEARCH":  len(SEARCH_PAIRS),
        "ODOO_READ":    len(READ_PAIRS),
        "ODOO_WRITE":   len(WRITE_PAIRS),
        "ODOO_CREATE":  len(CREATE_PAIRS),
        "ODOO_DELETE":  len(DELETE_PAIRS),
        "ODOO_CALL":    len(CALL_PAIRS),
        "ODOO_FIELDS":  len(FIELDS_PAIRS),
        "ODOO_SQL":     len(SQL_PAIRS),
        "ODOO_EXPORT":  len(EXPORT_PAIRS),
        "FILE_GREP":    len(GREP_PAIRS),
        "FILE_FIND":    len(FIND_PAIRS),
        "FILE_READ":    len(READ_FILE_PAIRS),
        "Multi-tool":   len(MULTI_PAIRS),
        "No-tool":      len(NO_TOOL_PAIRS),
    }

    print("\n=== Odoo 19.0 Tool-Use Training Pairs ===\n")
    for tag, n in counts.items():
        print(f"  {tag:<20} {n:>3} pairs")
    print(f"\n  {'TOTAL':<20} {len(all_pairs):>3} pairs")
    print(f"\n✓ Written to: {OUTPUT}")
    print("\nNext step:")
    print("  python3 ai_psrag/training/merge_data.py")


if __name__ == "__main__":
    main()