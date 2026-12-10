// Copyright (c) 2026, DAS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Purchase Invoice", {
    setup(frm) {
        sth.form.setup_fieldname_select(frm, "items")
    },

    onload(frm) {
        frm.trigger('set_due_date')

        if (frm.is_new() && frm.doc.pakai_ppn === undefined) {
            frm.set_value('pakai_ppn', 1)
        }

        frm.set_query("type", "ppn", function (doc, cdt, cdn) {
            return { filters: { type: "PPN" } };
        });

        frm.set_query("type", "pph_lainnya", function (doc, cdt, cdn) {
            return { filters: { type: "PPh" } };
        });

        frm.set_query("pilih_ppn", "non_voucher_match", function (doc, cdt, cdn) {
            return { filters: { type: "PPN" } };
        });

        frm.set_query("pilih_pph", "non_voucher_match", function (doc, cdt, cdn) {
            return { filters: { type: "PPh" } };
        });

        if (!frm.fields_dict.non_voucher_match) {
            // child table field 'non_voucher_match' assumed to exist
        }
    },

    refresh(frm) {
        if (frm.is_new() && frm.doc.invoice_type === "Pengakuan Pembelian TBS") {
            for (const row of (frm.doc.pph_lainnya || [])) {
                if (row.type && !row.account) {
                    frm.script_manager.trigger("type", row.doctype, row.name)
                }
            }
        }

        // frm.trigger('get_tax_template')
        frm.page.sidebar.hide()

        toggle_pakai_ppn(frm)

        // Hanya untuk draft. Di dokumen submitted/cancelled, perhitungan ini menulis
        // ulang sub_total dan baris ppn/pph/taxes; hasil aritmetika JS di sini tidak
        // dibulatkan seperti perhitungan server, jadi nilainya selalu meleset sedikit
        // dan form langsung ditandai dirty -> indicator "Not Saved" yang tidak bisa
        // dihilangkan karena dokumen sudah tidak boleh disimpan.
        if (frm.doc.docstatus === 0 && (frm.doc.items || []).length) {
            // calculate_sub_total(frm)

            // "Get Items From" (Purchase Receipt / Pengakuan Pembelian TBS) uses
            // erpnext.utils.map_current_doc, which replaces frm.doc in bulk via
            // frappe.model.sync + frm.refresh() instead of adding rows one by one,
            // so the "items_add" child-table event never fires for that flow.
            // Re-sync the PPN 12% row here so pakai_ppn isn't left empty.
            if (frm.doc.pakai_ppn && !ada_baris_ppn(frm)) {
                frm.trigger('pakai_ppn')
            }
        }

        sth.form.setup_column_table_items(frm, frm.doc.invoice_type)
        sth.form.toggle_pph_22(frm)
        toggle_kegiatan_unit_columns(frm)
        frm.trigger("setup_queries")

        toggle_non_voucher_section(frm)
        if (frm.doc.voucher_type === 'Non Voucher Match') {
            set_coa_filter(frm)
        }

        frm.trigger('set_grand_total_setelah_dp')

        peringatan_uang_muka(frm)

        frm.fields_dict["charges_purchase_invoice"].grid.update_docfield_property(
            "account", "get_query", function () {
                return {
                    filters: {
                        company: frm.doc.company,
                        is_group: 0
                    }
                };
            }
        );

        if (frm.doc.docstatus == 0) {
            frm.add_custom_button(
                __("Pengakuan Pembelian TBS"),
                async function () {
                    // Sembunyikan PTBS yang sudah ditarik ke PINV lain (draft/submit).
                    const terpakai = await frappe.xcall(
                        "sth.sales_sth.doctype.pengakuan_pembelian_tbs.pengakuan_pembelian_tbs.get_ptbs_terpakai",
                        { exclude_invoice: frm.is_new() ? null : frm.doc.name }
                    );
                    const get_query_filters = {
                        docstatus: 1,
                        nama_supplier: frm.doc.supplier,
                        unit: frm.doc.unit,
                    };
                    if (terpakai?.length) get_query_filters.name = ["not in", terpakai];

                    erpnext.utils.map_current_doc({
                        method: "sth.sales_sth.doctype.pengakuan_pembelian_tbs.pengakuan_pembelian_tbs.make_purchase_invoice",
                        source_doctype: "Pengakuan Pembelian TBS",
                        target: frm,
                        setters: {
                            nama_supplier: frm.doc.supplier || undefined,
                            unit: frm.doc.unit || undefined,
                            tanggal: undefined,
                        },
                        get_query_filters,
                    });
                },
                __("Get Items From")
            );

            frm.add_custom_button(
                __("BAPP"),
                async function () {
                    // Sembunyikan BAPP yang qty-nya sudah habis ditarik ke PINV (draft/submit).
                    // Diambil sebelum frappe.call di-patch di bawah.
                    const tanpa_sisa = await sth.overrides.get_dokumen_tanpa_sisa(frm, "BAPP");
                    const get_query_filters = {
                        docstatus: 1,
                        status: ["not in", ["Closed", "Completed", "Return Issued"]],
                        company: frm.doc.company,
                    };
                    if (tanpa_sisa.length) get_query_filters.name = ["not in", tanpa_sisa];

                    const _orig = frappe.call.bind(frappe);

                    frappe.call = function (opts, ...rest) {
                        if (
                            opts?.method === "frappe.model.mapper.map_docs" &&
                            opts?.args?.method?.includes("make_purchase_invoice")
                        ) {
                            frappe.call = _orig;
                            const bapp_name = (opts.args?.source_names || [])[0];
                            if (!bapp_name) return _orig(opts, ...rest);

                            // Kontraktor diambil lewat BAPP di server: user PINV
                            // (mis. Accounts User) belum tentu boleh membaca Proposal,
                            // dan dulu get_doc Proposal yang gagal menghentikan tarikan diam-diam.
                            frappe.xcall("sth.legal.doctype.bapp.bapp.get_kontraktor_bapp", { bapp: bapp_name }).then(contractors => {
                                contractors = contractors || [];
                                if (contractors.length <= 1) {
                                    return _do_map(opts, bapp_name, null);
                                }

                                const dialog = new frappe.ui.Dialog({
                                    title: __("Pilih Supplier untuk Purchase Invoice"),
                                    fields: [
                                        {
                                            label: __("Supplier"),
                                            fieldname: "selected_supplier",
                                            fieldtype: "Link",
                                            options: "Supplier",
                                            reqd: 1,
                                            get_query: () => ({
                                                filters: { name: ["in", contractors] }
                                            }),
                                            description: `${contractors.length} kontraktor tersedia. Qty akan dibagi rata (1/${contractors.length} per PI).`
                                        }
                                    ],
                                    primary_action_label: __("Lanjut"),
                                    primary_action(values) {
                                        dialog.hide();
                                        opts.args.args = opts.args.args || {};
                                        opts.args.args.selected_supplier = values.selected_supplier;
                                        _do_map(opts, bapp_name, values.selected_supplier);
                                    }
                                });
                                dialog.show();
                            });

                            return;
                        }

                        return _orig(opts, ...rest);
                    };

                    function _do_map(opts, bapp_name, selected_supplier) {
                        const _cb = opts.callback;
                        opts.callback = (r) => {
                            _cb && _cb(r);
                            show_pb_dialog(frm, bapp_name);
                        };
                        _orig(opts);
                    }

                    erpnext.utils.map_current_doc({
                        method: "sth.legal.doctype.bapp.bapp.make_purchase_invoice",
                        source_doctype: "BAPP",
                        target: frm,
                        // Termin (DP, TERMIN 1, ...) dan Proposal ikut jadi kolom dan
                        // filter, supaya terlihat BAPP mana yang uang muka dan termin ke berapa.
                        setters: {
                            supplier: frm.doc.supplier || undefined,
                            termin: undefined,
                            proposal: undefined,
                            posting_date: undefined,
                        },
                        get_query_filters,
                    });
                },
                __("Get Items From")
            );

            frm.add_custom_button("Pecah Item", () => {
                show_pecah_dialog(frm);
            });
        }

        if (frm.doc.docstatus === 0 || frm.is_new()) {
            frm.add_custom_button(
                __("Training Event"),
                function () {
                    showTrainingEventSelector(frm);
                }, __("Get Items From"));

            frm.add_custom_button(
                __("Pembayaran Transportir"),
                function () {
                    pilih_do_ongkos_angkut(frm);
                }, __("Get Items From"));
        }

        if (frm.is_new()) {
            frm.add_custom_button(
                __("Retensi Proposal"),
                function () {
                    pilih_proposal_retensi(frm);
                }, __("Get Items From"));
        }

        setup_potongan_uang_muka(frm);

        // Isi PI pembayaran retensi ditentukan server dari tabel retensi_invoice.
        if (frm.doc.pembayaran_retensi) {
            frm.set_df_property("items", "read_only", 1)
        }

        setTimeout(() => {
            frm.remove_custom_button(__("Payment Request"), __("Create"));
        }, 500);
    },

    company(frm) {
        frm.trigger('get_tax_template')
    },

    // akun Procurement Settings bisa berbeda per unit
    unit(frm) {
        frm.trigger('get_tax_template')
    },

    voucher_type(frm) {
        toggle_non_voucher_section(frm);
        toggle_pakai_ppn(frm);
        if (frm.doc.voucher_type === 'Non Voucher Match') {
            set_coa_filter(frm);
        }
    },

    conversion_rate(frm) {
        refresh_non_voucher_base_amounts(frm);
        refresh_base_vat_totals(frm);
    },

    invoice_type(frm) {
        sth.form.setup_column_table_items(frm, frm.doc.invoice_type)
        toggle_kegiatan_unit_columns(frm)
    },

    setup_queries(frm) {
        frm.set_query("unit", function (doc) {
            return { filters: { company: doc.company } }
        })

        frm.set_query("document_no", function (doc) {
            let filters = {}
            if (doc.invoice_type == "Pengakuan Pembelian TBS") {
                // Hanya PTBS yang belum ditarik ke PINV lain (draft/submit).
                return {
                    query: "sth.sales_sth.doctype.pengakuan_pembelian_tbs.pengakuan_pembelian_tbs.query_ptbs_belum_ditarik",
                    filters: {
                        company: doc.company,
                        nama_supplier: doc.supplier,
                        exclude_invoice: doc.__islocal ? null : doc.name,
                    },
                }
            } else if (doc.invoice_type == "Ongkos Angkut Transportir") {
                // DO tidak punya field supplier; transportirnya ada di tabel armada.
                return {
                    query: "sth.buying_sth.custom.ongkos_angkut_transportir.query_do_transportir",
                    filters: { company: doc.company, supplier: doc.supplier },
                }
            } else {
                filters = {
                    company: doc.company,
                    supplier: doc.supplier,
                    docstatus: 1,
                }
            }
            return { filters }
        })

        frm.set_query("item_code", "items", function (doc) {
            var filters = { 'supplier': doc.supplier, 'is_purchase_item': 1, 'has_variants': 0 }
            if (doc.purchase_type === "Non Voucher Match") {
                filters = { is_stock_item: 0, custom_is_expense: 1 }
            } else if (doc.is_subcontracted) {
                filters = { 'supplier': doc.supplier };
                if (doc.is_old_subcontracting_flow) {
                    filters["is_sub_contracted_item"] = 1;
                } else {
                    filters["is_stock_item"] = 0;
                }
            }
            return {
                query: "erpnext.controllers.queries.item_query",
                filters: filters
            }
        });
    },

    document_type(frm) {
        frm.set_value("document_no", null)
    },

    document_no(frm) {
        if (!frm.doc.document_no) return

        if (frm.doc.invoice_type == "Pengakuan Pembelian TBS") {
            frappe.dom.freeze("Mapping Data...")
            frappe.xcall("frappe.client.get", { doctype: "Pengakuan Pembelian TBS", name: frm.doc.document_no })
                .then((res) => {
                    frappe.run_serially([
                        () => frm.events.tbs_map(frm, res),
                        () => frappe.dom.unfreeze()
                    ])
                })
                .finally(() => {
                    frappe.dom.unfreeze()
                })

        } else if (frm.doc.invoice_type == "Purchase Order") {
            frappe.dom.freeze("Mapping Data...")
            frappe.xcall("sth.buying_sth.custom.purchase_receipt.make_purchase_invoice", { source_name: frm.doc.document_no })
                .then((res) => {
                    res.name = frm.docname
                    res.invoice_type = frm.doc.invoice_type
                    res.document_type = frm.doc.document_type
                    res.document_no = frm.doc.document_no
                    frappe.model.sync(res)
                    frm.refresh()
                    frm.trigger('set_due_date')
                })
                .finally(() => {
                    frappe.dom.unfreeze()
                })
        } else if (frm.doc.invoice_type == "Ongkos Angkut Transportir") {
            frm.events.tarik_kg_do(frm)
        }
    },

    tarik_kg_do(frm, supplier) {
        frappe.dom.freeze("Mengambil KG DO...")
        frappe.xcall("sth.buying_sth.custom.ongkos_angkut_transportir.ambil_kg_do", {
            delivery_order: frm.doc.document_no,
            company: frm.doc.company,
            supplier: supplier || frm.doc.supplier,
            purchase_invoice: frm.is_new() ? null : frm.doc.name,
        })
            .then(async (res) => {
                // DO dengan beberapa transportir dan supplier PI bukan salah satunya:
                // tanyakan transportir mana yang ditagih.
                if (res.pilih_transportir) {
                    frappe.dom.unfreeze()
                    frappe.prompt(
                        {
                            label: __("Transportir"),
                            fieldname: "supplier",
                            fieldtype: "Link",
                            options: "Supplier",
                            reqd: 1,
                            get_query: () => ({ filters: { name: ["in", res.pilih_transportir] } }),
                        },
                        (values) => frm.events.tarik_kg_do(frm, values.supplier),
                        __("DO {0} punya {1} transportir", [res.delivery_order, res.pilih_transportir.length]),
                        __("Ambil")
                    )
                    return
                }

                // Supplier PI selalu ditimpa transportir DO.
                if (frm.doc.supplier != res.supplier) await frm.set_value("supplier", res.supplier)
                if (res.unit) await frm.set_value("unit", res.unit)

                // Qty dari Sales Invoice DO, rate dari Ongkos Angkut DO. Tarif dipasang
                // sebagai price_list_rate supaya tidak hilang waktu erpnext menghitung
                // ulang rate (lihat handler price_list_rate Purchase Invoice Item).
                // Item boleh belum disetel di Procurement Settings; kalau begitu
                // barisnya dibuat dengan qty dan rate saja dan item dipilih user.
                frm.__tarif_do = { [res.delivery_order]: res.ongkos_angkut }
                frm.clear_table("items")
                let item = frm.add_child("items")
                item.qty = res.sisa
                item.uom = res.uom
                item.price_list_rate = res.ongkos_angkut
                item.rate = res.ongkos_angkut
                if (res.item_code) {
                    item.item_code = res.item_code
                    frm.script_manager.trigger("item_code", item.doctype, item.name)
                }
                refresh_field("items")
                recalculate_item_amount(frm, item.doctype, item.name)
            })
            .finally(() => {
                frappe.dom.unfreeze()
            })
    },

    tbs_map(frm, data) {
        frm.set_value({
            supplier: data.nama_supplier,
            unit: data.unit,
            buying_price_list: data.jarak
        })

        frm.clear_table("items")

        for (const row of data.items) {
            let item = frm.add_child("items")
            item.item_code = row.item_code
            item.qty = row.qty
            item.rate = row.rate
            item.amount = row.total
            frm.script_manager.trigger("item_code", item.doctype, item.name)
        }

        refresh_field("items")
        refresh_field("taxes")
    },

    set_due_date(frm) {
        if (frm.is_new()) {
            frm.set_value('due_date', frappe.datetime.add_days(frm.doc.posting_date, frm.doc.accept_day))
        }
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

    total_biaya_ongkos_angkut(frm) {
        sync_to_taxes(frm)
    },

    is_pph_22(frm) {
        sth.form.enforce_pph_22(frm)

        if (!frm.doc.is_pph_22) {
            frm.set_value('pph_22', 0)
        }
    },

    pakai_ppn(frm) {
        toggle_ppn_12(frm)
    },

    items_add(frm) {
        frm.trigger('pakai_ppn')
    },

    items_remove(frm) {
        sth.form.toggle_pph_22(frm)
    },

    pph_22(frm) {
        sync_to_taxes(frm)
    },

    pbbkb(frm) {
        sync_to_taxes(frm)
    },

    cost(frm) {
        sync_to_taxes(frm)
    },

    get_tax_template(frm) {
        frappe.provide('frappe.refererence.__ref_tax')
        // Cache akun dipakai bersama PO/SQ/PI sepanjang sesi browser; kalau dibuat untuk
        // company lain, buang supaya PI tidak membawa akun company yang salah
        // ("Account ... - TML does not belong to company PT. ALAO KUNING").
        const ref_lama = frm.doc.docstatus == 0 ? sth.ref_tax.reset_jika_beda_company(frm.doc.company, frm.doc.unit) : {}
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

                sth.ref_tax.ganti_akun_company(frm, ref_lama)

                if (frm.is_new()) {
                    for (const row of res) {
                        if ((frm.doc.taxes || []).some((t) => t.account_head === row.account)) continue
                        let taxes = frm.add_child('taxes')
                        taxes.account_head = row.account
                        taxes.add_deduct_tax = "Add"
                        taxes.charge_type = "Actual"
                        frm.script_manager.trigger(taxes.doctype, taxes.name, "account_head")
                    }
                }
            })
        }

        // Akun diskon per company; ambil ulang kalau company berganti.
        if (frm.doc.company && frm._diskon_account_company !== frm.doc.company) {
            const company = frm.doc.company
            frm._diskon_account_company = company
            frm._diskon_account = null
            frappe.db.get_value("Account", { account_number: "5112999", company: company }, "name").then(r => {
                if (company !== frm.doc.company) return
                frm._diskon_account = (r && r.message && r.message.name) || null
            })
        }

        // Akun retensi dari Proposal Type kalau invoice proposal/BAPP, jadi
        // di-cache per company + proposal/BAPP.
        const proposal = ((frm.doc.items || []).find((d) => d.proposal) || {}).proposal || null
        const retensi_key = [frm.doc.company, proposal, frm.doc.document_type, frm.doc.document_no].join("|")
        if (frm.doc.company && frm._retensi_account_company !== retensi_key) {
            frm._retensi_account_company = retensi_key
            frappe.xcall("sth.overrides.purchase_invoice.get_akun_retensi", {
                company: frm.doc.company,
                proposal: proposal,
                document_type: frm.doc.document_type,
                document_no: frm.doc.document_no,
            }).then((akun) => {
                frm._retensi_account = akun || null
                if (frm.doc.docstatus == 0) sync_to_taxes(frm)
            })
        }
    },

    retensi(frm) {
        // Retensi mengubah dasar ppn/pph_lainnya; recalculate_vat_details juga
        // menjalankan sync_to_taxes untuk baris retensinya.
        frm.trigger('recalculate_vat_details')
    },

    sub_total(frm) {
        const diskon = frm.doc.persentase_diskon || 0
        frm.set_value('jumlah_diskon', flt(diskon * frm.doc.sub_total / 100, precision('jumlah_diskon', frm.doc)))
    },

    persentase_diskon(frm) {
        const diskon = frm.doc.persentase_diskon || 0
        frm.set_value('jumlah_diskon', flt(diskon * frm.doc.sub_total / 100, precision('jumlah_diskon', frm.doc)))
    },

    jumlah_diskon(frm) {
        frm.trigger('recalculate_vat_details')
    },

    recalculate_vat_details(frm) {
        const base_pph = base_vat(frm, "pph_lainnya")
        const base_ppn = base_vat(frm, "ppn")

        for (const row of (frm.doc.pph_lainnya || [])) {
            if (!row.percentage) continue
            const amount = flt(base_pph * row.percentage / 100, precision("amount", row))
            frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "tax_amount", amount)
            frappe.model.set_value(row.doctype, row.name, "amount", amount)
        }

        for (const row of (frm.doc.ppn || [])) {
            if (!row.percentage) continue
            const amount = flt(base_ppn * row.percentage / 100, precision("amount", row))
            frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "tax_amount", amount)
            frappe.model.set_value(row.doctype, row.name, "amount", amount)
        }

        frm.trigger('calculate_total_pph_lainnya')
        frm.trigger('calculate_total_ppn')
        sync_to_taxes(frm)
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
        frm.set_value("total_pph_lainnya", flt(total, precision("total_pph_lainnya", frm.doc)))
        refresh_base_vat_totals(frm)
    },

    calculate_total_ppn(frm) {
        let total = 0
        for (const row of frm.doc.ppn) {
            total += row.amount
        }
        frm.set_value("total_ppn", flt(total, precision("total_ppn", frm.doc)))
        refresh_base_vat_totals(frm)
    },

    set_grand_total_setelah_dp(frm) {
        // Nilai final ditulis server saat validate; ini hanya supaya angkanya
        // ikut bergerak selama draft saat baris advance ditambah/diubah.
        // Sengaja tidak pakai frm.set_value supaya form tidak jadi dirty.
        if (frm.doc.docstatus !== 0) return

        // Dihitung dari tabel advances, bukan dari frm.doc.total_advance, supaya
        // tidak bergantung pada urutan handler erpnext yang mengisi total_advance.
        // Potongan PINV DP ikut mengurangi, sama dengan total_advance di server.
        const total_advance = (frm.doc.advances || []).reduce(
            (total, row) => total + flt(row.allocated_amount), 0
        ) + flt(frm.doc.total_potongan_uang_muka)

        frm.doc.grand_total_setelah_dp = flt(frm.doc.rounded_total || frm.doc.grand_total) - total_advance
        frm.refresh_field('grand_total_setelah_dp')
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

    async before_save(frm) {
        if ((frm.doc.items || []).length) {
            calculate_sub_total(frm)
        }

        // Must await this: before_save has to resolve only after the
        // account lookup + expense_account updates are applied. Previously
        // this used a callback, so save() completed before the callback
        // ran; frappe.model.set_value then fired *after* save and marked
        // the form dirty again, which made submit keep asking to save in
        // a loop.
        // Non Voucher Match dilewati: akun item diisi dari kolom COA tabel
        // Non Voucher Match (process_non_voucher_entries di validate), jadi
        // tidak boleh dipaksa ke 1156099.
        if (frm.doc.voucher_type === 'Non Voucher Match') return;

        const r = await frappe.db.get_value('Account',
            { account_number: '1156099', company: frm.doc.company },
            'name'
        );
        const account = r && r.message && r.message.name;
        if (!account) return;

        let changed = false;
        frm.doc.items.forEach(function (row) {
            if (row.expense_account !== account) {
                frappe.model.set_value(row.doctype, row.name, 'expense_account', account);
                changed = true;
            }
        });
        if (changed) frm.refresh_field('items');
    },

    validate(frm) {
        if (frm.doc.voucher_type === 'Non Voucher Match') {
            process_non_voucher_entries(frm);
        }

        if (frm.doc.docstatus != 0) return

        const po_names = [...new Set(
            (frm.doc.items || [])
                .map((d) => d.purchase_order)
                .filter(Boolean)
        )]

        if (!po_names.length) return

        const promises = po_names.map((po_name) =>
            frappe.xcall('frappe.client.get', {
                doctype: 'Purchase Order',
                name: po_name,
                filters: { name: po_name }
            }).then((po) => {
                for (const tax of (po.taxes || [])) {
                    const exists = (frm.doc.taxes || []).find(
                        (t) => t.account_head === tax.account_head
                    )
                    if (exists) continue

                    const row = frm.add_child('taxes')
                    row.account_head = tax.account_head
                    row.charge_type = tax.charge_type
                    row.add_deduct_tax = tax.add_deduct_tax
                    row.tax_amount = tax.tax_amount
                    row.description = tax.description
                    row.tipe_pajak = tax.tipe_pajak
                    row.category = tax.category
                }
            })
        )

        return Promise.all(promises).then(() => {
            frm.refresh_field('taxes')
        })
    },
});


// ─── Peringatan Uang Muka ──────────────────────────────────────────────────

// Invoice yang datang dari Purchase Receipt — lewat "Get Items From" maupun
// tombol Create di PREC — sering langsung disubmit tanpa menengok bagian Advance
// Payments. Peringatan ini muncul begitu itemnya masuk, jadi uang mukanya
// ketahuan di layar, bukan baru waktu penjaga di server menolak simpanannya.
//
// Angkanya dari method yang sama dengan penjaga itu, supaya peringatan di layar
// tidak pernah beda dari errornya.
function peringatan_uang_muka(frm) {
    if (frm.doc.docstatus !== 0 || frm.doc.is_return || frm.doc.termin === "DP") return
    if (!frm.doc.company || !frm.doc.supplier || !frm.doc.credit_to) return
    if (!(frm.doc.items || []).length) return
    if ((frm.doc.advances || []).some(row => flt(row.allocated_amount))) return

    const purchase_orders = [...new Set(
        (frm.doc.items || []).map(row => row.purchase_order).filter(Boolean)
    )]

    // refresh dipanggil berkali-kali untuk dokumen yang sama. Tanda ini menahan
    // dialognya supaya tidak muncul ulang selama isi invoice belum berubah.
    const tanda = [
        frm.doc.supplier,
        frm.doc.credit_to,
        (frm.doc.items || []).length,
        purchase_orders.join(","),
    ].join("|")

    if (frm.__uang_muka_tanda === tanda) return
    frm.__uang_muka_tanda = tanda

    frappe.call({
        method: "sth.overrides.purchase_invoice.get_uang_muka_tersedia",
        args: {
            company: frm.doc.company,
            supplier: frm.doc.supplier,
            credit_to: frm.doc.credit_to,
            purchase_orders: purchase_orders,
            is_return: frm.doc.is_return ? 1 : 0,
            termin: frm.doc.termin,
        },
        callback(r) {
            const tersedia = flt(r.message)
            if (!tersedia) return

            frappe.msgprint({
                title: __("Uang Muka Belum Diambil"),
                indicator: "orange",
                message: __(
                    "Supplier {0} masih punya uang muka {1} yang bisa dipakai di invoice ini. Tarik dulu lewat tombol <b>Get Advances Paid</b> di bagian Advance Payments.",
                    [
                        frm.doc.supplier,
                        format_currency(tersedia, frm.doc.party_account_currency || frm.doc.currency),
                    ]
                ),
            })
        },
    })
}

// ─── VAT Detail ───────────────────────────────────────────────────────────────

// Handler child table disimpan per child doctype, bukan per parent. VAT Detail
// juga dipakai Purchase Order, Supplier Quotation, BAPP dan Proposal, jadi
// begitu salah satunya dibuka handlernya ikut jalan di form lain. Kembarannya
// ada di script doctype-doctype itu.
function hanya_untuk_doctype(doctypes, handlers) {
    doctypes = [].concat(doctypes);
    return Object.fromEntries(Object.entries(handlers).map(([event, handler]) => [
        event,
        function (frm, ...args) {
            if (doctypes.includes(frm.doctype)) return handler.call(this, frm, ...args);
        },
    ]));
}

frappe.ui.form.on("VAT Detail", hanya_untuk_doctype("Purchase Invoice", {
    pph_lainnya_add(frm, dt, dn) {
        sync_to_taxes(frm)
    },

    ppn_add(frm, dt, dn) {
        sync_to_taxes(frm)
    },

    pph_lainnya_remove(frm, dt, dn) {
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

    amount(frm, dt, dn) {
        let row = locals[dt][dn]
        if (!row.ref_child_doc || !row.ref_child_name) return
        frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "tax_amount", row.amount)
        frm.trigger('calculate_total_pph_lainnya')
        frm.trigger('calculate_total_ppn')
        sync_to_taxes(frm)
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

    percentage(frm, dt, dn) {
        let row = locals[dt][dn]
        const amount = flt(base_vat(frm, row.parentfield) * (row.percentage || 0) / 100, precision("amount", row))

        frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "tax_amount", amount)
        frappe.model.set_value(dt, dn, "amount", amount)
        frm.trigger('calculate_total_pph_lainnya')
        frm.trigger('calculate_total_ppn')
        sync_to_taxes(frm)
    }
}));


// ─── Purchase Invoice Item ────────────────────────────────────────────────────

frappe.ui.form.on("Purchase Invoice Item", {
    item_code(frm) {
        sth.form.toggle_pph_22(frm);
    },

    item_name(frm) {
        sth.form.toggle_pph_22(frm);
    },

    qty(frm, cdt, cdn) {
        recalculate_item_amount(frm, cdt, cdn);
    },

    rate(frm, cdt, cdn) {
        recalculate_item_amount(frm, cdt, cdn);
    },

    // Jalan sebelum price_list_rate milik controller erpnext, yang menghitung rate
    // dari price_list_rate. Item ongkos angkut tidak punya harga di price list, jadi
    // tanpa ini memilih item atau mengubah qty mengembalikan rate ke 0.
    async price_list_rate(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (frm.doc.invoice_type != "Ongkos Angkut Transportir" || !frm.doc.document_no || flt(row.price_list_rate)) return;

        const tarif = await tarif_ongkos_angkut_do(frm);
        if (tarif) row.price_list_rate = tarif;
    },

    amount(frm) {
        calculate_sub_total(frm);
    },

    pph(frm) {
        frm.trigger('recalculate_vat_details');
    }
});

// Tarif per KG dari field Ongkos Angkut di Delivery Order, disimpan per nomor DO.
async function tarif_ongkos_angkut_do(frm) {
    const cache = (frm.__tarif_do = frm.__tarif_do || {});
    const delivery_order = frm.doc.document_no;
    if (!(delivery_order in cache)) {
        const r = await frappe.db.get_value("Delivery Order", delivery_order, "ongkos_angkut");
        cache[delivery_order] = flt(r.message && r.message.ongkos_angkut);
    }
    return cache[delivery_order];
}

function recalculate_item_amount(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    const amount = flt(row.qty) * flt(row.rate);

    // frappe.model.set_value triggers the "amount" handler above, which
    // in turn calls calculate_sub_total -> recalculate_vat_details, so
    // sub_total and the ppn/pph_lainnya tables stay in sync with qty/rate.
    frappe.model.set_value(cdt, cdn, "amount", amount);
}


// ─── Purchase Invoice Pengeluaran Barang ──────────────────────────────────────

frappe.ui.form.on("Purchase Invoice Pengeluaran Barang", {
    amount(frm) {
        calculate_sub_total(frm);
        sync_to_taxes(frm);
    },
    purchase_invoice_pengeluaran_barang_remove(frm) {
        calculate_sub_total(frm);
        sync_to_taxes(frm);
    }
});



const CHARGES_MARKER = "__from_charges__";
const PB_MARKER = "__from_pb__";
const DISKON_MARKER = "__diskon__";

const TAX_ROW_FIELDS = ["account_head", "charge_type", "add_deduct_tax", "category", "tax_amount", "description"];

// Dasar pajak tabel ppn / pph_lainnya. Dipakai handler percentage maupun
// recalculate_vat_details (jalan saat refresh dan before_save), supaya angka
// sebelum dan sesudah simpan sama. PPh hanya dikenakan pada baris item yang
// dicentang pph; kalau tidak ada yang dicentang, seluruh sub total.
// Retensi (%) ikut mengurangi dasarnya: sub total dikurangi retensi, untuk item
// yang dicentang pph dikurangi retensi bagiannya sendiri.
// PPN dan PPh tidak dikenakan pada charges (materai dsb.), jadi total charges
// dikeluarkan dari dasar pajak walau ikut di sub total.
// Potongan uang muka DP juga dikeluarkan: PPN/PPh bagian DP sudah dikenakan di
// PINV DP. Untuk PPh item yang dicentang, potongannya dibagi sebanding nilai item.
function base_vat(frm, parentfield) {
    const retensi = flt(frm.doc.retensi) / 100;
    const potongan_dp = flt(frm.doc.total_potongan_uang_muka);
    if (parentfield === "pph_lainnya") {
        const dicentang = (frm.doc.items || []).filter((r) => r.pph);
        if (dicentang.length) {
            const total = dicentang.reduce((total, r) => total + flt(r.amount), 0);
            const total_items = (frm.doc.items || []).reduce((sum, r) => sum + flt(r.amount), 0);
            const potongan = total_items ? potongan_dp * total / total_items : 0;
            return total - total * retensi - potongan;
        }
        return flt(frm.doc.sub_total) - total_charges_dasar_pajak(frm) - retensi_dasar_pajak(frm) - potongan_dp;
    }
    return flt(frm.doc.sub_total) - total_charges_dasar_pajak(frm) - flt(frm.doc.jumlah_diskon) - retensi_dasar_pajak(frm) - potongan_dp;
}

function total_charges_dasar_pajak(frm) {
    if (frm.doc.voucher_type === "Non Voucher Match") return 0;
    return (frm.doc.charges_purchase_invoice || []).reduce((sum, r) => sum + flt(r.total), 0);
}

// Retensi (%) dari total item, sama dengan net_total * retensi di
// build_retensi_tax_rows. Diambil dari items karena net_total belum tentu sudah
// dihitung ulang erpnext waktu amount item berubah.
function retensi_dasar_pajak(frm) {
    const total_items = (frm.doc.items || []).reduce((sum, r) => sum + flt(r.amount), 0);
    return flt(total_items * flt(frm.doc.retensi) / 100, precision("retensi_amount", frm.doc));
}

function sync_to_taxes(frm) {
    const new_rows = [
        ...build_charges_tax_rows(frm),
        ...build_pb_tax_rows(frm),
        ...build_diskon_tax_rows(frm),
        ...build_pph_lainnya_tax_rows(frm),
        ...build_ppn_tax_rows(frm),
        ...build_ref_tax_rows(frm),
        ...build_retensi_tax_rows(frm),
    ];

    // Menyamakan taxes lama vs baru dulu sebelum menyentuh frm.doc.taxes.
    // clear_table + add_child SELALU membuat form dirty walau isinya sama
    // persis, dan sync_to_taxes ini juga jalan tiap refresh/reload (lewat
    // calculate_sub_total -> recalculate_vat_details), sehingga form yang
    // baru dibuka langsung "Not Saved" walau belum ada perubahan.
    if (rows_match(frm.doc.taxes, new_rows, TAX_ROW_FIELDS)) return;

    frm.doc.taxes = [];
    new_rows.forEach(data => Object.assign(frm.add_child("taxes"), data));

    frm.refresh_field("taxes");
    // Grand total berubah, jadi Grand Total Setelah DP ikut dihitung ulang.
    frm.trigger("calculate_taxes_and_totals").then(() => frm.trigger("set_grand_total_setelah_dp"));
}

const RETENSI_MARKER = "__from_retensi__";

// Retensi (%) memotong grand total, akunnya dari STH Accounting Settings.
// Sama dengan set_retensi_tax_row di overrides/purchase_invoice.py. Selama
// akunnya belum termuat, akun baris lama dipakai supaya baris dari server
// tidak terhapus waktu form baru dibuka.
function build_retensi_tax_rows(frm) {
    const jumlah = flt(flt(frm.doc.net_total) * flt(frm.doc.retensi) / 100, precision("retensi_amount", frm.doc))
    const lama = (frm.doc.taxes || []).find(t => t.description === RETENSI_MARKER)
    const akun = frm._retensi_account || lama?.account_head
    if (!jumlah || !akun) return []

    return [{
        charge_type: "Actual",
        category: "Total",
        account_head: akun,
        tax_amount: -jumlah,
        add_deduct_tax: "Add",
        description: RETENSI_MARKER,
    }]
}

// Potongan PINV DP tidak lagi jadi baris taxes: grand total tetap penuh dan
// potongannya mengurangi Grand Total Setelah DP (server menambahkannya ke
// total_advance). Baris taxes lama ikut terbuang oleh sync_to_taxes.
function setup_potongan_uang_muka(frm) {
    const grid = frm.fields_dict.potongan_uang_muka?.grid;
    if (!grid) return;

    grid.cannot_add_rows = true;
    grid.wrapper.find(".grid-add-row").hide();
    grid.clear_custom_buttons?.();
    if (frm.doc.docstatus !== 0) return;

    grid.add_custom_button(__("Tarik dari PINV DP"), () => {
        frm.call({ method: "ambil_potongan_uang_muka", doc: frm.doc, freeze: true }).then(() => {
            frm.refresh_fields();
            calculate_sub_total(frm);
            if (!(frm.doc.potongan_uang_muka || []).length) {
                frappe.show_alert({ message: __("Tidak ada PINV DP lunas yang bisa dipotong."), indicator: "orange" });
            }
        });
    });
}

// PPN/PPh PINV DP yang ikut terpotong, sebanding potongan terhadap nilai DP.
// Cuma tampilan, sama dengan hitung_pajak_potongan di server; jurnal tidak memakainya.
function hitung_pajak_potongan(row) {
    const rasio = flt(row.nilai_dp) ? flt(row.potongan) / flt(row.nilai_dp) : 0;
    row.ppn_potongan = flt(flt(row.ppn_pinv_dp) * rasio, precision("ppn_potongan", row));
    row.pph_potongan = flt(flt(row.pph_pinv_dp) * rasio, precision("pph_potongan", row));
    row.potongan_termasuk_pajak = flt(
        flt(row.potongan) + row.ppn_potongan - row.pph_potongan,
        precision("potongan_termasuk_pajak", row)
    );
}

function hitung_total_potongan_uang_muka(frm) {
    const baris = frm.doc.potongan_uang_muka || [];
    baris.forEach(hitung_pajak_potongan);
    frm.refresh_field("potongan_uang_muka");

    const total = baris.reduce((sum, r) => sum + flt(r.potongan), 0);
    const total_pajak = baris.reduce((sum, r) => sum + flt(r.potongan_termasuk_pajak), 0);
    frm.set_value("total_potongan_uang_muka", flt(total, precision("total_potongan_uang_muka", frm.doc)));
    frm.set_value("total_potongan_termasuk_pajak", flt(total_pajak, precision("total_potongan_termasuk_pajak", frm.doc)));
    frm.trigger("set_grand_total_setelah_dp");
    // sub_total baru dihitung before_save, jadi di PINV hasil mapping yang belum
    // disimpan masih 0 dan dasar PPN/PPh jadi minus. calculate_sub_total
    // menghitungnya lalu menjalankan recalculate_vat_details.
    calculate_sub_total(frm);
}

frappe.ui.form.on("Potongan Uang Muka Purchase Invoice", {
    potongan(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (flt(row.potongan) > flt(row.sisa_dp)) {
            frappe.model.set_value(cdt, cdn, "potongan", flt(row.sisa_dp));
            frappe.show_alert({ message: __("Potongan dibatasi sisa DP."), indicator: "orange" });
            return;
        }
        hitung_total_potongan_uang_muka(frm);
    },
    potongan_uang_muka_remove(frm) {
        hitung_total_potongan_uang_muka(frm);
    },
});

function build_diskon_tax_rows(frm) {
    const jumlah_diskon = frm.doc.jumlah_diskon || 0
    const diskon_account = frm._diskon_account
    if (!jumlah_diskon || !diskon_account) return []

    return [{
        charge_type: "Actual",
        category: "Total",
        account_head: diskon_account,
        tax_amount: -jumlah_diskon,
        add_deduct_tax: "Add",
        description: DISKON_MARKER,
    }]
}

function build_pb_tax_rows(frm) {
    return (frm.doc.purchase_invoice_pengeluaran_barang || [])
        .filter(pb => pb.account && pb.amount)
        .map(pb => ({
            charge_type: "Actual",
            category: "Total",
            account_head: pb.account,
            tax_amount: -pb.amount,
            tax_amount_after_discount_amount: -pb.amount,
            add_deduct_tax: "Add",
            description: `${PB_MARKER}${pb.pengeluaran_barang_item || ""}`,
        }));
}


// ─── Charges Purchase Invoice ─────────────────────────────────────────────────

frappe.ui.form.on("Charges Purchase Invoice", {
    account(frm, cdt, cdn) {
        sync_to_taxes(frm);
    },
    total(frm, cdt, cdn) {
        sync_to_taxes(frm);
    },
    keterangan(frm, cdt, cdn) {
        sync_to_taxes(frm);
    },
    charges_purchase_invoice_remove(frm) {
        sync_to_taxes(frm);
    }
});


// ─── Purchase Invoice Advance ─────────────────────────────────────────────────

frappe.ui.form.on("Purchase Invoice Advance", {
    allocated_amount(frm) {
        frm.trigger('set_grand_total_setelah_dp')
    },
    advances_remove(frm) {
        frm.trigger('set_grand_total_setelah_dp')
    }
});

function build_charges_tax_rows(frm) {
    let total_charges = 0;
    const rows = [];

    (frm.doc.charges_purchase_invoice || []).forEach(charge => {
        if (!charge.account || !charge.total) return;

        total_charges += charge.total;
        rows.push({
            charge_type: "Actual",
            category: "Total",
            account_head: charge.account,
            tax_amount: charge.total,
            tax_amount_after_discount_amount: charge.total,
            description: `${CHARGES_MARKER}${charge.keterangan || ""}`,
        });
    });

    frm.set_value("total_charges", total_charges);
    return rows;
}


// ─── Non Voucher Match ────────────────────────────────────────────────────────

frappe.ui.form.on('Non Voucher Match', {
    form_render(frm, cdt, cdn) {
        frm.fields_dict['non_voucher_match'].grid.get_field('coa').get_query = function (doc) {
            return {
                filters: {
                    'company': doc.company,
                    'is_group': 0
                }
            };
        };
    },

    dpp(frm, cdt, cdn) {
        calculate_non_voucher_row(frm, cdt, cdn);
    },

    ppn(frm, cdt, cdn) {
        calculate_non_voucher_row(frm, cdt, cdn);
    },

    pph(frm, cdt, cdn) {
        calculate_non_voucher_row(frm, cdt, cdn);
    },

    persen_ppn(frm, cdt, cdn) {
        calculate_non_voucher_row(frm, cdt, cdn);
    },

    persen_pph(frm, cdt, cdn) {
        calculate_non_voucher_row(frm, cdt, cdn);
    },

    pilih_ppn(frm, cdt, cdn) {
        set_non_voucher_tax_rate(frm, cdt, cdn, "pilih_ppn", "persen_ppn");
    },

    pilih_pph(frm, cdt, cdn) {
        set_non_voucher_tax_rate(frm, cdt, cdn, "pilih_pph", "persen_pph");
    }
});

function toggle_non_voucher_section(frm) {
    if (frm.doc.voucher_type === 'Non Voucher Match') {
        frm.set_df_property('non_voucher_match', 'hidden', 0);
        frm.set_df_property('items', 'hidden', 1);
    } else {
        frm.set_df_property('non_voucher_match', 'hidden', 1);
        frm.set_df_property('items', 'hidden', 0);
    }
    frm.refresh_fields();
}

// Di alur Non Voucher Match, PPN diambil dari kolom PPN tabel Non Voucher Match
// dan ditulis sendiri ke taxes waktu validate. Kalau Pakai PPN ikut menyala,
// baris "PPN 12%" dari tabel PPN ikut masuk ke perhitungan, jadi dimatikan dan
// dikunci selama voucher_type-nya Non Voucher Match.
function toggle_pakai_ppn(frm) {
    const non_voucher = frm.doc.voucher_type === 'Non Voucher Match';

    frm.set_df_property('pakai_ppn', 'read_only', non_voucher ? 1 : 0);

    // Dokumen submitted/cancelled tidak boleh disimpan lagi; mengubah nilainya
    // di sini cuma bikin indicator "Not Saved" yang tidak bisa hilang.
    if (non_voucher && frm.doc.pakai_ppn && frm.doc.docstatus === 0) {
        frm.set_value('pakai_ppn', 0);
    }
}

function toggle_kegiatan_unit_columns(frm) {
    const hidden = frm.doc.invoice_type !== "SPK" ? 1 : 0;

    ["kegiatan", "kegiatan_name", "unit"].forEach(fieldname => {
        frm.fields_dict.items.grid.update_docfield_property(fieldname, "hidden", hidden);
    });

    frm.fields_dict.items.grid.refresh();
}

// Baris PPN yang sudah terisi tipenya, misalnya PPnBM yang terbawa dari PO/PR.
// PPN 12% default hanya diisi kalau belum ada satu pun, supaya tidak menumpuk
// pajak kedua di atas PPN yang sudah dipilih.
function ada_baris_ppn(frm) {
    return (frm.doc.ppn || []).some(row => row.type);
}

async function toggle_ppn_12(frm) {
    const PPN_TYPE = "PPN 12%";

    if (frm.doc.pakai_ppn) {
        if (!ada_baris_ppn(frm)) {
            // percentage di-fetch dari Tax Rate.rate saat simpan; kalau diisi angka
            // lain di sini, hitungan sebelum dan sesudah simpan berbeda.
            const { message } = await frappe.db.get_value("Tax Rate", PPN_TYPE, "rate");
            if (ada_baris_ppn(frm)) return;

            let row = frm.add_child("ppn");
            row.type = PPN_TYPE;
            row.percentage = flt(message && message.rate);
            frm.refresh_field("ppn");
            frm.script_manager.trigger("type", row.doctype, row.name);
            frm.script_manager.trigger("percentage", row.doctype, row.name);
        }
    } else {
        frm.clear_table("ppn");
        frm.refresh_field("ppn");
        frm.trigger('calculate_total_ppn');
        frm.trigger("calculate_total_pph_lainnya");
        sync_to_taxes(frm);
    }
}

function set_coa_filter(frm) {
    frm.set_query('coa', 'non_voucher_match', function (doc) {
        return {
            filters: {
                'company': doc.company,
                'is_group': 0
            }
        };
    });
}

function process_non_voucher_entries(frm) {
    if (!frm.doc.non_voucher_match || frm.doc.non_voucher_match.length === 0) return;

    if (!frm.doc.company) {
        frappe.throw(__('Please select a Company first'));
        return;
    }

    frappe.call({
        method: 'frappe.client.get',
        args: { doctype: 'Company', name: frm.doc.company },
        async: false,
        callback(r) {
            if (!r.message) return;
            let company = r.message;

            if (!company.account_default_item) {
                frappe.throw(__('Account Default Item is not set in Company'));
                return;
            }
            if (!company.ppn_account) {
                frappe.throw(__('PPN Account is not set in Company'));
                return;
            }
            if (!company.pph_account) {
                frappe.throw(__('PPh Account is not set in Company'));
                return;
            }

            // Bangun dulu data items/taxes yang seharusnya ada, tanpa
            // menyentuh frm.doc, supaya bisa dibandingkan dengan data yang
            // sudah ada. clear_table + add_child SELALU membuat form dirty
            // walau isinya sama persis, dan validate() ini juga jalan saat
            // submit, sehingga tiap submit selalu mengubah dokumen lagi dan
            // memaksa save ulang tanpa henti. Rebuild hanya dilakukan kalau
            // datanya benar-benar berbeda.
            let new_items = [];
            let total_ppn = 0;
            let total_pph = 0;

            frm.doc.non_voucher_match.forEach((nv_row) => {
                new_items.push({
                    item_code: company.account_default_item,
                    item_name: company.account_default_item,
                    description: nv_row.description || 'Non Voucher Entry',
                    qty: 1,
                    rate: nv_row.dpp || 0,
                    amount: nv_row.dpp || 0,
                    uom: "Nos",
                    expense_account: nv_row.coa,
                });

                total_ppn += (nv_row.ppn || 0);
                total_pph += (nv_row.pph || 0);
            });

            const kept_taxes = (frm.doc.taxes || []).filter(
                row => (row.description || "").startsWith(CHARGES_MARKER)
            );

            // Description-nya wajib ber-marker: make_tax_gl_entries() di
            // sth/overrides/purchase_invoice.py hanya membuat GL Entry untuk
            // baris taxes yang description-nya ber-marker. Tanpa itu PPN dan
            // PPh tidak pernah masuk jurnal, padahal keduanya ikut menambah
            // grand_total di sisi hutang, sehingga debit != kredit.
            let new_tax_rows = [];
            if (total_ppn != 0) {
                new_tax_rows.push({
                    charge_type: 'Actual',
                    add_deduct_tax: 'Add',
                    category: 'Total',
                    account_head: company.ppn_account,
                    description: `${PPN_MARKER}Non Voucher Match`,
                    tax_amount: total_ppn,
                    tipe_pajak: "PPN",
                });
            }
            if (total_pph != 0) {
                new_tax_rows.push({
                    charge_type: 'Actual',
                    add_deduct_tax: 'Add',
                    category: 'Total',
                    account_head: company.pph_account,
                    description: `${PPH_LAINNYA_MARKER}Non Voucher Match`,
                    tax_amount: -total_pph,
                    tipe_pajak: "PPH",
                });
            }

            const current_taxes = (frm.doc.taxes || []).filter(
                row => !(row.description || "").startsWith(CHARGES_MARKER)
            );

            const item_fields = ["item_code", "description", "qty", "rate", "amount", "uom", "expense_account"];
            const tax_fields = ["charge_type", "account_head", "description", "tax_amount", "tipe_pajak"];

            const needs_rebuild =
                !rows_match(frm.doc.items, new_items, item_fields) ||
                !rows_match(current_taxes, new_tax_rows, tax_fields);

            if (!needs_rebuild) return;

            frm.clear_table('items');
            frm.doc.taxes = kept_taxes;

            new_items.forEach((data) => Object.assign(frm.add_child('items'), data));
            new_tax_rows.forEach((data) => Object.assign(frm.add_child('taxes'), data));

            frm.refresh_field('items');
            frm.refresh_field('taxes');
        }
    });
}

function rows_match(existing, incoming, fields) {
    const rows = existing || [];
    if (rows.length !== incoming.length) return false;

    return rows.every((row, i) =>
        fields.every((f) => {
            const a = row[f];
            const b = incoming[i][f];
            // Server membulatkan angka taxes ke presisi field (round_floats_in
            // ERPNext), jadi dibandingkan di presisi itu juga.
            return typeof a === "number" || typeof b === "number"
                ? flt(a || 0, precision(f, row)) === flt(b || 0, precision(f, row))
                : (a || "") === (b || "");
        })
    );
}

function calculate_non_voucher_row(frm, cdt, cdn) {
    calculate_ppn_from_percentage(frm, cdt, cdn);
    calculate_pph_from_percentage(frm, cdt, cdn);
    let row = locals[cdt][cdn];

    row.dpp_nilai_lainnya = (flt(row.dpp) * 11) / 12;

    row.total = (row.dpp || 0) + (row.ppn || 0) - (row.pph || 0);
    set_non_voucher_base_amounts(row, frm.doc.conversion_rate);
    frm.refresh_field('non_voucher_match');
}

// Kembaran NON_VOUCHER_BASE_FIELDS di sth/overrides/purchase_invoice.py.
// Server yang jadi patokan waktu validate; hitungan di sini cuma supaya
// angkanya sudah kelihatan benar sebelum dokumen disimpan.
const NON_VOUCHER_BASE_FIELDS = {
    dpp: "base_dpp",
    dpp_nilai_lainnya: "base_dpp_nilai_lainnya",
    ppn: "base_ppn",
    pph: "base_pph",
    total: "base_total",
};

function set_non_voucher_base_amounts(row, conversion_rate) {
    const rate = flt(conversion_rate) || 1;
    for (const [field, base_field] of Object.entries(NON_VOUCHER_BASE_FIELDS)) {
        row[base_field] = flt(row[field] || 0) * rate;
    }
}

function refresh_non_voucher_base_amounts(frm) {
    const rows = frm.doc.non_voucher_match || [];
    if (!rows.length) return;

    rows.forEach((row) => set_non_voucher_base_amounts(row, frm.doc.conversion_rate));
    frm.refresh_field('non_voucher_match');
}

// Kembaran VAT_TOTAL_BASE_FIELDS di sth/overrides/purchase_invoice.py, untuk
// alur Voucher Match.
const VAT_TOTAL_BASE_FIELDS = {
    total_ppn: "base_total_ppn",
    total_pph_lainnya: "base_total_pph_lainnya",
};

function refresh_base_vat_totals(frm) {
    const rate = flt(frm.doc.conversion_rate) || 1;
    for (const [field, base_field] of Object.entries(VAT_TOTAL_BASE_FIELDS)) {
        frm.set_value(base_field, flt(flt(frm.doc[field] || 0) * rate, precision(base_field, frm.doc)));
    }
}

// Kolom ppn/pph read-only dan persen_ppn/persen_pph diisi dari Tax Rate, jadi
// nilainya selalu turunan dari persen. Dihitung tanpa syarat supaya rate 0 atau
// Tax Rate yang dikosongkan ikut menihilkan ppn/pph, bukan meninggalkan angka
// dari pilihan sebelumnya.
function calculate_ppn_from_percentage(frm, cdt, cdn) {
    let row = locals[cdt][cdn];
    row.ppn = (flt(row.dpp) * flt(row.persen_ppn)) / 100;
}

function calculate_pph_from_percentage(frm, cdt, cdn) {
    let row = locals[cdt][cdn];
    row.pph = (flt(row.dpp) * flt(row.persen_pph)) / 100;
}

// fetch_from "pilih_ppn.rate" baru terisi waktu dokumen disimpan, dan waktu
// nilainya masuk tidak ada yang menghitung ulang barisnya -- persen tetap 0 dan
// ppn/pph tidak berubah. Ambil rate-nya sendiri begitu Tax Rate dipilih, lalu
// hitung ulang baris itu.
function set_non_voucher_tax_rate(frm, cdt, cdn, link_field, rate_field) {
    const row = locals[cdt][cdn];
    const tax_rate = row[link_field];

    if (!tax_rate) {
        row[rate_field] = 0;
        calculate_non_voucher_row(frm, cdt, cdn);
        return;
    }

    frappe.db.get_value("Tax Rate", tax_rate, "rate").then((r) => {
        // Barisnya bisa sudah dihapus atau Tax Rate-nya diganti lagi sebelum
        // request ini selesai.
        const current = locals[cdt][cdn];
        if (!current || current[link_field] !== tax_rate) return;

        current[rate_field] = flt(r.message && r.message.rate);
        calculate_non_voucher_row(frm, cdt, cdn);
    });
}


// ─── Helper Functions ─────────────────────────────────────────────────────────

async function _get_tax_rate_account(tax_rate_name, tipe) {
    try {
        const doc = await frappe.xcall("frappe.client.get", {
            doctype: "Tax Rate",
            name: tax_rate_name,
        });
        const match = (doc.tax_rate_account || []).find(r.tipe == tipe
        );
        return match?.account || null;
    } catch (e) {
        console.warn(`_get_tax_rate_account: gagal fetch Tax Rate "${tax_rate_name}"`, e);
        return null;
    }
}

const PPH_LAINNYA_MARKER = "__from_pph_lainnya__";

function build_pph_lainnya_tax_rows(frm) {
    return (frm.doc.pph_lainnya || [])
        .filter(row => row.amount && row.type)
        .map(row => ({
            account_head: row.account,
            charge_type: "Actual",
            add_deduct_tax: "Add",
            category: "Total",
            tax_amount: row.amount * -1 || 0,
            description: `${PPH_LAINNYA_MARKER}${row.type || ""}`,
        }));
}

const PPN_MARKER = "__from_ppn__";

function build_ppn_tax_rows(frm) {
    return (frm.doc.ppn || [])
        .filter(row => row.amount && row.type)
        .map(row => ({
            account_head: row.account,
            charge_type: "Actual",
            add_deduct_tax: "Add",
            category: "Total",
            tax_amount: row.amount || 0,
            description: `${PPN_MARKER}${row.type || ""}`,
        }));
}

const REF_TAX_MARKER = "__from_ref_tax__";

// __ref_tax diisi async oleh get_tax_template, jadi saat form baru dibuka cache-nya
// masih kosong ketika refresh menjalankan sync_to_taxes. Selama itu akun baris lama
// dipakai (sama dengan retensi), kalau tidak baris ref_tax dibuang lalu dibangun
// ulang dan form langsung dirty.
function build_ref_tax_rows(frm) {
    // frappe.refererence baru di-provide get_tax_template; sync_to_taxes bisa jalan duluan.
    const ref_tax = frappe.refererence?.__ref_tax || {}
    const field_map = [
        { key: "Ongkos Angkut", value: frm.doc.total_biaya_ongkos_angkut, add_deduct: "Add" },
        { key: "PPH 22", value: frm.doc.pph_22, add_deduct: "Add" },
        { key: "PBBKB", value: frm.doc.pbbkb, add_deduct: "Add" },
        { key: "Cost", value: frm.doc.cost, add_deduct: "Add" },
    ]

    const rows = []
    for (const { key, value, add_deduct } of field_map) {
        const lama = (frm.doc.taxes || []).find(t => t.description === `${REF_TAX_MARKER}${key}`)
        const akun = ref_tax[key]?.account || lama?.account_head
        if (!akun) continue

        rows.push({
            account_head: akun,
            charge_type: "Actual",
            add_deduct_tax: add_deduct,
            category: "Total",
            tax_amount: value || 0,
            description: `${REF_TAX_MARKER}${key}`,
        })
    }
    return rows
}

function calculate_sub_total(frm) {
    let sub_total = 0;
    if (frm.doc.voucher_type === "Non Voucher Match") {
        sub_total = (frm.doc.non_voucher_match || []).reduce((sum, r) => sum + (r.total || 0), 0);
    } else {
        const total_items = (frm.doc.items || []).reduce((sum, r) => sum + (r.amount || 0), 0);
        const total_charges = (frm.doc.charges_purchase_invoice || []).reduce((sum, r) => sum + (r.total || 0), 0);
        const total_pb = (frm.doc.purchase_invoice_pengeluaran_barang || []).reduce((sum, r) => sum + (r.amount || 0), 0);
        sub_total = total_items + total_charges - total_pb;
    }
    frm.set_value("sub_total", flt(sub_total, precision("sub_total", frm.doc)));

    // frm.set_value('jumlah_diskon', ...) di handler sub_total() hanya memicu
    // trigger jumlah_diskon->recalculate_vat_details kalau nilainya berubah.
    // Kalau diskon 0%, nilainya tetap sama sehingga tabel ppn/pph_lainnya
    // tidak ikut ter-update saat qty/amount items berubah. Panggil langsung
    // di sini supaya selalu tersinkron.
    frm.trigger('recalculate_vat_details');
}

function _apply_credit_to_filter(frm) {
    if (frm.doc.invoice_type === "Leasing") {
        frm.set_query("credit_to", () => ({
            filters: {
                account_number: ["in", ["2212001", "2141101"]],
                company: frm.doc.company,
            },
        }));
    } else {
        frm.set_query("credit_to", () => ({
            filters: {
                account_type: "Payable",
                is_group: 0,
                company: frm.doc.company,
            },
        }));
    }
    frm.refresh_field("credit_to");
}

// Memecah satu baris item jadi dua berdasarkan amount; sisanya tetap di baris asal
// sehingga totalnya tidak berubah. Dua cara:
// - Qty Tetap: qty kedua baris sama dengan baris asal, rate = amount / qty, jadi
//   amount-nya persis. Rate jadi beda dari PO/BAPP, maka kedua baris ditandai
//   pecah_amount supaya lolos cek maintain_same_rate; penagihan PO tetap dihitung
//   dari amount sehingga billed-nya penuh.
// - Qty Proporsional: rate tetap, qty dibagi proporsional lalu dibulatkan ke
//   presisi qty, jadi amount baris baru bisa sedikit meleset dari yang diketik.
const PECAH_QTY_TETAP = "Qty Tetap (Jasa)";
const PECAH_QTY_PROPORSIONAL = "Qty Proporsional";

function show_pecah_dialog(frm) {
    const rows = (frm.doc.items || []).filter((r) => flt(r.qty) > 0 && flt(r.amount) > 0);
    if (!rows.length) {
        frappe.msgprint("Tidak ada item untuk dipecah.");
        return;
    }

    const get_row = () => rows.find((r) => r.name === dialog.get_value("item_row"));

    const pecahan = (row, amount_pecah, cara) => {
        const amount_precision = precision("amount", row);

        if (cara === PECAH_QTY_TETAP) {
            const rate_precision = precision("rate", row);
            const rate_baru = flt(flt(amount_pecah) / row.qty, rate_precision);
            const rate_sisa = flt((row.amount - flt(amount_pecah)) / row.qty, rate_precision);
            return {
                qty_baru: row.qty,
                rate_baru,
                amount_baru: flt(row.qty * rate_baru, amount_precision),
                qty_sisa: row.qty,
                rate_sisa,
                amount_sisa: flt(row.qty * rate_sisa, amount_precision),
            };
        }

        const qty_precision = precision("qty", row);
        const qty_baru = flt((row.qty * flt(amount_pecah)) / row.amount, qty_precision);
        const qty_sisa = flt(row.qty - qty_baru, qty_precision);
        return {
            qty_baru,
            rate_baru: row.rate,
            amount_baru: flt(qty_baru * row.rate, amount_precision),
            qty_sisa,
            rate_sisa: row.rate,
            amount_sisa: flt(qty_sisa * row.rate, amount_precision),
        };
    };

    const hitung = () => {
        const row = get_row();
        if (row) dialog.set_values(pecahan(row, dialog.get_value("amount_pecah"), dialog.get_value("cara")));
    };

    const dialog = new frappe.ui.Dialog({
        title: "Pecah Item",
        fields: [
            {
                label: "Pilih Item",
                fieldname: "item_row",
                fieldtype: "Select",
                options: rows.map((r) => ({
                    label: `${r.idx}. ${r.item_name || r.item_code} — Qty ${r.qty} — ${format_currency(r.amount, frm.doc.currency)}`,
                    value: r.name,
                })),
                default: rows[0].name,
                reqd: 1,
                change() {
                    const row = get_row();
                    if (!row) return;
                    dialog.set_values({ qty_asal: row.qty, rate: row.rate, amount_asal: row.amount });
                    hitung();
                },
            },
            {
                label: "Cara Pecah",
                fieldname: "cara",
                fieldtype: "Select",
                options: [PECAH_QTY_TETAP, PECAH_QTY_PROPORSIONAL],
                default: frm.doc.update_stock ? PECAH_QTY_PROPORSIONAL : PECAH_QTY_TETAP,
                read_only: frm.doc.update_stock ? 1 : 0,
                reqd: 1,
                change: hitung,
            },
            { fieldtype: "Section Break" },
            { label: "Qty", fieldname: "qty_asal", fieldtype: "Float", read_only: 1 },
            { fieldtype: "Column Break" },
            { label: "Rate", fieldname: "rate", fieldtype: "Currency", options: "currency", read_only: 1 },
            { fieldtype: "Column Break" },
            { label: "Amount", fieldname: "amount_asal", fieldtype: "Currency", options: "currency", read_only: 1 },
            { fieldtype: "Section Break", label: "Baris Baru" },
            {
                label: "Amount Dipecah",
                fieldname: "amount_pecah",
                fieldtype: "Currency",
                options: "currency",
                reqd: 1,
                change: hitung,
            },
            { fieldtype: "Column Break" },
            { label: "Qty", fieldname: "qty_baru", fieldtype: "Float", read_only: 1 },
            { label: "Rate", fieldname: "rate_baru", fieldtype: "Currency", options: "currency", read_only: 1 },
            { fieldtype: "Column Break" },
            { label: "Amount Jadi", fieldname: "amount_baru", fieldtype: "Currency", options: "currency", read_only: 1 },
            { fieldtype: "Section Break", label: "Sisa di Baris Asal" },
            { label: "Qty", fieldname: "qty_sisa", fieldtype: "Float", read_only: 1 },
            { fieldtype: "Column Break" },
            { label: "Rate", fieldname: "rate_sisa", fieldtype: "Currency", options: "currency", read_only: 1 },
            { fieldtype: "Column Break" },
            { label: "Amount", fieldname: "amount_sisa", fieldtype: "Currency", options: "currency", read_only: 1 },
            { fieldname: "currency", fieldtype: "Data", hidden: 1, default: frm.doc.currency },
        ],
        primary_action_label: "Pecah",
        async primary_action(values) {
            const row = get_row();
            if (!row) return;

            const qty_tetap = values.cara === PECAH_QTY_TETAP;
            const p = pecahan(row, values.amount_pecah, values.cara);
            if (p.qty_baru <= 0 || p.qty_sisa <= 0 || p.amount_baru <= 0 || p.amount_sisa <= 0) {
                frappe.msgprint("Amount dipecah harus lebih dari 0 dan kurang dari amount item, dan qty kedua baris tidak boleh jadi 0.");
                return;
            }

            const received_ikut_qty = flt(row.received_qty) === flt(row.qty);

            // Salin seluruh field baris asal supaya project, kegiatan, gudang dan
            // referensi PO/BAPP/Proposal ikut; field yang bergantung qty/rate diisi ulang.
            const new_row = frm.add_child("items");
            const lewati = new Set(["name", "idx", "doctype", "parent", "parentfield", "parenttype", "docstatus",
                "owner", "creation", "modified", "modified_by"]);
            for (const [key, value] of Object.entries(row)) {
                if (!lewati.has(key) && !key.startsWith("__")) new_row[key] = value;
            }
            new_row.qty = p.qty_baru;
            new_row.stock_qty = flt(p.qty_baru * flt(new_row.conversion_factor || 1), precision("stock_qty", new_row));
            new_row.amount = p.amount_baru;
            if (received_ikut_qty) new_row.received_qty = p.qty_baru;

            // Baris baru diletakkan tepat di bawah baris asal.
            frm.doc.items = frm.doc.items.filter((r) => r !== new_row);
            frm.doc.items.splice(frm.doc.items.indexOf(row) + 1, 0, new_row);
            frm.doc.items.forEach((r, i) => (r.idx = i + 1));

            if (qty_tetap) {
                // Diisi langsung tanpa set_value: handler rate erpnext akan mengubah
                // selisih rate terhadap price_list_rate jadi diskon/margin. price_list_rate
                // disamakan supaya pricing rule tidak mengembalikan rate PO.
                for (const [r, rate, amount] of [[new_row, p.rate_baru, p.amount_baru], [row, p.rate_sisa, p.amount_sisa]]) {
                    Object.assign(r, {
                        rate,
                        price_list_rate: rate,
                        discount_percentage: 0,
                        discount_amount: 0,
                        margin_rate_or_amount: 0,
                        rate_with_margin: 0,
                        amount,
                        pecah_amount: 1,
                    });
                }
            } else {
                const sisa = { qty: p.qty_sisa };
                if (received_ikut_qty) sisa.received_qty = p.qty_sisa;
                await frappe.model.set_value(row.doctype, row.name, sisa);
            }

            frm.refresh_field("items");
            calculate_sub_total(frm);
            frm.trigger("calculate_taxes_and_totals");
            frm.dirty();
            frappe.show_alert({ message: "Item berhasil dipecah.", indicator: "green" });
            dialog.hide();
        },
    });

    dialog.show();
    dialog.fields_dict.item_row.df.change();
}

function show_pb_dialog(frm, bapp) {
    frappe.call({
        method: "sth.legal.doctype.bapp.bapp.get_unclaimed_pengeluaran_barang_items",
        args: { bapp },
        callback(r) {
            const items = r.message || [];
            if (!items.length) return;

            const fmt = (val) => frappe.format(val, { fieldtype: "Currency" });

            const rows = items
                .map(
                    (item, idx) => `
                    <tr>
                        <td class="text-center">
                            <input type="checkbox" class="pb-check" data-idx="${idx}" checked />
                        </td>
                        <td>${item.kode_barang}</td>
                        <td>${item.item_name}</td>
                        <td class="text-right">${item.jumlah} ${item.satuan || ""}</td>
                        <td class="text-right">${fmt(item.rate)}</td>
                        <td class="text-right">${fmt(item.amount)}</td>
                    </tr>`
                )
                .join("");

            const d = new frappe.ui.Dialog({
                title: __("Pengeluaran Barang Belum Ditagihkan"),
                fields: [
                    {
                        fieldtype: "HTML",
                        options: `
                            <div style="overflow-x:auto">
                                <table class="table table-bordered table-condensed" style="font-size:12px">
                                    <thead class="grid-heading-row">
                                        <tr>
                                            <th style="width:40px">
                                                <input type="checkbox" id="pb-check-all" checked />
                                            </th>
                                            <th>Kode Barang</th>
                                            <th>Nama Barang</th>
                                            <th class="text-right">Qty</th>
                                            <th class="text-right">Rate</th>
                                            <th class="text-right">Amount</th>
                                        </tr>
                                    </thead>
                                    <tbody>${rows}</tbody>
                                </table>
                            </div>`,
                    },
                ],
                primary_action_label: __("Tambahkan"),
                primary_action() {
                    const selected = [];
                    d.$wrapper.find(".pb-check:checked").each(function () {
                        selected.push(items[parseInt($(this).data("idx"))]);
                    });

                    if (!selected.length) {
                        frappe.msgprint(__("Pilih minimal satu item."));
                        return;
                    }

                    selected.forEach((item) => {
                        const row = frm.add_child("purchase_invoice_pengeluaran_barang");
                        row.kode_barang = item.kode_barang;
                        row.nama_barang = item.item_name;
                        row.qty = item.jumlah;
                        row.rate = item.rate;
                        row.amount = item.amount;
                        row.account = item.account;
                        row.pengeluaran_barang_item = item.name;
                    });

                    frm.refresh_field("purchase_invoice_pengeluaran_barang");
                    calculate_sub_total(frm);
                    sync_to_taxes(frm);
                    d.hide();
                },
            });

            d.show();

            d.$wrapper.find("#pb-check-all").on("change", function () {
                d.$wrapper.find(".pb-check").prop("checked", this.checked);
            });
        },
    });
}

// Tombol Get Items From > Delivery Order: jalan pintas untuk invoice ongkos
// angkut transportir. Mengisi tipe invoice dan nomor DO, lalu tarikan KG-nya
// dikerjakan handler document_no seperti kalau DO dipilih langsung di field.
// Supplier PI ditimpa transportir DO di tarik_kg_do.
function pilih_do_ongkos_angkut(frm) {
    const dialog = new frappe.ui.Dialog({
        title: __("Ambil dari Delivery Order"),
        fields: [
            {
                label: __("Komoditi"),
                fieldname: "komoditi",
                fieldtype: "Link",
                options: "Komoditi",
                // DO yang sudah dipilih bisa jadi bukan komoditi ini lagi.
                onchange: () => dialog.set_value("delivery_order", ""),
            },
            {
                label: __("Delivery Order"),
                fieldname: "delivery_order",
                fieldtype: "Link",
                options: "Delivery Order",
                reqd: 1,
                get_query: () => ({
                    query: "sth.buying_sth.custom.ongkos_angkut_transportir.query_do_transportir",
                    filters: {
                        company: frm.doc.company,
                        komoditi: dialog.get_value("komoditi"),
                    },
                }),
            },
        ],
        primary_action_label: __("Ambil"),
        async primary_action(values) {
            dialog.hide()

            // document_type diisi sendiri, jangan menunggu fetch dari invoice_type:
            // handler document_type mengosongkan document_no.
            await frm.set_value({
                invoice_type: "Ongkos Angkut Transportir",
                document_type: "Delivery Order",
            })

            if (frm.doc.document_no == values.delivery_order) {
                frm.events.tarik_kg_do(frm)
            } else {
                await frm.set_value("document_no", values.delivery_order)
            }
        },
    })
    dialog.show()
}

async function showTrainingEventSelector(frm) {
    // if (!(frm.doc.supplier)) {
    //     frappe.msgprint(__("Lengkapi Supplier terlebih dahulu."));
    //     return;
    // }

    const fields = [
        { fieldtype: 'Link', fieldname: 'name', label: 'No. Training Event', in_list_view: true },
        { fieldtype: 'Data', fieldname: 'supplier_name', label: 'Nama Supplier', in_list_view: true },
        { fieldtype: 'Link', fieldname: 'supplier', label: 'Supplier', hidden: 1 },
        { fieldtype: 'Date', fieldname: 'custom_posting_date', label: 'Posting Date', in_list_view: true },
    ];

    let d = new frappe.ui.Dialog({
        title: 'Select Training Event',
        size: 'large',
        fields: [
            {
                label: 'Training Event',
                fieldname: 'table_training_event',
                fieldtype: 'Table',
                cannot_add_rows: true,
                in_place_edit: false,
                fields: fields
            }
        ],
        primary_action_label: 'Submit',
        async primary_action() {
            const selected_items = d.fields_dict.table_training_event.grid.get_selected_children();

            if (selected_items.length != 1) {
                frappe.throw("Select Only One Training Event")
            }

            const training_events = selected_items.map(r => r.name);
            const consting_items = await frappe.call({
                method: "sth.overrides.purchase_invoice.get_item_costing_in_training_events",
                args: { training_events: training_events },
                freeze: true,
                freeze_message: "Mengambil costing training event...",
            });

            // for (const costing of consting_items.message) {
            //     frm.add_child("items", {
            //         item_code: costing.item,
            //         item_name: costing.item_code,
            //         qty: 1,
            //         uom: costing.stock_uom,
            //         rate: costing.total_amount,
            //         base_rate: costing.total_amount,
            //         amount: costing.total_amount,
            //         base_amount: costing.total_amount,
            //         keterangan: costing.expense_type,
            //     })
            // }

            // frm.fields_dict.items.grid.update_docfield_property("custom_receipt_attachment", "hidden", false);
            // console.log(selected_items[0].name)
            // frm.set_value("document_type", "Training Event");
            // frm.set_value("document_no", selected_items[0].name);
            // frm.set_value("invoice_type", "Jasa Pelatihan");
            // frm.set_value("supplier", selected_items[0].supplier);
            // frm.refresh_field("items");
            // frm.doc.document_no = selected_items[0].name
            // frm.refresh_field("document_no")
            // frm.trigger("calculate_taxes_and_totals");

            d.hide();

            await showPPHSelector(
                frm,
                selected_items[0],
                consting_items.message
            );
        }
    });

    const training_events = await frappe.call({
        method: "sth.overrides.purchase_invoice.get_all_training_event",
        args: {},
    });

    if (training_events.message) {
        d.fields_dict.table_training_event.df.data = training_events.message;
        d.fields_dict.table_training_event.refresh();
    }
    frm.clear_table("items");
    d.show();
}

async function showPPHSelector(frm, selected_training_event, costing_items) {

    console.log("test " + selected_training_event.name);

    const pph_dialog = new frappe.ui.Dialog({
        title: "Pilih Item PPh",
        size: "large",
        fields: [
            {
                fieldtype: "Table",
                fieldname: "table_pph",
                label: "Item PPh",
                cannot_add_rows: true,
                in_place_edit: true,
                fields: [
                    {
                        fieldtype: "Data",
                        fieldname: "expense_type",
                        label: "Expense Type",
                        read_only: 1,
                        in_list_view: 1
                    },
                    {
                        fieldtype: "Currency",
                        fieldname: "total_amount",
                        label: "Amount",
                        read_only: 1,
                        in_list_view: 1
                    },
                    {
                        fieldtype: "Check",
                        fieldname: "pph",
                        label: "PPh",
                        in_list_view: 1
                    }
                ]
            }
        ],
        primary_action_label: "Submit",
        primary_action: async function () {

            frm.clear_table("items");

            const rows = pph_dialog.fields_dict.table_pph.df.data;

            rows.forEach(r => {

                frm.add_child("items", {
                    item_code: r.item,
                    item_name: r.item_code,
                    qty: 1,
                    uom: r.stock_uom,
                    rate: r.total_amount,
                    base_rate: r.total_amount,
                    amount: r.total_amount,
                    base_amount: r.total_amount,
                    keterangan: r.expense_type,
                    pph: r.pph ? 1 : 0
                });

            });

            frm.fields_dict.items.grid.update_docfield_property(
                "custom_receipt_attachment",
                "hidden",
                false
            );

            await frm.set_value("supplier", selected_training_event.supplier);

            await frm.set_value("unit", selected_training_event.unit);

            await frm.set_value("document_type", "Training Event");

            await frm.set_value("invoice_type", "Jasa Pelatihan");

            await frm.set_value("document_no", selected_training_event.name);

            frm.refresh_field("items");
            frm.refresh_field("document_no");

            frm.trigger("calculate_taxes_and_totals");

            pph_dialog.hide();
        }
    });

    pph_dialog.fields_dict.table_pph.df.data = costing_items;
    pph_dialog.fields_dict.table_pph.refresh();

    pph_dialog.show();
}

// Tombol Get Items From > Retensi Proposal: PI baru yang membayar sisa retensi
// semua PI termin satu Proposal (lihat legal/custom/pembayaran_retensi.py). Isinya
// dibuat server, form ini diganti dokumen hasilnya.
function pilih_proposal_retensi(frm) {
    const dialog = new frappe.ui.Dialog({
        title: __("Pembayaran Retensi"),
        fields: [
            {
                label: __("Proposal"),
                fieldname: "proposal",
                fieldtype: "Link",
                options: "Proposal",
                reqd: 1,
                get_query: () => ({
                    filters: Object.assign(
                        { docstatus: 1 },
                        frm.doc.company ? { company: frm.doc.company } : {},
                        frm.doc.supplier ? { supplier: frm.doc.supplier } : {},
                    ),
                }),
            },
        ],
        primary_action_label: __("Ambil"),
        primary_action(values) {
            dialog.hide()

            frappe.call({
                method: "sth.legal.custom.pembayaran_retensi.make_pembayaran_retensi",
                args: { proposal: values.proposal },
                freeze: true,
                callback(r) {
                    if (!r.message) return
                    const doclist = frappe.model.sync(r.message)
                    frappe.set_route("Form", doclist[0].doctype, doclist[0].name)
                },
            })
        },
    })

    dialog.show()
}
