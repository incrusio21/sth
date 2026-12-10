import frappe
from frappe import _
import json


def rename_wh():
	lis = frappe.db.sql(""" SELECT name FROM `tabWarehouse` WHERE unit LIKE "WMNE%" """)
	for row in lis:
		doc = frappe.get_doc("Warehouse", row[0])
		frappe.rename_doc("Warehouse", doc.name, doc.name.replace('"',''))
		print(row[0])

def debug():
	no_doc = "SPB-26767"
	# frappe.db.sql(""" DELETE FROM `tabPDO NON PDO Table` WHERE parent = "PDO-00070" and idx = 5 """.format())
	# frappe.db.sql(""" UPDATE `tabPurchase Invoice` SET docstatus=0 WHERE name = "{}" """.format(no_doc))
	# frappe.db.sql(""" DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
	# frappe.db.sql(""" DELETE FROM `tabGL Entry` WHERE voucher_no = "{}" """.format(no_doc))
	from sth.plantation.doctype.surat_pengantar_buah.surat_pengantar_buah import _resync_timbangan
	# frappe.get_doc("Purchase Invoice",no_doc).on_submit()
	_resync_timbangan(no_doc)

def debug_ss():
	ls = frappe.db.sql(""" SELECT a.name FROM `tabSalary Slip` a JOIN `tabEmployee` b ON a.employee=b.name WHERE b.designation = "NS30"; """)
	for row in ls:
		do = frappe.get_doc("Salary Slip",row[0])
		do.save()

def debug_gl():
	no_doc = "ACC-PINV-2026-00136"
	# frappe.db.sql(""" DELETE FROM `tabStock Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
	# frappe.db.sql(""" UPDATE `tabCosting Bengkel` SET docstatus=0 WHERE name = "{}" """.format(no_doc))
	frappe.db.sql(""" DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
	frappe.db.sql(""" DELETE FROM `tabGL Entry` WHERE voucher_no = "{}" """.format(no_doc))
	frappe.get_doc("Purchase Invoice",no_doc).on_submit()
	
def debug_bkm():
	lis = frappe.db.sql(""" SELECT name FROM `tabBuku Kerja Mandor Panen` WHERE docstatus = 1 and name = "BKM-PNN-00472" """)
	for row in lis:
		no_doc = row[0]
		# frappe.db.sql(""" DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
		# frappe.db.sql(""" DELETE FROM `tabGL Entry` WHERE voucher_no = "{}" """.format(no_doc))
		frappe.get_doc("Buku Kerja Mandor Panen",no_doc).make_attendance()
	
def debug_zero():
	# frappe.db.sql(""" UPDATE `tabPengeluaran Barang` SET docstatus=0, workflow_state="Butuh Persetujuan 1" WHERE name = "PB-020726-0002" """)
	frappe.get_doc("Nota Piutang","NDP-072026-00002").on_submit()
	# frappe.db.sql(""" UPDATE `tabPengeluaran Barang` SET docstatus=1 WHERE name = "PB-100626-0001" """)

def debug_ap():
	no_doc="CLOSING TPRM JUNI 2026 - TML"
	# frappe.db.sql(""" UPDATE `tabAccounting Period` SET docstatus=0, workflow_state="Draft" WHERE name = "{}" """.format(no_doc))
	from sth.overrides.accounting_period import create_costing_on_submit
	create_costing_on_submit(frappe.get_doc("Accounting Period",no_doc),"on_submit")

def debug_list():
	li = frappe.db.sql(""" SELECT name FROM `tabSounding Stock Palm Kernel di Bunker Kernel` 
		WHERE name = "SSPKDBK-0012"

		ORDER BY creation ASC""")
	for row in li:
		no_doc = row[0]
		print(no_doc)
		# frappe.db.sql(""" DELETE FROM `tabStock Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
		
		# try:
			# frappe.db.sql(""" DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
			# frappe.db.sql(""" DELETE FROM `tabGL Entry` WHERE voucher_no = "{}" """.format(no_doc))
		doc = frappe.get_doc("Sounding Stock Palm Kernel di Bunker Kernel",no_doc)
		doc.get_stock()
		doc.before_save()
		doc.hitung_produksi()
		# doc.on_submit()
		# print(doc.stock_awal)
		# doc.db_update()
		# doc.on_cancel()
		# frappe.db.commit()
		# except:
		# 	pass

def debug_listb():
	li = frappe.db.sql(""" SELECT name FROM `tabStock Entry` WHERE name = "MAT-STE-2026-00090" """)
	for row in li:
		no_doc = row[0]
		doc = frappe.get_doc("Stock Entry",no_doc)
		for row_item in doc.items:
			if row_item.custom_alat_berat_dan_kendaraan:
				row_item.cost_center = "{} - {}".format(row_item.custom_alat_berat_dan_kendaraan, frappe.get_doc("Company",doc.company).abbr)
				row_item.db_update()
				frappe.db.commit()	

		frappe.db.sql(""" DELETE FROM `tabStock Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
		frappe.db.sql(""" DELETE FROM `tabPayment Ledger Entry` WHERE voucher_no = "{}" """.format(no_doc))
		frappe.db.sql(""" DELETE FROM `tabGL Entry` WHERE voucher_no = "{}" """.format(no_doc))
		frappe.get_doc("Stock Entry",no_doc).on_submit()


def rename_item(dry_run=False):
	frappe.rename_doc("Item Group","30102","31102")
	frappe.rename_doc("Item Group","30201","31201")
	frappe.rename_doc("Item Group","30202","31202")
	frappe.rename_doc("Item Group","30203","31203")
	frappe.rename_doc("Item Group","30301","31301")
	frappe.rename_doc("Item Group","30302","31302")
	frappe.rename_doc("Item Group","30303","31303")
	frappe.rename_doc("Item Group","30304","31304")
	frappe.rename_doc("Item Group","30305","31305")
	frappe.rename_doc("Item Group","30401","31401")
	frappe.rename_doc("Item Group","30402","31402")
	frappe.rename_doc("Item Group","30403","31403")
	frappe.rename_doc("Item Group","30404","31404")
	frappe.rename_doc("Item Group","30405","31405")

def submit_timbangan():

	doc = frappe.get_doc("Timbangan","TBG-9518")
	doc.make_dn()

import frappe

def debug_user():
	frappe.set_user("tpre.em01@sthgroup.com")  # impersonate user itu

	from frappe.desk.desktop import get_workspace_sidebar_items
	result = get_workspace_sidebar_items()
	# import json
	# print(json.dumps(result, indent=2))

def check_alur_user():
	frappe.set_user("tpre.em01@sthgroup.com")

	# 1. Lihat semua DocType yang tergabung di module "Procurement STH"
	doctypes = frappe.get_all("DocType", filters={"module": "Procurement STH"}, pluck="name")
	print(doctypes)

	# 2. Cek apakah user punya permission read ke salah satu doctype itu
	for dt in doctypes:
		print(dt, "->", frappe.has_permission(dt, "read"))

	# 3. Cek role yang dimiliki user
	print(frappe.get_roles("tpre.em01@sthgroup.com"))

def debug_panen_k():
	no_doc = "SSPKDBK-0017"
	# frappe.db.sql(""" DELETE FROM `tabEmployee Payment Log` WHERE voucher_no = "{}" """.format(no_doc))
	# frappe.db.sql(""" DELETE FROM `tabRecap Panen by Blok` WHERE blok = "A24s" """.format(no_doc))
	
	doc = frappe.get_doc("Sounding Stock Palm Kernel di Bunker Kernel", no_doc)
	doc.get_stock()


def debug_payment_reference():
    pi = frappe.db.get_value(
        'Purchase Invoice',
        'ACC-PINV-2026-00133',
        ['grand_total', 'rounded_total', 'rounding_adjustment', 'outstanding_amount'],
        as_dict=True
    )

    pe = frappe.db.get_value(
        'Payment Entry',
        'ACC-PAY-2026-00273',
        ['name', 'paid_amount', 'received_amount', 'difference_amount', 'docstatus'],
        as_dict=True
    )

    refs = frappe.get_all(
        'Payment Entry Reference',
        filters={'parent': 'ACC-PAY-2026-00273'},
        fields=[
            'reference_doctype',
            'reference_name',
            'total_amount',
            'outstanding_amount',
            'allocated_amount'
        ]
    )

    return {
        'purchase_invoice': pi,
        'payment_entry': pe,
        'references': refs
    }



def debug_approval_payment_voucher():
    workflow_name = "Approval Payment Voucher"

    print("\n" + "=" * 100)
    print("DEBUG WORKFLOW:", workflow_name)
    print("=" * 100)

    if not frappe.db.exists("Workflow", workflow_name):
        print("WORKFLOW TIDAK DITEMUKAN")
        return

    workflow = frappe.get_doc("Workflow", workflow_name)

    def serialize(value):
        if hasattr(value, "as_dict"):
            return value.as_dict()
        return value

    # =====================================================
    # 1. WORKFLOW CONFIGURATION
    # =====================================================

    workflow_data = {
        "name": workflow.name,
        "document_type": workflow.document_type,
        "is_active": workflow.is_active,
        "workflow_state_field": workflow.workflow_state_field,
        "override_status": workflow.override_status,
        "send_email_alert": workflow.send_email_alert,
        "states": [],
        "transitions": []
    }

    # =====================================================
    # 2. WORKFLOW STATES
    # =====================================================

    for row in workflow.states:
        workflow_data["states"].append({
            "state": row.state,
            "doc_status": row.doc_status,
            "update_field": row.update_field,
            "update_value": row.update_value,
            "allow_edit": row.allow_edit
        })

    # =====================================================
    # 3. WORKFLOW TRANSITIONS
    # =====================================================

    for row in workflow.transitions:
        workflow_data["transitions"].append({
            "state": row.state,
            "action": row.action,
            "next_state": row.next_state,
            "allowed": row.allowed,
            "allow_self_approval": row.allow_self_approval,
            "condition": row.condition
        })

    print("\n### WORKFLOW CONFIGURATION ###")
    print(json.dumps(workflow_data, indent=4, ensure_ascii=False, default=str))

    # =====================================================
    # 4. DOCUMENT TYPE INFORMATION
    # =====================================================

    doctype = workflow.document_type

    print("\n### DOCUMENT TYPE ###")
    print("Doctype:", doctype)

    meta = frappe.get_meta(doctype)

    print("Is Submittable:", meta.is_submittable)
    print("Has Workflow State Field:", workflow.workflow_state_field)

    print("\n### RELEVANT FIELDS ###")

    for field in meta.fields:
        if (
            field.fieldname == workflow.workflow_state_field
            or field.fieldtype in ("Link", "Dynamic Link")
            or field.fieldname in (
                "docstatus",
                "owner",
                "modified",
                "modified_by",
                "company",
                "party",
                "party_type",
                "paid_amount",
                "posting_date",
                "workflow_state"
            )
        ):
            print({
                "fieldname": field.fieldname,
                "label": field.label,
                "fieldtype": field.fieldtype,
                "options": field.options,
                "read_only": field.read_only,
                "reqd": field.reqd
            })

    # =====================================================
    # 5. WORKFLOW ACTIONS
    # =====================================================

    print("\n### WORKFLOW ACTION RECORDS ###")

    if frappe.db.exists("DocType", "Workflow Action"):
        action_meta = frappe.get_meta("Workflow Action")

        available_fields = [
            f.fieldname for f in action_meta.fields
        ]

        fields = [
            f for f in [
                "name",
                "reference_doctype",
                "reference_name",
                "workflow_state",
                "status",
                "completed_by",
                "completed_by_role",
                "assigned_by",
                "creation",
                "modified"
            ]
            if f in available_fields
        ]

        actions = frappe.get_all(
            "Workflow Action",
            filters={
                "reference_doctype": doctype
            },
            fields=fields,
            order_by="creation desc",
            limit_page_length=50
        )

        print(json.dumps(actions, indent=4, ensure_ascii=False, default=str))

    # =====================================================
    # 6. PERMISSION INFORMATION
    # =====================================================

    print("\n### DOCTYPE PERMISSIONS ###")

    for permission in meta.permissions:
        print({
            "role": permission.role,
            "read": permission.read,
            "write": permission.write,
            "create": permission.create,
            "submit": permission.submit,
            "cancel": permission.cancel,
            "amend": permission.amend
        })

    # =====================================================
    # 7. WORKFLOW RELATED CUSTOM FIELDS
    # =====================================================

    print("\n### CUSTOM FIELDS ###")

    custom_fields = frappe.get_all(
        "Custom Field",
        filters={"dt": doctype},
        fields=[
            "fieldname",
            "label",
            "fieldtype",
            "options",
            "insert_after",
            "read_only",
            "hidden"
        ],
        order_by="creation asc"
    )

    print(json.dumps(
        custom_fields,
        indent=4,
        ensure_ascii=False,
        default=str
    ))

    print("\n" + "=" * 100)
    print("DEBUG WORKFLOW SELESAI")
    print("=" * 100)



def debug_payment_entry_workflow():

    workflows = frappe.get_all(
        "Workflow",
        filters={
            "document_type": "Payment Entry"
        },
        fields=[
            "name",
            "is_active",
            "workflow_state_field"
        ]
    )

    result = {
        "workflows": [],
        "payment_entry_fields": [],
    }

    for wf in workflows:

        doc = frappe.get_doc(
            "Workflow",
            wf.name
        )

        result["workflows"].append({
            "name": doc.name,
            "is_active": doc.is_active,
            "workflow_state_field": doc.workflow_state_field,

            "states": [
                {
                    "state": row.state,
                    "doc_status": row.doc_status,
                    "allow_edit": row.allow_edit
                }
                for row in doc.states
            ],

            "transitions": [
                {
                    "state": row.state,
                    "action": row.action,
                    "next_state": row.next_state,
                    "allowed": row.allowed,
                    "condition": row.condition
                }
                for row in doc.transitions
            ]
        })

    meta = frappe.get_meta("Payment Entry")

    fields = [
        "workflow_state",
        "payment_status",
        "kcm_reference",
        "kcm_response",
        "mode_of_payment",
        "payment_type",
        "docstatus"
    ]

    for fieldname in fields:

        if meta.has_field(fieldname):
            field = meta.get_field(fieldname)

            result["payment_entry_fields"].append({
                "fieldname": field.fieldname,
                "fieldtype": field.fieldtype,
                "options": field.options
            })

    print(frappe.as_json(result, indent=2))



import frappe

def test_payment_entry_before_cancel(name):
    doc = frappe.get_doc("Payment Entry", name)

    fn = frappe.get_attr(
        "sth.overrides.payment_entry.prevent_cancel_success_mandiri_kcm"
    )

    try:
        fn(doc, "before_cancel")

        return {
            "payment_entry": name,
            "hook": "before_cancel",
            "result": "LOLOS",
            "message": "Fungsi selesai tanpa exception. Dokumen tidak dibatalkan."
        }

    except Exception as e:
        return {
            "payment_entry": name,
            "hook": "before_cancel",
            "result": "DITOLAK",
            "exception": type(e).__name__,
            "message": str(e),
            "document_status": doc.docstatus
        }




def get_payroll_employee_preview(
    debit_bank_name,
    debit_account_no=None,
    amount=1000000
):
    import frappe

    amount = int(amount)

    def normalize_bank_group(bank_name):
        name = (bank_name or "").strip().upper()

        # Bank Mandiri dan Bank Syariah Mandiri
        # dianggap satu kelompok untuk transfer IBU.
        if "MANDIRI" in name:
            return "MANDIRI"

        return name

    # Ambil bank pengirim berdasarkan nama atau ID Bank
    debit_bank = frappe.db.get_value(
        "Bank",
        {"bank_name": ["like", f"%{debit_bank_name}%"]},
        ["name", "bank_name", "bank_code"],
        as_dict=True
    )

    if not debit_bank:
        debit_bank = frappe.db.get_value(
            "Bank",
            debit_bank_name,
            ["name", "bank_name", "bank_code"],
            as_dict=True
        )

    if not debit_bank:
        return {
            "success": False,
            "error": "Bank pengirim tidak ditemukan",
            "debit_bank_name": debit_bank_name
        }

    employees = frappe.get_all(
        "Employee",
        filters={
            "unit": "TJHO",
            "nama_bank": ["is", "set"]
        },
        fields=[
            "name",
            "employee_name",
            "bank_ac_no",
            "nama_bank"
        ],
        order_by="employee_name asc",
        limit_page_length=0
    )

    rows = []
    errors = []

    for employee in employees:
        bank = frappe.db.get_value(
            "Bank",
            employee.nama_bank,
            ["name", "bank_name", "bank_code"],
            as_dict=True
        )

        if not bank:
            errors.append({
                "employee": employee.name,
                "employee_name": employee.employee_name,
                "error": "Bank tidak ditemukan",
                "nama_bank": employee.nama_bank
            })
            continue

        # Bandingkan kelompok bank, bukan hanya ID Bank.
        same_bank = (
            normalize_bank_group(bank.bank_name)
            == normalize_bank_group(debit_bank.bank_name)
        )

        ft_service = "IBU" if same_bank else "OBU"

        row = {
            "employee": employee.name,
            "employee_name": employee.employee_name,
            "to_acc_no": employee.bank_ac_no,
            "nama_bank": bank.bank_name,
            "to_acc_bank_code": (
                None if same_bank else bank.bank_code
            ),
            "transfer_currency": "IDR",
            "transfer_amount": amount,
            "ft_service": ft_service,
            "transaction_remark": (
                "Trf InHouse" if same_bank else "Trf Online"
            ),
            "bank_found": True,
            "same_bank": same_bank
        }

        if not employee.bank_ac_no:
            errors.append({
                "employee": employee.name,
                "employee_name": employee.employee_name,
                "error": "Nomor rekening kosong"
            })

        if not same_bank and not bank.bank_code:
            errors.append({
                "employee": employee.name,
                "employee_name": employee.employee_name,
                "error": "Bank Code kosong",
                "nama_bank": bank.bank_name
            })

        rows.append(row)

    return {
        "success": True,
        "summary": {
            "unit": "TJHO",
            "debit_bank": debit_bank.bank_name,
            "debit_bank_code": debit_bank.bank_code,
            "debit_account_no": debit_account_no,
            "amount_per_employee": amount,
            "total_records": len(rows),
            "total_amount": sum(
                row["transfer_amount"] for row in rows
            ),
            "same_bank": sum(
                1 for row in rows if row["same_bank"]
            ),
            "different_bank": sum(
                1 for row in rows if not row["same_bank"]
            ),
            "IBU": sum(
                1 for row in rows if row["ft_service"] == "IBU"
            ),
            "OBU": sum(
                1 for row in rows if row["ft_service"] == "OBU"
            ),
            "errors": len(errors)
        },
        "rows": rows,
        "errors": errors
    }
