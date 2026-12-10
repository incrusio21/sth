// Cache akun pajak/biaya Procurement Settings (frappe.refererence.__ref_tax) dipakai
// bersama Purchase Order dan Supplier Quotation sepanjang sesi browser. Dulu cache
// itu tidak mencatat company-nya, jadi sesudah membuka dokumen company A, dokumen
// company B ikut memakai akun A ("Account ... does not belong to company ...").
frappe.provide("sth.ref_tax");

// Akun Procurement Settings bisa berbeda per unit, jadi cache dicatat per
// company + unit. Kunci ini yang disimpan di __ref_tax_company.
sth.ref_tax.kunci = function (company, unit) {
	return `${company || ""}::${unit || ""}`;
};

// Kosongkan cache kalau dibuat untuk company/unit lain. Mengembalikan isi lama
// supaya baris taxes yang terlanjur memakai akunnya bisa dipindah ke akun baru.
sth.ref_tax.reset_jika_beda_company = function (company, unit) {
	frappe.provide("frappe.refererence.__ref_tax");
	const lama = frappe.refererence.__ref_tax || {};
	if (frappe.refererence.__ref_tax_company === sth.ref_tax.kunci(company, unit)) return {};

	frappe.refererence.__ref_tax = {};
	frappe.refererence.__ref_tax_company = null;
	return lama;
};

// Ganti akun baris taxes dari akun company lama ke akun tipe yang sama milik
// company sekarang (cache sudah berisi akun company sekarang).
sth.ref_tax.ganti_akun_company = function (frm, ref_lama) {
	const ref_baru = frappe.refererence.__ref_tax || {};
	let berubah = false;

	for (const [tipe, lama] of Object.entries(ref_lama || {})) {
		const baru = ref_baru[tipe];
		if (!lama?.account || !baru?.account || lama.account === baru.account) continue;

		for (const row of frm.doc.taxes || []) {
			if (row.account_head === lama.account) {
				row.account_head = baru.account;
				berubah = true;
			}
		}
	}

	if (berubah) {
		frm.refresh_field("taxes");
		frm.dirty();
	}
};
