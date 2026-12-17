// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt

sth.plantation.setup_bkm_controller()

let formatter_link_bkm_terpasang = false;

frappe.ui.form.on("Buku Kerja Mandor Perawatan", {
    onload(frm) {
        // onload jalan tiap kali form dibuka; tanpa penjaga ini pembungkusnya
        // menumpuk sepanjang sesi.
        if (formatter_link_bkm_terpasang) return;
        formatter_link_bkm_terpasang = true;

        const original_link_formatter = frappe.form.formatters.Link;
        frappe.form.formatters.Link = function(value, docfield, options, doc) {
            // Hanya berlaku untuk child doctype "Detail BKM Material"
            if (doc && doc.doctype === "Detail BKM Material") {
                return value || "";
            }
            // Doctype lain tetap pakai formatter asli
            return original_link_formatter(value, docfield, options, doc);
        };
    },
    kategori_kegiatan(frm) {
        frm.set_value({"blok": "", "batch": ""})
    },
    is_bibitan(frm) {
        // seri sebenarnya dipasang server saat insert, ini supaya form langsung menunjukkannya
        if (!frm.is_new()) return
        frm.set_value("naming_series", frm.doc.is_bibitan ? "BKM-BBT-.#####" : "BKM-PWT-.#####")
    },
    refresh(frm){
        show_gl_button(frm)
    }
});

function show_gl_button(frm){
    if(frm.doc.docstatus == 1){
        frm.add_custom_button(__('GL Entry'), () => {
            frappe.route_options = {
                voucher_no: frm.doc.name,
                voucher_type: frm.doc.doctype,
                from_date: frm.doc.posting_date,
                to_date: frm.doc.posting_date,
                company: frm.doc.company
            };
            frappe.set_route('query-report', 'General Ledger');
        }, __('View'));
    }
}

sth.plantation.BukuKerjaMandorPerawatan = class BukuKerjaMandorPerawatan extends sth.plantation.BKMController {
    setup(doc) {
        super.setup(doc)
               
        this.fieldname_total.push("premi_amount")
        this.kegiatan_fetch_fieldname.push("min_basis_premi", "rupiah_premi")
        
        this.get_data_rkh_field.push("batch")
        this.hasil_kerja_update_field.push("volume_basis", "rupiah_basis", "have_premi", "min_basis_premi", "rupiah_premi")

        this.setup_bkm(doc)
    }

    set_query_field() {
        super.set_query_field()

        this.frm.set_query("kategori_kegiatan", function () {
            return {
                filters: {
                    is_perawatan: 1
                }
            }
        })

        this.frm.set_query("blok", function (doc) {
            return {
                filters: {
                    status: ["=", doc.kategori_kegiatan],
                }
            }
        })

        this.frm.set_query("kegiatan", function (doc) {
            return {
                filters: {
                    kategori_kegiatan: ["=", doc.kategori_kegiatan],
                    company: ["=", doc.company],
                }
            }
        })

        this.frm.set_query("item", "material", function (doc) {
            return {
                query: 'sth.controllers.queries.material_kegiatan_query',
                filters: {
                    kegiatan: ["=", doc.kegiatan],
                }
            }
        })

        for (const fieldname of ["kode_mandor", "mandor1", "kerani"]) {
            this.frm.set_query(fieldname, function () {
                return {
                    query: "sth.controllers.queries.employee_designation_query",
                      filters: {
                        supervisi: "Agronomi"
                    }
                };
            });
        }

    }

    update_rate_or_qty_value(item) {
        if (item.parentfield != "hasil_kerja") return

        let doc = this.frm.doc
        
        item.rate = item.rate || doc.rupiah_basis
        item.premi_amount = 0
        
        if (!self.manual_hk){
            item.hari_kerja = Math.min(flt(item.qty / doc.volume_basis), 1)
        }
        
        if (doc.have_premi && item.qty >= doc.min_basis_premi){
            item.premi_amount = doc.rupiah_premi
        }
    }

    update_value_after_amount(item) {
        item.sub_total = flt(item.amount) + flt(item.premi_amount)
    }
}

cur_frm.script_manager.make(sth.plantation.BukuKerjaMandorPerawatan);
