// Copyright (c) 2025, DAS and contributors
// For license information, please see license.txt

frappe.ui.form.on("Buku Kerja Mandor Bengkel", {
  refresh(frm) {
    frm.set_query("employee", "table_kryn", function (doc, cdt, cdn) {
      return {
        query: "sth.plantation.doctype.buku_kerja_mandor_bengkel.buku_kerja_mandor_bengkel.get_employee_traksi_query"
      };
    });
  },
});

frappe.ui.form.on("Detail Transaksi Employee", {
  async employee(frm, cdt, cdn) {
    let row = locals[cdt][cdn];

    if (!row.employee) return;

    const emp = await frappe.db.get_value(
      "Employee",
      row.employee,
      "designation"
    );

    if (!emp.message?.designation) return;

    const des = await frappe.db.get_value(
      "Designation",
      emp.message.designation,
      "designation_name"
    );

    if (des.message) {
      await frappe.model.set_value(
        cdt,
        cdn,
        "jbtn",
        des.message.designation_name
      );
    }
  }
});
