// Qty ikut dikonversi waktu user mengganti satuan: 300 BUTIR jadi 1,5 KG.
//
// ERPNext hanya mengganti conversion_factor dan membiarkan qty, jadi 300 BUTIR
// berubah menjadi 300 KG. Dipasang di jalur input ControlLink, bukan di event
// `uom`, karena event itu juga menyala waktu barang dipilih atau dokumen ditarik
// dari dokumen lain — di sana qty-nya sudah benar untuk satuannya.
//
// Hanya doctype yang menyimpan conversion_factor. Yang tidak punya dihitung server
// sebagai satuan stok, jadi mengonversi jumlahnya malah merusak datanya.

// Nama field per susunan: transaksi ERPNext dan dokumen gudang STH.
const SUSUNAN = [
	{ satuan: "uom", barang: "item_code", qty: "qty" },
	{ satuan: "satuan", barang: "kode_barang", qty: "jumlah" },
];

// Doctype gudang yang barangnya bisa diganti di form.
const GUDANG = ["Permintaan Pengeluaran Barang Item", "Surat Jalan Item", "Retur Items"];

function cari_susunan(kontrol) {
	if (!kontrol.frm || !kontrol.doc || !kontrol.df || kontrol.get_options() !== "UOM") return undefined;

	const ada = (nama) => frappe.meta.get_docfield(kontrol.doc.doctype, nama);
	return SUSUNAN.find(
		(s) => s.satuan === kontrol.df.fieldname && ada(s.barang) && ada(s.qty) && ada("conversion_factor")
	);
}

async function ambil_faktor(item_code, uom) {
	const { message } = await frappe.call({
		method: "erpnext.stock.get_item_details.get_conversion_factor",
		args: { item_code, uom },
	});
	return flt(message && message.conversion_factor);
}

async function konversi(row, sebelum, susunan) {
	const satuan = row[susunan.satuan];
	const faktor_baru = await ambil_faktor(row[susunan.barang], satuan);
	if (!faktor_baru || faktor_baru === sebelum.faktor) return;

	const set = (nama, nilai) => frappe.model.set_value(row.doctype, row.name, nama, nilai);
	const qty = (sebelum.qty * sebelum.faktor) / faktor_baru;
	const qty_bulat = flt(qty, precision(susunan.qty, row));

	// Dibulatkan jadi nol berarti jumlahnya hilang, jadi dibiarkan untuk diisi user.
	if (sebelum.qty && !qty_bulat) {
		frappe.show_alert({
			message: __("Qty {0} terlalu kecil untuk satuan {1}, isi qty-nya manual.", [sebelum.qty, satuan]),
			indicator: "red",
		});
		return;
	}

	await set("conversion_factor", faktor_baru);
	await set(susunan.qty, qty_bulat);

	if (Math.abs(qty - qty_bulat) > 1e-9) {
		frappe.show_alert({
			message: __("Qty hasil konversi dibulatkan menjadi {0} {1}.", [qty_bulat, satuan]),
			indicator: "orange",
		});
	}

	// Harga per satuan lama tidak berlaku untuk satuan baru. ERPNext hanya
	// menghitung ulang yang berasal dari price list; harga ketikan tidak berubah.
	if (!sebelum.rate) return;
	await new Promise((selesai) => frappe.after_ajax(selesai));
	if (flt(row.rate) === sebelum.rate) {
		await set("rate", flt((sebelum.rate * faktor_baru) / sebelum.faktor, precision("rate", row)));
	}
}

function pasang_konversi_qty() {
	const kelas = frappe.ui && frappe.ui.form && frappe.ui.form.ControlLink;
	if (!kelas || kelas.prototype.sth_konversi_qty) return;

	const asal = kelas.prototype.parse_validate_and_set_in_model;

	kelas.prototype.parse_validate_and_set_in_model = function (...args) {
		const susunan = cari_susunan(this);
		if (!susunan) return asal.apply(this, args);

		const row = this.doc;
		// Faktor lama dibaca dari barisnya, bukan dari satuan lamanya, supaya tetap
		// benar kalau user mengosongkan satuan dulu baru memilih yang baru.
		const sebelum = {
			satuan: row[susunan.satuan],
			barang: row[susunan.barang],
			faktor: flt(row.conversion_factor),
			qty: flt(row[susunan.qty]),
			rate: flt(row.rate),
		};

		return Promise.resolve(asal.apply(this, args)).then(async (hasil) => {
			const satuan = row[susunan.satuan];
			const barang = row[susunan.barang];
			if (!satuan || satuan === sebelum.satuan || !barang || barang !== sebelum.barang) return hasil;

			// Baris gudang yang belum pernah disimpan belum punya faktor.
			if (!sebelum.faktor && sebelum.satuan) {
				sebelum.faktor = await ambil_faktor(barang, sebelum.satuan);
			}
			if (sebelum.faktor) await konversi(row, sebelum, susunan);
			return hasil;
		});
	};

	kelas.prototype.sth_konversi_qty = true;
}

pasang_konversi_qty();

// Satuan hanya diisi otomatis selagi kosong (fetch_if_empty) supaya pilihan user
// bertahan. Akibatnya satuan barang lama tertinggal waktu barangnya diganti.
function satuan_ikut_barang(frm, cdt, cdn) {
	const { kode_barang } = frappe.get_doc(cdt, cdn);
	if (!kode_barang) return;

	return frappe.db.get_value("Item", kode_barang, "stock_uom").then(({ message }) => {
		const row = frappe.get_doc(cdt, cdn);
		if (!message || !message.stock_uom || row.kode_barang !== kode_barang) return;
		return frappe.model.set_value(cdt, cdn, { satuan: message.stock_uom, conversion_factor: 1 });
	});
}

GUDANG.forEach((doctype) => frappe.ui.form.on(doctype, { kode_barang: satuan_ikut_barang }));
