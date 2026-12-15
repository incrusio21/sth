"""Pembayaran THR dan Bonus lewat Payment Entry Internal Transfer.

Caranya sama dengan pembayaran Potongan di Payroll Entry: Payment Entry Internal
Transfer bertipe "Transaksi THR" atau "Transaksi Bonus", tagihannya di tabel
rincian_payroll, dan barisnya mendebit akun yang dikredit jurnal asalnya. Di sini
akunnya cuma satu, yaitu Credit To dokumen itu.

Dulu keduanya dibayar sebagai Payment Entry Pay ke karyawan internal lewat tabel
references, dengan paid_to akun hutang default company - bukan Credit To-nya,
jadi hutangnya bisa tidak tertutup. Pembayaran jalur lama yang sudah tersubmit
tetap dihitung sebagai dibayar.
"""

import frappe
from frappe import _
from frappe.utils import flt

from sth.hr_customize.pembayaran_payroll import (
	DOCTYPE_RINCIAN,
	FIELD_TUNJANGAN,
	TABEL_RINCIAN,
	TOLERANSI,
	dokumen_tunjangan,
	pasang_total_rincian,
)

# Isi kolom Tipe di tabel rincian
TIPE_RINCIAN = {"Transaksi THR": "THR", "Transaksi Bonus": "Bonus"}


def party_tunjangan(doc):
	"""Party yang dipakai jurnal dokumennya, cuma ada kalau akunnya berparty."""
	from sth.overrides.payroll_entry import tipe_akun_party

	if tipe_akun_party([doc.credit_to]):
		return "Employee", doc.employee
	return None, None


def tujuan_tunjangan(doc):
	"""Rekening unit dokumen kalau dibayar unit lain (TML lewat TJHO), sama seperti gaji."""
	from sth.overrides.payroll_entry import rekening_unit_dibayar

	return rekening_unit_dibayar(doc.company, doc.unit) or frappe._dict()


def get_dibayar(doc, kecuali=None):
	"""Yang sudah dibayar Payment Entry tersubmit, jalur baru maupun lama."""
	nilai = {"doctype": doc.doctype, "name": doc.name, "kecuali": kecuali or ""}

	baru = frappe.db.sql("""
		SELECT IFNULL(SUM(r.amount), 0)
		FROM `tab{0}` r
		JOIN `tabPayment Entry` pe ON pe.name = r.parent AND r.parenttype = 'Payment Entry'
		WHERE pe.`{1}` = %(name)s
		  AND pe.payment_type = 'Internal Transfer'
		  AND pe.tipe_transfer = %(doctype)s
		  AND pe.docstatus = 1
		  AND pe.name != %(kecuali)s
	""".format(DOCTYPE_RINCIAN, FIELD_TUNJANGAN[doc.doctype]), nilai)[0][0]

	lama = frappe.db.sql("""
		SELECT IFNULL(SUM(per.allocated_amount), 0)
		FROM `tabPayment Entry Reference` per
		JOIN `tabPayment Entry` pe ON pe.name = per.parent AND per.parenttype = 'Payment Entry'
		WHERE per.reference_doctype = %(doctype)s
		  AND per.reference_name = %(name)s
		  AND pe.docstatus = 1
		  AND pe.name != %(kecuali)s
	""", nilai)[0][0]

	return flt(flt(baru) + flt(lama), 2)


def get_tagihan(doc, kecuali=None):
	party_type, party = party_tunjangan(doc)
	tujuan = tujuan_tunjangan(doc)
	tagihan = flt(doc.grand_total, 2)
	dibayar = get_dibayar(doc, kecuali=kecuali)

	return frappe._dict({
		"tipe": TIPE_RINCIAN[doc.doctype],
		"sub_tipe": "",
		"account": doc.credit_to,
		"party_type": party_type,
		"party": party,
		"npp": "",
		"bank": tujuan.get("bank") or "",
		"no_rekening": tujuan.get("bank_account_no") or "",
		"tagihan": tagihan,
		"dibayar": dibayar,
		"sisa": flt(tagihan - dibayar, 2),
	})


def ambil_dokumen(doctype, name, company=None):
	doc = frappe.get_doc(doctype, name)
	if doc.docstatus != 1:
		frappe.throw(_("{0} {1} belum di-submit").format(doctype, name))
	if company and doc.company != company:
		frappe.throw(_("{0} {1} milik company {2}, bukan {3}").format(doctype, name, doc.company, company))
	return doc


@frappe.whitelist()
def get_tagihan_tunjangan(doctype, name, payment_entry=None):
	if doctype not in FIELD_TUNJANGAN:
		frappe.throw(_("{0} tidak dibayar lewat Tipe Transfer ini").format(doctype))

	frappe.has_permission(doctype, "read", name, throw=True)

	from sth.overrides.payroll_entry import unit_pembayar_payroll

	doc = ambil_dokumen(doctype, name)
	return {
		"company": doc.company,
		"unit": unit_pembayar_payroll(doc.company, doc.unit) or doc.unit,
		"cost_center": doc.cost_center,
		"remarks": _("Pembayaran {0}: {1}").format(doctype, name),
		"tagihan": [get_tagihan(doc, kecuali=payment_entry)],
	}


def bayar_tunjangan(pe):
	return pe.get("payment_type") == "Internal Transfer" and pe.get("tipe_transfer") in FIELD_TUNJANGAN


def validate_pembayaran_tunjangan(pe):
	"""Isi dan periksa tabel rincian_payroll Payment Entry THR dan Bonus.

	Akun, party, dan tujuan transfer diambil ulang dari dokumennya, dan jumlahnya
	tidak boleh melewati sisa yang belum dibayar Payment Entry tersubmit lain.
	"""
	if not bayar_tunjangan(pe):
		return

	doctype, name = pe.tipe_transfer, dokumen_tunjangan(pe)
	if not name:
		frappe.throw(_("No {0} belum diisi").format(doctype))

	rows = pe.get(TABEL_RINCIAN) or []
	if len(rows) != 1:
		frappe.throw(_("Rincian pembayaran {0} {1} harus satu baris").format(doctype, name))

	t = get_tagihan(ambil_dokumen(doctype, name, pe.company), kecuali=pe.name)
	row = rows[0]

	if flt(row.amount) <= 0:
		frappe.throw(_("Jumlah bayar {0} harus lebih dari 0").format(doctype))

	if flt(row.amount) > t.sisa + TOLERANSI:
		frappe.throw(_("{0} {1} dibayar {2}, padahal sisa tagihannya {3}").format(
			doctype,
			name,
			frappe.format(row.amount, {"fieldtype": "Currency"}),
			frappe.format(t.sisa, {"fieldtype": "Currency"}),
		))

	for f in ("tipe", "sub_tipe", "account", "party_type", "party", "npp", "bank", "no_rekening",
		"tagihan", "sisa"):
		row.set(f, t[f])

	pe.no_payroll_entry = None
	pasang_total_rincian(pe, doctype)


def update_outstanding_tunjangan(pe):
	"""Samakan Outstanding Amount dokumennya sesudah Payment Entry submit atau cancel."""
	if not bayar_tunjangan(pe) or not dokumen_tunjangan(pe):
		return

	doc = frappe.get_doc(pe.tipe_transfer, dokumen_tunjangan(pe))
	doc.db_set("outstanding_amount", get_tagihan(doc).sisa)
