"""Автотесты ППР-Конструктора: python main.py --selftest"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
import xml.dom.minidom as minidom

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ppr_builder import compose, database, docx, model  # noqa: E402

DATA = ROOT / "data"


def make_valid_data() -> model.InputData:
    data = model.InputData()
    data.customer = "ООО «Учебный заказчик»"
    data.contractor = "ООО «Учебный подрядчик»"
    data.ppr_author_org = "ООО «Разработчик»"
    data.object_name = "Учебный объект"
    data.work_boundaries = "Фундаменты в осях 1–4"
    data.address = "г. Учебный, д. 1"
    data.work_types = ["earthworks"]
    data.volumes = [{"name": "Разработка грунта", "unit": "м3", "quantity": "100"}]
    data.design_docs = [{"code": "КР-1", "title": "Фундаменты"}]
    data.work_start = "01.03.2027"
    data.work_end = "31.03.2027"
    data.sequence = [{"name": "Разработка грунта", "work_type": "Земляные работы"}]
    data.personnel = [{"profession": "Землекоп", "count": "3", "qualification": ""}]
    data.responsible = [{"role": "Производитель работ", "position": "Мастер", "name": "М. М. Мастеров", "phone": ""}]
    data.machinery = [{"name": "Экскаватор", "model": "ZX200", "count": "1"}]
    data.materials = [{"name": "Песок", "supplier": "подрядчик", "delivery": "до 05.03.2027"}]
    data.developed_by_position = "Инженер"
    data.developed_by_name = "Р. Р. Разработкин"
    data.approved_by_position = "ГИП"
    data.approved_by_name = "У. У. Утверждаев"
    data.object_state = model.OBJECT_STATES[0]
    return data


class ModelTest(unittest.TestCase):
    def setUp(self):
        self.db = database.load(DATA)
        self.work_types = self.db.work_types
        self.factors = self.db.special_factors

    def test_example_valid(self):
        data = model.load_example(DATA / "example.json")
        self.assertEqual(model.validate(data, self.work_types, self.factors), [])
        self.assertEqual(model.missing(data), [])
        complete, _ = model.completeness(data)
        self.assertEqual(complete, list(range(1, 16)))

    def test_clean_and_normalize(self):
        data = model.InputData()
        data.work_boundaries = "  строка   с пробелами  \n  вторая "
        data.volumes = [{"name": "  ", "unit": "", "quantity": "5"}]
        cleaned = model.normalize(data)
        self.assertEqual(cleaned.work_boundaries, "строка с пробелами\nвторая")
        # строка с заполненным количеством сохраняется, пустые пробелы убираются;
        # недостающее обязательное название поймает validate
        self.assertEqual(cleaned.volumes, [{"name": "", "unit": "", "quantity": "5"}])
        data.volumes = [{"name": " ", "unit": "  ", "quantity": " "}]
        self.assertEqual(model.normalize(data).volumes, [])  # полностью пустая строка удаляется

    def test_empty_required_fields(self):
        issues = model.validate(model.InputData(), self.work_types, self.factors)
        fields = {issue.field for issue in issues}
        for expected in ("customer", "contractor", "ppr_author_org", "object_name", "work_boundaries",
                         "address", "work_start", "work_end", "developed_by_name", "approved_by_name",
                         "object_state", "work_types", "volumes", "design_docs", "sequence",
                         "personnel", "responsible", "machinery", "materials"):
            self.assertIn(expected, fields)

    def test_bad_dates(self):
        data = make_valid_data()
        data.work_start = "1 марта 2027"
        issues = {issue.field: issue.message for issue in model.validate(data, self.work_types, self.factors)}
        self.assertIn("work_start", issues)
        data = make_valid_data()
        data.work_end = "28.02.2027"
        issues = {issue.field: issue.message for issue in model.validate(data, self.work_types, self.factors)}
        self.assertIn("work_end", issues)

    def test_unknown_work_type(self):
        data = make_valid_data()
        data.work_types = ["nuclear"]
        issues = {issue.field: issue.message for issue in model.validate(data, self.work_types, self.factors)}
        self.assertIn("work_types", issues)

    def test_table_row_errors(self):
        data = make_valid_data()
        data.volumes = [{"name": "Грунт", "unit": "м3", "quantity": "минус десять"}]
        issues = {issue.field: issue.message for issue in model.validate(data, self.work_types, self.factors)}
        self.assertIn("volumes", issues)
        data.personnel = [{"profession": "Рабочий", "count": "0", "qualification": ""}]
        issues = {issue.field: issue.message for issue in model.validate(data, self.work_types, self.factors)}
        self.assertIn("personnel", issues)
        data.machinery = [{"name": "Кран", "model": "", "count": "два"}]
        issues = {issue.field: issue.message for issue in model.validate(data, self.work_types, self.factors)}
        self.assertIn("machinery", issues)
        data.sequence = [{"name": "Этап", "work_type": "Кровельные работы"}]  # вид работ не отмечен
        issues = {issue.field: issue.message for issue in model.validate(data, self.work_types, self.factors)}
        self.assertIn("sequence", issues)

    def test_missing_report(self):
        data = make_valid_data()
        missing = model.missing(data)
        titles = {item.title for item in missing}
        self.assertIn("Реквизиты договора и оформление ППР", titles)
        data.simultaneous_works = "нет"
        data.special_factors = ["tower_crane"]
        self.assertNotIn("Одновременные работы…", [i.title for i in model.missing(data)])

    def test_question_status(self):
        data = make_valid_data()
        status = model.question_status(data)
        self.assertTrue(status[1])
        self.assertTrue(status[2])
        self.assertFalse(status[3])
        self.assertFalse(status[4])
        self.assertFalse(status[5])
        data.site_limitations = "ограничений нет"
        data.simultaneous_works = "нет"
        data.complex_operations = "нет"
        status = model.question_status(data)
        self.assertTrue(all(status.values()))

    def test_format_helpers(self):
        self.assertEqual(model.format_date("01.02.2027"), "1 февраля 2027 г.")
        self.assertEqual(model.format_number("1 200,50"), "1200,5")
        self.assertEqual(model.format_number("96"), "96")

    def test_roundtrip_dict(self):
        data = make_valid_data()
        restored = model.InputData.from_dict(json.loads(json.dumps(data.to_dict())))
        self.assertEqual(restored.to_dict(), data.to_dict())


class DatabaseTest(unittest.TestCase):
    def test_load(self):
        db = database.load(DATA)
        self.assertGreaterEqual(len(db.normatives), 40)
        self.assertEqual(len(db.works), 5)
        self.assertGreaterEqual(len(db.factors), 5)
        for doc in db.normatives.values():
            self.assertIn(doc["status"], database.STATUSES)

    def test_broken_base_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "normatives.json").write_text("{битый json", encoding="utf-8")
            (folder / "works.json").write_text("[]", encoding="utf-8")
            (folder / "factors.json").write_text("[]", encoding="utf-8")
            (folder / "structure.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(database.DatabaseError):
                database.load(folder)

    def test_unknown_reference_detected(self):
        base = json.loads((DATA / "works.json").read_text(encoding="utf-8"))
        base["works"][0]["normatives"].append("gost_99999")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "normatives.json").write_bytes((DATA / "normatives.json").read_bytes())
            (folder / "works.json").write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            (folder / "factors.json").write_bytes((DATA / "factors.json").read_bytes())
            (folder / "structure.json").write_bytes((DATA / "structure.json").read_bytes())
            with self.assertRaises(database.DatabaseError):
                database.load(folder)


class ComposeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = database.load(DATA)
        cls.example = model.load_example(DATA / "example.json")
        cls.tmp = tempfile.TemporaryDirectory()

    def test_full_example(self):
        result, path = compose.generate(self.example, self.db, Path(self.tmp.name) / "full.docx")
        text = compose.document_text(result.document)
        for probe in (self.example.object_name, self.example.customer, self.example.ppr_code,
                      "1 февраля 2027 г.", "Земляные работы", "Кровельные работы",
                      "СП 48.13330.2019", "СП 45.13330.2017", "ГОСТ 7473-2010",
                      "Приказ Минтруда России от 16.11.2020 № 782н"):
            self.assertIn(probe, text)
        # каменные работы не отмечены — их документов в документе быть не должно
        for probe in ("ГОСТ 530-2012", "Каменные работы", "СП 15.13330.2020"):
            self.assertNotIn(probe, text)
        self.assertTrue(path.exists())
        with zipfile.ZipFile(path) as archive:
            self.assertIsNone(archive.testzip())
            for name in archive.namelist():
                if name.endswith((".xml", ".rels")):
                    minidom.parseString(archive.read(name))
        numbers = [doc["number"] for doc in result.normatives]
        self.assertEqual(len(numbers), len(set(numbers)))
        self.assertGreater(result.duration_days, 0)
        self.assertEqual(result.total_workers, 16)

    def test_deterministic_output(self):
        first = compose.document_text(compose.build(self.example, self.db).document)
        second = compose.document_text(compose.build(self.example, self.db).document)
        self.assertEqual(first, second)

    def test_missing_information_listed(self):
        data = make_valid_data()
        data.location_details = ""
        data.customer_technology = ""
        data.site_limitations = ""
        data.simultaneous_works = ""
        data.complex_operations = ""
        data.other_organizations = []
        result = compose.build(data, self.db)
        text = compose.document_text(result.document)
        self.assertIn(compose.NOT_PROVIDED, text)
        missing_titles = " ".join(item.title for item in result.missing)
        self.assertIn("Взаимодействие с другими организациями", missing_titles)
        self.assertIn("Какие нестандартные или сложные операции", missing_titles)
        self.assertIn("Одновременные работы", text)
        self.assertIn("Другие организации на площадке", text)

    def test_build_rejects_invalid(self):
        with self.assertRaises(ValueError):
            compose.build(model.InputData(), self.db)

    def test_docx_special_characters(self):
        data = make_valid_data()
        data.object_name = "Объект <символы> & «кавычки» \t — всё экранируется"
        result, path = compose.generate(data, self.db, Path(self.tmp.name) / "esc.docx")
        with zipfile.ZipFile(path) as archive:
            document = archive.read("word/document.xml").decode("utf-8")
        self.assertIn("&lt;символы&gt;", document)
        self.assertIn("&amp; «кавычки»", document)


if __name__ == "__main__":
    unittest.main()
