// Dialog "Get Items From" hanya menampilkan dokumen sumber yang masih punya sisa:
// yang seluruh barisnya sudah ditarik ke dokumen sejenis (draft atau submit)
// disembunyikan. Qty-nya sendiri dibatasi di server (sth.model.mapper.map_docs).
frappe.provide("sth.sisa_tagihan");

// Dokumen tujuan yang punya referensi baris sumber (sama dengan REFERENSI di
// sth/custom/sisa_tagihan.py). Dokumen lain tidak dibungkus supaya nilai kembalian
// map_current_doc (dipakai mis. Surat Jalan, RFQ) tetap dialognya, bukan Promise.
sth.sisa_tagihan.TUJUAN = [
	"Purchase Order",
	"Purchase Receipt",
	"Purchase Invoice",
	"Sales Order",
	"Delivery Note",
	"Delivery Order",
	"Sales Invoice",
	"Surat Jalan",
];

sth.sisa_tagihan.tambah_filter = function (opts, names) {
	// gabungkan dengan filter name "not in" yang sudah dipasang tombolnya sendiri
	const gabung = (lama) =>
		Array.isArray(lama) && lama[0] === "not in" ? ["not in", [...new Set([...lama[1], ...names])]] : ["not in", names];

	if (opts.get_query) {
		const get_query = opts.get_query;
		opts.get_query = function () {
			const q = get_query.apply(this, arguments) || {};
			if (Array.isArray(q.filters)) {
				q.filters = [...q.filters, [opts.source_doctype, "name", "not in", names]];
			} else {
				q.filters = { ...(q.filters || {}), name: gabung(q.filters?.name) };
			}
			return q;
		};
	} else {
		opts.get_query_filters = { ...(opts.get_query_filters || {}), name: gabung(opts.get_query_filters?.name) };
	}
};

sth.sisa_tagihan.bungkus = function (map_current_doc) {
	if (!map_current_doc || map_current_doc.__sisa_tagihan) return map_current_doc;

	const wrapped = function (opts, ...rest) {
		const frm = opts?.target;
		// Hanya untuk dialog pilih dokumen; tarikan langsung (source_name) dibatasi di server.
		if (
			!opts?.source_doctype ||
			opts.source_name ||
			!frm?.doc ||
			!sth.sisa_tagihan.TUJUAN.includes(frm.doctype)
		) {
			return map_current_doc.call(this, opts, ...rest);
		}

		return frappe
			.xcall("sth.custom.sisa_tagihan.get_sumber_tanpa_sisa", {
				source_doctype: opts.source_doctype,
				target_doctype: frm.doctype,
				company: frm.doc.company,
				exclude: frm.is_new() ? null : frm.doc.name,
			})
			.then((names) => {
				if (names?.length) sth.sisa_tagihan.tambah_filter(opts, names);
			})
			.catch(() => {})
			.then(() => map_current_doc.call(this, opts, ...rest));
	};
	wrapped.__sisa_tagihan = true;
	return wrapped;
};

if (window.erpnext?.utils?.map_current_doc) {
	erpnext.utils.map_current_doc = sth.sisa_tagihan.bungkus(erpnext.utils.map_current_doc);
}
