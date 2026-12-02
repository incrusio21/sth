// Copyright (c) 2026, DAS and contributors
// For license information, please see license.txt

frappe.ui.form.on('Loan Product', {
    company(frm){
        frappe.call({
            method: "sth.hr_customize.custom.loan_product.get_loan_account",
            args: {
                company: frm.doc.company,
            },
            callback: function (r) {
                frm.set_value(r.message);
            }
        })
    }
})