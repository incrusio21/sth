# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _

def execute(filters=None):
	filters = frappe._dict(filters or {})
	conditions = get_condition(filters)
	columns = get_columns(filters)

	# Status Bayar -> docstatus Payment Entry (default: hanya yang Submitted)
	values = dict(filters)
	values["pe_docstatus"] = {"Draft": 0, "Submitted": 1, "Cancelled": 2}.get(
		filters.get("status_bayar_pe"), 1
	)

	data = frappe.db.sql(f"""
		SELECT
			mr.name AS no_pr_sr,
			mr.transaction_date AS tanggal_pr_sr,
			ig.item_group_name AS kelompok_barang,
			sub_ig.item_group_name AS sub_kelompok_barang,
			i.item_name AS nama_barang,
			mri.qty AS jumlah_pr_sr,
			mri.uom AS satuan_pr_sr,
			mr.workflow_state AS status_pr_sr,

			sq.workflow_state AS status_sq,
			sq.name AS no_sq,
			sq.transaction_date AS tanggal_sq,
			sq.owner AS purchaser_sq,
			'' AS otsd_sq,

			po.name AS no_po_so,
			po.transaction_date AS tanggal_po_so,
			poi.qty AS jumlah_po_so,
			s.supplier_name AS nama_supplier_po_so,
			po.status AS status_po_so,
			'' AS otsd_po_so,

			pr.name AS no_pr,
			pr.posting_date AS tanggal_pr,
			pri.qty AS jumlah_diterima_pr,
			(poi.qty - IFNULL(pri.qty, 0)) AS jumlah_belum_diterima_pr,
			'' AS otsd_pr,

			pi.name AS no_pi,
			pii.amount AS nilai_invoice_pi,
			pi.posting_date AS tanggal_pi,

			GROUP_CONCAT(DISTINCT pe.name ORDER BY pe.posting_date SEPARATOR ', ') AS no_pe,
			MAX(pe.posting_date) AS tanggal_pe,
			SUM(per.allocated_amount) AS jumlah_pe
		FROM `tabMaterial Request` mr
		JOIN `tabMaterial Request Item` mri ON mri.parent = mr.name
		JOIN `tabItem` i ON i.name = mri.item_code
		JOIN `tabItem Group` ig ON ig.name = i.kelompok_barang
		JOIN `tabItem Group` sub_ig ON sub_ig.name = i.item_group

		LEFT JOIN (`tabSupplier Quotation Item` sqi
			JOIN `tabSupplier Quotation` sq ON sq.name = sqi.parent AND sq.docstatus < 2)
			ON sqi.material_request = mr.name AND sqi.item_code = mri.item_code

		LEFT JOIN (`tabPurchase Order Item` poi
			JOIN `tabPurchase Order` po ON po.name = poi.parent AND po.docstatus = 1
			JOIN `tabSupplier` s ON s.name = po.supplier)
			ON poi.material_request = mr.name AND poi.material_request_item = mri.name

		LEFT JOIN (`tabPurchase Receipt Item` pri
			JOIN `tabPurchase Receipt` pr ON pr.name = pri.parent AND pr.docstatus = 1)
			ON pri.purchase_order_item = poi.name

		LEFT JOIN (`tabPurchase Invoice Item` pii
			JOIN `tabPurchase Invoice` pi ON pi.name = pii.parent AND pi.docstatus = 1)
			ON pii.po_detail = poi.name

		LEFT JOIN (`tabPayment Entry Reference` per
			JOIN `tabPayment Entry` pe ON pe.name = per.parent AND pe.docstatus = %(pe_docstatus)s)
			ON per.reference_doctype = 'Purchase Invoice' AND per.reference_name = pi.name
		WHERE mr.docstatus < 2
		{conditions}
		GROUP BY mri.name, sq.name, poi.name, pri.name, pii.name
		ORDER BY mr.transaction_date DESC, mr.name
	""", values, as_dict=True)

	return columns, data

def get_condition(filters):
	conditions = ""

	if filters.get("no_pr_sr"):
		conditions += " AND mr.name = %(no_pr_sr)s"

	if filters.get("company"):
		conditions += " AND mr.company = %(company)s"

	if filters.get("item_code"):
		conditions += " AND mri.item_code = %(item_code)s"

	if filters.get("supplier"):
		conditions += " AND po.supplier = %(supplier)s"

	if filters.get("status_po"):
		conditions += " AND po.status = %(status_po)s"

	if filters.get("status_bayar_pe"):
		conditions += " AND pe.status = %(status_bayar_pe)s"

	if filters.get("close_po_sr"):
		conditions += " AND (po.status = 'Closed' OR po.workflow_state = 'Closed')"

	if filters.get("close_pr_sr"):
		conditions += " AND (mr.status = 'Stopped' OR mr.workflow_state = 'Closed')"

	if filters.get("retur"):
		conditions += " AND (pr.is_return = 1 OR pi.is_return = 1)"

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
			"label": _("Status Persetujuan SQ"),
			"fieldtype": "Data",
			"fieldname": "status_sq",
		},
		{
			"label": _("Status Persetujuan SQ"),
			"fieldtype": "Data",
			"fieldname": "status_sq",
		},
		{
			"label": _("No. SQ"),
			"fieldtype": "Data",
			"fieldname": "no_sq",
		},
		{
			"label": _("Tanggal SQ"),
			"fieldtype": "Date",
			"fieldname": "tanggal_sq",
		},
		{
			"label": _("Purchaser"),
			"fieldtype": "Data",
			"fieldname": "purchaser_sq",
		},
		{
			"label": _("Outstanding SQ"),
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
		{
			"label": _("No. Tagihan"),
			"fieldtype": "Data",
			"fieldname": "no_pi",
		},
		{
			"label": _("Nilai Invoice"),
			"fieldtype": "Data",
			"fieldname": "nilai_invoice_pi",
		},
		{
			"label": _("Tanggal Tagihan"),
			"fieldtype": "Date",
			"fieldname": "tanggal_pi",
		},
		{
			"label": _("No. Kas Bank"),
			"fieldtype": "Data",
			"fieldname": "no_pe",
		},
		{
			"label": _("Jumlah Kas Bank"),
			"fieldtype": "Data",
			"fieldname": "jumlah_pe",
		},
		{
			"label": _("Tanggal Kas Bank"),
			"fieldtype": "Date",
			"fieldname": "tanggal_pe",
		},
	]

	return columns

def fmt_number(value, bold=False):
	"""Format angka dengan pemisah ribuan ala Indonesia (titik ribuan, koma desimal)."""
	formatted = "{:,.2f}".format(value or 0).replace(",", "X").replace(".", ",").replace("X", ".")
	if bold:
		formatted = f"<b>{formatted}</b>"
	return formatted