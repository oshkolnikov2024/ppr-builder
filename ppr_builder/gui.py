"""Окно программы: опросный лист на четырёх вкладках и формирование ППР.

Слева направо ничего «умного» нет: поля заполняет человек, программа
проверяет обязательные сведения и собирает черновик документа.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import BooleanVar, StringVar, Tk, Toplevel, filedialog, messagebox, ttk

from . import model
from .compose import generate
from .database import DatabaseError, load as load_database

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FONT = ("Segoe UI", 10)
FONT_SMALL = ("Segoe UI", 9)


class FieldRow:
    """Одно поле опросного листа на вкладке."""

    def __init__(self, parent, spec: model.FieldSpec, variable: StringVar):
        self.spec = spec
        self.variable = variable
        frame = ttk.Frame(parent)
        frame.pack(fill="x", pady=(6, 0))
        header = ttk.Frame(frame)
        header.pack(fill="x")
        ttk.Label(header, text=spec.label, font=FONT).pack(side="left")
        if spec.required:
            ttk.Label(header, text=" *", font=FONT, foreground="#b00").pack(side="left")
        if spec.kind == "memo":
            self.widget = ttk.Frame(frame)
            text = tk.Text(self.widget, height=3, wrap="word", font=FONT, undo=True)
            text.pack(fill="x")
            text.bind("<<Modified>>", self._text_changed)
            self.text = text
            self.widget.pack(fill="x")
        elif spec.kind == "choice":
            self.widget = ttk.Combobox(frame, textvariable=variable, values=list(spec.choices), font=FONT, state="readonly")
            self.widget.pack(fill="x")
        else:
            self.widget = ttk.Entry(frame, textvariable=variable, font=FONT)
            self.widget.pack(fill="x")
        if spec.hint:
            ttk.Label(frame, text=spec.hint, font=FONT_SMALL, foreground="#666").pack(anchor="w")

    def _text_changed(self, event) -> None:
        self.text.edit_modified(False)
        self.variable.set(self.text.get("1.0", "end"))

    def get(self) -> str:
        return self.variable.get()

    def set(self, value: str) -> None:
        self.variable.set(value)
        if hasattr(self, "text"):
            self.text.delete("1.0", "end")
            self.text.insert("1.0", value)

    def mark(self, bad: bool) -> None:
        color = "#ffd7d7" if bad else "white"
        if hasattr(self, "text"):
            self.text.configure(background=color)
            return
        style = ttk.Style(self.widget)
        name = f"Field{self.spec.name}.T{type(self.widget).__name__}"
        style.configure(name, fieldbackground=color)
        self.widget.configure(style=name)


class TableEditor(ttk.Frame):
    """Ведомость опросного листа: список строк с диалогом редактирования."""

    def __init__(self, parent, spec: model.TableSpec, work_names: list[str], app: "App"):
        super().__init__(parent)
        self.spec = spec
        self.work_names = work_names
        self.app = app
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(10, 2))
        label = spec.label + (" *" if spec.required else "")
        ttk.Label(header, text=label, font=FONT).pack(side="left")
        ttk.Button(header, text="Добавить…", command=self.add_row).pack(side="right")
        ttk.Button(header, text="Удалить", command=self.remove_row).pack(side="right", padx=4)
        columns = [col.name for col in spec.columns]
        self.tree = ttk.Treeview(self, columns=columns, show="headings", height=5)
        for col in spec.columns:
            self.tree.heading(col.name, text=col.label)
            stretch = "w" if col.kind == "text" else "center"
            self.tree.column(col.name, width=120, anchor="w" if stretch == "w" else "center", stretch=True)
        self.tree.column(spec.columns[0].name, width=220)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda event: self.edit_row())
        if spec.hint:
            ttk.Label(self, text=spec.hint, font=FONT_SMALL, foreground="#666").pack(anchor="w")

    def rows(self) -> list[dict[str, str]]:
        result = []
        for item in self.tree.get_children():
            values = self.tree.item(item, "values")
            result.append({col.name: str(values[index]) for index, col in enumerate(self.spec.columns)})
        return result

    def set_rows(self, rows: list[dict[str, str]]) -> None:
        self.tree.delete(*self.tree.get_children())
        for row in rows:
            self.tree.insert("", "end", values=[row.get(col.name, "") for col in self.spec.columns])

    def _current_row(self):
        selection = self.tree.selection()
        return selection[0] if selection else None

    def add_row(self) -> None:
        self._dialog({}, None)

    def edit_row(self) -> None:
        item = self._current_row()
        if item is None:
            messagebox.showinfo("Строка не выбрана", "Выберите строку двойным щелчком.", parent=self)
            return
        values = {col.name: str(value) for col, value in zip(self.spec.columns, self.tree.item(item, "values"))}
        self._dialog(values, item)

    def remove_row(self) -> None:
        item = self._current_row()
        if item is not None:
            self.tree.delete(item)

    def _dialog(self, values: dict[str, str], item) -> None:
        window = Toplevel(self)
        window.title(self.spec.label)
        window.transient(self.winfo_toplevel())
        window.resizable(False, False)
        entries = []
        for col in self.spec.columns:
            ttk.Label(window, text=col.label, font=FONT_SMALL).pack(fill="x", padx=12, pady=(8, 0))
            if col.kind == "work_type":
                widget = ttk.Combobox(window, values=self.work_names, state="readonly", font=FONT, width=42)
                widget.set(values.get(col.name, ""))
            else:
                widget = ttk.Entry(window, font=FONT, width=45)
                widget.insert(0, values.get(col.name, ""))
            widget.pack(fill="x", padx=12)
            entries.append((col, widget))

        def save() -> None:
            row = {col.name: widget.get().strip() for col, widget in entries}
            names = self.app.selected_work_names()
            if message := model.row_error(self.spec, row, 1, names):
                messagebox.showwarning("Проверка строки", message, parent=window)
                return
            new_values = [row[col.name] for col in self.spec.columns]
            if item is None:
                self.tree.insert("", "end", values=new_values)
            else:
                self.tree.item(item, values=new_values)
            window.destroy()

        buttons = ttk.Frame(window)
        buttons.pack(fill="x", padx=12, pady=12)
        ttk.Button(buttons, text="Сохранить", command=save).pack(side="right")
        ttk.Button(buttons, text="Отмена", command=window.destroy).pack(side="right", padx=6)
        window.grab_set()
        window.wait_window()


class App:
    """Главное окно программы."""

    def __init__(self, root: Tk):
        self.root = root
        self.db = load_database(DATA_DIR)
        self.work_names = list(self.db.work_types.values())
        root.title("ППР-Конструктор — черновик проекта производства работ")
        root.geometry("860x780")
        try:
            root.option_add("*Font", FONT)
        except Exception:
            pass

        toolbar = ttk.Frame(root, padding=8)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="Заполнить примером", command=self.load_example).pack(side="left")
        ttk.Button(toolbar, text="Очистить", command=self.clear).pack(side="left", padx=6)
        self.status = ttk.Label(toolbar, text="", font=FONT_SMALL, foreground="#333")
        self.status.pack(side="right")

        self.fields: dict[str, FieldRow] = {}
        self.tables: dict[str, TableEditor] = {}
        self.work_type_vars: dict[str, BooleanVar] = {}
        self.factor_vars: dict[str, BooleanVar] = {}

        notebook = ttk.Notebook(root)
        self.notebook = notebook
        notebook.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tabs = {}
        for tab, title in (
            ("common", "Стороны и договор"),
            ("A", "А. Документальные"),
            ("B", "Б. Организационные"),
            ("C", "В. Фактические условия"),
        ):
            frame = ttk.Frame(notebook, padding=10)
            notebook.add(frame, text=title)
            canvas = self._scrollable(frame)
            self.tabs[tab] = canvas

        self._build_common()
        self._build_tab_a()
        self._build_tab_b()
        self._build_tab_c()

        footer = ttk.Frame(root, padding=(8, 0, 8, 10))
        footer.pack(fill="x")
        ttk.Button(footer, text="Сформировать ППР…", command=self.build_document).pack(side="right")
        self.footer_info = ttk.Label(footer, text="", font=FONT_SMALL)
        self.footer_info.pack(side="left")
        self.refresh_status()

    def _scrollable(self, frame):
        canvas = tk.Canvas(frame, highlightthickness=0)
        scrollbar = ttk.Scrollbar(frame, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        item = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(item, width=event.width))
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        def on_wheel(event) -> None:
            canvas.yview_scroll(-1 * (event.delta // 120), "units")

        canvas.bind("<Enter>", lambda event: canvas.bind_all("<MouseWheel>", on_wheel))
        canvas.bind("<Leave>", lambda event: canvas.unbind_all("<MouseWheel>"))
        return inner

    # --- построение вкладок ---

    def _build_common(self):
        parent = self.tabs[model.TAB_COMMON]
        for spec in model.FIELDS:
            if spec.tab == model.TAB_COMMON:
                self.fields[spec.name] = FieldRow(parent, spec, StringVar(value=""))

    def _build_tab_a(self):
        parent = self.tabs[model.TAB_A]
        box = ttk.LabelFrame(parent, text="Виды работ, на которые разрабатывается ППР (отметьте)", padding=8)
        box.pack(fill="x")
        grid = ttk.Frame(box)
        grid.pack(fill="x")
        for index, (key, name) in enumerate(self.db.work_types.items()):
            var = BooleanVar(value=False)
            self.work_type_vars[key] = var
            ttk.Checkbutton(grid, text=name, variable=var, command=self.refresh_status).grid(
                row=index // 2, column=index % 2, sticky="w", padx=(0, 16), pady=2
            )
        for spec in model.FIELDS:
            if spec.tab == model.TAB_A:
                self.fields[spec.name] = FieldRow(parent, spec, StringVar(value=""))
        for spec in model.TABLES:
            if spec.tab == model.TAB_A:
                editor = TableEditor(parent, spec, self.work_names, self)
                editor.pack(fill="x")
                self.tables[spec.name] = editor

    def _build_tab_b(self):
        parent = self.tabs[model.TAB_B]
        for spec in model.FIELDS:
            if spec.tab == model.TAB_B:
                self.fields[spec.name] = FieldRow(parent, spec, StringVar(value=""))
        for spec in model.TABLES:
            if spec.tab == model.TAB_B:
                editor = TableEditor(parent, spec, self.work_names, self)
                editor.pack(fill="x")
                self.tables[spec.name] = editor

    def _build_tab_c(self):
        parent = self.tabs[model.TAB_C]
        for spec in model.FIELDS:
            if spec.tab == model.TAB_C:
                self.fields[spec.name] = FieldRow(parent, spec, StringVar(value=""))
        box = ttk.LabelFrame(parent, text="Особые условия производства работ (отметьте при необходимости)", padding=8)
        box.pack(fill="x", pady=(12, 0))
        grid = ttk.Frame(box)
        grid.pack(fill="x")
        for index, (key, name) in enumerate(self.db.factors.items()):
            var = BooleanVar(value=False)
            self.factor_vars[key] = var
            ttk.Checkbutton(grid, text=name, variable=var, command=self.refresh_status).grid(
                row=index // 2, column=index % 2, sticky="w", padx=(0, 16), pady=2
            )
        for spec in model.TABLES:
            if spec.tab == model.TAB_C:
                editor = TableEditor(parent, spec, self.work_names, self)
                editor.pack(fill="x")
                self.tables[spec.name] = editor

    # --- данные ---

    def collect(self) -> model.InputData:
        data = model.InputData()
        for name, row in self.fields.items():
            setattr(data, name, row.get())
        data.work_types = [key for key, var in self.work_type_vars.items() if var.get()]
        data.special_factors = [key for key, var in self.factor_vars.items() if var.get()]
        for name, editor in self.tables.items():
            setattr(data, name, editor.rows())
        return data

    def apply(self, data: model.InputData) -> None:
        for name, row in self.fields.items():
            row.set(getattr(data, name))
        for key, var in self.work_type_vars.items():
            var.set(key in data.work_types)
        for key, var in self.factor_vars.items():
            var.set(key in data.special_factors)
        for name, editor in self.tables.items():
            editor.set_rows(getattr(data, name))
        self.refresh_status()

    def selected_work_names(self) -> set[str]:
        return {self.db.works[key]["name"] for key, var in self.work_type_vars.items() if var.get()}

    # --- кнопки ---

    def load_example(self) -> None:
        self.apply(model.load_example(DATA_DIR / "example.json"))
        self.status.configure(text="Заполнено вымышленными данными из примера", foreground="#333")

    def clear(self) -> None:
        self.apply(model.InputData())
        self.status.configure(text="Опросный лист очищен", foreground="#333")

    def refresh_status(self) -> None:
        data = self.collect()
        complete, partial = model.completeness(data)
        questions = model.question_status(data)
        self.footer_info.configure(
            text=f"Опросный лист: {len(complete)} из 15 пунктов заполнен полностью"
            + (f", частично — {len(partial)}" if partial else "")
            + f"; дополнительных вопросов: {sum(questions.values())} из 5"
        )

    def build_document(self) -> None:
        data = self.collect()
        issues = model.validate(data, self.db.work_types, self.db.special_factors)
        for row in self.fields.values():
            row.mark(False)
        if issues:
            for issue in issues:
                if issue.field in self.fields:
                    self.fields[issue.field].mark(True)
            first = issues[0]
            detail = "\n".join(f"• {message}" for message in issues[:8])
            if len(issues) > 8:
                detail += f"\n• и ещё {len(issues) - 8} замечаний"
            messagebox.showwarning("Опросный лист заполнен не полностью", detail, parent=self.root)
            if first.field in self.fields:
                self.fields[first.field].widget.focus_set()
            return
        default_name = data.ppr_code or "ППР"
        filename = f"{default_name}.docx" if "." not in default_name else default_name
        path = filedialog.asksaveasfilename(
            title="Куда сохранить черновик ППР",
            defaultextension=".docx",
            initialfile=filename,
            filetypes=[("Документ Word (.docx)", "*.docx")],
            parent=self.root,
        )
        if not path:
            return
        try:
            result, saved = generate(data, self.db, path)
        except DatabaseError as error:
            messagebox.showerror("База повреждена", str(error), parent=self.root)
            return
        appendix = "\n".join(doc["number"] for doc in result.normatives[:5])
        more = f"\nи ещё {len(result.normatives) - 5} документов" if len(result.normatives) > 5 else ""
        messagebox.showinfo(
            "ППР сформирован",
            f"Черновик ППР сохранён:\n{saved}\n\n"
            f"Объём: {result.duration_days} календарных дней, {result.total_workers} чел.\n"
            f"Нормативных документов в приложении А: {len(result.normatives)}\n{appendix}{more}\n\n"
            "Файл можно открыть в Word и доработать.",
            parent=self.root,
        )
        try:
            import os

            os.startfile(str(Path(saved).parent))
        except OSError:
            pass


def run() -> None:
    root = Tk()
    try:
        App(root)
    except DatabaseError as error:
        root.withdraw()
        messagebox.showerror("База повреждена", f"{error}\nПереустановите программу вместе с папкой data.")
        raise SystemExit(1)
    root.mainloop()


if __name__ == "__main__":
    run()
