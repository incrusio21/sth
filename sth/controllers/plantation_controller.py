# Copyright (c) 2025, DAS and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.utils import flt

from sth.controllers.accounts_controller import AccountsController

class PlantationController(AccountsController):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_qty_fieldname = {}
        self.fieldname_total = ["amount"]
        self.skip_table_amount = []
        self.skip_calculate_table = []
        self.skip_fieldname_amount = ["outstanding_amount"]
        self.kegiatan_fetch_fieldname = []
        self.kegiatan_fetch_if_empty_fieldname = []

    def validate(self):
        self.calculate()

        super().validate()

    def fetch_kegiatan_data(self):
        if not (self.kegiatan_fetch_fieldname or self.kegiatan_fetch_if_empty_fieldname):
            return
        
        if not (self.kegiatan and self.company):
            self.update({key: "" for key in self.kegiatan_fetch_fieldname})
        else:
            for fieldname in self.kegiatan_fetch_if_empty_fieldname:
                if self.get(fieldname) is None:
                    self.kegiatan_fetch_fieldname.append(fieldname)

            
            if self.kegiatan_fetch_fieldname:
                nilai = fetch_kegiatan_company(self.kegiatan, self.company, self.unit, self.divisi, self.get("blok"), self.kegiatan_fetch_fieldname)

                # tanpa baris Kegiatan Company tidak ada akun maupun tarifnya, jadi
                # upah dan jurnalnya pasti salah. dulu ini lolos sampai self.update(None)
                # dan meledak jadi TypeError yang tidak menjelaskan apa-apa
                if not nilai:
                    self.throw_kegiatan_company_kosong()

                self.update(nilai)

    def throw_kegiatan_company_kosong(self):
        """Pesan yang menyebut mana yang kurang: kegiatannya, atau baris company-nya."""
        if not frappe.db.exists("Kegiatan", self.kegiatan):
            frappe.throw(
                _("Kegiatan {0} tidak ditemukan.").format(frappe.bold(self.kegiatan)),
                title=_("Kegiatan Tidak Dikenali")
            )

        frappe.throw(
            _("Kegiatan {0} belum punya baris untuk Company {1} di tabel Kegiatan Company. "
              "Lengkapi dulu di master Kegiatan — akun dan tarif upahnya diambil dari situ."
              ).format(frappe.bold(self.kegiatan), frappe.bold(self.company)),
            title=_("Kegiatan Belum Diatur untuk Company Ini")
        )

    def calculate(self):
        self.fetch_kegiatan_data()
        
        self.calculate_item_table_values()
        self.calculate_grand_total()

    def calculate_item_table_values(self):
        for df in self._get_table_fields():
            if df.fieldname in self.skip_calculate_table:
                continue

            self.calculate_item_values(df.options, df.fieldname)

    def calculate_item_values(self, options, table_fieldname):
        total = { f: 0 for f in self.fieldname_total}
        table_item = self.get(table_fieldname)
        
        # set precision setiap table agar pembulatan untuk menghidari selesih grand total akibat floating-point precision
        precision = frappe.get_precision(options, "amount")
        max_qty = self.max_qty_fieldname.get(table_fieldname)

        for d in table_item:
            # update nilai rate atau qty sebelum perhitungan
            self.update_rate_or_qty_value(d, precision)

            if hasattr(self, "custom_amount_value"):
                self.custom_amount_value(d, precision)
            else:
                qty = self.get(max_qty)  if max_qty and d.qty > self.get(max_qty) else d.qty
                d.amount = flt((d.rate or 0) * qty, precision)

            # update nilai setelah menghitung amount
            self.update_value_after_amount(d, precision)

            for f in self.fieldname_total:
                if d.get(f):
                    total[f] += frappe.utils.flt(d.get(f))

        for total_field in self.fieldname_total:
            fieldname = f"{table_fieldname}_{total_field}"
            if not self.meta.has_field(fieldname):
                continue
            
            self.set(fieldname, flt(total[total_field], self.precision(fieldname)))

        self.after_calculate_item_values(table_fieldname, options, total)

    def update_rate_or_qty_value(self, item, precision):
        # set on child class if needed
        pass

    def update_value_after_amount(self, item, precision):
        # set on child class if needed
        pass
    
    def after_calculate_item_values(self, table_fieldname, options, total):
        # set on child class if needed
        pass

    def calculate_grand_total(self):
        grand_total = 0.0

        self.before_calculate_grand_total()

        amount_fieldname = list(filter(lambda key: "amount" in key, self.meta.get_valid_columns()))
        for fieldname in amount_fieldname:
            # skip perhitungan total untuk table/fieldname tertentu
            if fieldname.replace("_amount", "") in self.skip_table_amount \
                or fieldname in self.skip_fieldname_amount:
                continue

            grand_total += self.get(fieldname) or 0

        self.grand_total = grand_total

        self.after_calculate_grand_total()

    def before_calculate_grand_total(self):
        # set on child class if needed
        pass

    def after_calculate_grand_total(self):
        # set on child class if needed
        pass

@frappe.whitelist()
def fetch_kegiatan_company(kegiatan, company, unit=None, divisi=None, blok=None, fieldname=None):
    KEGIATAN_COMPANY_LEVELS = ("unit", "divisi", "blok")

    # Prioritas: unit + divisi + blok -> unit + divisi -> unit -> tanpa unit

    if isinstance(fieldname, str):
        try:
            fieldname = json.loads(fieldname)
        except ValueError:
            pass  # nama field tunggal, bukan JSON
    fields = [fieldname] if isinstance(fieldname, str) else (fieldname or ["name"])

    rows = frappe.get_all(
        "Kegiatan Company",
        filters={"parent": kegiatan, "company": company},
        fields=list(dict.fromkeys([*fields, *KEGIATAN_COMPANY_LEVELS])),
        order_by="idx",
    )

    # index per kombinasi (unit, divisi, blok); kalau dobel, baris pertama yang dipakai
    by_level = {}
    for r in rows:
        by_level.setdefault(tuple(r.get(f) or "" for f in KEGIATAN_COMPANY_LEVELS), r)

    values = (unit or "", divisi or "", blok or "")
    cocok = []
    for depth in range(len(values), -1, -1):
        if not all(values[:depth]):
            continue
        row = by_level.get(values[:depth] + ("",) * (len(values) - depth))
        if row:
            cocok.append(row)

    if not cocok:
        return None

    # "account as kegiatan_account" muncul di hasil query sebagai kegiatan_account,
    # jadi nilainya harus dibaca dan dikembalikan lewat nama aliasnya
    kolom = {f.split(" as ")[-1].strip(): f.split(" as ")[0].strip() for f in fields}
    nilai = frappe._dict({alias: cocok[0].get(alias) for alias in kolom})

    # Akun yang kosong di baris terpilih diambil dari baris lain company yang sama:
    # tingkat yang lebih umum dulu, lalu baris mana pun sesuai urutan tabel. Hanya
    # akun, karena tarif dan basis memang berbeda per unit dan 0 bisa disengaja.
    for alias, asal in kolom.items():
        if asal == "account" and not nilai[alias]:
            nilai[alias] = next((r[alias] for r in [*cocok, *rows] if r.get(alias)), None)

    return nilai
