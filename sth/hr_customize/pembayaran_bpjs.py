"""Pembayaran BPJS lewat Payment Entry yang mengacu ke Daftar BPJS.

Keputusan user (3 Des 2026): acuan pembayaran BPJS adalah Daftar BPJS, bukan
Payroll Entry. Satu Daftar BPJS = satu tagihan ke BPJS (satu NPP, satu periode),
padahal karyawannya bisa tersebar di beberapa Payroll Entry. Jadi Payment Entry
memilih Tipe Transfer "Daftar BPJS" lalu No Daftar BPJS, dan yang dibayar adalah
total Daftar BPJS itu: beban karyawan dan beban perusahaan, walaupun slip
gajinya belum semuanya disubmit.

Tiap baris mendebit akun yang dikredit accrual Payroll Entry untuk komponen yang
sama (lihat rincian_komponen di sth/accounting_sth/komponen_gaji.py): komponen
potongan memakai akun di tabel Accounts, komponen earning beban perusahaan
memakai Akun Potongan-nya. Kalau slipnya belum dijurnal, akun hutang itu bersaldo
debit sampai accrual Payroll Entry menyusul.

Baris dibayar memakai tabel rincian_payroll yang sama dengan pembayaran Payroll
Entry, jadi GL, rekening tujuan, dan tampilan form ikut jalur yang sudah ada.
Tagihan BPJS di pembayaran Payroll Entry ditutup supaya tidak terbayar dua kali.
"""

import frappe
from frappe import _
from frappe.utils import flt, get_link_to_form

from sth.hr_customize.pembayaran_payroll import (
	DOCTYPE_RINCIAN,
	TABEL_RINCIAN,
	TIPE_BPJS,
	TOLERANSI,
	kunci,
)

TIPE_TRANSFER = "Daftar BPJS"


def akun_komponen(company, komponen):
	"""Akun hutang tiap komponen: Akun Potongan untuk komponen earning, Account untuk potongan."""
	komponen = sorted({k for k in komponen if k})
	if not komponen:
		return {}

	rows = frappe.db.sql("""
		SELECT sc.name, sc.type, sca.account, sca.akun_potongan
		FROM `tabSalary Component` sc
		LEFT JOIN `tabSalary Component Account` sca
			ON sca.parent = sc.name AND sca.company = %(company)s
		WHERE sc.name IN %(komponen)s
	""", {"company": company, "komponen": tuple(komponen)}, as_dict=True)

	return {
		r.name: (r.akun_potongan if r.type == "Earning" else r.account)
		for r in rows
	}


def rincian_daftar(daftar):
	"""Satu baris per program per porsi (karyawan / perusahaan) yang tidak nol."""
	baris = []
	for d in daftar.set_up_bpjs_detail_table:
		for porsi in ("karyawan", "perusahaan"):
			amount = flt(d.get(f"beban_{porsi}"))
			if amount:
				baris.append(frappe._dict({
					"employee": d.employee,
					"program": d.program,
					"porsi": porsi,
					"salary_component": d.get(f"salary_component_{porsi}"),
					"amount": amount,
				}))

	akun = akun_komponen(daftar.pt, [b.salary_component for b in baris])
	kurang = set()
	for b in baris:
		b.account = akun.get(b.salary_component)
		if not b.account:
			kurang.add((b.salary_component or _("(kosong)"), b.program, b.porsi))

	if kurang:
		frappe.throw(
			_("Akun hutang BPJS belum bisa ditentukan untuk company {0}: {1}.<br><br>"
			  "Komponen potongan memakai kolom Account, komponen beban perusahaan (earning) "
			  "memakai kolom Akun Potongan di tabel Accounts Salary Component.").format(
				frappe.bold(daftar.pt),
				", ".join(f"{k} ({p}, {porsi})" for k, p, porsi in sorted(kurang)),
			),
			title=_("Akun Komponen Belum Diisi"),
		)

	return baris


def supplier_bpjs(daftar):
	"""Supplier untuk akun hutang bertipe Payable.

	Harus sama dengan party accrual-nya, yaitu Supplier Potongan Payroll Entry
	yang menjurnal slip-slip daftar ini. Kalau slipnya belum ada, dipakai
	Supplier Potongan Payroll Entry terakhir company yang sama.
	"""
	supplier = frappe.db.sql("""
		SELECT pe.supplier_potongan, COUNT(*) AS jumlah
		FROM `tabEmployee Payment Log` epl
		JOIN `tabSalary Slip` ss ON ss.name = epl.salary_slip AND ss.docstatus = 1
		JOIN `tabPayroll Entry` pe ON pe.name = ss.payroll_entry
		WHERE epl.voucher_type = 'Daftar BPJS'
		  AND epl.voucher_no = %s
		  AND IFNULL(pe.supplier_potongan, '') != ''
		GROUP BY pe.supplier_potongan
		ORDER BY jumlah DESC
		LIMIT 1
	""", daftar.name)
	if supplier:
		return supplier[0][0]

	supplier = frappe.get_all(
		"Payroll Entry",
		filters={"company": daftar.pt, "docstatus": 1, "supplier_potongan": ("is", "set")},
		pluck="supplier_potongan",
		order_by="posting_date desc, creation desc",
		limit=1,
	)
	return supplier[0] if supplier else None


def party_per_akun(daftar, accounts):
	from sth.overrides.payroll_entry import tipe_akun_party

	payable = [a for a, tipe in tipe_akun_party(accounts).items() if tipe == "Payable"]
	if not payable:
		return {}

	supplier = supplier_bpjs(daftar)
	if not supplier:
		frappe.throw(
			_("Akun {0} bertipe Payable sehingga wajib punya party, tapi belum ada Payroll Entry "
			  "company {1} yang Supplier Potongan-nya terisi.").format(", ".join(payable), daftar.pt),
			title=_("Supplier Potongan Belum Ada"),
		)

	return {a: ("Supplier", supplier) for a in payable}


def get_dibayar(daftar, kecuali=None):
	"""Yang sudah dibayar Payment Entry Daftar BPJS tersubmit, per tipe, sub tipe, dan akun."""
	return {
		kunci(r): flt(r.amount)
		for r in frappe.db.sql("""
			SELECT r.tipe, IFNULL(r.sub_tipe, '') AS sub_tipe, r.account, SUM(r.amount) AS amount
			FROM `tab{0}` r
			JOIN `tabPayment Entry` pe ON pe.name = r.parent
			WHERE pe.no_daftar_bpjs = %(daftar)s
			  AND pe.tipe_transfer = %(tipe_transfer)s
			  AND pe.docstatus = 1
			  AND pe.name != %(kecuali)s
			  AND r.parenttype = 'Payment Entry'
			GROUP BY r.tipe, IFNULL(r.sub_tipe, ''), r.account
		""".format(DOCTYPE_RINCIAN), {
			"daftar": daftar.name,
			"tipe_transfer": TIPE_TRANSFER,
			"kecuali": kecuali or "",
		}, as_dict=True)
	}


def pembayaran_lama(daftar):
	"""Pembayaran daftar ini lewat jalur sebelumnya, supaya tidak dibayar dua kali.

	- Payment Entry yang mereferensi dokumen BPJS TK / KES daftar ini.
	- Payment Entry Payroll Entry yang membayar tagihan BPJS jenis yang sama untuk
	  Payroll Entry yang memuat slip daftar ini. Tagihan itu dijumlah per Payroll
	  Entry, jadi tidak bisa dipilah per daftar; cukup ditunjukkan.
	"""
	dokumen_bpjs = frappe.get_all(
		daftar.jenis_bpjs, filters={"no_daftar_bpjs": daftar.name, "docstatus": 1}, pluck="name"
	)

	hasil = []
	if dokumen_bpjs:
		hasil += frappe.db.sql("""
			SELECT DISTINCT pe.name
			FROM `tabPayment Entry Reference` per
			JOIN `tabPayment Entry` pe ON pe.name = per.parent
			WHERE pe.docstatus = 1
			  AND per.reference_doctype = %(doctype)s
			  AND per.reference_name IN %(dokumen)s
		""", {"doctype": daftar.jenis_bpjs, "dokumen": tuple(dokumen_bpjs)}, pluck=True)

	hasil += frappe.db.sql("""
		SELECT DISTINCT pe.name
		FROM `tabPayment Entry` pe
		JOIN `tab{0}` r ON r.parent = pe.name AND r.parenttype = 'Payment Entry'
		WHERE pe.docstatus = 1
		  AND pe.tipe_transfer = 'Payroll Entry'
		  AND r.tipe = %(tipe)s
		  AND r.sub_tipe = %(sub_tipe)s
		  AND pe.no_payroll_entry IN (
			SELECT ss.payroll_entry
			FROM `tabEmployee Payment Log` epl
			JOIN `tabSalary Slip` ss ON ss.name = epl.salary_slip AND ss.docstatus = 1
			WHERE epl.voucher_type = 'Daftar BPJS' AND epl.voucher_no = %(daftar)s
		  )
	""".format(DOCTYPE_RINCIAN), {
		"tipe": TIPE_BPJS,
		"sub_tipe": daftar.jenis_bpjs,
		"daftar": daftar.name,
	}, pluck=True)

	return sorted(set(hasil))


def get_tagihan(daftar, kecuali=None):
	"""Tagihan Daftar BPJS per akun beserta yang sudah dibayar dan sisanya."""
	if isinstance(daftar, str):
		daftar = frappe.get_doc("Daftar BPJS", daftar)

	tagihan = {}
	for b in rincian_daftar(daftar):
		row = tagihan.setdefault(b.account, frappe._dict({
			"tipe": TIPE_BPJS,
			"sub_tipe": daftar.jenis_bpjs,
			"account": b.account,
			"tagihan": 0,
			"karyawan": set(),
			"npp": (daftar.npp__no_bu or "").strip(),
			"bank": (daftar.bank or "").strip(),
			"no_rekening": (daftar.no_rekening_tujuan or "").strip(),
		}))
		row.tagihan += b.amount
		row.karyawan.add(b.employee)

	party = party_per_akun(daftar, list(tagihan))
	dibayar = get_dibayar(daftar, kecuali=kecuali)

	hasil = []
	for row in tagihan.values():
		row.tagihan = flt(row.tagihan, 2)
		row.karyawan = len(row.karyawan)
		row.party_type, row.party = party.get(row.account, (None, None))
		row.dibayar = flt(dibayar.pop(kunci(row), 0), 2)
		row.sisa = flt(row.tagihan - row.dibayar, 2)
		hasil.append(row)

	return sorted(hasil, key=lambda d: d.account)


def ambil_daftar(name, company=None):
	daftar = frappe.get_doc("Daftar BPJS", name)
	if daftar.docstatus != 1:
		frappe.throw(_("Daftar BPJS {0} belum di-submit").format(daftar.name))
	if company and daftar.pt != company:
		frappe.throw(_("Daftar BPJS {0} milik company {1}, bukan {2}").format(daftar.name, daftar.pt, company))
	return daftar


@frappe.whitelist()
def get_tagihan_daftar_bpjs(daftar_bpjs, payment_entry=None):
	frappe.has_permission("Daftar BPJS", "read", daftar_bpjs, throw=True)

	daftar = ambil_daftar(daftar_bpjs)
	return {
		"company": daftar.pt,
		"unit": daftar.unit,
		"jenis_bpjs": daftar.jenis_bpjs,
		"tagihan": get_tagihan(daftar, kecuali=payment_entry),
		"pembayaran_lama": pembayaran_lama(daftar),
	}


def validate_pembayaran_daftar_bpjs(pe):
	"""Isi dan periksa tabel rincian_payroll Payment Entry bertipe Daftar BPJS.

	Akun, party, dan tujuan transfer diambil ulang dari Daftar BPJS, dan jumlahnya
	tidak boleh melewati sisa yang belum dibayar Payment Entry tersubmit lain.
	"""
	if pe.get("payment_type") != "Internal Transfer" or pe.get("tipe_transfer") != TIPE_TRANSFER:
		return

	if not pe.get("no_daftar_bpjs"):
		frappe.throw(_("No Daftar BPJS belum diisi"))

	rows = pe.get(TABEL_RINCIAN) or []
	if not rows:
		frappe.throw(_("Rincian pembayaran Daftar BPJS {0} masih kosong").format(pe.no_daftar_bpjs))

	daftar = ambil_daftar(pe.no_daftar_bpjs, pe.company)

	if lama := pembayaran_lama(daftar):
		frappe.throw(
			_("Daftar BPJS {0} sudah dibayar lewat {1}. Cancel dulu pembayaran itu kalau memang mau "
			  "dibayar ulang dari Daftar BPJS.").format(
				daftar.name, ", ".join(get_link_to_form("Payment Entry", d) for d in lama)
			),
			title=_("Sudah Pernah Dibayar"),
		)

	pe.no_payroll_entry = None
	tagihan = {kunci(d): d for d in get_tagihan(daftar, kecuali=pe.name)}

	terpakai = {}
	for row in rows:
		label = _("Baris {0} ({1})").format(row.idx, row.account)
		row.tipe = TIPE_BPJS
		row.sub_tipe = daftar.jenis_bpjs
		t = tagihan.get(kunci(row))
		if not t:
			frappe.throw(_("{0}: tidak ada di tagihan Daftar BPJS {1}").format(label, daftar.name))

		if flt(row.amount) <= 0:
			frappe.throw(_("{0}: jumlah bayar harus lebih dari 0").format(label))

		row.party_type = t.party_type
		row.party = t.party
		row.npp = t.npp
		row.bank = t.bank
		row.no_rekening = t.no_rekening
		row.tagihan = t.tagihan
		row.sisa = t.sisa

		terpakai[kunci(row)] = terpakai.get(kunci(row), 0) + flt(row.amount)
		if terpakai[kunci(row)] > t.sisa + TOLERANSI:
			frappe.throw(_("{0}: dibayar {1}, padahal sisa tagihannya {2}").format(
				label,
				frappe.format(terpakai[kunci(row)], {"fieldtype": "Currency"}),
				frappe.format(t.sisa, {"fieldtype": "Currency"}),
			))

	# Sama dengan pembayaran Payroll Entry: bank cuma mengkredit jumlah rincian,
	# baris deduction (termasuk selisih kurs yang lahir dari JS ERPNext) tidak dipakai.
	pe.set("deductions", [d for d in pe.get("deductions") or [] if not d.is_exchange_gain_loss])
	if pe.deductions:
		frappe.throw(_("Deduction tidak dipakai untuk pembayaran Daftar BPJS; hapus barisnya dulu"))

	total = flt(sum(flt(d.amount) for d in rows), pe.precision("paid_amount"))
	pe.difference_amount = 0
	pe.unallocated_amount = 0
	pe.paid_to = rows[0].account
	pe.paid_amount = pe.received_amount = total
	pe.base_paid_amount = flt(total * flt(pe.source_exchange_rate or 1), pe.precision("base_paid_amount"))
	pe.base_received_amount = flt(total * flt(pe.target_exchange_rate or 1), pe.precision("base_received_amount"))
