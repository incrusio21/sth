"""Pembayaran THR lewat Payment Entry Internal Transfer, mengacu ke Transaksi THR.

Caranya sama dengan pembayaran Potongan di Payroll Entry: Payment Entry Internal
Transfer bertipe "Transaksi THR", tagihannya di tabel rincian_payroll, dan tiap
baris mendebit akun yang dikredit jurnal asalnya. Di sini akunnya cuma satu,
yaitu Credit To Transaksi THR.

Dulu THR dibayar sebagai Payment Entry Pay ke karyawan internal lewat tabel
references, dengan paid_to akun hutang default company - bukan Credit To-nya,
jadi hutang THR tidak pernah tertutup. Pembayaran jalur lama yang sudah
tersubmit tetap dihitung sebagai dibayar.
"""

import frappe
from frappe import _
from frappe.utils import flt

from sth.hr_customize.pembayaran_payroll import (
	DOCTYPE_RINCIAN,
	TABEL_RINCIAN,
	TOLERANSI,
	pasang_total_rincian,
)

TIPE_TRANSFER = "Transaksi THR"
TIPE_THR = "THR"


def party_thr(thr):
	"""Party yang dipakai jurnal Transaksi THR, cuma ada kalau akunnya berparty."""
	from sth.overrides.payroll_entry import tipe_akun_party

	if tipe_akun_party([thr.credit_to]):
		return "Employee", thr.employee
	return None, None


def tujuan_thr(thr):
	"""Rekening unit THR kalau dibayar unit lain (TML lewat TJHO), sama seperti gaji."""
	from sth.overrides.payroll_entry import rekening_unit_dibayar

	return rekening_unit_dibayar(thr.company, thr.unit) or frappe._dict()


def get_dibayar(thr, kecuali=None):
	"""Yang sudah dibayar Payment Entry tersubmit, jalur baru maupun lama."""
	baru = frappe.db.sql("""
		SELECT IFNULL(SUM(r.amount), 0)
		FROM `tab{0}` r
		JOIN `tabPayment Entry` pe ON pe.name = r.parent AND r.parenttype = 'Payment Entry'
		WHERE pe.no_transaksi_thr = %(thr)s
		  AND pe.payment_type = 'Internal Transfer'
		  AND pe.tipe_transfer = %(tipe_transfer)s
		  AND pe.docstatus = 1
		  AND pe.name != %(kecuali)s
	""".format(DOCTYPE_RINCIAN), {
		"thr": thr.name, "tipe_transfer": TIPE_TRANSFER, "kecuali": kecuali or "",
	})[0][0]

	lama = frappe.db.sql("""
		SELECT IFNULL(SUM(per.allocated_amount), 0)
		FROM `tabPayment Entry Reference` per
		JOIN `tabPayment Entry` pe ON pe.name = per.parent AND per.parenttype = 'Payment Entry'
		WHERE per.reference_doctype = 'Transaksi THR'
		  AND per.reference_name = %(thr)s
		  AND pe.docstatus = 1
		  AND pe.name != %(kecuali)s
	""", {"thr": thr.name, "kecuali": kecuali or ""})[0][0]

	return flt(flt(baru) + flt(lama), 2)


def get_tagihan(thr, kecuali=None):
	party_type, party = party_thr(thr)
	tujuan = tujuan_thr(thr)
	tagihan = flt(thr.grand_total, 2)
	dibayar = get_dibayar(thr, kecuali=kecuali)

	return frappe._dict({
		"tipe": TIPE_THR,
		"sub_tipe": "",
		"account": thr.credit_to,
		"party_type": party_type,
		"party": party,
		"npp": "",
		"bank": tujuan.get("bank") or "",
		"no_rekening": tujuan.get("bank_account_no") or "",
		"tagihan": tagihan,
		"dibayar": dibayar,
		"sisa": flt(tagihan - dibayar, 2),
	})


def ambil_thr(name, company=None):
	thr = frappe.get_doc("Transaksi THR", name)
	if thr.docstatus != 1:
		frappe.throw(_("Transaksi THR {0} belum di-submit").format(thr.name))
	if company and thr.company != company:
		frappe.throw(_("Transaksi THR {0} milik company {1}, bukan {2}").format(
			thr.name, thr.company, company
		))
	return thr


@frappe.whitelist()
def get_tagihan_thr(transaksi_thr, payment_entry=None):
	frappe.has_permission("Transaksi THR", "read", transaksi_thr, throw=True)

	from sth.overrides.payroll_entry import unit_pembayar_payroll

	thr = ambil_thr(transaksi_thr)
	return {
		"company": thr.company,
		"unit": unit_pembayar_payroll(thr.company, thr.unit) or thr.unit,
		"cost_center": thr.cost_center,
		"remarks": _("Pembayaran Transaksi THR: {0}").format(thr.name),
		"tagihan": [get_tagihan(thr, kecuali=payment_entry)],
	}


def bayar_thr(pe):
	return pe.get("payment_type") == "Internal Transfer" and pe.get("tipe_transfer") == TIPE_TRANSFER


def validate_pembayaran_thr(pe):
	"""Isi dan periksa tabel rincian_payroll Payment Entry bertipe Transaksi THR.

	Akun, party, dan tujuan transfer diambil ulang dari Transaksi THR, dan jumlahnya
	tidak boleh melewati sisa yang belum dibayar Payment Entry tersubmit lain.
	"""
	if not bayar_thr(pe):
		return

	if not pe.get("no_transaksi_thr"):
		frappe.throw(_("No Transaksi THR belum diisi"))

	rows = pe.get(TABEL_RINCIAN) or []
	if len(rows) != 1:
		frappe.throw(_("Rincian pembayaran Transaksi THR {0} harus satu baris").format(pe.no_transaksi_thr))

	thr = ambil_thr(pe.no_transaksi_thr, pe.company)
	t = get_tagihan(thr, kecuali=pe.name)
	row = rows[0]

	if flt(row.amount) <= 0:
		frappe.throw(_("Jumlah bayar THR harus lebih dari 0"))

	if flt(row.amount) > t.sisa + TOLERANSI:
		frappe.throw(_("Transaksi THR {0} dibayar {1}, padahal sisa tagihannya {2}").format(
			thr.name,
			frappe.format(row.amount, {"fieldtype": "Currency"}),
			frappe.format(t.sisa, {"fieldtype": "Currency"}),
		))

	for f in ("tipe", "sub_tipe", "account", "party_type", "party", "npp", "bank", "no_rekening",
		"tagihan", "sisa"):
		row.set(f, t[f])

	pe.no_payroll_entry = None
	pasang_total_rincian(pe, _("Transaksi THR"))


def update_outstanding_thr(pe):
	"""Samakan Outstanding Amount Transaksi THR sesudah Payment Entry submit atau cancel."""
	if not bayar_thr(pe) or not pe.get("no_transaksi_thr"):
		return

	thr = frappe.get_doc("Transaksi THR", pe.no_transaksi_thr)
	thr.db_set("outstanding_amount", get_tagihan(thr).sisa)
