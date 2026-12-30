// Filter bawaan untuk link Satuan dan Unit di semua form.
//
// - Satuan hanya menampilkan satuan yang punya konversi di master Item barisnya.
// - Unit hanya menampilkan unit milik company dokumennya.
//
// Dipasang di ControlLink, bukan lewat set_query per form: ada puluhan doctype
// yang memakainya dan doctype baru langsung ikut. set_custom_query dipakai oleh
// dropdown maupun Advanced Search, jadi keduanya tersaring sama. Query yang
// sudah dipasang form lebih spesifik (mis. hanya unit plasma) dan tetap menang.

const QUERY_SATUAN = "sth.controllers.queries.item_uom_query";
// Dipasang ERPNext di semua transaksi, tapi menampilkan seluruh UOM selama
// centang di Stock Settings mati.
const QUERY_SATUAN_ERPNEXT = "erpnext.controllers.queries.get_item_uom_query";

const FIELD_SATUAN = ["uom", "satuan", "satuan_material"];
const FIELD_ITEM = ["item_code", "item", "kode_barang", "material"];
const FIELD_UNIT = ["unit", "nama_unit"];
const FIELD_COMPANY = ["company", "companny", "pt", "perusahaan", "pt_pemilik_barang"];

// Satuannya milik kegiatan, bukan milik barang di baris yang sama.
const SATUAN_KEGIATAN = ["Kegiatan"];
// Baris jasa memakai item global Legal Settings dan satuan dari kegiatannya.
const SATUAN_KEGIATAN_JIKA_DIISI = ["BAPP Item", "Proposal Item"];
// Unit di barisnya boleh milik PT lain: asal buah dan tempat alat bekerja.
const UNIT_LINTAS_COMPANY = ["Timbangan SPB Detail", "Detail BKM Traksi Kegiatan"];

function nilai_link(doc, kandidat, options) {
	if (!doc) return undefined;

	const fieldname = kandidat.find((nama) => {
		const df = frappe.meta.get_docfield(doc.doctype, nama);
		return df && df.fieldtype === "Link" && df.options === options;
	});
	return fieldname && doc[fieldname];
}

function filter_satuan(doc, fieldname, args) {
	if (!FIELD_SATUAN.includes(fieldname) || SATUAN_KEGIATAN.includes(doc.doctype)) return;
	if (SATUAN_KEGIATAN_JIKA_DIISI.includes(doc.doctype) && doc.kegiatan) return;

	const dari_erpnext = args.query === QUERY_SATUAN_ERPNEXT;
	if (!dari_erpnext && (args.query || !$.isEmptyObject(args.filters))) return;

	const item_code = nilai_link(doc, FIELD_ITEM, "Item");
	if (!item_code) return;

	args.query = QUERY_SATUAN;
	args.filters = { item_code };
}

function sudah_filter_company(filters) {
	if (Array.isArray(filters)) {
		return filters.some((f) => Array.isArray(f) && f.includes("company"));
	}
	return Boolean(filters && filters.company);
}

function filter_unit(doc, frm, fieldname, args) {
	if (!FIELD_UNIT.includes(fieldname) || UNIT_LINTAS_COMPANY.includes(doc.doctype)) return;
	if (args.query || sudah_filter_company(args.filters)) return;

	const company =
		nilai_link(doc, FIELD_COMPANY, "Company") || nilai_link(frm.doc, FIELD_COMPANY, "Company");
	if (!company) return;

	args.filters = Array.isArray(args.filters)
		? [...args.filters, ["Unit", "company", "=", company]]
		: { ...args.filters, company };
}

function pasang_filter_link() {
	const kelas = frappe.ui && frappe.ui.form && frappe.ui.form.ControlLink;
	if (!kelas || kelas.prototype.sth_filter_link) return;

	const asal = kelas.prototype.set_custom_query;

	kelas.prototype.set_custom_query = function (args) {
		asal.call(this, args);

		// Filter report, list view, dan dialog tidak punya frm.
		const doc = this.frm && (this.doc || this.frm.doc);
		if (!doc || !this.df) return;

		const tujuan = this.get_options();
		if (tujuan === "UOM") filter_satuan(doc, this.df.fieldname, args);
		if (tujuan === "Unit") filter_unit(doc, this.frm, this.df.fieldname, args);
	};

	kelas.prototype.sth_filter_link = true;
}

pasang_filter_link();
