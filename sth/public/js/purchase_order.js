// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt


erpnext.utils.update_progress_received = function (opts) {
	const frm = opts.frm;
	const child_meta = frappe.get_meta(opts.child_doctype);
	const benchmark_fieldname = frm.doc.__onload.progress_benchmark || "item_code"
	const benchmark_field = child_meta.fields.find((f) => f.fieldname == benchmark_fieldname)
	const get_precision = (fieldname) => child_meta.fields.find((f) => f.fieldname == fieldname).precision;

	this.data = frm.doc[opts.child_docname].map((d) => {
		return {
			docname: d.name,
			name: d.name,
			[benchmark_fieldname]: d[benchmark_fieldname],
			qty: d.qty,
			uom: d.uom,
			rate: d.rate,
			progress_received: d.progress_received
		};
	});

	const fields = [
		{
			fieldtype: "Data",
			fieldname: "docname",
			read_only: 1,
			hidden: 1,
		},
		{
			fieldtype: benchmark_field.fieldtype,
			fieldname: benchmark_field.fieldname,
			options: benchmark_field.options,
			in_list_view: 1,
			read_only: 1,
			disabled: 0,
			columns: 5,
			label: __(benchmark_field.label)
		},
		{
			fieldtype: "Float",
			fieldname: "qty",
			in_list_view: 1,
			read_only: 1,
			columns: 1,
			label: __("Qty"),
		},
		{
			fieldtype: "Link",
			fieldname: "uom",
			options: "UOM",
			in_list_view: 1,
			read_only: 1,
			columns: 1,
			label: __("UOM"),
		},
		{
			fieldtype: "Currency",
			fieldname: "rate",
			options: "currency",
			default: 0,
			read_only: 1,
			in_list_view: 1,
			label: __("Rate"),
			precision: get_precision("rate"),
		},
		{
			fieldtype: "Float",
			fieldname: "progress_received",
			default: 0,
			read_only: 0,
			in_list_view: 1,
			columns: 1,
			label: __("Progress"),
			precision: get_precision("progress_received"),
		},
	];

	let dialog = new frappe.ui.Dialog({
		title: __("Update Progress"),
		size: "extra-large",
		fields: [
			{
				fieldname: "trans_items",
				fieldtype: "Table",
				label: "Items",
				cannot_add_rows: true,
				cannot_delete_rows: true,
				in_place_edit: false,
				reqd: 1,
				data: this.data,
				get_data: () => {
					return this.data;
				},
				fields: fields,
			},
		],
		primary_action: function () {
			frappe.call({
				method: "sth.buying_sth.custom.purchase_order.update_progress_item",
				freeze: true,
				args: {
					parent_doctype: frm.doc.doctype,
					trans_items: this.get_values()["trans_items"],
					parent_doctype_name: frm.doc.name,
					child_docname: opts.child_docname,
				},
				callback: function () {
					frm.reload_doc();
				},
			});
			this.hide();
			refresh_field("items");
		},
		primary_action_label: __("Update"),
	});

	dialog.show();
};


erpnext.buying.PurchaseOrderControllerCustom = class PurchaseOrderController extends (
	erpnext.buying.BuyingController
) {
	setup() {
		this.frm.custom_make_buttons = {
			"Purchase Receipt": "Purchase Receipt",
			"Purchase Invoice": "Purchase Invoice",
			"Payment Entry": "Payment",
			"Subcontracting Order": "Subcontracting Order",
			"Stock Entry": "Material to Supplier",
		};

		super.setup();
	}

	get_method_for_payment() {
		// Kalau Accounts Settings memilih pembayaran lewat Journal Entry, biarkan
		// jalur bawaannya - akun uang muka tidak berlaku di sana.
		if (this.frm.doc.__onload && this.frm.doc.__onload.make_payment_via_journal_entry) {
			return super.get_method_for_payment();
		}

		// Pembayaran terhadap PO masuk ke akun Uang Muka per jenis PO dari
		// Procurement Settings, bukan hutang usaha supplier yang dipasang
		// get_payment_entry bawaan ERPNext.
		return "sth.buying_sth.custom.purchase_order.get_payment_entry_uang_muka";
	}

	refresh(doc, cdt, cdn) {
		var me = this;
		super.refresh();
		var allow_receipt = false;
		var is_drop_ship = false;

		for (var i in cur_frm.doc.items) {
			var item = cur_frm.doc.items[i];
			if (item.delivered_by_supplier !== 1) {
				allow_receipt = true;
			} else {
				is_drop_ship = true;
			}

			if (is_drop_ship && allow_receipt) {
				break;
			}
		}

		this.frm.set_df_property("drop_ship", "hidden", !is_drop_ship);

		if (doc.docstatus == 1) {
			this.frm.fields_dict.items_section.wrapper.addClass("hide-border");
			if (!this.frm.doc.set_warehouse) {
				this.frm.fields_dict.items_section.wrapper.removeClass("hide-border");
			}

			if (!["Closed", "Delivered"].includes(doc.status)) {
				if (
					this.frm.doc.status !== "Closed" &&
					flt(this.frm.doc.per_received) < 100 &&
					flt(this.frm.doc.per_billed) < 100
				) {
					if (!this.frm.doc.__onload || this.frm.doc.__onload.can_update_items) {
						this.frm.add_custom_button(__("Update Items"), () => {
							erpnext.utils.update_child_items({
								frm: this.frm,
								child_docname: "items",
								child_doctype: "Purchase Order Detail",
								cannot_add_row: false,
							});
						});
					}
				}
				if (this.frm.has_perm("submit")) {
					if (flt(doc.per_billed) < 100 || flt(doc.per_received) < 100) {
						if (doc.status != "On Hold") {
							this.frm.add_custom_button(
								__("Hold"),
								() => this.hold_purchase_order(),
								__("Status")
							);
						} else {
							this.frm.add_custom_button(
								__("Resume"),
								() => this.unhold_purchase_order(),
								__("Status")
							);
						}
						this.frm.add_custom_button(
							__("Closes"),
							() => this.close_purchase_order(),
							__("Status")
						);
					}
				}

				if (is_drop_ship && doc.status != "Delivered") {
					this.frm.add_custom_button(
						__("Delivered"),
						this.delivered_by_supplier.bind(this),
						__("Status")
					);

					this.frm.page.set_inner_btn_group_as_primary(__("Status"));
				}
			} else if (["Closed", "Delivered"].includes(doc.status)) {
				if (this.frm.has_perm("submit")) {
					this.frm.add_custom_button(
						__("Re-open"),
						() => this.unclose_purchase_order(),
						__("Status")
					);
				}
			}
			if (doc.status != "Closed") {
				if (doc.status != "On Hold") {
					if (flt(doc.per_received) < 100 && allow_receipt) {
						this.frm.add_custom_button(
							__("Purchase Receipt"),
							this.make_purchase_receipt,
							__("Create")
						);
						if (doc.is_subcontracted) {
							if (doc.is_old_subcontracting_flow) {
								if (me.has_unsupplied_items()) {
									cur_frm.add_custom_button(
										__("Material to Supplier"),
										function () {
											me.make_stock_entry();
										},
										__("Transfer")
									);
								}
							} else {
								if (!doc.items.every((item) => item.qty == item.subcontracted_quantity)) {
									this.frm.add_custom_button(
										__("Subcontracting Order"),
										() => {
											me.make_subcontracting_order();
										},
										__("Create")
									);
								}
							}
						}
					}
					if (flt(doc.per_billed) < 100)
						this.frm.add_custom_button(
							__("Purchase Invoice"),
							this.make_purchase_invoice,
							__("Create")
						);

					if (flt(doc.per_billed) < 100 && doc.status != "Delivered") {
						this.frm.add_custom_button(
							__("Payment"),
							() => this.make_payment_entry(),
							__("Create")
						);
					}

					if (flt(doc.per_billed) < 100) {
						this.frm.add_custom_button(
							__("Payment Request"),
							function () {
								me.make_payment_request();
							},
							__("Create")
						);
					}

					if (doc.docstatus === 1 && !doc.inter_company_order_reference) {
						let me = this;
						let internal = me.frm.doc.is_internal_supplier;
						if (internal) {
							let button_label =
								me.frm.doc.company === me.frm.doc.represents_company
									? "Internal Sales Order"
									: "Inter Company Sales Order";

							me.frm.add_custom_button(
								button_label,
								function () {
									me.make_inter_company_order(me.frm);
								},
								__("Create")
							);
						}
					}
				}

				cur_frm.page.set_inner_btn_group_as_primary(__("Create"));
			}
		} else if (doc.docstatus === 0) {
			cur_frm.cscript.add_from_mappers();
		}
	}

	get_items_from_open_material_requests() {
		erpnext.utils.map_current_doc({
			method: "erpnext.stock.doctype.material_request.material_request.make_purchase_order_based_on_supplier",
			args: {
				supplier: this.frm.doc.supplier,
			},
			source_doctype: "Material Request",
			source_name: this.frm.doc.supplier,
			target: this.frm,
			setters: {
				company: this.frm.doc.company,
			},
			get_query_filters: {
				docstatus: ["!=", 2],
				supplier: this.frm.doc.supplier,
			},
			get_query_method:
				"erpnext.stock.doctype.material_request.material_request.get_material_requests_based_on_supplier",
		});
	}

	validate() {
		set_schedule_date(this.frm);
		calculate_sub_total(this.frm)
	}

	has_unsupplied_items() {
		return this.frm.doc["supplied_items"].some((item) => item.required_qty > item.supplied_qty);
	}

	make_stock_entry() {
		frappe.call({
			method: "erpnext.controllers.subcontracting_controller.make_rm_stock_entry",
			args: {
				subcontract_order: cur_frm.doc.name,
				order_doctype: cur_frm.doc.doctype,
			},
			callback: function (r) {
				var doclist = frappe.model.sync(r.message);
				frappe.set_route("Form", doclist[0].doctype, doclist[0].name);
			},
		});
	}

	make_inter_company_order(frm) {
		frappe.model.open_mapped_doc({
			method: "erpnext.buying.doctype.purchase_order.purchase_order.make_inter_company_sales_order",
			frm: frm,
		});
	}

	make_purchase_receipt() {
		frappe.model.open_mapped_doc({
			method: "erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_receipt",
			frm: cur_frm,
			freeze_message: __("Creating Purchase Receipt ..."),
		});
	}

	make_purchase_invoice() {
		frappe.model.open_mapped_doc({
			method: "erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_invoice",
			frm: cur_frm,
		});
	}

	make_subcontracting_order() {
		frappe.model.open_mapped_doc({
			method: "erpnext.buying.doctype.purchase_order.purchase_order.make_subcontracting_order",
			frm: cur_frm,
			freeze_message: __("Creating Subcontracting Order ..."),
		});
	}

	add_from_mappers() {
		var me = this;
		this.frm.add_custom_button(
			__("Material Request"),
			function () {
				erpnext.utils.map_current_doc({
					method: "erpnext.stock.doctype.material_request.material_request.make_purchase_order",
					source_doctype: "Material Request",
					target: me.frm,
					setters: {
						schedule_date: undefined,
					},
					get_query_filters: {
						material_request_type: "Purchase",
						docstatus: 1,
						status: ["!=", "Stopped"],
						per_ordered: ["<", 100],
						company: me.frm.doc.company,
					},
					allow_child_item_selection: true,
					child_fieldname: "items",
					child_columns: ["item_code", "qty", "ordered_qty"],
				});
			},
			__("Get Items From")
		);

		this.frm.add_custom_button(
			__("Supplier Quotation"),
			function () {
				erpnext.utils.map_current_doc({
					method: "erpnext.buying.doctype.supplier_quotation.supplier_quotation.make_purchase_order",
					source_doctype: "Supplier Quotation",
					target: me.frm,
					setters: {
						supplier: me.frm.doc.supplier,
						valid_till: undefined,
					},
					get_query_filters: {
						docstatus: 1,
						status: ["not in", ["Stopped", "Expired"]],
					},
				});
			},
			__("Get Items From")
		);

		this.frm.add_custom_button(
			__("Update Rate as per Last Purchase"),
			function () {
				frappe.call({
					method: "get_last_purchase_rate",
					doc: me.frm.doc,
					callback: function (r, rt) {
						me.frm.dirty();
						me.frm.cscript.calculate_taxes_and_totals();
					},
				});
			},
			__("Tools")
		);

		this.frm.add_custom_button(
			__("Link to Material Request"),
			function () {
				var my_items = [];
				for (var i in me.frm.doc.items) {
					if (!me.frm.doc.items[i].material_request) {
						my_items.push(me.frm.doc.items[i].item_code);
					}
				}
				frappe.call({
					method: "erpnext.buying.utils.get_linked_material_requests",
					args: {
						items: my_items,
					},
					callback: function (r) {
						if (r.exc) return;

						var i = 0;
						var item_length = me.frm.doc.items.length;
						while (i < item_length) {
							var qty = me.frm.doc.items[i].qty;
							(r.message[0] || []).forEach(function (d) {
								if (
									d.qty > 0 &&
									qty > 0 &&
									me.frm.doc.items[i].item_code == d.item_code &&
									!me.frm.doc.items[i].material_request_item
								) {
									me.frm.doc.items[i].material_request = d.mr_name;
									me.frm.doc.items[i].material_request_item = d.mr_item;
									var my_qty = Math.min(qty, d.qty);
									qty = qty - my_qty;
									d.qty = d.qty - my_qty;
									me.frm.doc.items[i].stock_qty =
										my_qty * me.frm.doc.items[i].conversion_factor;
									me.frm.doc.items[i].qty = my_qty;

									frappe.msgprint(
										"Assigning " +
										d.mr_name +
										" to " +
										d.item_code +
										" (row " +
										me.frm.doc.items[i].idx +
										")"
									);
									if (qty > 0) {
										frappe.msgprint("Splitting " + qty + " units of " + d.item_code);
										var new_row = frappe.model.add_child(
											me.frm.doc,
											me.frm.doc.items[i].doctype,
											"items"
										);
										item_length++;

										for (var key in me.frm.doc.items[i]) {
											new_row[key] = me.frm.doc.items[i][key];
										}

										new_row.idx = item_length;
										new_row["stock_qty"] = new_row.conversion_factor * qty;
										new_row["qty"] = qty;
										new_row["material_request"] = "";
										new_row["material_request_item"] = "";
									}
								}
							});
							i++;
						}
						refresh_field("items");
					},
				});
			},
			__("Tools")
		);
	}

	tc_name() {
		this.get_terms();
	}

	items_add(doc, cdt, cdn) {
		var row = frappe.get_doc(cdt, cdn);
		if (doc.schedule_date) {
			row.schedule_date = doc.schedule_date;
			refresh_field("schedule_date", cdn, "items");
		} else {
			this.frm.script_manager.copy_from_first_row("items", row, ["schedule_date"]);
		}
	}

	unhold_purchase_order() {
		cur_frm.cscript.update_status("Resume", "Draft");
	}

	hold_purchase_order() {
		var me = this;
		var d = new frappe.ui.Dialog({
			title: __("Reason for Hold"),
			fields: [
				{
					fieldname: "reason_for_hold",
					fieldtype: "Text",
					reqd: 1,
				},
			],
			primary_action: function () {
				var data = d.get_values();
				let reason_for_hold = "Reason for hold: " + data.reason_for_hold;

				frappe.call({
					method: "frappe.desk.form.utils.add_comment",
					args: {
						reference_doctype: me.frm.doctype,
						reference_name: me.frm.docname,
						content: __(reason_for_hold),
						comment_email: frappe.session.user,
						comment_by: frappe.session.user_fullname,
					},
					callback: function (r) {
						if (!r.exc) {
							me.update_status("Hold", "On Hold");
							d.hide();
						}
					},
				});
			},
		});
		d.show();
	}

	unclose_purchase_order() {
		cur_frm.cscript.update_status("Re-open", "Submitted");
	}

	close_purchase_order() {
		frappe.call({
			method: 'sth.buying_sth.custom.purchase_order.check_uang_muka_payment_entry',
			args: {
				purchase_order: cur_frm.doc.name
			},
			callback: function (r) {
				if (r.message && r.message.has_payment_entry) {
					frappe.throw({
						title: __("Uang Muka PO"),
						message: __(
							"Purchase Order ini masih menyisakan uang muka {0} di supplier. Kembalikan dulu lewat tombol <b>Uang Muka</b> sebelum PO ditutup.",
							[format_currency(r.message.sisa, cur_frm.doc.currency)]
						),
					})
				} else {
					cur_frm.cscript.update_status("Close", "Closed");
				}
			}
		});
	}

	delivered_by_supplier() {
		cur_frm.cscript.update_status("Deliver", "Delivered");
	}

	items_on_form_rendered() {
		set_schedule_date(this.frm);
	}

	schedule_date() {
		set_schedule_date(this.frm);
	}
};

extend_cscript(cur_frm.cscript, new erpnext.buying.PurchaseOrderControllerCustom({ frm: cur_frm }));


frappe.ui.form.on("Purchase Order", {
	setup(frm) {
		sembunyikan_supplier_name(frm)
		sth.form.setup_fieldname_select(frm, "items")
		frm.set_query("lokasi_pengiriman", function (doc) {
			return {
				filters: {
					company: doc.company
				}
			}
		})

		frm.set_query("type", "pph_lainnya", function (doc) {
			return {
				filters: {
					name: ["like", "%PPh%"]
				}
			}
		})

		frm.set_query("type", "ppn", function (doc) {
			return {
				filters: {
					name: ["like", "%PPN%"],
					is_group: 0
				}
			}
		})
	},

	refresh(frm) {
		frm.trigger('get_tax_template')
		frm.page.sidebar.hide()
		frm.set_query("purchase_type", () => {
			return {
				filters: {
					document_type: frm.doctype
				}
			}
		})

		frm.trigger("set_query_field")
		frm.trigger("tombol_uang_muka")
		sth.form.setup_column_table_items(frm, frm.doc.purchase_type, "Purchase Order Item")
		sth.form.toggle_pph_22(frm)
	},

	// Tombolnya baru dipasang sesudah rekapnya diambil, supaya PO yang tidak
	// pernah dibayar uang muka tidak kebagian menu yang isinya kosong.
	tombol_uang_muka(frm) {
		if (frm.doc.docstatus !== 1) return

		frappe.xcall("sth.buying_sth.custom.purchase_order.info_uang_muka_po", {
			purchase_order: frm.doc.name,
		}).then((rekap) => {
			if (!rekap || !(rekap.baris || []).length) return

			frm.add_custom_button(__("Uang Muka"), () => tampilkan_uang_muka(frm))
		})
	},

	onload_post_render(frm) {
		frm.page.inner_toolbar.find(`div[data-label="${encodeURIComponent('Get Items From')}"]`).remove()
	},

	purchase_type(frm) {
		sth.form.setup_column_table_items(frm, frm.doc.purchase_type, "Purchase Order Item")
	},

	set_query_field(frm) {
		if (frm.doc.docstatus == 1 && !["Closed", "Delivered"].includes(frm.doc.status)) {
			if (
				frm.doc.status !== "Closed" &&
				flt(frm.doc.per_received) < 100 &&
				flt(frm.doc.per_billed) < 100 &&
				frm.doc.__onload.check_progress
			) {
				frm.add_custom_button(__("Update Progress"), () => {
					erpnext.utils.update_progress_received({
						frm: frm,
						child_docname: "items",
						child_doctype: "Purchase Order Item",
					});
				});
			}
		}
	},

	validate(frm) {
		if (frm.doc.docstatus == 0) {
			sync_to_taxes(frm)
		}
	},

	supplier(frm) {
		if (!frm.doc.supplier) return
		frappe
			.xcall("sth.buying_sth.custom.purchase_order.get_supplier_identity", { supplier: frm.doc.supplier })
			.then((res) => {
				const fields = ["no_rekening", "alamat_supplier", "no_npwp", "alamat_npwp", "nama_npwp"]
				fields.forEach((field) => {
					frm.set_value(field, res[field])
				})
			})
	},

	company(frm) {
		frm.trigger('get_tax_template')
	},

	// akun Procurement Settings bisa berbeda per unit
	unit(frm) {
		frm.trigger('get_tax_template')
	},

	transaction_date(frm) {
		console.log("Oke");

		if (frm.doc.transaction_date) {
			frm.set_value('waktu_penyerahan', frappe.datetime.add_days(frm.doc.transaction_date, 7))
		}
	},

	waktu_penyerahan(frm) {
		const day = frm.doc.waktu_penyerahan ? frm.doc.waktu_penyerahan.split(' ')[0] : 0
		frm.set_value('accept_day', parseInt(day))
	},

	ppn_biaya_ongkos(frm) {
		frm.trigger('calculate_total_biaya_angkut')
	},

	is_ppn_ongkos(frm) {
		if (!frm.doc.is_ppn_ongkos) {
			frm.doc.ppn_biaya_ongkos = 0
		}
		frm.trigger('calculate_total_biaya_angkut')
	},

	biaya_ongkos(frm) {
		frm.trigger('calculate_total_biaya_angkut')
	},

	total_biaya_ongkos_angkut(frm) { sync_to_taxes(frm) },
	pph_22(frm) { sync_to_taxes(frm) },
	pbbkb(frm) { sync_to_taxes(frm) },
	cost(frm) { sync_to_taxes(frm) },

	is_pph_22(frm) {
		sth.form.enforce_pph_22(frm)

		if (!frm.doc.is_pph_22) frm.set_value('pph_22', 0)
	},

	items_remove(frm) {
		sth.form.toggle_pph_22(frm)
	},

	get_tax_template(frm) {
		frappe.provide('frappe.refererence.__ref_tax')
		// Cache akun dipakai bersama PO/SQ sepanjang sesi browser; kalau dibuat untuk
		// company lain, buang supaya tidak memasang akun company yang salah.
		const ref_lama = window.sth?.ref_tax?.reset_jika_beda_company(frm.doc.company, frm.doc.unit) || {}
		if (Object.keys(frappe.refererence.__ref_tax).length === 0 && frm.doc.docstatus == 0) {
			if (!frm.doc.company) return

			const company = frm.doc.company
			const unit = frm.doc.unit
			frappe.xcall("sth.custom.supplier_quotation.get_taxes_template", { "company": company, "unit": unit }).then((res) => {
				// jawaban untuk company yang sudah diganti lagi: abaikan
				if (company !== frm.doc.company || unit !== frm.doc.unit) return
				frappe.refererence.__ref_tax = {}
				frappe.refererence.__ref_tax_company = sth.ref_tax.kunci(company, unit)
				for (const row of res) {
					frappe.refererence.__ref_tax[row.type] = row
				}

				window.sth?.ref_tax?.ganti_akun_company(frm, ref_lama)

				// Tabel taxes cuma dibangun ulang untuk dokumen yang belum
				// tersimpan. sync_to_taxes memanggil frm.add_child dan
				// frappe.model.set_value, dan keduanya menandai form kotor —
				// frappe.model.add_child memang memanggil cur_frm.dirty()
				// sendiri. Akibatnya PO draft yang cuma dibuka langsung jadi
				// "Not Saved" padahal tidak ada yang disentuh.
				//
				// Yang tersimpan tidak perlu dibangun ulang: taxes-nya sudah ada
				// di dokumen, dan tiap perubahan PPN atau PPh tetap memanggil
				// sync_to_taxes lewat handler VAT Detail.
				if (frm.is_new()) {
					sync_to_taxes(frm)
				}
			})
		}
	},

	calculate_total_biaya_angkut(frm) {
		const ppn_biaya = frm.doc.ppn_biaya_ongkos
		const is_ppn = frm.doc.is_ppn_ongkos
		const biaya_ongkos = is_ppn ? (ppn_biaya / 100 * frm.doc.biaya_ongkos) + frm.doc.biaya_ongkos : frm.doc.biaya_ongkos
		frm.set_value("total_biaya_ongkos_angkut", biaya_ongkos)
	},

	calculate_total_pph_lainnya(frm) {
		let total = 0
		for (const row of frm.doc.pph_lainnya) {
			total += row.amount
		}
		frm.set_value("total_pph_lainnya", total)
	},

	calculate_total_ppn(frm) {
		let total = 0
		for (const row of frm.doc.ppn) {
			total += row.amount
		}
		frm.set_value("total_ppn", total)
	},

	set_value_dpp_and_taxes(frm) {
		frm.doc.dpp = frm.doc.net_total

		let total_ppn = 0
		let total_pph = 0
		let total_lainnya = 0
		for (const row of frm.doc.taxes) {
			if (row.tipe_pajak == "PPN") {
				total_ppn += row.tax_amount
			} else if (row.tipe_pajak == "PPH") {
				total_pph += row.tax_amount
			} else {
				total_lainnya += row.tax_amount
			}
		}

		frm.doc.ppn = total_ppn
		frm.doc.pph = total_pph
		frm.doc.biaya_lainnya = total_lainnya
		frm.refresh_fields()
	},
});


frappe.ui.form.on("Purchase Order Item", {
	item_code(frm) {
		sth.form.toggle_pph_22(frm)
	},

	item_name(frm) {
		sth.form.toggle_pph_22(frm)
	},
	qty(frm) {
		calculate_sub_total(frm)
	},
	rate(frm) {
		calculate_sub_total(frm)
	}
});


// Handler child table disimpan per child doctype, bukan per parent. VAT Detail
// juga dipakai Purchase Invoice, Supplier Quotation, BAPP dan Proposal, jadi
// begitu salah satunya dibuka handlernya ikut jalan di form ini (mis. set
// total_charges milik Purchase Invoice, atau baris taxes tanpa akun dari
// Supplier Quotation). Kembarannya ada di script doctype-doctype itu.
function hanya_untuk_doctype(doctypes, handlers) {
	doctypes = [].concat(doctypes)
	return Object.fromEntries(Object.entries(handlers).map(([event, handler]) => [
		event,
		function (frm, ...args) {
			if (doctypes.includes(frm.doctype)) return handler.call(this, frm, ...args)
		},
	]))
}

frappe.ui.form.on("VAT Detail", hanya_untuk_doctype("Purchase Order", {
	pph_lainnya_add(frm, dt, dn) {
		sync_to_taxes(frm)
	},

	ppn_add(frm, dt, dn) {
		sync_to_taxes(frm)
	},

	ph_lainnya_remove(frm, dt, dn) {
		sync_to_taxes(frm);
		frm.trigger('calculate_total_pph_lainnya')
		frm.trigger('calculate_total_ppn')
		frm.trigger('calculate_taxes_and_totals')
	},

	ppn_remove(frm, dt, dn) {
		sync_to_taxes(frm);
		frm.trigger('calculate_total_pph_lainnya')
		frm.trigger('calculate_total_ppn')
		frm.trigger('calculate_taxes_and_totals')
	},

	type(frm, dt, dn) {
		let row = locals[dt][dn]
		if (!frm.doc.company) {
			frappe.throw("Silahkan isi company lebih dahulu")
		}
		const tipe = row.parentfield == "ppn" ? "Masukan" : "PPh"
		frappe.xcall("sth.custom.supplier_quotation.get_account_tax_rate", { name: row.type, company: frm.doc.company, tipe: tipe }).then((res) => {
			frappe.model.set_value(dt, dn, "account", res)
			if (tipe == "PPh") {
				row.tax_type = "PPH"
			}
			else {
				row.tax_type = "PPN"
			}
			frm.refresh_field(row.parentfield)
			sync_to_taxes(frm)
		})
	},


	amount(frm, dt, dn) {
		let row = locals[dt][dn]
		if (!row.ref_child_doc || !row.ref_child_name) return
		frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "tax_amount", row.amount || 0)
		frm.trigger('calculate_total_pph_lainnya')
		frm.trigger('calculate_total_ppn')
		sync_to_taxes(frm)
	},

	percentage(frm, dt, dn) {
		let row = locals[dt][dn]
		const base = frm.doc.total || 0
		const amount = base * (row.percentage || 0) / 100

		frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "tax_amount", amount)
		frappe.model.set_value(dt, dn, "amount", amount)
		frm.trigger('calculate_total_pph_lainnya')
		frm.trigger('calculate_total_ppn')
		sync_to_taxes(frm)
	}
}));


// ─── Sync Taxes ──────────────────────────────────────────────────────────────

const PO_FIELD_MAP = [
	{ key: "Ongkos Angkut", marker: "__ongkos_angkut__", field: "total_biaya_ongkos_angkut" },
	{ key: "PPH 22", marker: "__pph_22__", field: "pph_22" },
	{ key: "PBBKB", marker: "__pbbkb__", field: "pbbkb" },
	{ key: "Cost", marker: "__cost__", field: "cost" },
]

const CHARGES_MARKER = "__from_charges__";
const PB_MARKER = "__from_pb__";

function sync_to_taxes(frm) {
	frm.doc.taxes = []
	sync_diskon_to_taxes(frm, true)
	sync_ppn_to_taxes(frm, true)
	sync_all_to_taxes(frm)

	frm.refresh_field("taxes");
	frm.trigger("calculate_taxes_and_totals");
}

function sync_ppn_to_taxes(frm, skip_recalc = false) {
	const PPN_MARKER = "__from_ppn__";

	for (const row of (frm.doc.ppn || [])) {
		if (!row.amount || !row.type) continue;

		let tax = frm.add_child("taxes");
		tax.account_head = row.account
		tax.charge_type = "Actual";
		tax.add_deduct_tax = "Add";
		tax.category = "Total";
		tax.tax_amount = row.amount || 0;
		tax.description = `${PPN_MARKER}${row.type || ""}`;
	}

	frm.refresh_field("taxes");
	frm.trigger("calculate_taxes_and_totals");
}

function sync_diskon_to_taxes(frm, skip_recalc = false) {

	const DISKON_MARKER = "__diskon__"

	// bersihkan row diskon lama dulu
	frm.doc.taxes = (frm.doc.taxes || []).filter(
		row => !(row.description || "").startsWith(DISKON_MARKER)
	)

	const jumlah_diskon = frm.doc.jumlah_diskon || 0
	const diskon_account = frm._diskon_account
	if (jumlah_diskon && diskon_account) {
		let diskon_row = frm.add_child("taxes")
		diskon_row.charge_type = "Actual"
		diskon_row.category = "Total"
		diskon_row.account_head = diskon_account
		diskon_row.tax_amount = -jumlah_diskon
		diskon_row.add_deduct_tax = "Add"
		diskon_row.description = DISKON_MARKER
	}
}

function sync_all_to_taxes(frm) {
	const ref_tax = frappe.refererence.__ref_tax || {}
	const field_map = [
		{ key: "Ongkos Angkut", value: frm.doc.total_biaya_ongkos_angkut, add_deduct: "Add" },
		{ key: "PPH 22", value: frm.doc.pph_22, add_deduct: "Add" },
		{ key: "PBBKB", value: frm.doc.pbbkb, add_deduct: "Add" },
		{ key: "Cost", value: frm.doc.cost, add_deduct: "Add" },
	]

	for (const { key, value, add_deduct } of field_map) {
		const ref = ref_tax[key]
		if (!ref) continue

		let tax = (frm.doc.taxes || []).find(r => r.account_head == ref.account)
		if (!tax) {
			tax = frm.add_child("taxes")
			tax.account_head = ref.account
			tax.charge_type = "Actual"
			tax.add_deduct_tax = add_deduct
			tax.category = "Total"
		}
		frappe.model.set_value(tax.doctype, tax.name, "tax_amount", value || 0)
	}
}

// Kembarannya di server: sth.buying_sth.custom.purchase_order.set_sub_total,
// yang dipanggil dari validate dan jadi penentu akhir angkanya. Yang di sini
// cuma supaya Sub Total ikut bergerak waktu qty dan rate diketik.
//
// Voucher Match, charges, dan pengeluaran barang yang ikut dijumlah versi
// Purchase Invoice tidak ada tabelnya di Purchase Order, jadi tidak dibawa.
function calculate_sub_total(frm) {
	const sub_total = (frm.doc.items || []).reduce((sum, r) => sum + (r.amount || 0), 0);
	frm.set_value("sub_total", sub_total);
}


// ─── Uang Muka PO ────────────────────────────────────────────────────────────
//
// Uang muka PO dibayar lewat Payment Entry yang menempel di PO-nya. Yang
// mengurangi ada dua dan keduanya dokumen lain: pemakaian di Purchase Invoice
// dan pengembalian uang lewat Payment Entry penerimaan. Dialog ini menampilkan
// ketiganya berikut sisanya, dan membuatkan Payment Entry pengembaliannya —
// tanpa satu pun pembayaran lama dibatalkan.

function tampilkan_uang_muka(frm) {
	frappe.xcall("sth.buying_sth.custom.purchase_order.info_uang_muka_po", {
		purchase_order: frm.doc.name,
	}).then((rekap) => {
		const sisa = flt(rekap.sisa)
		const boleh_kembalikan = sisa > 0 && frappe.model.can_create("Payment Entry")

		const opsi = {
			title: __("Uang Muka {0}", [frm.doc.name]),
			size: "extra-large",
			fields: [
				{
					fieldname: "rincian",
					fieldtype: "HTML",
					options: html_uang_muka(rekap),
				},
			],
		}

		if (boleh_kembalikan) {
			opsi.fields.push({
				fieldname: "jumlah",
				fieldtype: "Currency",
				label: __("Jumlah Dikembalikan"),
				default: sisa,
				description: __("Paling banyak sebesar sisa uang muka, {0}.", [
					format_currency(sisa, rekap.currency),
				]),
			})

			opsi.primary_action_label = __("Kembalikan Uang Muka")
			opsi.primary_action = () => {
				const jumlah = flt(dialog.get_value("jumlah"))
				if (jumlah <= 0 || jumlah > sisa) {
					frappe.msgprint({
						title: __("Uang Muka PO"),
						message: __("Jumlah pengembalian harus antara 0 dan {0}.", [
							format_currency(sisa, rekap.currency),
						]),
						indicator: "red",
					})
					return
				}

				dialog.hide()
				buat_pengembalian_uang_muka(frm, jumlah)
			}
		}

		const dialog = new frappe.ui.Dialog(opsi)

		dialog.show()
	})
}

function buat_pengembalian_uang_muka(frm, jumlah) {
	frappe.call({
		method: "sth.buying_sth.custom.purchase_order.get_payment_entry_pengembalian_uang_muka",
		args: { purchase_order: frm.doc.name, jumlah: jumlah },
		freeze: true,
		freeze_message: __("Menyiapkan pengembalian uang muka ..."),
		callback(r) {
			if (!r.message) return

			const doclist = frappe.model.sync(r.message)
			frappe.set_route("Form", doclist[0].doctype, doclist[0].name)
			frappe.show_alert({
				message: __("Lengkapi Unit dan Mode of Payment supaya rekening penerimanya terisi."),
				indicator: "blue",
			})
		},
	})
}

function html_uang_muka(rekap) {
	const uang = (nilai) => format_currency(flt(nilai), rekap.currency)
	const tautan = (doctype, nama) => frappe.utils.get_form_link(doctype, nama, true)

	if (!(rekap.baris || []).length) {
		return `<p class="text-muted">${__("Belum ada pembayaran uang muka untuk Purchase Order ini.")}</p>`
	}

	const baris = rekap.baris.map((row) => {
		const invoice = (row.invoice || [])
			.map((d) => `${tautan("Purchase Invoice", d.purchase_invoice)} (${uang(d.allocated_amount)})`)
			.join("<br>") || `<span class="text-muted">-</span>`

		return `<tr>
			<td>${tautan("Payment Entry", row.payment_entry)}
				<br><span class="text-muted">${frappe.datetime.str_to_user(row.posting_date)}</span></td>
			<td>${frappe.utils.escape_html(row.akun_uang_muka || "")}</td>
			<td class="text-right">${uang(row.dibayar)}</td>
			<td>${invoice}</td>
			<td class="text-right">${uang(row.terpakai)}</td>
			<td class="text-right">${uang(row.dikembalikan)}</td>
			<td class="text-right"><b>${uang(row.sisa)}</b></td>
		</tr>`
	}).join("")

	const pengembalian = (rekap.pengembalian || []).map((row) => {
		return `<tr>
			<td>${tautan("Payment Entry", row.payment_entry)}</td>
			<td>${frappe.datetime.str_to_user(row.posting_date)}</td>
			<td class="text-right">${uang(row.allocated_amount)}</td>
		</tr>`
	}).join("")

	const tabel_pengembalian = pengembalian
		? `<h5 class="mt-4">${__("Pengembalian")}</h5>
			<table class="table table-bordered table-sm">
				<thead><tr>
					<th>${__("Payment Entry")}</th>
					<th>${__("Tanggal")}</th>
					<th class="text-right">${__("Jumlah")}</th>
				</tr></thead>
				<tbody>${pengembalian}</tbody>
			</table>`
		: ""

	return `<div class="uang-muka-po">
		<table class="table table-bordered table-sm">
			<thead><tr>
				<th>${__("Pembayaran")}</th>
				<th>${__("Akun Uang Muka")}</th>
				<th class="text-right">${__("Dibayar")}</th>
				<th>${__("Dipakai di Invoice")}</th>
				<th class="text-right">${__("Terpakai")}</th>
				<th class="text-right">${__("Dikembalikan")}</th>
				<th class="text-right">${__("Sisa")}</th>
			</tr></thead>
			<tbody>${baris}</tbody>
			<tfoot><tr>
				<th colspan="2">${__("Total")}</th>
				<th class="text-right">${uang(rekap.total_dibayar)}</th>
				<th></th>
				<th class="text-right">${uang(rekap.total_terpakai)}</th>
				<th class="text-right">${uang(rekap.total_dikembalikan)}</th>
				<th class="text-right">${uang(rekap.sisa)}</th>
			</tr></tfoot>
		</table>
		${tabel_pengembalian}
	</div>`
}

// Property Setter supplier_name-hidden tidak bertahan sendirian: refresh milik
// BuyingController ERPNext memanggil
// `toggle_display("supplier_name", supplier_name && supplier_name !== supplier)`,
// dan syarat itu hampir selalu benar, jadi fieldnya muncul lagi tiap kali
// formnya digambar.
//
// Melawannya dari handler refresh biasa tidak bisa: script_manager menjalankan
// handler frappe.ui.form.on lebih dulu, baru refresh milik cscript — punya
// ERPNext justru yang belakangan. custom_refresh kait bawaan frappe yang
// dijalankan sesudah keduanya, jadi di situ tempatnya.
function sembunyikan_supplier_name(frm) {
	frm.cscript.custom_refresh = () => frm.toggle_display("supplier_name", false)
}
