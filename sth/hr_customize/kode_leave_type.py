"""Leave Type dikenali lewat status_code-nya, bukan namanya.

Nama Leave Type boleh diganti (Rename ikut memindahkan Attendance, Leave
Allocation, dan Leave Application), tapi kode yang tertulis di kode program
tidak ikut. Kalau kode program mencari nama, hitungannya diam-diam jadi 0
setelah nama diganti. Karena itu semua pencarian Leave Type di kode memakai
kode di bawah; kodenya sendiri yang tidak boleh diubah.
"""

import frappe

KODE_CUTI = "C"
KODE_OFF_HARI_KE_7 = "L"
KODE_PERJALANAN_DINAS = "PD"


def leave_type_berkode(kode):
	"""Semua nama Leave Type ber-status_code `kode`.

	Tidak pernah kosong (isi "" kalau tidak ada) supaya aman dipakai di isin()
	query builder dan filter ("in", ...).
	"""
	return _peta_kode().get(kode) or [""]


def leave_type_utama(kode):
	"""Satu Leave Type ber-kode `kode`, untuk mengisi dokumen baru. Throw kalau tidak ada."""
	nama = sorted(n for n in leave_type_berkode(kode) if n)
	if not nama:
		frappe.throw(
			frappe._("Leave Type dengan Status Code {0} tidak ditemukan.").format(frappe.bold(kode)),
			title=frappe._("Leave Type Tidak Ada"),
		)
	return nama[0]


def berkode(leave_type, kode):
	"""True kalau Leave Type bernama `leave_type` ber-status_code `kode`."""
	return bool(leave_type) and leave_type in leave_type_berkode(kode)


def _peta_kode():
	# Disimpan per request, cukup satu query walau dipanggil per baris.
	if frappe.flags.get("peta_kode_leave_type") is None:
		peta = {}
		for d in frappe.get_all("Leave Type", fields=["name", "status_code"]):
			if d.status_code:
				peta.setdefault(d.status_code, []).append(d.name)
		frappe.flags.peta_kode_leave_type = peta
	return frappe.flags.peta_kode_leave_type
