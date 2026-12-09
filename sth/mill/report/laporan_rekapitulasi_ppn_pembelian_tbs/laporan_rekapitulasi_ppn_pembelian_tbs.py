# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _


def execute(filters=None):
	columns = get_columns()
	conditions = get_condition(filters)
	data = []

	query = frappe.db.sql(f"""
		SELECT
				'PEMBELIAN TBS LUAR' as transaksi,
				pi.supplier_name as supplier,
				pi.unit as unit,
				pe.posting_date as tanggal,
				ppt.total_terima as qty_kg,
				(ppti.rate + ppti.bonus) as harga_kg,
				ppt.total_seluruhnya as dpp,
				(ppt.total_seluruhnya * (11/100)) as ppn,
				ppt.total_pajak_pph_22 as pph,
				(ppt.total_seluruhnya + (ppt.total_seluruhnya * (11/100))) as total_invoices,
				pe.paid_amount as telah_dibayar,

			pe.name,
			pe.party_type,
			pe.payment_type,
			pe.tipe_transfer,
			pe.company,
			pe.party_type,
			pe.party,
			pe.reference_no,
			pi.invoice_type,
			per.reference_doctype,
			per.outstanding_amount,
			pe.paid_amount,
			pe.request_release_date,
			pe.workflow_state as workflow_state
		FROM
			`tabPayment Entry` pe
		LEFT JOIN
			`tabPayment Entry Reference` per ON per.parent = pe.name
		LEFT JOIN
			`tabPurchase Invoice` pi ON pi.name = per.reference_name
		LEFT JOIN 
			`tabSupplier` s ON s.name = pi.supplier
		LEFT JOIN
			`tabPengakuan Pembelian TBS` ppt ON ppt.name = pi.document_no 
		LEFT JOIN
			`tabPengakuan Pembelian TBS Item` ppti ON ppti.parent = ppt.name
		WHERE per.reference_doctype = 'Purchase Invoice'
		AND pi.invoice_type = 'Pengakuan Pembelian TBS'
		{conditions}
		GROUP BY pi.name;
  """, filters, as_dict=True)

	for row in query:
		data.append(row)

	return columns, data

def get_condition(filters):
	conditions = ""

	if filters.get("company"):
		conditions += " AND pi.company = %(company)s"

	if filters.get("unit"):
		conditions += " AND pi.unit = %(unit)s"

	if filters.get("doc_no"):
		conditions += " AND pi.name = %(doc_no)s"

	if filters.get("supplier"):
		conditions += " AND pi.supplier = %(supplier)s"

	if filters.get("from_date") and filters.get("to_date"):
		conditions += " AND pi.posting_date BETWEEN %(from_date)s AND %(to_date)s"

	return conditions

def get_columns():
	return [
		{
			"label": _("TRANSAKSI"),
			"fieldname": "transaksi",
			"fieldtype": "Data",
			"width": 200,
		},
		{
			"label": _("Supplier"),
			"fieldname": "supplier",
			"fieldtype": "Data",
			"width": 250,
		},
		{
			"label": _("Unit"),
			"fieldname": "unit",
			"fieldtype": "Data",
			"width": 200,
		},
		{
			"label": _("TANGGAL"),
			"fieldname": "tanggal",
			"fieldtype": "Date",
			"width": 120,
		},
		{
			"label": _("QTY(KG)"),
			"fieldname": "qty_kg",
			"fieldtype": "Float",
			"width": 120,
		},
		{
			"label": _("HARGA/KG"),
			"fieldname": "harga_kg",
			"fieldtype": "Currency",
			"width": 130,
		},
		{
			"label": _("DPP"),
			"fieldname": "dpp",
			"fieldtype": "Currency",
			"width": 150,
		},
		{
			"label": _("PPN 11%"),
			"fieldname": "ppn",
			"fieldtype": "Currency",
			"width": 150,
		},
		{
			"label": _("PPH"),
			"fieldname": "pph",
			"fieldtype": "Currency",
			"width": 150,
		},
		{
			"label": _("TOTAL INVOICES"),
			"fieldname": "total_invoices",
			"fieldtype": "Currency",
			"width": 170,
		},
		{
			"label": _("TELAH DIBAYAR"),
			"fieldname": "telah_dibayar",
			"fieldtype": "Currency",
			"width": 170,
		},
	]