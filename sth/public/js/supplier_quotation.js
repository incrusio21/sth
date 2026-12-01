frappe.ui.form.on("Supplier Quotation", {
    setup(frm) {
        // sth.form.override_class_function(frm.cscript, "calculate_totals", () => {
        //     frm.trigger("set_value_dpp_and_taxes")
        // })

        sth.form.override_class_function(frm.cscript, "refresh", () => {
            frm.trigger("create_custom_buttons")
            frm.set_df_property("supplier_name", "hidden", 1)
        })

        frm.set_query("type", "pph_lainnya", function (doc) {
            return {
                filters: {
                    name: ["like", "%PPh%"]
                }
            }
        })

        // ERPNext tidak memfilter cost center baris items SQ per company
        frm.set_query("cost_center", "items", function (doc) {
            return {
                filters: {
                    company: doc.company,
                    is_group: 0
                }
            }
        })

        frm.set_query("lokasi_pengiriman", function (doc) {
            return {
                filters: {
                    company: doc.company
                }
            }
        })

    },
    onload(frm) {
        if (frm.is_new()) {
            frm.set_value("apply_discount_on", "Net Total")
        }
    },
    refresh(frm) {
        frm.trigger('get_tax_template')
        frm.page.btn_secondary.hide()
        sth.form.toggle_pph_22(frm)
        if (frm.doc.workflow_state == "Approved") {
            frm.add_custom_button(__("Re open"), function () {
                let rfq = frm.doc.items[0].request_for_quotation
                frappe.xcall("sth.custom.supplier_quotation.reopen_rfq", { name: rfq, freeze: true })
                    .then((res) => {
                        // console.log("Oke")
                        frm.reload_doc()
                    })
            })
        } else {
            frm.remove_custom_button(__("Re open"))
        }
    },

    validate(frm) {
        if (frm.doc.docstatus == 0) {
            sync_to_taxes(frm)
        }
    },

    company(frm) {
        frm.trigger('get_tax_template')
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

    is_pph_22(frm) {
        sth.form.enforce_pph_22(frm)

        if (!frm.doc.is_pph_22) {
            frm.set_value('pph_22', 0)
        }
    },

    items_remove(frm) {
        sth.form.toggle_pph_22(frm)
    },

    get_tax_template(frm) {
        frappe.provide('frappe.refererence.__ref_tax')
        // Cache akun dipakai bersama PO/SQ sepanjang sesi browser; kalau dibuat untuk
        // company lain, buang supaya tidak memasang akun company yang salah.
        const ref_lama = window.sth?.ref_tax?.reset_jika_beda_company(frm.doc.company) || {}
        if (Object.keys(frappe.refererence.__ref_tax).length === 0) {
            if (!frm.doc.company) {
                return
            }

            const company = frm.doc.company
            frappe.xcall("sth.custom.supplier_quotation.get_taxes_template", { "company": company }).then((res) => {
                // jawaban untuk company yang sudah diganti lagi: abaikan
                if (company !== frm.doc.company) return
                frappe.refererence.__ref_tax = {}
                frappe.refererence.__ref_tax_company = company
                const ada_baris = (frm.doc.taxes || []).length > 0
                for (const row of res) {
                    if (frm.is_new() && !ada_baris) {
                        let taxes = frm.add_child('taxes')
                        taxes.account_head = row.account
                        taxes.add_deduct_tax = "Add"
                        taxes.charge_type = "Actual"
                        frm.script_manager.trigger(taxes.doctype, taxes.name, "account_head")
                    }

                    frappe.refererence.__ref_tax[row.type] = row
                }

                window.sth?.ref_tax?.ganti_akun_company(frm, ref_lama)

                // Referensinya baru ada sekarang, jadi angka yang sudah telanjur
                // diketik sebelum ini belum sempat mendarat di tabel taxes.
                // sync_to_taxes(frm)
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

    set_value_dpp_and_taxes(frm) {
        frm.doc.dpp = frm.doc.net_total
        frm.doc.pph = frm.doc.taxes_and_charges_deducted
        for (const row of frm.doc.taxes) {
            if (row.account_head == frm._default_coa.ppn) {
                frm.doc.ppn = row.tax_amount
            }
        }
        frm.doc.biaya_lainnya = frm.doc.taxes_and_charges_added - frm.doc.ppn
        frm.refresh_fields()
    },

    create_custom_buttons(frm) {
        frm.remove_custom_button("Material Request", "Get Items From")
        frm.remove_custom_button("Request for Quotation", "Get Items From")
        if (frm.doc.docstatus === 0) {
            btn_get_material_request(frm)
            btn_get_rfq(frm)
        }
    }
})


frappe.ui.form.on("Supplier Quotation Item", {
    item_code(frm) {
        sth.form.toggle_pph_22(frm)
    },

    item_name(frm) {
        sth.form.toggle_pph_22(frm)
    }
})


// Handler child table disimpan per child doctype, bukan per parent. VAT Detail
// juga dipakai Purchase Invoice, Purchase Order, BAPP dan Proposal, jadi begitu
// salah satunya dibuka handlernya ikut jalan di form lain. Kembarannya ada di
// script doctype-doctype itu.
function hanya_untuk_doctype(doctypes, handlers) {
    doctypes = [].concat(doctypes)
    return Object.fromEntries(Object.entries(handlers).map(([event, handler]) => [
        event,
        function (frm, ...args) {
            if (doctypes.includes(frm.doctype)) return handler.call(this, frm, ...args)
        },
    ]))
}

frappe.ui.form.on("VAT Detail", hanya_untuk_doctype("Supplier Quotation", {
    pph_lainnya_add(frm, dt, dn) {
        let row = locals[dt][dn]
        const tax = frm.add_child("taxes")
        tax.add_deduct_tax = "Add"
        tax.charge_type = "Actual"

        frappe.model.set_value(dt, dn, {
            "ref_child_doc": tax.doctype,
            "ref_child_name": tax.name
        })

    },

    type(frm, dt, dn) {
        let row = locals[dt][dn]

        if (!frm.doc.company) {
            frappe.throw("Silahkan isi company lebih dahulu")
        }
        frappe.xcall("sth.custom.supplier_quotation.get_account_tax_rate", { name: row.type, company: frm.doc.company }).then((res) => {
            frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "account_head", res)
            frm.script_manager.trigger(row.ref_child_doc, row.ref_child_name, "account_head")
        })
    },

    before_pph_lainnya_remove(frm, dt, dn) {
        let row = locals[dt][dn]
        frappe.model.clear_doc(row.ref_child_doc, row.ref_child_name)
    },

    percentage(frm, dt, dn) {
        let row = locals[dt][dn]
        const amount = frm.doc.total * row.percentage / 100

        frappe.model.set_value(row.ref_child_doc, row.ref_child_name, "tax_amount", amount)
        frappe.model.set_value(dt, dn, "amount", amount)
        frm.trigger('calculate_total_pph_lainnya')
        frm.trigger('calculate_taxes_and_totals')
    }
}))


// ─── Sync Taxes ──────────────────────────────────────────────────────────────
//
// Kembaran sync_all_to_taxes di purchase_order.js. Grand total cuma menjumlah
// tabel taxes, sementara biaya ongkos, PPh 22, dan PBBKB tinggal di field
// header — jadi ketiganya harus dituliskan ke tabel itu dulu supaya ikut
// terhitung.
//
// Sebelumnya barisnya cuma dipasang get_tax_template waktu dokumennya masih
// baru, dan itu pun sekali saja per sesi browser: __ref_tax di-cache di
// frappe.refererence, jadi Supplier Quotation kedua dan seterusnya melewati
// xcall-nya sama sekali dan tidak kebagian baris apa pun. Angkanya lalu tidak
// punya tempat mendarat dan grand total-nya tertinggal.
//
// Bedanya dengan Purchase Order: di sana tabel taxes dibuang lalu disusun ulang
// dari nol, di sini barisnya dicari dan diperbarui di tempat. PPh Lainnya di
// Supplier Quotation memegang baris taxes-nya lewat ref_child_name, dan pointer
// itu putus kalau tabelnya dikosongkan.
const SQ_TAX_FIELD_MAP = [
    { key: "Ongkos Angkut", field: "total_biaya_ongkos_angkut" },
    { key: "PPH 22", field: "pph_22" },
    { key: "PBBKB", field: "pbbkb" },
]

function sync_to_taxes(frm) {
    const ref_tax = frappe.refererence.__ref_tax || {}
    let berubah = false

    for (const { key, field } of SQ_TAX_FIELD_MAP) {
        const ref = ref_tax[key]
        if (!ref) continue

        let tax = (frm.doc.taxes || []).find((r) => r.account_head == ref.account)

        if (!tax) {
            tax = frm.add_child("taxes")
            tax.account_head = ref.account
            tax.charge_type = "Actual"
            tax.add_deduct_tax = "Add"
            tax.category = "Total"
            // Purchase Order membiarkan description kosong untuk baris ini,
            // tapi di sini get_tax_template selama ini mengisinya lewat trigger
            // account_head; diisi kodenya sendiri supaya barisnya tetap punya
            // keterangan tanpa menunggu panggilan yang asinkron.
            tax.description = key
            // Diisi nol dulu: kalau field-nya memang masih kosong, perbandingan
            // di bawah tidak akan menulis apa pun dan barisnya bisa tersimpan
            // dengan tax_amount undefined.
            tax.tax_amount = 0
            berubah = true
        }

        const amount = flt(frm.doc[field])

        if (flt(tax.tax_amount) !== amount) {
            frappe.model.set_value(tax.doctype, tax.name, "tax_amount", amount)
            berubah = true
        }
    }

    if (!berubah) {
        return
    }

    frm.refresh_field("taxes")
    frm.trigger("calculate_taxes_and_totals")
}

function btn_get_material_request(frm) {
    frm.add_custom_button(
        __("Material Request"),
        function () {
            const d = erpnext.utils.map_current_doc({
                // method: "erpnext.stock.doctype.material_request.material_request.make_supplier_quotation",
                method: "sth.overrides.material_request.make_supplier_quotation",
                source_doctype: "Material Request",
                target: frm,
                allow_child_item_selection: 1,
                child_fieldname: "items",
                child_columns: ["item_code", "item_name", "qty", "uom", "unit"],
                size: "extra-large",
                setters: {
                    unit: undefined,
                },
                get_query_filters: {
                    material_request_type: "Purchase",
                    docstatus: 1,
                    status: ["!=", "Stopped"],
                    per_ordered: ["<", 100],
                    company: frm.doc.company,
                },
                filter_child: [
                    ["item_status", "!=", "Rejected"],
                    ["ordered_qty", "=", 0]
                ]
            }, (doc) => {
                frm.trigger('calculate_totals')
                frm.doc.__after_get_data = 1
                doc.items.forEach(row => {
                    row.description = ""
                });
            });

            setTimeout(() => {
                // console.log(d.dialog);
                d.dialog.set_value("allow_child_item_selection", 1)
            }, 1000);

        },
        __("Get Items From")
    );
}

function btn_get_rfq(frm) {
    frm.add_custom_button(
        __("Request for Quotation"),
        function () {
            if (!frm.doc.supplier) {
                frappe.throw({ message: __("Please select a Supplier"), title: __("Mandatory") });
            }
            const d = erpnext.utils.map_current_doc({
                // method: "erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq",
                method: "sth.overrides.request_for_quotation.make_supplier_quotation_from_rfq",
                source_doctype: "Request for Quotation",
                target: frm,
                allow_child_item_selection: 1,
                child_fieldname: "items",
                child_columns: ["item_code", "item_name", "qty", "uom", "unit"],
                size: "extra-large",
                setters: {
                    transaction_date: null,
                    unit: undefined,
                },
                get_query_filters: {
                    supplier: frm.doc.supplier,
                    company: frm.doc.company,
                },
                get_query_method:
                    "erpnext.buying.doctype.request_for_quotation.request_for_quotation.get_rfq_containing_supplier",
            }, (doc) => {
                frm.trigger('calculate_totals')
                doc.items.forEach(row => {
                    row.description = row.item_name
                });
            });

            setTimeout(() => {
                // console.log(d.dialog);
                d.dialog.set_value("allow_child_item_selection", 1)
            }, 1000);
        },
        __("Get Items From")
    );
}
