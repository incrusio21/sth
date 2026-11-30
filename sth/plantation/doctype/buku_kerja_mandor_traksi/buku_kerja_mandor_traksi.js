// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt

sth.plantation.setup_bkm_controller()

const field_map = {
	"Transport": "premi_trans_amount",
	"Angkut": "premi_angkut_amount",
}

// const MILL_KEGIATAN = [
// 	"6310400001",
// 	"6310400002",
// 	"6310400003",
// 	"6310400004",
// 	"6310400005",
// 	"6310400006",
// 	"6310400007",
// 	"6310400008",
// 	"6310400009",
// 	"6310400010",
// 	"6310400011",
// 	"6310400012",
// 	"6310400013",
// 	"6310400014",
// 	"6310400015",
// 	"6310600001",
// 	"6310600002",
// 	"6320105001",
// 	"6320105002",
// 	"6320105003",
// 	"7111405003",
// ]

const MILL_KEGIATAN = [

]


// kegiatan UMM bertipe Traksi, diambil dari doctype Kegiatan (cache 1x per load)
let UMM_TRAKSI_KEGIATAN = null

function get_umm_traksi_kegiatan(){
	if(UMM_TRAKSI_KEGIATAN) return Promise.resolve(UMM_TRAKSI_KEGIATAN)

	return frappe.db.get_list("Kegiatan", {
		filters: {
			kategori_kegiatan: "UMM",
			tipe_kegiatan: "Traksi",
		},
		pluck: "name",
		limit: 0,
	}).then((names) => {
		UMM_TRAKSI_KEGIATAN = names || []
		return UMM_TRAKSI_KEGIATAN
	})
}

frappe.ui.form.on("Buku Kerja Mandor Traksi", {
	posting_date(frm){
		frm.cscript.get_details_data({
			method: "sth.plantation.doctype.buku_kerja_mandor_traksi.buku_kerja_mandor_traksi.get_details_employee",
			args: {
				childrens: frm.doc.hasil_kerja,
				posting_date: frm.doc.posting_date
			}
		})
	},
	company(frm){
		frm.cscript.get_kegiatan(frm.doc.task)
	},
	unit(frm){
		if(!frm.doc.unit){
			frm.doc.__is_mill = 0
			return
		}

		frappe.db.get_value("Unit", frm.doc.unit, "mill", (r) => {
			frm.doc.__is_mill = cint(r && r.mill)
		})

		// upah kegiatan diambil per unit, jadi ganti unit ambil ulang
		frm.cscript.get_kegiatan((frm.doc.task || []).filter((d) => d.kegiatan))
	},
	kendaraan(frm){
		frappe.call({
			method: "get_details_kendaraan",
			doc: frm.doc,
			callback: (data) => {
				frm.cscript.calculate_total(null,null,"hasil_kerja");
			}
		})
	}
//   tgl_trk(frm) {
//     frappe.db.get_value("Rencana Kerja Harian",
//       { posting_date: frm.doc.tgl_trk },
//       ["name"]
//     ).then(r => {
//       if (Object.keys(r.message).length === 0) {
//         // frappe.throw("Rencana Kerja Harian Tidak Ditemukan!")
//         return
//       }

//       frappe.db.get_doc("Rencana Kerja Harian", r.message.name)
//         .then(doc => {
//           const rkh_kendaraan = doc.kendaraan.map(r => r.item_pengganti || r.item)

//           frm.set_query("kdr", function () {
//             return {
//               filters: [
//                 ["Alat Berat Dan Kendaraan", "name", "in", rkh_kendaraan]
//               ]
//             };
//           });

//           console.log(rkh_kendaraan);
//         });
//     });
//   }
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

frappe.ui.form.on("Detail BKM Traksi Kegiatan", {
	task_add(frm, cdt, cdn){
		let data = frappe.get_doc(cdt, cdn)
		
		data.divisi = frm.doc.divisi
		data.blok = frm.doc.blok
		data.batch = frm.doc.batch
		data.project = frm.doc.project
		data.unit = frm.doc.unit_task

		let index = data.idx - 1
		data.kmhm_awal = index == 0 ? frm.doc.kmhm_awal : 
			(frm.doc.task[index-1].kmhm_akhir || frm.doc.task[index-1].kmhm_awal)

		frm.refresh_field("task")
	},
	kegiatan(frm, cdt, cdn){
		let data = frappe.get_doc(cdt, cdn)
		if(!data.kegiatan) return

		if(!frm.doc.unit){
			frappe.msgprint({
				title: __("Unit Belum Dipilih"),
				message: __("Pilih Unit terlebih dahulu sebelum memilih Kegiatan."),
				indicator: "orange",
			})
			frappe.model.set_value(cdt, cdn, "kegiatan", "")
			return
		}

		frm.cscript.get_kegiatan([data])
	},
	kmhm_akhir(frm, cdt, cdn){
		frappe.call({
			method: "set_details_diffrence",
			doc: frm.doc,
			callback: (data) => {
				frm.refresh_field("task")

				frm.cscript.calculate_total(null, null, "hasil_kerja");
			}
		})
	},
})

frappe.ui.form.on("Detail BKM Hasil Kerja Traksi", {
	hasil_kerja_add(frm, cdt, cdn){
		let data = frappe.get_doc(cdt, cdn)
		
		data.position = frm.doc.position
		
		let default_employee = frm.doc[`default_${frappe.scrub(data.position)}`]
		frappe.model.set_value(cdt, cdn, "employee", default_employee)
	},
	employee(frm, cdt, cdn){
		let data = frappe.get_doc(cdt, cdn)
		data.amount = 0

		frm.cscript.get_details_data({
			method: "sth.plantation.doctype.buku_kerja_mandor_traksi.buku_kerja_mandor_traksi.get_details_employee",
			args: {
				childrens: [data],
				posting_date: frm.doc.posting_date
			}
		})
	}
})

sth.plantation.BukuKerjaMandorTraksi = class BukuKerjaMandorTraksi extends sth.plantation.BKMController {
	setup(doc) {
		super.setup(doc)

		let me = this
		
		this.fieldname_total.push("premi_angkut_amount", "premi_trans_amount")
		this.skip_calculate_table = ["task"]
		this.kegiatan_fetch_fieldname = []
		
		this.frm.fields_dict.hasil_kerja.grid.setup_add_row = function(){
			this.wrapper.find(".grid-add-row").click(() => {
				let grid = this
				// Siapkan data dari child table items
				let task = me.frm.doc.task.map((d) => {
					return {
						docname: d.name,
						name: d.name,
						last_name: d.last_name,
						kegiatan: d.kegiatan,
						hasil_kerja: d.hasil_kerja,
						uom: d.uom,
					};
				});
				// Konfigurasi field untuk dialog table
				const fields = [
					{
						fieldtype: "Data",
						fieldname: "docname",
						read_only: 1,
						hidden: 1,
					},
					{
						fieldtype: "Link",
						fieldname: "kegiatan",
						options: "Kegiatan",
						in_list_view: 1,
						read_only: 1,
						disabled: 0,
						columns: 5,
						label: __("Kegiatan")
					},
					{
						fieldtype: "Float",
						fieldname: "hasil_kerja",
						in_list_view: 1,
						read_only: 1,
						columns: 1,
						label: __("Hasil Kerja"),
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
				];

				// Buat dan tampilkan dialog
				let dialog = new frappe.ui.Dialog({
					title: __("Pick Kegiatan"),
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
							data: task,
							get_data: () => {
								return task;
							},
							fields: fields,
						},
					],
					primary_action: function () {
						let selected_items = dialog.fields_dict.trans_items.grid.get_selected_children();
						
						// Kirim data ke server untuk update progress
						let new_row = grid.add_new_row(null, null, true, null, true);
						new_row.kegiatan_list = selected_items?.map(d => d.last_name || d.name).join("\n") || ""
						
						grid.set_focus_on_row();
						this.hide();
					},
					primary_action_label: __("Add Row"),
				});

				dialog.show();
				
				return false;
			});
		}

		// calculate grand total lagi jika field berubah
		for (const fieldname of ["base", "total_hari"]) {
			frappe.ui.form.on("Detail BKM Hasil Kerja Traksi", fieldname, function (frm, cdt, cdn) {
				me.calculate_total(cdt, cdn)
			});
		}

		// calculate grand total lagi jika field berubah
		for (const fieldname of ["hasil_kerja", "upah_hasil", "task_remove"]) {
			frappe.ui.form.on("Detail BKM Traksi Kegiatan", fieldname, function (frm, cdt, cdn) {
				for (const task of frm.doc.task) {
					task.amount = flt(task.hasil_kerja * task.upah_hasil)
				}

				me.calculate_total(null,null,"hasil_kerja")
			});
		}

        // this.get_data_rkh_field.push("batch")
        this.hasil_kerja_update_field.push("premi_workday", "premi_holiday", "ump_bulanan", "ump_as_workday", "ump_as_holiday")

        this.setup_bkm(doc)
	}

	refresh() {
		super.refresh()
		this.show_general_ledger()

		if(this.frm.doc.unit && this.frm.doc.__is_mill === undefined){
			frappe.db.get_value("Unit", this.frm.doc.unit, "mill", (r) => {
				this.frm.doc.__is_mill = cint(r && r.mill)
			})
		}
	}

  	set_query_field() {
		super.set_query_field()

		get_umm_traksi_kegiatan()

		this.frm.set_query("unit", function (doc) {
			if (!doc.company) {
				frappe.throw("Please Select Company First")
			}

			return {
				query: "sth.controllers.queries.unit_plantation_or_mill_query",
				filters: {
					company: doc.company
				}
			};
		});

		this.frm.set_query("blok", function (doc) {
			return {
				filters: {
					divisi: ["=", doc.divisi],
				}
			};
		});

		this.frm.set_query("kode_mandor", function () {
            return {
				query: "sth.controllers.queries.employee_designation_query",
              	filters: {
					supervisi: "Traksi"
				}
            };
		});

		this.frm.set_query("kendaraan", function (doc) {
			return {
				filters: {
					tipe_master: ["=", doc.tipe_master_kendaraan],
					unit: ["=", doc.unit],
				} 
			};
		});

		this.frm.set_query("divisi", function (doc) {
			return {
				filters: {
					unit: ["=", doc.unit_task],
				}
			};
		});

		this.frm.set_query("kegiatan", "task", function (doc) {
			if (!doc.unit) {
				frappe.throw(__("Pilih Unit terlebih dahulu sebelum memilih Kegiatan."))
			}

			if(doc.__is_mill){
				return {
					filters: {
						name: ["in", MILL_KEGIATAN.concat(UMM_TRAKSI_KEGIATAN || [])]
					}
				};
			}

            return {
              	filters: {
					tipe_kegiatan: "Traksi"
				}
            };
		});

		this.frm.set_query("employee", "hasil_kerja", function () {
            return {
				query: "sth.controllers.queries.employee_designation_query",
              	filters: {
					is_traksi: 1
				}
            };
		});
   	}
	
	get_kegiatan(data){
		this.get_details_data({
			method: "sth.plantation.doctype.buku_kerja_mandor_traksi.buku_kerja_mandor_traksi.get_details_kegiatan",
			args: {
				childrens: data,
				company: this.frm.doc.company,
				unit: this.frm.doc.unit
			}
		})
	}

	get_details_data(opts){
		if(opts.args.childrens.length == 0) return

		let me = this
		frappe.call({
			method: opts.method,
			args: opts.args,
			freeze: true,
			callback: function (data) {
				me._set_values_for_item_list(data.message);
			}
		})
	}

	_set_values_for_item_list(children) {
		for (const child of children) {
			let data = frappe.get_doc(child.doctype, child.name)

			for (const [key, value] of Object.entries(child)) {
				data[key] = value 
			}
		}
		
		this.calculate_total(null,null,"hasil_kerja")
	}

	custom_amount_value(item){
		let doc = this.frm.doc
		
		let is_basic_salary = true
		let amount = flt(item.base/item.total_hari)

		// split daftar kegiatan pada employee
		let task_list = (item?.kegiatan_list ?? "")
		.replace(/,/g, "\n")
		.split("\n")
		.map(s => s.trim())
		.filter(Boolean)
		

		item.premi_angkut_amount = item.premi_tbs_amount = item.premi_trans_amount = 0
		for (const task of doc.task) {
			if(!in_list(task_list, task.last_name || task.name)) continue

			let kegiatan = JSON.parse(task.company_details)[item.position || "Operator"] || {}
			

			if (task.upah_kegiatan){
				if(is_basic_salary){
					amount = 0
					is_basic_salary = false
				}
				
				amount += task.amount
			}

			let premi_amount = 0
			if(in_list(["Alat Berat"], doc.tipe_master_kendaraan)){
				premi_amount += flt(task.premi_heavy_equipment)
			}else{
				premi_amount += flt((task.hasil_kerja || 0) * 
					this.set_premi_non_heavy_equipment(
						item, kegiatan
					)
				)
			}
			
			let field = field_map[task.traksi_type]
			if(field){
				item[field] += premi_amount || 0
			}
		}
		
		// if (!doc.manual_hk){
		// 	item.hari_kerja = Math.min(flt(item.qty / doc.volume_basis), 1)
        // }
		
		item.amount = is_basic_salary ? (item.amount || amount) : amount
	}

	set_premi_non_heavy_equipment(item, kegiatan){
		let doc = this.frm.doc
		let fields = item.is_holiday ? "holiday" : "workday"
		
		let premi = kegiatan[`ump_as_${fields}`] ? flt(doc.ump_bulanan/item.total_hari) :
			kegiatan[`${fields}`]
		
		return premi || 0
	}

	update_value_after_amount(item) {
        item.sub_total = flt(item.amount || 0) + flt(item.premi_angkut_amount || 0) + 
			flt(item.premi_trans_amount || 0)
    }
}

cur_frm.script_manager.make(sth.plantation.BukuKerjaMandorTraksi);