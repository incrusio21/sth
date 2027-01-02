# Copyright (c) 2027, DAS and contributors
# For license information, please see license.txt

"""Kiriman API berstatus Absent yang membawa Leave Type.

Tanpa database: yang diuji aturan normalisasinya, bukan penyimpanannya.
"""

from unittest import TestCase
from unittest.mock import patch

import frappe

from sth.custom.api import USER_API
from sth.overrides import attendance as modul

KODE = {"SAKIT RAWAT JALAN": "S1", "IZIN LAIN-LAIN": "P1"}


class DokumenPalsu(frappe._dict):
	"""Secukupnya untuk perbarui_attendance: field, meta, dan jejak simpannya."""

	def set(self, field, nilai):
		self[field] = nilai

	@property
	def meta(self):
		return frappe._dict(
			get_valid_columns=lambda: ["status", "leave_type", "tipe_absensi"]
		)

	def db_update(self):
		self["tersimpan"] = True

	def run_method(self, metode):
		self["metode"] = metode


def dok(status, leave_type=None, tipe_absensi=None, **lain):
	return DokumenPalsu(status=status, leave_type=leave_type, tipe_absensi=tipe_absensi, **lain)


class TestNormalisasiStatus(TestCase):
	def jalankan(self, fungsi, *args, user=USER_API):
		sesi = frappe._dict(user=user)
		db = frappe._dict(
			exists=lambda doctype, nama: nama in KODE,
			get_value=lambda doctype, nama, field: KODE.get(nama),
		)
		with patch.object(modul.frappe, "session", sesi), patch.object(modul.frappe, "db", db):
			return fungsi(*args)

	def perbarui(self, lama, kiriman):
		with patch.object(modul.frappe, "get_doc", return_value=lama):
			return self.jalankan(modul.perbarui_attendance, "HR-ATT-X", kiriman)

	def test_absent_dengan_leave_type_dari_api_jadi_on_leave(self):
		doc = dok("Absent", "SAKIT RAWAT JALAN", "M")
		self.jalankan(modul.normalisasi_status, doc)
		self.assertEqual(
			(doc.status, doc.leave_type, doc.tipe_absensi), ("On Leave", "SAKIT RAWAT JALAN", "S1")
		)

	def test_absent_tanpa_leave_type_tetap_mangkir(self):
		doc = dok("Absent", None, "M")
		self.jalankan(modul.normalisasi_status, doc)
		self.assertEqual((doc.status, doc.tipe_absensi), ("Absent", "M"))

	def test_present_dengan_leave_type_tidak_diubah(self):
		doc = dok("Present", "SAKIT RAWAT JALAN", "H")
		self.jalankan(modul.normalisasi_status, doc)
		self.assertEqual((doc.status, doc.tipe_absensi), ("Present", "H"))

	def test_input_manual_tidak_diubah(self):
		doc = dok("Absent", "SAKIT RAWAT JALAN", "M")
		self.jalankan(modul.normalisasi_status, doc, user="hr@example.com")
		self.assertEqual(doc.status, "Absent")

	def test_leave_type_tak_dikenal_ditolak_dan_tidak_tersimpan(self):
		lama = dok("Present", docstatus=1)
		with patch.object(modul.frappe, "throw", side_effect=frappe.ValidationError):
			with self.assertRaises(frappe.ValidationError):
				self.perbarui(lama, dok("Absent", "TIDAK ADA", "M"))
		self.assertNotIn("tersimpan", lama)

	def test_status_berisi_nama_leave_type_tetap_jalan(self):
		doc = dok("SAKIT RAWAT JALAN")
		self.jalankan(modul.normalisasi_status, doc)
		self.assertEqual((doc.status, doc.leave_type), ("On Leave", "SAKIT RAWAT JALAN"))

	def test_kiriman_ulang_absent_dengan_leave_type_jadi_on_leave(self):
		doc = self.perbarui(dok("Present", docstatus=1), dok("Absent", "SAKIT RAWAT JALAN", "M"))
		self.assertEqual((doc.status, doc.leave_type), ("On Leave", "SAKIT RAWAT JALAN"))
		self.assertTrue(doc.tersimpan)

	def test_revisi_jadi_mangkir_melepas_leave_type_lama(self):
		lama = dok("On Leave", "SAKIT RAWAT JALAN", "S1", docstatus=1)
		doc = self.perbarui(lama, dok("Absent", None, "M"))
		self.assertEqual((doc.status, doc.leave_type, doc.tipe_absensi), ("Absent", None, "M"))
