# Copyright (c) 2026, DAS and contributors
# For license information, please see license.txt

"""Uang muka termin DP Proposal yang dipotong di Purchase Invoice termin berikutnya.

Termin DP Proposal/BAPP ditagih lewat PINV sendiri (termin = DP) yang itemnya
dijurnal ke akun Uang Muka Proposal Type:

    D: Uang Muka   K: Hutang Invoice

lalu dilunasi Payment Entry. Uang itu bukan advance di mata ERPNext — Payment
Entry-nya menunjuk PINV DP, bukan pesanan — jadi tabel `advances` tidak pernah
menawarkannya ke PINV termin berikutnya, dan saldo akun uang mukanya menggantung.

Potongannya dicatat di tabel `potongan_uang_muka` PINV termin, satu baris per
PINV DP. Sejak 10 Des 2026 potongan diperlakukan seperti uang muka: grand total
tetap penuh, potongan ditambahkan ke total_advance sehingga Grand Total Setelah
DP, outstanding, dan jadwal pembayaran yang berkurang. Jurnalnya:

    K: Hutang Invoice penuh (seperti invoice biasa)
    D: Hutang Invoice   K: Akun Uang Muka (akun yang didebit PINV DP)

Pasangan kedua satu per PINV DP, keterangannya menyebut PINV DP dan Payment
Entry yang membayarnya.

Dulu potongan dijurnal lewat baris taxes DP_MARKER bernilai minus yang ikut
memotong grand total; baris itu kini dibuang waktu validate.

Keputusan user 9 Des 2026:
- besar potongan default proporsional: porsi termin DP x nilai item termin ini,
  dibatasi sisa DP; angkanya boleh diubah user
- potongan mengurangi DPP PPN/PPh termin ini, karena PPN/PPh bagian DP sudah
  dikenakan di PINV DP
- hanya PINV DP yang sudah lunas (outstanding 0) yang bisa dipotong

Sisa DP dihitung dari baris PINV termin lain yang masih submitted, jadi PINV
termin yang dibatalkan otomatis melepas jatahnya.
"""

import frappe
from frappe import _
from frappe.utils import flt

from sth.custom import method_ambil_account

# Penanda baris taxes potongan uang muka DP versi lama. Tidak dibangun lagi;
# masih dikenali supaya draft lama dibersihkan dan PINV submit lama tetap
# bisa dibatalkan dengan jurnal yang sama.
DP_MARKER = "__from_uang_muka_dp__"


def proposal_invoice(doc):
	"""Proposal invoice: dari item, atau dari BAPP kalau invoice-nya dari BAPP."""
	for item in doc.get("items") or []:
		if item.get("proposal"):
			return item.proposal

	if doc.get("document_type") == "BAPP" and doc.get("document_no"):
		return frappe.db.get_value("BAPP", doc.document_no, "proposal")

	return None


def bukan_termin_penagihan(doc):
	"""Invoice yang tidak memotong uang muka DP: PINV DP sendiri, Debit Note, dan
	PI pembayaran retensi.

	PINV DP dari BAPP tanpa item dipetakan dari Proposal, dan waktu itu termin
	maupun payment_term-nya belum terisi; yang sudah ada baru term_detail.
	"""
	if doc.get("is_return") or doc.get("pembayaran_retensi"):
		return True

	if doc.get("termin") == "DP" or doc.get("payment_term") == "DP":
		return True

	return bool(
		doc.get("term_detail")
		and frappe.db.get_value("Proposal Schedule", doc.term_detail, "payment_term") == "DP"
	)


def invoice_dp_proposal(proposal, supplier, company, nama=None):
	"""PINV DP submitted milik Proposal ini, beserta akun dan nilai uang mukanya.

	Nilai DP = jumlah item PINV DP yang dijurnal ke akun Uang Muka Proposal Type,
	dalam mata uang invoice. Akunnya dibaca dari item PINV DP, bukan dari
	Proposal Type sekarang, supaya potongannya tetap mengkredit akun yang
	benar-benar didebit walaupun setting-nya berganti sesudah DP ditagih.
	"""
	kondisi = ""
	nilai = {"proposal": proposal, "supplier": supplier, "company": company}
	if nama:
		kondisi = "and pi.name in %(nama)s"
		nilai["nama"] = list(nama)

	hasil = frappe.db.sql(
		f"""
		select
			pi.name, pi.posting_date, pi.currency, pi.outstanding_amount,
			pi.term_detail, pi.docstatus, pi.supplier, pi.company,
			pi.total_ppn, pi.total_pph_lainnya
		from `tabPurchase Invoice` pi
		where pi.docstatus = 1
			and pi.is_return = 0
			and pi.supplier = %(supplier)s
			and pi.company = %(company)s
			and (pi.termin = 'DP' or pi.payment_term = 'DP')
			and (
				exists (
					select 1 from `tabPurchase Invoice Item` i
					where i.parent = pi.name and i.proposal = %(proposal)s
				)
				or exists (
					select 1 from `tabBAPP` b
					where pi.document_type = 'BAPP' and b.name = pi.document_no
						and b.proposal = %(proposal)s
				)
			)
			{kondisi}
		order by pi.posting_date, pi.name
		""",
		nilai,
		as_dict=True,
	)
	if not hasil:
		return []

	# Item PINV DP dijurnal ke akun uang muka Proposal Type saat ini; akun lama
	# yang sudah diganti di Proposal Type tetap dikenali lewat akun_uang_muka_sah.
	akun_setting = method_ambil_account.ambil_proposal_uang_muka(proposal, company)
	item = frappe.db.sql(
		"""
		select parent, expense_account, sum(amount) as amount
		from `tabPurchase Invoice Item`
		where parent in %(nama)s
		group by parent, expense_account
		""",
		{"nama": [d.name for d in hasil]},
		as_dict=True,
	)

	per_invoice = {}
	for row in item:
		per_invoice.setdefault(row.parent, []).append(row)

	for d in hasil:
		baris = per_invoice.get(d.name, [])
		# PINV DP lama yang item-nya bukan ke akun uang muka (mis. termin DP
		# diisi belakangan) tidak punya uang muka untuk dipotong.
		uang_muka = [r for r in baris if r.expense_account == akun_setting] or [
			r for r in baris if akun_uang_muka_sah(r.expense_account, proposal, company)
		]
		akun = {r.expense_account for r in uang_muka}
		if len(akun) > 1:
			frappe.throw(
				_("PINV DP {0} menjurnal uang muka ke lebih dari satu akun ({1}).").format(
					d.name, ", ".join(sorted(akun))
				),
				title=_("Potongan PINV DP"),
			)

		d.akun_uang_muka = akun.pop() if akun else None
		d.nilai_dp = flt(sum(flt(r.amount) for r in uang_muka))
		d.porsi_dp = flt(frappe.db.get_value("Proposal Schedule", d.term_detail, "invoice_portion")) if d.term_detail else 0

	return [d for d in hasil if d.akun_uang_muka and d.nilai_dp > 0]


def akun_uang_muka_sah(akun, proposal, company):
	"""Akun ini tercatat sebagai akun uang muka Proposal Type milik company ini."""
	if not akun:
		return False

	proposal_type = frappe.db.get_value("Proposal", proposal, "proposal_type")
	return bool(
		frappe.db.exists(
			"Uang Muka Proposal Type",
			{"parent": proposal_type, "company": company, "account": akun},
		)
	)


def terpakai_di_invoice_lain(invoice_dp, kecuali=None):
	"""Berapa tiap PINV DP sudah dipotong PINV termin submitted yang lain."""
	if not invoice_dp:
		return {}

	hasil = frappe.db.sql(
		"""
		select p.purchase_invoice, sum(p.potongan) as dipakai
		from `tabPotongan Uang Muka Purchase Invoice` p
		where p.parenttype = 'Purchase Invoice'
			and p.docstatus = 1
			and p.purchase_invoice in %(dp)s
			and p.parent != %(kecuali)s
		group by p.purchase_invoice
		""",
		{"dp": list(invoice_dp), "kecuali": kecuali or ""},
		as_dict=True,
	)

	return {row.purchase_invoice: flt(row.dipakai) for row in hasil}


def dp_tersedia(doc):
	"""PINV DP Proposal invoice ini yang masih bersisa, dengan sisanya."""
	if bukan_termin_penagihan(doc) or not doc.get("supplier") or not doc.get("company"):
		return []

	proposal = proposal_invoice(doc)
	if not proposal:
		return []

	daftar = invoice_dp_proposal(proposal, doc.supplier, doc.company)
	terpakai = terpakai_di_invoice_lain([d.name for d in daftar], kecuali=doc.name)

	hasil = []
	for d in daftar:
		d.sisa_dp = flt(d.nilai_dp - flt(terpakai.get(d.name)))
		if d.sisa_dp > 0:
			hasil.append(d)

	return hasil


def nilai_item(doc):
	"""Nilai item termin ini, dasar potongan proporsional."""
	return flt(sum(flt(d.amount) for d in doc.get("items") or []))


def isi_potongan_uang_muka(doc):
	"""Isi ulang tabel potongan dari PINV DP yang lunas dan masih bersisa.

	Default potongan = porsi termin DP x nilai item termin ini, dibatasi sisa DP
	dan sisa nilai item. PINV DP tanpa porsi (tidak dari Proposal Schedule)
	dipotong sebesar sisanya.
	"""
	doc.set("potongan_uang_muka", [])

	sisa_tagihan = nilai_item(doc)
	for d in dp_tersedia(doc):
		if flt(d.outstanding_amount) > 0:
			continue
		if doc.get("currency") and d.currency != doc.currency:
			continue

		if d.porsi_dp:
			potongan = flt(nilai_item(doc) * d.porsi_dp / 100)
		else:
			potongan = d.sisa_dp
		potongan = max(min(potongan, d.sisa_dp, sisa_tagihan), 0)

		baris = doc.append(
			"potongan_uang_muka",
			{
				"purchase_invoice": d.name,
				"posting_date": d.posting_date,
				"akun_uang_muka": d.akun_uang_muka,
				"porsi_dp": d.porsi_dp,
				"nilai_dp": d.nilai_dp,
				"sisa_dp": d.sisa_dp,
				"ppn_pinv_dp": d.total_ppn,
				"pph_pinv_dp": d.total_pph_lainnya,
			},
		)
		baris.potongan = flt(potongan, baris.precision("potongan"))
		sisa_tagihan -= baris.potongan

	set_total_potongan(doc)


def hitung_pajak_potongan(row):
	"""PPN/PPh PINV DP yang ikut terpotong, sebanding potongan terhadap nilai DP.

	Hanya tampilan supaya baris potongan terbaca setara dengan tagihan DP yang
	dibayar (DPP + PPN - PPh). Jurnal dan DPP termin tidak memakai angka ini:
	pajak DP sudah dijurnal di PINV DP, termin cukup memotong DPP-nya.
	"""
	rasio = flt(row.potongan) / flt(row.nilai_dp) if flt(row.nilai_dp) else 0
	row.ppn_potongan = flt(flt(row.ppn_pinv_dp) * rasio, row.precision("ppn_potongan"))
	row.pph_potongan = flt(flt(row.pph_pinv_dp) * rasio, row.precision("pph_potongan"))
	row.potongan_termasuk_pajak = flt(
		flt(row.potongan) + row.ppn_potongan - row.pph_potongan,
		row.precision("potongan_termasuk_pajak"),
	)


def siapkan_potongan_saat_mapping(doc):
	"""Dipanggil waktu PINV dibuat dari BAPP/Proposal, sebelum PPN/PPh dihitung.

	Tabel potongan diisi lebih dulu supaya set_pajak_purchase_invoice sudah
	memotong DPP-nya dengan total potongan.
	"""
	isi_potongan_uang_muka(doc)
	hapus_baris_pajak_potongan(doc)


def set_total_potongan(doc):
	baris = doc.get("potongan_uang_muka") or []
	for row in baris:
		hitung_pajak_potongan(row)

	doc.total_potongan_uang_muka = flt(
		sum(flt(d.potongan) for d in baris),
		doc.precision("total_potongan_uang_muka"),
	)
	doc.total_potongan_termasuk_pajak = flt(
		sum(flt(d.potongan_termasuk_pajak) for d in baris),
		doc.precision("total_potongan_termasuk_pajak"),
	)


def validate_potongan_uang_muka(doc):
	"""Baris potongan masih sah, tidak melebihi sisa DP, dan DP-nya sudah lunas.

	Kalau masih ada DP lunas yang bersisa tapi tabelnya kosong, invoice ditahan:
	tanpa penjaga ini termin bisa tertagih penuh dan uang mukanya menggantung.
	"""
	if bukan_termin_penagihan(doc):
		if doc.get("potongan_uang_muka"):
			doc.set("potongan_uang_muka", [])
		set_total_potongan(doc)
		return

	baris = doc.get("potongan_uang_muka") or []
	if not baris:
		lunas = [d for d in dp_tersedia(doc) if flt(d.outstanding_amount) <= 0]
		if lunas:
			frappe.throw(
				_("Proposal invoice ini punya uang muka DP yang belum dipotong ({0}, sisa {1}). "
				  "Tarik lewat tombol <b>Tarik dari PINV DP</b> di bagian Potongan PINV DP (tab Pembayaran).").format(
					", ".join(d.name for d in lunas),
					frappe.format_value(sum(d.sisa_dp for d in lunas), {"fieldtype": "Currency"}),
				),
				title=_("Uang Muka DP Belum Dipotong"),
			)
		set_total_potongan(doc)
		return

	nama = [d.purchase_invoice for d in baris]
	if len(set(nama)) != len(nama):
		frappe.throw(
			_("Ada PINV DP yang tercantum lebih dari sekali di tabel Potongan Uang Muka."),
			title=_("Potongan PINV DP"),
		)

	proposal = proposal_invoice(doc)
	if not proposal:
		frappe.throw(
			_("Potongan uang muka DP hanya untuk invoice Proposal/BAPP."),
			title=_("Potongan PINV DP"),
		)

	sah = {d.name: d for d in invoice_dp_proposal(proposal, doc.supplier, doc.company, nama=nama)}
	terpakai = terpakai_di_invoice_lain(nama, kecuali=doc.name)

	for row in baris:
		dp = sah.get(row.purchase_invoice)
		if not dp:
			frappe.throw(
				_("Baris {0}: {1} bukan PINV DP submitted Proposal {2} untuk supplier {3}.").format(
					row.idx, row.purchase_invoice, proposal, doc.supplier
				),
				title=_("Potongan PINV DP"),
			)

		if flt(dp.outstanding_amount) > 0:
			frappe.throw(
				_("Baris {0}: PINV DP {1} belum lunas (outstanding {2}). "
				  "Bayar dulu lewat Payment Entry sebelum dipotong.").format(
					row.idx,
					row.purchase_invoice,
					frappe.format_value(dp.outstanding_amount, {"fieldtype": "Currency"}),
				),
				title=_("Potongan PINV DP"),
			)

		if doc.get("currency") and dp.currency != doc.currency:
			frappe.throw(
				_("Baris {0}: mata uang PINV DP {1} ({2}) beda dengan invoice ini ({3}).").format(
					row.idx, row.purchase_invoice, dp.currency, doc.currency
				),
				title=_("Potongan PINV DP"),
			)

		row.akun_uang_muka = dp.akun_uang_muka
		row.posting_date = dp.posting_date
		row.porsi_dp = dp.porsi_dp
		row.nilai_dp = dp.nilai_dp
		row.ppn_pinv_dp = dp.total_ppn
		row.pph_pinv_dp = dp.total_pph_lainnya
		row.sisa_dp = flt(dp.nilai_dp - flt(terpakai.get(row.purchase_invoice)), row.precision("sisa_dp"))

		potongan = flt(row.potongan, row.precision("potongan"))
		if potongan < 0:
			frappe.throw(
				_("Baris {0}: potongan uang muka tidak boleh negatif.").format(row.idx),
				title=_("Potongan PINV DP"),
			)

		if potongan > row.sisa_dp:
			frappe.throw(
				_("Baris {0}: potongan {1} melebihi sisa DP {2} ({3}). "
				  "{4} sudah dipotong di invoice lain.").format(
					row.idx,
					frappe.format_value(potongan, {"fieldtype": "Currency"}),
					row.purchase_invoice,
					frappe.format_value(row.sisa_dp, {"fieldtype": "Currency"}),
					frappe.format_value(flt(terpakai.get(row.purchase_invoice)), {"fieldtype": "Currency"}),
				),
				title=_("Potongan PINV DP"),
			)

	set_total_potongan(doc)

	if flt(doc.total_potongan_uang_muka) > flt(nilai_item(doc), doc.precision("total_potongan_uang_muka")):
		frappe.throw(
			_("Total potongan uang muka ({0}) melebihi nilai item invoice ({1}).").format(
				frappe.format_value(doc.total_potongan_uang_muka, {"fieldtype": "Currency"}),
				frappe.format_value(nilai_item(doc), {"fieldtype": "Currency"}),
			),
			title=_("Potongan PINV DP"),
		)


def hapus_baris_pajak_potongan(doc):
	"""Buang baris taxes DP_MARKER versi lama dari draft. True kalau ada yang dibuang."""
	if doc.docstatus != 0:
		return False

	taxes = doc.get("taxes") or []
	sisa = [t for t in taxes if t.description != DP_MARKER]
	if len(sisa) == len(taxes):
		return False

	doc.set("taxes", sisa)
	return True


def tambah_potongan_ke_advance(doc):
	"""Potongan DP ikut total_advance, jadi grand total tetap penuh.

	Dipanggil sesudah calculate_taxes_and_totals bawaan, yang baru saja mengisi
	total_advance dari tabel advances (dan outstanding untuk draft), jadi
	penambahan ini tidak dobel walau dipanggil berulang. Dari total_advance,
	grand_total_setelah_dp, outstanding, dan jadwal pembayaran ikut berkurang.

	PINV submit lama yang potongannya masih lewat baris taxes DP_MARKER sudah
	memotong grand total, jadi tidak ditambahkan lagi.
	"""
	potongan = flt(doc.get("total_potongan_uang_muka"))
	if not potongan or doc.docstatus == 2:
		return
	if any(t.description == DP_MARKER for t in doc.get("taxes") or []):
		return

	if doc.party_account_currency != doc.currency:
		potongan = flt(potongan * flt(doc.conversion_rate or 1))

	doc.total_advance = flt(flt(doc.total_advance) + potongan, doc.precision("total_advance"))

	if doc.docstatus == 0 and not doc.get("is_return"):
		doc.outstanding_amount = flt(
			flt(doc.outstanding_amount) - potongan, doc.precision("outstanding_amount")
		)


def gl_entries_potongan_dp(doc, gl_entries):
	"""Hutang invoice tetap dikredit penuh, lalu dilawankan dengan uang muka.

	Per baris PINV DP yang dipotong:

	    D: Hutang Invoice (against invoice ini)   K: Akun Uang Muka

	keterangannya menyebut PINV DP dan Payment Entry yang membayarnya. Baris
	debit hutang memakai against_voucher invoice ini sendiri, jadi outstanding
	berkurang lewat payment ledger tanpa memotong baris kredit hutangnya.
	PurchaseInvoice.make_gl_entries tidak me-merge lagi, jadi kedua baris
	hutang tetap terpisah. PINV lama yang masih memakai baris taxes DP_MARKER
	sudah dijurnal lewat make_tax_gl_entries.
	"""
	if any(t.description == DP_MARKER for t in doc.get("taxes") or []):
		return 0

	kurs = flt(doc.conversion_rate) or 1.0
	cost_center = doc.cost_center or frappe.db.get_value("Company", doc.company, "cost_center")
	presisi = doc.precision("total_potongan_uang_muka")
	ditambahkan = 0

	for row in doc.get("potongan_uang_muka") or []:
		jumlah = flt(row.potongan, presisi)
		if not jumlah or not row.akun_uang_muka:
			continue

		jumlah_base = flt(jumlah * kurs, presisi)
		keterangan = keterangan_potongan(row)

		kredit = {
			"account": row.akun_uang_muka,
			"against": doc.credit_to,
			"credit": jumlah_base,
			"credit_in_transaction_currency": jumlah,
			"cost_center": cost_center,
			"project": doc.project,
		}
		kredit.update(party_potongan(doc, row.akun_uang_muka))
		gl_entries.append(tambah_keterangan(doc.get_gl_dict(kredit), keterangan))

		gl_entries.append(
			tambah_keterangan(doc.get_gl_dict(
				{
					"account": doc.credit_to,
					"party_type": "Supplier",
					"party": doc.supplier,
					"due_date": doc.due_date,
					"against": row.akun_uang_muka,
					"debit": jumlah_base,
					"debit_in_transaction_currency": jumlah,
					"against_voucher": doc.name,
					"against_voucher_type": doc.doctype,
					"cost_center": cost_center,
					"project": doc.project,
				},
				doc.party_account_currency,
			), keterangan)
		)
		ditambahkan += 2

	return ditambahkan


def tambah_keterangan(gl, keterangan):
	"""Keterangan potongan ditambahkan di belakang keterangan invoice.

	get_gl_dict SthPurchaseInvoice menimpa remarks dengan keterangan invoice;
	keterangan itu dipertahankan, lalu PINV DP dan pembayarannya disambung.
	"""
	gl.remarks = " | ".join(x for x in (gl.get("remarks"), keterangan) if x)
	return gl


def keterangan_potongan(row):
	"""Keterangan jurnal: PINV DP dan Payment Entry yang melunasinya."""
	pembayaran = frappe.db.sql_list(
		"""
		select distinct per.parent
		from `tabPayment Entry Reference` per
		join `tabPayment Entry` pe on pe.name = per.parent
		where per.reference_doctype = 'Purchase Invoice' and per.reference_name = %s
			and pe.docstatus = 1
		order by per.parent
		""",
		row.purchase_invoice,
	)
	if pembayaran:
		return _("Potongan uang muka {0}, dibayar {1}").format(row.purchase_invoice, ", ".join(pembayaran))

	return _("Potongan uang muka {0}").format(row.purchase_invoice)


def party_potongan(doc, akun):
	"""Party untuk leg kredit akun uang muka kalau akunnya bertipe Payable.

	`akun` boleh nama akun atau baris taxes (versi lama).
	"""
	akun = akun if isinstance(akun, str) else akun.account_head
	if frappe.get_cached_value("Account", akun, "account_type") not in ("Payable", "Receivable"):
		return {}

	return {"party_type": "Supplier", "party": doc.supplier}


def validate_cancel_pinv_dp(doc):
	"""PINV DP yang sudah dipotong PINV termin tidak boleh di-cancel duluan."""
	if doc.get("termin") != "DP" and doc.get("payment_term") != "DP":
		return

	pemakai = frappe.db.sql_list(
		"""
		select distinct parent from `tabPotongan Uang Muka Purchase Invoice`
		where parenttype = 'Purchase Invoice' and docstatus = 1 and purchase_invoice = %s
		""",
		doc.name,
	)
	if pemakai:
		frappe.throw(
			_("Uang muka PINV DP ini sudah dipotong di {0}. Cancel invoice itu dulu.").format(
				", ".join(pemakai)
			),
			title=_("Potongan PINV DP"),
		)
