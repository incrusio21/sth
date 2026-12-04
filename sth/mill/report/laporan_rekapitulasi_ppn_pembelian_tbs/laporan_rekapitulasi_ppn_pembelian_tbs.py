# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _


def execute(filters=None):
	columns = get_columns()
	data = []

	data.append({
		"transaksi": "Pembelian TBS",
	})
	return columns, data


def get_columns():
	return [
		{
			"label": _("TRANSAKSI"),
			"fieldname": "transaksi",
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