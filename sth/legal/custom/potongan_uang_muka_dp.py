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
PINV DP, dan dijurnal lewat baris taxes bertanda DP_MARKER bernilai minus (pola
yang sama dengan retensi):

    K: Akun Uang Muka (akun yang didebit PINV DP)   — hutang termin berkurang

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

# Penanda baris taxes potongan uang muka DP. Sama dengan DP_MARKER di
# public/js/purchase_invoice.js.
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
			pi.term_detail, pi.docstatus, pi.supplier, pi.company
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
				title=_("Potongan Uang Muka DP"),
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
			},
		)
		baris.potongan = flt(potongan, baris.precision("potongan"))
		sisa_tagihan -= baris.potongan

	set_total_potongan(doc)


def siapkan_potongan_saat_mapping(doc):
	"""Dipanggil waktu PINV dibuat dari BAPP/Proposal, sebelum PPN/PPh dihitung.

	Tabel potongan diisi lebih dulu supaya set_pajak_purchase_invoice sudah
	memotong DPP-nya dengan total potongan.
	"""
	isi_potongan_uang_muka(doc)
	set_potongan_tax_rows(doc)


def set_total_potongan(doc):
	doc.total_potongan_uang_muka = flt(
		sum(flt(d.potongan) for d in doc.get("potongan_uang_muka") or []),
		doc.precision("total_potongan_uang_muka"),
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
				  "Tarik lewat tombol <b>Ambil Uang Muka DP</b> di bagian Potongan Uang Muka DP.").format(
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
			title=_("Potongan Uang Muka DP"),
		)

	proposal = proposal_invoice(doc)
	if not proposal:
		frappe.throw(
			_("Potongan uang muka DP hanya untuk invoice Proposal/BAPP."),
			title=_("Potongan Uang Muka DP"),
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
				title=_("Potongan Uang Muka DP"),
			)

		if flt(dp.outstanding_amount) > 0:
			frappe.throw(
				_("Baris {0}: PINV DP {1} belum lunas (outstanding {2}). "
				  "Bayar dulu lewat Payment Entry sebelum dipotong.").format(
					row.idx,
					row.purchase_invoice,
					frappe.format_value(dp.outstanding_amount, {"fieldtype": "Currency"}),
				),
				title=_("Potongan Uang Muka DP"),
			)

		if doc.get("currency") and dp.currency != doc.currency:
			frappe.throw(
				_("Baris {0}: mata uang PINV DP {1} ({2}) beda dengan invoice ini ({3}).").format(
					row.idx, row.purchase_invoice, dp.currency, doc.currency
				),
				title=_("Potongan Uang Muka DP"),
			)

		row.akun_uang_muka = dp.akun_uang_muka
		row.posting_date = dp.posting_date
		row.porsi_dp = dp.porsi_dp
		row.nilai_dp = dp.nilai_dp
		row.sisa_dp = flt(dp.nilai_dp - flt(terpakai.get(row.purchase_invoice)), row.precision("sisa_dp"))

		potongan = flt(row.potongan, row.precision("potongan"))
		if potongan < 0:
			frappe.throw(
				_("Baris {0}: potongan uang muka tidak boleh negatif.").format(row.idx),
				title=_("Potongan Uang Muka DP"),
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
				title=_("Potongan Uang Muka DP"),
			)

	set_total_potongan(doc)

	if flt(doc.total_potongan_uang_muka) > flt(nilai_item(doc), doc.precision("total_potongan_uang_muka")):
		frappe.throw(
			_("Total potongan uang muka ({0}) melebihi nilai item invoice ({1}).").format(
				frappe.format_value(doc.total_potongan_uang_muka, {"fieldtype": "Currency"}),
				frappe.format_value(nilai_item(doc), {"fieldtype": "Currency"}),
			),
			title=_("Potongan Uang Muka DP"),
		)


def baris_pajak_potongan(doc):
	"""Baris taxes potongan uang muka yang seharusnya ada, satu per akun."""
	per_akun = {}
	for row in doc.get("potongan_uang_muka") or []:
		if flt(row.potongan) and row.akun_uang_muka:
			per_akun[row.akun_uang_muka] = flt(per_akun.get(row.akun_uang_muka)) + flt(row.potongan)

	return [(akun, -flt(jumlah, doc.precision("total_potongan_uang_muka"))) for akun, jumlah in per_akun.items()]


def set_potongan_tax_rows(doc):
	"""Potongan DP memotong grand total lewat baris taxes bertanda DP_MARKER.

	Baris yang sama dibangun build_dp_tax_rows di JS; server tetap yang
	menentukan. Mengembalikan True kalau barisnya berubah, supaya pemanggil
	menghitung ulang total.
	"""
	seharusnya = baris_pajak_potongan(doc)
	lama = [(t.account_head, flt(t.tax_amount)) for t in doc.get("taxes") if t.description == DP_MARKER]
	if sorted(lama) == sorted(seharusnya):
		return False

	doc.set("taxes", [t for t in doc.get("taxes") if t.description != DP_MARKER])
	for akun, jumlah in seharusnya:
		doc.append(
			"taxes",
			{
				"category": "Total",
				"charge_type": "Actual",
				"add_deduct_tax": "Add",
				"account_head": akun,
				"tax_amount": jumlah,
				"description": DP_MARKER,
			},
		)

	return True


def party_potongan(doc, tax):
	"""Party untuk leg kredit akun uang muka kalau akunnya bertipe Payable."""
	if frappe.get_cached_value("Account", tax.account_head, "account_type") not in ("Payable", "Receivable"):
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
			title=_("Potongan Uang Muka DP"),
		)
