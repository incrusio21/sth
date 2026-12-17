# Copyright (c) 2025, DAS and Contributors
# See license.txt

from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_time, getdate


class TestTimbangan(FrappeTestCase):
	def jam_dn_retur(self, tanggal, jam, jam_asal):
		"""Jam DN Return sesudah disesuaikan terhadap DN asal tanggal 10-12-2026."""
		timbangan = frappe.new_doc("Timbangan")
		timbangan.delivery_note_asal = "DN-ASAL"
		dn = frappe._dict(posting_date=tanggal, posting_time=jam)
		asal = frappe._dict(posting_date=getdate("2026-12-10"), posting_time=jam_asal)
		with (
			patch("sth.mill.doctype.timbangan.timbangan.frappe.db.get_value", return_value=asal),
			patch("sth.mill.doctype.timbangan.timbangan.frappe.msgprint"),
		):
			timbangan.majukan_jam_dn_retur(dn)
		return get_time(dn.posting_time).strftime("%H:%M:%S")

	def test_jam_retur_lebih_awal_dimajukan(self):
		asal = timedelta(hours=17, minutes=50, seconds=18)
		self.assertEqual(self.jam_dn_retur("2026-12-10", "16:51:52", asal), "17:50:19")
		self.assertEqual(
			self.jam_dn_retur("2026-12-10", timedelta(hours=9, minutes=5), asal), "17:50:19"
		)

	def test_jam_retur_sesudah_dn_tidak_berubah(self):
		asal = timedelta(hours=17, minutes=50, seconds=18)
		self.assertEqual(self.jam_dn_retur("2026-12-10", "18:20:52", asal), "18:20:52")

	def test_beda_tanggal_tidak_disesuaikan(self):
		asal = timedelta(hours=17, minutes=50, seconds=18)
		self.assertEqual(self.jam_dn_retur("2026-12-09", "16:51:52", asal), "16:51:52")
		self.assertEqual(self.jam_dn_retur("2026-12-16", "16:51:52", asal), "16:51:52")

	def test_dn_asal_di_detik_terakhir_hari(self):
		asal = timedelta(hours=23, minutes=59, seconds=59)
		self.assertEqual(self.jam_dn_retur("2026-12-10", "16:51:52", asal), "23:59:59")
