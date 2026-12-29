// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt

// Cache filter per baris: { [cdn]: { filters: {...} } }
const _row_account_filters = {};

// Cache filter kendaraan per baris, diisi berdasarkan Divisi dari sub_unit
const _row_kendaraan_filters = {};

// Cache filter kegiatan per baris: Divisi bercentang Kantor → hanya kegiatan berawalan 8
const _row_kegiatan_filters = {};

frappe.ui.form.on("Permintaan Pengeluaran Barang", {
    setup(frm) {
        frm.set_query("gudang", function (doc) {
            return {
                filters: {
                    is_group: 0,
                    company: doc.pt_pemilik_barang,
                    central: true
                }
            }
        })

        frm.set_query("gudang_tujuan", function (doc) {
            return {
                filters: {
                    is_group: 0,
                    company: doc.pt_pemilik_barang
                }
            }
        })

        frm.set_query("kode_barang", "items", function (doc) {
            return {
                query: "sth.controllers.queries.get_items_query",
                filters: {
                    warehouse: doc.gudang
                }
            }
        })

        frm.set_query("project", "items", function (doc) {
            return {
                filters: {
                    supplier: doc.kontraktor
                }
            }
        })

        frm.set_query("sub_unit", "items", function (doc) {
            const query = frappe.model.get_server_module_name(doc.doctype) + ".filter_divisi"
            return {
                query,
                filters: {
                    warehouse: doc.gudang,
                }
            }
        })

        frm.set_query("blok", "items", function (doc, dt, dn) {
            const child = locals[dt][dn]
            return {
                filters: {
                    divisi: child.sub_unit,
                }
            }
        })

        frm.set_query("kegiatan", "items", function (doc, cdt, cdn) {
            const cached = _row_kegiatan_filters[cdn];
            return { filters: cached ? cached.filters : {} };
        })

        frm.set_query("kendaraan", "items", function (doc, cdt, cdn) {
            const cached = _row_kendaraan_filters[cdn];
            return {
                filters: {
                    company: doc.pt_pemilik_barang,
                    ...(cached ? cached.filters : {}),
                }
            }
        })

        // Filter account per baris — membaca dari cache _row_account_filters
        frm.set_query("account", "items", function (doc, cdt, cdn) {
            const cached = _row_account_filters[cdn];
            // Frappe mengubah isi filter berbentuk array (is_group 0 → "No"), jadi kirim salinannya.
            if (cached && Array.isArray(cached.filters)) {
                return { filters: cached.filters.map((f) => [...f]) };
            }
            if (cached) return cached;
            return {
                filters: {
                    company: doc.pt_pemilik_barang || undefined,
                    is_group: 0,
                },
            };
        })
    },

    refresh(frm) {
        if (frm.doc.docstatus == 1 && !["Barang Telah Dikeluarkan", "Closed"].includes(frm.doc.status)) {
            frm.add_custom_button("Closed", function () {
                frappe.confirm(
                    'Apakah anda yakin ingin menutup dokumen ini?',
                    () => {
                        const method = frappe.model.get_server_module_name(frm.doctype) + ".close_status"
                        frappe.xcall(method, { name: frm.docname }).then(() => {
                            frm.reload_doc()
                            frappe.show_alert({
                                message: __('Document has been closed'),
                                indicator: 'green'
                            });
                        })
                    },
                    null
                );
            })
        }

        if (!frm.is_new()) {
            if (frm.doc.persetujuan_1) {
                frm.set_df_property('persetujuan_1', 'read_only', 1);
            }
            if (frm.doc.persetujuan_2) {
                frm.set_df_property('persetujuan_2', 'read_only', 1);
            }
        }
    },

    pt_pemilik_barang(frm) {
        (frm.doc.items || []).forEach((row) => {
            resolve_account_filter(frm, row.doctype, row.name);
        });
    },

    onload(frm) {
        (frm.doc.items || []).forEach((row) => {
            resolve_account_filter(frm, row.doctype, row.name);
            load_kegiatan_filter(row.doctype, row.name);
        });

        if (!frm.is_new()) {
            if (frm.doc.persetujuan_1) {
                frm.set_df_property('persetujuan_1', 'read_only', 1);
            }
            if (frm.doc.persetujuan_2) {
                frm.set_df_property('persetujuan_2', 'read_only', 1);
            }
        }
    },

    sub_unit(frm) {
        if (!frm.doc.sub_unit) return;
    },
});


frappe.ui.form.on('Permintaan Pengeluaran Barang Item', {

    kode_barang(frm, cdt, cdn) {
        let row = locals[cdt][cdn];
        if (frm.doc.gudang && row.kode_barang) {
            frappe.xcall("sth.api.get_stock_item", { item_code: row.kode_barang, warehouse: frm.doc.gudang })
                .then((res) => {
                    frappe.model.set_value(row.doctype, row.name, "jumlah_saat_ini", res || 0)
                })
        } else if (!frm.doc.gudang) {
            frappe.msgprint(__('Please select Gudang first'));
            frappe.model.set_value(cdt, cdn, 'kode_gudang', '');
        }
    },

    sub_unit(frm, cdt, cdn) {
        frappe.model.set_value(cdt, cdn, 'kendaraan', '');
        frappe.model.set_value(cdt, cdn, 'cost_center', '');
        resolve_account_filter(frm, cdt, cdn);
        apply_divisi_rules(frm, cdt, cdn);
        apply_tipe_asset_mill_machine(frm, cdt, cdn);
    },

    kendaraan(frm, cdt, cdn) {
        apply_km_from_kendaraan(frm, cdt, cdn);
    },

    stasiun(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if ((row.sub_unit || "").trim().toUpperCase().includes("MILL")) {
            resolve_account_filter(frm, cdt, cdn);
        }
        apply_tipe_asset_mill_machine(frm, cdt, cdn);
    },

    kegiatan(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        const sub_unit = (row.sub_unit || "").trim();
        if (!["MILL", "KANTOR"].includes(sub_unit)) {
            apply_account_filter_traksi_or_kegiatan(frm, cdt, cdn);
        }
    }
});


// ─── Helper: simpan filter prefix ke cache ────────────────────────────────────
function apply_account_filter_by_prefix(frm, cdt, cdn, prefix) {
    _row_account_filters[cdn] = {
        filters: {
            company: frm.doc.pt_pemilik_barang,
            account_number: ["like", prefix + "%"],
            is_group: 0,
        },
    };
    // frappe.model.set_value(cdt, cdn, "account", null);
    frappe.show_alert({
        message: __("Filter <b>Account</b> menampilkan semua akun berawalan <b>") + prefix + "</b>.",
        indicator: "blue",
    });
}


// ─── Helper: filter dari Kegiatan.items.account ───────────────────────────────
function apply_account_filter_from_kegiatan(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    const company = frm.doc.pt_pemilik_barang;

    if (!row.kegiatan || !company) {
        _row_account_filters[cdn] = { filters: { is_group: 0, company } };
        // frappe.model.set_value(cdt, cdn, "account", null);
        return;
    }

    frappe.call({
        // Jangan frappe.client.get: Kegiatan berisi baris banyak company, jadi ditolak User Permission.
        method: "sth.procurement_sth.utils.get_kegiatan_accounts",
        args: { kegiatan: row.kegiatan, company },
        callback(r) {
            const valid_accounts = r.message || [];

            if (!valid_accounts.length) {
                // Kembali ke filter bawaan (semua account milik company), tanpa memblokir user.
                delete _row_account_filters[cdn];
                frappe.show_alert({ message: __("Tidak ada <b>Account</b> yang dikonfigurasi pada Kegiatan <b>") + row.kegiatan + __("</b> untuk <b>") + company + "</b>.", indicator: "orange" });
                return;
            }

            _row_account_filters[cdn] = {
                filters: { name: ["in", valid_accounts], is_group: 0 },
            };
            // frappe.model.set_value(cdt, cdn, "account", null);
            frappe.show_alert({ message: __("Filter <b>Account</b> diperbarui dari Kegiatan <b>") + row.kegiatan + "</b>.", indicator: "green" });
        },
    });
}


// ─── Helper: filter dari Station Master (MILL) ────────────────────────────────
function apply_account_filter_from_station(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    const company = frm.doc.pt_pemilik_barang;

    // Tanpa company belum ada account yang bisa ditentukan; dihitung ulang saat pt_pemilik_barang diisi.
    if (!company) {
        delete _row_account_filters[cdn];
        return;
    }

    frappe.call({
        // Jangan frappe.client.get: Station Master berisi baris banyak company & unit, jadi ditolak User Permission.
        method: "sth.procurement_sth.utils.get_station_accounts",
        args: { stasiun: row.stasiun, company },
        callback(r) {
            const valid_accounts = r.message || [];

            if (!valid_accounts.length) {
                // Kembali ke filter bawaan (semua account milik company), tanpa memblokir user.
                delete _row_account_filters[cdn];
                frappe.show_alert({ message: __("Tidak ada <b>Account</b> di Station Procurement Settings stasiun <b>") + row.stasiun + __("</b> untuk <b>") + company + "</b>.", indicator: "orange" });
                return;
            }

            _row_account_filters[cdn] = {
                filters: { company, parent_account: ["in", valid_accounts], is_group: 0 },
            };
            // frappe.model.set_value(cdt, cdn, "account", null);
            frappe.show_alert({ message: __("Filter <b>Account</b> diperbarui dari stasiun <b>") + row.stasiun + "</b>.", indicator: "green" });
        },
    });
}


// ─── Helper: toggle read_only kendaraan hanya untuk baris tertentu ───────────
function toggle_kendaraan_readonly(frm, cdn, read_only) {
    const grid_row = frm.fields_dict['items'].grid.grid_rows_by_docname[cdn];
    if (!grid_row) return;

    grid_row.toggle_editable('kendaraan', !read_only);

    // toggle_editable saja tidak selalu memicu re-render baris,
    // sehingga status read_only lama bisa "nempel" di DOM. Paksa refresh.
    if (typeof grid_row.refresh_field === 'function') {
        grid_row.refresh_field('kendaraan');
    } else {
        grid_row.refresh();
    }
}

// ─── Helper: terapkan aturan berdasarkan Divisi (mill/kantor/traksi/bengkel) ─
function apply_divisi_rules(frm, cdt, cdn) {
    const row = locals[cdt][cdn];

    delete _row_kendaraan_filters[cdn];
    delete _row_kegiatan_filters[cdn];
    toggle_kendaraan_readonly(frm, cdn, false);

    if (!row.sub_unit) return;

    frappe.db.get_value('Divisi', row.sub_unit, ['mill', 'kantor', 'traksi', 'bengkel'])
        .then(({ message }) => {
            if (!message) return;
            const { mill, kantor, traksi, bengkel } = message;

            set_kegiatan_filter_kantor(cdt, cdn, kantor, true);

            if (mill && kantor) {
                frappe.model.set_value(cdt, cdn, 'tipe_asset', 'Asset');
                _row_kendaraan_filters[cdn] = { filters: { asset_category: 'MESIN-MESIN' } };
            } else if (traksi) {
                frappe.model.set_value(cdt, cdn, 'tipe_asset', 'Alat Berat Dan Kendaraan');
            }

            if (bengkel) {
                toggle_kendaraan_readonly(frm, cdn, true);
                apply_account_filter_by_account_number(frm, cdt, cdn, ['4111003', '4111004']);
            }
        });

    apply_cost_center_from_divisi(frm, cdt, cdn);
}

// ─── Helper: filter kegiatan dari Divisi.kantor ──────────────────────────────
// Divisi bercentang Kantor → kegiatan yang bisa dipilih hanya yang kodenya
// (name = kd_kgt) berawalan 8. clear_invalid mengosongkan kegiatan yang
// sudah terisi tapi tidak berawalan 8 (dipakai saat sub_unit diganti).
function set_kegiatan_filter_kantor(cdt, cdn, kantor, clear_invalid) {
    if (!kantor) {
        delete _row_kegiatan_filters[cdn];
        return;
    }
    _row_kegiatan_filters[cdn] = { filters: { name: ["like", "8%"] } };

    const row = locals[cdt][cdn];
    if (clear_invalid && row.kegiatan && !String(row.kegiatan).startsWith("8")) {
        frappe.model.set_value(cdt, cdn, 'kegiatan', '');
    }
}

// Dipakai saat form dibuka: isi cache filter kegiatan tanpa mengubah data baris
function load_kegiatan_filter(cdt, cdn) {
    const row = locals[cdt][cdn];
    if (!row.sub_unit) return;
    frappe.db.get_value('Divisi', row.sub_unit, 'kantor')
        .then(({ message }) => set_kegiatan_filter_kantor(cdt, cdn, message && message.kantor, false));
}

// ─── Helper: isi KM/HM sesuai doctype target dari kendaraan (Dynamic Link) ───
// Tiap tipe_asset menyimpan KM/HM di field yang berbeda-beda:
// Alat Berat Dan Kendaraan → kmhm_akhir, Mill Machine → hour_meters, Asset → (belum ada).
const KM_FIELD_BY_TIPE_ASSET = {
    "Alat Berat Dan Kendaraan": "kmhm_akhir",
    "Mill Machine": "hour_meters",
};

function apply_km_from_kendaraan(frm, cdt, cdn) {
    const row = locals[cdt][cdn];

    if (!row.kendaraan || !row.tipe_asset) {
        frappe.model.set_value(cdt, cdn, 'km', 0);
        return;
    }

    const km_fieldname = KM_FIELD_BY_TIPE_ASSET[row.tipe_asset];
    if (!km_fieldname) {
        frappe.model.set_value(cdt, cdn, 'km', 0);
        return;
    }

    frappe.db.get_value(row.tipe_asset, row.kendaraan, km_fieldname)
        .then(({ message }) => {
            frappe.model.set_value(cdt, cdn, 'km', (message && message[km_fieldname]) || 0);
        });
}

// ─── Helper: sub_unit MILL + stasiun terisi → tipe_asset "Mill Machine" ──────
function apply_tipe_asset_mill_machine(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    const sub_unit = (row.sub_unit || "").trim().toUpperCase();
    if (sub_unit.includes("MILL") && row.stasiun) {
        frappe.model.set_value(cdt, cdn, 'tipe_asset', 'Mill Machine');
    }
}

// ─── Helper: isi Cost Center dari Divisi.cost_center, fallback ke UMUM ───────
function apply_cost_center_from_divisi(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    if (!row.sub_unit || row.cost_center) return;

    frappe.call({
        method: 'sth.procurement_sth.utils.get_cost_center_from_divisi',
        args: { sub_unit: row.sub_unit, company: frm.doc.pt_pemilik_barang },
        callback(r) {
            frappe.model.set_value(cdt, cdn, 'cost_center', r.message || '');
        },
    });
}

// ─── Helper utama: tentukan filter berdasarkan sub_unit ──────────────────────
function resolve_account_filter(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    const sub_unit = (row.sub_unit || "").trim();
    if (sub_unit.includes("MILL")) {
        if (!row.stasiun) {
            apply_account_filter_by_prefix(frm, cdt, cdn, "72");
        } else {
            apply_account_filter_from_station(frm, cdt, cdn);
        }
    } else if (sub_unit === "KANTOR") {
        apply_account_filter_by_prefix(frm, cdt, cdn, "71");
    } else if (sub_unit === "BIBITAN") {
        apply_account_filter_from_bibitan_settings(frm, cdt, cdn);
    } else if (sub_unit.includes("BENGKEL")) {
        apply_account_filter_by_account_number(frm, cdt, cdn, ["4111003", "4111004"]);
    } else {
        apply_account_filter_traksi_or_kegiatan(frm, cdt, cdn);
    }
}

// ─── Helper: Divisi bercentang Traksi → akun kepala 41 & 42, selain itu dari Kegiatan ─
// Dikenali dari centang Traksi, bukan nama: nama divisi traksi tiap PT berbeda
// (TRAKSI-TPRE, WMNETRK, dst).
function apply_account_filter_traksi_or_kegiatan(frm, cdt, cdn) {
    const sub_unit = locals[cdt][cdn].sub_unit;
    if (!sub_unit) {
        apply_account_filter_from_kegiatan(frm, cdt, cdn);
        return;
    }

    frappe.db.get_value('Divisi', sub_unit, 'traksi').then(({ message }) => {
        // Baris dihapus atau sub_unit sudah diganti selagi menunggu jawaban server.
        const row = locals[cdt] && locals[cdt][cdn];
        if (!row || row.sub_unit !== sub_unit) return;

        if (message && message.traksi) {
            apply_account_filter_traksi(frm, cdn);
        } else {
            apply_account_filter_from_kegiatan(frm, cdt, cdn);
        }
    });
}

function apply_account_filter_traksi(frm, cdn) {
    const filters = [
        // account_number bertipe teks: "41" s.d. sebelum "43" = semua yang berawalan 41 atau 42.
        ["Account", "account_number", ">=", "41"],
        ["Account", "account_number", "<", "43"],
        ["Account", "is_group", "=", 0],
    ];
    if (frm.doc.pt_pemilik_barang) {
        filters.push(["Account", "company", "=", frm.doc.pt_pemilik_barang]);
    }
    _row_account_filters[cdn] = { filters };
    frappe.show_alert({
        message: __("Filter <b>Account</b> menampilkan semua akun berawalan <b>41</b> dan <b>42</b>."),
        indicator: "blue",
    });
}

// ─── Helper: filter berdasarkan daftar account_number tetap ───────────────────
function apply_account_filter_by_account_number(frm, cdt, cdn, account_numbers) {
    _row_account_filters[cdn] = {
        filters: {
            company: frm.doc.pt_pemilik_barang,
            account_number: ["in", account_numbers],
            is_group: 0,
        },
    };
    frappe.show_alert({
        message: __("Filter <b>Account</b> menampilkan akun ") + account_numbers.join(", ") + ".",
        indicator: "blue",
    });
}

function apply_account_filter_from_bibitan_settings(frm, cdt, cdn) {
    frappe.call({
        method: 'sth.procurement_sth.doctype.permintaan_pengeluaran_barang.permintaan_pengeluaran_barang.get_akun_kredit_bibitan',
        args: { company: frm.doc.pt_pemilik_barang },
        callback: (r) => {
            if (r.message) {
                frappe.model.set_value(cdt, cdn, 'account', r.message);
            }
        }
    });
}

function apply_account_filter_from_traksi_settings(frm, cdt, cdn) {
    const row = locals[cdt][cdn];

    if (!row.kode_barang) {
        frappe.msgprint({ title: __("Perhatian"), message: __("Pilih <b>Kode Barang</b> terlebih dahulu."), indicator: "orange" });
        return;
    }

    frappe.call({
        method: "frappe.client.get",
        args: { doctype: "Item", name: row.kode_barang },
        callback(r) {
            if (!r.message) {
                frappe.msgprint({ title: __("Error"), message: __("Item tidak ditemukan: ") + row.kode_barang, indicator: "red" });
                return;
            }

            const item_group = r.message.kelompok_barang;
            if (!item_group) {
                frappe.msgprint({ title: __("Perhatian"), message: __("Item <b>") + row.kode_barang + __("</b> tidak memiliki Kelompok Barang."), indicator: "orange" });
                return;
            }

            frappe.call({
                method: "frappe.client.get",
                args: { doctype: "Item Group", name: item_group },
                callback(r2) {
                    if (!r2.message) {
                        frappe.msgprint({ title: __("Error"), message: __("Item Group tidak ditemukan: ") + item_group, indicator: "red" });
                        return;
                    }

                    const account_rows = (r2.message.kelompok_barang_account_pengeluaran_barang || []);
                    if (!account_rows.length) {
                        frappe.msgprint({ title: __("Perhatian"), message: __("Tidak ada <b>Account</b> di kelompok barang <b>") + item_group + "</b>.", indicator: "orange" });
                        return;
                    }

                    const company = frm.doc.pt_pemilik_barang;
                    const filtered = company
                        ? account_rows.filter((a) => a.company === company)
                        : account_rows;

                    if (!filtered.length) {
                        frappe.msgprint({ title: __("Perhatian"), message: __("Tidak ada <b>Account</b> untuk company <b>") + company + __("</b> di kelompok barang <b>") + item_group + "</b>.", indicator: "orange" });
                        return;
                    }

                    const valid_accounts = [...new Set(filtered.map((a) => a.account).filter(Boolean))];
                    if (!valid_accounts.length) {
                        frappe.msgprint({ title: __("Perhatian"), message: __("Tidak ada <b>Account</b> yang dikonfigurasi di kelompok barang <b>") + item_group + "</b>.", indicator: "orange" });
                        return;
                    }

                    _row_account_filters[cdn] = {
                        filters: { name: ["in", valid_accounts], is_group: 0 },
                    };
                    frappe.model.set_value(cdt, cdn, "account", valid_accounts[0]);
                    frappe.show_alert({ message: __("Account diisi dari kelompok barang <b>") + item_group + "</b>.", indicator: "green" });
                }
            });
        }
    });
}