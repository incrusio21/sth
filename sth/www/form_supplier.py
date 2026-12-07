# Copyright (c) 2015, Frappe Technologies Pvt. Ltd. and Contributors
# License: MIT. See LICENSE

import frappe
from cryptography.fernet import Fernet
from sth.utils import decrypt

no_cache = True

def get_context(context):
    csrf_token = frappe.sessions.get_csrf_token()
    context["csrf_token"] = csrf_token
    params = frappe.form_dict
    payment_terms = frappe.get_meta("Supplier Quotation").get_field("syarat_pembayaran").options.strip().split('\n')

    if params.get("supp") and params.get("name"):
        supplier = params.get("supp") or ""
        rfqEn = params.get("name") or ""
        rfq_name = decrypt(rfqEn)
        context.rfq = rfqEn
        context.supplier = decrypt(supplier)
        context.supplier_name = frappe.get_cached_value("Supplier",context.supplier,"supplier_name")

        doc = frappe.get_doc("Request for Quotation",rfq_name)
        context.company = doc.company
        context.items = doc.get("items")
        context.status = doc.get("custom_offering_status")
        context.country = frappe.get_all("Country",pluck="name")
        context.required_date = doc.schedule_date
        context.payment_terms = payment_terms
        context.lokasi_pengiriman = doc.lokasi_pengiriman
        context.alamat_pengiriman = frappe.get_cached_value("Unit",doc.lokasi_pengiriman,"address")
        context.keterangan = doc.keterangan
        
        is_exist_sq = frappe.db.sql("""
            select sq.name from `tabSupplier Quotation` sq
            join `tabSupplier Quotation Item` sqi on sq.name = sqi.parent
            where sqi.request_for_quotation = %s and sq.supplier = %s
            group by sq.name
        """,(rfq_name,context.supplier))

        context.is_exist_sq = is_exist_sq[0][0] if is_exist_sq else ""

    return context



