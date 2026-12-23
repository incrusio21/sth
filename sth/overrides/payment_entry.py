import frappe
from frappe import _, scrub
from frappe.model.meta import get_field_precision
from frappe.utils import comma_or, flt, fmt_money, getdate, nowdate

from erpnext.accounts.doctype.payment_entry.payment_entry import get_reference_details, add_regional_gl_entries
from erpnext.accounts.doctype.invoice_discounting.invoice_discounting import (
	get_party_account_based_on_invoice_discounting,
)
from hrms.overrides.employee_payment_entry import (
	EmployeePaymentEntry, 
	get_reference_details_for_employee
)

from sth.controllers.accounts_controller import update_voucher_outstanding
from sth.hr_customize import get_payment_settings
from sth.hr_customize.pembayaran_payroll import (
	TIPE_TRANSFER_RINCIAN,
	gl_pembayaran_payroll,
	validate_pembayaran_payroll,
)
from sth.hr_customize.pembayaran_bpjs import validate_pembayaran_daftar_bpjs
from sth.hr_customize.pembayaran_tunjangan import update_outstanding_tunjangan, validate_pembayaran_tunjangan

from erpnext.accounts.utils import (
	cancel_exchange_gain_loss_journal,
	get_account_currency,
	get_balance_on,
	get_outstanding_invoices,
)

from erpnext.accounts.general_ledger import (
	make_gl_entries,
	make_reverse_gl_entries,
	process_gl_map,
)

# Field akun party di dokumen karyawan. Padanannya di form: AKUN_DOKUMEN_KARYAWAN
# di public/js/payment_entry.js
AKUN_DOKUMEN_KARYAWAN = {
	"Employee Advance": "advance_account",
	"Expense Claim": "payable_account",
	"Gratuity": "payable_account",
	"Leave Encashment": "payable_account",
}


class PaymentEntry(EmployeePaymentEntry):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from erpnext.accounts.doctype.advance_taxes_and_charges.advance_taxes_and_charges import AdvanceTaxesandCharges
		from erpnext.accounts.doctype.payment_entry_deduction.payment_entry_deduction import PaymentEntryDeduction
		from erpnext.accounts.doctype.payment_entry_reference.payment_entry_reference import PaymentEntryReference
		from frappe.types import DF

		amended_from: DF.Link | None
		apply_tax_withholding_amount: DF.Check
		auto_repeat: DF.Link | None
		bank: DF.ReadOnly | None
		bank_account: DF.Link | None
		bank_account_no: DF.ReadOnly | None
		base_in_words: DF.SmallText | None
		base_paid_amount: DF.Currency
		base_paid_amount_after_tax: DF.Currency
		base_received_amount: DF.Currency
		base_received_amount_after_tax: DF.Currency
		base_total_allocated_amount: DF.Currency
		base_total_taxes_and_charges: DF.Currency
		book_advance_payments_in_separate_party_account: DF.Check
		clearance_date: DF.Date | None
		company: DF.Link
		contact_email: DF.Data | None
		contact_person: DF.Link | None
		cost_center: DF.Link | None
		custom_remarks: DF.Check
		deductions: DF.Table[PaymentEntryDeduction]
		difference_amount: DF.Currency
		in_words: DF.SmallText | None
		is_opening: DF.Literal["No", "Yes"]
		letter_head: DF.Link | None
		mode_of_payment: DF.Link | None
		naming_series: DF.Literal["ACC-PAY-.YYYY.-"]
		paid_amount: DF.Currency
		paid_amount_after_tax: DF.Currency
		paid_from: DF.Link
		paid_from_account_balance: DF.Currency
		paid_from_account_currency: DF.Link
		paid_from_account_type: DF.Data | None
		paid_to: DF.Link
		paid_to_account_balance: DF.Currency
		paid_to_account_currency: DF.Link
		paid_to_account_type: DF.Data | None
		party: DF.DynamicLink | None
		party_balance: DF.Currency
		party_bank_account: DF.Link | None
		party_name: DF.Data | None
		party_type: DF.Link | None
		payment_order: DF.Link | None
		payment_order_status: DF.Literal["Initiated", "Payment Ordered"]
		payment_type: DF.Literal["Receive", "Pay", "Internal Transfer"]
		posting_date: DF.Date
		print_heading: DF.Link | None
		project: DF.Link | None
		purchase_taxes_and_charges_template: DF.Link | None
		received_amount: DF.Currency
		received_amount_after_tax: DF.Currency
		reconcile_on_advance_payment_date: DF.Check
		reference_date: DF.Date | None
		reference_no: DF.Data | None
		references: DF.Table[PaymentEntryReference]
		remarks: DF.SmallText | None
		sales_taxes_and_charges_template: DF.Link | None
		source_exchange_rate: DF.Float
		status: DF.Literal["", "Draft", "Submitted", "Cancelled"]
		target_exchange_rate: DF.Float
		tax_withholding_category: DF.Link | None
		taxes: DF.Table[AdvanceTaxesandCharges]
		title: DF.Data | None
		total_allocated_amount: DF.Currency
		total_taxes_and_charges: DF.Currency
		unallocated_amount: DF.Currency
	# end: auto-generated types

	def autoname(self):
		self.naming_series = "ACC-PAY-.YYYY.-"

	def onload(self):
		for d in self.get("references"):

			if d.reference_doctype == "Sales Invoice":
				d.total_amount = frappe.get_doc(d.reference_doctype, d.reference_name).grand_total

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self._payment_settings = get_payment_settings()

	def validate(self):
		self.tolak_reference_pdo()

		for row in self.references:
			if row.reference_doctype == "Pengajuan Panen Kontanan":
				single_doc = frappe.get_single("Plantation Settings")
				debit_account = next(
					(row.account for row in single_doc.plantation_settings_pengajuan_panen_kontanan
					 if row.company == self.company),
					None,
				)

				if not debit_account:
					frappe.throw(
						frappe._(
							"Akun Piutang Karyawan Pengajuan Panen Kontanan untuk company <b>{0}</b> tidak ditemukan. "
							"Pastikan akun tersebut sudah dipasang di Plantation Settings."
						).format(self.company)
					)

				self.paid_to = debit_account

		self.set_paid_to_uang_muka_po()
		self.set_paid_to_akun_purchase_invoice()
		self.set_paid_to_ganti_rugi_lahan()
		self.set_paid_to_dokumen_karyawan()
		self.set_paid_from_uang_muka_po()
		self.reset_flag_uang_muka_terpisah()
		self.validate_paid_amount_with_outstanding()
		self.validate_pengembalian_uang_muka_po()
		validate_pembayaran_payroll(self)
		validate_pembayaran_daftar_bpjs(self)
		validate_pembayaran_tunjangan(self)
		self.hitung_ulang_taxes()

	def tolak_reference_pdo(self):
		"""PDO tidak boleh dibayar lewat baris references.

		PDO tidak membuat Payment Ledger Entry sendiri, jadi update_voucher_outstanding
		menghitung outstanding-nya 0 saat submit maupun cancel, dan outstanding per
		jenis (bahan bakar, kas, dst.) tidak terpotong. Pembayaran PDO lewat
		tipe_transfer PDO / Realisasi PDO dan tabel payment_voucher_kas_pdo.
		"""
		baris = [str(d.idx) for d in self.get("references") if d.reference_doctype == "Permintaan Dana Operasional"]
		if baris:
			frappe.throw(
				_(
					"Baris reference {0}: Permintaan Dana Operasional tidak bisa dibayar lewat tabel references. "
					"Buat Payment Entry dari PDO-nya."
				).format(", ".join(baris)),
				title=_("Reference PDO Ditolak"),
			)

	def hitung_ulang_taxes(self):
		"""Baris taxes dihitung ulang di server sebelum disimpan.

		validate ini tidak memanggil validate ERPNext, jadi apply_taxes-nya tidak
		pernah jalan dan tax_amount tetap 0 dari form: form ERPNext hanya mengisi
		base_tax_amount. Jurnal pajak di add_tax_gl_entries memakai tax_amount,
		sehingga tanpa ini debit PPN hilang dan jurnalnya tidak balance.
		"""
		if self.get("taxes"):
			self.apply_taxes()

	def set_paid_to_uang_muka_po(self):
		"""Pembayaran terhadap Purchase Order masuk ke akun Uang Muka.

		PO belum punya tagihan, jadi uangnya uang muka dan bukan pelunasan hutang
		usaha. Akunnya diambil dari Procurement Settings sesuai jenis PO.

		Dipasang di sini, bukan cuma di tombol Payment pada PO, supaya PE yang
		barisnya dipilih manual ikut memakai akun yang sama.

		Akun uang muka bukan Payable sehingga party-nya tidak boleh ikut ke jurnal;
		add_party_gl_entries yang mengurusnya lewat use_party. Supplier tetap
		terpasang di dokumen supaya baris referensi ke PO tetap sah.
		"""
		if self.payment_type != "Pay":
			return

		references = [d for d in self.get("references") if d.reference_name]
		if not references or any(d.reference_doctype != "Purchase Order" for d in references):
			return

		from sth.buying_sth.custom.purchase_order import akun_uang_muka_po

		self.paid_to = akun_uang_muka_po({d.reference_name for d in references}, self.company)
		self.paid_to_account_currency = frappe.db.get_value(
			"Account", self.paid_to, "account_currency"
		)

	def set_paid_to_akun_purchase_invoice(self):
		"""Pembayaran Purchase Invoice masuk ke akun hutang invoice itu (credit_to).

		Handler party di form mengisi paid_to dengan akun hutang default supplier
		(mis. 2111091 - HUTANG INVOICE - PEMASOK), padahal invoice BAPP/Proposal
		berhutang di akun Proposal Type (mis. 2111092 - HUTANG INVOICE -
		KONTRAKTOR). Payment Ledger dihitung per akun, jadi pembayaran ke akun lain
		tidak mengurangi outstanding invoice-nya.

		Pengecekan bawaan ERPNext (validate_reference_documents) tidak ikut jalan
		karena validate() di sini tidak memanggil super(), jadi akunnya dipasang
		di sini. Invoice dengan credit_to berbeda tidak bisa dibayar dalam satu PE.
		"""
		if self.payment_type != "Pay" or self.party_type != "Supplier":
			return

		references = [d for d in self.get("references") if d.reference_name]
		if not references or any(d.reference_doctype != "Purchase Invoice" for d in references):
			return

		akun = {
			d.reference_name: frappe.db.get_value("Purchase Invoice", d.reference_name, "credit_to")
			for d in references
		}
		akun_unik = set(akun.values())
		if len(akun_unik) > 1:
			frappe.throw(
				_("Purchase Invoice dalam satu Payment Entry harus satu akun hutang. Akun yang berbeda: {0}").format(
					"<br>".join(f"{pinv}: {acc}" for pinv, acc in sorted(akun.items()))
				),
				title=_("Akun Hutang Berbeda"),
			)

		credit_to = akun_unik.pop()
		if not credit_to or credit_to == self.paid_to:
			return

		self.paid_to = credit_to
		self.paid_to_account_currency, self.paid_to_account_type = frappe.db.get_value(
			"Account", self.paid_to, ["account_currency", "account_type"]
		)

	def set_paid_to_ganti_rugi_lahan(self):
		"""Pembayaran Ganti Rugi Lahan masuk ke akun aset GRL milik Company.

		Dipasang di sini, bukan cuma di tombol Payment pada GRL, karena handler party
		di form menimpa paid_to dengan akun hutang default Employee setiap kali party
		di-set ulang (mis. lewat Internal Employee).

		Akun GRL bukan Payable sehingga party-nya tidak ikut ke jurnal;
		add_party_gl_entries yang mengurusnya lewat use_party. Party-nya pemilik
		lahan dari Daftar Masyarakat; PE lama atas nama Employee tetap sah.
		"""
		if self.payment_type != "Pay":
			return

		references = [d for d in self.get("references") if d.reference_name]
		if not references or any(d.reference_doctype != "Ganti Rugi Lahan" for d in references):
			return

		from sth.legal.doctype.ganti_rugi_lahan.ganti_rugi_lahan import akun_ganti_rugi_lahan

		self.paid_to = akun_ganti_rugi_lahan(self.company)
		self.paid_to_account_currency, self.paid_to_account_type = frappe.db.get_value(
			"Account", self.paid_to, ["account_currency", "account_type"]
		)

	def set_paid_to_dokumen_karyawan(self):
		"""Pembayaran dokumen karyawan masuk ke akun milik dokumennya.

		Employee Advance memakai advance_account; Expense Claim, Gratuity, dan Leave
		Encashment memakai payable_account, sama dengan tombol Payment di dokumennya.

		Handler party di form mengisi paid_to dengan akun hutang default Employee, jadi
		PE yang employee dan dokumennya dipilih manual mendebit akun yang salah.
		"""
		if self.payment_type != "Pay" or self.party_type != "Employee":
			return

		references = [d for d in self.get("references") if d.reference_name]
		if not references or any(d.reference_doctype not in AKUN_DOKUMEN_KARYAWAN for d in references):
			return

		akun = {
			d.reference_name: frappe.db.get_value(
				d.reference_doctype, d.reference_name, AKUN_DOKUMEN_KARYAWAN[d.reference_doctype]
			)
			for d in references
		}
		akun_unik = set(akun.values()) - {None, ""}
		if len(akun_unik) > 1:
			frappe.throw(
				_("Dokumen karyawan dalam satu Payment Entry harus satu akun. Akun yang berbeda: {0}").format(
					"<br>".join(f"{nama}: {acc or '-'}" for nama, acc in sorted(akun.items()))
				),
				title=_("Akun Berbeda"),
			)

		if not akun_unik or self.paid_to in akun_unik:
			return

		self.paid_to = akun_unik.pop()
		self.paid_to_account_currency, self.paid_to_account_type = frappe.db.get_value(
			"Account", self.paid_to, ["account_currency", "account_type"]
		)

	def pengembalian_uang_muka_po(self):
		"""Payment Entry ini menarik balik uang muka PO, bukan membayarnya.

		Penerimaan dari supplier yang menunjuk Purchase Order cuma bisa satu hal:
		uang muka yang dikembalikan. Pembayaran tagihan menunjuk Purchase Invoice,
		dan pembayaran uang mukanya sendiri bertipe Pay.
		"""
		if self.payment_type != "Receive" or self.party_type != "Supplier":
			return False

		return any(
			d.reference_doctype == "Purchase Order" for d in self.get("references") if d.reference_name
		)

	def set_paid_from_uang_muka_po(self):
		"""Pengembalian uang muka PO mengkredit akun uang mukanya sendiri.

		Akunnya diambil dari pembayaran yang dulu mendebitnya, bukan dari
		Procurement Settings, supaya yang dikredit persis akun yang terdebit walau
		setting-nya sudah berganti sesudah pembayaran.

		Dipasang di sini, bukan cuma di tombol Kembalikan Uang Muka pada PO, supaya
		PE yang barisnya dipilih manual ikut memakai akun yang sama. Akun uang muka
		biasanya bertipe Payable, jadi party-nya ikut ke jurnal dan kreditnya
		menutup debit uang muka lewat payment ledger.
		"""
		if not self.pengembalian_uang_muka_po():
			return

		references = [d for d in self.get("references") if d.reference_name]
		if any(d.reference_doctype != "Purchase Order" for d in references):
			return

		from sth.buying_sth.custom.uang_muka_po import akun_uang_muka_tersisa

		# docstatus baris sudah 1 waktu validate dijalankan saat submit, jadi
		# pengembalian ini sendiri harus dilewati supaya akunnya tidak ikut hilang
		# begitu sisanya habis olehnya sendiri.
		akun = {
			akun_uang_muka_tersisa(d.reference_name, kecuali_pe=self.name) for d in references
		}
		akun.discard(None)

		if len(akun) > 1:
			frappe.throw(
				_("Sisa uang muka Purchase Order yang dikembalikan duduk di akun yang "
				  "berbeda-beda ({0}). Pisahkan pengembaliannya per akun.").format(
					", ".join(sorted(akun))
				),
				title=_("Uang Muka PO"),
			)

		if not akun:
			return

		self.paid_from = akun.pop()
		self.paid_from_account_currency = frappe.db.get_value(
			"Account", self.paid_from, "account_currency"
		)

	def validate_pengembalian_uang_muka_po(self):
		"""Pengembalian tidak boleh melebihi uang muka yang masih ada di supplier.

		Uang muka yang sudah dipakai Purchase Invoice sudah jadi pelunasan hutang,
		yang bisa ditarik balik cuma sisanya. Payment Entry pembayarannya tidak
		disentuh sama sekali oleh pengembalian ini, jadi tidak ada penjaga bawaan
		yang menghitungnya.
		"""
		if not self.pengembalian_uang_muka_po():
			return

		per_po = {}
		for d in self.get("references"):
			if d.reference_doctype != "Purchase Order" or not d.reference_name:
				continue

			per_po[d.reference_name] = flt(per_po.get(d.reference_name)) + flt(d.allocated_amount)

		from sth.buying_sth.custom.uang_muka_po import sisa_uang_muka_po

		sisa = sisa_uang_muka_po(list(per_po), kecuali_pe=self.name)
		presisi = self.precision("paid_amount")

		for po, jumlah in per_po.items():
			if flt(jumlah, presisi) <= flt(sisa.get(po), presisi):
				continue

			frappe.throw(
				_("Pengembalian uang muka {0} ({1}) melebihi sisa uang mukanya ({2}). "
				  "Uang muka yang sudah dipakai di Purchase Invoice tidak bisa ditarik balik.").format(
					po,
					fmt_money(jumlah, presisi, self.paid_from_account_currency),
					fmt_money(flt(sisa.get(po)), presisi, self.paid_from_account_currency),
				),
				title=_("Uang Muka PO"),
			)

	def make_advance_payment_ledger_for_payment(self):
		"""Pengembalian uang muka mengurangi advance_paid, bukan menambahnya.

		Bawaan selalu mencatat allocated_amount positif — yang dibayangkannya cuma
		pembayaran uang muka, arah sebaliknya tidak ada. Penerimaan dari supplier
		yang menunjuk Purchase Order justru menarik uang mukanya balik, jadi
		barisnya dicatat negatif supaya advance_paid PO turun sebesar yang
		dikembalikan dan PO-nya bisa dibayar atau ditutup lagi.
		"""
		if not self.pengembalian_uang_muka_po():
			super().make_advance_payment_ledger_for_payment()
			return

		advance_payment_doctypes = self.get_advance_payment_doctypes()

		for d in self.get("references"):
			if d.reference_doctype not in advance_payment_doctypes:
				continue

			baris = frappe.new_doc("Advance Payment Ledger Entry")
			baris.company = self.company
			baris.voucher_type = self.doctype
			baris.voucher_no = self.name
			baris.against_voucher_type = d.reference_doctype
			baris.against_voucher_no = d.reference_name
			baris.amount = (
				-1 * flt(d.allocated_amount) if self.docstatus == 1 else flt(d.allocated_amount)
			)
			baris.currency = self.paid_from_account_currency
			baris.event = "Submit" if self.docstatus == 1 else "Cancel"
			baris.flags.ignore_permissions = 1
			baris.save()

	def reset_flag_uang_muka_terpisah(self):
		"""Matikan pembukuan uang muka di akun terpisah untuk pembayaran tagihan.

		Field-nya fetch_from Company, jadi ikut ternyala di setiap PE company yang
		mengaktifkan Book Advance Payments in Separate Party Account. ERPNext biasanya
		mematikannya lagi lewat set_liability_account() untuk PE yang mereferensi selain
		SO/PO, tapi validate() di sini tidak memanggil validate() milik ERPNext sehingga
		method itu tidak pernah jalan.

		Kalau flag-nya dibiarkan menyala, add_advance_gl_entries menambah sepasang jurnal
		rekonsiliasi uang muka. Untuk pembayaran tagihan biasa paid_to-nya sama dengan akun
		hutang di baris reference, jadi pasangan itu jatuh di akun yang sama dan cuma saling
		menghapus: nettonya benar tapi buku besarnya jadi empat baris.

		Hanya flag-nya yang direset. paid_to dibiarkan apa adanya supaya akun uang muka PO
		dari Procurement Settings yang dipasang set_paid_to_uang_muka_po tidak tertimpa akun
		uang muka default milik Company.

		Tidak dijaga dengan docstatus seperti set_liability_account milik ERPNext. Frappe
		menyetel docstatus = 1 sebelum save(), jadi validate() pada saat submit sudah
		melihat docstatus 1 dan penjaga semacam itu membuat draft yang tersimpan sebelum
		perbaikan ini terpasang tetap tersubmit dengan flag menyala. Aman tanpa penjaga
		karena validate hanya dijalankan untuk _action save dan submit; cancel dan
		update after submit tidak melewatinya sehingga flag dokumen lama yang jurnalnya
		terlanjur empat baris tetap utuh dan pembalikannya tetap cocok.
		"""
		if self.payment_type == "Internal Transfer":
			return

		if not self.book_advance_payments_in_separate_party_account:
			return

		jenis_referensi = {d.reference_doctype for d in self.get("references") if d.reference_name}
		if jenis_referensi - set(frappe.get_hooks("advance_payment_doctypes")):
			self.book_advance_payments_in_separate_party_account = False

	def validate_paid_amount_with_outstanding(self):
		"""
		Pembayaran tagihan tidak boleh melebihi total outstanding-nya.

		Hanya berlaku kalau seluruh reference-nya Purchase Invoice. PE tipe lain (uang muka,
		PDO, dsb) memang boleh punya sisa yang tidak teralokasi.
		"""
		references = [d for d in self.get("references") if d.reference_name]
		if not references or any(d.reference_doctype != "Purchase Invoice" for d in references):
			return

		# outstanding dinyatakan dalam mata uang party account. kalau rekening pembayaran
		# beda mata uang, nilainya tidak sebanding jadi tidak dibandingkan
		party_account_currency = (
			self.paid_to_account_currency if self.payment_type == "Pay" else self.paid_from_account_currency
		)
		paid_account_currency = (
			self.paid_from_account_currency if self.payment_type == "Pay" else self.paid_to_account_currency
		)

		if party_account_currency != paid_account_currency:
			return

		# diambil ulang dari invoice, bukan dari snapshot di baris reference, supaya
		# pembayaran lain yang masuk setelah reference dipilih ikut terhitung. invoice yang
		# dipecah jadi beberapa baris termin cukup dihitung sekali
		total_outstanding = 0.0
		for invoice in {d.reference_name for d in references}:
			total_outstanding += flt(
				frappe.db.get_value("Purchase Invoice", invoice, "outstanding_amount")
			)

		# baris Deductions or Loss ikut menutup tagihan, sama seperti set_unallocated_amount
		# ERPNext: untuk Pay yang sampai ke party = paid_amount - deductions, untuk Receive
		# = received_amount + deductions. Contoh bayar dibulatkan ke atas 0,25 dan selisihnya
		# dibebankan ke akun pembulatan. Deductions dalam mata uang company, dikonversi balik
		# ke mata uang rekening pembayaran
		total_deductions = sum(flt(d.amount) for d in self.get("deductions"))
		if self.payment_type == "Pay":
			terbayar_ke_party = flt(self.paid_amount) - total_deductions / (
				flt(self.source_exchange_rate) or 1
			)
		else:
			terbayar_ke_party = flt(self.received_amount) + total_deductions / (
				flt(self.target_exchange_rate) or 1
			)

		precision = self.precision("paid_amount")
		if flt(terbayar_ke_party, precision) <= flt(total_outstanding, precision):
			return

		frappe.throw(
			_("Paid Amount {0} melebihi total outstanding Purchase Invoice {1}").format(
				fmt_money(terbayar_ke_party, precision, paid_account_currency),
				fmt_money(total_outstanding, precision, party_account_currency),
			),
			title=_("Pembayaran Melebihi Tagihan"),
		)

	def get_valid_reference_doctypes(self):
		
		doc_ref = []
		for d in self._payment_settings.get("reference"):
			if d.party_type != self.party_type:
				continue
			
			doc_ref.extend(d.doctype_ref.split("\n"))

		return doc_ref
	
	def validate_reference_documents(self):
		valid_reference_doctypes = self.get_valid_reference_doctypes()

		if not valid_reference_doctypes:
			return

		for d in self.get("references"):

			if d.reference_doctype == "Sales Invoice":
				d.total_amount = frappe.get_doc(d.reference_doctype, d.reference_name).grand_total

			if not d.allocated_amount:
				continue

			if d.reference_doctype not in valid_reference_doctypes:
				frappe.throw(
					_("Reference Doctype must be one of {0}").format(
						comma_or([_(d) for d in valid_reference_doctypes])
					)
				)

			elif d.reference_name:
				if not frappe.db.exists(d.reference_doctype, d.reference_name):
					frappe.throw(_("{0} {1} does not exist").format(d.reference_doctype, d.reference_name))

				ref_doc = frappe.get_doc(d.reference_doctype, d.reference_name)
				
				# memastika pembayaran sesuai dengan unit yang di pilih
				# if self.unit and self.unit != ref_doc.get("unit"):
				# 	frappe.throw(
				# 		_("{0} {1} is not associated with Unit {2}").format(
				# 			_(d.reference_doctype), d.reference_name, self.unit
				# 		)
				# 	)

				if d.reference_doctype == "Ganti Rugi Lahan" and self.party_type == "Daftar Masyarakat":
					# GRL tidak punya field daftar_masyarakat; pemiliknya ada di items
					from sth.legal.doctype.ganti_rugi_lahan.ganti_rugi_lahan import pemilik_lahan_grl

					if self.party != pemilik_lahan_grl(ref_doc):
						frappe.throw(
							_("{0} {1} is not associated with {2} {3}").format(
								_(d.reference_doctype), d.reference_name, _(self.party_type), self.party
							)
						)
				elif d.reference_doctype != "Journal Entry":
					if self.party != ref_doc.get(scrub(self.party_type)):
						frappe.throw(
							_("{0} {1} is not associated with {2} {3}").format(
								_(d.reference_doctype), d.reference_name, _(self.party_type), self.party
							)
						)
				else:
					self.validate_journal_entry()

				if d.reference_doctype in frappe.get_hooks("invoice_doctypes"):
					if self.party_type == "Customer":
						ref_party_account = (
							get_party_account_based_on_invoice_discounting(d.reference_name)
							or ref_doc.debit_to
						)
					elif self.party_type == "Supplier":
						ref_party_account = ref_doc.credit_to
					elif self.party_type == "Employee":
						ref_party_account = ref_doc.payable_account

					if (
						ref_party_account != self.party_account
						and not self.book_advance_payments_in_separate_party_account
					):
						frappe.throw(
							_("{0} {1} is associated with {2}, but Party Account is {3}").format(
								_(d.reference_doctype),
								d.reference_name,
								ref_party_account,
								self.party_account,
							)
						)

					if ref_doc.doctype == "Purchase Invoice" and ref_doc.get("on_hold"):
						frappe.throw(
							_("{0} {1} is on hold").format(_(d.reference_doctype), d.reference_name),
							title=_("Invalid Purchase Invoice"),
						)

				if ref_doc.docstatus != 1:
					frappe.throw(
						_("{0} {1} must be submitted").format(_(d.reference_doctype), d.reference_name)
					)

	def validate_allocated_amount(self):
		if self.payment_type == "Internal Transfer":
			return

		self.validate_allocated_amount_as_per_payment_request()

		if self.party_type in ("Customer", "Supplier"):
			self.validate_allocated_amount_with_latest_data()
			return

		custom_doctype = self._payment_settings.get_outstanding_doctype()
		fail_message = _("Row #{0}: Allocated Amount cannot be greater than outstanding amount.")
		for d in self.get("references"):
			if custom_doctype and d.reference_doctype in custom_doctype \
				and not d.payment_term \
				and frappe.db.exists("Proposal Schedule", {"parent": d.reference_name, "parenttype": d.reference_doctype, "payment_term": ["is", "set"]}):
				frappe.throw(_(f"Row #{d.idx}: Please select a Payment Term"))

			if (flt(d.allocated_amount)) > 0 and flt(d.allocated_amount) > flt(d.outstanding_amount):
				frappe.throw(fail_message.format(d.idx))

			# Check for negative outstanding invoices as well
			if flt(d.allocated_amount) < 0 and flt(d.allocated_amount) < flt(d.outstanding_amount):
				frappe.throw(fail_message.format(d.idx))
		
	def update_payment_schedule(self, cancel=0):
		invoice_payment_amount_map = {}
		invoice_paid_amount_map = {}

		custom_doctype = self._payment_settings.get_outstanding_doctype()
		for ref in self.get("references"):
			if not ref.payment_term or not ref.reference_name:
				continue

			schedule_doctype = "Proposal Schedule" if ref.reference_doctype in custom_doctype else "Payment Schedule"
			key = (ref.payment_term, ref.reference_name, ref.reference_doctype, schedule_doctype)
			invoice_payment_amount_map.setdefault(key, 0.0)
			invoice_payment_amount_map[key] += ref.allocated_amount

			if not invoice_paid_amount_map.get(key):
				payment_schedule = frappe.get_all(
					schedule_doctype,
					filters={"parent": ref.reference_name},
					fields=[
						"paid_amount",
						"payment_amount",
						"payment_term",
						"discount",
						"outstanding",
						"discount_type",
					],
				)
				for term in payment_schedule:
					invoice_key = (term.payment_term, ref.reference_name, ref.reference_doctype, schedule_doctype)
					invoice_paid_amount_map.setdefault(invoice_key, {})
					invoice_paid_amount_map[invoice_key]["outstanding"] = term.outstanding
					if not (term.discount_type and term.discount):
						continue

					if term.discount_type == "Percentage":
						invoice_paid_amount_map[invoice_key]["discounted_amt"] = ref.total_amount * (
							term.discount / 100
						)
					else:
						invoice_paid_amount_map[invoice_key]["discounted_amt"] = term.discount

		for idx, (key, allocated_amount) in enumerate(invoice_payment_amount_map.items(), 1):
			if not invoice_paid_amount_map.get(key):
				frappe.throw(_("Payment term {0} not used in {1}").format(key[0], key[1]))

			allocated_amount = self.get_allocated_amount_in_transaction_currency(
				allocated_amount, key[2], key[1]
			)

			outstanding = flt(invoice_paid_amount_map.get(key, {}).get("outstanding"))
			discounted_amt = flt(invoice_paid_amount_map.get(key, {}).get("discounted_amt"))

			conversion_rate = frappe.db.get_value(key[2], {"name": key[1]}, "conversion_rate")
			base_paid_amount_precision = get_field_precision(
				frappe.get_meta(schedule_doctype).get_field("base_paid_amount")
			)
			base_outstanding_precision = get_field_precision(
				frappe.get_meta(schedule_doctype).get_field("base_outstanding")
			)

			base_paid_amount = flt(
				(allocated_amount - discounted_amt) * conversion_rate, base_paid_amount_precision
			)
			base_outstanding = flt(allocated_amount * conversion_rate, base_outstanding_precision)

			if cancel:
				frappe.db.sql(
					"""
					UPDATE `tab{}`
					SET
						paid_amount = `paid_amount` - %s,
						base_paid_amount = `base_paid_amount` - %s,
						discounted_amount = `discounted_amount` - %s,
						outstanding = `outstanding` + %s,
						base_outstanding = `base_outstanding` - %s
					WHERE parent = %s and payment_term = %s""".format(key[3]),
					(
						allocated_amount - discounted_amt,
						base_paid_amount,
						discounted_amt,
						allocated_amount,
						base_outstanding,
						key[1],
						key[0],
					),
				)
			else:
				if allocated_amount > outstanding:
					frappe.throw(
						_("Row #{0}: Cannot allocate more than {1} against payment term {2}").format(
							idx, fmt_money(outstanding), key[0]
						)
					)

				if allocated_amount and outstanding:
					frappe.db.sql(
						"""
						UPDATE `tab{}`
						SET
							paid_amount = `paid_amount` + %s,
							base_paid_amount = `base_paid_amount` + %s,
							discounted_amount = `discounted_amount` + %s,
							outstanding = `outstanding` - %s,
							base_outstanding = `base_outstanding` - %s
						WHERE parent = %s and payment_term = %s""".format(key[3]),
						(
							allocated_amount - discounted_amt,
							base_paid_amount,
							discounted_amt,
							allocated_amount,
							base_outstanding,
							key[1],
							key[0],
						),
					)
					
	def update_outstanding_amounts(self):
		custom_doctype = self._payment_settings.get_outstanding_doctype()

		for d in self.get("references"):
			# check field pada payment settings
			if custom_doctype and d.reference_doctype in custom_doctype:
				update_voucher_outstanding(
					d.reference_doctype,
					d.reference_name,
					self.party_account,
					self.party_type,
					self.party,
				)
		
		super().update_outstanding_amounts()

	def set_missing_ref_details(
		self,
		force: bool = False,
		update_ref_details_only_for: list | None = None,
		reference_exchange_details: dict | None = None,
	) -> None:
		for d in self.get("references"):
			if not d.allocated_amount:
				continue
			
			if update_ref_details_only_for and (
				(d.reference_doctype, d.reference_name) not in update_ref_details_only_for
			):
				continue
			
			ref_details = get_payment_reference_details(
				d.reference_doctype,
				d.reference_name,
				self.party_account_currency,
				self.party_type,
				self.party,
			)

			# Only update exchange rate when the reference is Journal Entry
			if (
				reference_exchange_details
				and d.reference_doctype == reference_exchange_details.reference_doctype
				and d.reference_name == reference_exchange_details.reference_name
			):
				ref_details.update({"exchange_rate": reference_exchange_details.exchange_rate})

			for field, value in ref_details.items():
				if d.exchange_gain_loss:
					# for cases where gain/loss is booked into invoice
					# exchange_gain_loss is calculated from invoice & populated
					# and row.exchange_rate is already set to payment entry's exchange rate
					# refer -> `update_reference_in_payment_entry()` in utils.py
					continue

				if field == "exchange_rate" or not d.get(field) or force:
					if self.get("_action") in ("submit", "cancel"):
						d.db_set(field, value)
					else:
						d.set(field, value)

	def validate_transaction_reference(self):
		bank_account = self.paid_to if self.payment_type == "Receive" else self.paid_from
		bank_account_type = frappe.get_cached_value("Account", bank_account, "account_type")

		# if bank_account_type == "Bank":
		# 	if not self.reference_no or not self.reference_date:
		# 		frappe.throw(_("Reference No and Reference Date is mandatory for Bank transaction"))

	def get_gl_dict(self, args, account_currency=None, item=None):
		"""Jurnal Payment Entry bertanggal Request Release Date kalau diisi.

		posting_date dokumennya sendiri tidak diubah — itu tanggal permintaannya.
		Yang berpindah cuma tanggal jurnalnya, supaya kas tercatat keluar pada saat
		dana benar-benar dirilis.

		Disisipkan lewat args, bukan langsung ke gl_dict, supaya fiscal_year ikut
		dihitung dari tanggal yang sama — get_gl_dict induk mengambil keduanya dari
		args. Pemanggil yang sudah menentukan posting_date sendiri tidak ditimpa.
		"""
		if self.get("request_release_date") and not args.get("posting_date"):
			args = dict(args, posting_date=self.request_release_date)

		return super().get_gl_dict(args, account_currency=account_currency, item=item)

	def build_gl_map(self):
		if self.payment_type in ("Receive", "Pay") and not self.get("party_account_field"):
			self.setup_party_account_field()
		elif self.payment_type in ("Internal Transfer") and not self.get("party_account_field"):
			self.setup_party_account_field()

		self.set_transaction_currency_and_rate()

		gl_entries = []
		self.add_party_gl_entries(gl_entries)

		self.add_bank_gl_entries(gl_entries)

		self.add_deductions_gl_entries(gl_entries)
		self.add_tax_gl_entries(gl_entries)
		add_regional_gl_entries(gl_entries, self)

		print(str(gl_entries))
		return gl_entries

	def before_cancel(self):
		delete_kriteria_upload_payment(self)
		super().before_cancel()

	# def on_trash(self):
	# 	delete_kriteria_upload_payment(self)

	def on_trash(self):
		delete_kriteria_upload_payment(self)

		if self.docstatus == 2:
			self.delete_gl_entry()
			self.delete_payment_ledger_entry()
			self.delete_advance_payment_ledger_entry()


	def delete_gl_entry(self):

		frappe.db.delete(
			"GL Entry",
			{
				"voucher_type": self.doctype,
				"voucher_no": self.name
			}
		)

	def delete_payment_ledger_entry(self):
		"""Buang Payment Ledger Entry milik dokumen ini.

		Saudara kembar GL Entry, dan ikut menghalangi penghapusan dengan alasan yang
		sama: pemeriksaan link waktu hapus cuma melihat hook ignore_links_on_delete,
		bukan ignore_linked_doctypes yang dipasang on_cancel.

		Dokumennya sudah dibatalkan waktu sampai di sini, jadi barisnya tinggal jejak
		yang saling menghapus. Dibuang bersama GL Entry supaya tidak ada sisa buku
		besar yang menunjuk ke dokumen yang sudah tidak ada.
		"""
		frappe.db.delete(
			"Payment Ledger Entry",
			{
				"voucher_type": self.doctype,
				"voucher_no": self.name
			}
		)

	def delete_advance_payment_ledger_entry(self):
		"""Buang jejak buku besar uang muka supaya dokumennya bisa dihapus.

		Baris Advance Payment Ledger Entry dibuat untuk setiap referensi yang masuk
		advance_payment_doctypes, lalu ditambah lagi barisan bertanda Cancel waktu
		dokumennya dibatalkan. Keduanya menunjuk balik ke Payment Entry ini.

		Saat cancel hal itu tidak jadi soal karena ERPNext sudah memasukkan doctype-nya
		ke ignore_linked_doctypes. Saat hapus, daftar itu tidak dipakai sama sekali,
		cuma hook ignore_links_on_delete, sehingga barisnya menghalangi penghapusan.

		Dibersihkan di sini, bukan dengan melonggarkan hook, supaya tidak ada baris
		yatim yang tertinggal di buku besar uang muka. on_trash dijalankan sebelum
		pemeriksaan link, jadi barisnya sudah hilang waktu giliran pemeriksaan tiba.
		"""
		frappe.db.delete(
			"Advance Payment Ledger Entry",
			{
				"voucher_type": self.doctype,
				"voucher_no": self.name
			}
		)

	def on_submit(self):
		super().on_submit()
		check_ref = 0
		self.on_submit_pdo()
		update_outstanding_tunjangan(self)
		# for row in self.references:
		# 	if row.reference_doctype == "Pengajuan Panen Kontanan":
		# 		check_ref = 1

		# if check_ref == 1:
		# 	self.make_kontanan_gl_entries()

	def on_submit_pdo(self):
		if self.permintaan_dana_operasional:
			update_permintaan_dana_operasional(self)

		if self.payment_voucher_kas_pdo:
			update_outstanding_pdo(self)
			# Outstanding per tipe cukup sekali, dari baris PV. Dulu header PDO
			# juga mengurangkan Paid Amount lagi untuk tipe baris pertama.
			kurangi_outstanding_per_tipe(self)
			catat_dana_cadangan_ke_non_pdo(self)
			# update_pdo_non_pdo_table(self)
			# check_plafon_and_split_excess(self)

	def on_cancel(self):
		super().on_cancel()
		update_outstanding_tunjangan(self)
		check_ref = 0
		# for row in self.references:
		# 	if row.reference_doctype == "Pengajuan Panen Kontanan":
		# 		check_ref = 1

		# if check_ref == 1:
		# 	self.reverse_kontanan_gl_entries()

	def make_kontanan_gl_entries(self):
		check_ref = 0
		no_pengajuan_panen_kontanan = ""
		for row in self.references:
			if row.reference_doctype == "Pengajuan Panen Kontanan":
				no_pengajuan_panen_kontanan = row.reference_name

		pengajuan = frappe.get_doc("Pengajuan Panen Kontanan", no_pengajuan_panen_kontanan)

		if not pengajuan.salary_account:
			frappe.throw(
				_("Salary Account belum diisi di Pengajuan Panen Kontanan <b>{0}</b>.").format(
					no_pengajuan_panen_kontanan
				)
			)

		amount = flt(pengajuan.grand_total)
		cost_center = pengajuan.cost_center or frappe.get_cached_value("Company", self.company, "cost_center")
		remarks = _("Payment Entry {0}").format(self.name)

		debit_currency = get_account_currency(pengajuan.salary_account)
		credit_currency = get_account_currency(self.paid_to)

		for entry in [
			{
				"account": pengajuan.salary_account,
				"debit": amount,
				"debit_in_account_currency": amount,
				"credit": 0,
				"credit_in_account_currency": 0,
				"against": self.paid_to,
				"account_currency": debit_currency,
			},
			{
				"account": self.paid_to,
				"credit": amount,
				"credit_in_account_currency": amount,
				"debit": 0,
				"debit_in_account_currency": 0,
				"against": pengajuan.salary_account,
				"account_currency": credit_currency,
			},
		]:
			gl = frappe.get_doc({
				"doctype": "GL Entry",
				"posting_date": self.posting_date,
				"voucher_type": "Pengajuan Panen Kontanan",
				"voucher_no": pengajuan.name,
				"against_voucher_type": "Pengajuan Panen Kontanan",
				"against_voucher": pengajuan.name,
				"cost_center": cost_center,
				"company": self.company,
				"remarks": remarks,
				"is_cancelled": 0,
				**entry,
			})
			gl.flags.ignore_permissions = True
			gl.flags.ignore_links = True
			gl.submit()

	def reverse_kontanan_gl_entries(self):
		check_ref = 0
		no_pengajuan_panen_kontanan = ""
		for row in self.references:
			if row.reference_doctype == "Pengajuan Panen Kontanan":
				no_pengajuan_panen_kontanan = row.reference_name

		make_reverse_gl_entries(
			voucher_type="Pengajuan Panen Kontanan",
			voucher_no=no_pengajuan_panen_kontanan,
		)

	def make_gl_entries(self, cancel=0, adv_adj=0):
		gl_entries = self.build_gl_map()
		gl_entries = process_gl_map(gl_entries)
		
		make_gl_entries(gl_entries, cancel=cancel, adv_adj=adv_adj)
		# if cancel:
		# 	cancel_exchange_gain_loss_journal(frappe._dict(doctype=self.doctype, name=self.name))
		# else:
		# 	self.make_exchange_gain_loss_journal()

		# self.make_advance_gl_entries(cancel=cancel)

	def add_party_gl_entries(self, gl_entries):
		if not self.party_account:
			return

		advance_payment_doctypes = frappe.get_hooks("advance_payment_doctypes")

		if self.payment_type == "Receive":
			against_account = self.paid_to
		else:
			against_account = self.paid_from

		party_account_type = frappe.db.get_value("Party Type", self.party_type, "account_type")

		party_account_gl_account_type = frappe.db.get_value("Account", self.party_account, "account_type")
		use_party = party_account_gl_account_type in ("Receivable", "Payable")

		party_gl_dict = self.get_gl_dict(
			{
				"account": self.party_account,
				"party_type": self.party_type if use_party else None,
				"party": self.party if use_party else None,
				"against": against_account,
				"account_currency": self.party_account_currency,
				"cost_center": self.cost_center,
			},
			item=self,
		)

		for d in self.get("references"):
			# re-defining dr_or_cr for every reference in order to avoid the last value affecting calculation of reverse
			dr_or_cr = "credit" if self.payment_type == "Receive" else "debit"
			cost_center = self.cost_center
			if d.reference_doctype == "Sales Invoice" and not cost_center:
				cost_center = frappe.db.get_value(d.reference_doctype, d.reference_name, "cost_center")

			gle = party_gl_dict.copy()

			allocated_amount_in_company_currency = self.calculate_base_allocated_amount_for_reference(d)

			if (
				d.reference_doctype in ["Sales Invoice", "Purchase Invoice"]
				and d.allocated_amount < 0
				and (
					(party_account_type == "Receivable" and self.payment_type == "Pay")
					or (party_account_type == "Payable" and self.payment_type == "Receive")
				)
			):
				# reversing dr_cr because because it will get reversed in gl processing due to negative amount
				dr_or_cr = "debit" if dr_or_cr == "credit" else "credit"

			gle.update(
				self.get_gl_dict(
					{
						"account": self.party_account,
						"party_type": self.party_type if use_party else None,
						"party": self.party if use_party else None,
						"against": against_account,
						"account_currency": self.party_account_currency,
						"cost_center": cost_center,
						dr_or_cr + "_in_account_currency": d.allocated_amount,
						dr_or_cr: allocated_amount_in_company_currency,
						dr_or_cr + "_in_transaction_currency": d.allocated_amount
						if self.transaction_currency == self.party_account_currency
						else allocated_amount_in_company_currency / self.transaction_exchange_rate,
					},
					item=self,
				)
			)

			if self.book_advance_payments_in_separate_party_account:
				if d.reference_doctype in advance_payment_doctypes:
					# Upon reconciliation, whole ledger will be reposted. So, reference to SO/PO is fine
					gle.update(
						{
							"against_voucher_type": d.reference_doctype,
							"against_voucher": d.reference_name,
						}
					)
				else:
					# Do not reference Invoices while Advance is in separate party account
					gle.update({"against_voucher_type": self.doctype, "against_voucher": self.name})
			else:
				gle.update(
					{
						"against_voucher_type": d.reference_doctype,
						"against_voucher": d.reference_name,
					}
				)

			gl_entries.append(gle)

		if self.unallocated_amount:
			dr_or_cr = "credit" if self.payment_type == "Receive" else "debit"
			exchange_rate = self.get_exchange_rate()
			base_unallocated_amount = self.unallocated_amount * exchange_rate

			gle = party_gl_dict.copy()

			gle.update(
				self.get_gl_dict(
					{
						"account": self.party_account,
						"party_type": self.party_type if use_party else None,
						"party": self.party if use_party else None,
						"against": against_account,
						"account_currency": self.party_account_currency,
						"cost_center": self.cost_center,
						dr_or_cr + "_in_account_currency": self.unallocated_amount,
						dr_or_cr + "_in_transaction_currency": self.unallocated_amount
						if self.party_account_currency == self.transaction_currency
						else base_unallocated_amount / self.transaction_exchange_rate,
						dr_or_cr: base_unallocated_amount,
					},
					item=self,
				)
			)
			if self.book_advance_payments_in_separate_party_account:
				gle.update(
					{
						"against_voucher_type": "Payment Entry",
						"against_voucher": self.name,
					}
				)
			gl_entries.append(gle)
			
	def add_bank_gl_entries(self, gl_entries):
		if self.payment_type in ("Pay", "Internal Transfer"):
			gl_entries.append(
				self.get_gl_dict(
					{
						"account": self.paid_from,
						"account_currency": self.paid_from_account_currency,
						"against": self.party if self.payment_type == "Pay" else self.paid_to,
						"credit_in_account_currency": self.paid_amount,
						"credit_in_transaction_currency": self.paid_amount
						if self.paid_from_account_currency == self.transaction_currency
						else self.base_paid_amount / self.transaction_exchange_rate,
						"credit": self.paid_amount or self.base_paid_amount,
						"cost_center": self.cost_center,
						"post_net_value": True,
					},
					item=self,
				)
			)

		if self.payment_type in ("Receive"):
			gl_entries.append(
				self.get_gl_dict(
					{
						"account": self.paid_to,
						"account_currency": self.paid_to_account_currency,
						"against": self.party if self.payment_type == "Receive" else self.paid_from,
						"debit_in_account_currency": self.received_amount,
						"debit_in_transaction_currency": self.received_amount
						if self.paid_to_account_currency == self.transaction_currency
						else self.base_received_amount / self.transaction_exchange_rate,
						"debit": self.base_received_amount or self.received_amount,
						"cost_center": self.cost_center,
					},
					item=self,
				)
			)

		if self.payment_type in ("Internal Transfer"):

			if self.payment_type == "Internal Transfer" and not self.tipe_transfer:
				gl_entries.append(
					self.get_gl_dict(
						{
							"account": self.paid_to,
							"account_currency": self.paid_to_account_currency,
							"against": self.party if self.payment_type == "Receive" else self.paid_from,
							"debit_in_account_currency": self.received_amount,
							"debit_in_transaction_currency": self.received_amount
							if self.paid_to_account_currency == self.transaction_currency
							else self.base_received_amount / self.transaction_exchange_rate,
							"debit": self.base_received_amount or self.received_amount,
							"cost_center": self.cost_center,
						},
						item=self,
					)
				)

			# Daftar BPJS, THR, dan Bonus memakai tabel rincian yang sama dengan Payroll Entry
			if self.tipe_transfer in TIPE_TRANSFER_RINCIAN and self.get("rincian_payroll"):
				for args in gl_pembayaran_payroll(self):
					gl_entries.append(self.get_gl_dict(args, item=self))

			elif self.payment_type == "Internal Transfer" and (self.tipe_transfer == "PDO" or self.tipe_transfer == "Penerimaan Dana PDO" or self.tipe_transfer == "Dividen Sent" or self.tipe_transfer == "Dividen Receive" or self.tipe_transfer == "Payroll Entry" or self.tipe_transfer == "Leasing"):
				gl_entries.append(
					self.get_gl_dict(
						{
							"account": self.paid_to,
							"account_currency": self.paid_to_account_currency,
							"against": self.party if self.payment_type == "Receive" else self.paid_from,
							"debit_in_account_currency": self.received_amount,
							"debit_in_transaction_currency": self.received_amount
							if self.paid_to_account_currency == self.transaction_currency
							else self.base_received_amount / self.transaction_exchange_rate,
							"debit": self.base_received_amount or self.received_amount,
							"cost_center": self.cost_center,
						},
						item=self,
					)
				)
			elif self.tipe_transfer == "Salary Slip":
				# mulai iterasi untuk ambil semua punya salary component
				for baris_ss in self.payment_voucher_salary_slip:
					ss_doc = frappe.get_doc("Salary Slip", baris_ss.salary_slip)
					for ear in ss_doc.earnings:
						com = frappe.get_doc("Salary Component", ear.salary_component)
						if com.not_include_net_pay == 0:
							# baru masuk
							company = self.company
							account = ""
							for acc in com.accounts:
								if acc.company == company:
									account = acc.account

							if not account:
								frappe.throw("Account for Component {} Company {} is not found.".format(ear.salary_component, self.company))
							else:
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": account,
											"account_currency": self.paid_to_account_currency,
											"against": self.party if self.payment_type == "Receive" else self.paid_from,
											"debit_in_account_currency": ear.amount,
											"debit_in_transaction_currency": ear.amount,
											"debit": ear.amount,
											"cost_center": self.cost_center or frappe.get_doc("Company", self.company).cost_center,
										},
										item=self,
									)
								)

					for ear in ss_doc.deductions:
						com = frappe.get_doc("Salary Component", ear.salary_component)
						if com.not_include_net_pay == 0:
							# baru masuk
							company = self.company
							account = ""
							for acc in com.accounts:
								if acc.company == company:
									account = acc.account

							if not account:
								frappe.throw("Account for Component {} Company {} is not found.".format(ear.salary_component, self.company))
							else:
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": account,
											"account_currency": self.paid_to_account_currency,
											"against": self.party if self.payment_type == "Receive" else self.paid_from,
											"credit_in_account_currency": ear.amount,
											"credit_in_transaction_currency": ear.amount,
											"credit": ear.amount,
											"cost_center": self.cost_center or frappe.get_doc("Company", self.company).cost_center,
										},
										item=self,
									)
								)

			elif self.tipe_transfer == "Realisasi PDO":
				# for satu_pdo in self.payment_voucher_kas_pdo:
				# 	gl_entries.append(
				# 		self.get_gl_dict(
				# 			{
				# 				"account": satu_pdo.debit_to,
				# 				"account_currency": self.paid_to_account_currency,
				# 				"against": self.party if self.payment_type == "Receive" else self.paid_from,
				# 				"debit_in_account_currency": satu_pdo.total,
				# 				"debit_in_transaction_currency": satu_pdo.total,
				# 				"debit": satu_pdo.total,
				# 				"cost_center": self.cost_center or frappe.get_doc("Company", self.company).cost_center,
				# 			},
				# 			item=self,
				# 		)
				# 	)

				for satu_pdo in self.payment_voucher_kas_pdo:
					gl_entries.append(
						self.get_gl_dict(
							{
								"account": self.paid_to,
								"account_currency": self.paid_to_account_currency,
								"against": self.party if self.payment_type == "Receive" else self.paid_from,
								"debit_in_account_currency": self.paid_amount,
								"debit_in_transaction_currency": self.paid_amount,
								"debit": self.paid_amount,
								"cost_center": self.cost_center or frappe.get_doc("Company", self.company).cost_center,
							},
							item=self,
						)
					)




@frappe.whitelist()
def get_payment_reference_details(
	reference_doctype, reference_name, party_account_currency, party_type=None, party=None
):
	# check field pada payment settings
	custom_doctype = get_payment_settings("outstanding_doctype")
	if custom_doctype and reference_doctype in custom_doctype.split("\n"):
		return get_reference_details_by_payment_settings(reference_doctype, reference_name, party_account_currency)
	
	if reference_doctype in ("Expense Claim", "Employee Advance", "Gratuity", "Leave Encashment"):
		return get_reference_details_for_employee(reference_doctype, reference_name, party_account_currency)
	else:
		return get_reference_details(
			reference_doctype, reference_name, party_account_currency, party_type, party
		)

@frappe.whitelist()
def get_party_details(company, party_type, party, date, cost_center=None):
	"""Party Daftar Masyarakat dilayani di sini, sisanya diteruskan ke ERPNext.

	ERPNext mencari nama party di field <party_type>_name, yang tidak ada di
	Daftar Masyarakat, dan tidak tahu akun default-nya. Pemilik lahan cuma
	dibayar lewat Ganti Rugi Lahan, jadi akunnya akun GRL milik Company.
	"""
	if party_type != "Daftar Masyarakat":
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_party_details

		return get_party_details(company, party_type, party, date, cost_center=cost_center)

	from sth.legal.doctype.ganti_rugi_lahan.ganti_rugi_lahan import akun_ganti_rugi_lahan

	if not frappe.db.exists(party_type, party):
		frappe.throw(_("Invalid {0}: {1}").format(party_type, party))

	party_account = akun_ganti_rugi_lahan(company)

	return {
		"party_account": party_account,
		"party_name": frappe.db.get_value(party_type, party, "nama"),
		"party_account_currency": frappe.get_cached_value("Account", party_account, "account_currency"),
		"party_balance": 0,
		"account_balance": 0,
		"bank_account": "",
		"party_bank_account": "",
	}

@frappe.whitelist()
def get_reference_details_by_payment_settings(reference_doctype, reference_name, party_account_currency):
	"""
	Returns payment reference details for employee related doctypes:
	Employee Advance, Expense Claim, Gratuity, Leave Encashment
	"""
	total_amount = outstanding_amount = exchange_rate = None

	ref_doc = frappe.get_doc(reference_doctype, reference_name)
	# company_currency = ref_doc.get("company_currency") or erpnext.get_company_currency(ref_doc.company)

	outstanding_amount = ref_doc.get("outstanding_amount")

	# tidak semua doctype di Payment Settings punya grand_total; PDO menyimpannya di grand_total_pdo
	total_amount = ref_doc.get("grand_total")
	if total_amount is None:
		total_amount = ref_doc.get("grand_total_pdo")
	if total_amount is None:
		total_amount = outstanding_amount
	exchange_rate = 1

	return frappe._dict(
		{
			"due_date": ref_doc.get("due_date"),
			"total_amount": flt(total_amount),
			"outstanding_amount": flt(outstanding_amount),
			"exchange_rate": flt(exchange_rate),
		}
	)

def delete_kriteria_upload_payment(self, method=None):
	linked = frappe.get_all(
		"Kriteria Upload Payment",
		filters={"voucher_no": self.name},
		pluck="name"
	)
	for name in linked:
		frappe.delete_doc("Kriteria Upload Payment", name, force=True, ignore_permissions=True)


def on_cancel_pdo(self,method):
	if self.permintaan_dana_operasional:
		clear_permintaan_dana_operasional(self)

	if self.payment_voucher_kas_pdo:
		update_outstanding_pdo(self)
		kembalikan_outstanding_per_tipe(self)
		hapus_dana_cadangan_dari_non_pdo(self)

def update_outstanding_pdo(doc):
	# Collect all unique PDO nos from the Payment Voucher Kas PDO table
	pdo_list = set()
	for row in doc.payment_voucher_kas_pdo:
		if row.no_pdo:
			pdo_list.add(row.no_pdo)
	
	for no_pdo in pdo_list:
		recalculate_pdo_outstanding(no_pdo)

def recalculate_pdo_outstanding(no_pdo):
	# Get the approved amount from PDO
	pdo_amount = frappe.db.get_value(
		"Permintaan Dana Operasional", 
		no_pdo, 
		"grand_total_pdo"  # adjust field name as needed
	)
	
	if not pdo_amount:
		return

	# Setiap PV dihitung sekali. Dulu JOIN ke tabel baris menjumlahkan paid_amount
	# sekali per baris, sehingga PV berbaris banyak membuat outstanding minus.
	from sth.custom.payment_entry import total_pv_lain_pdo

	total_realisasi = total_pv_lain_pdo(no_pdo)

	outstanding = pdo_amount - total_realisasi

	frappe.db.set_value(
		"Permintaan Dana Operasional",
		no_pdo,
		"outstanding_amount",
		outstanding
	)

	if outstanding == 0:
		frappe.db.set_value(
			"Permintaan Dana Operasional",
			no_pdo,
			"realisasi_status",
			"Realized"
		)
	else:
		frappe.db.set_value(
			"Permintaan Dana Operasional",
			no_pdo,
			"realisasi_status",
			"Not Realized"
		)

	frappe.db.commit()

def update_permintaan_dana_operasional(self):
	try:
		pdo = frappe.get_doc("Permintaan Dana Operasional", self.permintaan_dana_operasional)
		if self.tipe_transfer == "PDO":
			if pdo.payment_voucher and pdo.payment_voucher != self.name:
				frappe.throw(_(
					"Permintaan Dana Operasional {0} is already linked to Payment Voucher {1}"
				).format(pdo.name, pdo.payment_voucher))
			
			pdo.db_set("payment_voucher", self.name)
			
			frappe.msgprint(_(
				"Permintaan Dana Operasional {0} updated successfully"
			).format(pdo.name))

		elif self.tipe_transfer == "Penerimaan Dana PDO":
			if pdo.payment_voucher_kebun and pdo.payment_voucher_kebun != self.name:
				frappe.throw(_(
					"Permintaan Dana Operasional {0} is already linked to Payment Voucher {1}"
				).format(pdo.name, pdo.payment_voucher_kebun))
			
			pdo.db_set("payment_voucher_kebun", self.name)
			
			frappe.msgprint(_(
				"Permintaan Dana Operasional {0} updated successfully"
			).format(pdo.name))

		elif self.tipe_transfer == "Realisasi PDO":
			already_linked = any(
				row.payment_voucher_kas == self.name
				for row in pdo.get("realisasi_pdo", [])
			)

			if not already_linked:
				pdo.append("realisasi_pdo", {
					"payment_voucher_kas": self.name
				})
				pdo.save(ignore_permissions=True)

				frappe.msgprint(_(
					"Permintaan Dana Operasional {0} updated successfully"
				).format(pdo.name))
			else:
				frappe.msgprint(_(
					"Payment Voucher {0} is already linked in Realisasi PDO of {1}"
				).format(self.name, pdo.name))

		
	except Exception as e:
		frappe.log_error(
			message=frappe.get_traceback(),
			title=f"Error updating PDO {self.permintaan_dana_operasional}"
		)
		frappe.throw(_("Failed to update Permintaan Dana Operasional: {0}").format(str(e)))

	# update if realisasi


def clear_permintaan_dana_operasional(self):
	try:
		pdo = frappe.get_doc("Permintaan Dana Operasional", self.permintaan_dana_operasional)

		if self.tipe_transfer == "Realisasi PDO":
			# Remove only the row linked to this payment voucher
			rows_to_remove = [
				row for row in pdo.get("realisasi_pdo", [])
				if row.payment_voucher_kas == self.name
			]
			for row in rows_to_remove:
				pdo.remove(row)

			if rows_to_remove:
				pdo.save(ignore_permissions=True)
				frappe.msgprint(_(
					"Permintaan Dana Operasional {0} cleared successfully"
				).format(pdo.name))
		else:
			pdo.db_set("payment_voucher", None)
			pdo.db_set("payment_voucher_kebun", None)

			frappe.msgprint(_(
				"Permintaan Dana Operasional {0} cleared successfully"
			).format(pdo.name))

	except Exception as e:
		frappe.log_error(
			message=frappe.get_traceback(),
			title=f"Error clearing PDO {self.permintaan_dana_operasional}"
			)
def debug():
	t = frappe.get_doc("Nota Piutang","NDP-032026-00001")
	# t.permintaan_dana_operasional = "PDO-00042"
	# t.db_update()
	# frappe.db.commit()
	t.on_submit()


# Outstanding per tipe di PDO. Dana Cadangan tidak di sini: pemakaiannya
# seluruhnya dicatat ke NON PDO oleh catat_dana_cadangan_ke_non_pdo.
TIPE_OUTSTANDING = {
	"Bahan Bakar": ("pdo_bahan_bakar", "outstanding_amount_bahan_bakar", "grand_total_bahan_bakar"),
	"Perjalanan Dinas": ("pdo_perjalanan_dinas", "outstanding_amount_perjalanan_dinas", "grand_total_perjalanan_dinas"),
	"Kas": ("pdo_kas", "outstanding_amount_kas", "grand_total_kas"),
}


def keterangan_di_luar_pdo(tipe_pdo, pv_name):
	"""Isi kolom Kebutuhan baris NON PDO yang dibuat PV ini untuk satu tipe.

	Dipakai kembalikan_outstanding_per_tipe untuk menemukan dan menghapus baris
	itu lagi saat PV dibatalkan.
	"""
	return f"Di luar PDO {tipe_pdo} {pv_name}"


def baris_per_pdo_tipe(self):
	per_tipe = {}
	for row in self.get("payment_voucher_kas_pdo") or []:
		if row.no_pdo and row.tipe_pdo in TIPE_OUTSTANDING:
			per_tipe.setdefault((row.no_pdo, row.tipe_pdo), []).append(row)

	return per_tipe


def baris_di_luar_pdo(pdo, table_name, row):
	"""Baris PV yang seluruh nominalnya di luar PDO.

	Baris yang ditambah manual (tanpa pdo_child_name), atau penerimanya tidak
	terdaftar di tabel tipe itu di PDO. Baris tanpa penerima (gabungan per nama
	barang, atau pengguna Bahan Bakar berupa kendaraan) tidak bisa dicocokkan,
	jadi dianggap terdaftar.
	"""
	if not row.pdo_child_name:
		return True

	if not row.penerima:
		return False

	nama = frappe.db.get_value("Employee", row.penerima, "employee_name")
	terdaftar = {r.get("employee") for r in pdo.get(table_name) or []}
	return not ({row.penerima, nama} & terdaftar)


def tambah_baris_non_pdo(pdo, employee, amount, keterangan):
	designation = frappe.db.get_value("Employee", employee, "designation") if employee else None
	pdo.append("pdo_non_pdo", {
		"employee": employee,
		"designation": designation,
		"needs": keterangan,
		"qty": 1,
		"price": amount,
		"total": amount,
		"revised_qty": 1,
		"revised_price": amount,
		"revised_total": amount,
	})


def kurangi_outstanding_per_tipe(self):
	"""Kurangi outstanding per tipe di PDO saat Realisasi PDO disubmit.

	Yang dikurangkan total baris PV per PDO + tipe, bukan Paid Amount PV: dulu
	Paid Amount dikurangkan sekali per baris, ditambah sekali lagi lewat header
	PDO, sehingga PV berbaris banyak menghabiskan outstanding berlipat.

	Yang tidak muat di outstanding, dan baris yang seluruhnya di luar PDO
	(baris_di_luar_pdo), dicatat ke tabel NON PDO dengan Kebutuhan dari
	keterangan_di_luar_pdo.
	"""
	for (no_pdo, tipe_pdo), rows in baris_per_pdo_tipe(self).items():
		table_name, outstanding_field, _grand = TIPE_OUTSTANDING[tipe_pdo]
		pdo = frappe.get_doc("Permintaan Dana Operasional", no_pdo)
		keterangan = keterangan_di_luar_pdo(tipe_pdo, self.name)

		non_pdo = []
		dalam_pdo = 0
		penerima_dalam = None
		for row in rows:
			if baris_di_luar_pdo(pdo, table_name, row):
				non_pdo.append((row.penerima, flt(row.total)))
			else:
				dalam_pdo += flt(row.total)
				penerima_dalam = penerima_dalam or row.penerima

		sisa = flt(pdo.get(outstanding_field)) - dalam_pdo
		if sisa < 0:
			# Kelebihan di atas anggaran.
			non_pdo.append((penerima_dalam, -sisa))
			sisa = 0

		if not non_pdo:
			pdo.db_set(outstanding_field, sisa)
			continue

		pdo.set(outstanding_field, sisa)
		for employee, amount in non_pdo:
			tambah_baris_non_pdo(pdo, employee, amount, keterangan)

		simpan_pdo_tanpa_validasi(pdo)


def kembalikan_outstanding_per_tipe(self):
	"""Kebalikan kurangi_outstanding_per_tipe, dipanggil saat PV dibatalkan.

	Yang dikembalikan ke outstanding hanya bagian yang dulu memang mengurangi
	outstanding: total baris dikurangi yang tercatat di NON PDO. Baris NON PDO
	milik PV ini dihapus. PV lama yang disubmit sebelum ada penanda Kebutuhan
	tidak punya baris yang bisa dikenali, jadi seluruh totalnya dikembalikan,
	dibatasi Grand Total tipe itu.
	"""
	for (no_pdo, tipe_pdo), rows in baris_per_pdo_tipe(self).items():
		_table, outstanding_field, grand_total_field = TIPE_OUTSTANDING[tipe_pdo]
		pdo = frappe.get_doc("Permintaan Dana Operasional", no_pdo)
		keterangan = keterangan_di_luar_pdo(tipe_pdo, self.name)

		lama = [r for r in pdo.get("pdo_non_pdo") or [] if r.needs == keterangan]
		kembali = sum(flt(row.total) for row in rows) - sum(flt(r.total) for r in lama)

		outstanding = flt(pdo.get(outstanding_field)) + max(kembali, 0)
		grand_total = flt(pdo.get(grand_total_field))
		if grand_total:
			outstanding = min(outstanding, grand_total)

		if not lama:
			pdo.db_set(outstanding_field, outstanding)
			continue

		pdo.set(outstanding_field, outstanding)
		for row in lama:
			pdo.remove(row)

		simpan_pdo_tanpa_validasi(pdo)

def keterangan_dana_cadangan(pv_name):
	"""Isi kolom Kebutuhan baris NON PDO hasil pemakaian Dana Cadangan.

	Tabel NON PDO tidak punya kolom yang menunjuk ke PV, jadi teks ini yang
	dipakai hapus_dana_cadangan_dari_non_pdo untuk menemukan barisnya lagi.
	"""
	return f"Pemakaian Dana Cadangan {pv_name}"


def baris_dana_cadangan_per_pdo(self):
	per_pdo = {}
	for row in self.get("payment_voucher_kas_pdo") or []:
		if row.tipe_pdo == "Dana Cadangan" and row.no_pdo and flt(row.total):
			per_pdo.setdefault(row.no_pdo, []).append(row)

	return per_pdo


def simpan_pdo_tanpa_validasi(pdo):
	# PDO sudah tersubmit: yang berubah hanya tabel NON PDO dan outstanding,
	# jadi validasi dan field wajib PDO tidak perlu dijalankan ulang.
	pdo.flags.ignore_permissions = True
	pdo.flags.ignore_validate = True
	pdo.flags.ignore_mandatory = True
	pdo.save()


def catat_dana_cadangan_ke_non_pdo(self):
	"""Pemakaian Dana Cadangan dicatat seluruhnya di tabel NON PDO milik PDO-nya.

	Di luar PDO ada dua: realisasi yang melebihi anggaran (hanya kelebihannya
	yang masuk NON PDO) dan pemakaian Dana Cadangan (seluruh nominalnya).
	Satu baris NON PDO per baris PV. Baris lama dari PV yang sama dibuang dulu
	supaya aman kalau terpanggil dua kali.
	"""
	keterangan = keterangan_dana_cadangan(self.name)

	for no_pdo, rows in baris_dana_cadangan_per_pdo(self).items():
		pdo = frappe.get_doc("Permintaan Dana Operasional", no_pdo)

		for lama in [r for r in pdo.get("pdo_non_pdo") or [] if r.needs == keterangan]:
			pdo.remove(lama)

		for row in rows:
			designation = (
				frappe.db.get_value("Employee", row.penerima, "designation") if row.penerima else None
			)
			amount = flt(row.total)
			pdo.append("pdo_non_pdo", {
				"employee": row.penerima,
				"designation": designation,
				"item_name": "Dana Cadangan",
				"needs": keterangan,
				"qty": 1,
				"price": amount,
				"total": amount,
				"revised_qty": 1,
				"revised_price": amount,
				"revised_total": amount,
			})

		simpan_pdo_tanpa_validasi(pdo)


def hapus_dana_cadangan_dari_non_pdo(self):
	"""Kebalikan catat_dana_cadangan_ke_non_pdo, dipanggil saat PV dibatalkan."""
	keterangan = keterangan_dana_cadangan(self.name)

	for no_pdo in baris_dana_cadangan_per_pdo(self):
		pdo = frappe.get_doc("Permintaan Dana Operasional", no_pdo)
		lama = [r for r in pdo.get("pdo_non_pdo") or [] if r.needs == keterangan]
		if not lama:
			continue

		for row in lama:
			pdo.remove(row)

		simpan_pdo_tanpa_validasi(pdo)


def update_pdo_non_pdo_table(self):
	"""
	Add rows without pdo_child_name to pdo_non_pdo table
	Loop through each row and add to respective PDO
	"""
	# Group rows by no_pdo
	pdo_groups = {}
	
	for row in self.get('payment_voucher_kas_pdo', []):
		# Skip rows that already have pdo_child_name
		if row.pdo_child_name:
			continue
		
		# Get no_pdo from the row
		no_pdo = row.no_pdo if hasattr(row, 'no_pdo') else None
		
		if not no_pdo:
			continue
		
		if no_pdo not in pdo_groups:
			pdo_groups[no_pdo] = []
		
		pdo_groups[no_pdo].append(row)
	
	# Process each PDO group
	for no_pdo, rows in pdo_groups.items():
		try:
			pdo_doc = frappe.get_doc('Permintaan Dana Operasional', no_pdo)
			
			for row in rows:
				# Get employee details
				jabatan = None
				if row.penerima:
					try:
						employee_doc = frappe.get_doc('Employee', row.penerima)
						jabatan = employee_doc.designation
					except:
						pass
				
				add_to_non_pdo(self,
					pdo_doc=pdo_doc,
					employee=row.penerima,
					jabatan=jabatan,
					debit_to=row.debit_to,
					amount=row.total
				)
			
			# Save the PDO document once after all additions
			pdo_doc.flags.ignore_permissions = True
			pdo_doc.flags.ignore_validate = True
			pdo_doc.save()
			
			frappe.msgprint(
				msg=f'Successfully added {len(rows)} non-PDO entries to {no_pdo}',
				title='PDO Updated',
				indicator='green'
			)
			
		except frappe.DoesNotExistError:
			frappe.msgprint(
				msg=f'Permintaan Dana Operasional {no_pdo} not found',
				title='Error',
				indicator='red'
			)
def add_to_non_pdo(self, pdo_doc, employee, jabatan, debit_to, amount, reason=None):
	"""
	Add entry to pdo_non_pdo table in Permintaan Dana Operasional
	"""
	# Check if similar entry already exists
	existing = False
	for pdo_row in pdo_doc.get('pdo_non_pdo', []):
		if (pdo_row.employee == employee and 
			pdo_row.debit_to == debit_to and 
			abs(flt(pdo_row.total) - flt(amount)) < 0.01):  # Allow small rounding differences
			existing = True
			break
	
	if not existing:
		new_row = pdo_doc.append('pdo_non_pdo', {
			'employee': employee,
			'jabatan': jabatan,
			'debit_to': debit_to,
			'price': amount,
			'qty': 1,
			'total': amount,

			'revised_qty': 1,
			'revised_price': amount,
			'revised_total': amount

		})
		
		# Add remark if field exists
		if reason and hasattr(new_row, 'remarks'):
			new_row.remarks = reason
		elif reason and hasattr(new_row, 'remark'):
			new_row.remark = reason	

def check_plafon_and_split_excess(self):
	current_date = getdate(self.posting_date if hasattr(self, 'posting_date') else nowdate())
	current_month = current_date.month
	current_year = current_date.year
	unit = self.unit if hasattr(self, 'unit') else None
	pdo_groups = {}

	for row in self.get('payment_voucher_kas_pdo', []):
		no_pdo = row.no_pdo if hasattr(row, 'no_pdo') else None
		
		if not no_pdo:
			continue
		
		if not row.penerima:
			continue
		
		try:
			employee_doc = frappe.get_doc('Employee', row.penerima)
			designation = employee_doc.designation
		except:
			continue
		
		if not designation:
			continue
		
		plafon_info = get_plafon_for_designation(self, designation)
		
		print(plafon_info)
		if not plafon_info:
			continue
		
		plafon_amount = flt(plafon_info.get('nilai', 0))
		
		if plafon_amount <= 0:
			continue
		
		total_used = self.calculate_total_usage(
			designation=designation,
			unit=unit,
			month=current_month,
			year=current_year,
			exclude_realisasi=self.name
		)
		


		current_amount = flt(row.total)
		new_total = total_used + current_amount
		
		if new_total > plafon_amount:
			excess_amount = new_total - plafon_amount
			allowed_amount = current_amount - excess_amount
			
			if allowed_amount < 0:
				allowed_amount = 0
				excess_amount = current_amount
			
			if allowed_amount > 0:
				row.total = allowed_amount
				if hasattr(row, 'amount'):
					row.amount = allowed_amount
			else:
				row.total = 0
				if hasattr(row, 'amount'):
					row.amount = 0
			
			if no_pdo not in pdo_groups:
				pdo_groups[no_pdo] = []
			
			pdo_groups[no_pdo].append({
				'employee': row.penerima,
				'jabatan': designation,
				'debit_to': row.debit_to,
				'amount': excess_amount,
			})

			frappe.msgprint(
				msg=f'Employee {row.penerima} ({designation}) exceeded plafon by {excess_amount}. '
					f'Moved to Non-PDO table in {no_pdo}.',
				title='Plafon Exceeded',
				indicator='orange'
			)

	for no_pdo, excess_items in pdo_groups.items():
		try:
			pdo_doc = frappe.get_doc('Permintaan Dana Operasional', no_pdo)
			
			for item in excess_items:
				self.add_to_non_pdo(
					pdo_doc=pdo_doc,
					employee=item['employee'],
					jabatan=item['jabatan'],
					debit_to=item['debit_to'],
					amount=item['amount']
				)
			
			# Save the PDO document once after all additions
			pdo_doc.flags.ignore_permissions = True
			pdo_doc.flags.ignore_validate = True
			pdo_doc.save()
			
		except frappe.DoesNotExistError:
			frappe.msgprint(
				msg=f'Permintaan Dana Operasional {no_pdo} not found',
				title='Error',
				indicator='red'
			)

def get_plafon_for_designation(self, designation):
	try:
		plafon_pdo = frappe.get_doc('Plafon PDO', 'UANG PEMBANTU')
	except:
		return None
	
	for plafon_row in plafon_pdo.get('plafon_pdo_table', []):
		
		if plafon_row.jenis_plafon == designation and plafon_row.tipe == "Designation":
			return {
				'nilai': plafon_row.nilai,
				'jenis_plafon': plafon_row.get('jenis_plafon'),
			}
	
	return None

def calculate_total_usage(self, designation, unit, month, year, exclude_realisasi=None):
	"""
	Calculate total usage for a designation in a specific unit and month
	"""
	# Build filters
	filters = {
		'docstatus': ['in', [0, 1]],  # Draft and Submitted
		'tipe_transfer': ['in', ["Realisasi PDO"]]
	}
	
	if exclude_realisasi:
		filters['name'] = ['!=', exclude_realisasi]
	
	# Get all Realisasi PDO for the month
	realisasi_list = frappe.get_all(
		'Payment Entry',
		filters=filters,
		fields=['name', 'posting_date', 'unit'] if hasattr(self, 'unit') else ['name', 'posting_date']
	)
	
	total = 0
	
	for realisasi in realisasi_list:
		# Check if same month and year
		r_date = getdate(realisasi.posting_date)
		if r_date.month != month or r_date.year != year:
			continue
		
		# Check if same unit (if unit filtering is needed)
		if unit and hasattr(realisasi, 'unit') and realisasi.unit != unit:
			continue
		
		# Get child table entries
		child_entries = frappe.get_all(
			'Payment Voucher Kas PDO',  # Child table doctype name
			filters={
				'parent': realisasi.name,
				'parenttype': 'Realisasi PDO'
			},
			fields=['penerima', 'total']
		)
		
		for entry in child_entries:
			if not entry.penerima:
				continue
			
			# Get employee designation
			try:
				emp = frappe.get_doc('Employee', entry.penerima)
				if emp.designation == designation:
					total += flt(entry.total)
			except:
				continue
	
	return total


import frappe
from frappe import _

def prevent_cancel_success_mandiri_kcm(doc, method=None):
    if doc.payment_status == "Released":
        frappe.throw(
            _("Payment Entry {0} tidak dapat dibatalkan karena Payment Status sudah Released.")
            .format(doc.name)
        )