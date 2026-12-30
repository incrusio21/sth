app_name = "sth"
app_title = "STH"
app_publisher = "DAS"
app_description = "STH Module"
app_email = "digitalasiasolusindo@gmail.com"
app_license = "mit"
# required_apps = []

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
app_include_css = ["/assets/sth/css/lib/tabulator.min.css","sth.bundle.css"]
app_include_js = [
	"/assets/sth/js/lib/tabulator.min.js",
	"/assets/sth/js/lib/xlsx.full.min.js",
	"/assets/sth/js/lib/jspdf.min.js",
	"/assets/sth/js/lib/jspdf.plugin.autotable.js",
	"/assets/sth/js/lib/html2pdf.bundle.min.js",
	"sth.bundle.js",
	"/assets/sth/js/payment_entry_list.js?v=1018",
]

# include js, css files in header of web template
# web_include_css = "/assets/sth/css/sth.css"
# web_include_js = "/assets/sth/js/sth.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "sth/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
page_js = {"print" : "public/js/override/print_override.js"}

# include js in doctype views
doctype_js = {
	"Accounting Period": "public/js/accounting_period.js",
	"Asset": "public/js/asset.js",
	"Asset Capitalization": "public/js/asset_capitalization.js",
	"Attendance": "public/js/attendance.js",
	"Company": "public/js/company.js",
	"Contract Template": "public/js/contract_template.js",
	"Costing Panen": "public/js/costing_kebun.js",
	"Costing Perawatan": "public/js/costing_kebun.js",
	"Currency Exchange": "public/js/currency_exchange.js",
	"Customer": "public/js/customer.js",
	"Delivery Note": "public/js/delivery_note.js",
	"Driver": "public/js/driver.js",
	"Employee": "public/js/employee.js",
	"Exit Interview": "public/js/exit_interview.js",
	"Expense Claim": "public/js/expense_claim.js",
	"Item": "public/js/item.js",
	"Item Group": "public/js/item_group.js",
	"Item Price": "public/js/item_price.js",
	"Loan": "hr_customize/custom/loan.js",
	"Loan Product": "hr_customize/custom/loan_product.js",
	"Leave Application": "public/js/leave_application.js",
	"Leave Allocation": "public/js/leave_type_aktif.js",
	"Compensatory Leave Request": "public/js/leave_type_aktif.js",
	"Leave Policy": "public/js/leave_type_aktif.js",
	"Material Request": "public/js/material_request.js",
	"Payroll Entry": ["hr_customize/custom/payroll_entry.js", "public/js/pembayaran_payroll.js"],
	# "Payment Entry": ["hr_customize/custom/payment_entry.js",
	# 				  "public/js/payment_entry.js","public/js/payment_entry_leasing.js"],
	"Payment Entry": ["public/js/payment_entry.js","public/js/payment_entry_leasing.js", "public/js/pembayaran_payroll.js"],
	"Project": "legal/custom/project.js",
	# "Purchase Invoice": [
	#     "buying_sth/custom/purchase_invoice.js", 
	#     "legal/custom/purchase_invoice.js", 
	#     "accounting_sth/custom/non_voucher_match.js",
	#     "accounting_sth/custom/override_purchase_invoice.js",
	#     "public/js/purchase_invoice.js",
	#     "procurement_sth/custom_js/purchase_invoice_custom_charges.js", 
	# ],
	"Purchase Invoice": [
		"accounting_sth/custom/override_purchase_invoice.js",
		"public/js/purchase_invoice.js",
	],
	# "Purchase Order": ["buying_sth/custom/purchase_order.js","public/js/purchase_order.js"],
	"Purchase Order": "public/js/purchase_order.js",
	"Purchase Receipt": [
		"buying_sth/custom/purchase_receipt.js", 
		"legal/custom/purchase_receipt.js",
		"public/js/purchase_receipt.js"],
	"Quotation": "public/js/quotation.js",
	"Request for Quotation" : "public/js/request_for_quotation.js",
	"Salary Slip": "hr_customize/custom/salary_slip.js",
	"Sales Invoice": "public/js/sales_invoice.js",
	"Sales Order": "public/js/sales_order.js",
	"Stock Entry": "public/js/stock_entry.js",
	"Stock Reconciliation": "public/js/stock_reconciliation.js",
	"Supplier": "public/js/supplier.js",
	"Supplier Quotation": "public/js/supplier_quotation.js",
	"Training Event": "public/js/training_event.js",
	"Travel Request": "public/js/travel_request.js",
	"Task": "public/js/task.js",
	"Expense Claim Type": "public/js/expense_claim_type.js",
	"Employee Grievance": "public/js/employee_grievance.js",
}

doctype_list_js = {
	"Attendance" : "hr_customize/custom/attendance_list.js",
	"Request for Quotation" : "public/js/listview/request_for_quotation_list.js",
	"Material Request" : "public/js/listview/material_request_list.js",
}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "sth/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": [
		"sth.jinja.money_in_words_idr",
		"sth.jinja.format_tanggal_id",
		"sth.utils.encrypt",
		"sth.jinja.sum_pengakuan_penjualan_by_nota_piutang",
		"sth.jinja.get_payment_entry_ledger_preview",
		"sth.jinja.get_account_balance",
		"sth.jinja.terbilang",
		# "sth.jinja.format_item_values",
	],
	"filters": ["sth.jinja.strip_html"]
}

# Installation
# ------------

# before_install = "sth.install.before_install"
# after_install = "sth.install.after_install"

boot_session = "sth.startup.boot.boot_session"

after_migrate = [
	"sth.accounting_sth.doctype.pengaturan_link_title.pengaturan_link_title.terapkan_setelah_migrate",
]

# Uninstallation
# ------------

# before_uninstall = "sth.uninstall.before_uninstall"
# after_uninstall = "sth.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "sth.utils.before_app_install"
# after_app_install = "sth.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "sth.utils.before_app_uninstall"
# after_app_uninstall = "sth.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "sth.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }

permission_query_conditions = {
	"Employee": "sth.custom.employee.get_permission_query_conditions",
}
#
has_permission = {
	"Number Card": "sth.custom.perlu_approval.has_permission_number_card",
}

standard_queries = {

	"Bank": "sth.controllers.queries.get_bank_query",
	"Customer": "sth.controllers.queries.customer_query",
	# "Expense Claim Type": "sth.controllers.queries.get_expense_claim_type",
	"Item Group": "sth.controllers.queries.item_group_query",
	"Kegiatan": "sth.controllers.queries.kegiatan_query",
	"Months": "sth.controllers.queries.month_query",
	"Monitoring Proses Control": "sth.controllers.queries.monitoring_proses_control_query",
	# "Unit": "sth.controllers.queries.unit_query_by_company",
	# "Unit": "sth.controllers.queries.unit_query",
}

# DocType Class
# ---------------
# Override standard doctype classes


override_doctype_class = {
	# "Loan Application": "sth.overrides.loan_application.LoanApplication",
	"Accounting Period": "sth.overrides.accounting_period.SthAccountingPeriod",
	"Asset": "sth.overrides.asset.Asset",
	"Asset Capitalization": "sth.overrides.asset_capitalization.AssetCapitalization",
	"Asset Depreciation Schedule": "sth.overrides.asset_depreciation_schedule.AssetDepreciationSchedule",
	"Asset Movement": "sth.overrides.asset_movement.AssetMovement",
	"Attendance": "sth.overrides.attendance.Attendance",
	"Bank Account": "sth.overrides.bank_account.BankAccount",
	"Contract Template": "sth.overrides.contract_template.ContractTemplate",
	"Currency Exchange": "sth.overrides.currency_exchange.CurrencyExchange",
	"Customer": "sth.overrides.customer.Customer",
	"Delivery Note": "sth.overrides.delivery_note.DeliveryNote",
	"Employee Promotion": "sth.overrides.employee_promotion.STHEmployeePromotion",
	"Employee Transfer": "sth.overrides.employee_transfer.STHEmployeeTransfer",
	"Event": "sth.overrides.event.Event",
	"Exit Interview": "sth.overrides.exit_interview.ExitInterview",
	"Expense Claim": "sth.overrides.expense_claim.ExpenseClaim",
	"File": "sth.overrides.file.File",
	"Item": "sth.overrides.item.Item",
	"Leave Application": "sth.overrides.leave_application.LeaveApplication",
	"Loan Disbursement": "sth.overrides.loan_disbursement.STHLoanDisbursement",
	"Loan Repayment Schedule": "sth.overrides.loan_repayment_schedule.STHLoanRepaymentSchedule",
	"Payroll Entry": "sth.overrides.payroll_entry.PayrollEntry",
	"Purchase Invoice": "sth.overrides.purchase_invoice.SthPurchaseInvoice",
	"Purchase Receipt": "sth.overrides.purchase_receipt.SthPurchaseReceipt",
	"Sales Invoice": "sth.overrides.sales_invoice.SalesInvoice",
	"Salary Slip": "sth.overrides.salary_slip.SalarySlip",
	"Stock Entry": "sth.overrides.stock_entry.StockEntry",
	"Stock Reconciliation": "sth.overrides.stock_reconciliation.StockReconciliation",
	"Submission Queue": "sth.overrides.submission_queue.SthSubmissionQueue",
	"Supplier": "sth.overrides.supplier.Supplier",
	"Supplier Quotation": "sth.overrides.supplier_quotation.STHSupplierQuotation",
	"Payment Entry": "sth.overrides.payment_entry.PaymentEntry",
	"Expense Claim Type": "sth.overrides.expense_claim_type.ExpenseClaimType",
}

# Document Events
# ---------------
# Hook on document methods and events

# Ikut didaftarkan ke Closed Documents-nya Accounting Period. frappe.get_hooks
# menggabungkan daftar ini dengan milik erpnext, jadi ketiganya ikut terisi
# sendiri waktu Accounting Period baru dibuat maupun waktu tombol Get Doctypes
# For Closing ditekan. Penguncian dokumennya sendiri dipasang lewat doc_events di
# bawah, bukan lewat hook ini.
period_closing_doctypes = [
	"Data TBS",
	"Sounding Stock CPO di BST",
	"Sounding Stock Palm Kernel di Bunker Kernel",
]

doc_events = {
	# PPh21 TER, dulu dari app pph21_addons
	"Salary Slip": {
		"validate": "sth.hr_customize.pph21.calculate_tax",
	},
	"Number Card": {
		"validate": "sth.custom.perlu_approval.isi_document_type_number_card",
	},
	# untuk kriteria upload
	"*": {
		# company yang sudah pindah server, hanya aktif kalau diisi di site_config
		"before_validate": "sth.custom.kunci_company.tolak_company_terkunci",
		"before_cancel": "sth.custom.kunci_company.tolak_company_terkunci",
		"before_update_after_submit": "sth.custom.kunci_company.tolak_company_terkunci",
		"after_insert": "sth.custom.api.approve_api",
		"on_update": "sth.finance_sth.doctype.kriteria_dokumen_finance.kriteria_dokumen_finance.create_kriteria_upload_document",
		"validate": "sth.finance_sth.doctype.kriteria_dokumen_finance.kriteria_dokumen_finance.validate_mandatory_document_workflow",
		"before_submit": "sth.finance_sth.doctype.kriteria_dokumen_finance.kriteria_dokumen_finance.validate_mandatory_document",
		"on_trash": [
			"sth.custom.kunci_company.tolak_company_terkunci",
			"sth.finance_sth.doctype.kriteria_dokumen_finance.kriteria_dokumen_finance.delete_kriteria_upload_document",
		],
		"on_submit":"sth.custom.payment_entry.check_payment_notification"
	},

	# Costing otomatis dan pembatalannya dipegang controller-nya sendiri
	# (SthAccountingPeriod.on_submit / on_cancel / on_trash), jadi tidak
	# didaftarkan lagi di sini.
	"Accounting Period":{
		"validate": "sth.custom.period_closing_voucher.check_invoice_asuransi_sewa_accounting_period",
		# urutannya sengaja: BKM dulu, baru upah, baru slip gaji, mengikuti
		# urutan kerjanya. Yang paling hulu yang harus ketahuan lebih dulu.
		"before_submit": [
			"sth.accounting_sth.validasi_closing.validasi_sebelum_closing",
			"sth.overrides.accounting_period.check_unsubmitted_salary_slip",
		],
		# arah buka dijaga kebalikannya: mill dibuka dulu, baru kebun
		"before_cancel": [
    	"sth.accounting_sth.validasi_closing.validasi_sebelum_batal",
    	"sth.overrides.accounting_period.remove_submission_queue",
    ],
	},

	"Data TBS": {
		"validate": "sth.overrides.accounting_period.validasi_periode_tertutup",
	},
	"Sounding Stock CPO di BST": {
		"validate": "sth.overrides.accounting_period.validasi_periode_tertutup",
	},
	"Sounding Stock Palm Kernel di Bunker Kernel": {
		"validate": "sth.overrides.accounting_period.validasi_periode_tertutup",
	},

	"Asset": {
		"validate": ["sth.accounting_sth.custom.asset.cek_prec_untuk_asset",
			   "sth.overrides.asset.validate_company",
			   "sth.utils.qr_generator.validate_create_qr",
			  
			   ],
		"on_update":  "sth.finance_sth.custom.asset.calculate_penyusutan_fiscal",
		"on_update_after_submit":"sth.sales_sth.custom.asset.track_insurance_changes",
		"on_submit": "sth.overrides.asset.validate_asset_for_vra_progress"
	},
	"Attendance": {
		"validate": "sth.hr_customize.custom.attendance.Attendance",
		"on_submit": "sth.hr_customize.custom.attendance.Attendance",
		"on_cancel": "sth.hr_customize.custom.attendance.Attendance",
		"repair_employee_payment_log": "sth.hr_customize.custom.attendance.Attendance"
	},
	# doctype milik app iclock — Attendance otomatis dari absen sidik jari
	"Fingerprint Operation Log": {
		"after_insert": "sth.hr_customize.custom.fingerprint_operation_log.enqueue_attendance"
	},
	"Delivery Note": {
		"validate": [
			"sth.sales_sth.custom.quotation.calculate_ongkos_angkut",
			"sth.sales_sth.custom.sales_order.validate_price_list",
			"sth.custom.delivery_note.update_ke_stock_in_transit_account",
			"sth.custom.delivery_note.update_kontrak_penjualan"
		],
		"before_submit": "sth.custom.delivery_note.update_delivered_do",
		"before_cancel": "sth.custom.delivery_note.update_delivered_do",
		"after_insert": "sth.custom.delivery_note.create_kriteria_upload_document",
		# barang masuk gudang transit sesudah stoknya benar-benar keluar, jadi
		# nilai keluarnya bisa dipakai apa adanya sebagai nilai masuk
		"on_submit": "sth.mill.gudang_transit.buat_penerimaan_transit",
		"on_cancel": "sth.mill.gudang_transit.batalkan_penerimaan_transit"
	},
	"Driver": {
		"validate": "sth.utils.qr_generator.validate_create_qr",
	},
	"Employee": {
		"autoname": "sth.custom.employee.autoname_employee",
		"validate": [
			"sth.custom.employee.set_nip",
			"sth.custom.employee.validasi_stasiun_mill",
			"sth.custom.employee.set_coa_stasiun",
		],
		"after_insert": "sth.hr_customize.custom.leave_policy.create_allocations_for_new_employee"
	},
	"Employee Grievance": {
		"validate": "sth.custom.cek_golongan.isi_golongan",
	},
	# "Employee Potongan": {
	# 	"validate": "sth.procurement_sth.custom.item.check_persetujuan",
	# },
	"Event": {
		"validate": ["sth.overrides.event.before_save"],
		"on_update": "sth.overrides.event.on_update"
	},
	"Item": {
		# "validate": ["sth.procurement_sth.custom.item.check_persetujuan","sth.overrides.item.validate_item_name","sth.overrides.item.cek_status"],
		"validate": ["sth.overrides.item.validate_item_name","sth.controllers.persetujuan_ulang.kembali_ke_persetujuan_1","sth.controllers.persetujuan_ulang.tetap_aktif_selama_revisi","sth.overrides.item.cek_status"],
		"after_insert": "sth.procurement_sth.custom.item.cek_status_awal"
	},
	# "Item Group": {
	# 	"validate": "sth.procurement_sth.custom.item.check_persetujuan",
	# },
	"Report": {
		"validate": "sth.custom.report.jaga_satu_default_report_view"
	},
	"Leave Type": {
		"on_change": "sth.hr_customize.custom.leave_type.clear_cache"
	},
	# Leave Type bercentang Disabled tidak boleh dipakai di dokumen baru.
	"Leave Application": {
		"validate": "sth.hr_customize.custom.leave_type.validate_leave_type_aktif"
	},
	"Leave Allocation": {
		"validate": "sth.hr_customize.custom.leave_type.validate_leave_type_aktif"
	},
	"Compensatory Leave Request": {
		"validate": "sth.hr_customize.custom.leave_type.validate_leave_type_aktif"
	},
	"Leave Policy": {
		"validate": "sth.hr_customize.custom.leave_type.validate_leave_policy_aktif",
		"on_submit": "sth.hr_customize.custom.leave_policy.create_annual_leave_allocations"
	},
	"Loan": {
		"validate": "sth.hr_customize.custom.loan.Loan",
	},
	"Loan Product": {
		"validate": "sth.hr_customize.custom.loan_product.LoanProduct",
	},
	"Loan Repayment": {
		"on_cancel": "sth.hr_customize.custom.loan_repayment.LoanRepayment",
	},
	"Loan Disbursement": {
		"on_submit": "sth.hr_customize.custom.loan_disbursement.LoanDisbursement",
		"on_cancel": "sth.hr_customize.custom.loan_disbursement.LoanDisbursement",
	},
	"Material Request": {
		"on_submit": ["sth.custom.material_request.update_ba_reference","sth.custom.material_request.set_pr_sr_status"],
		"on_cancel": "sth.custom.material_request.update_ba_reference",
	},
	"Payment Entry":{
        "on_update": [
			"sth.bank_payment.custom.payment_entry.create_kcm_when_pending_release"
		],
        "before_insert": [
			"sth.bank_payment.custom.payment_entry.reset_kcm_fields_before_insert"
		],
		"after_insert": [
			"sth.finance_sth.custom.cek_kriteria_upload_pe.generate_kriteria_upload_payment", 
			"sth.finance_sth.custom.cek_kriteria_upload_pe.generate_kriteria_upload_payment_pdo", 
		],
		"validate": [
            "sth.bank_payment.custom.payment_entry.set_requires_mandiri_kcm",
            "sth.bank_payment.custom.payment_entry.validate_bank_admin_charges_account",
			"sth.finance_sth.custom.cek_kriteria_upload_pe.generate_kriteria_upload_payment", 
			"sth.finance_sth.custom.cek_kriteria_upload_pe.generate_kriteria_upload_payment_pdo", 
			"sth.custom.payment_entry.update_check_book",
			"sth.custom.payment_entry.set_no_rekening",
			"sth.custom.payment_entry.validate_payment_voucher_kas_pdo",
			"sth.custom.payment_entry.validate_sisa_baris_kas",
			"sth.custom.payment_entry.validate_total_tidak_melebihi_outstanding_pdo",
			"sth.custom.payment_entry.set_total_sudah_realisasi",
			"sth.custom.payment_entry.set_total_plafon_pdo",
			"sth.custom.payment_entry.set_realisasi_tambahan",
			"sth.custom.payment_entry.set_note_from_purchase_invoice",
			"sth.custom.payment_entry.sync_note_nama_barang",
			"sth.custom.payment_entry.set_reference_no",
			"sth.custom.payment_entry.validate_ganti_rugi_lahan_term_order",
            "sth.custom.payment_entry.validate_nama_rekening"
		],
		"on_submit": [
			"sth.custom.payment_entry.update_check_book", 
			"sth.custom.payment_entry.update_status_deposito", 
			"sth.custom.payment_entry.update_status_loan_bank", 
			"sth.custom.payment_entry.update_status_dividen", 
			"sth.custom.payment_entry.update_payment_voucher_ppd", 
			"sth.custom.payment_entry.payment_entry_notification",
			"sth.custom.payment_entry.update_pesangon_from_payment",
			"sth.custom.payment_entry.pasang_nota_piutang",
			# "sth.bank_payment.custom.payment_entry.create_kcm_from_pe",
			"sth.custom.payment_entry_leasing.on_payment_entry_submit",
			"sth.custom.payment_entry.update_ganti_rugi_lahan_term",
			"sth.custom.payment_entry.update_uang_muka_employee_advance"
		],
		"on_cancel": ["sth.custom.payment_entry.update_check_book", 
				"sth.custom.payment_entry.update_status_deposito", 
				"sth.custom.payment_entry.update_status_loan_bank", 
				"sth.custom.payment_entry.update_status_dividen", 
				"sth.overrides.payment_entry.on_cancel_pdo",
				"sth.custom.payment_entry.update_pesangon_from_payment",
				"sth.custom.payment_entry.pasang_nota_piutang",
				"sth.custom.payment_entry_leasing.on_payment_entry_cancel",
				"sth.custom.payment_entry.update_ganti_rugi_lahan_term",
				"sth.custom.payment_entry.update_uang_muka_employee_advance"
				],
        "before_cancel": "sth.overrides.payment_entry.prevent_cancel_success_mandiri_kcm",
		"on_trash": "sth.custom.payment_entry.update_check_book",
	},
	"Journal Entry": {
		"before_submit": ["sth.custom.journal_entry.cegah_penyusutan_ganda"],
	},
	"Period Closing Voucher": {
		"validate": ["sth.custom.period_closing_voucher.check_invoice_asuransi_sewa"],
	},

	# "Permintaan Pengeluaran Barang": {
	# 	"validate": ["sth.procurement_sth.custom.item.check_persetujuan"],
	# },
	"Project": {
		"before_insert": "sth.legal.custom.project.Project",
		"validate": "sth.legal.custom.project.Project",
		"on_update": "sth.legal.custom.project.Project",
		"on_trash": "sth.legal.custom.project.Project",
	},
	"Purchase Order": {
		"before_validate": "sth.custom.supplier_quotation.samakan_akun_taxes_company",
		"before_save": [
			"sth.buying_sth.custom.purchase_order.set_accept_day",
			"sth.buying_sth.custom.purchase_order.set_default_waktu_penyerahan",
			"sth.buying_sth.custom.purchase_order.update_quotation"
		],
		# "after_insert":[
		# 	"sth.custom.material_request.update_pr_sr_data"
		# ],
		"validate": [
			"sth.buying_sth.custom.purchase_order.set_sub_total",
			"sth.custom.supplier_quotation.validate_biaya_tanpa_akun",
		]
	},
	"Purchase Receipt": {
		"validate": ["sth.custom.purchase_receipt.set_purchase_order_if_exist", "sth.custom.purchase_receipt.validate_overreceipt"],
		# "before_submit": ["sth.custom.purchase_receipt.validate_val_proc"],
		"on_submit": ["sth.custom.purchase_receipt.auto_create_assets_from_pr", "sth.custom.purchase_receipt.check_receipt_notification"]
	},
	"Purchase Invoice": {
		"before_validate": "sth.custom.supplier_quotation.samakan_akun_taxes_company",
		"validate": [
			"sth.custom.purchase_invoice.check_tanggal_kirim",
			"sth.custom.purchase_invoice.validate_qty_against_purchase_receipt",
			"sth.custom.sisa_tagihan.validate_qty_against_bapp",
			"sth.custom.purchase_invoice.validate_pengakuan_tbs_belum_ditarik",
			"sth.custom.purchase_invoice.validate_nomor_invoice_unik",
			"sth.buying_sth.custom.ongkos_angkut_transportir.validate_ongkos_angkut_transportir",
			"sth.custom.supplier_quotation.validate_biaya_tanpa_akun",
		],
		"on_submit": "sth.custom.purchase_invoice.set_training_event_purchase_invoice",
		"before_save": "sth.custom.purchase_invoice.update_keterangan",
	},
	"Quotation": {
		# "validate": ["sth.sales_sth.custom.sales_order.validate_price_list","sth.procurement_sth.custom.item.check_persetujuan"],
		"before_validate": ["sth.custom.quotation.set_custom_payment_schedule_due_date"],
		"validate": ["sth.sales_sth.custom.sales_order.validate_price_list"],
	},
	"Sales Order": {
		"validate": ["sth.sales_sth.custom.sales_order.check_dn_pending","sth.sales_sth.custom.sales_order.validate_price_list"],
		"onload": "sth.sales_sth.custom.sales_order.check_dn_pending",
	},
	"Sales Invoice": {
		# debit_to disetel di before_validate supaya validate_debit_to_acc bawaan
		# ERPNext ikut memeriksa akun yang kita pasang, bukan akun sebelumnya
		"before_validate": ["sth.sales_sth.custom.sales_invoice.set_debit_to"],
		"validate": ["sth.sales_sth.custom.sales_order.validate_price_list","sth.sales_sth.custom.sales_invoice.validate_expense_account","sth.sales_sth.custom.sales_invoice.validate_penjualan_asset"],
		# invoice dari Timbangan Dispatch Manual Timbangan menggantikan Delivery
		# Note: ia yang menambah delivered_qty DO dan membawa berkas timbangannya
		"after_insert": "sth.custom.delivery_note.create_kriteria_upload_document",
		"before_submit": "sth.sales_sth.custom.sales_invoice.update_delivered_do",
		"before_cancel": "sth.sales_sth.custom.sales_invoice.update_delivered_do",
		"on_submit": "sth.mill.gudang_transit.buat_pengeluaran_transit",
		"on_cancel": "sth.mill.gudang_transit.batalkan_pengeluaran_transit",
	},
	"Supplier": {
		"validate": ["sth.overrides.supplier.cek_upload","sth.overrides.supplier.validate_ktp_name","sth.overrides.supplier.validate_supplier_name","sth.overrides.supplier.validate_sppkp_name","sth.overrides.supplier.non_aktifkan_table","sth.overrides.supplier.validate_no_rekening","sth.controllers.persetujuan_ulang.kembali_ke_persetujuan_1","sth.controllers.persetujuan_ulang.tetap_aktif_selama_revisi"],
		"before_save": ["sth.overrides.supplier.update_supplier_email","sth.overrides.supplier.update_supplier_contact"],
	},
	"Stock Reconciliation": {
		"validate": ["sth.custom.stock_reconciliation.validate_retain_amount"],
	},
	"Supplier Quotation": {
		# "before_submit": "sth.custom.supplier_quotation.update_status_rfq",
		"before_validate": "sth.custom.supplier_quotation.samakan_akun_taxes_company",
		"validate": [
			"sth.custom.supplier_quotation.validate_duplicate_supplier",
			"sth.custom.supplier_quotation.validate_biaya_tanpa_akun",
		],
		"on_submit": ["sth.custom.supplier_quotation.create_po_draft","sth.custom.material_request.calculate_percent_quoted"]
	},
	
	# "Training Event": {
	# 	"on_submit": "sth.custom.training_event.create_journal_entry",
	# 	"on_cancel": "sth.custom.training_event.delete_journal_entry",
	# },
	"Travel Request": {
		"on_submit": ["sth.custom.travel_request.create_employee_advance", "sth.custom.travel_request.create_attendance"],
		"on_cancel": "sth.custom.travel_request.cancel_employee_advance"
	},
	
	"Request for Quotation": {
		"before_save": "sth.custom.request_for_quotation.update_unit_in_table",
		"on_submit": "sth.custom.material_request.calculate_percent_quoted",
		"validate": "sth.custom.supplier_quotation.validate_duplicate_supplier",
	},
	("Proposal", "BAPP"): {
		"before_validate": "sth.legal.custom.tax_validation.validate_custom_tax",
		"validate": "sth.legal.custom.tax_validation.validate_custom_tax"
	},
	("Delivery Note","Sales Invoice","Purchase Receipt","Purchase Invoice","Stock Entry"): {
		"validate": "sth.custom.stock_ledger.validate_posting_date"
	},
	# Stock Entry manual di gudang TBS jadi adjustment stok Data TBS sesudahnya.
	"Stock Entry": {
		"on_submit": "sth.mill.doctype.data_tbs.data_tbs.hitung_ulang_setelah_adjustment",
		"on_cancel": "sth.mill.doctype.data_tbs.data_tbs.hitung_ulang_setelah_adjustment",
		# Stock Entry produksi di periode yang HPP-nya sudah direvaluasi COGS.
		"before_submit": "sth.accounting_sth.doctype.cogs_mill_dan_kebun.cogs_mill_dan_kebun.jaga_stock_entry_produksi",
		"before_cancel": "sth.accounting_sth.doctype.cogs_mill_dan_kebun.cogs_mill_dan_kebun.jaga_stock_entry_produksi",
	},
	"Delivery Order": {
		"validate": "sth.sales_sth.custom.delivery_order.set_default_tax_fields",
	},
	"GL Entry": {
		"autoname": "sth.custom.gl_entry.autoname_gl_entry",
		"validate": "sth.custom.gl_entry.set_unit_from_parent"
	},
	"Warehouse": {
		"autoname": "sth.custom.warehouse.autoname_warehouse",
		"before_validate": "sth.custom.warehouse.kosongkan_divisi_jadi_null",
	},
	"Kriteria Upload Document": {
		"on_update": "sth.custom.kriteria_upload_document.update_status_surat_menyurat",
	},
}


# Scheduled Tasks
# ---------------

scheduler_events = {
# 	"all": [
# 		"sth.tasks.all"
# 	],
	"daily": [
		"sth.finance_sth.doctype.deposito.deposito.deposito_roll_over",
		"sth.overrides.event.custom_send_email_digest",
		"sth.accounting_sth.doctype.transaksi_berulang.transaksi_berulang.process_scheduled_je",
		# "sth.accounting_sth.doctype.transaksi_berulang.transaksi_berulang.process_scheduled_pe_leasing"
	],
	"daily_long": [
		"sth.hr_customize.doctype.employee_update_log.employee_update_log.repost_entries",
	],
	"hourly": [
		"sth.bank_payment.doctype.mandiri_kopra_cash_management.mandiri_kopra_cash_management.get_payment_status"
	],
# 	"weekly": [
# 		"sth.tasks.weekly"
# 	],
	"monthly": [
		"sth.tasks.employee.update_employee_employment_tenure"
	],
	"cron": {
		# "*/2 * * * *": [
		# 	"sth.bank_payment.doctype.mandiri_kopra_cash_management.mandiri_kopra_cash_management.get_payment_status"
		# ],
		"0 0 * * *": [
			"sth.hr_customize.custom.leave_policy.create_daily_leave_allocations"
		]
	}
}

# Testing
# -------

# before_tests = "sth.install.before_tests"

# Overriding Methods
# ------------------------------
#
override_whitelisted_methods = {
	"erpnext.assets.doctype.asset.asset.make_sales_invoice": "sth.overrides.asset.make_sales_invoice",
	"erpnext.assets.doctype.asset.depreciation.scrap_asset": "sth.overrides.asset.scrap_asset",
	"erpnext.assets.doctype.asset.depreciation.restore_asset": "sth.overrides.asset.restore_asset",
	# "frappe.desk.desktop.get_workspace_sidebar_items": "sth.overrides.workspace.get_workspace_sidebar_items",
	"lending.loan_management.doctype.loan.loan.make_loan_disbursement": "sth.hr_customize.custom.loan.make_loan_disbursement",
	"hrms.overrides.employee_payment_entry.get_payment_reference_details": "sth.overrides.payment_entry.get_payment_reference_details",
	"erpnext.accounts.doctype.payment_entry.payment_entry.get_payment_entry": "sth.legal.custom.payment_entry.get_payment_entry",
	"erpnext.accounts.doctype.payment_entry.payment_entry.get_party_details": "sth.overrides.payment_entry.get_party_details",
	"erpnext.accounts.doctype.sales_invoice.sales_invoice.get_bank_cash_account": "sth.overrides.sales_invoice.get_bank_cash_account",
	"erpnext.buying.doctype.supplier_quotation.supplier_quotation.make_purchase_order": "sth.overrides.supplier_quotation.make_purchase_order",
	"erpnext.stock.doctype.purchase_receipt.purchase_receipt.make_purchase_invoice": "sth.buying_sth.custom.purchase_receipt.make_purchase_invoice",
	"erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_receipt": "sth.buying_sth.custom.purchase_order.make_purchase_receipt",
	"erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq": "sth.overrides.request_for_quotation.make_supplier_quotation_from_rfq",
	"erpnext.stock.doctype.material_request.material_request.make_supplier_quotation": "sth.overrides.material_request.make_supplier_quotation",
	"erpnext.stock.doctype.material_request.material_request.make_request_for_quotation": "sth.overrides.material_request.make_request_for_quotation",
	"erpnext.assets.doctype.asset.asset.get_values_from_purchase_doc": "sth.overrides.asset.get_values_from_purchase_doc",
	"frappe.model.mapper.map_docs": "sth.model.mapper.map_docs",
	"frappe.model.mapper.make_mapped_doc": "sth.model.mapper.make_mapped_doc",
	"hrms.overrides.employee_payment_entry.get_payment_entry_for_employee": "sth.overrides.employee_advance.get_payment_entry_for_employee",
	"erpnext.selling.doctype.quotation.quotation.make_sales_order": "sth.overrides.quotation.make_sales_order",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
override_doctype_dashboards = {
	"Asset": "sth.accounting_sth.custom.asset_dashboard.get_data",
	"Project": "sth.legal.custom.project_dashboard.get_dashboard_data",
	"Sales Order": "sth.sales_sth.custom.sales_order_dashboard.get_data",
	"Sales Invoice": "sth.sales_sth.custom.sales_invoice_dashboard.get_data",
	"Delivery Note": "sth.sales_sth.custom.delivery_note_dashboard.get_data"
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]
ignore_links_on_delete = ["TBS Ledger Entry","Workflow Action"]

# Request Events
# ----------------
# before_request = ["sth.utils.before_request"]
# after_request = ["sth.utils.after_request"]
after_request = ["sth.plantation.doctype.log_api_masuk.log_api_masuk.catat_request_api"]

# Job Events
# ----------
# before_job = ["sth.utils.before_job"]
# after_job = ["sth.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"sth.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }
default_log_clearing_doctypes = {
	"Log API Masuk": 30
}

