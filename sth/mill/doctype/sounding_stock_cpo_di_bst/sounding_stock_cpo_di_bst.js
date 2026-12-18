// Copyright (c) 2026, DAS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Sounding Stock CPO di BST", {
    setup(frm) {
        erpnext.queries.setup_queries(frm, "Warehouse", function (doc) {
            return {
                filters: {
                    company: doc.company,
                    is_group: 0,
                    unit: doc.unit
                }
            }
        })
    },

    onload(frm) {
        if (!frm.is_new()) return

        new frappe.ui.Scanner({
            dialog: true,
            multiple: false,
            on_scan(data) {
                frm.events.apply_qr_pabrik(frm, data)
            },
        })

        frm.trigger('get_location')
    },

    apply_qr_pabrik(frm, data) {
        // Isi QR pabrik dibuat Mill Master: { pabrik, unit, latitude, longitude }
        const text = data && data.result && data.result.text
        if (!text) return

        let scan_data
        try {
            scan_data = JSON.parse(text)
        } catch (e) {
            scan_data = null
        }

        if (!scan_data || !scan_data.pabrik) {
            frappe.msgprint(__("QR tidak dikenali. Pastikan yang discan adalah QR Pabrik."))
            return
        }

        frm.set_value("pabrik", scan_data.pabrik)
        frm.set_value("pabrik_latitude", scan_data.latitude)
        frm.set_value("pabrik_longitude", scan_data.longitude)

        frm.set_value("tanggal_scan", frappe.datetime.get_today())
        frm.set_value("jam_scan", moment().format('HH:mm:ss'))
        frm.set_value("user_scan", frappe.session.user)
    },

    get_location(frm) {
        navigator.geolocation.getCurrentPosition(
            (position) => {
                frm.set_value("latitude", position.coords.latitude)
                frm.set_value("longitude", position.coords.longitude)
            },
            (err) => {
                frappe.msgprint(err.message);
            }
        );
    },

    refresh(frm) {
        sth.sounding.buat_tombol_hitung_ulang(frm, { rekap: __("rekap CPO") })
    },

    get_data(frm) {
        // if (frm.doc.docstatus != 0) return

        frm.call("get_data", { freeze: true, freeze_message: "Getting Data..." })
            .then(() => {
                frm.dirty()
                // frm.refresh()
            })
    },

    calculate_avg_sounding_1(frm) {
        average = (frm.doc.uhst1 + frm.doc.uhst2 + frm.doc.uhst3) / 3
        frm.set_value("ukuran_hasil_sounding", average)
    },

    calculate_avg_sounding_2(frm) {
        average = (frm.doc.uhst1_2 + frm.doc.uhst2_2 + frm.doc.uhst3_2) / 3
        frm.set_value("ukuran_hasil_sounding_2", average)
    },

    calculate_avg_suhu_1(frm) {
        average = (frm.doc.hst1 + frm.doc.hst2 + frm.doc.hst3) / 3
        frm.set_value("hasil_suhu", average)
    },

    calculate_avg_suhu_2(frm) {
        average = (frm.doc.hst1_2 + frm.doc.hst2_2 + frm.doc.hst3_2) / 3
        frm.set_value("hasil_suhu_2", average)
    },

    get_ukuran_sounding(tinggi, bst, pabrik) {
        const method = frappe.model.get_server_module_name(cur_frm.doctype) + ".get_ukuran_sounding"
        return frappe.xcall(method, { tinggi, bst, pabrik })
    },

    get_berat_jenis_suhu(pabrik = "", suhu) {
        const method = frappe.model.get_server_module_name(cur_frm.doctype) + ".get_berat_jenis"
        return frappe.xcall(method, { pabrik, suhu })
    },


    uhst1: (frm) => frm.trigger('calculate_avg_sounding_1'),
    uhst2: (frm) => frm.trigger('calculate_avg_sounding_1'),
    uhst3: (frm) => frm.trigger('calculate_avg_sounding_1'),

    hst1: (frm) => frm.trigger('calculate_avg_suhu_1'),
    hst2: (frm) => frm.trigger('calculate_avg_suhu_1'),
    hst3: (frm) => frm.trigger('calculate_avg_suhu_1'),

    uhst1_2: (frm) => frm.trigger('calculate_avg_sounding_2'),
    uhst2_2: (frm) => frm.trigger('calculate_avg_sounding_2'),
    uhst3_2: (frm) => frm.trigger('calculate_avg_sounding_2'),

    hst1_2: (frm) => frm.trigger('calculate_avg_suhu_2'),
    hst2_2: (frm) => frm.trigger('calculate_avg_suhu_2'),
    hst3_2: (frm) => frm.trigger('calculate_avg_suhu_2'),

    ukuran_hasil_sounding(frm) {
        frm.events.get_ukuran_sounding(frm.doc.ukuran_hasil_sounding, "BST 01", frm.doc.pabrik || '').then((res) => {
            // Tinggi berubah, perkiraan manual yang lama tidak berlaku lagi.
            frm.set_value("perkiraan_manual", 0)
            frm.set_value("ukuran_hasil_sounding_kg", res)
            frm.set_value("tonase_sebenarnya", flt(frm.doc.ukuran_hasil_sounding_kg) * flt(frm.doc.berat_jenis_suhu))
        })
    },

    ukuran_hasil_sounding_2(frm) {
        frm.events.get_ukuran_sounding(frm.doc.ukuran_hasil_sounding_2, "BST 02", frm.doc.pabrik || '').then((res) => {
            frm.set_value("perkiraan_manual_2", 0)
            frm.set_value("ukuran_hasil_sounding_kg_2", res)
            frm.set_value("tonase_sebenarnya_2", flt(frm.doc.ukuran_hasil_sounding_kg_2) * flt(frm.doc.berat_jenis_suhu_2))
        })
    },

    hitung_manual(frm) {
        frm.events.show_hitung_manual_dialog(frm, {
            bst: "BST 01", tinggi: "ukuran_hasil_sounding", volume: "ukuran_hasil_sounding_kg",
            berat_jenis: "berat_jenis_suhu", tonase: "tonase_sebenarnya", penanda: "perkiraan_manual",
        })
    },

    hitung_manual_2(frm) {
        frm.events.show_hitung_manual_dialog(frm, {
            bst: "BST 02", tinggi: "ukuran_hasil_sounding_2", volume: "ukuran_hasil_sounding_kg_2",
            berat_jenis: "berat_jenis_suhu_2", tonase: "tonase_sebenarnya_2", penanda: "perkiraan_manual_2",
        })
    },

    // Tinggi sounding di bawah tabel Ukuran Sounding BST membuat volumenya 0.
    // Kembaran Hitung Limas di Sounding PK: usulan volume ditarik dari dua
    // baris terbawah tabel (get_perkiraan_volume_bawah), petugas boleh
    // menggantinya, tonase = volume x berat jenis suhu.
    show_hitung_manual_dialog(frm, f) {
        const method = frappe.model.get_server_module_name(frm.doctype) + ".get_perkiraan_volume_bawah"
        const berat_jenis = flt(frm.doc[f.berat_jenis])

        frappe.xcall(method, {
            tinggi: flt(frm.doc[f.tinggi]), bst: f.bst, pabrik: frm.doc.pabrik || '',
        }).then((res) => {
            const dialog = new frappe.ui.Dialog({
                title: __('Hitung Manual {0}', [f.bst]),
                fields: [
                    { label: __('Tinggi Hasil Sounding (mm)'), fieldname: 'tinggi', fieldtype: 'Float', read_only: 1, default: flt(frm.doc[f.tinggi]) },
                    { label: __('Tinggi Terendah di Tabel (mm)'), fieldname: 'tinggi_min', fieldtype: 'Float', read_only: 1, default: res.tinggi_min },
                    { label: __('Volume di Tinggi Terendah (Liter)'), fieldname: 'volume_min', fieldtype: 'Float', read_only: 1, default: res.volume_min },
                    { label: __('Laju Volume (Liter/mm)'), fieldname: 'laju_per_mm', fieldtype: 'Float', read_only: 1, default: res.laju_per_mm },
                    { fieldtype: 'Section Break' },
                    {
                        label: __('Perkiraan Volume (Liter)'), fieldname: 'perkiraan', fieldtype: 'Float', reqd: 1,
                        default: res.perkiraan,
                        description: __('Volume di tinggi terendah dikurangi selisih tinggi x laju volume. Boleh diganti.'),
                        change: () => dialog.set_value('tonase', flt(dialog.get_value('perkiraan')) * berat_jenis),
                    },
                    { label: __('Berat Jenis Suhu'), fieldname: 'berat_jenis', fieldtype: 'Float', read_only: 1, default: berat_jenis, precision: 5 },
                    { label: __('Perkiraan Tonase (KG)'), fieldname: 'tonase', fieldtype: 'Float', read_only: 1, default: res.perkiraan * berat_jenis },
                ],
                primary_action_label: __('Pakai Perkiraan'),
                primary_action(values) {
                    frm.set_value(f.penanda, 1)
                    frm.set_value(f.volume, flt(values.perkiraan, 2))
                    frm.set_value(f.tonase, flt(values.perkiraan, 2) * berat_jenis)
                    dialog.hide()
                },
            })
            dialog.show()
        })
    },

    hasil_suhu(frm) {
        if (!frm.doc.hasil_suhu) return
        frm.events.get_berat_jenis_suhu(frm.doc.pabrik, frm.doc.hasil_suhu).then((res) => {
            frm.set_value("berat_jenis_suhu", res)
        })
    },

    hasil_suhu_2(frm) {
        frm.events.get_berat_jenis_suhu(frm.doc.pabrik, frm.doc.hasil_suhu_2).then((res) => {
            frm.set_value("berat_jenis_suhu_2", res)
        })
    },

    berat_jenis_suhu(frm) {
        frm.set_value("tonase_sebenarnya", flt(frm.doc.ukuran_hasil_sounding_kg) * flt(frm.doc.berat_jenis_suhu))
    },

    berat_jenis_suhu_2(frm) {
        frm.set_value("tonase_sebenarnya_2", flt(frm.doc.ukuran_hasil_sounding_kg_2) * flt(frm.doc.berat_jenis_suhu_2))
    },

    tonase_sebenarnya(frm) {
        frm.trigger('calculate_totals')
    },

    tonase_sebenarnya_2(frm) {
        frm.trigger('calculate_totals')
    },

    produksi_cpo(frm) {
        frm.trigger('calculate_oer_netto')
    },

    tbs_olah(frm) {
        frm.trigger('calculate_oer_netto')
    },

    potongan_sortasi(frm) {
        frm.trigger('calculate_oer_netto')
    },

    calculate_oer_netto(frm) {
        const oer_netto_1 = frm.doc.tbs_olah ? flt(frm.doc.produksi_cpo) / frm.doc.tbs_olah * 100 : 0

        // Dua penjaga, kembaran calculate_oer_netto di sisi server. Penyebut nol:
        // seluruh TBS yang masuk kena potongan sortasi, hasil baginya Infinity.
        // tbs_olah nol: potongan sortasinya sedang menumpuk untuk hari olah
        // berikutnya, penyebutnya negatif dan OER-nya minus tanpa arti.
        const penyebut_netto_2 = flt(frm.doc.tbs_olah) - flt(frm.doc.potongan_sortasi)
        const oer_netto_2 = (flt(frm.doc.tbs_olah) && penyebut_netto_2)
            ? flt(frm.doc.produksi_cpo) / penyebut_netto_2 * 100
            : 0

        frm.set_value("oer_netto_1", oer_netto_1)
        frm.set_value("oer_netto_2", oer_netto_2)
    },

    calculate_totals(frm) {
        // flt di sepanjang sini bukan gaya-gayaan: hasil kali yang salah satu
        // bahannya kosong jadi NaN, dan NaN yang dikirim ke server ditulis JSON
        // sebagai null - di sana jadi None dan penjumlahannya error.
        const total_stock = flt(frm.doc.tonase_sebenarnya) + flt(frm.doc.tonase_sebenarnya_2)
        const total_produksi = (total_stock + flt(frm.doc.pengiriman_cpo)) - flt(frm.doc.stock_awal)
        frm.set_value("stock_bst", total_stock)
        // Dua desimal, kembaran pembulatan di calculate_totals sisi server.
        frm.set_value("produksi_cpo", flt(total_produksi, 2))
    },

});
