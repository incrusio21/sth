import json
import os

import frappe
from frappe.utils import flt

DOCTYPE = "Pertanggungjawaban Perjalanan Dinas"

# akun Lebih Bayar (piutang karyawan) per company, dicari lewat nomor akun
NOMOR_AKUN_PIUTANG = "1132004"


def execute():
	"""Posting ulang jurnal PPD sumber SPD yang sudah submit.

	Jurnal lama mendebit biaya sebesar Jumlah Realisasi (bukan Jumlah Verifikasi HRD)
	dan tidak menjurnal selisih Lebih Bayar, sehingga GL tidak balance (contoh
	PPD-00011: debit 300.000, kredit 400.000). GL dan Payment Ledger milik PPD dihapus
	lalu dibuat ulang dengan get_gl_entries yang baru:
	- Dr biaya (Verifikasi HRD) / Cr Panjar (uang muka)
	- Lebih Bayar: Dr Debit To (Receivable), Kurang Bayar: Cr Credit To (Payable)

	Payment Ledger dari Payment Entry yang mereferensikan PPD tidak disentuh, jadi
	outstanding PPD dihitung ulang terhadap pembayaran yang sudah ada.
	"""
	sinkron_field_company()
	isi_default_akun_piutang()

	frappe.clear_cache(doctype=DOCTYPE)

	names = frappe.get_all(
		DOCTYPE,
		filters={"docstatus": 1, "sumber_pertanggungjawaban": ["!=", "PDO"]},
		pluck="name",
		order_by="posting_date, name",
	)

	for name in names:
		# satu PPD gagal (misal akun Expense Claim Type belum diatur) tidak menggagalkan migrate
		frappe.db.savepoint("repost_ppd")
		try:
			repost_ppd(name)
		except Exception as e:
			frappe.db.rollback(save_point="repost_ppd")
			print(f"{name}: gagal diposting ulang, dilewati: {e}")


def sinkron_field_company():
	# folder custom/ baru disinkronkan bench migrate sesudah semua patch
	from frappe.modules.utils import sync_customizations_for_doctype

	folder = frappe.get_app_path("sth", "hr_customize", "custom")
	with open(os.path.join(folder, "company.json")) as f:
		sync_customizations_for_doctype(json.load(f), folder)

	frappe.clear_cache(doctype="Company")


def akun_piutang(company):
	return frappe.db.get_value(
		"Account",
		{
			"company": company,
			"account_number": NOMOR_AKUN_PIUTANG,
			"is_group": 0,
			"account_type": "Receivable",
		},
		"name",
	)


def isi_default_akun_piutang():
	for company in frappe.get_all("Company", filters={"default_ppd_debit_account": ["is", "not set"]}, pluck="name"):
		akun = akun_piutang(company)
		if akun:
			frappe.db.set_value("Company", company, "default_ppd_debit_account", akun, update_modified=False)


def repost_ppd(name):
	doc = frappe.get_doc(DOCTYPE, name)

	# total & status dihitung ulang dari baris costings, seperti saat validate
	doc.set_status_selisih()

	if doc.status_selisih == "Lebih Bayar" and not doc.debit_to:
		doc.debit_to = frappe.get_cached_value("Company", doc.company, "default_ppd_debit_account") or akun_piutang(
			doc.company
		)
	elif doc.status_selisih == "Kurang Bayar" and not doc.credit_to:
		doc.credit_to = frappe.get_cached_value("Company", doc.company, "default_ppd_credit_account")

	if doc.status_selisih != "Tidak Ada Selisih" and not doc.get(doc._party_account_field):
		print(f"{name}: akun {doc._party_account_field} tidak ditemukan untuk {doc.company}, dilewati.")
		return

	lama = frappe.get_all(
		"GL Entry",
		filters={"voucher_type": DOCTYPE, "voucher_no": name, "is_cancelled": 0},
		fields=["sum(debit) as debit", "sum(credit) as credit"],
	)[0]

	for field in (
		"total_claimed_amount",
		"total_sanctioned_amount",
		"status_selisih",
		"total_selisih",
		"grand_total",
		"debit_to",
		"credit_to",
	):
		doc.db_set(field, doc.get(field), update_modified=False)

	frappe.db.delete("GL Entry", {"voucher_type": DOCTYPE, "voucher_no": name})
	frappe.db.delete("Payment Ledger Entry", {"voucher_type": DOCTYPE, "voucher_no": name})

	gl_entries = doc.get_gl_entries()
	if gl_entries:
		doc.make_gl_entry(gl_entries)

	baru_debit = sum(flt(d.debit) for d in gl_entries)
	print(
		f"{name}: {doc.status_selisih} {flt(doc.total_selisih)} | GL lama Dr {flt(lama.debit)} Cr {flt(lama.credit)}"
		f" -> baru Dr {baru_debit} Cr {sum(flt(d.credit) for d in gl_entries)}"
		f" | outstanding {frappe.db.get_value(DOCTYPE, name, 'outstanding_amount')}"
	)
