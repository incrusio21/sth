import frappe


def execute(terapkan=0):
	"""Samakan url file penawaran Supplier Quotation dengan baris File unggahannya.

	SQ dari form penawaran supplier menyimpan url tebakan `/private/files/<nama asli>`.
	Kalau unggahannya tersimpan dengan nama lain (`nama (1).pdf`, karakter `%`/`#`
	jadi `_`, atau menumpang berkas berisi sama), url di SQ tidak punya baris File
	dan dibuka sebagai Forbidden, atau menunjuk berkas dokumen lain. Acuannya baris
	File terakhir yang diunggah ke field custom_file_upload SQ itu.

	Default-nya uji coba; tulis dengan --kwargs "{'terapkan': 1}".
	"""
	baris = frappe.db.sql(
		"""
		select sq.name, sq.custom_file_upload as url_sq, f.file_url as url_file
		from `tabSupplier Quotation` sq
		join `tabFile` f on f.name = (
			select f2.name from `tabFile` f2
			where f2.attached_to_doctype = 'Supplier Quotation'
				and f2.attached_to_name = sq.name
				and f2.attached_to_field = 'custom_file_upload'
			order by f2.creation desc
			limit 1
		)
		where ifnull(sq.custom_file_upload, '') != f.file_url
		""",
		as_dict=True,
	)

	for row in baris:
		print(f"{row.name}: {row.url_sq} -> {row.url_file}")
		if not frappe.utils.cint(terapkan):
			continue

		frappe.db.set_value(
			"Supplier Quotation", row.name, "custom_file_upload", row.url_file, update_modified=False
		)
		if row.url_sq:
			frappe.db.set_value(
				"FIle Penawaran",
				{"parent": row.name, "parenttype": "Supplier Quotation", "file_upload": row.url_sq},
				"file_upload",
				row.url_file,
				update_modified=False,
			)

	print(f"{len(baris)} Supplier Quotation {'dibetulkan' if frappe.utils.cint(terapkan) else 'akan dibetulkan (uji coba)'}")
	if frappe.utils.cint(terapkan):
		frappe.db.commit()
