frappe.provide("sth.queries")
frappe.provide("sth.form")

// frappe.ui.form.off("Material Request", "make_request_for_quotation")
frappe.ui.form.on("Material Request", {
    setup(frm) {
        sth.form.override_class_function(frm.cscript, "refresh", () => {
            frm.page.inner_toolbar.find(`div[data-label="${encodeURIComponent('Get Items From')}"]`).remove()
            if (frm.doc.docstatus == 0) {
                frm.add_custom_button("Berita Acara", function () {
                    frm.trigger('get_berita_acara')
                }, __("Get Items From"))
            }
        })
    },

    onload: function (frm) {
        // Stok hanya disegarkan untuk tampilan: set_value di sini membuat dokumen
        // yang baru dibuka langsung "Not Saved" begitu stok gudang sudah bergeser.
        if (frm.doc.docstatus == 0) {
            frm.doc.items.forEach(function (item) {
                get_stock_for_item(frm, item.doctype, item.name, true);
            });
        }
    },


    refresh(frm) {
        if (frm.is_new()) {
            frm.trigger('set_default_reqdate')
        }

        if (frm.doc.workflow_state == 'Butuh Persetujuan 1') {
            frm.trigger('make_item_management')
        }

        sth.form.override_class_function(frm.cscript, "onload", () => {
            frm.set_query("item_code", "items", sth.queries.item_by_subtype)
        })

        frm.set_query("unit", (doc) => ({ filters: { company: doc.company } }))
        frm.set_query("divisi", sth.queries.divisi)
        frm.trigger('refresh_read_only_fields')
        if (frm.doc.docstatus == 1) {
            frm.remove_custom_button("Purchase Order", "Create")
            // frm.page.inner_toolbar.find(`div[data-label="${encodeURIComponent("Create")}"]`).remove()
        }

    },

    make_item_management(frm) {
        list_buttons = ["Reject / Unreject Item", "Edit Qty"]
        for (const button of list_buttons) {
            frm.add_custom_button(button, function () {
                frm.events.show_management_items(frm, button)
            }, "Item Actions")
        }
    },

    show_management_items(frm, type) {
        const data = frm.doc.items.map((d) => {
            return {
                doctype: d.doctype,
                docname: d.name,
                item_code: d.item_code,
                item_name: d.item_name,
                status: d.item_status,
                qty: d.qty
            }
        })

        const actions = () => {
            let default_action = {
                primary_action_label: 'Rejected',
                secondary_action_label: 'Unrejected',
                primary_action(values) {
                    for (const item of values.items) {
                        if (item.__checked) {
                            frappe.model.set_value(item.doctype, item.docname, 'item_status', 'Rejected')
                        }
                    }
                    frm.dirty()
                    frm.save()
                    d.hide();
                },

                secondary_action() {
                    const items = d.get_value('items')

                    for (const item of items) {
                        if (item.__checked) {
                            frappe.model.set_value(item.doctype, item.docname, 'item_status', 'Active')
                        }
                    }

                    frm.dirty()
                    frm.save()
                    d.hide();
                },
            }

            if (type == "Edit Qty") {
                default_action = {
                    primary_action_label: 'Save',
                    primary_action(values) {
                        for (const item of values.items) {
                            frappe.model.set_value(item.doctype, item.docname, 'qty', item.qty)
                        }

                        frm.dirty()
                        frm.save()
                        d.hide();
                    }
                }
            }

            return default_action
        }


        const d = new frappe.ui.Dialog({
            title: type,
            size: 'extra-large',
            fields: [
                {
                    label: 'Items',
                    fieldname: 'items',
                    fieldtype: 'Table',
                    data,
                    cannot_add_rows: true,
                    fields: [
                        {
                            fieldname: 'doctype',
                            fieldtype: 'Data',
                            hidden: 1
                        },
                        {
                            fieldname: 'docname',
                            fieldtype: 'Data',
                            hidden: 1
                        },
                        {
                            label: "Kode Barang",
                            fieldname: 'item_code',
                            fieldtype: 'Link',
                            options: 'Item',
                            in_list_view: 1,
                            read_only: 1,
                            columns: 3
                        },
                        {
                            label: "Nama Barang",
                            fieldname: 'item_name',
                            fieldtype: 'Data',
                            in_list_view: 1,
                            read_only: 1,
                            columns: 3
                        },
                        {
                            label: "Status",
                            fieldname: 'status',
                            fieldtype: 'Data',
                            in_list_view: 1,
                            read_only: 1,
                            hidden: type == "Edit Qty" ? 1 : 0
                        },

                        {
                            label: "Qty",
                            fieldname: 'qty',
                            fieldtype: 'Float',
                            in_list_view: 1,
                            hidden: type == "Edit Qty" ? 0 : 1,
                            read_only: 0,
                        },
                    ]
                },
            ],

            ...actions()
        })

        d.get_field('items').$wrapper.find('.grid-remove-rows').hide()
        d.show()
    },

    // make_request_for_quotation: function (frm) {
    //     frappe.model.open_mapped_doc({
    //         method: "sth.overrides.material_request.make_request_for_quotation",
    //         frm: frm,
    //         run_link_triggers: true,
    //     });
    // },


    unit(frm) {
        frm.trigger('set_unit_to_child')
    },

    purchase_type(frm) {
        if (!frm.doc.purchase_type) {
            frm.page.inner_toolbar.hide()
        } else {
            frm.page.inner_toolbar.show()
        }
    },

    set_default_reqdate(frm) {
        const required_date = frappe.datetime.add_days(frm.doc.date, 7)
        frm.set_value("schedule_date", required_date)
    },

    set_unit_to_child(frm) {
        frm.doc.items.forEach((row) => {
            row.unit = frm.doc.unit
        })
        refresh_field("items")
    },

    refresh_read_only_fields(frm) {
        const fields = ["material_request_type", "purchase_type", "sub_purchase_type", "company", "unit", "schedule_date", ["items", "item_code"], ["items", "qty"], ["items", "uom"], ["items", "kendaraan"]]

        for (const field of fields) {
            if (typeof field == "string") {
                frm.set_df_property(field, "read_only", frm.doc.__load_after_mapping || false)
            } else {
                frm.get_field(field[0]).grid.update_docfield_property(field[1], 'read_only', frm.doc.__load_after_mapping || false)
            }
        }
    },



    get_berita_acara(frm) {
        const d = new frappe.ui.Dialog({
            title: 'Get Items From Berita Acara',
            fields: [
                {
                    label: 'Berita Acara',
                    fieldname: 'berita_acara',
                    fieldtype: 'Link',
                    options: "Berita Acara",
                    get_query: function () {
                        return {
                            query: "sth.controllers.queries.get_berita_acara",
                            filters: {
                                unit: frm.doc.unit
                            }
                        }
                    },
                    reqd: 1
                },
            ],
            primary_action_label: 'Get Items',
            primary_action(values) {
                frappe.xcall("sth.procurement_sth.doctype.berita_acara.berita_acara.create_mr", {
                    source_name: values.berita_acara,
                    freeze: true,
                    freeze_message: "Getting Items..."
                }).then((res) => {
                    frm.set_value({
                        "unit": res["unit"],
                        "company": res.company,
                        "berita_acara": res.berita_acara,
                        "sub_purchase_type": res["sub_purchase_type"],
                        "purchase_type": res["purchase_type"]
                    })

                    frm.clear_table("items")
                    for (const data of res.items) {
                        frm.add_child("items", data)
                        // get_stock_for_item(frm, child_item.doctype, child_item.name)
                    }
                    frm.doc.__load_after_mapping = 1
                    frm.refresh()
                })

                d.hide();
            }
        })
        d.show()
    },

});

frappe.ui.form.on("Material Request Item", {
    item_code(frm, dt, dn) {
        let row = locals[dt][dn]
        let exist = frm.doc.items.find((data) => row.item_code == data.item_code && row.idx != data.idx)
        if (exist) {
            frappe.msgprint("Item code sudah terdaftar dalam tabel.")
            frappe.model.clear_doc(row.doctype, row.name)
            refresh_field("items")
        }
        get_stock_for_item(frm, dt, dn);
    },

    kendaraan(frm, dt, dn) {
        let row = locals[dt][dn]
        if (!frm.doc.ho && row.kendaraan) {
            frappe.xcall("frappe.client.get_value", {
                doctype: "Alat Berat Dan Kendaraan",
                filters: row.kendaraan,
                fieldname: ["kmhm_akhir"]
            }).then((res) => {
                frappe.model.set_value(dt, dn, "km_hm", res.kmhm_akhir)
            })
        } else {
            frappe.model.set_value(dt, dn, "km_hm", "")
        }
    }
})

function get_stock_for_item(frm, cdt, cdn, silent) {
    let row = locals[cdt][cdn];

    const set_stock = (value) => {
        if (!silent) {
            frappe.model.set_value(cdt, cdn, 'stock', value);
        } else if (row.stock !== value) {
            row.stock = value;
            frm.fields_dict.items.grid.refresh_row(cdn);
        }
    };

    if (!row.item_code) {
        return;
    }

    let company = frm.doc.company;

    if (!company) {
        return;
    }

    frappe.call({
        method: 'frappe.client.get_list',
        args: {
            doctype: 'Warehouse',
            filters: {
                'company': company,
                'unit': frm.doc.unit,
                'central': 1
            },
            fields: ['name']
        },
        callback: function (r) {
            // console.log(r);

            if (r.message && r.message.length > 0) {
                let warehouses = r.message.map(w => w.name);

                frappe.call({
                    method: 'erpnext.stock.utils.get_latest_stock_qty',
                    args: {
                        item_code: row.item_code,
                        warehouse: warehouses.length === 1 ? warehouses[0] : null
                    },
                    callback: function (stock_response) {
                        set_stock(stock_response.message || 0);
                    }
                });
            } else {
                set_stock(0);
                if (silent) return;
                frappe.msgprint(__('No central warehouse found for company {0} and unit {1}', [company, frm.doc.unit]));
            }
        }
    });
}
