// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt

frappe.ui.form.off("Payment Entry", "validate_reference_document");
frappe.ui.form.off("Payment Entry", "get_outstanding_documents");
frappe.ui.form.off("Payment Entry", "party");
frappe.ui.form.off("Payment Entry", "mode_of_payment");

frappe.ui.form.on("Payment Entry", {
	setup(frm) {
		frm.set_query('path', function () {
			return {
				filters: {
					disabled: 0
				}
			};
		});
	},

	beneficary_account: function (frm) {
		const account = frm.doc.beneficary_account;

		frm.set_value("no_rekening_tujuan_2", account || "");

		if (!account) return;

		frappe.db.get_value("Bank Account", account, "unit")
			.then(r => {
				const unit = r.message && r.message.unit;

				if (unit) {
					frm.set_value("unit_tujuan_2", unit);
				}
			});
	},

	unit_tujuan: function (frm) {
		frm.set_value("unit_tujuan_2", frm.doc.unit_tujuan || "");
	},

	nama_pemilik_rekening: function (frm) {
		frm.set_value("nama_pemilik_rekening_2", frm.doc.nama_pemilik_rekening || "");
	},

	before_workflow_action: async function (frm) {
		if (
			frm.doc.workflow_state === "Butuh Persetujuan 2" &&
			frm.selected_workflow_action === "Approve"
		) {
			await check_mandiri_kcm_warning(frm);
		}
	},

	tipe_transfer: function (frm) {
		if (frm.doc.tipe_transfer == 'PDO') {
			show_pdo_selector(frm);
		} else if (frm.doc.tipe_transfer == 'Realisasi PDO') {
			show_realisasi_pdo_selector(frm);
		} else if (frm.doc.tipe_transfer == 'Penerimaan Dana PDO') {
			// PV yang dibuat dari tombol di PDO sudah membawa PDO-nya; jangan tanya lagi.
			if (!frm.doc.permintaan_dana_operasional) {
				show_penerimaan_pdo_selector(frm);
			}
		} else {
			frm.set_value('permintaan_dana_operasional', '');
		}
	},

	no_kendaraan: function (frm) {
		filter_paid_to_by_kendaraan(frm);
	},

	party: function (frm) {
		// Clear contact fields
		if (frm.doc.contact_email || frm.doc.contact_person) {
			frm.set_value("contact_email", "");
			frm.set_value("contact_person", "");
		}

		// Reset no_kontrak_penjualan jika party berubah
		if (frm.doc.party_type === "Customer") {
			frm.set_value("no_kontrak_penjualan", "");
		}

		set_no_rekening(frm);

		// Re-apply filter dengan customer baru
		frm.set_query("no_kontrak_penjualan", function () {
			return {
				filters: {
					customer: frm.doc.party || "",
					docstatus: 1,
					per_billed: ["<", 100],
					company: frm.doc.company
				},
			};
		});

		if (frm.doc.payment_type && frm.doc.party_type && frm.doc.party && frm.doc.company) {
			if (!frm.doc.posting_date) {
				frappe.msgprint(__("Please select Posting Date before selecting Party"));
				frm.set_value("party", "");
				return;
			}
			frm.set_party_account_based_on_party = true;

			let company_currency = frappe.get_doc(":Company", frm.doc.company).default_currency;

			return frappe.call({
				method: "erpnext.accounts.doctype.payment_entry.payment_entry.get_party_details",
				args: {
					company: frm.doc.company,
					party_type: frm.doc.party_type,
					party: frm.doc.party,
					date: frm.doc.posting_date,
					cost_center: frm.doc.cost_center,
				},
				callback: function (r, rt) {
					if (r.message) {
						frappe.run_serially([
							() => {
								if (frm.doc.payment_type == "Receive") {
									frm.set_value("paid_from", r.message.party_account);
									frm.set_value("paid_from_account_currency", r.message.party_account_currency);
									frm.set_value("paid_from_account_balance", r.message.account_balance);
								} else if (frm.doc.payment_type == "Pay" && !is_pembayaran_grl(frm)) {
									// PE dari Ganti Rugi Lahan tetap di akun GRL, bukan akun hutang Employee
									frm.set_value("paid_to", r.message.party_account);
									frm.set_value("paid_to_account_currency", r.message.party_account_currency);
									frm.set_value("paid_to_account_balance", r.message.account_balance);
								}
							},
							() => frm.set_value("party_balance", r.message.party_balance),
							() => frm.set_value("party_name", r.message.party_name),
							() => frm.events.hide_unhide_fields(frm),
							() => frm.events.set_dynamic_labels(frm),
							() => {
								frm.set_party_account_based_on_party = false;
								if (r.message.party_bank_account) {
									frm.set_value("party_bank_account", r.message.party_bank_account);
								}
								if (r.message.bank_account) {
									frm.set_value("bank_account", r.message.bank_account);
								}
							},
							() => frm.events.set_current_exchange_rate(frm, "source_exchange_rate", frm.doc.paid_from_account_currency, company_currency),
							() => frm.events.set_current_exchange_rate(frm, "target_exchange_rate", frm.doc.paid_to_account_currency, company_currency),
							// akun default Employee di atas tidak boleh menggantikan akun dokumennya
							() => set_paid_to_dari_dokumen_karyawan(frm),
						]);
					}
				},
			});
		}
	},

	permintaan_dana_operasional(frm) {
		if (frm.doc.tipe_transfer === 'Realisasi PDO' && frm.doc.permintaan_dana_operasional) {
			show_realisasi_sisa(frm);
		}
	},

	refresh: function (frm) {
		// Set reference_date pada dokumen baru
		if (
			frm.doc.__islocal &&
			!frm.doc.reference_date &&
			frm.doc.posting_date
		) {
			frm.set_value("reference_date", frm.doc.posting_date);
		}

		frm.set_query("no_kontrak_penjualan", function () {
			return {
				filters: {
					customer: frm.doc.party || "",
					docstatus: 1,
					per_billed: ["<", 100],
					company: frm.doc.company
				},
			};
		});

		if (frm.doc.docstatus == 0) {
			frm.add_custom_button(__("Pilih Nota Piutang"), function () {
				pick_nota_piutang(frm);
			}, __("Buat"));

			if (frm.doc.payment_type == "Pay") {
				frm.add_custom_button(__("Pilih Ganti Rugi Lahan"), function () {
					pick_ganti_rugi_lahan(frm);
				}, __("Buat"));
			}
		}

		frm.set_query("reference_doctype", "references", function () {
			return {
				query: "sth.hr_customize.custom.payment_entry.get_payment_reference",
				filters: {
					party_type: frm.doc.party_type
				},
			};
		});

		frm.set_query('custom_cheque_number', () => {
			return {
				filters: {
					reference_doc: ["=", null],
					reference_name: ["=", null],
				}
			};
		});

		frm.set_query('unit', (doc) => {
			return {
				filters: {
					company: ["=", doc.company],
				}
			};
		});

		frm.set_query('bank_account', (doc) => {
			return {
				filters: {
					unit: ["=", doc.unit],
					company: ["=", doc.company],
				}
			};
		});

		frm.set_query("payment_term", "references", function (frm, cdt, cdn) {
			const child = locals[cdt][cdn];
			let query = "sth.controllers.queries.get_payment_terms_for_references";
			if (
				["Purchase Invoice", "Sales Invoice"].includes(child.reference_doctype) &&
				child.reference_name
			) {
				query = "erpnext.controllers.queries.get_payment_terms_for_references";
			}
			return {
				query: query,
				filters: {
					reference: child.reference_name,
					reference_doctype: child.reference_doctype,
				},
			};
		});

		frm.set_query('reference_name', "references", function (doc, cdt, cdn) {
			let row = locals[cdt][cdn];

			if (row.reference_doctype) {
				return { filters: filter_reference_name(doc, row.reference_doctype) };
			}
		});

		muat_meta_reference(frm);

		frm.ignore_doctypes_on_cancel_all = ["Deposito Interest", "Deposito", "Disbursement Loan", "Installment Loan", "Payment Voucher Kas"];

		if (frm.doc.no_kendaraan) {
			filter_paid_to_by_kendaraan(frm);
		}

		filter_paid_to_dana_cadangan(frm);

		check_mandiri_kcm(frm);
		toggle_paid_from_readonly(frm);

		// Lihat pertahankan_unit_mode_of_payment.
		if (frm.doc.__pasang_akun_unit_mop) {
			delete frm.doc.__pasang_akun_unit_mop;
			filter_bank_accounts(frm);
		}
		// make_pdo_preview(frm)
	},

	payment_type(frm) {
		frm.set_value("bank_account", "");
		filter_bank_accounts(frm);
		toggle_paid_from_readonly(frm);
	},

	party_type: function (frm) {
		frm.set_value("internal_employee", 0);
		set_no_rekening(frm);
		// ERPNext mengosongkan paid_from waktu party_type diganti, padahal untuk Pay
		// field itu read-only dan cuma terisi dari unit + mode of payment
		filter_bank_accounts(frm);
	},

	unit: function (frm) {
		pasang_company_account(frm);
		set_no_rekening(frm);
		if (!frm.doc.unit) return;
		filter_bank_accounts(frm);
	},

	payment_type: function (frm) {
		pasang_company_account(frm);
		check_mandiri_kcm(frm);
	},

	mode_of_payment(frm) {
		filter_bank_accounts(frm);
		check_mandiri_kcm(frm);
	},

	internal_employee(frm) {
		if (!frm.doc.internal_employee) return;

		frappe.call({
			method: "sth.hr_customize.custom.payment_entry.get_internal_employee",
			callback(data) {
				frm.set_value("party", data.message);
			}
		});

		frm.set_df_property('paid_from', 'read_only', 0);
	},

	paid_from: function (frm) {
		check_mandiri_kcm(frm);
		set_ft_service(frm);
	},

	paid_to: function (frm) {
		set_ft_service(frm);
		set_no_rekening(frm);
	},

	// bank tujuan tagihan Potongan / BPJS menentukan InHouse atau Online
	bank_tujuan: function (frm) {
		set_ft_service(frm);
	},

	ft_service: function (frm) {
		if (frm.doc.ft_service === "UBP") {
			frm.set_value("path", "MCM_BillPaymentSingle");
		} else {
			frm.set_value("path", "MCM_SingleMix");
		}
	},

	company: function (frm) {
		frm.set_query("no_kontrak_penjualan", function () {
			return {
				filters: {
					customer: frm.doc.party || "",
					docstatus: 1,
					per_billed: ["<", 100],
					company: frm.doc.company
				},
			};
		});
	},

	no_payroll_entry(frm) {
		if (!frm.doc.no_payroll_entry) return;

		frappe.call({
			method: "sth.overrides.payroll_entry.get_payroll_entry_for_payment",
			args: { payroll_entry: frm.doc.no_payroll_entry },
			freeze: true,
			freeze_message: __("Mengambil data Payroll Entry..."),
			callback(r) {
				if (!r.message) return;

				const d = r.message;

				frm.set_value("payment_type", "Internal Transfer");
				frm.set_value("company", d.company);
				frm.set_value("paid_to", d.paid_to);
				frm.set_value("paid_to_account_currency", d.paid_to_account_currency);
				frm.set_value("remarks", d.remarks);

				if (d.cost_center) {
					frm.set_value("cost_center", d.cost_center);
				}

				frm.set_value("tipe_transfer", "Payroll Entry");

				// TJHO untuk payroll TML; handler unit mengisi paid_from-nya
				if (d.unit) {
					frm.set_value("unit", d.unit);
				}

				// rekening tujuan ikut unit Payroll Entry-nya
				set_no_rekening(frm);
				frm.clear_table("rincian_payroll");
				frm.refresh_field("rincian_payroll");
				sth.pembayaran_payroll.pilih_tagihan(frm);
			}
		});
	},

	no_kontrak_penjualan: function (frm) {
		if (!frm.doc.no_kontrak_penjualan) return;
		frm.set_value("paid_from", "");
		frappe.db.get_doc("Sales Order", frm.doc.no_kontrak_penjualan).then(so => {
			frm.set_value("party_type", "Customer");
			frm.set_value("party", so.customer);

			frappe.db.get_list("Account", {
				filters: {
					company: frm.doc.company,
					account_name: ["like", "%Uang Muka Penjualan%"],
					is_group: 0,
				},
				fields: ["name"],
				limit: 1,
			}).then(accounts => {
				frm.set_value("paid_from", accounts[0].name);
			});

			const first_term = so.payment_schedule && so.payment_schedule[0];
			if (!first_term) {
				frappe.msgprint("Tidak ada payment schedule di Sales Order ini.");
				return;
			}

			let nilai_dp = first_term.payment_amount;

			frm.set_value("paid_amount", nilai_dp);
			frm.set_value("received_amount", nilai_dp);

			category_tax = "%Excluding PPN%";
			if (so.taxes) {
				if (so.taxes[0].included_in_print_rate == 1) {
					category_tax = "%Including PPN%";
				}
			}

			frappe.db.get_list("Sales Taxes and Charges Template", {
				filters: {
					company: frm.doc.company,
					title: ["like", category_tax],
					disabled: 0,
				},
				limit: 1,
			}).then(templates => {
				if (!templates || !templates.length) {
					frappe.msgprint("Template PPN tidak ditemukan.");
					return;
				}

				frappe.db.get_doc("Sales Taxes and Charges Template", templates[0].name).then(template_doc => {
					let taxes = template_doc.taxes;
					if (!taxes || !taxes.length) {
						frappe.msgprint("Tidak ada baris pajak di template PPN.");
						return;
					}

					frm.clear_table("deductions");
					let ppn_total = 0;
					const is_inclusive = so.taxes && so.taxes[0] && so.taxes[0].included_in_print_rate == 1;

					taxes.forEach(tax => {
						let amount;
						if (is_inclusive) {
							const dpp = nilai_dp / (1 + tax.rate / 100);
							amount = nilai_dp - dpp;
						} else {
							amount = nilai_dp * tax.rate / 100;
						}
						ppn_total += amount;

						frappe.db.get_value("Company", frm.doc.company, "cost_center").then(r => {
							const cost_center = r.message && r.message.cost_center;
							frm.add_child("deductions", {
								account: tax.account_head,
								cost_center: cost_center,
								amount: amount * -1,
							});
							frm.refresh_field("deductions");

							if (is_inclusive) {
								frm.set_value("paid_amount", nilai_dp);
								frm.set_value("received_amount", nilai_dp);
							} else {
								const total = nilai_dp + ppn_total;
								frm.set_value("paid_amount", total);
								frm.set_value("received_amount", total);
							}
						});
					});
				});
			});
		});
	},

	validate_reference_document: function (frm, row) {
		var _validate = function (i, row) {
			if (!row.reference_doctype) {
				return;
			}

			if (
				frm.doc.party_type == "Customer" &&
				!["Sales Order", "Sales Invoice", "Journal Entry", "Dunning", "Deposito Interest", "Disbursement Loan", "Payment Voucher Kas"].includes(row.reference_doctype)
			) {
				frappe.model.set_value(row.doctype, row.name, "reference_doctype", null);
				frappe.msgprint(
					__(
						"Row #{0}: Reference Document Type must be one of Sales Order, Sales Invoice, Journal Entry or Dunning, Deposito Interest, Disbursement Loan",
						[row.idx]
					)
				);
				return false;
			}

			if (
				frm.doc.party_type == "Supplier" &&
				!["Purchase Order", "Purchase Invoice", "Journal Entry"].includes(row.reference_doctype)
			) {
				frappe.model.set_value(row.doctype, row.name, "against_voucher_type", null);
				frappe.msgprint(
					__(
						"Row #{0}: Reference Document Type must be one of Purchase Order, Purchase Invoice or Journal Entry",
						[row.idx]
					)
				);
				return false;
			}
		};

		if (row) {
			_validate(0, row);
		} else {
			$.each(frm.doc.vouchers || [], _validate);
		}
	},

	get_outstanding_documents: function (frm, filters, get_outstanding_invoices, get_orders_to_be_billed) {
		frm.clear_table("references");

		if (!frm.doc.party) {
			return;
		}

		frm.events.check_mandatory_to_fetch(frm);
		var company_currency = frappe.get_doc(":Company", frm.doc.company).default_currency;

		var args = {
			posting_date: frm.doc.posting_date,
			company: frm.doc.company,
			party_type: frm.doc.party_type,
			payment_type: frm.doc.payment_type,
			party: frm.doc.party,
			party_account: frm.doc.payment_type == "Receive" ? frm.doc.paid_from : frm.doc.paid_to,
			cost_center: frm.doc.cost_center,
			unit: frm.doc.unit
		};

		for (let key in filters) {
			args[key] = filters[key];
		}

		if (get_outstanding_invoices) {
			args["get_outstanding_invoices"] = true;
		} else if (get_orders_to_be_billed) {
			args["get_orders_to_be_billed"] = true;
		}

		if (frm.doc.book_advance_payments_in_separate_party_account) {
			args["book_advance_payments_in_separate_party_account"] = true;
		}

		frappe.flags.allocate_payment_amount = filters["allocate_payment_amount"];

		return frappe.call({
			method: "sth.custom.payment_entry.get_outstanding_reference_documents",
			args: {
				args: args,
			},
			callback: function (r, rt) {
				if (r.message) {
					var total_positive_outstanding = 0;
					var total_negative_outstanding = 0;
					$.each(r.message, function (i, d) {
						var c = frm.add_child("references");
						c.reference_doctype = d.voucher_type;
						c.reference_name = d.voucher_no;
						c.due_date = d.due_date;
						c.total_amount = d.invoice_amount;
						c.outstanding_amount = d.outstanding_amount;
						c.bill_no = d.bill_no;
						c.payment_term = d.payment_term;
						c.payment_term_outstanding = d.payment_term_outstanding;
						c.allocated_amount = d.allocated_amount;
						c.account = d.account;

						if (!in_list(frm.events.get_order_doctypes(frm), d.voucher_type)) {
							if (flt(d.outstanding_amount) > 0)
								total_positive_outstanding += flt(d.outstanding_amount);
							else total_negative_outstanding += Math.abs(flt(d.outstanding_amount));
						}

						var party_account_currency =
							frm.doc.payment_type == "Receive"
								? frm.doc.paid_from_account_currency
								: frm.doc.paid_to_account_currency;

						if (party_account_currency != company_currency) {
							c.exchange_rate = d.exchange_rate;
						} else {
							c.exchange_rate = 1;
						}
						if (in_list(frm.events.get_invoice_doctypes(frm), d.reference_doctype)) {
							c.due_date = d.due_date;
						}
					});

					if (
						(frm.doc.payment_type == "Receive" && frm.doc.party_type == "Customer") ||
						(frm.doc.payment_type == "Pay" && frm.doc.party_type == "Supplier") ||
						(frm.doc.payment_type == "Pay" && frm.doc.party_type == "Employee")
					) {
						if (total_positive_outstanding > total_negative_outstanding)
							if (!frm.doc.paid_amount)
								frm.set_value(
									"paid_amount",
									total_positive_outstanding - total_negative_outstanding
								);
					} else if (
						total_negative_outstanding &&
						total_positive_outstanding < total_negative_outstanding
					) {
						if (!frm.doc.received_amount)
							frm.set_value(
								"received_amount",
								total_negative_outstanding - total_positive_outstanding
							);
					}
				}

				frm.events.allocate_party_amount_against_ref_docs(
					frm,
					frm.doc.payment_type == "Receive" ? frm.doc.paid_amount : frm.doc.received_amount,
					false
				);
			},
		});
	},
});

// Pembayaran Payroll Entry per tipe, lihat public/js/pembayaran_payroll.js.
frappe.ui.form.on("Payment Entry", {
	refresh(frm) {
		if (frm.doc.tipe_transfer !== "Payroll Entry" || !frm.doc.no_payroll_entry) return;

		// Baris hanya lahir dari pemilih tagihan, supaya tipe dan akunnya pasti
		// cocok dengan tagihan Payroll Entry.
		frm.set_df_property("rincian_payroll", "cannot_add_rows", true);

		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(__("Pilih Tagihan Payroll"), () => {
				sth.pembayaran_payroll.pilih_tagihan(frm);
			}, __("Payroll"));
		}

		if ((frm.doc.rincian_payroll || []).length) {
			frm.add_custom_button(__("Lihat Dokumen Terkait"), () => {
				sth.pembayaran_payroll.lihat_dokumen(frm.doc.no_payroll_entry, frm.doc.rincian_payroll);
			}, __("Payroll"));
		}

		// Unit-nya (TJHO untuk payroll TML) datang sebagai isian awal, jadi
		// handler unit tidak jalan sendiri; jalankan sekali seperti diisi manual,
		// supaya Bank Account dan paid_from-nya ikut unit itu.
		if (frm.is_new() && frm.doc.unit && !frm.__unit_payroll_dipasang) {
			frm.__unit_payroll_dipasang = true;
			frm.trigger("unit");
		}

		// Dokumen baru dari tombol Buat Payment Voucher di Payroll Entry datang
		// tanpa rincian; langsung minta tagihannya dipilih.
		if (frm.is_new() && !(frm.doc.rincian_payroll || []).length && !frm.__tagihan_payroll_ditawarkan) {
			frm.__tagihan_payroll_ditawarkan = true;
			sth.pembayaran_payroll.pilih_tagihan(frm);
		}
	},
});

// Pembayaran BPJS dari Daftar BPJS: rincian memakai tabel yang sama dengan
// pembayaran Payroll Entry, isinya dari sth.hr_customize.pembayaran_bpjs.
frappe.ui.form.on("Payment Entry", {
	setup(frm) {
		frm.set_query("no_daftar_bpjs", () => ({
			filters: Object.assign({ docstatus: 1 }, frm.doc.company ? { pt: frm.doc.company } : {}),
		}));
	},

	no_daftar_bpjs(frm) {
		if (frm.doc.tipe_transfer !== "Daftar BPJS") return;
		if (!frm.doc.no_daftar_bpjs) {
			frm.clear_table("rincian_payroll");
			frm.refresh_field("rincian_payroll");
			sth.pembayaran_payroll.hitung_total(frm);
			return;
		}
		sth.pembayaran_payroll.isi_daftar_bpjs(frm);
	},

	refresh(frm) {
		if (frm.doc.tipe_transfer !== "Daftar BPJS") return;

		// Baris hanya lahir dari Daftar BPJS, supaya akunnya pasti cocok.
		frm.set_df_property("rincian_payroll", "cannot_add_rows", true);

		if (frm.doc.docstatus === 0 && frm.doc.no_daftar_bpjs) {
			frm.add_custom_button(__("Ambil Ulang Tagihan BPJS"), () => {
				sth.pembayaran_payroll.isi_daftar_bpjs(frm);
			}, __("BPJS"));
		}

		// Dokumen baru dari tombol di Daftar BPJS datang tanpa rincian.
		if (frm.is_new() && frm.doc.no_daftar_bpjs && !(frm.doc.rincian_payroll || []).length
			&& !frm.__tagihan_bpjs_ditawarkan) {
			frm.__tagihan_bpjs_ditawarkan = true;
			sth.pembayaran_payroll.isi_daftar_bpjs(frm);
		}
	},
});

// Pembayaran THR dan Bonus, polanya sama dengan Daftar BPJS di atas; isinya dari
// sth.hr_customize.pembayaran_tunjangan.
function ganti_dokumen_tunjangan(frm, doctype, field) {
	if (frm.doc.tipe_transfer !== doctype) return;
	if (!frm.doc[field]) {
		frm.clear_table("rincian_payroll");
		frm.refresh_field("rincian_payroll");
		sth.pembayaran_payroll.hitung_total(frm);
		return;
	}
	sth.pembayaran_payroll.isi_tunjangan(frm);
}

frappe.ui.form.on("Payment Entry", {
	setup(frm) {
		["no_transaksi_thr", "no_transaksi_bonus"].forEach((field) => {
			frm.set_query(field, () => ({
				filters: Object.assign({ docstatus: 1 }, frm.doc.company ? { company: frm.doc.company } : {}),
			}));
		});
	},

	no_transaksi_thr(frm) {
		ganti_dokumen_tunjangan(frm, "Transaksi THR", "no_transaksi_thr");
	},

	no_transaksi_bonus(frm) {
		ganti_dokumen_tunjangan(frm, "Transaksi Bonus", "no_transaksi_bonus");
	},

	refresh(frm) {
		const field = sth.pembayaran_payroll.FIELD_TUNJANGAN[frm.doc.tipe_transfer];
		if (!field) return;

		// Baris hanya lahir dari dokumennya, supaya akunnya pasti cocok.
		frm.set_df_property("rincian_payroll", "cannot_add_rows", true);

		if (frm.doc.docstatus === 0 && frm.doc[field]) {
			frm.add_custom_button(__("Ambil Ulang Tagihan"), () => {
				sth.pembayaran_payroll.isi_tunjangan(frm);
			}, __(frm.doc.tipe_transfer));
		}

		// Dokumen baru dari tombol di Transaksi THR / Bonus datang tanpa rincian.
		if (frm.is_new() && frm.doc[field] && !(frm.doc.rincian_payroll || []).length
			&& !frm.__tagihan_tunjangan_ditawarkan) {
			frm.__tagihan_tunjangan_ditawarkan = true;
			sth.pembayaran_payroll.isi_tunjangan(frm);
		}
	},
});

frappe.ui.form.on("Payment Entry Payroll", {
	amount(frm) {
		sth.pembayaran_payroll.hitung_total(frm);
	},
	rincian_payroll_remove(frm) {
		sth.pembayaran_payroll.hitung_total(frm);
	},
});

// Filter No Dokumen reference sesuai party, untuk semua reference doctype dan party
// type. Disamakan dengan validate_reference_documents di server: dokumen reference
// harus punya field bernama party type (supplier, customer, employee, ...) yang
// isinya party itu. Pengecualian:
// - Journal Entry: party ada di baris akun (validate_journal_entry).
// - Ganti Rugi Lahan untuk Daftar Masyarakat: pemilik lahan ada di items
//   (pemilik_lahan_grl); baris perangkat desa tidak dihitung, karena pemilik_lahan
//   di sana orang perangkat desanya.
// - Doctype tanpa field party (Dividen, Deposito Interest) memakai party bawaan
//   Payment Settings, jadi tidak difilter party.
// Field party dibaca dari meta doctype reference; meta dimuat lewat
// muat_meta_reference saat reference_doctype dipilih dan saat form dibuka.
function filter_reference_name(doc, reference_doctype) {
	const filters = [[reference_doctype, "docstatus", "=", 1]];

	// Dividen tidak punya field company. Selama meta belum termuat, company tetap difilter.
	if (!locals.DocType[reference_doctype] || frappe.meta.has_field(reference_doctype, "company")) {
		filters.push([reference_doctype, "company", "=", doc.company]);
	}

	// Invoice yang sudah lunas tidak perlu dipilih lagi. Pakai != 0, bukan > 0,
	// supaya invoice retur (outstanding minus) tetap muncul.
	if (["Purchase Invoice", "Sales Invoice"].includes(reference_doctype)) {
		filters.push([reference_doctype, "outstanding_amount", "!=", 0]);
	}

	if (!doc.party_type || !doc.party) {
		return filters;
	}

	if (reference_doctype === "Journal Entry") {
		filters.push(
			["Journal Entry Account", "party_type", "=", doc.party_type],
			["Journal Entry Account", "party", "=", doc.party]
		);
	} else if (reference_doctype === "Ganti Rugi Lahan" && doc.party_type === "Daftar Masyarakat") {
		filters.push(
			["Ganti Rugi Lahan Item", "pemilik_lahan", "=", doc.party],
			["Ganti Rugi Lahan Item", "perangkat_desa", "!=", "Ya"]
		);
	} else {
		const party_field = frappe.scrub(doc.party_type);
		if (frappe.meta.has_field(reference_doctype, party_field)) {
			filters.push([reference_doctype, party_field, "=", doc.party]);
		}
	}

	return filters;
}

function muat_meta_reference(frm) {
	const doctypes = [...new Set((frm.doc.references || []).map((d) => d.reference_doctype).filter(Boolean))];
	doctypes.forEach((dt) => {
		if (!locals.DocType[dt]) {
			frappe.model.with_doctype(dt);
		}
	});
}

frappe.ui.form.on("Payment Entry Reference", {
	reference_doctype(frm) {
		muat_meta_reference(frm);
	},

	payment_term(frm, cdt, cdn) {
		let row = locals[cdt][cdn];

		if (row.reference_doctype === "Ganti Rugi Lahan" && row.reference_name && row.payment_term) {
			frappe.call({
				method: "sth.legal.doctype.ganti_rugi_lahan.ganti_rugi_lahan.get_next_payment_schedule",
				args: {
					reference_doctype: row.reference_doctype,
					reference_name: row.reference_name,
				},
				callback: function (r) {
					if (r.message && r.message.payment_term && r.message.payment_term !== row.payment_term) {
						frappe.msgprint({
							title: __("Termin Tidak Berurutan"),
							message: __(
								"Termin harus dibayar berurutan. Termin berikutnya yang harus dibayar untuk <b>{0}</b> adalah <b>{1}</b>.",
								[row.reference_name, r.message.payment_term]
							),
							indicator: "red"
						});

						frappe.model.set_value(cdt, cdn, "payment_term", r.message.payment_term);
						frappe.model.set_value(cdt, cdn, "allocated_amount", r.message.allocated_amount);
						frappe.model.set_value(cdt, cdn, "payment_term_outstanding", r.message.payment_term_outstanding);
						return;
					}

					fetch_payment_term_outstanding(frm, cdt, cdn);
				},
			});
			return;
		}

		fetch_payment_term_outstanding(frm, cdt, cdn);
	},

	reference_name(frm, cdt, cdn) {
		let row = locals[cdt][cdn];

		if (row.reference_doctype === "Sales Invoice" && row.reference_name) {
			isi_baris_sales_invoice(frm, row.reference_name);
			return;
		}

		if (["Purchase Invoice", "Purchase Order"].includes(row.reference_doctype) && row.reference_name) {
			allocate_outstanding_amount(frm, cdt, cdn);

			// keterangan hanya diambil dari invoice; PO belum tentu jadi tagihan
			if (row.reference_doctype === "Purchase Invoice") {
				set_note_from_purchase_invoice(frm);
			}

			return;
		}

		if (!row.reference_name) return;

		if (row.reference_doctype !== "Ganti Rugi Lahan") {
			set_paid_to_dari_dokumen_karyawan(frm);
			alokasikan_baris_reference(frm, cdn);
			return;
		}

		frappe.call({
			method: "sth.legal.doctype.ganti_rugi_lahan.ganti_rugi_lahan.get_next_payment_schedule",
			args: {
				reference_doctype: row.reference_doctype,
				reference_name: row.reference_name,
			},
			callback: function (r) {
				if (!r.message) return;

				// sesudah handler reference_name bawaan ERPNext, yang mengisi allocated_amount 0
				// selama akun bank belum dipilih (lihat tulis_alokasi_baris)
				frappe.after_ajax(() => {
					row.payment_term = r.message.payment_term;
					row.payment_term_outstanding = r.message.payment_term_outstanding;
					tulis_alokasi_baris(frm, row, r.message.allocated_amount);

					if (r.message.no_rekening) {
						frm.set_value("no_rekening_tujuan", r.message.no_rekening);
					}
				});
			},
		});
	},

	references_remove(frm) {
		// hanya PE berbasis Purchase Invoice / Purchase Order yang ditulis ulang otomatis,
		// supaya PE dari PDO / Ganti Rugi Lahan tidak ikut berubah saat barisnya dihapus
		const has_pembelian = (frm.doc.references || []).some((d) =>
			["Purchase Invoice", "Purchase Order"].includes(d.reference_doctype)
		);

		if (!has_pembelian && !frm.__note_from_purchase_invoice) return;

		set_note_from_purchase_invoice(frm);
		sync_paid_amount_from_references(frm);
	}
});

function fetch_payment_term_outstanding(frm, cdt, cdn) {
	let row = locals[cdt][cdn];

	frappe.call({
		method: "sth.hr_customize.custom.payment_entry.get_payment_term_outstanding",
		args: {
			doctype: row.reference_doctype,
			reference: row.reference_name,
			payment_term: row.payment_term,
		},
		callback: function (r) {
			if (r.message) {
				frappe.model.set_value(cdt, cdn, "payment_term_outstanding", r.message);
			}
		},
	});
}

// Purchase Invoice / Purchase Order yang dipilih manual di references langsung dialokasi
// penuh sebesar outstanding-nya, lalu paid_amount mengikuti total alokasi. outstanding PO
// adalah grand total dikurangi uang muka yang sudah dibayar. kalau mau bayar sebagian,
// allocated_amount tinggal diubah manual. Kalau paid_amount sudah diisi lebih dulu,
// alokasinya diambil dari sisa paid_amount (lihat alokasi_dari_paid_amount).
function allocate_outstanding_amount(frm, cdt, cdn) {
	let row = locals[cdt][cdn];

	// outstanding dihitung terhadap party account, jadi party harus sudah terisi
	if (!frm.doc.party_type || !frm.doc.party) return;

	frappe.call({
		method: "sth.overrides.payment_entry.get_payment_reference_details",
		args: {
			reference_doctype: row.reference_doctype,
			reference_name: row.reference_name,
			party_account_currency:
				frm.doc.payment_type == "Receive"
					? frm.doc.paid_from_account_currency
					: frm.doc.paid_to_account_currency,
			party_type: frm.doc.party_type,
			party: frm.doc.party,
		},
		callback: function (r) {
			if (!r.message) return;

			frappe.after_ajax(() => tulis_alokasi_baris(frm, row, r.message.outstanding_amount));
		},
	});
}

// Keterangan diisi ulang dari Keterangan (atau nama barang kalau kosong) tiap Purchase Invoice yang direferensikan,
// satu baris per invoice, jadi menambah/mengganti/menghapus invoice selalu menghasilkan
// keterangan yang konsisten.
async function set_note_from_purchase_invoice(frm) {
	const invoices = (frm.doc.references || [])
		.filter((d) => d.reference_doctype === "Purchase Invoice" && d.reference_name)
		.map((d) => d.reference_name);

	if (!invoices.length) {
		// keterangan yang diketik manual tidak ikut dihapus
		if (frm.__note_from_purchase_invoice) {
			frm.set_value("note", "");
			frm.__note_from_purchase_invoice = false;
		}

		return;
	}

	const lines = [];
	for (const invoice of invoices) {
		const pinv = await frappe.db.get_doc("Purchase Invoice", invoice);
		const item_names = [];

		for (const item of pinv.items || []) {
			const item_name = item.item_name || item.item_code;

			// barang yang sama di beberapa baris invoice cukup ditulis sekali
			if (item_name && !item_names.includes(item_name)) {
				item_names.push(item_name);
			}
		}

		// Keterangan invoice didahulukan; dirapatkan jadi satu baris supaya baris
		// "PINV: ..." tetap bisa dicocokkan ulang saat save (set_note_from_purchase_invoice)
		const keterangan = (pinv.keterangan || "").split(/\s+/).filter(Boolean).join(" ");
		const isi = keterangan || item_names.join(", ");

		if (isi) {
			lines.push(`${invoice}: ${isi}`);
		}
	}

	if (!lines.length) return;

	frm.set_value("note", lines.join("\n"));
	frm.__note_from_purchase_invoice = true;
}

// Sales Invoice yang dipilih manual di references langsung dialokasi penuh sebesar
// outstanding-nya, sejalan dengan perlakuan Purchase Invoice / Purchase Order.
//
// Sekalian menarik jurnal PPN Nota Piutang kalau ada: PPN penjualan asset ditagihkan
// lewat Journal Entry tersendiri, jadi tidak ikut muncul di Get Outstanding Invoices,
// dan ditarik ke sini supaya pokok dan PPN terbayar sekaligus. Alokasinya tetap
// dijalankan walau tidak ada PPN — invoice biasa juga harus terisi otomatis.
function isi_baris_sales_invoice(frm, sales_invoice) {
	// ERPNext mengisi outstanding baris invoicenya lewat panggilan lain yang jalan
	// berbarengan, jadi alokasi baru dihitung setelah semuanya selesai
	const alokasikan = () => frappe.after_ajax(() => alokasikan_sesuai_outstanding(frm));

	if (frm.doc.payment_type !== "Receive" || !frm.doc.party) {
		alokasikan();
		return;
	}

	set_paid_from_dari_invoice(frm, sales_invoice).then(() => {
		if (!frm.doc.paid_from) {
			alokasikan();
			return;
		}

		tarik_ppn_nota_piutang(frm, sales_invoice, alokasikan);
	});
}

// Piutang penjualan asset tidak memakai akun default customer — debit_to-nya dipaksa
// ke akun piutang lain-lain. paid_from harus mengikuti akun invoicenya, kalau tidak
// alokasinya jatuh ke akun yang salah dan jurnal PPN Nota Piutang tidak ketemu:
// pencariannya mencocokkan akun baris jurnal dengan paid_from.
function set_paid_from_dari_invoice(frm, sales_invoice) {
	return frappe.db
		.get_value("Sales Invoice", sales_invoice, ["debit_to", "party_account_currency"])
		.then((r) => {
			const si = r.message || {};

			if (!si.debit_to || si.debit_to === frm.doc.paid_from) return;

			// bendera yang sama dipakai ERPNext waktu mengisi akun party sendiri. tanpa
			// itu, mengubah paid_from memicu get_outstanding_documents yang mengosongkan
			// tabel references — termasuk baris yang barusan diisi
			frm.set_party_account_based_on_party = true;

			return frm
				.set_value({
					paid_from: si.debit_to,
					paid_from_account_currency:
						si.party_account_currency || frm.doc.paid_from_account_currency,
				})
				.then(() => {
					frm.set_party_account_based_on_party = false;
				});
		});
}

function tarik_ppn_nota_piutang(frm, sales_invoice, alokasikan) {
	frappe.call({
		method: "sth.legal.custom.payment_entry.get_je_ppn_nota_piutang",
		args: {
			sales_invoice: sales_invoice,
			party: frm.doc.party,
			account: frm.doc.paid_from,
			payment_entry: frm.doc.name,
		},
		callback(r) {
			const sudah_ada = (frm.doc.references || [])
				.filter((d) => d.reference_doctype === "Journal Entry")
				.map((d) => d.reference_name);

			const ditambah = [];

			(r.message || []).forEach((je) => {
				if (sudah_ada.includes(je.name)) return;

				const baris = frm.add_child("references");
				baris.reference_doctype = "Journal Entry";
				baris.reference_name = je.name;
				baris.total_amount = je.total;
				baris.outstanding_amount = je.sisa;
				baris.allocated_amount = je.sisa;

				ditambah.push(je.name);
			});

			if (ditambah.length) {
				frm.refresh_field("references");

				frappe.show_alert({
					message: __("PPN Nota Piutang ikut ditarik: {0}", [ditambah.join(", ")]),
					indicator: "green",
				});
			}

			alokasikan();
		},
	});
}

// Tiap baris dialokasi sebesar outstanding-nya sendiri, tidak dibagi rata dari atas.
//
// Mengubah paid_amount membuat ERPNext menjalankan allocate_party_amount_against_ref_docs,
// yang menolkan semua alokasi lalu membaginya ulang mulai dari baris teratas — akibatnya
// baris invoice menyerap jatah baris PPN di bawahnya. Karena itu paid_amount diisi lebih
// dulu, baru alokasinya ditulis; kalau urutannya dibalik, yang baru ditulis langsung
// tertimpa pembagian ulang itu.
function alokasikan_sesuai_outstanding(frm) {
	const total = (frm.doc.references || []).reduce((sum, d) => sum + flt(d.outstanding_amount), 0);

	frm.set_value({ paid_amount: total, received_amount: total }).then(() => {
		(frm.doc.references || []).forEach((row) => {
			row.allocated_amount = flt(row.outstanding_amount);
		});

		frm.refresh_field("references");
		frm.events.set_total_allocated_amount(frm);
	});
}

// Reference selain Sales Invoice / Purchase Invoice / Purchase Order / Ganti Rugi Lahan
// yang dipilih manual: baris itu dialokasi sebesar outstanding-nya, lalu paid_amount
// mengikuti total alokasi. outstanding diisi ERPNext lewat panggilan server di handler
// reference_name bawaan (jalurnya berbeda per doctype: ERPNext, hrms, atau Payment
// Settings), jadi alokasinya ditulis sesudah panggilan itu selesai, memakai angka yang
// sama dengan yang tampil di baris.
//
// paid_amount diisi langsung, bukan lewat set_value, seperti apply_nota_piutang: set_value
// memicu ERPNext membagi ulang alokasi dari baris teratas (alokasi parsial baris lama
// tertukar), dan kalau akun bank belum dipilih kursnya 0 sehingga muncul baris Laba/Rugi
// Selisih Kurs di deductions.
function alokasikan_baris_reference(frm, cdn) {
	frappe.after_ajax(() => {
		const doc = frm.doc;
		const row = (doc.references || []).find((d) => d.name === cdn);
		if (!row || !row.reference_name) return;

		tulis_alokasi_baris(frm, row, row.outstanding_amount);
	});
}

// Mengisi allocated_amount satu baris reference. Kalau paid_amount sudah diisi dan masih
// bersisa, alokasinya dari sisa itu dan paid_amount dibiarkan; kalau tidak, sebesar
// `penuh` (outstanding / sisa termin) lalu paid_amount mengikuti total alokasi.
//
// Semua nilai ditulis langsung ke dokumen, bukan lewat set_value: set_value paid_amount
// memicu ERPNext (allocate_party_amount_against_ref_docs) membagi ulang alokasi, yang
// saat akun bank belum dipilih menimpa allocated_amount jadi 0, dan kalau kurs bank 0
// memunculkan baris Laba/Rugi Selisih Kurs di deductions. Pemanggil harus memanggilnya
// sesudah handler reference_name bawaan ERPNext selesai (frappe.after_ajax), karena
// handler itu juga mengisi allocated_amount.
function tulis_alokasi_baris(frm, row, penuh) {
	const doc = frm.doc;
	const dari_paid = alokasi_dari_paid_amount(frm, row, penuh);

	if (dari_paid !== null) {
		row.allocated_amount = dari_paid;
	} else {
		row.allocated_amount = flt(penuh);
		const total = flt(
			doc.references.reduce((sum, d) => sum + flt(d.allocated_amount), 0),
			precision("paid_amount")
		);

		doc.paid_amount = doc.received_amount = total;
		doc.base_paid_amount = flt(total * flt(doc.source_exchange_rate || 1), precision("base_paid_amount"));
		doc.base_received_amount = flt(total * flt(doc.target_exchange_rate || 1), precision("base_received_amount"));
	}

	frm.refresh_fields(["references", "paid_amount", "received_amount", "base_paid_amount", "base_received_amount"]);
	frm.events.set_total_allocated_amount(frm);
	frm.dirty();
}

// Kalau paid_amount sudah diisi lebih dulu dan masih ada sisa yang belum dialokasi ke
// baris reference lain, baris reference yang baru dipilih dialokasi dari sisa itu
// (maksimal sebesar outstanding-nya) dan paid_amount dibiarkan. Mengembalikan null kalau
// tidak ada sisa (paid_amount kosong, atau sudah habis oleh baris lain, termasuk paid_amount
// hasil alokasi otomatis sebelumnya): pemanggil lalu memakai alur lama, yaitu alokasi
// sebesar outstanding dan paid_amount mengikuti total alokasi.
//
// Nilai yang dialokasi ke references adalah sisi party: paid_amount untuk Receive,
// received_amount untuk Pay, sama seperti ERPNext.
function alokasi_dari_paid_amount(frm, row, outstanding) {
	const doc = frm.doc;
	outstanding = flt(outstanding);
	if (outstanding <= 0) return null;

	// received_amount baru disalin dari paid_amount oleh ERPNext setelah akun bank dipilih
	// (mata uang kedua sisi harus diketahui), jadi kalau sisi party masih 0 pakai sisi lain
	const dibayar =
		doc.payment_type == "Receive"
			? flt(doc.paid_amount) || flt(doc.received_amount)
			: flt(doc.received_amount) || flt(doc.paid_amount);
	const teralokasi_lain = (doc.references || [])
		.filter((d) => d.name !== row.name)
		.reduce((sum, d) => sum + flt(d.allocated_amount), 0);
	const sisa = flt(dibayar - teralokasi_lain, precision("allocated_amount", row));
	if (sisa <= 0) return null;

	return Math.min(sisa, outstanding);
}

function sync_paid_amount_from_references(frm) {
	const total_allocated = (frm.doc.references || []).reduce((sum, d) => sum + flt(d.allocated_amount), 0);
	frm.set_value("paid_amount", total_allocated);
	frm.set_value("received_amount", total_allocated);
}


function set_no_rekening(frm) {
	let paid_to = null;

	if (frm.doc.payment_type === "Internal Transfer") {
		paid_to = frm.doc.paid_to;
	}

	// beberapa field memanggil ini berurutan; jawaban yang datang belakangan
	// dari panggilan lama tidak boleh menimpa yang terbaru
	const urutan = (frm.__urutan_no_rekening = (frm.__urutan_no_rekening || 0) + 1);

	frappe.call({
		method: "sth.custom.payment_entry.get_no_rekening",
		args: {
			party_type: frm.doc.party_type,
			party: frm.doc.party,
			paid_to: paid_to,
			tipe_transfer: frm.doc.tipe_transfer,
			permintaan_dana_operasional: frm.doc.permintaan_dana_operasional,
			payment_type: frm.doc.payment_type,
			no_payroll_entry: frm.doc.no_payroll_entry
		},
		callback: function (r) {
			if (urutan !== frm.__urutan_no_rekening) return;

			const d = r.message || {};
			frm.set_value("no_rekening", d.no_rekening || "");
			frm.set_value("nama_bank", d.nama_bank || "");
			frm.set_value("no_rekening_tujuan", d.no_rekening_tujuan || "");
			frm.set_value("bank_tujuan", d.bank_tujuan || "");
			frm.set_value("nama_pemilik_rekening", d.nama_pemilik_rekening || "");

			// sama dengan yang dihitung set_no_rekening di server waktu disimpan,
			// supaya sudah terlihat sebelum save
			frm.set_value("beneficary_account", d.no_rekening || d.no_rekening_tujuan || "");
			frm.set_value("beneficary_bank", d.nama_bank || d.bank_tujuan || "");

			sth.pembayaran_payroll.pakai_tujuan(frm);
		}
	});
}

function pick_nota_piutang(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Pilih Nota Piutang"),
		fields: [
			{
				fieldtype: "Link",
				fieldname: "nota_piutang",
				label: "Nota Piutang",
				options: "Nota Piutang",
				reqd: 1,
				// semua tipe yang tagihannya masih bersisa, lihat get_tagihan_nota_piutang
				get_query() {
					return {
						query: "sth.legal.custom.payment_entry.get_nota_piutang_belum_lunas",
						filters: { company: frm.doc.company || "" }
					};
				}
			}
		],
		primary_action_label: __("Terapkan"),
		primary_action(values) {
			dialog.hide();
			apply_nota_piutang(frm, values.nota_piutang);
		}
	});

	dialog.show();
}

function pick_ganti_rugi_lahan(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Pilih Ganti Rugi Lahan"),
		fields: [
			{
				fieldtype: "Link",
				fieldname: "ganti_rugi_lahan",
				label: "Ganti Rugi Lahan",
				options: "Ganti Rugi Lahan",
				reqd: 1,
				get_query() {
					return {
						filters: {
							company: frm.doc.company,
							docstatus: 1,
						}
					};
				}
			}
		],
		primary_action_label: __("Terapkan"),
		primary_action(values) {
			dialog.hide();

			// mapping yang sama dengan tombol Create > Payment di GRL: party pemilik
			// lahan, akun GRL, dan termin berikutnya yang sudah diajukan
			const unit = frm.doc.unit;
			frappe.call({
				method: "sth.legal.doctype.ganti_rugi_lahan.ganti_rugi_lahan.make_payment_entry",
				args: {
					source_name: values.ganti_rugi_lahan,
					target_doc: frm.doc,
				},
				freeze: true,
				callback(r) {
					if (!r.message) return;

					frappe.model.sync(r.message);
					// unit ikut ter-map dari GRL, padahal paid_from sudah dari unit pilihan user
					if (unit) {
						frm.doc.unit = unit;
					}
					frm.refresh();
					if (frm.doc.paid_from) {
						frm.trigger("paid_from");
					}
				}
			});
		}
	});

	dialog.show();
}

async function apply_nota_piutang(frm, nota_piutang_name) {
	try {
		// tagihan semua tipe (Sales Invoice dan Journal Entry) disusun di server
		const r = await frappe.call({
			method: "sth.legal.custom.payment_entry.get_tagihan_nota_piutang",
			args: { nota_piutang: nota_piutang_name, payment_entry: frm.doc.name },
		});
		const tagihan = r.message || {};
		const rows = tagihan.rows || [];

		if (rows.length === 0) {
			frappe.throw(__("Tidak ada tagihan yang belum lunas pada Nota Piutang ini."));
		}

		const total_outstanding = rows.reduce((sum, d) => sum + flt(d.outstanding_amount), 0);

		// company dulu: pilihan unit difilter per company
		if (tagihan.company && frm.doc.company !== tagihan.company) {
			await frm.set_value("company", tagihan.company);
		}
		await frm.set_value("unit", tagihan.unit);
		frm.set_value("nota_piutang_pemenuhan_kontrak", nota_piutang_name);

		if (frm.doc.party_type !== "Customer" || frm.doc.party !== tagihan.customer) {
			await frm.set_value("party_type", "Customer");
			await frm.set_value("party", tagihan.customer);
		}

		if (tagihan.unit) {
			const unit_doc = await frappe.db.get_doc("Unit", tagihan.unit);
			if (unit_doc.bank_account) {
				await frm.set_value("paid_to", unit_doc.bank_account);
			}
		}

		// ERPNext mengisi akun default customer lewat panggilan party yang masih
		// berjalan; piutang Others memakai akun lain, jadi ditimpa setelahnya
		await new Promise((resolve) => frappe.after_ajax(resolve));
		if (tagihan.paid_from && tagihan.paid_from !== frm.doc.paid_from) {
			frm.set_party_account_based_on_party = true;
			await frm.set_value("paid_from", tagihan.paid_from);
			frm.set_party_account_based_on_party = false;
		}

		frm.clear_table("references");

		for (const d of rows) {
			const row = frm.add_child("references");
			row.reference_doctype = d.reference_doctype;
			row.reference_name = d.reference_name;
			row.bill_no = d.bill_no || "";
			row.due_date = d.due_date;
			row.total_amount = flt(d.total_amount);
			row.outstanding_amount = flt(d.outstanding_amount);
			row.allocated_amount = flt(d.outstanding_amount);
			row.account = d.account;
			// tanpa kurs invoice ERPNext menghitung selisih kurs dari 0
			row.exchange_rate = flt(d.exchange_rate) || 1;
		}

		frm.refresh_field("references");

		// Diisi langsung, bukan set_value satu per satu: di antara paid_amount dan
		// received_amount keduanya sempat berbeda, ERPNext membacanya sebagai
		// selisih kurs lalu meminta Exchange Gain Loss Account default company.
		const doc = frm.doc;
		doc.paid_amount = doc.received_amount = total_outstanding;
		doc.base_paid_amount = flt(total_outstanding * flt(doc.source_exchange_rate || 1), precision("base_paid_amount"));
		doc.base_received_amount = flt(total_outstanding * flt(doc.target_exchange_rate || 1), precision("base_received_amount"));

		(doc.deductions || [])
			.filter((d) => d.is_exchange_gain_loss)
			.forEach((d) => frappe.model.clear_doc(d.doctype, d.name));
		doc.deductions = (doc.deductions || []).filter((d) => !d.is_exchange_gain_loss);
		doc.deductions.forEach((d, i) => (d.idx = i + 1));

		frm.refresh_fields(["paid_amount", "received_amount", "base_paid_amount", "base_received_amount", "deductions"]);
		frm.events.set_total_allocated_amount(frm);
		frm.dirty();

		frappe.show_alert({
			message: __(`Nota Piutang <b>${nota_piutang_name}</b> berhasil diterapkan.`),
			indicator: "green"
		}, 4);

	} catch (err) {
		frappe.msgprint({
			title: __("Error"),
			message: err.message || JSON.stringify(err),
			indicator: "red"
		});
	}
}

// Field akun party di dokumen karyawan. Padanannya di server: AKUN_DOKUMEN_KARYAWAN
// di overrides/payment_entry.py
const AKUN_DOKUMEN_KARYAWAN = {
	"Employee Advance": "advance_account",
	"Expense Claim": "payable_account",
	"Gratuity": "payable_account",
	"Leave Encashment": "payable_account",
};

// Employee yang dipilih manual mengisi paid_to dengan akun hutang default. Begitu
// dokumennya dipilih, paid_to mengikuti akun dokumen itu, sama dengan yang dipasang
// server waktu disimpan (set_paid_to_dokumen_karyawan). Dokumen yang akunnya
// berbeda-beda ditolak di server.
async function set_paid_to_dari_dokumen_karyawan(frm) {
	if (frm.doc.payment_type !== "Pay" || frm.doc.party_type !== "Employee") return;

	const references = (frm.doc.references || []).filter((d) => d.reference_name);
	if (!references.length || references.some((d) => !AKUN_DOKUMEN_KARYAWAN[d.reference_doctype])) return;

	const { reference_doctype, reference_name } = references[0];
	const field = AKUN_DOKUMEN_KARYAWAN[reference_doctype];
	const r = await frappe.db.get_value(reference_doctype, reference_name, field);
	const akun = (r.message || {})[field];

	if (akun && akun !== frm.doc.paid_to) {
		await frm.set_value("paid_to", akun);
	}
}

function is_pembayaran_grl(frm) {
	const references = (frm.doc.references || []).filter(d => d.reference_name);
	return references.length > 0 && references.every(d => d.reference_doctype === "Ganti Rugi Lahan");
}

function pasang_company_account(frm) {
	if (frm.doc.unit) {
		frappe.db.get_value('Unit', frm.doc.unit, 'default_bank_account', function (r) {
			if (r && r.default_bank_account) {
				frm.set_value('bank_account', r.default_bank_account);
			} else {
				frm.set_value('bank_account', '');
			}
		});
	} else {
		frm.set_value('bank_account', '');
	}
}

function make_pdo_preview(frm) {
	const rows = frm.doc.payment_voucher_kas_pdo || [];
	if (rows.length === 0) return;

	const uniquePDO = [...new Set(
		rows
			.map(r => r.no_pdo)
			.filter(v => v && v.trim() !== '')
	)];

	if (uniquePDO.length === 0) return;

	frm.add_custom_button(__('Check Preview'), function () {
		show_pdo_preview(uniquePDO);
	}, __('PDO'));
}

function show_pdo_preview(pdoList) {
	const baseUrl = 'https://sth.digitalasiasolusindo.com/printview'
		+ '?doctype=Permintaan%20Dana%20Operasional'
		+ '&format=PF%20Preview%20PDO'
		+ '&no_letterhead=0'
		+ '&trigger_print=0';

	let html = '<div style="display:flex; flex-direction:column; gap:10px; padding: 10px 0;">';

	pdoList.forEach(pdo => {
		const url = `${baseUrl}&name=${encodeURIComponent(pdo)}`;
		html += `
			<div style="display:flex; justify-content:space-between; align-items:center;
						padding: 10px 14px; border: 1px solid #d1d8dd; border-radius: 6px;">
				<span style="font-weight:500;">${frappe.utils.escape_html(pdo)}</span>
				<a href="${url}" target="_blank" class="btn btn-sm btn-primary">
					<i class="fa fa-external-link"></i>&nbsp; Open Preview
				</a>
			</div>`;
	});

	html += '</div>';

	new frappe.ui.Dialog({
		title: __('PDO Preview'),
		fields: [{
			fieldtype: 'HTML',
			fieldname: 'preview_html',
			options: html
		}]
	}).show();
}

function check_mandiri_kcm(frm) {
	if (frm.doc.mode_of_payment !== 'Bank Draft') {
		toggle_kcm_fields(frm, false);
		return;
	}

	if (!frm.doc.paid_from) {
		toggle_kcm_fields(frm, false);
		return;
	}

	frappe.call({
		method: 'sth.custom.payment_entry.is_mandiri_kcm',
		args: {
			account: frm.doc.paid_from
		},
		callback: function (r) {
			// Mode of Payment bisa sudah berganti selama request berjalan
			if (frm.doc.mode_of_payment !== 'Bank Draft') {
				toggle_kcm_fields(frm, false);
				return;
			}

			toggle_kcm_fields(frm, !!r.message);
		}
	});
}

function toggle_kcm_fields(frm, show_kcm) {
	// Section KCM
	frm.set_df_property('mandiri_kcm', 'hidden', show_kcm ? 0 : 1);

	// Field alternatif rekening tujuan
	const fields = [
		'no_rekening_tujuan_2',
		'nama_pemilik_rekening_2',
		'unit_tujuan_2'
	];

	fields.forEach(field => {
		frm.set_df_property(field, 'hidden', show_kcm ? 1 : 0);
	});
}

async function set_ft_service(frm) {
	let paid_from = frm.doc.paid_from;

	if (!paid_from) {
		return;
	}

	try {
		let from_bank_account = await frappe.db.get_value(
			'Bank Account',
			{ account: paid_from },
			['bank']
		);

		let from_bank = from_bank_account.message?.bank;

		if (!from_bank) {
			frm.set_value('ft_service', 'InHouse Transfer');
			return;
		}

		let rekening = await frappe.call({
			method: "sth.custom.payment_entry.get_no_rekening",
			args: {
				party_type: frm.doc.party_type,
				party: frm.doc.party,
				paid_to: frm.doc.payment_type === "Internal Transfer"
					? frm.doc.paid_to
					: null,
				// transfer gaji TJHO: bank tujuannya bank rekening unit payroll
				payment_type: frm.doc.payment_type,
				tipe_transfer: frm.doc.tipe_transfer,
				no_payroll_entry: frm.doc.no_payroll_entry
			}
		});

		let to_bank =
			sth.pembayaran_payroll.tujuan_transfer(frm).bank ||
			rekening.message?.bank_tujuan ||
			rekening.message?.nama_bank;

		if (!to_bank) {
			frm.set_value('ft_service', 'InHouse Transfer');
			return;
		}

		frm.set_value(
			'ft_service',
			from_bank !== to_bank
				? 'BI FAST by Account Number'
				: 'InHouse Transfer'
		);

	} catch (e) {
		console.log(e);
		frm.set_value('ft_service', 'InHouse Transfer');
	}
}

async function check_mandiri_kcm_warning(frm) {
	let r = await frappe.call({
		method: "sth.bank_payment.custom.payment_entry.get_mandiri_kcm_warnings",
		args: {
			payment_entry: frm.doc.name
		}
	});

	let data = r.message || {};

	if (!data.has_warning) {
		return;
	}

	const field_labels = {
		beneficiary_account: "beneficiary_account / No Rekening Tujuan",
		debit_account: "debit_account / No Rekening",
		beneficiary_name: "beneficiary_name / Nama Penerima",
		bank_code: "bank_code / Kode Bank",
		amount: "amount / Nominal",
		currency: "currency / Mata Uang"
	};

	let missing_fields = (data.missing_fields || []).map(
		field => field_labels[field] || field
	);

	return new Promise((resolve, reject) => {
		// console.log("freeze count", frappe.dom.freeze_count);

		frappe.dom.unfreeze();

		// console.log("after unfreeze", frappe.dom.freeze_count);

		frappe.confirm(
			`
			Mandatory field Mandiri KCM belum lengkap:
			<br><br>
			<b>${missing_fields.join("<br>")}</b>
			<br><br>
			Proses Mandiri KCM kemungkinan gagal.
			<br><br>
			Apakah Anda ingin melanjutkan?
			`,
			() => resolve(),
			async () => {
				await frm.reload_doc();
				reject();
			}
		);
	});
}

// function toggle_paid_from_readonly(frm) {
// 	let is_readonly = ["Internal Transfer", "Pay"].includes(frm.doc.payment_type) ? 1 : 0;
// 	frm.set_df_property('paid_from', 'read_only', is_readonly);
// }

// tidak read only
function toggle_paid_from_readonly(frm) {
    frm.set_df_property("paid_from", "read_only", 0);
}

function filter_bank_accounts(frm) {
	if (!frm.doc.unit || !frm.doc.mode_of_payment || !frm.doc.company) {
		return;
	}

	// tunai atau bank ditentukan dari field Type di Mode of Payment, bukan dari namanya,
	// supaya mode pembayaran bebas dinamai. Type yang kosong masih ditebak dari nama.
	frappe.db.get_value('Mode of Payment', frm.doc.mode_of_payment, 'type', (mop_res) => {
		const mop_type = (mop_res && mop_res.type) || "";
		const is_cash = mop_type
			? mop_type === "Cash"
			: /kas|cash/i.test(frm.doc.mode_of_payment);

		set_account_by_payment_mode(frm, is_cash);
	});
}

function set_account_by_payment_mode(frm, is_cash) {
	frappe.db.get_value(
		'Unit',
		frm.doc.unit,
		['bank_account', 'account_for_cash'],
		(unit_res) => {
			let selected_account = null;

			if (is_cash) {
				selected_account = unit_res.account_for_cash;
			} else {
				selected_account = unit_res.bank_account;
			}

			if (!selected_account) {
				let msg = is_cash
					? `Account Cash di Unit <b>${frm.doc.unit}</b> belum diisi.<br>Mencoba menggunakan default cash account dari Company.`
					: `Account Bank di Unit <b>${frm.doc.unit}</b> belum diisi.<br>Mencoba menggunakan default bank account dari Company.`;

				frappe.db.get_value(
					'Company',
					frm.doc.company,
					['default_bank_account', 'default_cash_account'],
					(comp_res) => {
						if (is_cash) {
							selected_account = comp_res.default_cash_account;
						} else {
							selected_account = comp_res.default_bank_account;
						}

						if (!selected_account) {
							let err_msg = is_cash
								? `Default Cash Account di Company <b>${frm.doc.company}</b> juga belum diisi.<br>Silakan lengkapi pengaturan Account terlebih dahulu.`
								: `Default Bank Account di Company <b>${frm.doc.company}</b> juga belum diisi.<br>Silakan lengkapi pengaturan Account terlebih dahulu.`;

							frappe.msgprint({
								title: "Account Tidak Ditemukan",
								message: err_msg,
								indicator: "red"
							});

							apply_account(frm, null);
							return;
						}

						apply_account(frm, selected_account);
					}
				);
			} else {
				apply_account(frm, selected_account);
			}
		}
	);
}

function filter_paid_to_by_kendaraan(frm) {
	if (!frm.doc.no_kendaraan) {
		frm.set_query('paid_to', function () {
			return { filters: { is_group: 0 } };
		});
		return;
	}

	frappe.db.get_value('Alat Berat Dan Kendaraan', frm.doc.no_kendaraan, 'tipe_master', (r) => {
		let prefix = (r && r.tipe_master === 'Kendaraan Umum') ? '7' : '4';

		frm.set_query('paid_to', function () {
			return {
				filters: {
					is_group: 0,
					account_number: ['like', prefix + '%'],
				}
			};
		});

		frappe.show_alert({
			message: __('Filter <b>Paid To</b> menampilkan akun berawalan <b>') + prefix + '</b>.',
			indicator: 'blue',
		});
	});
}

// Realisasi PDO tipe Dana Cadangan dibayarkan ke akun biaya kepala 7. Saringannya
// dibungkus di atas query bawaan, jadi untuk PV lain Paid To tetap seperti biasa.
// Kondisinya dibaca saat dropdown dibuka, karena baris realisasi bisa ditarik
// setelah form dimuat.
function filter_paid_to_dana_cadangan(frm) {
	let field = frm.fields_dict.paid_to;
	if (!field) return;

	if (field.get_query !== frm._paid_to_query_dana_cadangan) {
		frm._paid_to_query_asal = field.get_query || null;
	}

	frm._paid_to_query_dana_cadangan = function (doc, cdt, cdn) {
		if (is_realisasi_dana_cadangan(frm)) {
			return {
				filters: {
					company: doc.company,
					is_group: 0,
					account_number: ['like', '7%'],
				}
			};
		}

		let asal = frm._paid_to_query_asal;
		return asal ? asal(doc, cdt, cdn) : {};
	};

	frm.set_query('paid_to', frm._paid_to_query_dana_cadangan);
}

function is_realisasi_dana_cadangan(frm) {
	return frm.doc.payment_type === 'Internal Transfer'
		&& frm.doc.tipe_transfer === 'Realisasi PDO'
		&& (frm.doc.payment_voucher_kas_pdo || []).some(row => row.tipe_pdo === 'Dana Cadangan');
}

// function apply_account(frm, account) {
// 	if (frm.doc.payment_type == 'Receive' || (frm.doc.payment_type == 'Internal Transfer' && (frm.doc.tipe_transfer == "Penerimaan Dana PDO" || frm.doc.tipe_transfer == "Dividen Receive"))) {

// 		frm.set_query('paid_to', function () {
// 			return account ? { filters: { name: account } } : {};
// 		});

// 		frm.set_value('paid_to', account || "");

// 	} else if (frm.doc.payment_type == 'Pay' || (frm.doc.payment_type == 'Internal Transfer' && (frm.doc.tipe_transfer == "Payroll Entry" || frm.doc.tipe_transfer == "Realisasi PDO" || frm.doc.tipe_transfer == "PDO" || frm.doc.tipe_transfer == "Dividen Sent" || frm.doc.tipe_transfer == "Leasing"))) {

// 		frm.set_query('paid_from', function () {
// 			return account ? { filters: { name: account } } : {};
// 		});

// 		frm.set_value('paid_from', account || "");
// 	}
// }

function apply_account(frm, account) {
    const is_internal_transfer =
        frm.doc.payment_type === "Internal Transfer";

    const transfer_type = frm.doc.tipe_transfer;
    const is_paid_to_transfer = [
        "Penerimaan Dana PDO",
        "Dividen Receive"
    ].includes(transfer_type);

    const is_paid_from_transfer = [
        "Payroll Entry",
        "Daftar BPJS",
        "Transaksi THR",
        "Transaksi Bonus",
        "Realisasi PDO",
        "PDO",
        "Dividen Sent",
        "Leasing"
    ].includes(transfer_type);

    const is_cash_or_bank_draft =
        ["Cash", "Bank Draft"].includes(frm.doc.mode_of_payment);

    // Pertahankan alur Receive dan transfer khusus yang menggunakan Paid To.
    if (
        frm.doc.payment_type === "Receive" ||
        (is_internal_transfer && is_paid_to_transfer)
    ) {
        frm.set_query("paid_to", function () {
            return account ? { filters: { name: account } } : {};
        });

        frm.set_value("paid_to", account || "");

    } else if (
        frm.doc.payment_type === "Pay" ||
        (
            is_internal_transfer &&
            (is_paid_from_transfer || is_cash_or_bank_draft)
        )
    ) {
        if (is_internal_transfer) {
            // Isi akun otomatis, tetapi jangan batasi pilihan manual.
            frm.set_query("paid_from", function () {
                return {};
            });
        } else {
            // Perilaku Pay tetap seperti sebelumnya.
            frm.set_query("paid_from", function () {
                return account ? { filters: { name: account } } : {};
            });
        }

        frm.set_value("paid_from", account || "");
    }
}


function show_pdo_selector(frm) {
	frappe.call({
		method: 'frappe.client.get_list',
		args: {
			doctype: 'Permintaan Dana Operasional',
			filters: [
				['docstatus', '=', 1],
				['payment_voucher', '=', '']
			],
			fields: ['name', 'posting_date', 'unit',
				'grand_total_bahan_bakar',
				'grand_total_perjalanan_dinas',
				'grand_total_kas',
				'grand_total_dana_cadangan',
				'grand_total_non_pdo'],
			limit: 50
		},
		callback: function (r) {
			if (!r.message || r.message.length === 0) {
				frappe.msgprint({
					title: __('No PDO Available'),
					message: __('There are no submitted PDO without payment voucher.'),
					indicator: 'orange'
				});
				frm.set_value('tipe_transfer', '');
				return;
			}

			let rows = r.message.map(d => {
				let total = (d.grand_total_bahan_bakar || 0) +
					(d.grand_total_perjalanan_dinas || 0) +
					(d.grand_total_kas || 0) +
					(d.grand_total_dana_cadangan || 0) +
					(d.grand_total_non_pdo || 0);
				return `
					<tr class="pdo-row"
						data-name="${d.name}"
						style="cursor:pointer;">
						<td style="padding:8px; border-bottom:1px solid #eee;">${d.name}</td>
						<td style="padding:8px; border-bottom:1px solid #eee;">${d.unit || '-'}</td>
						<td style="padding:8px; border-bottom:1px solid #eee;">${d.posting_date}</td>
						<td style="padding:8px; border-bottom:1px solid #eee; text-align:right;">
							${frappe.format(total, { fieldtype: 'Currency' })}
						</td>
					</tr>
				`;
			}).join('');

			let dialog = new frappe.ui.Dialog({
				title: __('Select PDO'),
				fields: [{
					fieldtype: 'HTML',
					fieldname: 'pdo_table',
					options: `
						<table style="width:100%; border-collapse:collapse;">
							<thead>
								<tr style="background:#f5f5f5; font-weight:bold;">
									<th style="padding:8px; text-align:left;">PDO</th>
									<th style="padding:8px; text-align:left;">Unit</th>
									<th style="padding:8px; text-align:left;">Date</th>
									<th style="padding:8px; text-align:right;">Grand Total</th>
								</tr>
							</thead>
							<tbody>${rows}</tbody>
						</table>
					`
				}]
			});

			dialog.show();

			dialog.$wrapper.find('.pdo-row').on('click', function () {
				let selected_name = $(this).data('name');
				dialog.hide();

				frappe.call({
					method: 'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.create_payment_voucher',
					args: {
						source_name: selected_name
					},
					freeze: true,
					freeze_message: __('Creating Payment Voucher...'),
					callback: function (r) {
						if (r.message) {
							var doc = r.message;
							pertahankan_unit_mode_of_payment(frm, doc);
							frappe.model.sync(doc);
							frappe.set_route('Form', 'Payment Entry', doc.name);
						}
					}
				});
			});
		}
	});
}

// Penerimaan Dana PDO (RV kebun): PDO yang PV HO-nya sudah ada tapi belum
// punya PV penerimaan kebun. Pilihan dibuat lewat create_payment_voucher_kebun,
// sama dengan tombol "Create RV Penerimaan Dana PDO Kebun" di form PDO.
function show_penerimaan_pdo_selector(frm) {
	get_ho_units().then((ho_units) => {
	let filters = [
		['docstatus', '=', 1],
		['payment_voucher', '!=', ''],
		['payment_voucher_kebun', '=', ''],
	];
	// Unit HO tidak punya PV penerimaan; realisasinya langsung dari PV PDO.
	if (ho_units.length) filters.push(['unit', 'not in', ho_units]);

	frappe.call({
		method: 'frappe.client.get_list',
		args: {
			doctype: 'Permintaan Dana Operasional',
			filters: filters,
			fields: ['name', 'posting_date', 'unit', 'payment_voucher',
				'grand_total_bahan_bakar',
				'grand_total_perjalanan_dinas',
				'grand_total_kas',
				'grand_total_dana_cadangan',
				'grand_total_non_pdo'],
			order_by: 'posting_date desc',
			limit: 50
		},
		callback: function (r) {
			if (!r.message || r.message.length === 0) {
				frappe.msgprint({
					title: __('No PDO Available'),
					message: __('There are no submitted PDO with payment voucher that have not been received.'),
					indicator: 'orange'
				});
				frm.set_value('tipe_transfer', '');
				return;
			}

			let rows = r.message.map(d => {
				let total = (d.grand_total_bahan_bakar || 0) +
					(d.grand_total_perjalanan_dinas || 0) +
					(d.grand_total_kas || 0) +
					(d.grand_total_dana_cadangan || 0) +
					(d.grand_total_non_pdo || 0);
				return `
					<tr class="pdo-row"
						data-name="${frappe.utils.escape_html(d.name)}"
						style="cursor:pointer;">
						<td style="padding:8px; border-bottom:1px solid #eee;">${frappe.utils.escape_html(d.name)}</td>
						<td style="padding:8px; border-bottom:1px solid #eee;">${frappe.utils.escape_html(d.unit || '-')}</td>
						<td style="padding:8px; border-bottom:1px solid #eee;">${frappe.datetime.str_to_user(d.posting_date)}</td>
						<td style="padding:8px; border-bottom:1px solid #eee;">${frappe.utils.escape_html(d.payment_voucher)}</td>
						<td style="padding:8px; border-bottom:1px solid #eee; text-align:right;">
							${frappe.format(total, { fieldtype: 'Currency' })}
						</td>
					</tr>
				`;
			}).join('');

			let dialog = new frappe.ui.Dialog({
				title: __('Select PDO'),
				size: 'large',
				fields: [{
					fieldtype: 'HTML',
					fieldname: 'pdo_table',
					options: `
						<table style="width:100%; border-collapse:collapse;">
							<thead>
								<tr style="background:#f5f5f5; font-weight:bold;">
									<th style="padding:8px; text-align:left;">PDO</th>
									<th style="padding:8px; text-align:left;">Unit</th>
									<th style="padding:8px; text-align:left;">Date</th>
									<th style="padding:8px; text-align:left;">PV HO</th>
									<th style="padding:8px; text-align:right;">Grand Total</th>
								</tr>
							</thead>
							<tbody>${rows}</tbody>
						</table>
					`
				}]
			});

			dialog.show();

			dialog.$wrapper.find('.pdo-row').on('click', function () {
				let selected_name = $(this).data('name');
				dialog.hide();

				frappe.call({
					method: 'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.create_payment_voucher_kebun',
					args: {
						source_name: selected_name
					},
					freeze: true,
					freeze_message: __('Creating Payment Voucher...'),
					callback: function (r) {
						if (r.message) {
							var doc = r.message;
							pertahankan_unit_mode_of_payment(frm, doc);
							frappe.model.sync(doc);
							frappe.set_route('Form', 'Payment Entry', doc.name);
						}
					}
				});
			});
		}
	});
	});
}

function fetch_pdo_details(frm, pdo_name) {
	let name = pdo_name || frm.doc.pdo_reference;
	if (!name) return;

	frappe.call({
		method: 'frappe.client.get',
		args: {
			doctype: 'Permintaan Dana Operasional',
			name: name
		},
		callback: function (r) {
			if (r.message) {
				let pdo = r.message;
				frm.set_value('paid_amount', pdo.grand_total_pdo);
				frm.set_value('received_amount', pdo.grand_total_pdo);
				frm.refresh_fields();
				frappe.show_alert({
					message: __('PDO {0} linked successfully', [name]),
					indicator: 'green'
				});
			}
		}
	});
}

function show_realisasi_sisa(frm) {
	let pdo_name = frm.doc.permintaan_dana_operasional;
	if (!pdo_name) return;

	frappe.db.get_value(
		'Permintaan Dana Operasional',
		pdo_name,
		[
			'grand_total_bahan_bakar', 'grand_total_perjalanan_dinas',
			'grand_total_kas', 'grand_total_dana_cadangan',
			'outstanding_amount_bahan_bakar', 'outstanding_amount_perjalanan_dinas',
			'outstanding_amount_kas', 'outstanding_amount_dana_cadangan'
		],
		function (d) {
			if (!d) return;

			let paid = flt(frm.doc.paid_amount);

			let tipes = [
				{ label: 'Bahan Bakar', grand: d.grand_total_bahan_bakar, outstanding: d.outstanding_amount_bahan_bakar },
				{ label: 'Perjalanan Dinas', grand: d.grand_total_perjalanan_dinas, outstanding: d.outstanding_amount_perjalanan_dinas },
				{ label: 'Kas', grand: d.grand_total_kas, outstanding: d.outstanding_amount_kas },
				{ label: 'Dana Cadangan', grand: d.grand_total_dana_cadangan, outstanding: d.outstanding_amount_dana_cadangan },
			].filter(t => flt(t.grand) > 0);

			let total_outstanding = tipes.reduce((s, t) => s + flt(t.outstanding), 0);
			let sisa_setelah_bayar = total_outstanding - paid;

			let rows = tipes.map(t => {
				let sisa = flt(t.outstanding);
				let color = sisa > 0 ? '#e74c3c' : '#27ae60';
				return `
					<tr>
						<td style="padding:4px 8px;">${t.label}</td>
						<td style="padding:4px 8px; text-align:right;">${format_currency(flt(t.grand))}</td>
						<td style="padding:4px 8px; text-align:right; color:${color}; font-weight:bold;">${format_currency(sisa)}</td>
					</tr>
				`;
			}).join('');

			let sisa_color = sisa_setelah_bayar > 0 ? '#e74c3c' : '#27ae60';
			let html = `
				<div style="background:#f9f9f9; border:1px solid #ddd; border-radius:4px; padding:10px; margin-bottom:10px; font-size:13px;">
					<b>Sisa Realisasi PDO: ${pdo_name}</b>
					<table style="width:100%; margin-top:6px; border-collapse:collapse;">
						<thead>
							<tr style="background:#eee;">
								<th style="padding:4px 8px; text-align:left;">Tipe</th>
								<th style="padding:4px 8px; text-align:right;">Grand Total</th>
								<th style="padding:4px 8px; text-align:right;">Sisa (Outstanding)</th>
							</tr>
						</thead>
						<tbody>${rows}</tbody>
						<tfoot>
							<tr style="border-top:2px solid #ccc; font-weight:bold;">
								<td style="padding:4px 8px;">Total</td>
								<td></td>
								<td style="padding:4px 8px; text-align:right; color:${sisa_color};">
									${format_currency(sisa_setelah_bayar)}
									<small style="font-weight:normal;">(setelah bayar ${format_currency(paid)})</small>
								</td>
							</tr>
						</tfoot>
					</table>
				</div>
			`;

			frappe.msgprint({
				title: __('Sisa Realisasi PDO'),
				message: html,
				indicator: sisa_setelah_bayar > 0 ? 'yellow' : 'green'
			});
		}
	);
}

function format_currency(value) {
	return frappe.format(value, { fieldtype: 'Currency' });
}

// Unit yang dicentang HO/RO. Dipakai popup Penerimaan dan Realisasi PDO.
function get_ho_units() {
	return frappe.db.get_list('Unit', { filters: { ho: 1 }, pluck: 'name', limit: 0 });
}

function show_realisasi_pdo_selector(frm) {
	get_ho_units().then((ho_units) => {
	// Unit biasa siap direalisasi setelah PV penerimaan kebun; unit HO cukup
	// setelah PV PDO-nya disubmit.
	let or_filters = [['payment_voucher_kebun', '!=', '']];
	if (ho_units.length) or_filters.push(['unit', 'in', ho_units]);

	frappe.call({
		method: 'frappe.client.get_list',
		args: {
			doctype: 'Permintaan Dana Operasional',
			filters: [
				['docstatus', '=', 1],
				['payment_voucher', '!=', ''],
			],
			or_filters: or_filters,
			fields: [
				'name', 'posting_date', 'unit',
				'grand_total_bahan_bakar',
				'grand_total_perjalanan_dinas',
				'grand_total_kas',
				'grand_total_dana_cadangan',
				'outstanding_amount_bahan_bakar',
				'outstanding_amount_perjalanan_dinas',
				'outstanding_amount_kas',
				'outstanding_amount_dana_cadangan'
			],
			limit: 50
		},
		callback: function (r) {
			if (!r.message || r.message.length === 0) {
				frappe.msgprint({
					title: __('No PDO Available'),
					message: __('There are no submitted PDO with payment voucher.'),
					indicator: 'orange'
				});
				frm.set_value('tipe_transfer', '');
				return;
			}

			let available_pdos = r.message.filter(d => {
				return (d.outstanding_amount_bahan_bakar > 0) ||
					(d.outstanding_amount_perjalanan_dinas > 0) ||
					(d.outstanding_amount_kas > 0) ||
					(d.outstanding_amount_dana_cadangan > 0);
			});

			if (available_pdos.length === 0) {
				frappe.msgprint({
					title: __('No PDO Available'),
					message: __('All PDOs have been fully realized.'),
					indicator: 'orange'
				});
				frm.set_value('tipe_transfer', '');
				return;
			}

			let rows = available_pdos.map(d => {
				let grand_total = (d.grand_total_bahan_bakar || 0) +
					(d.grand_total_perjalanan_dinas || 0) +
					(d.grand_total_kas || 0) +
					(d.grand_total_dana_cadangan || 0);

				let outstanding = (d.outstanding_amount_bahan_bakar || 0) +
					(d.outstanding_amount_perjalanan_dinas || 0) +
					(d.outstanding_amount_kas || 0) +
					(d.outstanding_amount_dana_cadangan || 0);

				return `
					<tr class="pdo-row"
						data-name="${d.name}"
						data-bb="${d.outstanding_amount_bahan_bakar || 0}"
						data-pd="${d.outstanding_amount_perjalanan_dinas || 0}"
						data-kas="${d.outstanding_amount_kas || 0}"
						data-dc="${d.outstanding_amount_dana_cadangan || 0}"
						style="cursor:pointer;">
						<td style="padding:8px; border-bottom:1px solid #eee;">${d.name}</td>
						<td style="padding:8px; border-bottom:1px solid #eee;">${d.unit || '-'}</td>
						<td style="padding:8px; border-bottom:1px solid #eee;">${d.posting_date}</td>
						<td style="padding:8px; border-bottom:1px solid #eee; text-align:right;">
							${frappe.format(grand_total, { fieldtype: 'Currency' })}
						</td>
						<td style="padding:8px; border-bottom:1px solid #eee; text-align:right; color: #e74c3c;">
							${frappe.format(outstanding, { fieldtype: 'Currency' })}
						</td>
					</tr>
				`;
			}).join('');

			let dialog = new frappe.ui.Dialog({
				title: __('Select PDO for Realisasi'),
				fields: [{
					fieldtype: 'HTML',
					fieldname: 'pdo_table',
					options: `
						<table style="width:100%; border-collapse:collapse;">
							<thead>
								<tr style="background:#f5f5f5; font-weight:bold;">
									<th style="padding:8px; text-align:left;">PDO</th>
									<th style="padding:8px; text-align:left;">Unit</th>
									<th style="padding:8px; text-align:left;">Date</th>
									<th style="padding:8px; text-align:right;">Grand Total</th>
									<th style="padding:8px; text-align:right;">Outstanding</th>
								</tr>
							</thead>
							<tbody>${rows}</tbody>
						</table>
					`
				}]
			});

			dialog.show();

			dialog.$wrapper.find('.pdo-row').on('click', function () {
				let selected_name = $(this).data('name');

				dialog.hide();

				let tipe_options = [];
				tipe_options.push('Bahan Bakar');
				tipe_options.push('Perjalanan Dinas');
				tipe_options.push('Kas');
				tipe_options.push('Dana Cadangan');

				// Kas disaring per PDO Type dulu, centangan per pengguna untuk Bahan
				// Bakar dan Perjalanan Dinas — persis seperti tombol Realisasi di PDO.
				Promise.all([
					frappe.xcall(
						'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.get_kas_pdo_type',
						{ source_name: selected_name, payment_entry: pe_tersimpan(frm) }
					),
					frappe.xcall(
						'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.get_bahan_bakar_pengguna',
						{ source_name: selected_name }
					),
					frappe.xcall(
						'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.get_perjalanan_dinas_pengguna',
						{ source_name: selected_name }
					)
				]).then(function (res) {
					show_tipe_dialog(frm, selected_name, tipe_options, res[0] || [], res[1] || [], res[2] || []);
				});
			});
		}
	});
	});
}

function show_tipe_dialog(frm, selected_name, tipe_options, kas_pdo_type, bahan_bakar_pengguna, perjalanan_dinas_pengguna) {
	let fields = [
		{
			fieldtype: 'HTML',
			fieldname: 'pdo_info',
			options: `<p style="margin-bottom:10px;">
						PDO: <strong>${selected_name}</strong>
					  </p>`
		},
		{
			label: __('Tipe PDO'),
			fieldname: 'tipe_pdo',
			fieldtype: 'Select',
			options: tipe_options.join('\n'),
			reqd: 1
		}
	];

	if (kas_pdo_type.length) {
		fields.push({
			fieldname: 'pdo_type',
			label: __('PDO Type'),
			fieldtype: 'Select',
			depends_on: 'eval:doc.tipe_pdo == "Kas"',
			description: __('Pilih dulu di sini, Nama Barang menyusul sesuai PDO Type ini'),
			options: [{ label: '', value: '' }].concat(kas_pdo_type.map(function (item) {
				return { label: item.label, value: item.value };
			})),
			onchange: function () {
				muat_kas_nama_barang_pdo(selected_name, tipe_dialog, pe_tersimpan(frm));
			}
		});

		fields.push({
			fieldname: 'nama_barang',
			label: __('Nama Barang'),
			fieldtype: 'MultiCheck',
			columns: 1,
			depends_on: 'eval:doc.tipe_pdo == "Kas"',
			description: __('Satu baris Payment Entry per nama barang yang dicentang'),
			options: []
		});
	}

	if (bahan_bakar_pengguna.length) {
		fields.push({
			fieldname: 'pengguna',
			label: __('Pengguna'),
			fieldtype: 'MultiCheck',
			columns: 1,
			depends_on: 'eval:doc.tipe_pdo == "Bahan Bakar"',
			description: __('Satu baris Payment Entry per pengguna yang dicentang, nominalnya diisi manual'),
			options: bahan_bakar_pengguna.map(function (item) {
				return { label: item.label, value: item.value, checked: 0 };
			})
		});
	}

	if ((perjalanan_dinas_pengguna || []).length) {
		fields.push({
			fieldname: 'pengguna_pd',
			label: __('Nama'),
			fieldtype: 'MultiCheck',
			columns: 1,
			depends_on: 'eval:doc.tipe_pdo == "Perjalanan Dinas"',
			description: __('Satu baris Payment Entry per nama yang dicentang. Centang dulu di sini supaya Uang Muka orang itu bisa dipilih'),
			options: perjalanan_dinas_pengguna.map(function (item) {
				return { label: item.label, value: item.value, checked: 0 };
			}),
			on_change: function () {
				muat_uang_muka_pdo(selected_name, tipe_dialog);
			}
		});

		fields.push({
			fieldname: 'uang_muka',
			label: __('Uang Muka'),
			fieldtype: 'MultiCheck',
			columns: 1,
			depends_on: 'eval:doc.tipe_pdo == "Perjalanan Dinas"',
			description: __('Employee Advance atau PPD milik nama yang dicentang. Nilai yang dibayar mengikuti dokumen ini, menggantikan plafon PDO'),
			options: []
		});
	}

	let tipe_dialog = new frappe.ui.Dialog({
		title: __('Select Tipe PDO'),
		fields: fields,
		primary_action_label: __('Create Realisasi'),
		primary_action: function (values) {
			let nama_barang = [];
			let pengguna = [];
			let uang_muka = [];

			if (values.tipe_pdo == 'Kas') {
				if (!kas_pdo_type.length) {
					frappe.msgprint(__('Semua nama barang di List Kas sudah direalisasi'));
					return;
				}

				if (!values.pdo_type) {
					frappe.msgprint(__('Pilih PDO Type dulu'));
					return;
				}

				nama_barang = tipe_dialog.get_value('nama_barang') || [];

				if (!nama_barang.length) {
					frappe.msgprint(__('Pilih minimal satu Nama Barang'));
					return;
				}
			}

			if (values.tipe_pdo == 'Bahan Bakar') {
				if (!bahan_bakar_pengguna.length) {
					frappe.msgprint(__('Tidak ada pengguna di List Bahan Bakar'));
					return;
				}

				pengguna = tipe_dialog.get_value('pengguna') || [];

				if (!pengguna.length) {
					frappe.msgprint(__('Pilih minimal satu Pengguna'));
					return;
				}
			}

			if (values.tipe_pdo == 'Perjalanan Dinas') {
				// Nama boleh dikosongkan: itu jalur lama yang menarik seluruh baris
				// List Perjalanan Dinas sekaligus.
				pengguna = tipe_dialog.get_value('pengguna_pd') || [];
				uang_muka = pengguna.length ? (tipe_dialog.get_value('uang_muka') || []) : [];
			}

			tipe_dialog.hide();

			let args = {
				source_name: selected_name,
				tipe_pdo: values.tipe_pdo,
				pdo_type: values.tipe_pdo == 'Kas' ? values.pdo_type : null,
				nama_barang: values.tipe_pdo == 'Kas' ? nama_barang : null,
				pengguna: pengguna.length ? pengguna : null,
				uang_muka: uang_muka.length ? uang_muka : null
			};

			// Kalau PE sudah tersimpan, isi langsung — jangan buat PE baru
			if (!frm.doc.__islocal) {
				isi_baris_realisasi(frm, selected_name, Object.assign({ payment_entry: frm.doc.name }, args));
				return;
			}

			frappe.call({
				method: 'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.create_payment_voucher_alokasi',
				args: args,
				freeze: true,
				freeze_message: __('Creating Realisasi PDO...'),
				callback: function (r) {
					if (r.message) {
						var doc = r.message;
						pertahankan_unit_mode_of_payment(frm, doc);
						frappe.model.sync(doc);
						frappe.set_route('Form', 'Payment Entry', doc.name);
					}
				}
			});
		}
	});

	tipe_dialog.show();
}

// Nama PE kalau sudah tersimpan. Barisnya sendiri akan diganti, jadi server tidak
// boleh menghitungnya sebagai bagian List Kas yang sudah terbayar.
function pe_tersimpan(frm) {
	return frm.doc.__islocal ? null : frm.doc.name;
}

// Kembaran muat_uang_muka() di form PDO: uang muka baru bisa dicari setelah namanya
// dicentang, karena dokumennya dicocokkan lewat Employee milik nama tersebut.
// Jenis di List Kas baru dimunculkan setelah PDO Type dipilih: Jenis yang sama bisa
// dipakai beberapa PDO Type, jadi tanpa saringan ini centangannya ambigu.
function muat_kas_nama_barang_pdo(selected_name, tipe_dialog, payment_entry) {
	let field = tipe_dialog.fields_dict.nama_barang;
	if (!field) return;

	let pdo_type = tipe_dialog.get_value('pdo_type');

	let selesai = function (opsi) {
		field.df.options = (opsi || []).map(function (item) {
			return { label: item.label, value: item.value, checked: 0 };
		});
		field.refresh();
	};

	if (!pdo_type) {
		selesai([]);
		return;
	}

	frappe.xcall(
		'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.get_kas_nama_barang',
		{ source_name: selected_name, pdo_type: pdo_type, payment_entry: payment_entry }
	).then(selesai);
}

function muat_uang_muka_pdo(selected_name, tipe_dialog) {
	let field = tipe_dialog.fields_dict.uang_muka;
	if (!field) return;

	let pengguna = tipe_dialog.get_value('pengguna_pd') || [];

	let selesai = function (opsi) {
		field.df.options = (opsi || []).map(function (item) {
			return { label: item.label, value: item.value, checked: 0 };
		});
		field.refresh();
	};

	if (!pengguna.length) {
		selesai([]);
		return;
	}

	frappe.xcall(
		'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.get_uang_muka_pengguna',
		{ source_name: selected_name, pengguna: pengguna }
	).then(selesai);
}

function isi_baris_realisasi(frm, selected_name, args) {
	// Barisnya dibangun di server, sama seperti tombol Realisasi di PDO. Dulu
	// bagian ini menyusun sendiri dari pdo[table_name] dan karena itu melewatkan
	// revised_total, akun dari Expense Claim Type, dan penjagaan realisasi ganda.
	frappe.call({
		method: 'sth.finance_sth.doctype.permintaan_dana_operasional.permintaan_dana_operasional.get_baris_realisasi',
		args: args,
		freeze: true,
		freeze_message: __('Mengambil baris realisasi...'),
		callback: function (r) {
			if (!r.message) return;

			frm.clear_table('payment_voucher_kas_pdo');

			(r.message.rows || []).forEach(row => {
				frm.add_child('payment_voucher_kas_pdo', row);
			});

			frm.refresh_field('payment_voucher_kas_pdo');
			frm.set_value('permintaan_dana_operasional', selected_name);

			// Realisasi PDO selalu dibayar tunai. Mode of Payment-nya ditentukan di
			// server dari type Cash, sama seperti PE yang dibuat dari tombol Realisasi
			// di PDO (create_payment_voucher_alokasi), jadi namanya tidak dipatok "Kas".
			// Mode of Payment yang sudah diisi tidak diganti saat PDO dipilih.
			if (r.message.mode_of_payment && !frm.doc.mode_of_payment) {
				frm.set_value('mode_of_payment', r.message.mode_of_payment);
			}

			if (r.message.note) {
				frm.set_value('note', r.message.note);
			}

			// Dibayar sebesar yang ditarik, bukan seluruh outstanding tipe itu —
			// kalau cuma sebagian barang yang dicentang, sisanya belum dibayar.
			frm.set_value('paid_amount', flt(r.message.total));
			frm.set_value('received_amount', flt(r.message.total));
			muat_total_sudah_realisasi(frm);
		}
	});
}

// Unit dan Mode of Payment yang sudah diisi di form tidak berubah saat PDO dipilih.
// PE dari PDO dibuat ulang di server (create_payment_voucher, _kebun, _alokasi)
// dengan unit dan Mode of Payment bawaannya, jadi isian form ditulis kembali ke
// dokumen baru sebelum dibuka. Kalau server tidak memasang Paid From (PV PDO unit
// non-HO), akunnya dipasang dari unit + Mode of Payment ini begitu form terbuka,
// sama seperti waktu keduanya diisi tangan.
function pertahankan_unit_mode_of_payment(frm, doc) {
	let diganti = false;

	['unit', 'mode_of_payment'].forEach((field) => {
		if (frm.doc[field] && doc[field] !== frm.doc[field]) {
			doc[field] = frm.doc[field];
			diganti = true;
		}
	});

	if (diganti && !doc.paid_from) {
		doc.__pasang_akun_unit_mop = 1;
	}
}

function sum_payment_voucher_kas_pdo(frm) {
	let sum = (frm.doc.payment_voucher_kas_pdo || [])
		.reduce((s, r) => s + flt(r.total), 0);
	frm.set_value("paid_amount", sum);
	frm.set_value("received_amount", sum);
}

// Total PV lain yang sudah tersubmit untuk PDO + Tipe PDO + Item Barang yang sama
// dengan baris di PV ini. Disimpan juga di server saat validate; di sini supaya
// angkanya sudah terlihat sebelum disimpan.
function muat_total_sudah_realisasi(frm) {
	if (frm.doc.docstatus !== 0 || !frm.fields_dict.total_sudah_realisasi) return;

	if (frm.doc.tipe_transfer !== 'Realisasi PDO') {
		if (flt(frm.doc.total_sudah_realisasi)) frm.set_value('total_sudah_realisasi', 0);
		if (flt(frm.doc.total_plafon_pdo)) frm.set_value('total_plafon_pdo', 0);
		return;
	}

	let rows = (frm.doc.payment_voucher_kas_pdo || [])
		.filter(r => r.no_pdo && r.tipe_pdo)
		.map(r => ({ no_pdo: r.no_pdo, tipe_pdo: r.tipe_pdo, item_barang: r.item_barang || null }));

	frappe.xcall('sth.custom.payment_entry.get_total_sudah_realisasi', {
		rows: rows,
		payment_entry: frm.doc.__islocal ? null : frm.doc.name
	}).then(total => {
		if (flt(total) !== flt(frm.doc.total_sudah_realisasi)) {
			frm.set_value('total_sudah_realisasi', flt(total));
		}
	});

	muat_total_plafon_pdo(frm, rows);
}

// Total plafon di PDO untuk PDO + Tipe PDO + Item Barang yang sama dengan baris
// di PV ini, pasangan dari Total Sudah Direalisasi.
function muat_total_plafon_pdo(frm, rows) {
	if (!frm.fields_dict.total_plafon_pdo) return;

	frappe.xcall('sth.custom.payment_entry.get_total_plafon_pdo', { rows: rows }).then(total => {
		if (flt(total) !== flt(frm.doc.total_plafon_pdo)) {
			frm.set_value('total_plafon_pdo', flt(total));
		}
	});
}

frappe.ui.form.on("Payment Voucher Kas PDO", {
	total(frm, cdt, cdn) {
		sum_payment_voucher_kas_pdo(frm);
	},
	no_pdo(frm) {
		muat_total_sudah_realisasi(frm);
	},
	tipe_pdo(frm) {
		muat_total_sudah_realisasi(frm);
	},
	item_barang(frm) {
		muat_total_sudah_realisasi(frm);
	},
	payment_voucher_kas_pdo_remove(frm) {
		sum_payment_voucher_kas_pdo(frm);
		muat_total_sudah_realisasi(frm);
	}
});

// PPN atas paid_amount lewat tombol Atur PPN. User memilih Tax Rate PPN dan
// Include/Exclude, lalu PPN-nya jadi satu baris taxes (Advance Taxes and Charges)
// On Paid Amount ke akun PPN Tax Rate itu (Masukan untuk Pay, Keluaran untuk Receive).
// Barisnya selalu included_in_paid_amount, supaya paid_amount = uang yang benar-benar
// ditransfer: Include memecah paid_amount jadi DPP + PPN, Exclude menaikkan paid_amount
// jadi DPP + PPN. Bagian party (alokasi + unallocated) adalah DPP-nya, sehingga
// difference_amount 0.
//
// Dialog hanya dibuka dari tombol, tidak otomatis saat paid_amount diketik.
// Pembayaran Sales/Purchase Invoice dilewati karena PPN-nya sudah dijurnal di invoice.
frappe.ui.form.on("Payment Entry", {
	refresh(frm) {
		atur_tombol_ppn_paid_amount(frm);
		muat_total_sudah_realisasi(frm);
	},

	tipe_transfer(frm) {
		muat_total_sudah_realisasi(frm);
	},

	paid_amount(frm) {
		atur_tombol_ppn_paid_amount(frm);
	},

	payment_type(frm) {
		atur_tombol_ppn_paid_amount(frm);
	},

	// Form ERPNext menambahkan seluruh taxes ke difference_amount, sedangkan server
	// mengurangkan taxes yang included_in_paid_amount. Untuk Pay dengan PPN, form jadi
	// menunjukkan selisih sebesar PPN padahal di server 0, jadi disamakan dengan server.
	set_difference_amount(frm) {
		if (!(frm.doc.taxes || []).length) return;

		const kurs = frm.doc.payment_type === "Receive" ? frm.doc.source_exchange_rate : frm.doc.target_exchange_rate;
		const party = flt(frm.doc.base_total_allocated_amount) + flt(frm.doc.unallocated_amount) * flt(kurs);
		const pajak = ppn_termasuk_paid_amount(frm);

		let selisih;
		if (frm.doc.payment_type === "Receive") {
			selisih = party - flt(frm.doc.base_received_amount) + pajak;
		} else if (frm.doc.payment_type === "Pay") {
			selisih = flt(frm.doc.base_paid_amount) - party - pajak;
		} else {
			selisih = flt(frm.doc.base_paid_amount) - flt(frm.doc.base_received_amount) - pajak;
		}

		const potongan = (frm.doc.deductions || []).reduce((n, d) => n + flt(d.amount), 0);
		return frm.set_value("difference_amount", flt(selisih - potongan, precision("difference_amount")));
	},
});

function ppn_termasuk_paid_amount(frm) {
	return (frm.doc.taxes || []).reduce((n, t) => {
		if (!t.included_in_paid_amount) return n;
		return n + (t.add_deduct_tax === "Deduct" ? -1 : 1) * flt(t.base_tax_amount);
	}, 0);
}

function bisa_ppn_paid_amount(frm) {
	if (frm.doc.docstatus !== 0 || !flt(frm.doc.paid_amount)) return false;
	if (!["Pay", "Receive"].includes(frm.doc.payment_type)) return false;

	return !(frm.doc.references || []).some(r =>
		["Sales Invoice", "Purchase Invoice"].includes(r.reference_doctype)
	);
}

function atur_tombol_ppn_paid_amount(frm) {
	frm.remove_custom_button(__("Atur PPN"));
	if (!bisa_ppn_paid_amount(frm)) return;

	frm.add_custom_button(__("Atur PPN"), () => tanya_ppn_paid_amount(frm));
}

// Baris PPN dari dialog menyimpan Tax Rate dan jenisnya di description, supaya
// dialog yang dibuka ulang (juga sesudah reload) terisi pilihan sebelumnya.
function ppn_paid_amount_terpasang(frm) {
	const row = (frm.doc.taxes || []).find(r =>
		(r.description || "").startsWith(PPN_PAID_AMOUNT_MARKER)
	);
	if (!row) return null;

	const m = row.description.match(/\((Include|Exclude), (.+)\)$/) || [];
	return { jenis_ppn: m[1], tax_rate: m[2] };
}

// Nilai yang diisi user sebelum PPN: Exclude yang terpasang sudah menaikkan
// paid_amount, jadi dasarnya paid_amount dikurangi PPN. Bukan paid_amount_after_tax,
// karena server mengisinya ulang dengan paid_amount saat disimpan.
function dasar_ppn_paid_amount(frm) {
	const terpasang = ppn_paid_amount_terpasang(frm);
	if (terpasang && terpasang.jenis_ppn === "Exclude") {
		return flt(flt(frm.doc.paid_amount) - ppn_termasuk_paid_amount(frm), precision("paid_amount"));
	}
	return flt(frm.doc.paid_amount);
}

function tanya_ppn_paid_amount(frm) {
	const terakhir = ppn_paid_amount_terpasang(frm) || frm._ppn_paid_amount || {};
	const dasar = dasar_ppn_paid_amount(frm);

	const dialog = new frappe.ui.Dialog({
		title: __("Atur PPN atas {0}", [format_currency(dasar, frm.doc.paid_from_account_currency)]),
		fields: [
			{
				fieldname: "tax_rate",
				fieldtype: "Link",
				label: __("Tax Rate PPN"),
				options: "Tax Rate",
				reqd: 1,
				default: terakhir.tax_rate,
				get_query: () => ({ filters: { type: "PPN", is_group: 0 } }),
			},
			{
				fieldname: "jenis_ppn",
				fieldtype: "Select",
				label: __("Jenis PPN"),
				options: "Include\nExclude",
				reqd: 1,
				default: terakhir.jenis_ppn || "Include",
				description: __("Include: nilai sudah termasuk PPN. Exclude: PPN ditambahkan ke paid amount."),
			},
		],
		primary_action_label: __("Terapkan"),
		primary_action: async (values) => {
			dialog.hide();
			frm._ppn_paid_amount = values;
			await terapkan_ppn_paid_amount(frm, dasar, values.tax_rate, values.jenis_ppn);
		},
		secondary_action_label: __("Tanpa PPN"),
		secondary_action: async () => {
			dialog.hide();
			const tax_rate = dialog.get_value("tax_rate");
			const akun = tax_rate ? (await akun_ppn_tax_rate(frm, tax_rate)).akun : null;
			hapus_ppn_paid_amount(frm, akun);
			await set_paid_amount_ppn(frm, dasar);
		},
	});

	dialog.show();
}

async function akun_ppn_tax_rate(frm, tax_rate) {
	const tipe = frm.doc.payment_type === "Pay" ? "Masukan" : "Keluaran";
	const tr = await frappe.db.get_doc("Tax Rate", tax_rate);
	const akun = ((tr.tax_rate_account || []).find(r =>
		r.company === frm.doc.company && r.tipe === tipe
	) || {}).account;

	return { tipe, rate: flt(tr.rate), akun };
}

async function terapkan_ppn_paid_amount(frm, dasar, tax_rate, jenis_ppn) {
	const [{ tipe, rate, akun }, company] = await Promise.all([
		akun_ppn_tax_rate(frm, tax_rate),
		frappe.db.get_value("Company", frm.doc.company, "cost_center"),
	]);

	if (!akun) {
		frappe.msgprint(__("Tax Rate {0} belum punya akun PPN {1} untuk company {2}.",
			[tax_rate, tipe, frm.doc.company]));
		return;
	}

	// Satu baris PPN saja: baris dari dialog sebelumnya dan baris lain ke akun PPN
	// yang sama (misalnya dari template yang terpasang berulang) dibuang dulu.
	hapus_ppn_paid_amount(frm, akun);

	frm.add_child("taxes", {
		add_deduct_tax: "Add",
		charge_type: "On Paid Amount",
		account_head: akun,
		rate: rate,
		included_in_paid_amount: 1,
		cost_center: frm.doc.cost_center || (company.message && company.message.cost_center),
		currency: frappe.get_doc(":Company", frm.doc.company).default_currency,
		description: `${PPN_PAID_AMOUNT_MARKER} (${jenis_ppn}, ${tax_rate})`,
	});

	// Exclude: DPP-nya nilai dasar, paid_amount naik sebesar PPN. Pembulatan ini
	// kembali tepat ke DPP saat ERPNext membaginya lagi dengan (1 + rate).
	const total = jenis_ppn === "Exclude"
		? flt(dasar * (1 + rate / 100), precision("paid_amount"))
		: dasar;
	await set_paid_amount_ppn(frm, total);

	const row = frm.doc.taxes[frm.doc.taxes.length - 1];
	frappe.show_alert({
		message: __("PPN {0}% {1}: DPP {2}, PPN {3}", [
			rate, jenis_ppn,
			format_currency(frm.doc.paid_amount_after_tax), format_currency(row.base_tax_amount),
		]),
		indicator: "green",
	});
}

// Isi paid_amount lalu hitung ulang PPN dan alokasinya. Receive mengalokasikan ulang
// referensi lewat server saat paid_amount berubah, jadi ditunggu dulu.
async function set_paid_amount_ppn(frm, nilai) {
	if (flt(frm.doc.paid_amount) !== flt(nilai)) {
		await frm.set_value("paid_amount", nilai);
		await frappe.after_ajax();
	}

	frm.events.apply_taxes && frm.events.apply_taxes(frm);
	pas_alokasi_ke_dpp(frm);
	frm.refresh_fields();
}

// Alokasi referensi tidak boleh melebihi DPP: PPN sudah jatuh ke akun PPN, jadi yang
// ke party hanya paid_amount dikurangi PPN dan deductions. Kelebihannya dipotong dari
// baris paling bawah; sisa kurangnya (pembulatan) masuk unallocated.
function pas_alokasi_ke_dpp(frm) {
	const potongan = (frm.doc.deductions || []).reduce((n, d) => n + flt(d.amount), 0);
	const dibayar = frm.doc.payment_type === "Receive" ? frm.doc.received_amount : frm.doc.paid_amount;
	const dpp = flt(dibayar) - ppn_termasuk_paid_amount(frm) - potongan;

	let lebih = (frm.doc.references || []).reduce((n, r) => n + flt(r.allocated_amount), 0) - dpp;
	const presisi = precision("paid_amount");

	for (const r of [...(frm.doc.references || [])].reverse()) {
		if (flt(lebih, presisi) <= 0) break;
		const kurang = Math.min(flt(r.allocated_amount), lebih);
		r.allocated_amount = flt(flt(r.allocated_amount) - kurang, presisi);
		lebih -= kurang;
	}

	frm.events.set_total_allocated_amount
		? frm.events.set_total_allocated_amount(frm)
		: frm.events.set_unallocated_amount && frm.events.set_unallocated_amount(frm);
}

const PPN_PAID_AMOUNT_MARKER = "Atur PPN";

// Buang baris PPN dari dialog dan baris ke akun PPN yang sama. row_id baris
// On Previous Row yang tersisa dipetakan ulang ke idx barunya, karena idx bergeser.
function hapus_ppn_paid_amount(frm, akun) {
	const taxes = frm.doc.taxes || [];
	const dibuang = r => (r.description || "").startsWith(PPN_PAID_AMOUNT_MARKER)
		|| (akun && r.account_head === akun);

	const sisa = taxes.filter(r => !dibuang(r));
	if (sisa.length === taxes.length) return;

	const idx_baru = {};
	sisa.forEach((r, i) => { idx_baru[r.idx] = i + 1; });
	sisa.forEach((r, i) => {
		r.idx = i + 1;
		if (r.row_id && idx_baru[r.row_id]) r.row_id = String(idx_baru[r.row_id]);
	});

	frm.doc.taxes = sisa;
	frm.dirty();
}
