# Copyright (c) 2026, DAS and Contributors
# License: GNU General Public License v3. See license.txt

import json

import frappe
import erpnext
from sth.controllers.item_default_unit import get_item_default
from frappe import _, throw
from frappe.query_builder.functions import Sum
from frappe.utils import cint, flt, getdate, get_link_to_form
from erpnext.assets.doctype.asset_category.asset_category import get_asset_category_account
from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import PurchaseInvoice,make_regional_gl_entries, get_purchase_document_details
from erpnext.assets.doctype.asset.asset import is_cwip_accounting_enabled
from erpnext.stock.doctype.purchase_receipt.purchase_receipt import (
	update_billed_amount_based_on_po,
)
from erpnext.accounts.doctype.sales_invoice.sales_invoice import (
	get_total_in_party_account_currency,
	is_overdue
)

from erpnext.accounts.general_ledger import (
	get_round_off_account_and_cost_center,
	make_gl_entries,
	make_reverse_gl_entries,
	merge_similar_entries,
)

from sth.legal.doctype.bapp.bapp import (
	update_billed_amount_based_on_proposal,
)

from erpnext.stock.doctype.purchase_receipt.purchase_receipt import (
	get_item_account_wise_additional_cost,
	update_billed_amount_based_on_po,
)

from erpnext.stock import get_warehouse_account_map
from erpnext.accounts.utils import get_account_currency, get_fiscal_year, update_voucher_outstanding

form_grid_templates = {"items": "templates/form_grid/custom_item_grid.html","non_voucher_match": "templates/form_grid/non_voucher_grid.html"}

from sth.custom import method_ambil_account
from sth.legal.custom.pembayaran_retensi import (
	betulkan_outstanding_retensi,
	get_gl_entries_pembayaran_retensi,
	validate_cancel_pi_termin,
	validate_pembayaran_retensi,
)
from sth.legal.custom.potongan_uang_muka_dp import (
	DP_MARKER,
	gl_entries_potongan_dp,
	hapus_baris_pajak_potongan,
	isi_potongan_uang_muka,
	party_potongan,
	tambah_potongan_ke_advance,
	validate_cancel_pinv_dp,
	validate_potongan_uang_muka,
)
from sth.custom.purchase_receipt import apply_item_overreceipt_allowance
from sth.buying_sth.custom.uang_muka_po import (
	advance_uang_muka_po,
	gl_entries_uang_muka,
	koreksi_advance_uang_muka_po,
	saring_advance_beda_akun,
	sisa_advance_uang_muka_po,
	validate_uang_muka_po,
)

# Kolom nilai mata uang perusahaan di tabel Non Voucher Match, dipetakan dari
# kolom mata uang invoice-nya. Dipakai bareng oleh SthPurchaseInvoice.validate
# dan patch sth.patches.isi_base_amount_pajak_purchase_invoice supaya rumusnya
# tidak kembar di dua tempat.
NON_VOUCHER_BASE_FIELDS = {
	"dpp": "base_dpp",
	"dpp_nilai_lainnya": "base_dpp_nilai_lainnya",
	"ppn": "base_ppn",
	"pph": "base_pph",
	"total": "base_total",
}

# Kembarannya di level dokumen, buat alur Voucher Match. Total PPN dan Total PPh
# Lainnya juga dibaca laporan pajak sebagai rupiah padahal isinya mata uang
# invoice.
VAT_TOTAL_BASE_FIELDS = {
	"total_ppn": "base_total_ppn",
	"total_pph_lainnya": "base_total_pph_lainnya",
}

# Penanda baris taxes potongan retensi (field Retensi %). Sama dengan
# RETENSI_MARKER di public/js/purchase_invoice.js.
RETENSI_MARKER = "__from_retensi__"
# Ongkos Angkut, PPH 22, PBBKB, dan Cost dari PO/PR (build_ref_tax_rows di JS).
# Ikut grand total, jadi harus didebit ke akun barisnya supaya jurnal balance.
REF_TAX_MARKER = "__from_ref_tax__"


class SthPurchaseInvoice(PurchaseInvoice):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		self.status_updater.append(
			{
				"source_dt": "Purchase Invoice Item",
				"target_dt": "Proposal Item",
				"join_field": "proposal_detail",
				"target_field": "billed_amt",
				"target_parent_dt": "Proposal",
				"target_parent_field": "per_billed",
				"target_ref_field": "amount",
				"source_field": "amount",
				"percent_join_field": "proposal",
				"overflow_type": "billing",
			}
		)

	def check_overflow_with_allowance(self, item, args):
		apply_item_overreceipt_allowance(self, item, args)
		super().check_overflow_with_allowance(item, args)

	def before_submit(self):
		pass

	def validate(self):
		self.disable_rounded_total = 1
		update_cwip_expense_accounts(self)
		bukan_dp = 0
		if self.termin == "DP":
			bukan_dp = 1
		service = 0

		ada_po = 0
		ada_pro = 0

		# BAPP Item tidak punya link proposal (proposal-nya cuma di header BAPP),
		# jadi proposal invoice BAPP diambil dari BAPP-nya. Tanpa ini item BAPP
		# jatuh ke akun biaya bawaan item - padahal biayanya sudah dijurnal BAPP -
		# dan credit_to ikut default payable Company.
		proposal_bapp = proposal_bapp_purchase_invoice(self)

		# PI pembayaran retensi menentukan akun item dan credit_to-nya sendiri.
		validate_pembayaran_retensi(self)

		for item in ([] if self.get("pembayaran_retensi") else self.items):
			if item.purchase_order:
				ada_po = 1
				po_doc = frappe.get_doc("Purchase Order", item.purchase_order)
				if po_doc.sub_purchase_type == "Service Request":
					service = 1

				akun_expense = ""

				if bukan_dp == 0:
					if service == 1:
						akun_expense = method_ambil_account.ambil_ap_in_transit_procurement("jasa", self.company)
						self.credit_to = method_ambil_account.ambil_hutang_invoice_procurement("jasa", self.company)
					else:
						akun_expense = method_ambil_account.ambil_ap_in_transit_procurement("barang", self.company)
						self.credit_to = method_ambil_account.ambil_hutang_invoice_procurement("barang", self.company)

					# print(akun_expense)
					item.expense_account = akun_expense

				else:
					if service == 1:
						akun_expense = method_ambil_account.ambil_uang_muka_procurement("jasa", self.company)
						self.credit_to = method_ambil_account.ambil_hutang_invoice_procurement("jasa", self.company)
					else:
						akun_expense = method_ambil_account.ambil_uang_muka_procurement("barang", self.company)
						self.credit_to = method_ambil_account.ambil_hutang_invoice_procurement("barang", self.company)

					item.expense_account = akun_expense
					self.credit_amount = method_ambil_account.ambil_hutang_invoice_procurement(po_doc.name,self.company)

			proposal = item.proposal or proposal_bapp
			if proposal:
				ada_pro = 1
				po_doc = frappe.get_doc("Proposal", proposal)

				if bukan_dp == 0:
					item.expense_account = method_ambil_account.ambil_proposal_hutang_usaha(po_doc.name,self.company)
				else:
					item.expense_account = method_ambil_account.ambil_proposal_uang_muka(po_doc.name,self.company)

				self.credit_to = method_ambil_account.ambil_proposal_hutang_invoice(po_doc.name,self.company)

			# Invoice dari Perhitungan KUD dikecualikan: akun lawannya akun antara
			# yang dikredit jurnal KUD, bukan akun biaya bawaan item. Kalau ikut
			# ditimpa di sini, akun antara itu tidak pernah tertutup.
			# Non Voucher Match juga dikecualikan: akun tiap item diisi dari kolom
			# COA tabel Non Voucher Match, sedangkan itemnya cuma item pengganti
			# dari Company.account_default_item. Kalau ditimpa, akun yang dipilih
			# user hilang dan jatuh ke default_expense_account Company (HPP).
			if (
				ada_po == 0
				and ada_pro == 0
				and not self.get("perhitungan_kud")
				and self.voucher_type != "Non Voucher Match"
			):
				for item in self.items:
					default = get_item_default(item.item_code, self.company, self.get("unit"))
					if default.get("name"):
						item.expense_account = default.expense_account

		if self.voucher_type == "Non Voucher Match":
			for row in self.non_voucher_match:
				if row.kendaraan:
					self.cost_center = get_or_create_cost_center(row.kendaraan, self.company)

		self.validate_perhitungan_kud()
		# Sebelum super().validate(): total potongan harus final waktu bawaan
		# menghitung total_advance, outstanding, dan jadwal pembayaran.
		validate_potongan_uang_muka(self)
		hapus_baris_pajak_potongan(self)
		super().validate()
		self.validate_term()
		self.set_retensi_amount()
		self.set_retensi_tax_row()
		self.set_charges_total()
		self.set_non_voucher_base_amounts()
		self.set_base_vat_totals()
		validate_uang_muka_po(self)
		self.set_grand_total_setelah_dp()
		if not self.get("pembayaran_retensi"):
			self.validate_uang_muka_wajib_diambil()

	def validate_perhitungan_kud(self):
		"""Satu Perhitungan KUD hanya boleh punya satu Purchase Invoice.

		Tanpa ini, hutang ke mitra bisa ditagihkan berkali-kali dari perhitungan
		yang sama dan akun antaranya jadi bersaldo debit.
		"""
		if not self.get("perhitungan_kud"):
			return

		lain = frappe.db.exists(
			"Purchase Invoice",
			{
				"perhitungan_kud": self.perhitungan_kud,
				"name": ("!=", self.name),
				"docstatus": ("!=", 2),
			},
		)

		if lain:
			frappe.throw(
				_("Perhitungan KUD {0} sudah dipakai Purchase Invoice {1}.").format(
					frappe.bold(self.perhitungan_kud), frappe.bold(lain)
				),
				title=_("Duplikat Tidak Diizinkan"),
			)

	def set_expense_account(self, for_validate=False):
		auto_accounting_for_stock = erpnext.is_perpetual_inventory_enabled(self.company)

		if auto_accounting_for_stock:
			stock_not_billed_account = self.get_company_default("stock_received_but_not_billed")
			stock_items = self.get_stock_items()

		self.asset_received_but_not_billed = None

		if self.update_stock:
			self.validate_item_code()
			self.validate_warehouse(for_validate)
			if auto_accounting_for_stock:
				warehouse_account = get_warehouse_account_map(self.company)

		for item in self.get("items"):
			# in case of auto inventory accounting,
			# expense account is always "Stock Received But Not Billed" for a stock item
			# except opening entry, drop-ship entry and fixed asset items
			if (
				auto_accounting_for_stock
				and item.item_code in stock_items
				and self.is_opening == "No"
				and not item.is_fixed_asset
				and (
					not item.po_detail
					or not frappe.db.get_value("Purchase Order Item", item.po_detail, "delivered_by_supplier")
				)
			):
				if self.update_stock and item.warehouse and (not item.from_warehouse):
					if (
						for_validate
						and item.expense_account
						and item.expense_account != warehouse_account[item.warehouse]["account"]
					):
						msg = _(
							"Row {0}: Expense Head changed to {1} because account {2} is not linked to warehouse {3} or it is not the default inventory account"
						).format(
							item.idx,
							frappe.bold(warehouse_account[item.warehouse]["account"]),
							frappe.bold(item.expense_account),
							frappe.bold(item.warehouse),
						)
						# frappe.msgprint(msg, title=_("Expense Head Changed"))
					# item.expense_account = warehouse_account[item.warehouse]["account"]
				else:
					# check if 'Stock Received But Not Billed' account is credited in Purchase receipt or not
					if item.purchase_receipt:
						negative_expense_booked_in_pr = frappe.db.sql(
							"""select name from `tabGL Entry`
							where voucher_type='Purchase Receipt' and voucher_no=%s and account = %s""",
							(item.purchase_receipt, stock_not_billed_account),
						)

						if negative_expense_booked_in_pr:
							if (
								for_validate
								and item.expense_account
								and item.expense_account != stock_not_billed_account
							):
								msg = _(
									"Row {0}: Expense Head changed to {1} because expense is booked against this account in Purchase Receipt {2}"
								).format(
									item.idx,
									frappe.bold(stock_not_billed_account),
									frappe.bold(item.purchase_receipt),
								)
								# frappe.msgprint(msg, title=_("Expense Head Changed"))

							# item.expense_account = stock_not_billed_account
					else:
						# If no purchase receipt present then book expense in 'Stock Received But Not Billed'
						# This is done in cases when Purchase Invoice is created before Purchase Receipt
						if (
							for_validate
							and item.expense_account
							and item.expense_account != stock_not_billed_account
						):
							msg = _(
								"Row {0}: Expense Head changed to {1} as no Purchase Receipt is created against Item {2}."
							).format(
								item.idx, frappe.bold(stock_not_billed_account), frappe.bold(item.item_code)
							)
							msg += "<br>"
							msg += _(
								"This is done to handle accounting for cases when Purchase Receipt is created after Purchase Invoice"
							)
							# frappe.msgprint(msg, title=_("Expense Head Changed"))

						# item.expense_account = stock_not_billed_account
			elif item.is_fixed_asset:
				account = None
				if not item.pr_detail and item.po_detail:
					receipt_item = frappe.get_cached_value(
						"Purchase Receipt Item",
						{
							"purchase_order": item.purchase_order,
							"purchase_order_item": item.po_detail,
							"docstatus": 1,
						},
						["name", "parent"],
						as_dict=1,
					)
					if receipt_item:
						item.pr_detail = receipt_item.name
						item.purchase_receipt = receipt_item.parent

				if item.pr_detail:
					if not self.asset_received_but_not_billed:
						self.asset_received_but_not_billed = self.get_company_default(
							"asset_received_but_not_billed"
						)

					# check if 'Asset Received But Not Billed' account is credited in Purchase receipt or not
					arbnb_booked_in_pr = frappe.db.get_value(
						"GL Entry",
						{
							"voucher_type": "Purchase Receipt",
							"voucher_no": item.purchase_receipt,
							"account": self.asset_received_but_not_billed,
						},
						"name",
					)
					if arbnb_booked_in_pr:
						account = self.asset_received_but_not_billed

				if not account:
					account_type = (
						"capital_work_in_progress_account"
						if is_cwip_accounting_enabled(item.asset_category)
						else "fixed_asset_account"
					)
					account = get_asset_category_account(
						account_type, item=item.item_code, company=self.company
					)
					if not account:
						form_link = get_link_to_form("Asset Category", item.asset_category)
						throw(
							_("Please set Fixed Asset Account in {} against {}.").format(
								form_link, self.company
							),
							title=_("Missing Account"),
						)
				# item.expense_account = account
			elif not item.expense_account and for_validate:
				print(str(frappe.as_json(item)))
				throw(_("Expense account is mandatory for item {0}").format(item.item_code or item.item_name))
				
	def validate_with_previous_doc(self):
		super(PurchaseInvoice, self).validate_with_previous_doc(
			{
				"Purchase Order": {
					"ref_dn_field": "purchase_order",
					"compare_fields": [["supplier", "="], ["company", "="], ["currency", "="]],
				},
				"Purchase Order Item": {
					"ref_dn_field": "po_detail",
					"compare_fields": [["project", "="], ["item_code", "="], ["uom", "="]],
					"is_child_table": True,
					"allow_duplicate_prev_row_id": True,
				},
				"Purchase Receipt": {
					"ref_dn_field": "purchase_receipt",
					"compare_fields": [["supplier", "="], ["company", "="], ["currency", "="]],
				},
				"Purchase Receipt Item": {
					"ref_dn_field": "pr_detail",
					"compare_fields": [["project", "="], ["item_code", "="], ["uom", "="]],
					"is_child_table": True,
					"allow_duplicate_prev_row_id": True,
				},
				"Proposal": {
					"ref_dn_field": "proposal",
					# "compare_fields": [["supplier", "="], ["company", "="], ["currency", "="]],
					"compare_fields": [["company", "="], ["currency", "="]],
				},
				"Proposal Item": {
					"ref_dn_field": "proposal_detail",
					# "compare_fields": [["project", "="], ["item_code", "="], ["kegiatan", "="], ["kegiatan_name", "="], ["uom", "="]],
					"compare_fields": [["project", "="], ["kegiatan", "="], ["uom", "="]],
					"is_child_table": True,
					"allow_duplicate_prev_row_id": True,
				},
				"BAPP": {
					"ref_dn_field": "bapp",
					# "compare_fields": [["supplier", "="], ["company", "="], ["currency", "="]],
					"compare_fields": [["company", "="], ["currency", "="]],
				},
				"BAPP Item": {
					"ref_dn_field": "bapp_detail",
					# "compare_fields": [["project", "="], ["item_code", "="], ["kegiatan", "="], ["kegiatan_name", "="], ["uom", "="]],
					"compare_fields": [["project", "="], ["kegiatan", "="], ["uom", "="]],
					"is_child_table": True,
					"allow_duplicate_prev_row_id": True,
				},
			}
		)

		if (
			cint(frappe.db.get_single_value("Buying Settings", "maintain_same_rate"))
			and not self.is_return
			and not self.is_internal_supplier
		):
			self.validate_rate_with_reference_doc(
				[
					["Purchase Order", "purchase_order", "po_detail"],
					["Purchase Receipt", "purchase_receipt", "pr_detail"],
					["Proposal", "proposal", "proposal_detail"],
					["BAPP", "bapp", "bapp_detail"],
				]
			)

	def validate_rate_with_reference_doc(self, ref_details):
		# Baris hasil Pecah Item per amount sengaja ber-rate beda dari dokumen
		# acuannya (qty tetap, rate = amount). Penagihannya tetap dibatasi amount
		# oleh status updater billing, jadi rate cukup dicek di baris lain.
		items = self.items
		self.items = [d for d in items if not d.get("pecah_amount")]
		try:
			super().validate_rate_with_reference_doc(ref_details)
		finally:
			self.items = items

	def po_required(self):
		if frappe.db.get_value("Buying Settings", None, "po_required") == "Yes":
			if frappe.get_value(
				"Supplier", self.supplier, "allow_purchase_invoice_creation_without_purchase_order"
			):
				return

			for d in self.get("items"):
				if not (d.purchase_order or d.proposal):
					msg = _("Purchase Order Required for item {}").format(frappe.bold(d.item_code))
					msg += "<br><br>"
					msg += _(
						"To submit the invoice without purchase order please set {0} as {1} in {2}"
					).format(
						frappe.bold(_("Purchase Order Required")),
						frappe.bold(_("No")),
						get_link_to_form("Buying Settings", "Buying Settings", "Buying Settings"),
					)
					throw(msg, title=_("Mandatory Purchase Order"))

	def pr_required(self):
		stock_items = self.get_stock_items()
		if frappe.db.get_value("Buying Settings", None, "pr_required") == "Yes":
			if frappe.get_value(
				"Supplier", self.supplier, "allow_purchase_invoice_creation_without_purchase_receipt"
			):
				return

			for d in self.get("items"):
				if not (d.purchase_receipt or d.bapp) and d.item_code in stock_items:
					msg = _("Purchase Receipt Required for item {}").format(frappe.bold(d.item_code))
					msg += "<br><br>"
					msg += _(
						"To submit the invoice without purchase receipt please set {0} as {1} in {2}"
					).format(
						frappe.bold(_("Purchase Receipt Required")),
						frappe.bold(_("No")),
						get_link_to_form("Buying Settings", "Buying Settings", "Buying Settings"),
					)
					throw(msg, title=_("Mandatory Purchase Receipt"))

	def check_prev_docstatus(self):
		for d in self.get("items"):
			if d.purchase_order:
				submitted = frappe.db.sql(
					"select name from `tabPurchase Order` where docstatus = 1 and name = %s", d.purchase_order
				)
				if not submitted:
					frappe.throw(_("Purchase Order {0} is not submitted").format(d.purchase_order))
			if d.purchase_receipt:
				submitted = frappe.db.sql(
					"select name from `tabPurchase Receipt` where docstatus = 1 and name = %s",
					d.purchase_receipt,
				)
				if not submitted:
					frappe.throw(_("Purchase Receipt {0} is not submitted").format(d.purchase_receipt))

			if d.proposal:
				submitted = frappe.db.sql(
					"select name from `tabProposal` where docstatus = 1 and name = %s",
					d.proposal,
				)
				if not submitted:
					frappe.throw(_("Proposal {0} is not submitted").format(d.proposal))

			if d.bapp:
				submitted = frappe.db.sql(
					"select name from `tabBAPP` where docstatus = 1 and name = %s",
					d.bapp,
				)
				if not submitted:
					frappe.throw(_("BAPP {0} is not submitted").format(d.bapp))

	def update_billing_status_in_pr(self, update_modified=True):
		if self.is_return and not self.update_billed_amount_in_purchase_receipt:
			return

		updated_pr = []
		po_details = []
		updated_bapp = []
		proposal_details = []

		pr_details_billed_amt = self.get_pr_details_billed_amt()
		bapp_details_billed_amt = self.get_bapp_details_billed_amt()

		for d in self.get("items"):
			if d.pr_detail:
				frappe.db.set_value(
					"Purchase Receipt Item",
					d.pr_detail,
					"billed_amt",
					flt(pr_details_billed_amt.get(d.pr_detail)),
					update_modified=update_modified,
				)
				updated_pr.append(d.purchase_receipt)
			elif d.bapp_detail and not d.proposal_detail:
				frappe.db.set_value(
					"BAPP Item",
					d.bapp_detail,
					"billed_amt",
					flt(bapp_details_billed_amt.get(d.bapp_detail)),
					update_modified=update_modified,
				)
				updated_bapp.append(d.bapp)
			elif d.po_detail:
				po_details.append(d.po_detail)
			elif d.proposal_detail:
				proposal_details.append(d.proposal_detail)

		if po_details:
			updated_pr += update_billed_amount_based_on_po(po_details, update_modified)

		if proposal_details:
			updated_bapp += update_billed_amount_based_on_proposal(proposal_details, update_modified)

		adjust_incoming_rate = frappe.db.get_single_value(
			"Buying Settings", "set_landed_cost_based_on_purchase_invoice_rate"
		)

		for pr in set(updated_pr):
			from erpnext.stock.doctype.purchase_receipt.purchase_receipt import update_billing_percentage

			pr_doc = frappe.get_doc("Purchase Receipt", pr)
			update_billing_percentage(
				pr_doc, update_modified=update_modified, adjust_incoming_rate=adjust_incoming_rate
			)

		for bapp in set(updated_bapp):
			from sth.legal.doctype.bapp.bapp import update_billing_percentage

			bapp_doc = frappe.get_doc("BAPP", bapp)
			update_billing_percentage(
				bapp_doc, update_modified=update_modified
			)

		# PI pembayaran retensi mewarisi invoice_type SPK dari PI termin, tapi tidak
		# menunjuk BAPP (document_no kosong) dan tidak menagih BAPP apa pun.
		if (
			self.invoice_type == "SPK"
			and self.document_no
			and not self.get("pembayaran_retensi")
			and self.document_no not in updated_bapp
		):
			bapp_doc = frappe.get_doc("BAPP", self.document_no)
			bapp_doc.db_set("per_billed", 100 if self.docstatus == 1 else 0)

			if update_modified:
				bapp_doc.set_status(update=True)
				bapp_doc.notify_update()

	def get_bapp_details_billed_amt(self):
		# Get billed amount based on purchase receipt item reference (pr_detail) in purchase invoice

		bapp_details_billed_amt = {}
		bapp_details = [d.get("bapp_detail") for d in self.get("items") if d.get("bapp_detail")]
		if bapp_details:
			doctype = frappe.qb.DocType("Purchase Invoice Item")
			query = (
				frappe.qb.from_(doctype)
				.select(doctype.bapp_detail, Sum(doctype.amount))
				.where(doctype.bapp_detail.isin(bapp_details) & doctype.docstatus == 1)
				.groupby(doctype.bapp_detail)
			)

			bapp_details_billed_amt = frappe._dict(query.run(as_list=1))

		return bapp_details_billed_amt

	# def set_retensi_amount(self):
	# 	self.retensi_amount = flt(self.net_total * self.retensi/100, self.precision("retensi_amount"))

	def set_charges_total(self):
		self.total_charges = sum(
			flt(row.total) for row in self.get("charges_purchase_invoice")
		)

	def set_non_voucher_base_amounts(self):
		"""Isi nilai mata uang perusahaan tiap baris Non Voucher Match.

		Angka di tabel ini diketik dalam mata uang invoice, sementara laporan
		pajak (Equalisasi dan PPN Masukan) menjumlahkannya sebagai rupiah. Tanpa
		kolom base_*, invoice mata uang asing ikut terjumlah apa adanya ke total
		yang dianggap rupiah.

		Dipanggil setelah super().validate() karena conversion_rate baru final di
		sana. Baris dihitung apa adanya tanpa melihat voucher_type supaya kolom
		base_* selalu konsisten dengan kolom mata uang invoice di baris yang sama.
		"""
		rows = self.get("non_voucher_match") or []
		if not rows:
			return

		conversion_rate = flt(self.conversion_rate) or 1.0
		for row in rows:
			for field, base_field in NON_VOUCHER_BASE_FIELDS.items():
				row.set(
					base_field,
					flt(flt(row.get(field)) * conversion_rate, row.precision(base_field)),
				)

	def set_base_vat_totals(self):
		"""Isi Total PPN dan Total PPh Lainnya dalam mata uang perusahaan.

		Sepasang dengan set_non_voucher_base_amounts, cuma untuk alur Voucher
		Match: kedua total ini diisi dari tabel PPN dan PPh Lainnya yang angkanya
		mata uang invoice, sementara laporan pajak menjumlahkannya sebagai rupiah.

		Sama seperti tetangganya, dipanggil setelah super().validate() supaya
		conversion_rate-nya sudah final.
		"""
		conversion_rate = flt(self.conversion_rate) or 1.0
		for field, base_field in VAT_TOTAL_BASE_FIELDS.items():
			self.set(
				base_field,
				flt(flt(self.get(field)) * conversion_rate, self.precision(base_field)),
			)

	def set_grand_total_setelah_dp(self):
		# total_advance sudah diisi calculate_taxes_and_totals() di dalam
		# super().validate(), jadi method ini harus dipanggil setelahnya. Uang
		# muka PO ikut terhitung di sana karena memakai tabel advances bawaan.
		# rounded_total dimatikan di validate (disable_rounded_total = 1),
		# jadi fallback ke grand_total seperti set_retensi_amount.
		self.grand_total_setelah_dp = flt(
			flt(self.rounded_total or self.grand_total) - flt(self.total_advance),
			self.precision("grand_total_setelah_dp"),
		)

	def uang_muka_tersedia(self):
		"""Uang muka yang masih bisa ditarik invoice ini; 0 kalau tidak relevan.

		Yang dihitung cuma uang muka yang memang bisa dipakai invoice ini:
		get_advance_entries() sudah menyaring supplier, akun hutang, dan uang muka
		yang akunnya beda dari credit_to.

		Invoice uang muka (termin DP) dan Debit Note dilewati — keduanya bukan
		penagihan yang memotong uang muka. Begitu ada satu baris advance yang
		teralokasi, uang mukanya sudah diambil dan sisanya bukan urusan penjaga ini.

		Dipakai dua tempat: penjaga waktu validate dan peringatan di form waktu
		invoice ditarik dari Purchase Receipt. Satu sumber supaya peringatan di
		layar tidak pernah beda dari error waktu simpan.
		"""
		if self.get("is_return") or self.termin == "DP":
			return 0.0

		if not self.get("supplier") or not self.get("credit_to"):
			return 0.0

		if any(flt(baris.allocated_amount) for baris in self.get("advances")):
			return 0.0

		return flt(
			sum(flt(entry.amount) for entry in self.get_advance_entries()),
			self.precision("total_advance"),
		)

	def validate_uang_muka_wajib_diambil(self):
		"""Uang muka yang masih bisa dipakai tidak boleh dilewat begitu saja.

		Diperiksa tiap validate, jadi draft pun sudah ditahan sampai uang mukanya
		ditarik.
		"""
		tersedia = self.uang_muka_tersedia()
		if tersedia <= 0:
			return

		frappe.throw(
			_("Supplier {0} masih punya uang muka {1} yang bisa dipakai di invoice ini, "
			  "tapi belum ada yang diambil. Tarik dulu lewat tombol "
			  "<b>Get Advances Paid</b> di bagian Advance Payments.").format(
				frappe.bold(self.supplier),
				frappe.format_value(tersedia, {"fieldtype": "Currency"}),
			),
			title=_("Uang Muka Belum Diambil"),
		)

	def get_advance_entries(self, include_unallocated=True):
		"""Uang muka yang akunnya beda dari credit_to tidak ditawarkan jalur bawaan.

		Penyaringnya ada di saring_advance_beda_akun(); di sini supaya berlaku
		untuk semua pemakainya sekaligus — set_advances() yang mengisi tabel,
		allocate_advances_automatically, dan peringatan validate_advance_entries.

		Uang muka PO yang lolos saringan itu ditawarkan sebesar sisanya:
		sisa_advance_uang_muka_po() memotong yang sudah dipakai invoice lain dan
		yang sudah dikembalikan ke supplier, lalu membuang baris yang habis.
		"""
		return sisa_advance_uang_muka_po(
			self,
			saring_advance_beda_akun(
				self, super().get_advance_entries(include_unallocated=include_unallocated)
			),
		)

	@frappe.whitelist()
	def set_advances(self):
		"""Tarik advance seperti bawaan, lalu potong uang muka PO dengan sisanya.

		total_advance dan grand_total_setelah_dp ikut dihitung ulang supaya
		angkanya sudah benar waktu dokumen hasil panggilan ini disinkronkan
		balik ke form, tanpa menunggu validate.
		"""
		super().set_advances()
		koreksi_advance_uang_muka_po(self)

		self.total_advance = flt(
			sum(flt(baris.allocated_amount) for baris in self.get("advances"))
			+ flt(self.get("total_potongan_uang_muka")),
			self.precision("total_advance"),
		)
		self.set_grand_total_setelah_dp()

	@frappe.whitelist()
	def ambil_potongan_uang_muka(self):
		"""Isi tabel potongan dari PINV DP Proposal yang lunas dan masih bersisa.

		Total dihitung ulang supaya Grand Total Setelah DP di form sudah benar;
		DPP PPN/PPh dihitung ulang form lewat recalculate_vat_details.
		"""
		isi_potongan_uang_muka(self)
		hapus_baris_pajak_potongan(self)
		self.calculate_taxes_and_totals()
		self.set_grand_total_setelah_dp()

	def calculate_taxes_and_totals(self):
		"""Bawaan, lalu potongan PINV DP ditambahkan ke total_advance."""
		super().calculate_taxes_and_totals()
		tambah_potongan_ke_advance(self)

	def update_against_document_in_jv(self):
		"""Baris advance yang menunjuk Purchase Order tidak ikut direkonsiliasi.

		reconcile_against_document merekonsiliasi dengan cara menimpa baris
		Payment Entry Reference di tempat, sehingga referensinya berpindah dari
		Purchase Order ke invoice ini dan GL Payment Entry-nya diposting ulang.
		Uang muka PO justru harus membiarkan Payment Entry menempel pada PO yang
		dibayar; pengurangan hutangnya sudah dijurnal sendiri di get_gl_entries().
		Advance lain (Journal Entry, Payment Entry tanpa PO) tetap lewat bawaan.
		"""
		uang_muka = advance_uang_muka_po(self)
		if not uang_muka:
			super().update_against_document_in_jv()
			return

		dilewati = {baris.name for baris in uang_muka}
		semua = self.get("advances")

		self.advances = [baris for baris in semua if baris.name not in dilewati]
		try:
			super().update_against_document_in_jv()
		finally:
			self.advances = semua

	def set_retensi_amount(self):
		reten_am = 0
		if self.term_detail and self.payment_term in ("Retensi"):
			reten_am += flt(self.rounded_total or self.grand_total)

		# RETENSI BAPP DINYALAIN LAGI TANGGAL 21 OKTOBER KARENA RETENSI TERM DAN RETENSI DI FORM LUAR TERNYATA DIPERLUKAN 2 2 e TPI TIDAK BARENGAN
		reten_am += jumlah_retensi_form(self)

		self.retensi_amount = reten_am

	def set_retensi_tax_row(self):
		"""Retensi (%) memotong grand total lewat satu baris taxes bertanda.

		Barisnya mengikuti pola PPh Lainnya (Actual, Add, nilai minus) supaya
		ikut dijurnal make_tax_gl_entries dan mengurangi credit_to. Baris yang
		sama dibangun sync_to_taxes di JS; server tetap yang menentukan karena
		net_total baru final setelah super().validate(), jadi kalau barisnya
		berubah totalnya dihitung ulang di sini.
		"""
		jumlah = jumlah_retensi_form(self)
		# Invoice proposal/BAPP: akun dari Proposal Type (throw kalau belum diisi),
		# selain itu dari STH Accounting Settings.
		akun = akun_retensi_invoice(self) if jumlah else None
		if jumlah and not akun:
			frappe.throw(
				_("Akun retensi company {0} belum diisi di STH Accounting Settings, "
				  "tabel <b>Retensi Purchase Invoice</b>.").format(frappe.bold(self.company)),
				title=_("Akun Retensi Belum Diatur"),
			)

		precision = self.precision("retensi_amount")
		lama = [t for t in self.get("taxes") if t.description == RETENSI_MARKER]
		if [(t.account_head, flt(t.tax_amount, precision)) for t in lama] == ([(akun, -jumlah)] if jumlah else []):
			return

		self.set("taxes", [t for t in self.get("taxes") if t.description != RETENSI_MARKER])
		if jumlah:
			self.append("taxes", {
				"category": "Total",
				"charge_type": "Actual",
				"add_deduct_tax": "Add",
				"account_head": akun,
				"tax_amount": -jumlah,
				"description": RETENSI_MARKER,
			})

		self.calculate_taxes_and_totals()

	def validate_term(self):
		if not self.term_detail:
			self.payment_term = ""
			return

		term, self.payment_term = frappe.db.get_value("Proposal Schedule", self.term_detail, ["term_used", "payment_term"], for_update=1)
		if term:
			frappe.throw(f"Term {self.payment_term} already used")

	def on_submit(self):
		super().on_submit()
		self.update_term_used()
		betulkan_outstanding_retensi(self)

	def before_cancel(self):
		validate_cancel_pi_termin(self)
		validate_cancel_pinv_dp(self)
		super().before_cancel()

	def on_cancel(self):
		super().on_cancel()
		betulkan_outstanding_retensi(self, cancel=True)
		self.update_term_used(cancel=1)

	def update_term_used(self, cancel=0):
		if not self.term_detail:
			return

		frappe.db.set_value("Proposal Schedule", self.term_detail, "term_used", not cancel)

	def set_status(self, update=False, status=None, update_modified=True):
		if self.is_new():
			if self.get("amended_from"):
				self.status = "Draft"
			return

		outstanding_amount = flt(self.outstanding_amount, self.precision("outstanding_amount"))
		total = get_total_in_party_account_currency(self)

		# ceck jika ada retensi dan
		ditahan = retensi_ditahan(self)
		if self.retensi and not self.retensi_paid and outstanding_amount < ditahan:
			frappe.throw(f"Outstanding can't less than {ditahan} because there is still a Restan to confirm")

		if not status:
			if self.docstatus == 2:
				status = "Cancelled"
			elif self.docstatus == 1:
				if self.is_internal_transfer():
					self.status = "Internal Transfer"
				elif is_overdue(self, total):
					self.status = "Overdue"
				elif 0 < outstanding_amount < total:
					self.status = "Partly Paid"
				elif outstanding_amount > 0 and getdate(self.due_date) >= getdate():
					self.status = "Unpaid"
				# Check if outstanding amount is 0 due to debit note issued against invoice
				elif self.is_return == 0 and frappe.db.get_value(
					"Purchase Invoice", {"is_return": 1, "return_against": self.name, "docstatus": 1}
				):
					self.status = "Debit Note Issued"
				elif self.is_return == 1:
					self.status = "Return"
				elif outstanding_amount <= 0:
					self.status = "Paid"
				else:
					self.status = "Submitted"
			else:
				self.status = "Draft"

		if update:
			self.db_set("status", self.status, update_modified=update_modified)

	def get_gl_entries(self, warehouse_account=None):

		self.auto_accounting_for_stock = erpnext.is_perpetual_inventory_enabled(self.company)
		if self.auto_accounting_for_stock:
			self.stock_received_but_not_billed = self.get_company_default("stock_received_but_not_billed")
		else:
			self.stock_received_but_not_billed = None

		self.negative_expense_to_be_booked = 0.0
		gl_entries = []

		if self.get("pembayaran_retensi"):
			get_gl_entries_pembayaran_retensi(self, gl_entries)
			gl_entries = merge_similar_entries(gl_entries)
			self.set_transaction_currency_and_rate_in_gl_map(gl_entries)

		elif self.invoice_type == "SPK":
			self.make_item_gl_entries_spk(gl_entries)
			self.make_tax_gl_entries(gl_entries)
			# self.make_charges_gl_entries(gl_entries)

			gl_entries = merge_similar_entries(gl_entries)

			self.set_transaction_currency_and_rate_in_gl_map(gl_entries)

		elif self.invoice_type == "Leasing" or self.invoice_type == "Sewa":
			# Hutang Leasing dikredit sebesar grand total (sudah termasuk pajak), jadi
			# pajak yang dijurnal sendiri harus dikurangkan dari sisi debit; dulu debit
			# juga sebesar grand total sehingga jurnal selisih sebesar pajaknya.
			tax_gl_entries = []
			self.make_tax_gl_entries(tax_gl_entries)
			pajak_dijurnal = sum(flt(g.get("debit")) - flt(g.get("credit")) for g in tax_gl_entries)

			self.make_item_gl_entries_leasing(gl_entries, pajak_dijurnal)
			gl_entries.extend(tax_gl_entries)
			# self.make_charges_gl_entries(gl_entries)

			gl_entries = merge_similar_entries(gl_entries)

			self.set_transaction_currency_and_rate_in_gl_map(gl_entries)

		else:
			self.make_supplier_gl_entry(gl_entries)
			
			if self.invoice_type == "Purchase Order":
				self.make_item_gl_entries_custom(gl_entries)
			else:
				self.make_item_gl_entries_custom(gl_entries)

			
			self.make_precision_loss_gl_entry(gl_entries)

			# Tax di-skip untuk SPK
			if self.invoice_type != "SPK":
				self.make_tax_gl_entries(gl_entries)
				self.make_internal_transfer_gl_entries(gl_entries)
				self.make_gl_entries_for_tax_withholding(gl_entries)

			
			gl_entries = make_regional_gl_entries(gl_entries, self)
			gl_entries = merge_similar_entries(gl_entries)
			self.make_payment_gl_entries(gl_entries)
			self.make_write_off_gl_entry(gl_entries)
			self.make_gle_for_rounding_adjustment(gl_entries)
			self.set_transaction_currency_and_rate_in_gl_map(gl_entries)

		# Sengaja di luar percabangan invoice_type: jurnal uang muka berlaku untuk
		# semua tipe invoice. Tidak di-merge ulang — potongan hutangnya dijahitkan
		# langsung ke baris credit_to yang sudah ada, jadi barisnya memang sudah
		# satu tanpa perlu menyentuh baris pembayaran dan write-off di sekitarnya.
		if gl_entries_uang_muka(self, gl_entries):
			self.set_transaction_currency_and_rate_in_gl_map(gl_entries)

		# Potongan PINV DP sama polanya: ikut total_advance, jadi grand total
		# tetap penuh dan baris hutangnya dipotong di sini.
		if not self.get("pembayaran_retensi") and gl_entries_potongan_dp(self, gl_entries):
			self.set_transaction_currency_and_rate_in_gl_map(gl_entries)

		return gl_entries

	def get_gl_dict(self, args, account_currency=None, item=None):
		# Remarks GL Entry diambil dari keterangan: baris item memakai keterangan
		# item-nya, baris lain (hutang, pajak, uang muka) memakai keterangan
		# header. Barisnya dikenali dari argumen item, atau dari voucher_detail_no
		# untuk pemanggilan yang tidak mengoper item. Kalau keterangan kosong,
		# remarks bawaan dibiarkan.
		gl_dict = super().get_gl_dict(args, account_currency, item)

		row = item if item and item.get("doctype") == "Purchase Invoice Item" else None
		if not row and gl_dict.get("voucher_detail_no"):
			row = next(
				(d for d in self.get("items") if d.name == gl_dict.voucher_detail_no), None
			)

		keterangan = (row and row.get("keterangan")) or self.get("keterangan")
		if keterangan:
			gl_dict.remarks = keterangan

		return gl_dict

	def make_supplier_gl_entry(self, gl_entries):
		# Checked both rounding_adjustment and rounded_total
		# because rounded_total had value even before introduction of posting GLE based on rounded total
		grand_total = (
			self.rounded_total if (self.rounding_adjustment and self.rounded_total) else self.grand_total
		)
		base_grand_total = flt(
			self.base_rounded_total
			if (self.base_rounding_adjustment and self.base_rounded_total)
			else self.base_grand_total,
			self.precision("base_grand_total"),
		)


		base_grand_total = flt(base_grand_total, self.precision("base_grand_total"))
		grand_total = flt(grand_total, self.precision("grand_total"))

		if grand_total and not self.is_internal_transfer():
			self.add_supplier_gl_entry(gl_entries, base_grand_total, grand_total)

	def add_supplier_gl_entry(
		self, gl_entries, base_grand_total, grand_total, against_account=None, remarks=None, skip_merge=False
	):
		against_voucher = self.name
		if self.is_return and self.return_against and not self.update_outstanding_for_self:
			against_voucher = self.return_against

		# total_qty = 0
		# total_pph_qty = 0
		# for item in self.items:
		# 	if item.pph == 1:
		# 		total_pph_qty += item.qty

		# 	total_qty += item.qty

		# for item in self.items:
		# 	if not total_qty:
		# 		continue

		# 	qty_fraction = 1
		# 	if total_pph_qty:
		# 		qty_fraction = item.qty / total_pph_qty

		# 	item_base_credit = item.qty * item.base_rate
		# 	item_credit = item.qty * item.rate

		# 	if item.pph == 1:
		# 		item_base_credit -= (self.total_pph_lainnya) * qty_fraction
		# 		item_credit -= (self.total_pph_lainnya) * qty_fraction

			# gl = {
			# 	"account": self.credit_to,
			# 	"party_type": "Supplier",
			# 	"party": self.supplier,
			# 	"due_date": self.due_date,
			# 	"against": against_account or self.against_expense_account,
			# 	"credit": item_base_credit,
			# 	"credit_in_account_currency": item_base_credit
			# 	if self.party_account_currency == self.company_currency
			# 	else item_credit,
			# 	"credit_in_transaction_currency": item_credit,
			# 	"against_voucher": against_voucher,
			# 	"against_voucher_type": self.doctype,
			# 	"project": item.project or self.project,
			# 	"cost_center": self.cost_center or frappe.db.get_value(
			# 			"Company", self.company, "cost_center"
			# 		),
			# 	"_skip_merge": skip_merge,
			# 	"voucher_detail_no": item.name
			# }
			# if remarks:
			# 	gl["remarks"] = remarks

			# gl_entries.append(self.get_gl_dict(gl, self.party_account_currency, item=item))

		# Kolom credit GL memakai mata uang perusahaan, sementara
		# credit_in_transaction_currency memakai mata uang invoice. Untuk
		# invoice rupiah kursnya 1 sehingga keduanya sama.
		gl = {
			"account": self.credit_to,
			"party_type": "Supplier",
			"party": self.supplier,
			"due_date": self.due_date,
			"against": against_account or self.against_expense_account,
			"credit": base_grand_total,
			"credit_in_account_currency": base_grand_total
			if self.party_account_currency == self.company_currency
			else grand_total,
			"credit_in_transaction_currency": grand_total,
			"against_voucher": against_voucher,
			"against_voucher_type": self.doctype,
			"project": self.project,
			"cost_center": self.cost_center or frappe.db.get_value(
					"Company", self.company, "cost_center"
				),
			"_skip_merge": skip_merge
		}
		if remarks:
			gl["remarks"] = remarks

		gl_entries.append(self.get_gl_dict(gl, self.party_account_currency))

	def make_charges_gl_entries(self, gl_entries):
		for tax in self.get("taxes"):			
			if tax.description != "__from_charges__":
				continue

			amount = tax.tax_amount
			base_amount = tax.tax_amount

			if not flt(base_amount):
				continue

			account_currency = get_account_currency(tax.account_head)
			dr_or_cr = "debit" if tax.add_deduct_tax == "Add" else "credit"

			gl_entries.append(
				self.get_gl_dict(
					{
						"account": tax.account_head,
						"against": self.supplier,
						dr_or_cr: base_amount,
						dr_or_cr + "_in_account_currency": base_amount
						if account_currency == self.company_currency
						else amount,
						dr_or_cr + "_in_transaction_currency": amount,
						"cost_center": tax.cost_center or self.cost_center or frappe.db.get_value(
							"Company", self.company, "cost_center"
						),
					},
					account_currency,
					item=tax,
				)
			)

	def make_tax_gl_entries(self, gl_entries):
		# tax table gl entries
		valuation_tax = {}

		for tax in self.get("taxes"):
			amount, base_amount = self.get_tax_amounts(tax, None)
			if tax.category in ("Total", "Valuation and Total") and flt(base_amount) and (
				"__from_pph_lainnya__" in (tax.description or "")
				or "__from_ppn__" in (tax.description or "")
				or "__from_charges__" in (tax.description or "")
				or "__from_pb__" in (tax.description or "")
				or REF_TAX_MARKER in (tax.description or "")
				or tax.description == RETENSI_MARKER
				or tax.description == DP_MARKER
			):
				account_currency = get_account_currency(tax.account_head)

				dr_or_cr = "debit" if tax.add_deduct_tax == "Add" else "credit"
				# if "__from_charges__" in tax.description:
				# 	base_amount = base_amount * -1

				gl = {
					"account": tax.account_head,
					"against": self.supplier,
					dr_or_cr: base_amount,
					dr_or_cr + "_in_account_currency": base_amount
					if account_currency == self.company_currency
					else amount,
					dr_or_cr + "_in_transaction_currency": amount,
					"cost_center": tax.cost_center,
				}
				# Retensi masih hutang ke supplier, jadi GL-nya membawa party
				# supaya bisa ditagih/dibayar per supplier.
				if tax.description == RETENSI_MARKER:
					gl.update({"party_type": "Supplier", "party": self.supplier})
				# Potongan uang muka DP mengkredit akun yang didebit PINV DP.
				if tax.description == DP_MARKER:
					gl.update(party_potongan(self, tax))

				gl_entries.append(self.get_gl_dict(gl, account_currency, item=tax))
			# accumulate valuation tax
			if (
				self.is_opening == "No"
				and tax.category in ("Valuation", "Valuation and Total")
				and flt(base_amount)
				and not self.is_internal_transfer()
			):
				if self.auto_accounting_for_stock and not tax.cost_center:
					frappe.throw(
						_("Cost Center is required in row {0} in Taxes table for type {1}").format(
							tax.idx, _(tax.category)
						)
					)
				valuation_tax.setdefault(tax.name, 0)
				valuation_tax[tax.name] += (tax.add_deduct_tax == "Add" and 1 or -1) * flt(base_amount)

		if self.is_opening == "No" and self.negative_expense_to_be_booked and valuation_tax:
			# credit valuation tax amount in "Expenses Included In Valuation"
			# this will balance out valuation amount included in cost of goods sold

			total_valuation_amount = sum(valuation_tax.values())
			amount_including_divisional_loss = self.negative_expense_to_be_booked
			i = 1
			for tax in self.get("taxes"):
				if valuation_tax.get(tax.name) and "PPH 21" in tax.account_head:
					if i == len(valuation_tax):
						applicable_amount = amount_including_divisional_loss
					else:
						applicable_amount = self.negative_expense_to_be_booked * (
							valuation_tax[tax.name] / total_valuation_amount
						)
						amount_including_divisional_loss -= applicable_amount

					gl_entries.append(
						self.get_gl_dict(
							{
								"account": tax.account_head,
								"cost_center": tax.cost_center,
								"against": self.supplier,
								"credit": applicable_amount,
								"credit_in_transaction_currency": flt(
									applicable_amount / self.conversion_rate,
									frappe.get_precision("Purchase Invoice Item", "item_tax_amount"),
								),
								"remarks": self.remarks or _("Accounting Entry for Stock"),
								"cost_center": self.cost_center or frappe.db.get_value(
									"Company", self.company, "cost_center"
								),
							},
							item=tax,
						)
					)

					i += 1

		if self.auto_accounting_for_stock and self.update_stock and valuation_tax:
			for tax in self.get("taxes"):
				if valuation_tax.get(tax.name) and ("PPH 21" in tax.account_head or "__from_charges__" in tax.description):
					gl_entries.append(
						self.get_gl_dict(
							{
								"account": tax.account_head,
								"cost_center": tax.cost_center,
								"against": self.supplier,
								"credit": valuation_tax[tax.name],
								"credit_in_transaction_currency": flt(
									valuation_tax[tax.name] / self.conversion_rate,
									frappe.get_precision("Purchase Invoice Item", "item_tax_amount"),
								),
								"remarks": self.remarks or _("Accounting Entry for Stock"),
								"cost_center": self.cost_center or frappe.db.get_value(
									"Company", self.company, "cost_center"
								),
							},
							item=tax,
						)
					)


	def make_item_gl_entries_spk(self, gl_entries):
		
		remarks = self.get("remarks") or _(
			"Accounting Entry for {0} {1}"
		).format(self.doctype, self.name)

		total_debit = 0.0

		# ── DEBIT : expense_account per item ────────────────────────────────── #
		for item in self.get("items"):
			base_amount = flt(item.base_amount)
			if not base_amount:
				continue

			if not item.expense_account:
				frappe.throw(
					_("Baris {0} (Item: <b>{1}</b>): <b>Expense Account</b> belum diisi.").format(
						item.idx, item.item_code or item.item_name
					)
				)

			# Untuk multi-currency: amount_in_account_currency = amount (mata uang transaksi)
			amount_in_txn_currency = flt(item.amount)
			gl_entries.append(
				self.get_gl_dict(
					{
						"account"                    : item.expense_account,
						"debit"                      : base_amount,
						"debit_in_account_currency"  : (
							amount_in_txn_currency
							if self.party_account_currency != self.company_currency
							else base_amount
						),
						"against"                    : self.credit_to,

						"cost_center"				 : self.cost_center or frappe.db.get_value(
														"Company", self.company, "cost_center"
													   ),
						"project"                    : item.project or self.project,
						"remarks"                    : remarks,
						"voucher_detail_no"          : item.name,
					},
					item.get("account_currency") or self.company_currency,
				)
			)

			total_debit += base_amount

		if not total_debit:
			return

		# total_debit memakai mata uang perusahaan, sedangkan tax_amount masih
		# mata uang invoice, jadi dikali kurs dulu sebelum dijumlahkan. Untuk
		# invoice rupiah kursnya 1 sehingga hasilnya tidak berubah.
		conversion_rate = flt(self.conversion_rate) or 1.0

		# Charges (materai dsb.) menambah hutang seperti PPN: barisnya Add dan
		# ikut grand_total, lalu make_tax_gl_entries mendebit akunnya. Dulu
		# charges di sini dibalik tandanya sehingga credit_to kurang 2x total
		# charges dari debitnya dan jurnal tidak seimbang.
		total_charges_pp = 0
		total_charges_txn = 0
		for tax in self.taxes:
			if ("__from_pph_lainnya__" in (tax.description or "")
				or "__from_ppn__" in (tax.description or "")
				or "__from_charges__" in (tax.description or "")
				or "__from_pb__" in (tax.description or "")
				or REF_TAX_MARKER in (tax.description or "")
				or tax.description == RETENSI_MARKER
				or tax.description == DP_MARKER):

				total_charges_pp += flt(tax.tax_amount) * conversion_rate
				total_charges_txn += flt(tax.tax_amount)

		credit_amount = flt(total_debit + total_charges_pp, self.precision("base_grand_total"))

		# ── CREDIT : credit_to (hutang ke supplier) ──────────────────────────── #
		# Kumpulkan semua expense_account unik sebagai "against" label
		against_accounts = ", ".join(
			sorted({item.expense_account for item in self.get("items") if item.expense_account})
		)

		# Nilai credit dalam mata uang party (jika multi-currency)
		if self.party_account_currency == self.company_currency:
			credit_in_party_currency = credit_amount
		else:
			# Hitung ulang dari item.amount dan baris pajak bertanda dalam mata uang transaksi
			credit_in_party_currency = flt(
				sum(flt(item.amount) for item in self.get("items") if flt(item.amount))
			) + total_charges_txn

		gl_entries.append(
			self.get_gl_dict(
				{
					"account"                   : self.credit_to,
					"party_type"                : "Supplier",
					"party"                     : self.supplier,
					"credit"                    : credit_amount,              # base (IDR)
					"credit_in_account_currency": credit_in_party_currency,  # mata uang party
					"against"                   : against_accounts,
					"remarks"                   : remarks,

					"cost_center": self.cost_center or frappe.db.get_value(
						"Company", self.company, "cost_center"
					),
				},
				self.party_account_currency,
			)
		)

	def tipe_akun_leasing(self):
		"""'jasa' kalau invoice ini dari PO Service Request atau tanpa PO, selain itu 'barang'."""
		daftar_po = {d.purchase_order for d in self.items if d.purchase_order}
		if not daftar_po:
			return "jasa"

		ada_service = frappe.get_all(
			"Purchase Order",
			filters={"name": ["in", list(daftar_po)], "sub_purchase_type": "Service Request"},
			limit=1,
		)
		return "jasa" if ada_service else "barang"

	def make_item_gl_entries_leasing(self, gl_entries, pajak_dijurnal=0):
		"""
		GL Entries untuk Purchase Invoice dengan invoice_type == 'Leasing' / 'Sewa'.
		D: AP in transit sebesar grand total dikurangi pajak yang dijurnal sendiri
		(make_tax_gl_entries, nilainya debit - kredit), K: Hutang Leasing sebesar grand total.
		"""
		remarks = (
			"Keterangan {2}. Accounting Entry for {0} {1}. "
		).format(self.doctype, self.name, self.keterangan)

		# Semua baris di bawah dibuat dengan account_currency = company_currency,
		# jadi nilainya harus mata uang perusahaan. base_grand_total adalah
		# grand_total yang sudah dikali kurs; untuk invoice rupiah nilainya sama.
		grand_total = flt(self.base_grand_total)
		base_amount = flt(
			flt(self.base_grand_total) - flt(pajak_dijurnal), self.precision("base_grand_total")
		)

		# Jenis akun mengikuti PO, sama dengan validate: PO Service Request ke akun
		# jasa, PO lain ke akun barang. Dulu selalu jasa, sehingga PINV leasing dari
		# PO barang mendebit AP in transit jasa padahal PR-nya mengkredit AP in
		# transit barang (Hutang Usaha Pemasok). Tanpa PO tetap jasa seperti dulu.
		tipe = self.tipe_akun_leasing()

		# Hutang dikredit ke credit_to supaya outstanding dan payment ledger-nya
		# ada di akun hutang invoice ini; validate sudah mengisinya sesuai PO.
		supplier_hutang_leasing_account = self.credit_to or method_ambil_account.ambil_hutang_invoice_procurement(
			tipe, self.company
		)
		supplier_ap_in_transit_account = method_ambil_account.ambil_ap_in_transit_procurement(tipe, self.company)

		acc_doc = frappe.get_doc("Account", supplier_ap_in_transit_account)
		if acc_doc.account_type == "Payable":
			gl_entries.append(
				self.get_gl_dict(
					{
						"account"                    : supplier_ap_in_transit_account,
						"debit"                      : base_amount,
						"debit_in_account_currency"  : base_amount,
						"against"                    : supplier_hutang_leasing_account,
						"cost_center"                : self.cost_center,
						"project"                    : self.project,
						"remarks"                    : remarks,
						"party_type"                 : "Supplier",
						"party"                      : self.supplier,
					},
					self.company_currency,
				)
			)
		else:
			gl_entries.append(
				self.get_gl_dict(
					{
						"account"                    : supplier_ap_in_transit_account,
						"debit"                      : base_amount,
						"debit_in_account_currency"  : base_amount,
						"against"                    : supplier_hutang_leasing_account,
						"cost_center"                : self.cost_center,
						"project"                    : self.project,
						"remarks"                    : remarks,
					},
					self.company_currency,
				)
			)

		acc_doc = frappe.get_doc("Account", supplier_hutang_leasing_account)
		if acc_doc.account_type == "Payable":
			gl_entries.append(
				self.get_gl_dict(
					{
						"account"                    : supplier_hutang_leasing_account,
						"credit"                     : grand_total,
						"credit_in_account_currency" : grand_total,
						"against"                    : supplier_ap_in_transit_account,
						"cost_center"                : self.cost_center,
						"project"                    : self.project,
						"remarks"                    : remarks,
						"party_type"                 : "Supplier",
						"party"                      : self.supplier,
					},
					self.company_currency,
				)
			)
		else:
			gl_entries.append(
				self.get_gl_dict(
					{
						"account"                    : supplier_hutang_leasing_account,
						"credit"                     : grand_total,
						"credit_in_account_currency" : grand_total,
						"against"                    : supplier_ap_in_transit_account,
						"cost_center"                : self.cost_center,
						"project"                    : self.project,
						"remarks"                    : remarks,
					},
					self.company_currency,
				)
			)

	def make_item_gl_entries_custom(self, gl_entries):
		# item gl entries
		stock_items = self.get_stock_items()
		if self.update_stock and self.auto_accounting_for_stock:
			warehouse_account = get_warehouse_account_map(self.company)

		landed_cost_entries = get_item_account_wise_additional_cost(self.name)

		voucher_wise_stock_value = {}
		if self.update_stock:
			stock_ledger_entries = frappe.get_all(
				"Stock Ledger Entry",
				fields=["voucher_detail_no", "stock_value_difference", "warehouse"],
				filters={"voucher_no": self.name, "voucher_type": self.doctype, "is_cancelled": 0},
			)
			for d in stock_ledger_entries:
				voucher_wise_stock_value.setdefault(
					(d.voucher_detail_no, d.warehouse), d.stock_value_difference
				)

		valuation_tax_accounts = [
			d.account_head
			for d in self.get("taxes")
			if d.category in ("Valuation", "Valuation and Total")
			and flt(d.base_tax_amount_after_discount_amount)
		]

		exchange_rate_map, net_rate_map = get_purchase_document_details(self)

		provisional_accounting_for_non_stock_items = cint(
			frappe.get_cached_value(
				"Company", self.company, "enable_provisional_accounting_for_non_stock_items"
			)
		)
		if provisional_accounting_for_non_stock_items:
			self.get_provisional_accounts()

		for item in self.get("items"):
			if flt(item.base_net_amount):
				if item.item_code:
					frappe.get_cached_value("Item", item.item_code, "asset_category")

				if (
					self.update_stock
					and self.auto_accounting_for_stock
					and (item.item_code in stock_items or item.is_fixed_asset)
				):
					account_currency = get_account_currency(item.expense_account)
					# warehouse account
					warehouse_debit_amount = self.make_stock_adjustment_entry(
						gl_entries, item, voucher_wise_stock_value, account_currency
					)

					if item.from_warehouse:
						gl_entries.append(
							self.get_gl_dict(
								{
									"account": warehouse_account[item.warehouse]["account"],
									"against": warehouse_account[item.from_warehouse]["account"],
									"cost_center": item.cost_center,
									"project": item.project or self.project,
									"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
									"debit": warehouse_debit_amount,
									"debit_in_transaction_currency": item.net_amount,
								},
								warehouse_account[item.warehouse]["account_currency"],
								item=item,
							)
						)

						credit_amount = item.base_net_amount
						if self.is_internal_supplier and item.valuation_rate:
							credit_amount = flt(item.valuation_rate * item.stock_qty)

						# Intentionally passed negative debit amount to avoid incorrect GL Entry validation
						gl_entries.append(
							self.get_gl_dict(
								{
									"account": warehouse_account[item.from_warehouse]["account"],
									"against": warehouse_account[item.warehouse]["account"],
									"cost_center": item.cost_center,
									"project": item.project or self.project,
									"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
									"debit": -1 * flt(credit_amount, item.precision("base_net_amount")),
									"debit_in_transaction_currency": item.net_amount,
								},
								warehouse_account[item.from_warehouse]["account_currency"],
								item=item,
							)
						)

						# Do not book expense for transfer within same company transfer
						if not self.is_internal_transfer():
							acc_doc = frappe.get_doc("Account", item.expense_account)
							if acc_doc.account_type == "Payable":
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": item.expense_account,
											"against": self.supplier,
											"debit": flt(item.base_net_amount, item.precision("base_net_amount")),
											"debit_in_transaction_currency": item.net_amount,
											"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
											"cost_center": item.cost_center,
											"project": item.project,
											"party_type": "Supplier",
											"party": self.supplier
										},
										account_currency,
										item=item,
									)
								)
							else:
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": item.expense_account,
											"against": self.supplier,
											"debit": flt(item.base_net_amount, item.precision("base_net_amount")),
											"debit_in_transaction_currency": item.net_amount,
											"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
											"cost_center": item.cost_center,
											"project": item.project,
										},
										account_currency,
										item=item,
									)
								)

					else:
						if not self.is_internal_transfer():
							acc_doc = frappe.get_doc("Account", item.expense_account)
							if acc_doc.account_type == "Payable":
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": item.expense_account,
											"against": self.supplier,
											"debit": warehouse_debit_amount,
											"debit_in_transaction_currency": flt(
												warehouse_debit_amount / self.conversion_rate,
												item.precision("net_amount"),
											),
											"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
											"cost_center": item.cost_center,
											"project": item.project or self.project,
											"party_type": "Supplier",
											"party": self.supplier
										},
										account_currency,
										item=item,
									)
								)
							else:
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": item.expense_account,
											"against": self.supplier,
											"debit": warehouse_debit_amount,
											"debit_in_transaction_currency": flt(
												warehouse_debit_amount / self.conversion_rate,
												item.precision("net_amount"),
											),
											"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
											"cost_center": item.cost_center,
											"project": item.project or self.project,
										},
										account_currency,
										item=item,
									)
								)

					# Amount added through landed-cost-voucher
					if landed_cost_entries:
						if (item.item_code, item.name) in landed_cost_entries:
							for account, base_amount in landed_cost_entries[
								(item.item_code, item.name)
							].items():
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": account,
											"against": item.expense_account,
											"cost_center": item.cost_center,
											"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
											"credit": flt(base_amount["base_amount"]),
											"credit_in_account_currency": flt(base_amount["amount"]),
											"credit_in_transaction_currency": item.net_amount,
											"project": item.project or self.project,
										},
										item=item,
									)
								)

					# sub-contracting warehouse
					if flt(item.rm_supp_cost):
						supplier_warehouse_account = warehouse_account[self.supplier_warehouse]["account"]
						if not supplier_warehouse_account:
							frappe.throw(
								_("Please set account in Warehouse {0}").format(self.supplier_warehouse)
							)
						gl_entries.append(
							self.get_gl_dict(
								{
									"account": supplier_warehouse_account,
									"against": item.expense_account,
									"cost_center": item.cost_center,
									"project": item.project or self.project,
									"remarks": self.get("remarks") or _("Accounting Entry for Stock"),
									"credit": flt(item.rm_supp_cost),
									"credit_in_transaction_currency": item.net_amount,
								},
								warehouse_account[self.supplier_warehouse]["account_currency"],
								item=item,
							)
						)

				else:
					expense_account = (
						item.expense_account
						if (not item.enable_deferred_expense or self.is_return)
						else item.deferred_expense_account
					)

					account_currency = get_account_currency(expense_account)
					amount, base_amount = self.get_amount_and_base_amount(item, None)

					if provisional_accounting_for_non_stock_items:
						self.make_provisional_gl_entry(gl_entries, item)

					if not self.is_internal_transfer():

						acc_doc = frappe.get_doc("Account", item.expense_account)

						# Kolom debit GL memakai mata uang perusahaan. item.valuation_rate
						# sudah mata uang perusahaan, sedangkan item.rate dan tax_amount
						# masih mata uang invoice, jadi keduanya dikali kurs dulu. Untuk
						# invoice rupiah kursnya 1 sehingga hasilnya tidak berubah.
						conversion_rate = flt(self.conversion_rate) or 1.0

						total_taxes = 0
						for ri in self.taxes:
							if ri.category == "Valuation and Total" and "PPH 21" in ri.account_head:
								total_taxes += flt(ri.tax_amount) * conversion_rate

						item_debit = (
							flt(item.valuation_rate) * item.qty
							if flt(item.valuation_rate)
							else flt(item.rate) * item.qty * conversion_rate
						) - total_taxes

						if acc_doc.account_type == "Payable":
							gl_entries.append(
								self.get_gl_dict(
									{
										"account": expense_account,
										"against": self.supplier,
										"debit": item_debit,
										"debit_in_transaction_currency": amount,
										"cost_center": item.cost_center,
										"project": item.project or self.project,
										"party_type": "Supplier",
										"party": self.supplier,
										"voucher_detail_no": item.name
									},
									account_currency,
									item=item,
								)
							)
						else:
							gl_entries.append(
								self.get_gl_dict(
									{
										"account": expense_account,
										"against": self.supplier,
										"debit": item_debit,
										"debit_in_transaction_currency": amount,
										"cost_center": item.cost_center,
										"project": item.project or self.project,
										"voucher_detail_no": item.name
									},
									account_currency,
									item=item,
								)
							)

						# check if the exchange rate has changed
						if item.get("purchase_receipt") and self.auto_accounting_for_stock:
							if (
								exchange_rate_map[item.purchase_receipt]
								and self.conversion_rate != exchange_rate_map[item.purchase_receipt]
								and item.net_rate == net_rate_map[item.pr_detail]
								and item.item_code in stock_items
							):
								discrepancy_caused_by_exchange_rate_difference = (
									item.qty * item.net_rate
								) * (exchange_rate_map[item.purchase_receipt] - self.conversion_rate)

								gl_entries.append(
									self.get_gl_dict(
										{
											"account": expense_account,
											"against": self.supplier,
											"debit": discrepancy_caused_by_exchange_rate_difference,
											"cost_center": item.cost_center,
											"project": item.project or self.project,
											"voucher_detail_no": item.name,
										},
										account_currency,
										item=item,
									)
								)
								gl_entries.append(
									self.get_gl_dict(
										{
											"account": self.get_company_default("exchange_gain_loss_account"),
											"against": self.supplier,
											"credit": discrepancy_caused_by_exchange_rate_difference,
											"cost_center": item.cost_center,
											"project": item.project or self.project,
											"voucher_detail_no": item.name,
										},
										account_currency,
										item=item,
									)
								)

			if item.is_fixed_asset and item.landed_cost_voucher_amount:
				self.update_gross_purchase_amount_for_linked_assets(item)

def proposal_bapp_purchase_invoice(doc):
	"""Proposal dari BAPP yang ditagih invoice ini, kalau invoice-nya dari BAPP."""
	if doc.get("document_type") != "BAPP" or not doc.get("document_no"):
		return None

	return frappe.db.get_value("BAPP", doc.document_no, "proposal")

def jumlah_retensi_form(doc):
	"""Retensi dari field Retensi (%) di form, dihitung dari net total."""
	return flt(flt(doc.net_total) * flt(doc.get("retensi")) / 100, doc.precision("retensi_amount"))

def retensi_ditahan(doc):
	"""Bagian retensi_amount yang masih ditahan di outstanding hutang supplier.

	Retensi yang sudah dipotong lewat baris taxes RETENSI_MARKER tidak ada lagi
	di outstanding (sudah pindah ke akun retensi), jadi tidak ikut ditahan.
	Invoice lama tanpa baris itu tetap ditahan penuh seperti sebelumnya.
	"""
	dipotong = -sum(
		flt(t.tax_amount) for t in doc.get("taxes") or [] if t.description == RETENSI_MARKER
	)
	return max(flt(doc.get("retensi_amount")) - dipotong, 0)

def proposal_purchase_invoice(doc):
	"""Proposal invoice: dari item, atau dari BAPP kalau invoice-nya dari BAPP."""
	for item in doc.get("items") or []:
		if item.get("proposal"):
			return item.proposal

	return proposal_bapp_purchase_invoice(doc)

def akun_retensi_invoice(doc, throw=True):
	"""Akun retensi invoice: Proposal Type untuk invoice proposal/BAPP, selain itu
	STH Accounting Settings."""
	proposal = proposal_purchase_invoice(doc)
	if proposal:
		return method_ambil_account.ambil_proposal_retensi(proposal, doc.company, throw=throw)

	return akun_retensi_setting(doc.company)

@frappe.whitelist()
def get_akun_retensi(company, proposal=None, document_type=None, document_no=None):
	"""Akun retensi untuk form PINV (sync_to_taxes); tidak throw, validasi di server."""
	if not company:
		return None

	doc = frappe._dict(
		company=company,
		document_type=document_type,
		document_no=document_no,
		items=[frappe._dict(proposal=proposal)],
	)
	return akun_retensi_invoice(doc, throw=False) or None

def akun_retensi_setting(company):
	"""Akun retensi company dari STH Accounting Settings, tabel Retensi Purchase Invoice."""
	if not company:
		return None

	setelan = frappe.get_cached_doc("STH Accounting Settings")
	for row in setelan.get("sth_accounting_settings_retensi") or []:
		if row.company == company:
			return row.akun_retensi
	return None

@frappe.whitelist()
def get_all_training_event_by_supplier(supplier):
  events = frappe.get_all(
	"Training Event",
	filters={
	  "supplier": supplier,
	  "docstatus": 1,
	  "custom_purchase_invoice": ["is", "not set"],
	},
	fields=[
	  "name",
	  "custom_posting_date",
	  "supplier",
	],
	order_by="custom_posting_date desc"
  )

  return events

@frappe.whitelist()
def get_all_training_event():
    return frappe.db.sql("""
        SELECT
            te.name,
            te.custom_posting_date,
            te.supplier,
            s.supplier_name,
			te.unit
        FROM `tabTraining Event` te
        LEFT JOIN `tabSupplier` s ON s.name = te.supplier
        WHERE
            te.docstatus = 1
            AND NOT EXISTS (
                SELECT 1
                FROM `tabPurchase Invoice` pi
                WHERE
                    pi.docstatus = 1
                    AND pi.document_type = 'Training Event'
                    AND pi.document_no = te.name
            )
        ORDER BY te.custom_posting_date DESC
    """, as_dict=True)

# @frappe.whitelist()
# def get_item_costing_in_training_events(training_events):
#   training_events = frappe.parse_json(training_events)
#   return frappe.db.sql("""
# 	SELECT
# 	i.name as item,
# 	i.item_name as item_code,
# 	i.stock_uom as stock_uom,
# 	SUM(tec.total_amount) as total_amount
# 	FROM `tabTraining Event Costing` as tec
# 	JOIN `tabExpense Claim Type` as ect ON ect.name = tec.expense_type
# 	JOIN `tabItem` as i ON i.name = "20102005"
# 	WHERE tec.parent IN %(training_events)s
# 	GROUP BY i.name, i.item_name, i.stock_uom;
#   """, {"training_events": tuple(training_events)}, as_dict=True)

@frappe.whitelist()
def get_item_costing_in_training_events(training_events):
    training_events = frappe.parse_json(training_events)

    return frappe.db.sql("""
        SELECT
            i.name AS item,
            i.item_name AS item_code,
            i.stock_uom,
            tec.total_amount,
			tec.expense_type
        FROM `tabTraining Event Costing` tec
        JOIN `tabItem` i
            ON i.name = "20102005"
        WHERE tec.parent IN %(training_events)s
    """, {
        "training_events": tuple(training_events)
    }, as_dict=True)


def update_cwip_expense_accounts(doc):
	if doc.cwip_asset and doc.asset_category:
		asset_category_doc = frappe.get_cached_doc('Asset Category', doc.asset_category)

		cwip_account = ""
		for row in asset_category_doc.accounts:
			if row.company_name == doc.company:
				if row.capital_work_in_progress_account:
					cwip_account = row.capital_work_in_progress_account

		if not cwip_account:
			frappe.throw(
				_('Capital Work in Progress Account is not set for Company {0}').format(doc.company),
				title=_('CWIP Account Missing')
			)

		for item in doc.items:
			item.expense_account = cwip_account

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_purchase_receipt_with_po(doctype, txt, searchfield, start, page_len, filters):
	"""
	Custom query untuk mendapatkan Purchase Receipt yang itemnya
	mengandung Purchase Order tertentu
	"""

	purchase_order = filters.get("purchase_order")
	company = filters.get("company")
	status_not_in = filters.get("status", ["Closed", "Completed", "Return Issued"])

	conditions = []
	values = []

	# Base conditions
	if company:
		conditions.append("pr.company = %s")
		values.append(company)

	conditions.append("pr.docstatus = 1")
	conditions.append("pr.is_return = 0")

	# Status filter
	if status_not_in:
		placeholders = ", ".join(["%s"] * len(status_not_in))
		conditions.append(f"pr.status NOT IN ({placeholders})")
		values.extend(status_not_in)

	# Search filter
	if txt:
		conditions.append("pr.name LIKE %s")
		values.append(f"%{txt}%")

	# Filter berdasarkan Purchase Order di items
	po_condition = ""
	if purchase_order:
		po_condition = """
		AND EXISTS (
			SELECT 1
			FROM `tabPurchase Receipt Item` pri
			WHERE pri.parent = pr.name
			AND pri.purchase_order = %s
		)
		"""
		values.append(purchase_order)

	where_clause = " AND ".join(conditions) if conditions else "1=1"

	query = f"""
		SELECT DISTINCT
			pr.name,
			pr.supplier,
			pr.posting_date,
			pr.grand_total
		FROM
			`tabPurchase Receipt` pr
		WHERE
			{where_clause}
			{po_condition}
		ORDER BY
			pr.posting_date DESC, pr.name DESC
		LIMIT
			{start}, {page_len}
	"""

	return frappe.db.sql(query, tuple(values))


@frappe.whitelist()
def get_purchase_receipts_by_po(purchase_order):
	"""
	Alternative method: Get list of Purchase Receipts containing specific PO
	Returns list of PR names
	"""

	if not purchase_order:
		return []

	pr_list = frappe.db.sql("""
		SELECT DISTINCT parent
		FROM `tabPurchase Receipt Item`
		WHERE purchase_order = %s
		AND docstatus = 1
	""", purchase_order, as_dict=1)

	return [pr.parent for pr in pr_list]

def get_or_create_cost_center(kode_vra, company):
    """
    Ambil Cost Center dengan nama = kode_vra untuk company terkait.
    Kalau belum ada (mis. kendaraan belum sempat membuat cost center-nya sendiri),
    buat otomatis mengikuti pola yang sama seperti Alat Berat Dan Kendaraan.
    """
    existing = frappe.db.get_value("Cost Center", {"cost_center_name": kode_vra, "company": company}, "name")
    if existing:
        return existing

    company_doc = frappe.get_cached_doc("Company", company)

    cc = frappe.new_doc("Cost Center")
    cc.cost_center_name = kode_vra
    cc.parent_cost_center = "VRA - {0}".format(company_doc.abbr)
    cc.company = company
    cc.is_group = 0
    cc.flags.ignore_permissions = True
    cc.insert()

    return cc.name


@frappe.whitelist()
def get_uang_muka_tersedia(company, supplier, credit_to, purchase_orders=None, is_return=0, termin=None):
	"""Uang muka yang masih bisa ditarik, untuk peringatan di form.

	Dipanggil form waktu item ditarik dari Purchase Receipt dan waktu invoice
	dibuat dari Purchase Receipt, supaya uang mukanya ketahuan sebelum dokumen
	disimpan — bukan baru waktu penjaga di validate menolak.

	Yang dikirim form cuma field penentunya, bukan seluruh dokumen: invoice-nya
	belum tersimpan, dan doc bikinan sendiri lewat new_doc() dijamin punya
	default semua field yang dibaca get_advance_entries().
	"""
	if not frappe.has_permission("Purchase Invoice", "read"):
		frappe.throw(_("Tidak punya akses ke Purchase Invoice."), frappe.PermissionError)

	doc = frappe.new_doc("Purchase Invoice")
	doc.company = company
	doc.supplier = supplier
	doc.credit_to = credit_to
	doc.is_return = cint(is_return)
	doc.termin = termin

	for purchase_order in frappe.parse_json(purchase_orders) or []:
		doc.append("items", {"purchase_order": purchase_order})

	return doc.uang_muka_tersedia()
