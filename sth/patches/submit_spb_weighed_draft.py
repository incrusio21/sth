import frappe

# Batas rincian yang dicetak, supaya output bench tidak kebanjiran.
BATAS_RINCIAN = 30


def execute(terapkan=0, names=None):
	"""Submit SPB yang sudah ditimbang tapi masih draft.

	Timbangan menulis workflow_state "Weighed" ke SPB lewat db_update tanpa
	melihat docstatus-nya. SPB yang tidak pernah di-Approve kebun — di produksi
	semuanya SPB ASOE yang ditimbang ABAM — jadi berhenti di "Weighed tapi
	draft". Rekap Timbangan Panen hanya mengambil SPB yang sudah submit, jadi
	janjang dan beratnya tidak pernah sampai ke recap dan BJR BKM Panen. Dari
	form pun tidak bisa disubmit: workflow tidak punya transisi dari Weighed.

	Yang diambil hanya SPB yang punya Timbangan tersubmit, supaya status Weighed
	yang ditulis tangan tidak ikut. workflow_state tetap Weighed — state itu
	ber-doc_status 1, jadi submit tidak menggesernya.

	Tiap SPB disubmit di dalam savepoint: yang gagal validasi digulung sendiri
	dan dicatat, yang lain jalan terus. Default-nya uji coba — semua submit
	digulung di akhir. Tulis dengan:

	    bench --site X execute sth.patches.submit_spb_weighed_draft.execute \\
	        --kwargs "{'terapkan': 1}"
	"""
	daftar = _spb_weighed_draft(names)
	print(f"SPB Weighed tapi draft: {len(daftar)}")
	if not daftar:
		return

	berhasil, gagal = [], []
	for name in daftar:
		frappe.db.savepoint("submit_spb")
		try:
			doc = frappe.get_doc("Surat Pengantar Buah", name)
			doc.flags.ignore_permissions = True
			doc.submit()
			if doc.workflow_state != "Weighed":
				raise frappe.ValidationError(f"workflow_state berubah jadi {doc.workflow_state}")
			berhasil.append(name)
		except Exception as e:
			frappe.db.rollback(save_point="submit_spb")
			frappe.clear_messages()
			gagal.append((name, _ringkas(e)))

	_cetak(berhasil, gagal)

	if frappe.utils.cint(terapkan):
		frappe.db.commit()
		print("Diterapkan.")
	else:
		frappe.db.rollback()
		print("Uji coba: semua perubahan digulung.")

	return {"berhasil": berhasil, "gagal": gagal}


def _spb_weighed_draft(names=None):
	spb = frappe.qb.DocType("Surat Pengantar Buah")
	tbg = frappe.qb.DocType("Timbangan")

	query = (
		frappe.qb.from_(spb)
		.select(spb.name)
		.distinct()
		.inner_join(tbg)
		.on((tbg.spb == spb.name) & (tbg.docstatus == 1))
		.where((spb.docstatus == 0) & (spb.workflow_state == "Weighed"))
		.orderby(spb.posting_date)
		.orderby(spb.name)
	)
	if names:
		query = query.where(spb.name.isin(names))

	return query.run(pluck=True)


def _ringkas(error):
	pesan = frappe.utils.strip_html(str(error)).strip() or type(error).__name__
	return pesan.splitlines()[0][:200]


def _cetak(berhasil, gagal):
	print(f"Berhasil: {len(berhasil)}, gagal: {len(gagal)}")
	if not gagal:
		return

	per_pesan = {}
	for name, pesan in gagal:
		per_pesan.setdefault(pesan, []).append(name)

	print("Gagal per pesan:")
	for pesan, names in sorted(per_pesan.items(), key=lambda x: -len(x[1])):
		contoh = ", ".join(names[:BATAS_RINCIAN])
		lebih = f" (+{len(names) - BATAS_RINCIAN})" if len(names) > BATAS_RINCIAN else ""
		print(f"  [{len(names)}] {pesan}\n      {contoh}{lebih}")
