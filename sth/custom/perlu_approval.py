import json

import frappe
from frappe import _
from frappe.model.workflow import get_workflow, has_approval_access, is_transition_condition_satisfied

METHOD_NUMBER_CARD = "sth.custom.perlu_approval.get_jumlah_perlu_approval"
METHOD_CARD_KOMPARASI = "sth.custom.perlu_approval.get_jumlah_sq_perlu_komparasi"
FILTERS_CONFIG_NUMBER_CARD = json.dumps(
	[{"fieldname": "doctype", "label": "DocType", "fieldtype": "Link", "options": "DocType", "reqd": 1}]
)


def isi_document_type_number_card(doc, method=None):
	"""Hook validate Number Card. Frappe hanya menampilkan card ke user selain
	System Manager kalau user bisa membaca document_type card, juga untuk tipe
	Custom yang menyembunyikan field itu. Jadi disamakan dengan DocType di filter."""
	if doc.type != "Custom" or doc.method != METHOD_NUMBER_CARD:
		return

	if not doc.filters_config:
		doc.filters_config = FILTERS_CONFIG_NUMBER_CARD

	filters = frappe.parse_json(doc.filters_json) if doc.filters_json else None
	if not isinstance(filters, dict):
		# form card baru menyimpan "null"; render_filters_table frappe lalu
		# gagal membaca null["doctype"] dan tabel Set Filters tidak bisa diklik
		doc.filters_json = "{}"
		return

	doctype = filters.get("doctype")
	if doctype:
		doc.document_type = doctype


@frappe.whitelist()
def get_jumlah_perlu_approval(filters=None):
	"""Method Number Card tipe Custom. Filter card (filters_config) berisi
	`doctype`; klik card membuka list doctype itu berisi dokumen yang sama."""
	# card yang belum di-Set Filters mengirim filters kosong ("" / "null")
	filters = (frappe.parse_json(filters) if filters else None) or {}
	doctype = filters.get("doctype") if isinstance(filters, dict) else None
	if not doctype:
		frappe.throw(_("Filter DocType wajib diisi di Number Card"))

	names = get_dokumen_perlu_approval(doctype)
	return {
		"value": len(names),
		"fieldtype": "Int",
		# view ditulis eksplisit: rute dua bagian dialihkan frappe ke last_view
		# user (mis. Report) tanpa membawa route_options, filternya hilang
		"route": ["List", doctype, "List"],
		# list kosong tetap difilter supaya tidak membuka seluruh dokumen
		"route_options": {"name": ["in", names or [""]]},
	}


def get_transisi_approval(workflow, user):
	"""Transisi workflow yang boleh dijalankan role user, selain dari state awal."""
	roles = set(frappe.get_roles(user))
	state_awal = workflow.states[0].state if workflow.states else None
	return [
		t for t in workflow.transitions
		if t.allowed in roles and t.state != state_awal
	]


def get_dokumen_perlu_approval(doctype, user=None):
	"""Dokumen yang state-nya punya transisi untuk role user, selain transisi
	dari state awal workflow (Draft -> ajukan bukan approval). State dengan
	docstatus 1 (sudah submit) tidak dihitung."""
	user = user or frappe.session.user
	workflow = get_workflow(doctype)
	if not workflow:
		return []

	# doc_status di Workflow Document State bertipe Select, nilainya string
	state_draft = {s.state for s in workflow.states if frappe.utils.cint(s.doc_status) == 0}
	transisi = [t for t in get_transisi_approval(workflow, user) if t.state in state_draft]
	if not transisi:
		return []

	state_field = workflow.workflow_state_field
	# get_list menghormati user permission (company/unit) seperti list view
	docs = frappe.get_list(
		doctype,
		filters={state_field: ["in", list({t.state for t in transisi})], "docstatus": 0},
		fields=["name", "owner", state_field],
		order_by="modified desc",
		limit_page_length=0,
	)

	ada_kondisi = any(t.condition for t in transisi)
	hasil = []
	for d in docs:
		doc = frappe.get_doc(doctype, d.name) if ada_kondisi else d
		for t in transisi:
			if t.state != d.get(state_field) or not has_approval_access(user, d, t):
				continue
			if t.condition and not is_transition_condition_satisfied(t, doc):
				continue
			hasil.append(d.name)
			break

	return hasil


STATE_KOMPARASI = "Need To Compare"


@frappe.whitelist()
def get_jumlah_sq_perlu_komparasi(filters=None):
	"""Method Number Card tipe Custom: jumlah PR/SR yang punya Supplier Quotation
	Need To Compare (beberapa SQ dari satu PR/SR dihitung satu). Hanya untuk role
	yang memutuskannya di workflow; klik card membuka halaman komparasi."""
	if not boleh_putuskan_komparasi():
		frappe.throw(_("Tidak punya akses ke card ini"), frappe.PermissionError)

	return {
		"value": len(get_pr_sr_perlu_komparasi()),
		"fieldtype": "Int",
		"route": ["komparasi-penawaran-supplier"],
	}


def get_pr_sr_perlu_komparasi():
	"""PR/SR yang bisa dipilih di halaman komparasi. Syaratnya disamakan dengan
	filter PR/SR halaman itu (komparasi_pr_sr_query): SQ belum Expired, PR/SR
	sudah submit dan belum terpesan penuh."""
	# get_list menghormati user permission (company/unit)
	pr_sr = frappe.get_list(
		"Supplier Quotation",
		filters={
			"workflow_state": STATE_KOMPARASI,
			"docstatus": 0,
			"status": ["!=", "Expired"],
			"custom_material_request": ["is", "set"],
		},
		pluck="custom_material_request",
		limit_page_length=0,
	)
	if not pr_sr:
		return []

	return frappe.get_all(
		"Material Request",
		filters={"name": ["in", list(set(pr_sr))], "docstatus": 1, "per_ordered": ["<", 100]},
		pluck="name",
	)


def boleh_putuskan_komparasi(user=None):
	"""User punya role untuk transisi dari Need To Compare di workflow aktif."""
	user = user or frappe.session.user
	workflow = get_workflow("Supplier Quotation")
	if not workflow:
		return False

	return any(t.state == STATE_KOMPARASI for t in get_transisi_approval(workflow, user))


def has_permission_number_card(doc, ptype=None, user=None):
	"""Sembunyikan card komparasi dari selain pemutusnya, termasuk dari System
	Manager (Administrator tetap bisa). None = ikuti pengecekan bawaan Frappe;
	selain read tidak diubah supaya card bisa dibuat oleh System Manager."""
	if doc.get("method") != METHOD_CARD_KOMPARASI or ptype != "read":
		return None

	return None if boleh_putuskan_komparasi(user) else False
