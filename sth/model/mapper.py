# Copyright (c) 2025, DAS and Contributors
# License: MIT. See LICENSE
import json
import frappe

@frappe.whitelist()
def map_docs(method, source_names, target_doc, args=None):
	'''Returns the mapped document calling the given mapper method
	with each of the given source docs on the target doc

	:param args: Args as string to pass to the mapper method
	E.g. args: "{ 'supplier': 'XYZ' }"'''

	for hook in reversed(frappe.get_hooks("override_whitelisted_methods", {}).get(method, [])):
		# override using the first hook
		method = hook
		break
	
	method = frappe.get_attr(method)
	if method not in frappe.whitelisted:
		raise frappe.PermissionError

	from sth.custom.sisa_tagihan import batasi_ke_sisa, nama_invoice_target

	# nama dokumen yang sedang diisi; isinya sendiri tidak dihitung sebagai sudah ditarik
	exclude = nama_invoice_target(target_doc)

	for src in json.loads(source_names):
		_args = (src, target_doc, json.loads(args)) if args else (src, target_doc)
		target_doc = method(*_args)

	# hanya boleh menarik sisa yang belum ditarik ke dokumen lain (draft atau submit)
	return batasi_ke_sisa(target_doc, exclude)


@frappe.whitelist()
def make_mapped_doc(method, source_name, selected_children=None, args=None):
	"""frappe.model.mapper.make_mapped_doc (tombol Create di dokumen sumber), ditambah
	pembatasan qty ke sisa seperti map_docs."""
	from frappe.model.mapper import make_mapped_doc as _make_mapped_doc
	from sth.custom.sisa_tagihan import batasi_ke_sisa

	return batasi_ke_sisa(_make_mapped_doc(method, source_name, selected_children, args))
