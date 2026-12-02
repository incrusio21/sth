# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _

def execute(filters=None):
	conditions = get_condition(filters)
	columns = get_columns(filters)
	data = [
		{
			"no_pr_sr": "PR-TJHO-10-2026-00172"
		}
	]

	# query = frappe.db.sql(f"""
	# """, filters, as_dict=True)

	# for row in query:
	# 	data.append(row)

	return columns, data

def get_condition(filters):
	conditions = ""

	if filters.get("company"):
		conditions += " AND t.company = %(company)s"

	return conditions

def get_columns(filters):
	columns = [
		{
			"label": _("No. PR/SR"),
			"fieldtype": "Data",
			"fieldname": "no_pr_sr",
		},
		{
			"label": _("Tanggal"),
			"fieldtype": "Date",
			"fieldname": "tanggal_pr_sr",
		},
		{
			"label": _("Kelompok Barang"),
			"fieldtype": "Data",
			"fieldname": "kelompok_barang",
		},
		{
			"label": _("Sub Kelompok Barang"),
			"fieldtype": "Data",
			"fieldname": "sub_kelompok_barang",
		},
		{
			"label": _("Nama Barang"),
			"fieldtype": "Data",
			"fieldname": "nama_barang",
		},
		{
			"label": _("Jumlah"),
			"fieldtype": "Data",
			"fieldname": "jumlah_pr_sr",
		},
		{
			"label": _("Satuan"),
			"fieldtype": "Data",
			"fieldname": "satuan_pr_sr",
		},
		{
			"label": _("Status Persetujuan"),
			"fieldtype": "Data",
			"fieldname": "status_pr_sr",
		},
		{
			"label": _("Status Persetujuan PR/SR"),
			"fieldtype": "Data",
			"fieldname": "status_pr_sr",
		},
		{
			"label": _("Status Persetujuan DPH"),
			"fieldtype": "Data",
			"fieldname": "status_sq",
		},
		{
			"label": _("Status Persetujuan DPH"),
			"fieldtype": "Data",
			"fieldname": "status_sq",
		},
		{
			"label": _("No. DPH"),
			"fieldtype": "Data",
			"fieldname": "no_sq",
		},
		{
			"label": _("Tanggal DPH"),
			"fieldtype": "Date",
			"fieldname": "tanggal_sq",
		},
		{
			"label": _("Purchaser"),
			"fieldtype": "Data",
			"fieldname": "purchaser_sq",
		},
		{
			"label": _("Outstanding DPH"),
			"fieldtype": "Data",
			"fieldname": "otsd_sq",
		},
		{
			"label": _("No. PO/SO"),
			"fieldtype": "Data",
			"fieldname": "no_po_so",
		},
		{
			"label": _("Tanggal PO/SO"),
			"fieldtype": "Date",
			"fieldname": "tanggal_po_so",
		},
		{
			"label": _("Jumlah PO/SO"),
			"fieldtype": "Data",
			"fieldname": "jumlah_po_so",
		},
		{
			"label": _("Status PO/SO"),
			"fieldtype": "Data",
			"fieldname": "status_po_so",
		},
		{
			"label": _("Outstanding PO/SO"),
			"fieldtype": "Data",
			"fieldname": "otsd_po_so",
		},
		{
			"label": _("No. BPAP"),
			"fieldtype": "Data",
			"fieldname": "no_pr",
		},
		{
			"label": _("Tanggal Gudang"),
			"fieldtype": "Date",
			"fieldname": "tanggal_pr",
		},
		{
			"label": _("Jumlah Diterima"),
			"fieldtype": "Data",
			"fieldname": "jumlah_diterima_pr",
		},
		{
			"label": _("Jumlah Belum Diterima"),
			"fieldtype": "Data",
			"fieldname": "jumlah_belum_diterima_pr",
		},
		{
			"label": _("Outstanding Gudang"),
			"fieldtype": "Data",
			"fieldname": "otsd_pr",
		},
	]

	return columns

def fmt_number(value, bold=False):
	"""Format angka dengan pemisah ribuan ala Indonesia (titik ribuan, koma desimal)."""
	formatted = "{:,.2f}".format(value or 0).replace(",", "X").replace(".", ",").replace("X", ".")
	if bold:
		formatted = f"<b>{formatted}</b>"
	return formatted