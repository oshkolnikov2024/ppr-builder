"""Проверка окна программы: собирается, заполняется примером, отдаёт данные.

Запускается вместе с остальными тестами; окно не показывается.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

try:
    from tkinter import Tk
except ImportError:  # без графического окружения тест пропускается
    Tk = None

from ppr_builder import model  # noqa: E402


@unittest.skipIf(Tk is None, "tkinter недоступен")
class GuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Tk()
        cls.root.withdraw()
        from ppr_builder.gui import App

        cls.app = App(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def test_example_fills_everything(self):
        self.app.load_example()
        data = self.app.collect()
        issues = model.validate(data, self.app.db.work_types, self.app.db.special_factors)
        self.assertEqual(issues, [])
        self.assertEqual(data.work_types, ["earthworks", "concrete", "roof"])
        self.assertEqual(len(data.personnel), 6)
        complete, _ = model.completeness(data)
        self.assertEqual(complete, list(range(1, 16)))
        self.assertIn("15 из 15", self.app.footer_info.cget("text"))

    def test_empty_form_reports_issues(self):
        self.app.apply(model.InputData())
        data = self.app.collect()
        issues = model.validate(data, self.app.db.work_types, self.app.db.special_factors)
        self.assertGreaterEqual(len(issues), 15)
        self.assertIn("0 из 15", self.app.footer_info.cget("text"))

    def test_field_roundtrip(self):
        row = self.app.fields["object_name"]
        row.set("Проверка поля")
        self.assertEqual(row.get(), "Проверка поля")

    def test_work_type_checkboxes(self):
        for key, var in self.app.work_type_vars.items():
            var.set(True)
        self.assertEqual(len(self.app.selected_work_names()), 5)


if __name__ == "__main__":
    unittest.main()
