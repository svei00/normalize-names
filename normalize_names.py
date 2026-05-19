#!/usr/bin/env python3
"""
Normalizador de Nombres de Archivos y Carpetas
- Quita acentos (á→a, é→e, ñ→n, etc.)
- Convierte a minúsculas
- Reemplaza espacios con guión o guión bajo
- Elimina palabras de enlace configurables
- Preserva patrones de fecha (04-2026, 2026-04-30)
- Preserva palabras compuestas ya hifenadas (contable-fiscal)
- Renombra archivos y carpetas con vista previa antes de aplicar
"""

import sys
import os
import re
import unicodedata
import json
from pathlib import Path

try:
    from PySide6.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
        QGroupBox, QCheckBox, QRadioButton, QButtonGroup, QLabel,
        QLineEdit, QPushButton, QTableView, QHeaderView, QFileDialog,
        QMessageBox, QFrame, QComboBox, QSplitter, QTextEdit,
        QDialog, QDialogButtonBox, QListWidget, QListWidgetItem,
        QAbstractItemView, QTabWidget, QScrollArea
    )
    from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex
    from PySide6.QtGui import QColor, QFont
except ImportError:
    print("=" * 60)
    print("PySide6 no encontrado. Instálalo con:")
    print("  pip install PySide6")
    print("=" * 60)
    sys.exit(1)

# ---------------------------------------------------------------------------
# Stopwords por defecto
# ---------------------------------------------------------------------------

DEFAULT_STOPWORDS_ES = sorted([
    "a", "al", "con", "de", "del", "e", "el", "en", "es",
    "la", "las", "le", "les", "lo", "los", "o", "para",
    "por", "que", "se", "su", "sus", "un", "una", "y",
])

DEFAULT_STOPWORDS_EN = sorted([
    "a", "an", "and", "as", "at", "by", "for", "from",
    "in", "is", "of", "on", "or", "the", "to", "with",
])

# Archivo de configuración persistente
CONFIG_PATH = Path(__file__).parent / "config.json"


def load_config() -> dict:
    defaults = {
        "separator": "-",
        "lowercase": True,
        "remove_accents": True,
        "remove_stopwords": False,
        "stopword_lang": "es",
        "rename_files": True,
        "rename_folders": True,
        "recursive": True,
        "custom_stopwords_es": DEFAULT_STOPWORDS_ES[:],
        "custom_stopwords_en": DEFAULT_STOPWORDS_EN[:],
    }
    if CONFIG_PATH.exists():
        try:
            saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            defaults.update(saved)
        except Exception:
            pass
    return defaults


def save_config(cfg: dict):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Lógica de normalización
# ---------------------------------------------------------------------------

# Patrón para fechas y números estructurados: 04-2026, 2026-04-30, etc.
_DATE_RE = re.compile(r'\b\d{1,4}(?:[-/]\d{1,4}){1,2}\b')


def remove_accents(text: str) -> str:
    """Quita diacríticos: á→a, é→e, ñ→n, ü→u, etc."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


def normalize_name(name: str, is_file: bool, options: dict) -> str:
    """
    Normaliza un nombre de archivo o carpeta según las opciones dadas.

    Lógica de tokenización:
      1. Protege patrones de fecha (04-2026) para que no se toquen.
      2. Divide por espacios y guiones bajos → tokens.
      3. Los guiones DENTRO de un token (contable-fiscal) se preservan
         como palabras compuestas.
      4. Aplica transformaciones (acentos, minúsculas, stopwords).
      5. Une tokens con el separador elegido.
      6. Restaura los patrones de fecha protegidos.
    """
    if is_file:
        p = Path(name)
        stem = p.stem
        ext = p.suffix
    else:
        stem = name
        ext = ""

    working = stem

    # — Paso 1: proteger fechas ————————————————————————————
    # Claves completamente en minúsculas para sobrevivir el paso de lowercase.
    protected: dict[str, str] = {}
    counter = [0]

    def _protect(m: re.Match) -> str:
        key = f"xprotx{counter[0]}xprotx"
        protected[key] = m.group()
        counter[0] += 1
        return key

    working = _DATE_RE.sub(_protect, working)

    # — Paso 2: quitar acentos ————————————————————————————
    if options.get("remove_accents", True):
        working = remove_accents(working)

    # — Paso 3: minúsculas ————————————————————————————————
    if options.get("lowercase", True):
        working = working.lower()

    # — Paso 4: dividir en tokens (espacios y guiones bajos) —
    tokens = re.split(r'[\s_]+', working)
    tokens = [t for t in tokens if t]  # quitar vacíos

    # — Paso 5: quitar stopwords ——————————————————————————
    if options.get("remove_stopwords", False):
        stopwords: set[str] = set()
        lang = options.get("stopword_lang", "es")
        if lang in ("es", "both"):
            stopwords |= set(options.get("custom_stopwords_es", DEFAULT_STOPWORDS_ES))
        if lang in ("en", "both"):
            stopwords |= set(options.get("custom_stopwords_en", DEFAULT_STOPWORDS_EN))

        # No eliminar si es el único token, si contiene guión compuesto,
        # o si es un marcador de fecha protegido
        def _keep(token: str) -> bool:
            if "\x00" in token:          # marcador de fecha
                return True
            if "-" in token:             # compuesto: contable-fiscal
                return True
            return token.lower() not in stopwords

        filtered = [t for t in tokens if _keep(t)]
        # Nunca dejar el resultado vacío
        tokens = filtered if filtered else tokens

    # — Paso 6: unir con separador ————————————————————————
    sep = options.get("separator", "-")
    result = sep.join(tokens)

    # — Paso 7: restaurar fechas ——————————————————————————
    for key, val in protected.items():
        result = result.replace(key, val)

    # Limpiar separadores duplicados que pudieran quedar
    result = re.sub(r'[-_]{2,}', sep, result)
    result = result.strip("-_")

    return result + ext


# ---------------------------------------------------------------------------
# Diálogo de edición de stopwords
# ---------------------------------------------------------------------------

class StopwordsDialog(QDialog):
    def __init__(self, es_words: list[str], en_words: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar palabras de enlace")
        self.setMinimumSize(480, 420)
        self._es = sorted(set(es_words))
        self._en = sorted(set(en_words))
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        tabs = QTabWidget()

        tabs.addTab(self._word_tab("es"), "Español")
        tabs.addTab(self._word_tab("en"), "Inglés")
        layout.addWidget(tabs)
        self._tabs = tabs

        note = QLabel(
            "Las palabras marcadas (✓) se eliminarán del nombre.\n"
            "Desmarca las que quieras conservar, o agrega nuevas."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color: #555; font-size: 11px;")
        layout.addWidget(note)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _word_tab(self, lang: str) -> QWidget:
        words = self._es if lang == "es" else self._en
        tab = QWidget()
        vlay = QVBoxLayout(tab)

        # Lista con checkboxes
        lst = QListWidget()
        lst.setSelectionMode(QAbstractItemView.SingleSelection)
        for w in sorted(words):
            item = QListWidgetItem(w)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            lst.addItem(item)
        vlay.addWidget(lst)

        # Fila de agregar
        add_row = QHBoxLayout()
        new_word = QLineEdit()
        new_word.setPlaceholderText("Nueva palabra...")
        add_btn = QPushButton("Agregar")

        def _add():
            w = new_word.text().strip().lower()
            if not w:
                return
            # Revisar duplicado
            for i in range(lst.count()):
                if lst.item(i).text() == w:
                    return
            item = QListWidgetItem(w)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            lst.addItem(item)
            new_word.clear()

        add_btn.clicked.connect(_add)
        new_word.returnPressed.connect(_add)
        add_row.addWidget(new_word)
        add_row.addWidget(add_btn)
        vlay.addLayout(add_row)

        # Botón eliminar seleccionado
        del_btn = QPushButton("Eliminar palabra seleccionada")
        del_btn.clicked.connect(lambda: lst.takeItem(lst.currentRow()) if lst.currentRow() >= 0 else None)
        vlay.addWidget(del_btn)

        setattr(self, f"_list_{lang}", lst)
        return tab

    def get_words(self) -> tuple[list[str], list[str]]:
        def _collect(lang: str) -> list[str]:
            lst = getattr(self, f"_list_{lang}")
            result = []
            for i in range(lst.count()):
                item = lst.item(i)
                if item.checkState() == Qt.Checked:
                    result.append(item.text())
            return sorted(result)
        return _collect("es"), _collect("en")


# ---------------------------------------------------------------------------
# Modelo de tabla para la vista previa
# ---------------------------------------------------------------------------

class PreviewModel(QAbstractTableModel):
    HEADERS = ["Original", "Normalizado", "Tipo", "Aplicar"]

    def __init__(self):
        super().__init__()
        self._rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()):
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.HEADERS)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row, col = self._rows[index.row()], index.column()

        if role == Qt.DisplayRole:
            if col == 0: return row["original"]
            if col == 1: return row["normalized"]
            if col == 2: return "📁" if row["type"] == "carpeta" else "📄"
            return None

        if role == Qt.CheckStateRole and col == 3:
            return Qt.Checked if row.get("apply", True) else Qt.Unchecked

        if role == Qt.ForegroundRole and col == 1:
            if row["original"] == row["normalized"]:
                return QColor("#aaaaaa")
            return QColor("#1a8c3e")

        if role == Qt.ToolTipRole:
            return str(row["path"])

        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role == Qt.CheckStateRole and index.column() == 3:
            self._rows[index.row()]["apply"] = (value == Qt.Checked)
            self.dataChanged.emit(index, index, [role])
            return True
        return False

    def flags(self, index):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() == 3:
            base |= Qt.ItemIsUserCheckable
        return base

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None

    def load(self, rows: list[dict]):
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def get_rows(self):
        return self._rows


# ---------------------------------------------------------------------------
# Ventana principal
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Normalizador de Nombres  v1.0")
        self.setMinimumSize(980, 640)
        self._cfg = load_config()
        self._items: list[dict] = []
        self._base_path: Path | None = None
        self._build_ui()
        self._apply_config_to_ui()

    # ------------------------------------------------------------------ UI --

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)

        # —— Panel izquierdo: opciones ————————————————————————————
        options_panel = self._build_options()
        root.addWidget(options_panel)

        # —— Panel derecho: explorador + tabla ————————————————————
        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)

        # Selector de carpeta
        folder_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Selecciona la carpeta a normalizar...")
        self.path_edit.setReadOnly(True)
        browse_btn = QPushButton("Explorar carpeta…")
        browse_btn.clicked.connect(self._browse)
        preview_btn = QPushButton("Vista Previa")
        preview_btn.clicked.connect(self._preview)
        folder_row.addWidget(self.path_edit, 1)
        folder_row.addWidget(browse_btn)
        folder_row.addWidget(preview_btn)
        rlay.addLayout(folder_row)

        # Tabla de vista previa
        self.model = PreviewModel()
        self.table = QTableView()
        self.table.setModel(self.model)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        rlay.addWidget(self.table)

        # Barra de estado + botón aplicar
        bottom_row = QHBoxLayout()
        self.status_lbl = QLabel("Sin archivos cargados.")
        self.status_lbl.setStyleSheet("color: #555;")
        self.apply_btn = QPushButton("✔  Aplicar cambios")
        self.apply_btn.setEnabled(False)
        self.apply_btn.setMinimumHeight(36)
        self.apply_btn.setStyleSheet(
            "QPushButton { background:#2ecc71; color:white; font-weight:bold; border-radius:4px; padding:0 16px; }"
            "QPushButton:disabled { background:#cccccc; color:#888; }"
        )
        self.apply_btn.clicked.connect(self._apply)
        bottom_row.addWidget(self.status_lbl, 1)
        bottom_row.addWidget(self.apply_btn)
        rlay.addLayout(bottom_row)

        root.addWidget(right, 1)

    def _build_options(self) -> QWidget:
        panel = QGroupBox("Opciones")
        panel.setFixedWidth(270)
        lay = QVBoxLayout(panel)
        lay.setSpacing(6)

        # — Qué renombrar ——————————————————————————————————
        lay.addWidget(self._section("Renombrar"))
        self.chk_files   = QCheckBox("Archivos")
        self.chk_folders = QCheckBox("Carpetas")
        self.chk_recurse = QCheckBox("Subcarpetas (recursivo)")
        for c in (self.chk_files, self.chk_folders, self.chk_recurse):
            lay.addWidget(c)

        lay.addWidget(self._hr())

        # — Separador ————————————————————————————————————
        lay.addWidget(self._section("Separador de palabras"))
        self.sep_grp   = QButtonGroup(self)
        self.rad_hyph  = QRadioButton("Guión  —  papel-de-trabajo")
        self.rad_under = QRadioButton("Guión bajo  —  papel_de_trabajo")
        self.sep_grp.addButton(self.rad_hyph,  0)
        self.sep_grp.addButton(self.rad_under, 1)
        lay.addWidget(self.rad_hyph)
        lay.addWidget(self.rad_under)

        lay.addWidget(self._hr())

        # — Transformaciones ————————————————————————————
        lay.addWidget(self._section("Transformaciones"))
        self.chk_lower   = QCheckBox("Convertir a minúsculas  (A→a)")
        self.chk_accents = QCheckBox("Quitar acentos  (á→a, ñ→n)")
        lay.addWidget(self.chk_lower)
        lay.addWidget(self.chk_accents)

        lay.addWidget(self._hr())

        # — Stopwords ————————————————————————————————————
        lay.addWidget(self._section("Palabras de enlace"))

        self.chk_sw = QCheckBox("Eliminar palabras de enlace")
        lay.addWidget(self.chk_sw)

        self.lbl_lang = QLabel("  Idioma:")
        self.cmb_lang = QComboBox()
        self.cmb_lang.addItems(["Español", "Inglés", "Ambos"])
        lang_row = QHBoxLayout()
        lang_row.addWidget(self.lbl_lang)
        lang_row.addWidget(self.cmb_lang)
        lay.addLayout(lang_row)

        self.btn_sw_edit = QPushButton("Editar lista de palabras…")
        self.btn_sw_edit.setFlat(True)
        self.btn_sw_edit.clicked.connect(self._edit_stopwords)
        lay.addWidget(self.btn_sw_edit)

        # Habilitar/deshabilitar controles de stopwords según checkbox
        def _sw_toggle(checked: bool):
            self.cmb_lang.setEnabled(checked)
            self.btn_sw_edit.setEnabled(checked)

        self.chk_sw.toggled.connect(_sw_toggle)
        _sw_toggle(False)

        lay.addStretch()

        # — Info ——————————————————————————————————————————
        info = QLabel(
            "<small><b>Patrones preservados automáticamente:</b><br>"
            "• Fechas: 04-2026, 2026-04-30<br>"
            "• Compuestos: contable-fiscal</small>"
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#666; padding:4px;")
        lay.addWidget(info)

        return panel

    @staticmethod
    def _section(text: str) -> QLabel:
        lbl = QLabel(f"<b>{text}</b>")
        return lbl

    @staticmethod
    def _hr() -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        return line

    # ---------------------------------------------------------------- Config --

    def _apply_config_to_ui(self):
        c = self._cfg
        self.chk_files.setChecked(c.get("rename_files", True))
        self.chk_folders.setChecked(c.get("rename_folders", True))
        self.chk_recurse.setChecked(c.get("recursive", True))
        self.rad_hyph.setChecked(c.get("separator", "-") == "-")
        self.rad_under.setChecked(c.get("separator", "-") == "_")
        self.chk_lower.setChecked(c.get("lowercase", True))
        self.chk_accents.setChecked(c.get("remove_accents", True))
        self.chk_sw.setChecked(c.get("remove_stopwords", False))
        lang_map = {"es": "Español", "en": "Inglés", "both": "Ambos"}
        idx = self.cmb_lang.findText(lang_map.get(c.get("stopword_lang", "es"), "Español"))
        if idx >= 0:
            self.cmb_lang.setCurrentIndex(idx)

    def _read_options(self) -> dict:
        lang_map = {"Español": "es", "Inglés": "en", "Ambos": "both"}
        opts = {
            "separator": "-" if self.rad_hyph.isChecked() else "_",
            "lowercase": self.chk_lower.isChecked(),
            "remove_accents": self.chk_accents.isChecked(),
            "remove_stopwords": self.chk_sw.isChecked(),
            "stopword_lang": lang_map.get(self.cmb_lang.currentText(), "es"),
            "rename_files": self.chk_files.isChecked(),
            "rename_folders": self.chk_folders.isChecked(),
            "recursive": self.chk_recurse.isChecked(),
            "custom_stopwords_es": self._cfg.get("custom_stopwords_es", DEFAULT_STOPWORDS_ES),
            "custom_stopwords_en": self._cfg.get("custom_stopwords_en", DEFAULT_STOPWORDS_EN),
        }
        self._cfg.update(opts)
        save_config(self._cfg)
        return opts

    # ---------------------------------------------------------------- Acciones --

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Seleccionar carpeta")
        if path:
            self.path_edit.setText(path)
            self._base_path = Path(path)
            self._preview()

    def _edit_stopwords(self):
        dlg = StopwordsDialog(
            self._cfg.get("custom_stopwords_es", DEFAULT_STOPWORDS_ES),
            self._cfg.get("custom_stopwords_en", DEFAULT_STOPWORDS_EN),
            self,
        )
        if dlg.exec() == QDialog.Accepted:
            es_words, en_words = dlg.get_words()
            self._cfg["custom_stopwords_es"] = es_words
            self._cfg["custom_stopwords_en"] = en_words
            save_config(self._cfg)

    def _collect_paths(self, base: Path, opts: dict) -> list[tuple[Path, str]]:
        """Recopila archivos y carpetas a procesar."""
        results: list[tuple[Path, str]] = []
        want_files   = opts["rename_files"]
        want_folders = opts["rename_folders"]
        recursive    = opts["recursive"]

        def _walk(directory: Path):
            try:
                entries = sorted(directory.iterdir(), key=lambda e: (e.is_file(), e.name.lower()))
            except PermissionError:
                return
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    if recursive:
                        _walk(entry)
                    if want_folders and entry != base:
                        results.append((entry, "carpeta"))
                elif entry.is_file() and want_files:
                    results.append((entry, "archivo"))

        _walk(base)
        return results

    def _preview(self):
        if not self._base_path or not self._base_path.exists():
            QMessageBox.warning(self, "Error", "Selecciona una carpeta válida.")
            return

        opts = self._read_options()
        raw = self._collect_paths(self._base_path, opts)

        self._items = []
        for path, kind in raw:
            original   = path.name
            normalized = normalize_name(original, kind == "archivo", opts)
            self._items.append({
                "path":       path,
                "original":   original,
                "normalized": normalized,
                "type":       kind,
                "apply":      True,
            })

        self.model.load(self._items)
        changed = sum(1 for i in self._items if i["original"] != i["normalized"])
        total   = len(self._items)
        self.status_lbl.setText(
            f"{total} elemento(s) encontrado(s)  —  {changed} cambiarán de nombre."
        )
        self.apply_btn.setEnabled(bool(self._items))

    def _apply(self):
        to_rename = [
            i for i in self.model.get_rows()
            if i.get("apply", True) and i["original"] != i["normalized"]
        ]
        if not to_rename:
            QMessageBox.information(self, "Sin cambios", "No hay elementos para renombrar.")
            return

        answer = QMessageBox.question(
            self, "Confirmar renombrado",
            f"Se renombrarán {len(to_rename)} elemento(s).\n\n"
            "Esta acción no tiene deshacer automático.\n¿Continuar?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        # Archivos primero; carpetas de más profunda a menos (por longitud de ruta)
        files   = [i for i in to_rename if i["type"] == "archivo"]
        folders = sorted(
            [i for i in to_rename if i["type"] == "carpeta"],
            key=lambda i: len(str(i["path"])),
            reverse=True,
        )

        errors  = []
        renamed = 0

        for item in files + folders:
            src: Path = item["path"]
            dst: Path = src.parent / item["normalized"]
            try:
                if dst.exists() and dst.resolve() != src.resolve():
                    errors.append(f"Ya existe: {dst.name}")
                    continue
                src.rename(dst)
                # Actualizar rutas hijas que puedan haber quedado obsoletas
                old_str = str(src)
                new_str = str(dst)
                for other in self._items:
                    other_str = str(other["path"])
                    if other_str.startswith(old_str + os.sep):
                        other["path"] = Path(new_str + other_str[len(old_str):])
                item["path"]     = dst
                item["original"] = item["normalized"]
                renamed += 1
            except Exception as exc:
                errors.append(f"{src.name}: {exc}")

        self.model.load(self._items)

        summary = f"Renombrados correctamente: {renamed}"
        if errors:
            summary += f"\n\nErrores ({len(errors)}):\n" + "\n".join(errors[:15])
        QMessageBox.information(self, "Completado", summary)
        self.status_lbl.setText(f"Listo. {renamed} elemento(s) renombrado(s).")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Fuente ligeramente más legible en Windows
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
