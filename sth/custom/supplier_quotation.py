import frappe,json
from collections import defaultdict

from frappe import _
from frappe.utils import flt

def create_po_draft(doc,method):
    from sth.overrides.supplier_quotation import make_purchase_order
    po = make_purchase_order(doc.name)
    po.insert(ignore_mandatory=True)

def validate_duplicate_supplier2(doc,method=None):
    material_requests = [ d.material_request for d in doc.items ]
    if not material_requests or doc.from_comparasion: return

    args = {
        "pr_sr": material_requests,
        "supplier": doc.supplier,
        "name": doc.name,
        "company": doc.company
    }

    exists = frappe.db.sql("""
        select sq.name from `tabSupplier Quotation` sq
        join `tabSupplier Quotation Item` sqi on sq.name = sqi.parent
        where 
            sqi.material_request in %(pr_sr)s 
            and sq.supplier = %(supplier)s 
            and sq.company = %(company)s
            and sq.name <> %(name)s 
            and sq.docstatus = 0 
            and sq.from_comparasion = 0
        group by sq.name
    """,args,as_dict=True)

    name = [ r.name for r in exists ]

    if exists:
        frappe.throw("Quotation dengan supplier {0} sudah ada: {1}".format(doc.supplier_name, ",".join(name)))

def validate_duplicate_supplier(doc,method=None):
    material_requests = [ d.material_request for d in doc.items ]
    if not material_requests or getattr(doc,"from_comparasion",None): return
    
    map_by_pr_sr = defaultdict(lambda: {
        "suppliers": [],
        "items": []
    })


    fields = "di.item_code ,di.material_request"

    args = {
        "company": doc.company,
        "name": doc.name,
        "pr_sr": material_requests
    }

    ccond = ""
    cjoin = ""

    if doc.doctype == "Supplier Quotation":
        ccond += "AND d.from_comparasion = 0"
        fields += ", d.supplier"
    elif doc.doctype == "Request for Quotation":
        cjoin += "join `tabRequest for Quotation Supplier` qs on qs.parent = d.name"
        fields += ", qs.supplier"

    data = frappe.db.sql(f"""
        select {fields}
        from `tab{doc.doctype}` d
        join `tab{doc.doctype} Item` di on di.parent = d.name
        {cjoin}
        where 
            d.company = %(company)s 
            AND d.name <> %(name)s 
            AND d.docstatus = 0 
            AND di.material_request in %(pr_sr)s 
            {ccond}
        order by d.name
    """,args,as_dict=1)


    for row in data:
        if row.supplier not in map_by_pr_sr[row.material_request]["suppliers"]:
            map_by_pr_sr[row.material_request]["suppliers"].append(row.supplier)

        if row.item_code not in map_by_pr_sr[row.material_request]["items"]:
            map_by_pr_sr[row.material_request]["items"].append(row.item_code)


    
    print(map_by_pr_sr)    

    for row in doc.items:
        exists_suppliers = set()

        if doc.doctype == "Supplier Quotation":
            if doc.supplier in map_by_pr_sr[row.material_request]["suppliers"]: 
                exists_suppliers.add(doc.supplier)
        elif doc.doctype == "Request for Quotation":
            for d in doc.suppliers:
                if d.supplier in map_by_pr_sr[row.material_request]["suppliers"]: 
                    exists_suppliers.add(d.supplier)

        if row.item_code in map_by_pr_sr[row.material_request]["items"] and exists_suppliers:
            frappe.throw(f"Items {','.join(exists_suppliers)} duplicate suppliers")


    # if exists_items and exists_suppliers:
    #     frappe.throw(f"Items {','.join(exists_items)} duplicate suppliers")


@frappe.whitelist()
def close_rfq(rfq):
    frappe.db.set_value("Request for Quotation",rfq,"custom_offering_status","Closed",update_modified=False)

@frappe.whitelist()
def close_status_another_sq(reference,except_name):
    supplier_quotations = frappe.db.sql("""
        select sq.name from `tabSupplier Quotation` sq
        join `tabSupplier Quotation Item` sqi on sqi.parent = sq.name
        where sq.workflow_state = "Need To Compare" and (sqi.request_for_quotation in %(reference)s or sq.custom_material_request in %(reference)s)
        and sq.name not in %(except_name)s
        group by sq.name
    """,{"reference":reference,"except_name":except_name},as_dict=True)

    for row in supplier_quotations:
        frappe.db.set_value("Supplier Quotation",row.name,"workflow_state","Closed")

def reopen_status_another_sq(pr_sr):
    supplier_quotations = frappe.db.sql("""
        select sq.name from `tabSupplier Quotation` sq
        join `tabSupplier Quotation Item` sqi on sqi.parent = sq.name
        where sq.workflow_state = "Closed" and sq.custom_material_request = %(pr_sr)s
        group by sq.name
    """,{"pr_sr":pr_sr},as_dict=True)

    for row in supplier_quotations:
            frappe.db.set_value("Supplier Quotation",row.name,"workflow_state","Need To Compare")


@frappe.whitelist()
def reopen_rfq(name):
    frappe.db.set_value("Request for Quotation",name,{
        "custom_offering_status":"Open"
    },update_modified=False)
    frappe.db.commit()

    supplier_quotations = frappe.db.sql("""
        select sq.name from `tabSupplier Quotation` sq
        join `tabSupplier Quotation Item` sqi on sqi.parent = sq.name
        where sq.workflow_state in ("Closed","Approved") and sqi.request_for_quotation = %s 
        group by sq.name
    """,[name],as_dict=True)

    for row in supplier_quotations:
        frappe.db.set_value("Supplier Quotation",row.name,{
            "workflow_state":"Open",
            "docstatus": 0
        },update_modified=False)
        frappe.db.commit()
    

@frappe.whitelist()
def get_taxes_template(company, unit=None):
    # satu baris per type: baris unit dokumen, kalau tidak ada baris tanpa Unit
    from sth.procurement_sth.doctype.procurement_settings.procurement_settings import get_default_accounts

    return get_default_accounts(company, unit)


def samakan_akun_taxes_company(doc, method=None):
    """before_validate Supplier Quotation / Purchase Order: baris taxes yang akunnya
    milik company lain dipindah ke akun bertipe sama (Procurement Settings Account)
    milik company + unit dokumen. Akun milik company yang sama tapi untuk unit
    lain ikut dipindah, asal akun itu hanya dipetakan ke satu type.

    Akun itu dipasang dari cache browser yang dulu tidak dibedakan per company,
    sehingga dokumen company B bisa membawa akun company A dan gagal disimpan."""
    if not doc.company:
        return

    from sth.procurement_sth.doctype.procurement_settings.procurement_settings import get_default_account

    for row in doc.get("taxes") or []:
        if not row.account_head:
            continue
        company_akun = frappe.get_cached_value("Account", row.account_head, "company")
        if not company_akun:
            continue

        tipe_akun = set(frappe.get_all(
            "Procurement Settings Account",
            filters={"account": row.account_head, "company": company_akun},
            pluck="type",
        ))
        if company_akun == doc.company:
            # akun company ini: cuma dipindah kalau milik unit lain, dan type-nya
            # pasti (satu akun bisa dipetakan ke beberapa type)
            if len(tipe_akun) != 1:
                continue
            akun_baru = get_default_account(doc.company, tipe_akun.pop(), doc.get("unit"))
            if akun_baru:
                row.account_head = akun_baru
            continue

        tipe = sorted(tipe_akun)[0] if tipe_akun else None
        akun_baru = tipe and get_default_account(doc.company, tipe, doc.get("unit"))
        # Cadangan kalau Procurement Settings tidak memetakan akun itu: akun bernomor
        # sama milik company dokumen (8212103 - ... - TML -> 8212103 - ... - PGAL).
        if not akun_baru:
            akun_baru = akun_bernomor_sama(row.account_head, doc.company)
        if akun_baru:
            row.account_head = akun_baru

    samakan_cost_center_company(doc)
    if doc.doctype == "Supplier Quotation":
        samakan_warehouse_company(doc)


# Field biaya di header dan type Default Account-nya di Procurement Settings
BIAYA_TYPE = {
    "total_biaya_ongkos_angkut": "Ongkos Angkut",
    "pph_22": "PPH 22",
    "pbbkb": "PBBKB",
    "cost": "Cost",
}


def validate_biaya_tanpa_akun(doc, method=None):
    """validate Supplier Quotation / Purchase Order / Purchase Invoice: tolak biaya yang
    diisi padahal akunnya belum diatur, karena biaya itu tidak punya baris taxes dan
    diam-diam hilang dari grand total.

    Biaya yang sudah punya baris taxes senilai itu dibiarkan: akunnya bisa terbawa dari
    dokumen asal atau dari sebelum setelannya dikosongkan. Dokumen yang dibuat sistem
    (ignore_mandatory) diperiksa waktu disimpan orang. Tanpa Unit cuma diperingatkan,
    sebab field itu tersembunyi di Supplier Quotation."""
    if doc.docstatus != 0 or doc.flags.ignore_mandatory or not doc.company:
        return

    nilai_taxes = [abs(flt(row.tax_amount)) for row in doc.get("taxes") or []]
    hilang = {
        tipe: flt(doc.get(field))
        for field, tipe in BIAYA_TYPE.items()
        if flt(doc.get(field)) and not any(abs(abs(flt(doc.get(field))) - n) < 1 for n in nilai_taxes)
    }
    if not hilang:
        return

    from sth.procurement_sth.doctype.procurement_settings.procurement_settings import get_default_accounts

    berakun = {row.type for row in get_default_accounts(doc.company, doc.get("unit"))}
    tanpa_akun = [tipe for tipe in hilang if tipe not in berakun]
    if not tanpa_akun:
        return

    pesan = _(
        "{0} diisi, tapi akunnya belum diatur untuk company {1} unit {2}, jadi tidak ikut "
        "terhitung di Grand Total. Isi akunnya di Procurement Settings, tabel Default Account, "
        "lalu muat ulang halaman ini."
    ).format(frappe.bold(", ".join(tanpa_akun)), frappe.bold(doc.company), frappe.bold(doc.get("unit") or _("(kosong)")))

    if doc.get("unit"):
        frappe.throw(pesan, title=_("Akun Biaya Belum Diatur"))
    frappe.msgprint(pesan, title=_("Akun Biaya Belum Diatur"), indicator="orange")


def akun_bernomor_sama(akun, company):
    nomor = frappe.get_cached_value("Account", akun, "account_number")
    if not nomor:
        return None
    return frappe.db.get_value(
        "Account", {"account_number": nomor, "company": company, "is_group": 0}, "name"
    )


def samakan_warehouse_company(doc):
    """Warehouse baris SQ milik company lain diganti warehouse baris Material Request-nya
    kalau company-nya cocok, kalau tidak dikosongkan (kolom ini tidak wajib di SQ; PO
    mengisi gudang sendiri dari unit).

    SQ dari form penawaran supplier sebelum eff23a26 dibuat tanpa company sehingga
    get_item_details mengisi gudang default company TML."""
    for row in doc.get("items") or []:
        if not row.warehouse:
            continue
        if frappe.get_cached_value("Warehouse", row.warehouse, "company") == doc.company:
            continue

        pengganti = None
        if row.material_request:
            filters = {"parent": row.material_request, "item_code": row.item_code}
            if row.get("material_request_item"):
                filters = {"name": row.material_request_item}
            gudang_mr = frappe.db.get_value("Material Request Item", filters, "warehouse")
            if gudang_mr and frappe.get_cached_value("Warehouse", gudang_mr, "company") == doc.company:
                pengganti = gudang_mr
        row.warehouse = pengganti


def samakan_cost_center_company(doc):
    """Cost center baris items/taxes milik company lain dipindah ke cost center bernama
    sama milik company dokumen; kalau tidak ada, dikosongkan karena kolom ini tidak wajib.

    Default cost_center Purchase Taxes and Charges adalah ":Company", yaitu cost center
    company default (PT. TRIMITRA LESTARI -> UMUM - TML), bukan company dokumen. Baris
    pajak yang dipasang JS sebelum company diganti ikut membawanya dan pilihan dropdown
    yang sudah terfilter tidak menolongnya."""
    abbr = frappe.get_cached_value("Company", doc.company, "abbr")
    for row in (doc.get("items") or []) + (doc.get("taxes") or []):
        if not row.get("cost_center"):
            continue
        cc = frappe.get_cached_value("Cost Center", row.cost_center, ["company", "cost_center_name"], as_dict=True)
        if not cc or cc.company == doc.company:
            continue

        pengganti = f"{cc.cost_center_name} - {abbr}"
        if frappe.db.exists("Cost Center", {"name": pengganti, "company": doc.company, "is_group": 0}):
            row.cost_center = pengganti
        else:
            row.cost_center = None

@frappe.whitelist()
def get_account_tax_rate(name,company,tipe="Masukan"):
    return frappe.db.get_value("Tax Rate Account",{"parent":name,"company": company,"tipe":tipe},["account"])


def sinkron_url_penawaran(file_doc):
    """File penawaran dari form supplier: tulis url aslinya ke Supplier Quotation.

    create_sq mengisi custom_file_upload dan tabel upload_file_penawaran dengan url
    tebakan `/private/files/<nama asli>` sebelum berkasnya diunggah. Unggahan bisa
    tersimpan dengan nama lain (`nama (1).pdf` kalau nama itu sudah dipakai, `_`
    untuk karakter seperti `%` atau `#`), sehingga url tebakan tidak punya baris
    File dan dibuka sebagai Forbidden, bahkan oleh Administrator, atau malah
    menunjuk berkas dokumen lain.
    """
    if (
        file_doc.attached_to_doctype != "Supplier Quotation"
        or file_doc.attached_to_field != "custom_file_upload"
        or not file_doc.attached_to_name
        or not file_doc.file_url
    ):
        return

    url_lama = frappe.db.get_value("Supplier Quotation", file_doc.attached_to_name, "custom_file_upload")
    if url_lama == file_doc.file_url:
        return

    frappe.db.set_value(
        "Supplier Quotation", file_doc.attached_to_name, "custom_file_upload", file_doc.file_url,
        update_modified=False,
    )
    if url_lama:
        frappe.db.set_value(
            "FIle Penawaran",
            {"parent": file_doc.attached_to_name, "parenttype": "Supplier Quotation", "file_upload": url_lama},
            "file_upload",
            file_doc.file_url,
            update_modified=False,
        )
