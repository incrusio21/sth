# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import scrub, unscrub
from frappe.desk.reportview import get_filters_cond, get_match_cond
from frappe.permissions import has_permission
from frappe.utils import cint, nowdate, unique
from sth.api import get_permission_for_komparasi
from erpnext.controllers.queries import has_ignored_field


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_bank_query(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
	reference_doctype: str | None = None,
	ignore_user_permissions: bool = True,
):
	doctype = "Bank"
	doctype_child = "Bank Account"
	conditions = []
	fields = get_fields(doctype, ["name"])
	ignore_permissions = True
	filters = filters or {}
	filters_child = {}

	if reference_doctype and ignore_user_permissions:
		ignore_permissions = has_ignored_field(reference_doctype, doctype) and has_permission(
			doctype,
			ptype="select" if frappe.only_has_select_perm(doctype) else "read",
		)

	mcond = "" if ignore_permissions else get_match_cond(doctype)
	if filters.get("company"):
		filters_child["company"] = filters["company"]
		del filters["company"]
	
	return frappe.db.sql(
		"""select {fields} from `tabBank`
		left join `tabBank Account` on `tabBank Account`.bank = `tabBank`.name
		where (`tabBank`.{key} like %(txt)s)
			{fcond} {mcond} {fcondchild}
		group by `tabBank`.name
		order by
			(case when locate(%(_txt)s, `tabBank`.name) > 0 then locate(%(_txt)s, `tabBank`.name) else 99999 end),
			`tabBank`.idx desc,
			`tabBank`.name
		
		limit %(page_len)s offset %(start)s
		 """.format(
			**{
				"fields": ", ".join(fields),
				"key": searchfield,
				"fcond": get_filters_cond(doctype, filters, conditions) if filters else "",
				"fcondchild": get_filters_cond(doctype_child, filters_child, conditions, ignore_permissions=True) if filters_child else "",
				"mcond": mcond,
			}
		),
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)
	
@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def kegiatan_query(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
	reference_doctype: str | None = None,
	ignore_user_permissions: bool = True,
):
	doctype = "Kegiatan"
	doctype_child = "Kegiatan Company"
	conditions = []
	fields = get_fields(doctype, ["name", "nm_kgt"])
	ignore_permissions = True
	filters = filters or {}
	filters_child = {}

	if reference_doctype and ignore_user_permissions:
		ignore_permissions = has_ignored_field(reference_doctype, doctype) and has_permission(
			doctype,
			ptype="select" if frappe.only_has_select_perm(doctype) else "read",
		)

	mcond = "" if ignore_permissions else get_match_cond(doctype)
	if filters.get("company"):
		filters_child["company"] = filters["company"]
		del filters["company"]

	if not filters.get("is_group"):
		filters["is_group"] = 0
	
	return frappe.db.sql(
		"""select {fields} from `tabKegiatan`
		left join `tabKegiatan Company` on `tabKegiatan Company`.parent = `tabKegiatan`.name
		where (`tabKegiatan`.{key} like %(txt)s
				or nm_kgt like %(txt)s)
			{fcond} {mcond} {fcondchild}
		order by
			(case when locate(%(_txt)s, `tabKegiatan`.name) > 0 then locate(%(_txt)s, `tabKegiatan`.name) else 99999 end),
			(case when locate(%(_txt)s, nm_kgt) > 0 then locate(%(_txt)s, nm_kgt) else 99999 end),
			`tabKegiatan`.idx desc,
			`tabKegiatan`.name, nm_kgt
		limit %(page_len)s offset %(start)s""".format(
			**{
				"fields": ", ".join(fields),
				"key": searchfield,
				"fcond": get_filters_cond(doctype, filters, conditions) if filters else "",
				"fcondchild": get_filters_cond(doctype_child, filters_child, conditions, ignore_permissions=True) if filters_child else "",
				"mcond": mcond,
			}
		),
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def material_kegiatan_query(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
	as_dict=False
):
	doctype = "Item"
	doctype_child = "Kegiatan Material"

	conditions = []
	filters_child = {}

	if isinstance(filters, str):
		filters = json.loads(filters)
		
	# Get searchfields from meta and use in Item Link field query
	meta = frappe.get_meta(doctype, cached=True)
	searchfields = meta.get_search_fields()

	columns = ""
	extra_searchfields = ["`tabItem`." + field for field in searchfields if field not in ["name", "description"]]

	if extra_searchfields:
		columns += ", " + ", ".join(extra_searchfields)

	if "description" in searchfields:
		columns += """, if(length(tabItem.description) > 40, \
			concat(substr(tabItem.description, 1, 40), "..."), description) as description"""

	searchfields = searchfields + [
		field
		for field in [searchfield or "name", "item_code", "item_group", "item_name"]
		if field not in searchfields
	]
	searchfields = " or ".join(["`tabItem`." + field + " like %(txt)s" for field in searchfields])

	description_cond = ""
	if frappe.db.count(doctype, cache=True) < 50000:
		# scan description only if items are less than 50000
		description_cond = "or tabItem.description LIKE %(txt)s"

	if filters and isinstance(filters, dict):
		if filters.get("kegiatan"):
			filters_child["kegiatan"] = filters["kegiatan"]
			del filters["kegiatan"]
		else:
			filters.pop("kegiatan", None)

	return frappe.db.sql(
		"""select
			tabItem.name {columns}
		from tabItem
		join `tabKegiatan Material` on `tabKegiatan Material`.item_code = `tabItem`.name
		where tabItem.docstatus < 2
			and tabItem.disabled=0
			and tabItem.has_variants=0
			and (tabItem.end_of_life > %(today)s or ifnull(tabItem.end_of_life, '0000-00-00')='0000-00-00')
			and ({scond} or tabItem.item_code IN (select parent from `tabItem Barcode` where barcode LIKE %(txt)s)
				{description_cond})
			{fcond} {mcond}
		order by
			if(locate(%(_txt)s, tabItem.name), locate(%(_txt)s, tabItem.name), 99999),
			if(locate(%(_txt)s, item_name), locate(%(_txt)s, item_name), 99999),
			tabItem.idx desc,
			tabItem.name, item_name
		limit %(start)s, %(page_len)s """.format(
			columns=columns,
			scond=searchfields,
			fcond=get_filters_cond(doctype, filters, conditions).replace("%", "%%"),
			fcondchild=get_filters_cond(doctype_child, filters_child, conditions, ignore_permissions=True) if filters_child else "",
			mcond=get_match_cond(doctype).replace("%", "%%"),
			description_cond=description_cond,
		),
		{
			"today": nowdate(),
			"txt": "%%%s%%" % txt,
			"_txt": txt.replace("%", ""),
			"start": start,
			"page_len": page_len,
		},
		as_dict=as_dict
	)

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def employee_designation_query(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
	reference_doctype: str | None = None,
	ignore_user_permissions: bool = True,
):
	doctype = "Employee"
	doctype_child = "Designation"
	conditions = []
	fields = get_fields(doctype, ["name", "employee_name"])
	ignore_permissions = True
	filters = filters or {}
	filters_child = {}

	if reference_doctype and ignore_user_permissions:
		ignore_permissions = has_ignored_field(reference_doctype, doctype) and has_permission(
			doctype,
			ptype="select" if frappe.only_has_select_perm(doctype) else "read",
		)

	mcond = "" if ignore_permissions else get_match_cond(doctype)
	if filters.get("supervisi"):
		filters_child["custom_supervisi"] = filters["supervisi"]
		del filters["supervisi"]

	if filters.get("is_traksi"):
		filters_child["is_jabatan_traksi"] = filters["is_traksi"]
		del filters["is_traksi"]

	return frappe.db.sql(
		"""select {fields} from `tabEmployee`
		join `tabDesignation` on `tabDesignation`.name = `tabEmployee`.designation
		where status in ('Active', 'Suspended')
			and `tabEmployee`.docstatus < 2
			and (`tabEmployee`.{key} like %(txt)s
				or `tabEmployee`.employee_name like %(txt)s)
			{fcond} {mcond} {fcondchild}
		order by
			(case when locate(%(_txt)s, `tabEmployee`.name) > 0 then locate(%(_txt)s, `tabEmployee`.name) else 99999 end),
			(case when locate(%(_txt)s, `tabEmployee`.employee_name) > 0 then locate(%(_txt)s, `tabEmployee`.employee_name) else 99999 end),
			`tabEmployee`.idx desc,
			`tabEmployee`.name, `tabEmployee`.employee_name
		limit %(page_len)s offset %(start)s""".format(
			**{
				"fields": ", ".join(fields),
				"key": searchfield,
				"fcond": get_filters_cond(doctype, filters, conditions) if filters else "",
				"fcondchild": get_filters_cond(doctype_child, filters_child, conditions, ignore_permissions=True) if filters_child else "",
				"mcond": mcond,
			}
		),
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)

@frappe.whitelist()
def get_rencana_kerja_harian(kode_kegiatan, divisi, blok, posting_date, is_bibitan=False):
	fieldname = "batch" if cint(is_bibitan) else "blok"

	# Kegiatan, blok, dan RKB-nya tinggal di baris Detail RKH Kegiatan sejak satu RKH
	# boleh memuat beberapa kegiatan sekaligus, jadi pencariannya lewat baris itu.
	rkh = frappe.db.sql("""
		SELECT rkh.name AS rencana_kerja_harian, k.voucher_type, k.voucher_no
		FROM `tabRencana Kerja Harian` rkh
		INNER JOIN `tabDetail RKH Kegiatan` k ON k.parent = rkh.name
		WHERE rkh.docstatus = 1
			AND rkh.divisi = %(divisi)s
			AND rkh.posting_date = %(posting_date)s
			AND k.kegiatan = %(kode_kegiatan)s
			AND k.{fieldname} = %(blok)s
		ORDER BY rkh.creation
		LIMIT 1
	""".format(fieldname=fieldname), {
		"divisi": divisi,
		"posting_date": posting_date,
		"kode_kegiatan": kode_kegiatan,
		"blok": blok,
	}, as_dict=1)

	if not rkh:
		frappe.throw(""" Rencana Kerja Harian not Found for Filters <br>
			Kegiatan : {} <br>
			Divisi : {} <br>
			{} : {} <br>
			Date : {} """.format(kode_kegiatan, divisi, unscrub(fieldname), blok, posting_date))

	rkh = rkh[0]

	# no rencana kerja harian
	ress = {
		**rkh,
		"material": frappe.db.get_all("Detail RKH Material",
			filters={"parent": rkh["rencana_kerja_harian"]}, fields=["item", "uom"]
		)
	}

	return ress

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_payment_terms_for_references(doctype, txt, searchfield, start, page_len, filters) -> list:
	terms = []
	if filters:
		schedule_filters = {"parent": filters.get("reference"), "term_used": 0}
		if filters.get("reference_doctype") == "Ganti Rugi Lahan":
			schedule_filters["diajukan"] = 1

		terms = frappe.db.get_all(
			"Proposal Schedule",
			filters=schedule_filters,
			fields=["payment_term"],
			limit=page_len,
			as_list=1,
		)
	return terms

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def month_query(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters,
	reference_doctype: str | None = None,
	ignore_user_permissions: bool = True,
):
	doctype = "Months"
	conditions = []
	fields = get_fields(doctype, ["name", "month_number"])
	ignore_permissions = True
	filters = filters or {}

	if reference_doctype and ignore_user_permissions:
		ignore_permissions = has_ignored_field(reference_doctype, doctype) and has_permission(
			doctype,
			ptype="select" if frappe.only_has_select_perm(doctype) else "read",
		)

	mcond = "" if ignore_permissions else get_match_cond(doctype)
	
	return frappe.db.sql(
		"""select {fields} from `tabMonths`
		where ({key} like %(txt)s or month_number like %(txt)s)
			{fcond} {mcond}
		order by
			(case when locate(%(_txt)s, name) > 0 then locate(%(_txt)s, name) else 99999 end),
			month_number asc
		limit %(page_len)s offset %(start)s""".format(
			**{
				"fields": ", ".join(fields),
				"key": searchfield,
				"fcond": get_filters_cond(doctype, filters, conditions) if filters else "",
				"mcond": mcond,
			}
		),
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)

def get_fields(doctype, fields=None):
	if fields is None:
		fields = []
	meta = frappe.get_meta(doctype)
	fields.extend(meta.get_search_fields())

	if meta.title_field and meta.title_field.strip() not in fields:
		fields.insert(1, meta.title_field.strip())
	
	return unique([f"`tab{doctype}`.{f}" for f in fields])


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def unit_query(doctype, txt, searchfield, start, page_len, filters,reference_doctype: str | None = None):
	conditions = []
	fields = get_fields(doctype, ["name"])
	filters = filters or {}

	user = frappe.session.user
	employee = frappe.get_value("Employee",{"user_id":user})
	exist_jobs = frappe.db.exists("Employee Job",{"parent": employee})

	custom_cond = ""
	if employee:
		if exist_jobs:
			custom_cond = f"and ej.parent = '{employee}'"
	elif reference_doctype not in ["Employee","Employee Job"] and user != "Administrator":
		custom_cond = "and 1=0"

	return frappe.db.sql(
		"""
			select {fields} from `tabUnit`
			left join `tabEmployee Job` ej on ej.job_unit = `tabUnit`.name
			where `tabUnit`.{key} like %(txt)s {fcond} {custom_cond}
			order by
				(case when locate(%(_txt)s, `tabUnit`.name) > 0 then locate(%(_txt)s, `tabUnit`.name) else 99999 end),
				`tabUnit`.idx desc,
				`tabUnit`.name
			limit %(page_len)s offset %(start)s
		""".format(
			**{
				"fields": ", ".join(fields),
				"key": searchfield,
				"fcond": get_filters_cond(doctype, filters, conditions) if filters else "",
				"custom_cond":custom_cond
			}
		),
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def unit_plantation_or_mill_query(doctype, txt, searchfield, start, page_len, filters, reference_doctype: str | None = None):
	doctype = "Unit"
	conditions = []
	fields = get_fields(doctype, ["name"])
	filters = filters or {}

	fcond = get_filters_cond(doctype, filters, conditions) if filters else ""

	return frappe.db.sql(
		"""
			select {fields} from `tabUnit`
			where `tabUnit`.{key} like %(txt)s
				and (`tabUnit`.plantation = 1 or `tabUnit`.mill = 1)
				{fcond}
			order by
				(case when locate(%(_txt)s, `tabUnit`.name) > 0 then locate(%(_txt)s, `tabUnit`.name) else 99999 end),
				`tabUnit`.idx desc,
				`tabUnit`.name
			limit %(page_len)s offset %(start)s
		""".format(
			**{
				"fields": ", ".join(fields),
				"key": searchfield,
				"fcond": fcond,
			}
		),
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_berita_acara(doctype, txt, searchfield, start, page_len, filters):

	conditions = []
	fields = ", ".join(get_fields(doctype, ["name"]))
	fcond = get_filters_cond(doctype, filters, conditions) if filters else ""
	return frappe.db.sql(
		f"""
			select {fields} from `tabBerita Acara`
			where `tabBerita Acara`.{searchfield} like %(txt)s {fcond}
			order by
				(case when locate(%(_txt)s, `tabBerita Acara`.name) > 0 then locate(%(_txt)s, `tabBerita Acara`.name) else 99999 end),
				`tabBerita Acara`.creation desc,
				`tabBerita Acara`.name
			limit %(page_len)s offset %(start)s
		""",
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def customer_query(doctype, txt, searchfield, start, page_len, filters):

	conditions = []
	fields = ", ".join(get_fields(doctype, ["name", "customer_name"]))
	fcond = get_filters_cond(doctype, filters, conditions) if filters else ""
	return frappe.db.sql(
			f"""
					select {fields}
					from `tabCustomer`
					where (
							`tabCustomer`.name like %(txt)s
							or `tabCustomer`.customer_name like %(txt)s
					) {fcond}
					order by
							(case
									when locate(%(_txt)s, `tabCustomer`.name) > 0
									then locate(%(_txt)s, `tabCustomer`.name)
									else 99999
							end),
							`tabCustomer`.name
					limit %(page_len)s offset %(start)s
			""",
			{
					"txt": f"%{txt}%",
					"_txt": txt.replace("%", ""),
					"start": start,
					"page_len": page_len
			}
	)

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def item_group_query(doctype, txt, searchfield, start, page_len, filters):
	conditions = []
	fields = ", ".join(get_fields(doctype, ["name", "item_group_name", "parent_item_group"]))
	fcond = get_filters_cond(doctype, filters, conditions) if filters else ""
	return frappe.db.sql(
		f"""
			select {fields} from `tabItem Group`
			where `tabItem Group`.{searchfield} like %(txt)s {fcond}
			order by
				(case when locate(%(_txt)s, `tabItem Group`.name) > 0 then locate(%(_txt)s, `tabItem Group`.name) else 99999 end),
				`tabItem Group`.name
			limit %(page_len)s offset %(start)s
		""",
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": 999999}
	)

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_items_query(doctype, txt, searchfield, start, page_len, filters):
	conditions = []
	fields = ", ".join(["`tabItem`.name","`tabItem`.item_name","ig1.item_group_name", "ig2.item_group_name","`tabItem`.description","`tabItem`.stock_uom","COALESCE(FORMAT(bin.total_qty, 2), '0.00')"])
	# fields = ", ".join(get_fields(doctype,["name"]))

	ccond = ""

	if filters:
		if filters.get("warehouse"):
			ccond += " AND b.warehouse = '{}'".format(filters.get("warehouse"))
			filters.pop("warehouse", None)

	fcond = get_filters_cond(doctype, filters, conditions) if filters else ""

	searchfields = frappe.get_meta(doctype).get_search_fields()
	searchfields = " or ".join(f"`tab{doctype}`.{field} like %(txt)s" for field in searchfields)

	return frappe.db.sql(
		f"""
			select {fields} from `tabItem`
			left join `tabItem Group` ig1 on ig1.name = `tabItem`.item_group
			left join `tabItem Group` ig2 on ig2.name = `tabItem`.kelompok_barang
			left join (
				select sum(b.actual_qty) as total_qty , b.item_code from `tabBin` b
				where 1=1 {ccond}
				group by b.item_code 
			) bin on bin.item_code = `tabItem`.name
			where ({searchfields}) {fcond} 
			order by
				(case when locate(%(_txt)s, `tabItem`.item_name) > 0 then locate(%(_txt)s, `tabItem`.item_name) else 99999 end),
				`tabItem`.item_name, `tabItem`.name
			limit %(page_len)s offset %(start)s
		""",
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": page_len}
	)
 
@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def item_uom_query(doctype, txt, searchfield, start, page_len, filters):
	"""Satuan yang punya konversi di master Item. Dipasang filter_link_bawaan.js."""
	item_code = (filters or {}).get("item_code")
	if not item_code:
		return []

	return frappe.get_all(
		"UOM Conversion Detail",
		filters={"parenttype": "Item", "parent": item_code, "uom": ["like", f"%{txt}%"]},
		fields=["uom"],
		order_by="idx",
		limit_start=start,
		limit_page_length=page_len,
		as_list=True,
	)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_expense_claim_type(doctype, txt, searchfield, start, page_len, filters):
	return frappe.db.sql("""
		SELECT name
		FROM `tabExpense Claim Type`
		WHERE is_hrd = 1
		AND name LIKE %(txt)s
		LIMIT %(start)s, %(page_len)s
	""", {
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len
	})

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_expense_claim_type_kas(doctype, txt, searchfield, start, page_len, filters):
	return frappe.db.sql("""
		SELECT ect.name
		FROM `tabExpense Claim Type` ect 
		JOIN `tabPDO Type` pdo ON ect.custom_pdo_type = pdo.name
		JOIN `tabPDO Category Type Table` pdot ON pdot.parent = pdo.name AND pdot.category = "Kas"
		WHERE ect.name LIKE %(txt)s
		ORDER BY name
		LIMIT %(start)s, %(page_len)s
	""", {
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len
	})


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_wh_prec(doctype, txt, searchfield, start, page_len, filters):
	params = {
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len
	}
	fcond = ""
	if filters:
		if filters.get("company"):
			fcond += " AND w.company = %(company)s"
			params["company"] = filters.get("company")

		if filters.get("unit"):
			fcond += " AND u.name = %(unit)s"
			params["unit"] = filters.get("unit")

	user_permissions = frappe.get_all(
		"User Permission",
		filters={
			"user": frappe.session.user,
			"allow": "Unit"
		},
		pluck="for_value"
	)
	if user_permissions:
		fcond += " AND u.name IN %(units)s"
		params["units"] = tuple(user_permissions)

	return frappe.db.sql(f"""
		SELECT w.name
		FROM `tabWarehouse` w 
		JOIN `tabUnit` u ON w.unit = u.name
		WHERE w.name LIKE %(txt)s AND w.is_group = 0 AND w.central = 1 AND u.ho = 1 {fcond}
		ORDER BY name
		LIMIT %(start)s, %(page_len)s
	""", params)
 
@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_non_stock_non_asset_items(doctype, txt, searchfield, start, page_len, filters):

	condition = ""
	if filters and filters.get("proposal_type") != "Capex":
		condition = "AND ig.kelompok_asset = 0"
		
	return frappe.db.sql("""
		SELECT i.name, i.item_name
		FROM `tabItem` i
		JOIN `tabItem Group` ig ON ig.name = i.item_group
		WHERE i.is_stock_item = 0
			{condition}
			AND (
				i.name LIKE %(txt)s
				OR i.item_name LIKE %(txt)s
			)
		LIMIT %(start)s, %(page_len)s
	""".format(condition=condition), {
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len
	})
 
# @frappe.whitelist()
# @frappe.validate_and_sanitize_search_inputs
# def unit_query_by_company(doctype, txt, searchfield, start, page_len, filters):
# 	company = filters.get("company") if filters else None

# 	conditions = ""
# 	values = {
# 		"txt": f"%{txt}%",
# 		"start": start,
# 		"page_len": page_len
# 	}

# 	if company:
# 		conditions += " AND company = %(company)s"
# 		values["company"] = company

# 	conditions += " AND mill = 1"

# 	return frappe.db.sql(f"""
# 		SELECT name
# 		FROM `tabUnit`
# 		WHERE
# 			{searchfield} LIKE %(txt)s
# 			{conditions}
# 		ORDER BY name
# 		LIMIT %(start)s, %(page_len)s
# 	""", values)

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def monitoring_proses_control_query(
	doctype,
	txt,
	searchfield,
	start,
	page_len,
	filters=None,
):
	filters = json.loads(filters) if isinstance(filters, str) else (filters or {})

	conditions = [
		"docstatus < 2"
	]

	values = {
		"txt": f"%{txt}%",
		"start": start,
		"page_len": page_len,
	}

	if filters.get("company"):
			conditions.append("company = %(company)s")
			values["company"] = filters["company"]

	if filters.get("unit"):
			conditions.append("unit = %(unit)s")
			values["unit"] = filters["unit"]

	return frappe.db.sql(
		f"""
		SELECT
			name
		FROM `tabMonitoring Proses Control`
		WHERE
			{" AND ".join(conditions)}
			AND (
				{searchfield} LIKE %(txt)s
				OR name LIKE %(txt)s
			)
		ORDER BY
			tgl DESC
		LIMIT %(start)s, %(page_len)s
		""",
		values,
	)
 
@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def unit_query_for_plantation_and_mill(doctype, txt, searchfield, start, page_len, filters):
	filters = frappe.parse_json(filters) if filters else {}

	company = filters.get("company")

	return frappe.db.sql(
		f"""
		SELECT
			name,
			nama
		FROM `tabUnit`
		WHERE
			company = %(company)s
			AND mill = 1
			AND (
				name LIKE %(txt)s
				OR nama LIKE %(txt)s
			)
		ORDER BY name
		LIMIT %(start)s, %(page_len)s
		""",
		{
			"company": company,
			"txt": f"%{txt}%",
			"start": start,
			"page_len": page_len,
		},
	)
 
import frappe

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def contract_template_query(doctype, txt, searchfield, start, page_len, filters):
    return frappe.db.sql(
        """
        SELECT name, name AS description
        FROM `tabContract Template`
        WHERE name LIKE %(txt)s
        ORDER BY name ASC
        LIMIT %(start)s, %(page_len)s
        """,
        {"txt": f"%{txt}%", "start": start, "page_len": page_len},
    )

@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def komparasi_pr_sr_query(doctype, txt, searchfield, start, page_len, filters):
	permission = get_permission_for_komparasi()

	scond = " AND sq.workflow_state NOT IN ('Approved','Closed')"
	if permission != "All" and permission:
		scond = f" AND sq.workflow_state = '{permission}'"

	conditions = []
	fields = ", ".join(get_fields(doctype, ["name"]))
	fcond = get_filters_cond(doctype, filters, conditions) if filters else ""
	return frappe.db.sql(
		f"""
			select {fields} from `tabMaterial Request`
			join `tabSupplier Quotation` sq on sq.custom_material_request = `tabMaterial Request`.name
			where sq.status <> "Expired" 
				AND `tabMaterial Request`.{searchfield} like %(txt)s {fcond} {scond}
			group by `tabMaterial Request`.name
			order by
				(case when locate(%(_txt)s, `tabMaterial Request`.name) > 0 then locate(%(_txt)s, `tabMaterial Request`.name) else 99999 end),
				`tabMaterial Request`.name
			limit %(page_len)s offset %(start)s
		""",
		{"txt": "%%%s%%" % txt, "_txt": txt.replace("%", ""), "start": start, "page_len": 999999},debug=True
	)