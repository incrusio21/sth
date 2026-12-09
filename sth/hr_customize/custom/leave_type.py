# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import frappe
from frappe import _


def clear_cache(self, method):
	from sth.overrides.salary_slip import LEAVE_CODE_MAP

	frappe.cache().delete_value(LEAVE_CODE_MAP)


def get_disabled_leave_types(leave_types) -> list[str]:
	leave_types = [lt for lt in set(leave_types or []) if lt]
	if not leave_types:
		return []
	return frappe.get_all(
		"Leave Type",
		filters={"name": ["in", leave_types], "disabled": 1},
		pluck="name",
	)


def _throw_disabled(leave_types: list[str]):
	frappe.throw(
		_("Leave Type {0} sudah dinonaktifkan dan tidak bisa dipilih lagi.").format(
			", ".join(frappe.bold(lt) for lt in leave_types)
		),
		title=_("Leave Type Nonaktif"),
	)


def validate_leave_type_aktif(doc, method=None):
	"""Leave Application, Leave Allocation, Compensatory Leave Request.

	Hanya dicek waktu dokumen baru atau leave_type-nya diganti, supaya draft
	lama yang sudah memakai Leave Type itu tetap bisa disimpan/diproses.
	"""
	if not (doc.is_new() or doc.has_value_changed("leave_type")):
		return
	disabled = get_disabled_leave_types([doc.get("leave_type")])
	if disabled:
		_throw_disabled(disabled)


def validate_leave_policy_aktif(doc, method=None):
	"""Leave Policy: baris baru atau baris yang leave_type-nya diganti."""
	sebelumnya = doc.get_doc_before_save()
	lama = {d.leave_type for d in sebelumnya.get("leave_policy_details")} if sebelumnya else set()
	baru = {d.leave_type for d in doc.get("leave_policy_details") if d.leave_type} - lama
	disabled = get_disabled_leave_types(baru)
	if disabled:
		_throw_disabled(disabled)
