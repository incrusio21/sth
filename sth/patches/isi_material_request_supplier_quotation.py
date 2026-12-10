import frappe
from frappe.utils import cint

from sth.api import ambil_baris_rfq, baris_rfq_per_item


def execute(terapkan=0):
	"""Isi PR/SR baris Supplier Quotation dari form supplier yang dibuat tanpa tautan.

	create_sq baru mengisi material_request baris SQ sejak 3e7ed01f (10 Des 2026
	11:12); SQ sebelumnya tidak tampil di Connections PR/SR dan tidak ikut dihitung
	per_quoted PR. Baris yang punya request_for_quotation tapi material_request-nya
	kosong diisi dari baris RFQ ber-item sama, juga request_for_quotation_item dan
	material_request_item. custom_material_request header yang kosong ikut diisi.
	SQ yang sudah cancel dilewati.

	Default-nya uji coba; tulis dengan --kwargs "{'terapkan': 1}".
	"""
	baris = frappe.db.sql(
		"""
		select sqi.name, sqi.parent, sqi.item_code, sqi.request_for_quotation, sq.docstatus
		from `tabSupplier Quotation Item` sqi
		join `tabSupplier Quotation` sq on sq.name = sqi.parent
		where sq.docstatus < 2
			and ifnull(sqi.request_for_quotation, '') != ''
			and ifnull(sqi.material_request, '') = ''
		order by sqi.parent, sqi.idx
		""",
		as_dict=True,
	)

	antrean_per_sq = {}
	diisi = set()
	for row in baris:
		kunci = (row.parent, row.request_for_quotation)
		if kunci not in antrean_per_sq:
			antrean_per_sq[kunci] = baris_rfq_per_item(row.request_for_quotation)

		nilai = ambil_baris_rfq(antrean_per_sq[kunci], row.item_code)
		if not nilai.get("material_request"):
			print(f"{row.parent} {row.item_code}: tidak ada baris RFQ {row.request_for_quotation} ber-PR untuk item ini")
			continue

		status = "submit" if row.docstatus == 1 else "draft"
		print(f"{row.parent} ({status}) {row.item_code}: {nilai['material_request']}")
		diisi.add(row.parent)
		if cint(terapkan):
			frappe.db.set_value("Supplier Quotation Item", row.name, nilai, update_modified=False)

	if cint(terapkan):
		for sq in diisi:
			if not frappe.db.get_value("Supplier Quotation", sq, "custom_material_request"):
				pr = frappe.db.get_value(
					"Supplier Quotation Item", {"parent": sq, "material_request": ["is", "set"]}, "material_request"
				)
				frappe.db.set_value("Supplier Quotation", sq, "custom_material_request", pr, update_modified=False)
		frappe.db.commit()

	print(f"{len(diisi)} Supplier Quotation {'diisi' if cint(terapkan) else 'akan diisi (uji coba)'}")
