import frappe
import json
import re

from frappe import _, qb
from frappe.utils import flt, getdate, nowdate
from erpnext.accounts.doctype.payment_entry.payment_entry import get_orders_to_be_billed, split_invoices_based_on_payment_terms, get_negative_outstanding_invoices
from erpnext.controllers.accounts_controller import get_supplier_block_status
from erpnext.accounts.utils import get_account_currency, get_outstanding_invoices
from erpnext.accounts.doctype.accounting_dimension.accounting_dimension import get_dimensions
from erpnext.accounts.party import get_party_account
from erpnext.setup.utils import get_exchange_rate

from sth.finance_sth.doctype.cheque_number.cheque_number import update_cheque_number_pe
from sth.finance_sth.doctype.cheque_book.cheque_book import update_cheque_book_pe, delete_cheque_history
from sth.finance_sth.doctype.deposito.deposito import update_deposito_payment_entry
from sth.finance_sth.doctype.loan_bank.loan_bank import update_loan_bank_payment_entry
from sth.finance_sth.doctype.dividen.dividen import update_dividen_payment_entry

def cek_kriteria(self,method):
	if self.references:
		for row in self.references:
			doctype = row.reference_doctype
			docname = row.reference_name

			check = 0
			for row in self.detail_dokumen_finance:
				if row.type == doctype and row.name1 == docname:
					check = 1
			
			if check == 1:
				fill_kriteria(self, doctype, docname)

		# bersih-bersih kalau ada yang tidak di reference
		list_type = []
		list_name = []

		for row in self.references:
			list_type.append(row.reference_doctype)
			list_name.append(row.reference_name)

		self.detail_dokumen_finance = [baris for baris in self.detail_dokumen_finance if baris.type in list_type and baris.name1 in list_name]

def fill_kriteria(self,doctype, docname):
	# ambil dulu dari kriteria
	self.detail_dokumen_finance = []
	kriteria = frappe.db.sql(""" SELECT name FROM `tabKriteria Dokumen Finance` WHERE name = "{}" """.format(doctype))
	if len(kriteria) > 0:
		kriteria_doc = frappe.get_doc("Kriteria Dokumen Finance",kriteria[0][0])
		for row in kriteria_doc.kriteria_dokumen_finance:
			if row.aktif == 1:
				self.append("detail_dokumen_finance",{
					"rincian_dokumen_finance": row.rincian_dokumen_finance,
					"type": doctype,
					"name1": docname
				})

		

def update_check_book(self, method):
	if self.mode_of_payment != "Cheque" and not self.custom_cheque_number:
		return
	if method == "on_trash":
		delete_cheque_history(self.custom_cheque_number)
		return

	status = {
		"on_submit": "Used",
		"on_cancel": "Void"
	}
	data = frappe._dict({
		"reference_doc": self.doctype,
		"reference_name": self.name,
		"status": status.get(method, "Draft"),
		"cheque_amount": self.paid_amount,
		"issue_date": self.posting_date,
		"note": self.remarks,
		"upload_cheque_book": self.upload_cheque_book
	})
	
	cheque_number = update_cheque_number_pe(self.custom_cheque_number, data)
	update_cheque_book_pe(cheque_number)


def update_status_deposito(self, method):
	update_deposito_payment_entry(self, method)

def update_status_loan_bank(self, method):
	update_loan_bank_payment_entry(self, method)

def update_status_dividen(self, method):
	update_dividen_payment_entry(self, method)

def validate_ganti_rugi_lahan_term_order(doc, method=None):
	for row in doc.get("references") or []:
		if row.reference_doctype != "Ganti Rugi Lahan" or not row.reference_name or not row.payment_term:
			continue

		next_term = frappe.db.get_value(
			"Proposal Schedule",
			{
				"parenttype": "Ganti Rugi Lahan",
				"parent": row.reference_name,
				"diajukan": 1,
				"term_used": 0,
			},
			"payment_term",
			order_by="idx asc",
		)

		if next_term and next_term != row.payment_term:
			frappe.throw(
				_(
					"Row #{0}: Termin untuk Ganti Rugi Lahan <b>{1}</b> harus dibayar berurutan. "
					"Termin berikutnya yang harus dibayar adalah <b>{2}</b>, bukan <b>{3}</b>."
				).format(row.idx, row.reference_name, next_term, row.payment_term)
			)

def update_ganti_rugi_lahan_term(doc, method):
	touched_parents = set()

	for row in doc.get("references") or []:
		if row.reference_doctype != "Ganti Rugi Lahan" or not row.reference_name:
			continue

		if method == "on_submit":
			schedule = frappe.db.get_value(
				"Proposal Schedule",
				{
					"parenttype": "Ganti Rugi Lahan",
					"parent": row.reference_name,
					"payment_term": row.payment_term,
					"term_used": 0,
				},
				["name", "paid_amount", "outstanding"],
				order_by="idx asc",
				as_dict=True,
			)
			if schedule:
				allocated = flt(row.allocated_amount)
				frappe.db.set_value(
					"Proposal Schedule", schedule.name,
					{
						"term_used": 1,
						"payment_entry": doc.name,
						"paid_amount": flt(schedule.paid_amount) + allocated,
						"outstanding": max(flt(schedule.outstanding) - allocated, 0),
						"base_outstanding": max(flt(schedule.outstanding) - allocated, 0),
					},
				)
				touched_parents.add(row.reference_name)
		elif method == "on_cancel":
			schedule = frappe.db.get_value(
				"Proposal Schedule",
				{
					"parenttype": "Ganti Rugi Lahan",
					"parent": row.reference_name,
					"payment_term": row.payment_term,
					"payment_entry": doc.name,
				},
				["name", "paid_amount", "outstanding"],
				as_dict=True,
			)
			if schedule:
				allocated = flt(row.allocated_amount)
				frappe.db.set_value(
					"Proposal Schedule", schedule.name,
					{
						"term_used": 0,
						"payment_entry": None,
						"paid_amount": max(flt(schedule.paid_amount) - allocated, 0),
						"outstanding": flt(schedule.outstanding) + allocated,
						"base_outstanding": flt(schedule.outstanding) + allocated,
					},
				)
				touched_parents.add(row.reference_name)

	for parent in touched_parents:
		frappe.get_doc("Ganti Rugi Lahan", parent).notify_update()


@frappe.whitelist()
def get_outstanding_reference_documents(args, validate=False):
	if isinstance(args, str):
		args = json.loads(args)

	if args.get("party_type") == "Member":
		return

	if not args.get("get_outstanding_invoices") and not args.get("get_orders_to_be_billed"):
		args["get_outstanding_invoices"] = True

	ple = qb.DocType("Payment Ledger Entry")
	common_filter = []
	accounting_dimensions_filter = []
	posting_and_due_date = []

	# confirm that Supplier is not blocked
	if args.get("party_type") == "Supplier":
		supplier_status = get_supplier_block_status(args["party"])
		if supplier_status["on_hold"]:
			if supplier_status["hold_type"] == "All":
				return []
			elif supplier_status["hold_type"] == "Payments":
				if (
					not supplier_status["release_date"]
					or getdate(nowdate()) <= supplier_status["release_date"]
				):
					return []

	party_account_currency = get_account_currency(args.get("party_account"))
	company_currency = frappe.get_cached_value("Company", args.get("company"), "default_currency")

	# Get positive outstanding sales /purchase invoices
	condition = ""
	if args.get("voucher_type") and args.get("voucher_no"):
		condition = " and voucher_type={} and voucher_no={}".format(
			frappe.db.escape(args["voucher_type"]), frappe.db.escape(args["voucher_no"])
		)
		common_filter.append(ple.voucher_type == args["voucher_type"])
		common_filter.append(ple.voucher_no == args["voucher_no"])

	# Add cost center condition
	if args.get("cost_center"):
		condition += " and cost_center='%s'" % args.get("cost_center")
		accounting_dimensions_filter.append(ple.cost_center == args.get("cost_center"))

	# dynamic dimension filters
	active_dimensions = get_dimensions()[0]
	for dim in active_dimensions:
		if args.get(dim.fieldname):
			condition += f" and {dim.fieldname}='{args.get(dim.fieldname)}'"
			accounting_dimensions_filter.append(ple[dim.fieldname] == args.get(dim.fieldname))

	date_fields_dict = {
		"posting_date": ["from_posting_date", "to_posting_date"],
		"due_date": ["from_due_date", "to_due_date"],
	}

	for fieldname, date_fields in date_fields_dict.items():
		if args.get(date_fields[0]) and args.get(date_fields[1]):
			condition += " and {} between '{}' and '{}'".format(
				fieldname, args.get(date_fields[0]), args.get(date_fields[1])
			)
			posting_and_due_date.append(ple[fieldname][args.get(date_fields[0]) : args.get(date_fields[1])])
		elif args.get(date_fields[0]):
			# if only from date is supplied
			condition += f" and {fieldname} >= '{args.get(date_fields[0])}'"
			posting_and_due_date.append(ple[fieldname].gte(args.get(date_fields[0])))
		elif args.get(date_fields[1]):
			# if only to date is supplied
			condition += f" and {fieldname} <= '{args.get(date_fields[1])}'"
			posting_and_due_date.append(ple[fieldname].lte(args.get(date_fields[1])))

	if args.get("company"):
		condition += " and company = {}".format(frappe.db.escape(args.get("company")))
		common_filter.append(ple.company == args.get("company"))

	outstanding_invoices = []
	negative_outstanding_invoices = []

	party_account = args.get("party_account")

	# get party account if advance account is set.
	if args.get("book_advance_payments_in_separate_party_account"):
		accounts = get_party_account(
			args.get("party_type"), args.get("party"), args.get("company"), include_advance=True
		)
		advance_account = accounts[1] if len(accounts) > 1 else None

		if party_account == advance_account:
			party_account = accounts[0]

	if args.get("get_outstanding_invoices"):
		outstanding_invoices = get_outstanding_invoices(
			args.get("party_type"),
			args.get("party"),
			[party_account],
			common_filter=common_filter,
			posting_date=posting_and_due_date,
			min_outstanding=args.get("outstanding_amt_greater_than"),
			max_outstanding=args.get("outstanding_amt_less_than"),
			accounting_dimensions=accounting_dimensions_filter,
			vouchers=args.get("vouchers") or None,
		)

		outstanding_invoices = split_invoices_based_on_payment_terms(
			outstanding_invoices, args.get("company")
		)

		for d in outstanding_invoices:
			d["exchange_rate"] = 1
			if party_account_currency != company_currency:
				if d.voucher_type in frappe.get_hooks("invoice_doctypes"):
					d["exchange_rate"] = frappe.db.get_value(d.voucher_type, d.voucher_no, "conversion_rate")
				elif d.voucher_type == "Journal Entry":
					d["exchange_rate"] = get_exchange_rate(
						party_account_currency, company_currency, d.posting_date
					)
			if d.voucher_type in ("Purchase Invoice"):
				d["bill_no"] = frappe.db.get_value(d.voucher_type, d.voucher_no, "bill_no")

		# Get negative outstanding sales /purchase invoices
		if args.get("party_type") != "Employee":
			negative_outstanding_invoices = get_negative_outstanding_invoices(
				args.get("party_type"),
				args.get("party"),
				args.get("party_account"),
				party_account_currency,
				company_currency,
				condition=condition,
			)

	# Get all SO / PO which are not fully billed or against which full advance not paid
	orders_to_be_billed = []
	if args.get("get_orders_to_be_billed"):
		orders_to_be_billed = get_orders_to_be_billed(
			args.get("posting_date"),
			args.get("party_type"),
			args.get("party"),
			args.get("company"),
			party_account_currency,
			company_currency,
			filters=args,
		)

	data = negative_outstanding_invoices + outstanding_invoices + orders_to_be_billed

	if not data:
		if args.get("get_outstanding_invoices") and args.get("get_orders_to_be_billed"):
			ref_document_type = "invoices or orders"
		elif args.get("get_outstanding_invoices"):
			ref_document_type = "invoices"
		elif args.get("get_orders_to_be_billed"):
			ref_document_type = "orders"

		if not validate:
			frappe.msgprint(
				_(
					"No outstanding {0} found for the {1} {2} which qualify the filters you have specified."
				).format(
					_(ref_document_type), _(args.get("party_type")).lower(), frappe.bold(args.get("party"))
				)
			)

	for i, row in enumerate(data):
		unit_trans = frappe.db.get_value(row.voucher_type, row.voucher_no, "unit")
		if not unit_trans or unit_trans != args.get("unit"):
			del data[i]

	return data

def payment_entry_notification(doc, method):

	for ref in doc.references:

		if not ref.reference_doctype or not ref.reference_name:
			continue

		owner = frappe.db.get_value(
			ref.reference_doctype,
			ref.reference_name,
			"owner"
		)

		if not owner:
			continue

		notification = frappe.get_doc({
			"doctype": "Notification Log",
			"subject": f"{ref.reference_doctype} {ref.reference_name} telah dibayarkan melalui {doc.name}",
			"for_user": owner,
			"type": "Alert",
			"document_type": ref.reference_doctype,
			"document_name": ref.reference_name
		}).insert(ignore_permissions=True)

		notification.notify_update()

		frappe.publish_realtime(
			event="notification",
			message={"type": "Alert"},
			user=owner
		)


def check_payment_notification(doc, method):

	print("=== CHECK PAYMENT NOTIFICATION ===")
	print("DocType:", doc.doctype)
	print("DocName:", doc.name)

	settings = frappe.get_all(
		"Payment Notification Settings",
		filters={"document_name": doc.doctype},
		pluck="name"
	)

	print("Settings ditemukan:", settings)

	if not settings:
		print("STOP: Tidak ada setting")
		return

	meta = frappe.get_meta(doc.doctype)

	print("Cek field outstanding_amount")

	if not meta.has_field("outstanding_amount"):
		print("STOP: Tidak ada field outstanding_amount di doctype")
		return

	outstanding = doc.get("outstanding_amount")

	print("Outstanding Amount:", outstanding)

	if not outstanding or outstanding <= 0:
		print("STOP: Outstanding kosong atau <= 0")
		return

	roles = frappe.get_all(
		"Payment Notification Roles",
		filters={"parent": ["in", settings]},
		pluck="role"
	)

	print("Roles ditemukan:", roles)

	if not roles:
		print("STOP: Tidak ada role")
		return

	users = frappe.get_all(
		"Has Role",
		filters={
			"role": ["in", roles],
			"parenttype": "User"
		},
		pluck="parent"
	)

	print("Users dari role:", users)

	if not users:
		print("STOP: Tidak ada user")
		return

	users = list(set(users))

	print("Users final:", users)

	for user in users:

		enabled = frappe.db.get_value("User", user, "enabled")

		print(f"User {user} enabled:", enabled)

		if not enabled:
			continue

		exists = frappe.db.exists(
			"Notification Log",
			{
				"for_user": user,
				"document_type": doc.doctype,
				"document_name": doc.name
			}
		)

		if exists:
			print("Notif sudah ada untuk:", user)
			continue

		print("Membuat notification untuk:", user)

		notification = frappe.get_doc({
			"doctype": "Notification Log",
			"subject": f"{doc.doctype} {doc.name} memiliki outstanding belum di bayar",
			"for_user": user,
			"type": "Alert",
			"document_type": doc.doctype,
			"document_name": doc.name
		}).insert(ignore_permissions=True)

		print("Notification dibuat:", notification.name)

		notification.notify_update()

		frappe.publish_realtime(
			event="notification",
			message={"type": "Alert"},
			user=user
		)



def test_check_payment_notification():
	pass
	# doc = frappe.get_doc("Purchase Invoice", "ACC-PINV-2026-00040")

	# check_payment_notification(doc, "on_submit")

	# print("TEST SELESAI")

def update_pesangon_from_payment(doc, method):

	if doc.tipe_transfer != "Salary Slip":
		return

	for row in doc.payment_voucher_salary_slip:
		slip_name = row.salary_slip
		slip = frappe.get_doc("Salary Slip", slip_name)

		if slip.tipe_salary != "Pesangon" or not slip.pesangon_doc:
			continue

		slip.update_pesangon_payment_status()

def pasang_nota_piutang(doc, method):
	if doc.get("nota_piutang_pemenuhan_kontrak"):
		nota_piutang = doc.nota_piutang_pemenuhan_kontrak

		# Ambil semua Payment Entry yang sudah submit dan terhubung ke nota yang sama
		payment_entries = frappe.get_all(
			"Payment Entry",
			filters={
				"nota_piutang_pemenuhan_kontrak": nota_piutang,
				"docstatus": 1  # submitted
			},
			fields=["name"]
		)

		# Ambil dokumen Nota Piutang
		nota_doc = frappe.get_doc("Nota Piutang", nota_piutang)

		# Kosongkan dulu list_payment_voucher sebelum diisi ulang
		nota_doc.set("list_payment_voucher", [])

		# Tambahkan setiap Payment Entry ke child table
		for pe in payment_entries:
			nota_doc.append("list_payment_voucher", {
				"payment_voucher": pe["name"]
			})

		nota_doc.save(ignore_permissions=True)
	
def buat_nota_piutang(doc, method):
	if doc.get("apakah_dp_kontrak") == 1 and doc.get("no_kontrak_penjualan"):
		if doc.payment_type != "Receive":
			return

		if not doc.no_kontrak_penjualan:
			return

		if doc.reference_no and frappe.db.exists("Nota Piutang", doc.reference_no):
			return

		# Cegah duplikat
		existing = frappe.db.exists("Nota Piutang", {"payment_entry": doc.name})

		ppn_total = sum(abs(d.amount) for d in doc.get("deductions") or [])
		nilai_dp  = doc.paid_amount - ppn_total

		np = frappe.new_doc("Nota Piutang")
		np.tipe           = "Nota DP"
		np.date           = doc.posting_date
		np.no_kontrak     = doc.no_kontrak_penjualan
		np.company        = doc.company
		np.akun_uang_muka = doc.paid_from
		np.akun_kas_bank  = doc.paid_to
		np.nilai_dp       = nilai_dp
		np.payment_entry  = doc.name
		np.dibuat_dari_payment_voucher = 1

		np.insert(ignore_permissions=True)
		np.submit()

		
# def set_no_rekening(doc, method):

# 	bank_account = frappe.db.get_value(
# 		"Bank Account",
# 		{
# 			"account": doc.paid_from
# 		},
# 		["bank_account_no", "bank"],
# 		as_dict=True
# 	)

# 	if bank_account:
# 		doc.no_rekening_asal = (
# 			bank_account.bank_account_no
# 		)

# 	result = get_no_rekening(
# 		party_type=doc.party_type,
# 		party=doc.party,
# 		paid_to=doc.paid_to,
# 		tipe_transfer=doc.tipe_transfer,
# 		permintaan_dana_operasional=doc.permintaan_dana_operasional,
# 		payment_type=doc.payment_type,
# 		no_payroll_entry=doc.get("no_payroll_entry")
# 	)

# 	# tagihan Potongan / BPJS dibayar ke rekening dokumen asalnya, bukan rekening unit
# 	from sth.hr_customize.pembayaran_payroll import tujuan_transfer

# 	bank_tujuan, no_rekening_tujuan = tujuan_transfer(doc)
# 	if no_rekening_tujuan:
# 		result["no_rekening_tujuan"] = no_rekening_tujuan
# 		result["bank_tujuan"] = bank_tujuan
# 		doc.bank_tujuan = bank_tujuan

# 	doc.no_rekening = None
# 	doc.nama_bank = None
# 	doc.nama_pemilik_rekening = result.get("nama_pemilik_rekening")

# 	# special handling internal employee
# 	if (
# 		doc.party_type == "Employee"
# 		and doc.internal_employee
# 	):

# 		reference = None

# 		if doc.references:
# 			reference = doc.references[0]

# 		if (
# 			reference
# 			and reference.reference_doctype
# 			and reference.reference_name
# 		):

# 			no_rekening_tujuan = ""

# 			if frappe.get_meta(reference.reference_doctype).has_field("no_rekening_tujuan"):
# 				no_rekening_tujuan = frappe.db.get_value(
# 					reference.reference_doctype,
# 					reference.reference_name,
# 					"no_rekening_tujuan"
# 				) or ""

# 			if no_rekening_tujuan:

# 				bank_account = frappe.db.get_value(
# 					"Bank Account",
# 					no_rekening_tujuan,
# 					[
# 						"bank_account_no",
# 						"bank"
# 					],
# 					as_dict=True
# 				)

# 				if bank_account:

# 					doc.no_rekening_tujuan = (
# 						bank_account.bank_account_no
# 					)

# 					doc.bank_tujuan = (
# 						bank_account.bank
# 					)

# 				if not doc.bill_no: 
# 					doc.bill_no = (
# 						no_rekening_tujuan
# 					)

# 	else:

# 		if result.get("no_rekening"):
# 			doc.no_rekening = (
# 				result["no_rekening"]
# 			)

# 		if result.get("nama_bank"):
# 			doc.nama_bank = (
# 				result["nama_bank"]
# 			)

# 	if result.get("no_rekening_tujuan"):
# 		doc.no_rekening_tujuan = (
# 			result["no_rekening_tujuan"]
# 		)

# 		if not doc.bill_no: 
# 			doc.bill_no = (
# 				result["no_rekening_tujuan"]
# 			)

# 	if result.get("bank_tujuan"):
# 		doc.bank_tujuan = (
# 			result["bank_tujuan"]
# 		)

# 	doc.beneficary_account = (doc.no_rekening) or (doc.no_rekening_tujuan)

# 	doc.beneficary_bank = (doc.nama_bank) or (doc.bank_tujuan)

def normalize_rekening(value):
	return "".join(c for c in (value or "") if c.isdigit())


def set_no_rekening(doc, method):

	bank_account = frappe.db.get_value(
		"Bank Account",
		{
			"account": doc.paid_from
		},
		["bank_account_no", "bank"],
		as_dict=True
	)

	if bank_account:
		doc.no_rekening_asal = normalize_rekening(
			bank_account.bank_account_no
		)

	result = get_no_rekening(
		party_type=doc.party_type,
		party=doc.party,
		paid_to=doc.paid_to,
		tipe_transfer=doc.tipe_transfer,
		permintaan_dana_operasional=doc.permintaan_dana_operasional,
		payment_type=doc.payment_type,
		no_payroll_entry=doc.get("no_payroll_entry")
	)

	# tagihan Potongan / BPJS dibayar ke rekening dokumen asalnya, bukan rekening unit
	from sth.hr_customize.pembayaran_payroll import tujuan_transfer

	bank_tujuan, no_rekening_tujuan = tujuan_transfer(doc)

	if no_rekening_tujuan:
		result["no_rekening_tujuan"] = no_rekening_tujuan
		result["bank_tujuan"] = bank_tujuan
		doc.bank_tujuan = bank_tujuan

	doc.no_rekening = None
	doc.nama_bank = None
	doc.nama_pemilik_rekening = result.get("nama_pemilik_rekening")

	# special handling internal employee
	if (
		doc.party_type == "Employee"
		and doc.internal_employee
	):

		reference = None

		if doc.references:
			reference = doc.references[0]

		if (
			reference
			and reference.reference_doctype
			and reference.reference_name
		):

			no_rekening_tujuan = ""

			if frappe.get_meta(reference.reference_doctype).has_field(
				"no_rekening_tujuan"
			):
				no_rekening_tujuan = frappe.db.get_value(
					reference.reference_doctype,
					reference.reference_name,
					"no_rekening_tujuan"
				) or ""

			if no_rekening_tujuan:

				bank_account = frappe.db.get_value(
					"Bank Account",
					no_rekening_tujuan,
					[
						"bank_account_no",
						"bank"
					],
					as_dict=True
				)

				if bank_account:

					doc.no_rekening_tujuan = normalize_rekening(
						bank_account.bank_account_no
					)

					doc.bank_tujuan = (
						bank_account.bank
					)

				if not doc.bill_no:
					doc.bill_no = (
						no_rekening_tujuan
					)

	else:

		if result.get("no_rekening"):
			doc.no_rekening = normalize_rekening(
				result["no_rekening"]
			)

		if result.get("nama_bank"):
			doc.nama_bank = (
				result["nama_bank"]
			)

	if result.get("no_rekening_tujuan"):
		doc.no_rekening_tujuan = normalize_rekening(
			result["no_rekening_tujuan"]
		)

		if not doc.bill_no:
			doc.bill_no = (
				result["no_rekening_tujuan"]
			)

	if result.get("bank_tujuan"):
		doc.bank_tujuan = (
			result["bank_tujuan"]
		)

	doc.beneficary_account = normalize_rekening(
		doc.no_rekening or doc.no_rekening_tujuan
	)

	doc.beneficary_bank = (
		doc.nama_bank
		or doc.bank_tujuan
	)

	sync_no_rekening_tujuan_2(doc)

@frappe.whitelist()
def get_no_rekening(party_type=None, party=None, 
					paid_to=None, tipe_transfer=None, 
					permintaan_dana_operasional=None, payment_type=None,
					no_payroll_entry=None):

	result = {
		"no_rekening": None,
		"nama_bank": None,
		"no_rekening_tujuan": None,
		"bank_tujuan": None,
		"nama_pemilik_rekening": None
	}

	from sth.overrides.payroll_entry import rekening_unit_payroll

	rekening_payroll = None
	if (
		payment_type == "Internal Transfer"
		and tipe_transfer == "Payroll Entry"
		and no_payroll_entry
	):
		rekening_payroll = rekening_unit_payroll(no_payroll_entry)

	if (
		payment_type == "Internal Transfer"
		and tipe_transfer == "PDO"
		and permintaan_dana_operasional
	):

		unit = frappe.db.get_value(
			"Permintaan Dana Operasional",
			permintaan_dana_operasional,
			"unit"
		)

		if unit:

			default_bank_account = frappe.db.get_value(
				"Unit",
				unit,
				"default_bank_account"
			)

			if default_bank_account:

				bank_account = frappe.db.get_value(
					"Bank Account",
					default_bank_account,
					["bank_account_no", "bank"],
					as_dict=True
				)

				if bank_account:

					result["no_rekening_tujuan"] = (
						bank_account.bank_account_no
					)

					result["bank_tujuan"] = (
						bank_account.bank
					)

	elif rekening_payroll:

		# gaji unit dibayar dari rekening TJHO ke rekening unit payroll-nya
		result["no_rekening_tujuan"] = (
			rekening_payroll.bank_account_no
		)

		result["bank_tujuan"] = (
			rekening_payroll.bank
		)

	elif paid_to:

		bank_account = frappe.db.get_value(
			"Bank Account",
			{
				"account": paid_to
			},
			["bank_account_no", "bank"],
			as_dict=True
		)

		if bank_account:

			result["no_rekening_tujuan"] = (
				bank_account.bank_account_no
			)

			result["bank_tujuan"] = (
				bank_account.bank
			)

	if party_type and party:

		if party_type == "Employee":

			employee = frappe.db.get_value(
				"Employee",
				party,
				["bank_ac_no", "nama_bank"],
				as_dict=True
			)

			if employee:

				result["no_rekening"] = (
					employee.bank_ac_no
				)

				result["nama_bank"] = (
					employee.nama_bank
				)

		elif party_type == "Supplier":

			supplier_banks = frappe.get_all(
				"Data Bank Supplier",
				filters={
					"parent": party,
					"parenttype": "Supplier",
					"status_bank": "Aktif"
				},
				fields=["no_rekening", "nama_bank", "atas_nama", "default"],
				order_by="idx asc"
			)

			# rekening Default = Ya didahulukan kalau supplier punya lebih dari satu
			supplier_bank = next(
				(b for b in supplier_banks if b.default == "Ya"),
				supplier_banks[0] if supplier_banks else None
			)

			if supplier_bank:

				result["no_rekening"] = (
					supplier_bank.no_rekening
				)

				result["nama_bank"] = (
					supplier_bank.nama_bank
				)

				result["nama_pemilik_rekening"] = (
					supplier_bank.atas_nama
				)

				# yang tampil di form Payment Voucher adalah field *_tujuan
				if supplier_bank.no_rekening:
					result["no_rekening_tujuan"] = (
						supplier_bank.no_rekening
					)

				if supplier_bank.nama_bank:
					result["bank_tujuan"] = (
						supplier_bank.nama_bank
					)

		elif party_type == "Daftar Masyarakat":

			# pemilik lahan yang dibayar lewat Ganti Rugi Lahan
			masyarakat = frappe.db.get_value(
				"Daftar Masyarakat",
				party,
				["npr", "norek", "nama_bank"],
				as_dict=True
			)

			if masyarakat:

				result["nama_pemilik_rekening"] = (
					masyarakat.npr
				)

				if masyarakat.norek:
					result["no_rekening_tujuan"] = (
						masyarakat.norek
					)

				if masyarakat.nama_bank:
					result["bank_tujuan"] = (
						masyarakat.nama_bank
					)

	return result

# Field total per tabel PDO. "revised" dipakai kalau terisi, kalau tidak jatuh
# ke "normal" — plafon hasil revisi yang menang.
TABLE_TOTAL_FIELDS = {
	"pdo_bahan_bakar": {
		"revised": "revised_price_total",
		"normal": "price_total"
	},
	"pdo_perjalanan_dinas": {
		"revised": "revised_total",
		"normal": "total"
	},
	"pdo_kas": {
		"revised": "revised_total",
		"normal": "total"
	}
}


def nama_tabel_pdo(tipe_pdo):
	"""Contoh: "Bahan Bakar" -> "pdo_bahan_bakar"."""
	return "pdo_" + (tipe_pdo or "").lower().replace(" ", "_")


def ambil_plafon_pdo(no_pdo, tipe_pdo, penerima):
	"""Total yang dianggarkan PDO untuk satu penerima pada satu tipe.

	Mengembalikan None kalau tipe_pdo tidak dikenali; pemanggil yang memutuskan
	apakah itu perlu dilempar sebagai error atau cukup dilewati.
	"""
	table_name = nama_tabel_pdo(tipe_pdo)
	field_config = TABLE_TOTAL_FIELDS.get(table_name)
	if not field_config:
		return None

	# Diimpor di sini supaya tidak terjadi impor melingkar dengan modul PDO.
	from sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional import cari_employee

	pdo_doc = frappe.get_doc("Permintaan Dana Operasional", no_pdo)

	total = 0
	for pdo_row in pdo_doc.get(table_name) or []:
		# Kolom Pengguna di PDO bertipe Data dan biasanya berisi nama pegawai,
		# sedangkan penerima di Payment Entry sudah berupa ID Employee hasil
		# cari_employee(). Dicocokkan lewat jalur yang sama, kalau tidak plafonnya
		# selalu terbaca 0 dan setiap realisasi dianggap melebihi batas.
		if pdo_row.employee == penerima or cari_employee(pdo_row.employee) == penerima:
			total += (
				getattr(pdo_row, field_config["revised"], 0)
				or getattr(pdo_row, field_config["normal"], 0)
				or 0
			)

	return total


def total_realisasi_lain(no_pdo, tipe_pdo, penerima, exclude_pe):
	"""Total yang sudah direalisasi Payment Entry lain yang sudah tersubmit.

	Yang dijumlahkan total per baris, bukan paid_amount milik PE-nya: satu PE
	bisa memuat banyak baris untuk PDO maupun penerima yang berbeda-beda.

	Untuk Bahan Bakar `penerima` di sini berisi pengguna (lihat kunci_pengguna):
	dicocokkan ke item_barang, dan baris lama tanpa item_barang lewat penerimanya.
	"""
	if tipe_pdo == "Bahan Bakar":
		from sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional import cari_employee

		hasil = frappe.db.sql("""
			select coalesce(sum(baris.total), 0)
			from `tabPayment Voucher Kas PDO` baris
			inner join `tabPayment Entry` pe on pe.name = baris.parent
			where baris.parenttype = 'Payment Entry'
				and baris.no_pdo = %(no_pdo)s
				and baris.tipe_pdo = %(tipe)s
				and (
					baris.item_barang = %(pengguna)s
					or (coalesce(baris.item_barang, '') = ''
						and baris.penerima in %(penerima)s)
				)
				and pe.docstatus = 1
				and pe.name != %(exclude)s
		""", {
			"no_pdo": no_pdo,
			"tipe": tipe_pdo,
			"pengguna": penerima,
			"penerima": tuple({penerima, cari_employee(penerima) or penerima}),
			"exclude": exclude_pe or "",
		})

		return flt(hasil[0][0]) if hasil else 0

	hasil = frappe.db.sql("""
		select coalesce(sum(baris.total), 0)
		from `tabPayment Voucher Kas PDO` baris
		inner join `tabPayment Entry` pe on pe.name = baris.parent
		where baris.parenttype = 'Payment Entry'
			and baris.no_pdo = %s
			and baris.tipe_pdo = %s
			and baris.penerima = %s
			and pe.docstatus = 1
			and pe.name != %s
	""", (no_pdo, tipe_pdo, penerima, exclude_pe or ""))

	return flt(hasil[0][0]) if hasil else 0


def kelompokkan_baris_pdo(doc, hanya_dari_pdo=False):
	"""Jumlahkan baris grid per (no_pdo, tipe_pdo, penerima).

	Plafon di PDO disimpan per penerima, bukan per baris, jadi perbandingan apa
	pun harus dilakukan atas jumlah per penerima — satu penerima bisa muncul di
	beberapa baris grid sekaligus.

	hanya_dari_pdo=True menyisakan baris hasil tarik dari PDO saja; dipakai
	set_realisasi_tambahan, yang baris manualnya sudah tertangkap lebih dulu.
	"""
	per_penerima = {}

	for row in doc.get("payment_voucher_kas_pdo") or []:
		if (row.tipe_pdo or "").lower() == "dana cadangan":
			# Dana cadangan memang tidak berplafon.
			continue

		if row.tipe_pdo == "Kas" and row.pdo_child_name:
			# Plafon Kas melekat ke baris List Kas, bukan ke orang: penerimanya
			# bisa saja kebetulan tercatat di baris lain (mis. Tunjangan Pembantu),
			# sehingga plafon orang itu yang terbaca. Batas baris Kas dijaga
			# validate_sisa_baris_kas.
			continue

		if hanya_dari_pdo and not row.pdo_child_name:
			continue

		pengguna = kunci_pengguna(row)
		if not (row.no_pdo and pengguna):
			# Baris gabungan per nama barang yang penerimanya lebih dari satu.
			# Plafon di PDO disimpan per pegawai, jadi baris begini tidak punya
			# pembanding — memaksakannya menghasilkan plafon 0 dan peringatan
			# "melebihi batas" yang selalu keliru.
			continue

		kunci = (row.no_pdo, row.tipe_pdo, pengguna)
		per_penerima[kunci] = per_penerima.get(kunci, 0) + flt(row.total)

	return per_penerima


def kunci_pengguna(row):
	"""Pengguna di PDO yang plafonnya dipakai baris PV ini.

	Bahan Bakar ditarik per Pengguna List Bahan Bakar dan pengguna itu tersimpan
	di item_barang. Penerima uangnya bisa orang lain: jatah BKO KOREM, misalnya,
	diterimakan lewat seorang staf yang juga punya baris Tunjangan BBM sendiri.
	Mencocokkan lewat penerima membuat plafon staf itu yang terbaca, tidak sama
	dengan Total Plafon PDO di form yang mencocokkan lewat item_barang.
	"""
	if row.tipe_pdo == "Bahan Bakar" and row.item_barang:
		return row.item_barang

	return row.penerima


def validate_payment_voucher_kas_pdo(doc, method=None):
	"""Peringatkan kalau realisasi seorang penerima melewati plafonnya di PDO.

	Peringatan muncul sekali per penerima, bukan sekali per baris grid.
	Pemakaian Dana Cadangan juga di luar PDO, jadi ikut diberi peringatan.
	"""
	dana_cadangan = {}
	for row in doc.get("payment_voucher_kas_pdo") or []:
		if (row.tipe_pdo or "").lower() == "dana cadangan" and row.no_pdo:
			dana_cadangan[row.no_pdo] = dana_cadangan.get(row.no_pdo, 0) + flt(row.total)

	for no_pdo, total in dana_cadangan.items():
		frappe.msgprint(
			f"Pemakaian Dana Cadangan pada PDO <b>{no_pdo}</b> termasuk di luar PDO.<br>"
			f"Akan masuk ke non PDO sejumlah: <b>{frappe.format(total, 'Currency')}</b><br>"
		)

	for (no_pdo, tipe_pdo, penerima), total_doc_ini in kelompokkan_baris_pdo(doc).items():
		# Plafon dihitung helper yang sama dengan set_realisasi_tambahan supaya
		# kedua tempat memakai angka batas yang persis sama.
		total_harga_pdo = ambil_plafon_pdo(no_pdo, tipe_pdo, penerima)
		if total_harga_pdo is None:
			frappe.throw(f"Tipe PDO <b>{tipe_pdo}</b> tidak dikenali.")

		total_sudah_dibayar = total_realisasi_lain(no_pdo, tipe_pdo, penerima, doc.name)
		total_keseluruhan = total_sudah_dibayar + total_doc_ini

		# Dibulatkan dulu supaya selisih pecahan sen tidak dianggap kelebihan.
		if flt(total_keseluruhan, 2) <= flt(total_harga_pdo, 2):
			continue

		# Kunci Bahan Bakar berisi nama pengguna di PDO (lihat kunci_pengguna),
		# kecuali baris lama yang masih memakai ID Employee penerima.
		label = "penerima" if frappe.db.exists("Employee", penerima) else "pengguna"
		# frappe.format Currency sudah membawa simbol "Rp".
		frappe.msgprint(
			f"Total pembayaran untuk {label} <b>{penerima}</b> "
			f"pada PDO <b>{no_pdo}</b> ({tipe_pdo}) "
			f"melebihi batas yang ditentukan.<br>"
			f"Total PDO: <b>{frappe.format(total_harga_pdo, 'Currency')}</b><br>"
			f"Sudah dibayar: <b>{frappe.format(total_sudah_dibayar, 'Currency')}</b><br>"
			f"Akan dibayar sekarang: <b>{frappe.format(total_doc_ini, 'Currency')}</b><br>"
			f"Akan masuk ke non PDO sejumlah: <b>{frappe.format(total_keseluruhan - total_harga_pdo, 'Currency')}</b><br>"
		)


def hitung_total_sudah_realisasi(rows, exclude_pe=None):
	"""Total PV lain (tersubmit) untuk PDO + Tipe PDO + Item Barang yang sama.

	Baris tanpa Item Barang (tipe selain Kas/Bahan Bakar) dicocokkan per PDO +
	Tipe PDO saja. Baris PV dijumlahkan sekali walau cocok dengan beberapa kunci.
	"""
	kunci = set()
	for row in rows or []:
		no_pdo = row.get("no_pdo")
		tipe_pdo = row.get("tipe_pdo")
		if no_pdo and tipe_pdo:
			kunci.add((no_pdo, tipe_pdo, row.get("item_barang") or None))

	terhitung = {}
	for no_pdo, tipe_pdo, item_barang in kunci:
		kondisi_item = "and baris.item_barang = %(item)s" if item_barang else ""
		for nama, total in frappe.db.sql(
			"""
			select baris.name, baris.total
			from `tabPayment Voucher Kas PDO` baris
			inner join `tabPayment Entry` pe on pe.name = baris.parent
			where baris.parenttype = 'Payment Entry'
				and baris.no_pdo = %(no_pdo)s
				and baris.tipe_pdo = %(tipe)s
				{0}
				and pe.docstatus = 1
				and pe.name != %(exclude)s
			""".format(kondisi_item),
			{"no_pdo": no_pdo, "tipe": tipe_pdo, "item": item_barang, "exclude": exclude_pe or ""},
		):
			terhitung[nama] = flt(total)

	return flt(sum(terhitung.values()))


@frappe.whitelist()
def get_total_sudah_realisasi(rows, payment_entry=None):
	"""Untuk form: angka yang sama dengan set_total_sudah_realisasi, sebelum disimpan."""
	return hitung_total_sudah_realisasi(frappe.parse_json(rows) or [], payment_entry)


def set_total_sudah_realisasi(doc, method=None):
	if not doc.meta.has_field("total_sudah_realisasi"):
		return

	if doc.tipe_transfer != "Realisasi PDO":
		doc.total_sudah_realisasi = 0
		return

	doc.total_sudah_realisasi = hitung_total_sudah_realisasi(
		doc.get("payment_voucher_kas_pdo") or [], doc.name
	)


def baris_pdo_cocok(tipe_pdo, pdo_row, item_barang):
	"""Apakah baris PDO masuk ke kunci item_barang baris PV.

	item_barang di PV berisi nama barang (Jenis) untuk Kas, atau isi kolom
	Pengguna kalau ditarik per pengguna. Tanpa item_barang semua baris tipe itu
	ikut, sama dengan hitung_total_sudah_realisasi.
	"""
	if not item_barang:
		return True

	if pdo_row.get("employee") == item_barang:
		return True

	return tipe_pdo == "Kas" and pdo_row.get("type") == item_barang


def hitung_total_plafon_pdo(rows):
	"""Total plafon di PDO untuk PDO + Tipe PDO + Item Barang yang ada di baris PV.

	Pasangan dari Total Sudah Direalisasi: kuncinya sama, hanya sumbernya baris
	PDO, bukan baris PV lain. Nilai revisi yang menang. Baris PDO dihitung sekali
	walau cocok dengan beberapa kunci.
	"""
	from sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional import (
		TIPE_MAPPING,
	)

	kunci = set()
	for row in rows or []:
		no_pdo = row.get("no_pdo")
		tipe_pdo = row.get("tipe_pdo")
		if no_pdo and tipe_pdo in TIPE_MAPPING:
			kunci.add((no_pdo, tipe_pdo, row.get("item_barang") or None))

	pdo_docs = {}
	terhitung = {}
	for no_pdo, tipe_pdo, item_barang in kunci:
		if no_pdo not in pdo_docs:
			pdo_docs[no_pdo] = frappe.get_doc("Permintaan Dana Operasional", no_pdo)

		mapping = TIPE_MAPPING[tipe_pdo]
		for pdo_row in pdo_docs[no_pdo].get(mapping["child_table"]) or []:
			if not baris_pdo_cocok(tipe_pdo, pdo_row, item_barang):
				continue
			terhitung[pdo_row.name] = flt(pdo_row.get(mapping["amount_field"])) or flt(
				pdo_row.get(mapping["before_amount_field"])
			)

	return flt(sum(terhitung.values()))


@frappe.whitelist()
def get_total_plafon_pdo(rows):
	"""Untuk form: angka yang sama dengan set_total_plafon_pdo, sebelum disimpan."""
	return hitung_total_plafon_pdo(frappe.parse_json(rows) or [])


def set_total_plafon_pdo(doc, method=None):
	if not doc.meta.has_field("total_plafon_pdo"):
		return

	if doc.tipe_transfer != "Realisasi PDO":
		doc.total_plafon_pdo = 0
		return

	doc.total_plafon_pdo = hitung_total_plafon_pdo(doc.get("payment_voucher_kas_pdo") or [])


def baris_kas_melebihi_sisa(doc):
	"""Baris PV tipe Kas yang nilainya melewati sisa baris List Kas-nya.

	Baris List Kas boleh dibayar bertahap lewat beberapa PV; sisanya dihitung
	setelah PV lain (draft maupun submit). Balikan: daftar dict per baris yang lewat.
	"""
	from sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional import (
		bagikan_total_kas,
		get_terbayar_kas_per_baris,
		plafon_kas_per_baris,
	)

	cache = {}
	hasil = []

	for row in doc.get("payment_voucher_kas_pdo") or []:
		if row.tipe_pdo != "Kas" or not (row.no_pdo and row.pdo_child_name):
			continue

		if row.no_pdo not in cache:
			pdo_doc = frappe.get_doc("Permintaan Dana Operasional", row.no_pdo)
			cache[row.no_pdo] = (
				plafon_kas_per_baris(pdo_doc),
				get_terbayar_kas_per_baris(pdo_doc, exclude_pe=doc.name),
			)

		plafon, terbayar = cache[row.no_pdo]
		anak = [n.strip() for n in row.pdo_child_name.split(",") if n.strip() in plafon]
		if not anak:
			continue

		total_plafon = sum(plafon[n] for n in anak)
		sudah = sum(flt(terbayar.get(n)) for n in anak)
		sisa = flt(total_plafon - sudah, 2)

		if flt(row.total, 2) > sisa:
			hasil.append({
				"row": row,
				"plafon": total_plafon,
				"sudah": sudah,
				"sisa": max(sisa, 0),
			})

		bagikan_total_kas(row.pdo_child_name, row.total, plafon, terbayar)

	return hasil


def validate_sisa_baris_kas(doc, method=None):
	"""Peringatkan baris PV Kas yang melewati sisa List Kas.

	Tidak diblok: realisasi di atas plafon tetap boleh, tapi PV-nya ditandai
	Realisasi Tambahan (lihat set_realisasi_tambahan) supaya lewat jalur approval
	tambahan.
	"""
	for lewat in baris_kas_melebihi_sisa(doc):
		row = lewat["row"]
		frappe.msgprint(
			_(
				"Baris #{0} ({1}) melebihi sisa List Kas di PDO {2}.<br>"
				"Plafon: <b>{3}</b><br>Sudah ditarik PV lain: <b>{4}</b><br>"
				"Sisa: <b>{5}</b>, diisi: <b>{6}</b>.<br>"
				"PV ini ditandai Realisasi Tambahan."
			).format(
				row.idx,
				row.item_barang or "",
				row.no_pdo,
				frappe.format_value(lewat["plafon"], {"fieldtype": "Currency"}),
				frappe.format_value(lewat["sudah"], {"fieldtype": "Currency"}),
				frappe.format_value(lewat["sisa"], {"fieldtype": "Currency"}),
				frappe.format_value(row.total, {"fieldtype": "Currency"}),
			),
			indicator="orange",
		)


def total_pv_lain_pdo(no_pdo, exclude_pe=None):
	"""Jumlah paid_amount PV lain yang tersubmit dan menarik PDO ini.

	Setiap PV dihitung sekali walau barisnya ke PDO yang sama lebih dari satu.
	Dasarnya sama dengan outstanding_amount di PDO (recalculate_pdo_outstanding).
	"""
	return flt(frappe.db.sql(
		"""
		select sum(pe.paid_amount)
		from `tabPayment Entry` pe
		where pe.docstatus = 1
			and pe.name != %(exclude)s
			and exists (
				select 1 from `tabPayment Voucher Kas PDO` baris
				where baris.parent = pe.name
					and baris.parenttype = 'Payment Entry'
					and baris.no_pdo = %(no_pdo)s
			)
		""",
		{"no_pdo": no_pdo, "exclude": exclude_pe or ""},
	)[0][0])


def validate_total_tidak_melebihi_outstanding_pdo(doc, method=None):
	"""Tolak PV yang membuat realisasi PDO melewati Grand Total PDO.

	Berbeda dengan plafon per penerima atau per baris List Kas (yang cukup
	diperingatkan dan ditandai Realisasi Tambahan), batas ini keras: seluruh PV
	yang menarik satu PDO tidak boleh melebihi Grand Total PDO-nya.
	"""
	pdo_list = []
	for row in doc.get("payment_voucher_kas_pdo") or []:
		if row.no_pdo and row.no_pdo not in pdo_list:
			pdo_list.append(row.no_pdo)

	for no_pdo in pdo_list:
		grand_total = flt(frappe.db.get_value("Permintaan Dana Operasional", no_pdo, "grand_total_pdo"))
		sudah = total_pv_lain_pdo(no_pdo, doc.name)
		sisa = flt(grand_total - sudah, 2)

		if flt(doc.paid_amount, 2) <= sisa:
			continue

		frappe.throw(
			_(
				"Total PV melebihi outstanding PDO <b>{0}</b>.<br>"
				"Grand Total PDO: <b>{1}</b><br>"
				"Sudah ditarik PV lain: <b>{2}</b><br>"
				"Outstanding: <b>{3}</b><br>"
				"Paid Amount PV ini: <b>{4}</b>"
			).format(
				no_pdo,
				frappe.format_value(grand_total, {"fieldtype": "Currency"}),
				frappe.format_value(sudah, {"fieldtype": "Currency"}),
				frappe.format_value(max(sisa, 0), {"fieldtype": "Currency"}),
				frappe.format_value(doc.paid_amount, {"fieldtype": "Currency"}),
			),
			title=_("Melebihi Outstanding PDO"),
		)


def ada_baris_melebihi_plafon(doc):
	"""True kalau ada penerima, atau baris List Kas, yang realisasinya melewati plafon di PDO."""
	if baris_kas_melebihi_sisa(doc):
		return True

	for (no_pdo, tipe_pdo, penerima), total_doc_ini in kelompokkan_baris_pdo(doc, hanya_dari_pdo=True).items():
		plafon = ambil_plafon_pdo(no_pdo, tipe_pdo, penerima)
		if plafon is None:
			continue

		sudah_dibayar = total_realisasi_lain(no_pdo, tipe_pdo, penerima, doc.name)

		# Dibulatkan dulu supaya selisih pecahan sen tidak dianggap kelebihan.
		if flt(sudah_dibayar + total_doc_ini, 2) > flt(plafon, 2):
			return True

	return False


def set_realisasi_tambahan(doc, method=None):
	"""Tandai Realisasi PDO yang pada akhirnya mengisi tabel NON PDO.

	Dua hal yang dihitung tambahan, keduanya berakhir sama di NON PDO:

	1. Baris yang ditambah manual di grid. Baris hasil tarik dari PDO selalu
	   membawa pdo_child_name, yang manual tidak, dan baris begitulah yang saat
	   submit dicatat ke NON PDO oleh kurangi_outstanding_per_tipe.
	2. Baris yang memang berasal dari PDO tapi nilainya, digabung realisasi
	   sebelumnya, melewati plafon penerima di PDO. Kelebihannya juga jatuh ke
	   NON PDO, jadi tidak masuk akal kalau jalur approval-nya lebih longgar
	   daripada nomor 1.

	Selain itu baris Dana Cadangan selalu dihitung di luar PDO: dana cadangan
	tidak berplafon, jadi pemakaiannya diperlakukan sama dengan realisasi
	tambahan. Barisnya tetap tercatat sebagai Dana Cadangan di PDO, tidak
	dipindah ke NON PDO.

	Penanda ini yang dipakai Workflow Approval Payment Voucher untuk memilih
	jalur approval.
	"""
	if not doc.meta.has_field("realisasi_tambahan"):
		return

	tambahan = 0

	if doc.tipe_transfer == "Realisasi PDO":
		baris = doc.get("payment_voucher_kas_pdo") or []

		if any(not row.pdo_child_name for row in baris):
			tambahan = 1
		elif any((row.tipe_pdo or "").lower() == "dana cadangan" for row in baris):
			tambahan = 1
		elif ada_baris_melebihi_plafon(doc):
			tambahan = 1

	doc.realisasi_tambahan = tambahan


# Nominal tepat di belakang "nama barang: ", mis. "Rp 7,000,000.00" atau "7.000.000".
# Dikunci di awal supaya angka di kata-kata tambahan ("coba 1 2 3") tidak ikut diganti.
POLA_NOMINAL_NOTE = re.compile(r"^\s*(?:(?:Rp|IDR)\.?\s?)?-?\d(?:[\d.,]*\d)?")


def set_note_from_purchase_invoice(doc, method=None):
	"""Keterangan berisi Keterangan (atau nama barang) tiap Purchase Invoice di references, diisi saat save.

	Pengisian di form (reference_name) dan di get_payment_entry tidak jalan untuk PE
	yang references-nya diisi lewat Get Outstanding Invoices, upload, atau API.
	Formatnya sama, satu baris per invoice "PINV: barang, barang". Baris milik invoice
	yang sudah ada ditimpa, invoice yang belum ada ditambahkan di bawah, dan teks lain
	yang diketik user dibiarkan.
	"""
	invoices = []
	for ref in doc.get("references") or []:
		if ref.reference_doctype == "Purchase Invoice" and ref.reference_name and ref.reference_name not in invoices:
			invoices.append(ref.reference_name)

	if not invoices:
		return

	nama_barang = {}
	for item in frappe.get_all(
		"Purchase Invoice Item",
		filters={"parenttype": "Purchase Invoice", "parent": ["in", invoices]},
		fields=["parent", "item_name", "item_code"],
		order_by="parent, idx",
	):
		nama = item.item_name or item.item_code
		daftar = nama_barang.setdefault(item.parent, [])

		# barang yang sama di beberapa baris invoice cukup ditulis sekali
		if nama and nama not in daftar:
			daftar.append(nama)

	keterangan_invoice = dict(
		frappe.get_all(
			"Purchase Invoice", filters={"name": ["in", invoices]}, fields=["name", "keterangan"], as_list=True
		)
	)

	baris_invoice = {}
	for inv in invoices:
		isi = isi_note_purchase_invoice(keterangan_invoice.get(inv), nama_barang.get(inv))
		if isi:
			baris_invoice[inv] = "{0}: {1}".format(inv, isi)
	if not baris_invoice:
		return

	baris_note = []
	for baris in doc.note.split("\n") if doc.get("note") else []:
		inv = next((i for i in baris_invoice if baris.startswith(i + ": ")), None)
		baris_note.append(baris_invoice.pop(inv) if inv else baris)

	baris_note.extend(baris_invoice.values())
	doc.note = "\n".join(baris_note)


def isi_note_purchase_invoice(keterangan, nama_barang):
	"""Isi baris "PINV: ..." di Keterangan PV: Keterangan invoice kalau diisi, nama barang kalau kosong.

	Keterangan invoice dirapatkan jadi satu baris, karena baris note dicocokkan ulang
	lewat awalan "PINV: " tiap save; enter di dalamnya akan memecah baris invoice itu.
	"""
	keterangan = " ".join((keterangan or "").split())
	if keterangan:
		return keterangan

	return ", ".join(nama_barang or [])


def sync_note_nama_barang(doc, method=None):
	"""Nominal per nama barang di Keterangan mengikuti grid yang tersimpan.

	Keterangan "nama barang: nominal" cuma ditulis sekali saat Realisasi PDO
	Kas ditarik (build_baris_realisasi), jadi nominal yang diubah di grid
	sesudahnya tidak pernah ikut. Hanya baris yang namanya cocok dengan
	item_barang di grid yang ditimpa nominalnya; teks lain dibiarkan.
	"""
	if doc.tipe_transfer != "Realisasi PDO" or not doc.get("note"):
		return

	total_per_barang = {}
	for row in doc.get("payment_voucher_kas_pdo") or []:
		if row.tipe_pdo != "Kas" or not row.item_barang:
			continue

		total_per_barang[row.item_barang] = flt(total_per_barang.get(row.item_barang)) + flt(row.total)

	if not total_per_barang:
		return

	# Nama terpanjang dicocokkan dulu supaya "Token" tidak memakan "Token Listrik: ..."
	nama_urut = sorted(total_per_barang, key=len, reverse=True)

	baris_note = []
	for baris in doc.note.split("\n"):
		nama = next((n for n in nama_urut if baris.startswith(n + ": ")), None)
		if nama:
			# Cuma nominal sesudah "nama: " yang diganti. Kata-kata yang ditambahkan
			# user di belakangnya tetap dibiarkan.
			nominal = frappe.format_value(total_per_barang[nama], {"fieldtype": "Currency"})
			sisa = baris[len(nama) + 2:]
			sisa_baru, diganti = POLA_NOMINAL_NOTE.subn(lambda m: nominal, sisa, count=1)
			if not diganti:
				sisa_baru = "{0} {1}".format(nominal, sisa).rstrip()

			baris = "{0}: {1}".format(nama, sisa_baru)

		baris_note.append(baris)

	doc.note = "\n".join(baris_note)


def update_payment_voucher_ppd(doc, method=None):
	if not doc.references:
		return

	for ref in doc.references:
		if ref.reference_doctype == "Pertanggungjawaban Perjalanan Dinas":
			try:
				frappe.db.set_value(
						"Pertanggungjawaban Perjalanan Dinas",
						ref.reference_name,
						"payment_voucher",
						doc.name
				)

				frappe.msgprint(f"Updated PPD: {ref.reference_name}")

			except Exception as e:
				frappe.log_error(
					f"Gagal update PPD {ref.reference_name}: {str(e)}",
					"Update Payment Voucher PPD"
				)


def update_realisasi_ppd(doc, method=None):
	"""Tandai / lepas PPD yang dipakai sebagai DP pada Payment Entry Realisasi PDO."""
	ppd = doc.get("pertanggungjawaban_perjalanan_dinas")
	if not ppd:
		return

	terpakai = frappe.db.get_value("Pertanggungjawaban Perjalanan Dinas", ppd, "realisasi_payment_entry")

	if doc.docstatus == 1:
		if terpakai and terpakai != doc.name:
			frappe.throw(
				_("Pertanggungjawaban Perjalanan Dinas {0} sudah direalisasi pada {1}.").format(ppd, terpakai)
			)
		frappe.db.set_value("Pertanggungjawaban Perjalanan Dinas", ppd, "realisasi_payment_entry", doc.name)
	elif terpakai == doc.name:
		frappe.db.set_value("Pertanggungjawaban Perjalanan Dinas", ppd, "realisasi_payment_entry", None)


# @frappe.whitelist()
# def is_mandiri_kcm(account):

# 	if not account:
# 		return False

# 	bank = frappe.db.get_value(
# 		"Bank Account",
# 		{
# 			"account": account
# 		},
# 		"bank"
# 	)

# 	if not bank:
# 		return False

# 	return bool(
# 		frappe.db.get_value(
# 			"Bank",
# 			bank,
# 			"is_mandiri_kca"
# 		)
# 	)

@frappe.whitelist()
def is_mandiri_kcm(account):

    if not account:
        return False

    bank_account = frappe.db.get_value(
        "Bank Account",
        {"account": account},
        ["bank", "intergrated_bank"],
        as_dict=True
    )

    if not bank_account:
        return False

    if not bank_account.intergrated_bank:
        return False

    if not bank_account.bank:
        return False

    return bool(
        frappe.db.get_value(
            "Bank",
            bank_account.bank,
            "is_mandiri_kca"
        )
    )



@frappe.whitelist()
def update_payment_reference(
	payment_entry,
	nomor_referensi_bayar,
	tanggal_bayar,
	bukti_pembayaran=None
):

	doc = frappe.get_doc(
		"Payment Entry",
		payment_entry
	)


	# allow update submitted document
	if doc.docstatus == 1:
		doc.flags.ignore_validate_update_after_submit = True


	doc.nomor_referensi_bayar = nomor_referensi_bayar
	doc.tanggal_bayar = tanggal_bayar


	if bukti_pembayaran:
		doc.bukti_pembayaran = bukti_pembayaran


	doc.save()


	return {
		"name": doc.name,
		"status": "updated"
	}


def set_reference_no(doc, method):

	if doc.docstatus < 1:
		if ((not doc.reference_no) or (doc.reference_no=="-")) :
			doc.reference_no = doc.name
			

def update_uang_muka_employee_advance(doc, method=None):
	"""Tandai uang muka yang dipakai di realisasi PDO supaya tidak terpakai dua kali.

	Nilai yang dipotong di tiap baris realisasi dicatat waktu barisnya dibentuk
	(lihat pakai_uang_muka di permintaan_dana_operasional.py). Di sini angka itu
	ditambahkan ke claimed_amount Employee Advance-nya, dan dikurangi lagi kalau
	Payment Entry-nya dibatalkan — dengan begitu uang muka yang sudah habis
	terpakai berhenti muncul di daftar centangan realisasi berikutnya.

	Uang muka yang lebih besar dari realisasi hanya terpakai sebesar realisasinya;
	sisanya sengaja dibiarkan menggantung sebagai tagihan ke karyawan.
	"""
	arah = -1 if doc.docstatus == 2 else 1

	for employee_advance, amount in _uang_muka_terpakai(doc).items():
		advance = frappe.db.get_value(
			"Employee Advance",
			employee_advance,
			["advance_amount", "claimed_amount", "return_amount"],
			as_dict=True
		)

		if not advance:
			continue

		claimed = flt(advance.claimed_amount) + arah * flt(amount)
		batas = flt(advance.advance_amount) - flt(advance.return_amount)

		frappe.db.set_value(
			"Employee Advance",
			employee_advance,
			"claimed_amount",
			min(max(claimed, 0), max(batas, 0)),
			update_modified=False
		)


def _uang_muka_terpakai(doc):
	"""{Employee Advance: nilai terpakai} dari seluruh baris realisasi PDO."""
	terpakai = {}

	for row in doc.get("payment_voucher_kas_pdo") or []:
		if not row.get("uang_muka_detail"):
			continue

		try:
			rincian = json.loads(row.uang_muka_detail)
		except (TypeError, ValueError):
			frappe.log_error(
				"Rincian uang muka tidak terbaca di {0} baris {1}".format(doc.name, row.idx),
				"update_uang_muka_employee_advance"
			)
			continue

		for item in rincian or []:
			nama = item.get("employee_advance")
			if not nama:
				continue

			terpakai[nama] = flt(terpakai.get(nama)) + flt(item.get("amount"))

	return terpakai


def sync_no_rekening_tujuan_2(doc, method=None):
	doc.no_rekening_tujuan_2 = doc.beneficary_account
	doc.nama_pemilik_rekening_2 = doc.nama_pemilik_rekening
	doc.unit_tujuan_2 = doc.unit_tujuan


def validate_nama_rekening(doc, method):

    if doc.beneficary_account and not doc.nama_pemilik_rekening:
        nama = frappe.db.get_value(
            "Bank Account",
            {"bank_account_no": doc.beneficary_account},
            "account_name"
        )

        if nama:
            doc.nama_pemilik_rekening = nama

    # nama_rekening_asal belum dibuat sebagai field; lewati sampai ada
    if (
        doc.meta.has_field("nama_rekening_asal")
        and doc.no_rekening_asal
        and not doc.get("nama_rekening_asal")
    ):
        nama = frappe.db.get_value(
            "Bank Account",
            {"bank_account_no": doc.no_rekening_asal},
            "account_name"
        )

        if nama:
            doc.nama_rekening_asal = nama

    doc.nama_pemilik_rekening_2 = doc.nama_pemilik_rekening
    doc.beneficary_account_2 = doc.beneficary_account
