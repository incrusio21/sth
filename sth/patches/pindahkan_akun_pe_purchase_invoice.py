import frappe
from erpnext.accounts.utils import update_voucher_outstanding

from sth.patches.koreksi_akun_persediaan_purchase_receipt import accounting_period_tertutup

DOCTYPE = "Payment Entry"


def execute(payment_entry=None, company=None, terapkan=0):
	"""Pindahkan paid_to Payment Entry ke akun hutang Purchase Invoice yang dibayarnya.

	Form Payment Entry mengisi paid_to dengan akun hutang default supplier
	(mis. 2111091 - HUTANG INVOICE - PEMASOK), padahal invoice BAPP/Proposal
	berhutang di akun Proposal Type (mis. 2111092 - HUTANG INVOICE - KONTRAKTOR).
	Payment Ledger dihitung per akun, jadi invoice-nya tidak pernah lunas dan di
	akun default menggantung debit tanpa tagihan. Sejak d3a44744 paid_to
	dipasang di validate; patch ini untuk PE yang terlanjur submit.

	Yang dipindah, semuanya cuma ganti akun - nilai debit dan kredit tidak
	bergerak:

	    - paid_to Payment Entry
	    - baris GL Entry dan Payment Ledger Entry PE itu di akun lama, serta
	      kolom against yang menyebut akun lama
	    - outstanding dan status invoice dihitung ulang dari Payment Ledger

	Yang dilewati dan cuma dicetak:

	    - PE yang referensinya bukan semuanya Purchase Invoice
	    - PE yang Purchase Invoice-nya punya credit_to berbeda-beda
	    - PE yang tanggalnya masuk Accounting Period yang sudah disubmit

	    bench --site <site> execute sth.patches.pindahkan_akun_pe_purchase_invoice.execute \\
	        --kwargs "{'payment_entry': 'ACC-PAY-2026-00391'}"
	    bench --site <site> execute sth.patches.pindahkan_akun_pe_purchase_invoice.execute \\
	        --kwargs "{'payment_entry': 'ACC-PAY-2026-00391', 'terapkan': 1}"

	Tanpa payment_entry, semua PE submit yang salah akun dicari (bisa dibatasi
	company). Default-nya uji coba: mencetak rencana per dokumen tanpa menulis.
	"""
	if isinstance(payment_entry, str):
		payment_entry = [payment_entry]

	daftar = payment_entry or cari_payment_entry(company)
	if not daftar:
		print("Akun Payment Entry Purchase Invoice: tidak ada dokumen yang diproses")
		return

	berhasil, dilewati = [], []
	for nama in daftar:
		ok, pesan = _proses_satu(nama, terapkan)
		if ok:
			berhasil.append((nama, pesan))
		elif pesan:
			dilewati.append((nama, pesan))

	judul = "HASIL" if terapkan else "RENCANA (uji coba)"
	print(f"\n=== Akun Payment Entry ke akun hutang Purchase Invoice - {judul} ===")
	for nama, pesan in berhasil:
		print(f"  {nama}: {pesan}")
	print(f"\n{len(berhasil)} dokumen {'dipindah' if terapkan else 'akan dipindah'}")
	if dilewati:
		print(f"\nDilewati ({len(dilewati)}):")
		for nama, pesan in dilewati:
			print(f"  {nama}: {pesan}")
	if berhasil and not terapkan:
		print("\nJalankan lagi dengan --kwargs \"{..., 'terapkan': 1}\" untuk menulis.")


def cari_payment_entry(company=None):
	"""PE Pay ke Supplier yang paid_to-nya beda dari credit_to Purchase Invoice di referensinya."""
	kondisi = "and pe.company = %(company)s" if company else ""
	return frappe.db.sql_list(
		f"""
		select distinct pe.name
		from `tabPayment Entry` pe
		join `tabPayment Entry Reference` ref
		  on ref.parent = pe.name and ref.parenttype = 'Payment Entry'
		 and ref.reference_doctype = 'Purchase Invoice'
		join `tabPurchase Invoice` pi on pi.name = ref.reference_name
		where pe.docstatus = 1 and pe.payment_type = 'Pay' and pe.party_type = 'Supplier'
		  and pi.credit_to != pe.paid_to {kondisi}
		order by pe.posting_date, pe.name
		""",
		{"company": company},
	)


def _proses_satu(nama, terapkan):
	"""(berhasil, pesan). Pesan kosong berarti sudah benar, tidak perlu dicetak."""
	pe = frappe.db.get_value(
		DOCTYPE,
		nama,
		["name", "docstatus", "company", "posting_date", "payment_type", "party_type", "party", "paid_to"],
		as_dict=True,
	)
	if not pe:
		return False, "dokumen tidak ada"
	if pe.docstatus != 1:
		return False, "bukan dokumen submit"
	if pe.payment_type != "Pay" or pe.party_type != "Supplier":
		return False, "bukan pembayaran ke Supplier"

	refs = frappe.get_all(
		"Payment Entry Reference",
		filters={"parent": nama, "parenttype": DOCTYPE},
		fields=["reference_doctype", "reference_name"],
	)
	if not refs or any(r.reference_doctype != "Purchase Invoice" for r in refs):
		return False, "referensinya bukan semuanya Purchase Invoice"

	invoice = sorted({r.reference_name for r in refs})
	akun = {pi: frappe.db.get_value("Purchase Invoice", pi, "credit_to") for pi in invoice}
	akun_unik = set(akun.values())
	if len(akun_unik) > 1:
		return False, "credit_to invoice berbeda-beda: " + ", ".join(f"{k}={v}" for k, v in akun.items())

	akun_baru = akun_unik.pop()
	akun_lama = pe.paid_to
	if akun_baru == akun_lama:
		return False, ""

	periode = accounting_period_tertutup(pe.posting_date, pe.company)
	if periode:
		return False, f"Accounting Period {periode} sudah disubmit"

	pesan = f"paid_to {akun_lama} -> {akun_baru}; invoice {', '.join(invoice)}"
	if not terapkan:
		return True, pesan

	tipe_akun = frappe.db.get_value("Account", akun_baru, "account_type")
	frappe.db.set_value(
		DOCTYPE, nama, {"paid_to": akun_baru, "paid_to_account_type": tipe_akun}, update_modified=False
	)
	_pindahkan_ledger(nama, akun_lama, akun_baru)

	for pi in invoice:
		update_voucher_outstanding("Purchase Invoice", pi, akun_baru, "Supplier", pe.party)

	sisa = ", ".join(
		f"{pi} outstanding {frappe.db.get_value('Purchase Invoice', pi, 'outstanding_amount')}" for pi in invoice
	)
	return True, f"{pesan}; {sisa}"


def _pindahkan_ledger(nama, akun_lama, akun_baru):
	"""Baris GL dan Payment Ledger PE ini di akun lama ke akun baru."""
	frappe.db.sql(
		"""
		update `tabGL Entry`
		set account = %s
		where voucher_type = %s and voucher_no = %s and is_cancelled = 0 and account = %s
		""",
		(akun_baru, DOCTYPE, nama, akun_lama),
	)

	# Kolom against di baris lawan (bank) menyebut akun lama.
	frappe.db.sql(
		"""
		update `tabGL Entry`
		set against = %s
		where voucher_type = %s and voucher_no = %s and is_cancelled = 0 and against = %s
		""",
		(akun_baru, DOCTYPE, nama, akun_lama),
	)

	frappe.db.sql(
		"""
		update `tabPayment Ledger Entry`
		set account = %s
		where voucher_type = %s and voucher_no = %s and delinked = 0 and account = %s
		""",
		(akun_baru, DOCTYPE, nama, akun_lama),
	)
