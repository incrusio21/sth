"""Sisa yang masih bisa ditagih dari dokumen sumber ke invoice.

Pembelian: Purchase Receipt / BAPP -> Purchase Invoice.
Penjualan: Delivery Note / Sales Order -> Sales Invoice.

Bawaan ERPNext hanya menghitung invoice yang sudah submit, jadi dokumen yang sudah
ditarik ke invoice draft masih bisa ditarik lagi. Di sini invoice draft ikut dihitung
(semua kecuali yang dibatalkan)."""

import frappe
from frappe import _
from frappe.utils import flt

# source doctype -> child doctype, doctype invoice, field detail & parent di item invoice,
# field detail di item retur sumber, dan dasar hitungnya (qty atau amount)
SUMBER = {
	"Purchase Receipt": frappe._dict(
		child="Purchase Receipt Item", invoice="Purchase Invoice", detail="pr_detail",
		parent="purchase_receipt", retur_detail="purchase_receipt_item", dasar="qty",
	),
	"BAPP": frappe._dict(
		child="BAPP Item", invoice="Purchase Invoice", detail="bapp_detail",
		parent="bapp", retur_detail=None, dasar="qty",
	),
	"Delivery Note": frappe._dict(
		child="Delivery Note Item", invoice="Sales Invoice", detail="dn_detail",
		parent="delivery_note", retur_detail="dn_detail", dasar="qty",
	),
	"Sales Order": frappe._dict(
		child="Sales Order Item", invoice="Sales Invoice", detail="so_detail",
		parent="sales_order", retur_detail=None, dasar="amount",
	),
}


def nama_invoice_target(target_doc):
	"""Nama invoice yang sedang diisi (dari target_doc map_docs), supaya isinya sendiri
	tidak ikut dihitung sebagai sudah tertagih."""
	if not target_doc:
		return None
	if isinstance(target_doc, str):
		target_doc = frappe.parse_json(target_doc)
	name = target_doc.get("name") if hasattr(target_doc, "get") else getattr(target_doc, "name", None)
	if not name or str(name).startswith("new-"):
		return None
	return name


# nama lama, masih dipakai mapping pembelian
nama_pinv_target = nama_invoice_target


def get_qty_tertagih_map(detail_field, rate_map, exclude_invoice=None, invoice_doctype="Purchase Invoice"):
	"""{detail: qty tertagih} dari invoice draft + submit.

	Baris hasil Pecah Item (pecah_amount) membawa qty penuh baris asal, jadi yang
	dihitung amount-nya lalu dikonversi ke qty setara lewat rate dokumen sumber."""
	if not rate_map:
		return {}

	item_doctype = f"{invoice_doctype} Item"
	if frappe.db.has_column(item_doctype, "pecah_amount"):
		kolom = "SUM(IF(ii.pecah_amount, 0, ii.qty)) AS qty, SUM(IF(ii.pecah_amount, ii.amount, 0)) AS pecah_amount"
	else:
		kolom = "SUM(ii.qty) AS qty, 0 AS pecah_amount"

	rows = _tertagih(item_doctype, invoice_doctype, detail_field, kolom, list(rate_map), exclude_invoice)

	hasil = {}
	for r in rows:
		rate = flt(rate_map.get(r.detail))
		hasil[r.detail] = flt(flt(r.qty) + (flt(r.pecah_amount) / rate if rate else 0), 9)
	return hasil


def get_amount_tertagih_map(detail_field, details, exclude_invoice=None, invoice_doctype="Sales Invoice"):
	"""{detail: amount tertagih} dari invoice draft + submit."""
	if not details:
		return {}
	item_doctype = f"{invoice_doctype} Item"
	rows = _tertagih(item_doctype, invoice_doctype, detail_field, "SUM(ii.amount) AS amount", list(details), exclude_invoice)
	return {r.detail: flt(r.amount) for r in rows}


def _tertagih(item_doctype, invoice_doctype, detail_field, kolom, details, exclude_invoice):
	# Retur (credit/debit note) submit ikut dihitung dengan qty negatif, sama seperti ERPNext.
	return frappe.db.sql(
		f"""
		SELECT ii.`{detail_field}` AS detail, {kolom}
		FROM `tab{item_doctype}` ii
		INNER JOIN `tab{invoice_doctype}` inv ON inv.name = ii.parent
		WHERE ii.`{detail_field}` IN %(details)s
			AND (inv.docstatus = 1 OR (inv.docstatus = 0 AND inv.is_return = 0))
			AND inv.name != %(exclude)s
		GROUP BY ii.`{detail_field}`
		""",
		{"details": details, "exclude": exclude_invoice or ""},
		as_dict=True,
	)


def get_qty_retur_map(source_doctype, names):
	"""{detail sumber: qty diretur} dari dokumen retur (PR/DN retur) yang submit."""
	cfg = SUMBER[source_doctype]
	if not names or not cfg.retur_detail:
		return {}
	rows = frappe.db.sql(
		f"""
		SELECT ri.`{cfg.retur_detail}` AS detail, SUM(ABS(ri.qty)) AS qty
		FROM `tab{cfg.child}` ri
		INNER JOIN `tab{source_doctype}` r ON r.name = ri.parent
		WHERE r.docstatus = 1 AND r.is_return = 1 AND r.return_against IN %(names)s
		GROUP BY ri.`{cfg.retur_detail}`
		""",
		{"names": list(names)},
		as_dict=True,
	)
	return {r.detail: flt(r.qty) for r in rows}


FILTER_TERBUKA = {
	"Purchase Receipt": {"status": ["not in", ["Closed", "Completed", "Return Issued"]], "is_return": 0},
	"BAPP": {"status": ["not in", ["Closed", "Completed", "Return Issued"]]},
	"Delivery Note": {"status": ["not in", ["Stopped", "Closed", "Completed", "Return Issued"]], "is_return": 0},
	"Sales Order": {"status": ["not in", ["Closed", "On Hold", "Completed"]]},
}


@frappe.whitelist()
def get_dokumen_tanpa_sisa(source_doctype, company=None, exclude_invoice=None):
	"""Nama dokumen sumber terbuka yang seluruhnya sudah ditarik ke invoice (draft atau
	submit), untuk disembunyikan dari dialog Get Items From."""
	if source_doctype not in SUMBER:
		frappe.throw(_("Sumber {0} tidak didukung.").format(source_doctype))

	cfg = SUMBER[source_doctype]
	filters = {"docstatus": 1, **FILTER_TERBUKA[source_doctype]}
	if company:
		filters["company"] = company

	names = frappe.get_list(source_doctype, filters=filters, pluck="name", limit_page_length=0)
	if not names:
		return []

	if cfg.dasar == "amount":
		ada_sisa = _ada_sisa_amount(source_doctype, cfg, names, exclude_invoice)
	else:
		ada_sisa = _ada_sisa_qty(source_doctype, cfg, names, exclude_invoice)

	return [n for n in names if n not in ada_sisa]


def _ada_sisa_qty(source_doctype, cfg, names, exclude_invoice):
	fields = ["name", "parent", "qty", "rate"]
	bill_rejected = False
	if source_doctype == "Purchase Receipt":
		fields += ["received_qty", "rejected_qty"]
		bill_rejected = frappe.db.get_single_value(
			"Buying Settings", "bill_for_rejected_quantity_in_purchase_invoice"
		)

	items = frappe.get_all(cfg.child, filters={"parent": ["in", names]}, fields=fields)
	tertagih = get_qty_tertagih_map(cfg.detail, {d.name: d.rate for d in items}, exclude_invoice, cfg.invoice)
	retur = {} if bill_rejected else get_qty_retur_map(source_doctype, names)

	ada_sisa = set()
	for d in items:
		qty = flt(d.received_qty) if bill_rejected else flt(d.qty)
		sisa = qty - tertagih.get(d.name, 0)
		if retur.get(d.name):
			sisa -= max(retur[d.name] - flt(d.get("rejected_qty")), 0)
		if flt(sisa, 9) > 0:
			ada_sisa.add(d.parent)
	return ada_sisa


def _ada_sisa_amount(source_doctype, cfg, names, exclude_invoice):
	# Sales Order dengan item harga satuan (qty 0) selalu boleh ditarik, sama seperti mapping-nya.
	ada_sisa = set(
		frappe.get_all(source_doctype, filters={"name": ["in", names], "has_unit_price_items": 1}, pluck="name")
	)
	items = frappe.get_all(cfg.child, filters={"parent": ["in", names]}, fields=["name", "parent", "qty", "amount"])
	tertagih = get_amount_tertagih_map(cfg.detail, [d.name for d in items], exclude_invoice, cfg.invoice)

	for d in items:
		if not flt(d.qty):
			continue
		if not flt(d.amount) or abs(tertagih.get(d.name, 0)) < abs(flt(d.amount)):
			ada_sisa.add(d.parent)
	return ada_sisa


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
