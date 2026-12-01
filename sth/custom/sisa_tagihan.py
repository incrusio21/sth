"""Sisa qty yang masih bisa ditagih ke Purchase Invoice dari Purchase Receipt / BAPP.

Bawaan ERPNext hanya menghitung PINV yang sudah submit, jadi dokumen yang sudah
ditarik ke PINV draft masih bisa ditarik lagi. Di sini PINV draft ikut dihitung
(semua kecuali yang dibatalkan)."""

import frappe
from frappe import _
from frappe.utils import flt

# source doctype -> (child doctype, field detail di PINV Item, field parent di PINV Item)
SUMBER = {
	"Purchase Receipt": ("Purchase Receipt Item", "pr_detail", "purchase_receipt"),
	"BAPP": ("BAPP Item", "bapp_detail", "bapp"),
}


def nama_pinv_target(target_doc):
	"""Nama PINV yang sedang diisi (dari target_doc map_docs), supaya isinya sendiri
	tidak ikut dihitung sebagai sudah tertagih."""
	if not target_doc:
		return None
	if isinstance(target_doc, str):
		target_doc = frappe.parse_json(target_doc)
	name = target_doc.get("name") if hasattr(target_doc, "get") else getattr(target_doc, "name", None)
	if not name or str(name).startswith("new-"):
		return None
	return name


def get_qty_tertagih_map(detail_field, rate_map, exclude_invoice=None):
	"""{detail: qty tertagih} dari PINV draft + submit.

	Baris hasil Pecah Item (pecah_amount) membawa qty penuh baris asal, jadi yang
	dihitung amount-nya lalu dikonversi ke qty setara lewat rate dokumen sumber."""
	if not rate_map:
		return {}

	if frappe.db.has_column("Purchase Invoice Item", "pecah_amount"):
		kolom = "SUM(IF(pii.pecah_amount, 0, pii.qty)) AS qty, SUM(IF(pii.pecah_amount, pii.amount, 0)) AS pecah_amount"
	else:
		kolom = "SUM(pii.qty) AS qty, 0 AS pecah_amount"

	rows = frappe.db.sql(
		f"""
		SELECT pii.`{detail_field}` AS detail, {kolom}
		FROM `tabPurchase Invoice Item` pii
		INNER JOIN `tabPurchase Invoice` pi ON pi.name = pii.parent
		WHERE pii.`{detail_field}` IN %(details)s
			AND pi.docstatus < 2
			AND pi.is_return = 0
			AND pi.name != %(exclude)s
		GROUP BY pii.`{detail_field}`
		""",
		{"details": list(rate_map), "exclude": exclude_invoice or ""},
		as_dict=True,
	)

	hasil = {}
	for r in rows:
		rate = flt(rate_map.get(r.detail))
		hasil[r.detail] = flt(flt(r.qty) + (flt(r.pecah_amount) / rate if rate else 0), 9)
	return hasil


def get_qty_retur_map(pr_names):
	"""{pr_detail: qty diretur} dari Purchase Receipt retur yang submit."""
	if not pr_names:
		return {}
	rows = frappe.db.sql(
		"""
		SELECT pri.purchase_receipt_item AS detail, SUM(ABS(pri.qty)) AS qty
		FROM `tabPurchase Receipt Item` pri
		INNER JOIN `tabPurchase Receipt` pr ON pr.name = pri.parent
		WHERE pr.docstatus = 1 AND pr.is_return = 1 AND pr.return_against IN %(names)s
		GROUP BY pri.purchase_receipt_item
		""",
		{"names": list(pr_names)},
		as_dict=True,
	)
	return {r.detail: flt(r.qty) for r in rows}


@frappe.whitelist()
def get_dokumen_tanpa_sisa(source_doctype, company=None, exclude_invoice=None):
	"""Nama Purchase Receipt / BAPP terbuka yang seluruh qty-nya sudah ditarik ke
	PINV (draft atau submit), untuk disembunyikan dari dialog Get Items From."""
	if source_doctype not in SUMBER:
		frappe.throw(_("Sumber {0} tidak didukung.").format(source_doctype))

	child_doctype, detail_field, _parent_field = SUMBER[source_doctype]
	filters = {
		"docstatus": 1,
		"status": ["not in", ["Closed", "Completed", "Return Issued"]],
	}
	if company:
		filters["company"] = company
	if source_doctype == "Purchase Receipt":
		filters["is_return"] = 0

	names = frappe.get_list(source_doctype, filters=filters, pluck="name", limit_page_length=0)
	if not names:
		return []

	fields = ["name", "parent", "qty", "rate"]
	bill_rejected = False
	if source_doctype == "Purchase Receipt":
		fields += ["received_qty", "rejected_qty"]
		bill_rejected = frappe.db.get_single_value(
			"Buying Settings", "bill_for_rejected_quantity_in_purchase_invoice"
		)

	items = frappe.get_all(child_doctype, filters={"parent": ["in", names]}, fields=fields)
	tertagih = get_qty_tertagih_map(detail_field, {d.name: d.rate for d in items}, exclude_invoice)
	retur = get_qty_retur_map(names) if source_doctype == "Purchase Receipt" and not bill_rejected else {}

	ada_sisa = set()
	for d in items:
		qty = flt(d.received_qty) if bill_rejected else flt(d.qty)
		sisa = qty - tertagih.get(d.name, 0)
		if retur.get(d.name):
			sisa -= max(retur[d.name] - flt(d.get("rejected_qty")), 0)
		if flt(sisa, 9) > 0:
			ada_sisa.add(d.parent)

	return [n for n in names if n not in ada_sisa]


def validate_qty_against_bapp(doc, method=None):
	"""Total qty yang ditagih (PINV draft + submit) tidak boleh melebihi qty BAPP."""
	if doc.get("is_return"):
		return

	baris = {}
	for item in doc.items:
		if not item.get("bapp_detail"):
			continue
		r = baris.setdefault(item.bapp_detail, {"qty": 0.0, "pecah_amount": 0.0, "item": item})
		if item.get("pecah_amount"):
			r["pecah_amount"] += flt(item.amount)
		else:
			r["qty"] += flt(item.qty)

	if not baris:
		return

	sumber = {
		d.name: d
		for d in frappe.get_all(
			"BAPP Item", filters={"name": ["in", list(baris)]}, fields=["name", "parent", "qty", "rate"]
		)
	}
	tertagih = get_qty_tertagih_map("bapp_detail", {k: v.rate for k, v in sumber.items()}, doc.name)

	errors = []
	for detail, r in baris.items():
		src = sumber.get(detail)
		if not src:
			continue
		qty_ini = r["qty"] + (r["pecah_amount"] / flt(src.rate) if flt(src.rate) else 0)
		sebelumnya = tertagih.get(detail, 0)
		if flt(sebelumnya + qty_ini, 6) > flt(src.qty, 6):
			errors.append(
				_(
					"Row {0}: Item <b>{1}</b> — qty yang ditagih (<b>{2}</b>) melebihi sisa BAPP "
					"<b>{3}</b> (<b>{4}</b> dari qty {5}, sudah ditarik ke PINV lain {6})."
				).format(
					r["item"].idx,
					r["item"].item_name or r["item"].item_code,
					flt(qty_ini, 6),
					src.parent,
					flt(flt(src.qty) - sebelumnya, 6),
					flt(src.qty, 6),
					flt(sebelumnya, 6),
				)
			)

	if errors:
		frappe.throw("<br><br>".join(errors), title=_("Qty Melebihi Sisa BAPP"))
