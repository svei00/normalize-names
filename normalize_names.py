#!/usr/bin/env python3
"""
Normalizador de Nombres de Archivos y Carpetas  v1.1
- Quita acentos (á→a, é→e, ñ→n, etc.)
- Convierte a minúsculas
- Reemplaza espacios con guión o guión bajo
- Elimina palabras de enlace configurables (con editor en GUI)
- Preserva patrones de fecha (04-2026, 2026-04-30) automáticamente
- Preserva palabras compuestas hifenadas (contable-fiscal) por defecto
- Modo re-separador: convierte guión↔guión_bajo en archivos ya normalizados
- Filtro "mostrar solo cambios" en la tabla de vista previa
- Recursivo: procesa subcarpetas completas desde una raíz
- La configuración persiste en config.json junto al script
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
        QMessageBox, QFrame, QComboBox, QDialog, QDialogButtonBox,
        QListWidget, QListWidgetItem, QAbstractItemView, QTabWidget,
    )
    from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel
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
        "reseparate": False,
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

# Fechas y códigos numéricos estructurados: 04-2026, 2026-04-30, 1/12/2025, etc.
_DATE_RE = re.compile(r'\b\d{1,4}(?:[-/]\d{1,4}){1,2}\b')

# Clave de protección: solo letras/números minúsculos → sobrevive lowercase y remove_accents
_PROT_KEY = "xprotx{}xprotx"


def remove_accents(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text)
        if unicodedata.category(c) != "Mn"
    )


def normalize_name(name: str, is_file: bool, options: dict) -> str:
    """
    Pipeline de normalización:
      1. Separar extensión (si es archivo).
      2. Proteger patrones de fecha con marcadores que sobreviven lowercase.
      3. Quitar acentos.
      4. Convertir a minúsculas.
      5. Tokenizar:
           - Modo normal:    divide por espacios y guiones bajos;
                             los guiones dentro de un token (contable-fiscal) se conservan.
           - Modo reseparar: divide también por guiones → permite convertir separador.
             Fechas ya están protegidas, así que no se tocan.
      6. Quitar stopwords (tokens que son palabras de enlace puras).
      7. Unir con el separador elegido.
      8. Restaurar fechas.
      9. Limpiar separadores dobles.
    """
    if is_file:
        p = Path(name)
        stem, ext = p.stem, p.suffix
    else:
        stem, ext = name, ""

    working = stem

    # 1 — Proteger fechas/códigos numéricos ——————————————————————
    protected: dict[str, str] = {}
    counter = [0]

    def _protect(m: re.Match) -> str:
        key = _PROT_KEY.format(counter[0])
        protected[key] = m.group()
        counter[0] += 1
        return key

    working = _DATE_RE.sub(_protect, working)

    # 2 — Quitar acentos ——————————————————————————————————————————
    if options.get("remove_accents", True):
        working = remove_accents(working)

    # 3 — Minúsculas ——————————————————————————————————————————————
    if options.get("lowercase", True):
        working = working.lower()

    # 4 — Tokenizar ———————————————————————————————————————————————
    if options.get("reseparate", False):
        # Divide también por guiones → cambia separador en archivos ya normalizados.
        # ADVERTENCIA: compuestos como contable-fiscal también se separan aquí.
        tokens = re.split(r'[\s\-_]+', working)
    else:
        # Divide solo por espacios y guiones bajos.
        # Guiones internos (contable-fiscal) quedan como parte del token.
        tokens = re.split(r'[\s_]+', working)

    tokens = [t for t in tokens if t]

    # 5 — Quitar stopwords ————————————————————————————————————————
    if options.get("remove_stopwords", False):
        stopwords: set[str] = set()
        lang = options.get("stopword_lang", "es")
        if lang in ("es", "both"):
            stopwords |= set(options.get("custom_stopwords_es", DEFAULT_STOPWORDS_ES))
        if lang in ("en", "both"):
            stopwords |= set(options.get("custom_stopwords_en", DEFAULT_STOPWORDS_EN))

        def _keep(token: str) -> bool:
            if "xprotx" in token:    # marcador de fecha
                return True
            if not options.get("reseparate", False) and "-" in token:
                return True           # compuesto: contable-fiscal → nunca eliminar como stopword
            return token.lower() not in stopwords

        filtered = [t for t in tokens if _keep(t)]
        tokens = filtered if filtered else tokens  # nunca dejar vacío

    # 6 — Unir ————————————————————————————————————————————————————
    sep = options.get("separator", "-")
    result = sep.join(tokens)

    # 7 — Restaurar fechas ————————————————————————————————————————
    for key, val in protected.items():
        result = result.replace(key, val)

    # 8 — Limpiar duplicados y bordes ————————————————————————————
    result = re.sub(r'[-_]{2,}', sep, result)
    result = result.strip("-_")

    return result + ext


def is_already_normalized(name: str, is_file: bool, options: dict) -> bool:
    """Devuelve True si el nombre ya tiene la forma normalizada."""
    return normalize_name(name, is_file, options) == name


# ---------------------------------------------------------------------------
# Diálogo de edición de stopwords
# ---------------------------------------------------------------------------

class StopwordsDialog(QDialog):
    def __init__(self, es_words: list[str], en_words: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar palabras de enlace")
        self.setMinimumSize(500, 440)
        self._es = sorted(set(es_words))
        self._en = sorted(set(en_words))
        self._build()

    def _build(self):
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._word_tab("es"), "Español")
        tabs.addTab(self._word_tab("en"), "Inglés")
        layout.addWidget(tabs)

        note = QLabel(
            "✓ Marcadas → se eliminarán del nombre.  "
            "Sin marca → se conservan.  Puedes agregar o quitar palabras."
        )
        note.setWordWrap(True)
        note.setStyleSheet("color:#555; font-size:11px; padding:4px 0;")
        layout.addWidget(note)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _word_tab(self, lang: str) -> QWidget:
        words = self._es if lang == "es" else self._en
        tab = QWidget()
        vlay = QVBoxLayout(tab)

        lst = QListWidget()
        lst.setSelectionMode(QAbstractItemView.SingleSelection)
        for w in sorted(words):
            item = QListWidgetItem(w)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            lst.addItem(item)
        vlay.addWidget(lst)

        add_row = QHBoxLayout()
        new_word = QLineEdit()
        new_word.setPlaceholderText("Nueva palabra de enlace...")
        add_btn = QPushButton("Agregar")

        def _add():
            w = new_word.text().strip().lower()
            if not w:
                return
            for i in range(lst.count()):
                if lst.item(i).text() == w:
                    new_word.clear()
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

        del_btn = QPushButton("Eliminar palabra seleccionada de la lista")
        del_btn.clicked.connect(
            lambda: lst.takeItem(lst.currentRow()) if lst.currentRow() >= 0 else None
        )
        vlay.addWidget(del_btn)

        setattr(self, f"_list_{lang}", lst)
        return tab

    def get_words(self) -> tuple[list[str], list[str]]:
        def _collect(lang: str) -> list[str]:
            lst = getattr(self, f"_list_{lang}")
            return sorted(
                lst.item(i).text()
                for i in range(lst.count())
                if lst.item(i).checkState() == Qt.Checked
            )
        return _collect("es"), _collect("en")


# ---------------------------------------------------------------------------
# Modelo de tabla (fuente de datos para la vista previa)
# ---------------------------------------------------------------------------

class PreviewModel(QAbstractTableModel):
    HEADERS = ["Original", "Normalizado", "Tipo", "Aplicar"]

    # Columnas
    C_ORIG  = 0
    C_NORM  = 1
    C_TYPE  = 2
    C_APPLY = 3

    def __init__(self):
        super().__init__()
        self._rows: list[dict] = []

    # — QAbstractTableModel interface ———————————————————————————

    def rowCount(self, parent=QModelIndex()):
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.HEADERS)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()
        changed = row["original"] != row["normalized"]

        if role == Qt.DisplayRole:
            if col == self.C_ORIG:  return row["original"]
            if col == self.C_NORM:  return row["normalized"]
            if col == self.C_TYPE:  return "📁 carpeta" if row["type"] == "carpeta" else "📄 archivo"
            return None

        if role == Qt.CheckStateRole and col == self.C_APPLY:
            return Qt.Checked if row.get("apply", True) else Qt.Unchecked

        if role == Qt.ForegroundRole and col == self.C_NORM:
            return QColor("#1a8c3e") if changed else QColor("#aaaaaa")

        if role == Qt.ToolTipRole:
            return str(row["path"])

        # Fila sin cambios: fondo gris claro
        if role == Qt.BackgroundRole and not changed:
            return QColor("#f4f4f4")

        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role == Qt.CheckStateRole and index.column() == self.C_APPLY:
            self._rows[index.row()]["apply"] = (value == Qt.Checked)
            self.dataChanged.emit(index, index, [role])
            return True
        return False

    def flags(self, index):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() == self.C_APPLY:
            base |= Qt.ItemIsUserCheckable
        return base

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.HEADERS[section]
        return None

    # — Helpers ————————————————————————————————————————————————

    def load(self, rows: list[dict]):
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def get_rows(self) -> list[dict]:
        return self._rows


# ---------------------------------------------------------------------------
# Proxy para filtrar "solo cambios"
# ---------------------------------------------------------------------------

class ChangesOnlyProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._only_changes = False

    def set_only_changes(self, value: bool):
        self._only_changes = value
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        if not self._only_changes:
            return True
        model = self.sourceModel()
        orig  = model.data(model.index(source_row, PreviewModel.C_ORIG))
        norm  = model.data(model.index(source_row, PreviewModel.C_NORM))
        return orig != norm


# ---------------------------------------------------------------------------
# Ventana principal
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Normalizador de Nombres  v1.1")
        self.setMinimumSize(1020, 660)
        self._cfg = load_config()
        self._items: list[dict] = []
        self._base_path: Path | None = None
        self._build_ui()
        self._apply_config_to_ui()

    # ================================================================ UI ===

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(10)

        root.addWidget(self._build_options())

        # —— Panel derecho ————————————————————————————————————————
        right = QWidget()
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(6)

        # Selector de carpeta raíz
        folder_row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(
            "Carpeta raíz — todos los archivos y subcarpetas se procesarán recursivamente..."
        )
        self.path_edit.setReadOnly(True)
        browse_btn  = QPushButton("Explorar carpeta…")
        preview_btn = QPushButton("Vista Previa")
        browse_btn.clicked.connect(self._browse)
        preview_btn.clicked.connect(self._preview)
        folder_row.addWidget(self.path_edit, 1)
        folder_row.addWidget(browse_btn)
        folder_row.addWidget(preview_btn)
        rlay.addLayout(folder_row)

        # Filtro de tabla
        filter_row = QHBoxLayout()
        self.chk_only_changes = QCheckBox("Mostrar solo elementos que cambiarán")
        self.chk_only_changes.toggled.connect(self._on_filter_toggle)
        filter_row.addWidget(self.chk_only_changes)
        filter_row.addStretch()
        rlay.addLayout(filter_row)

        # Tabla de vista previa
        self.source_model = PreviewModel()
        self.proxy_model  = ChangesOnlyProxy()
        self.proxy_model.setSourceModel(self.source_model)

        self.table = QTableView()
        self.table.setModel(self.proxy_model)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(PreviewModel.C_ORIG,  QHeaderView.Stretch)
        hdr.setSectionResizeMode(PreviewModel.C_NORM,  QHeaderView.Stretch)
        hdr.setSectionResizeMode(PreviewModel.C_TYPE,  QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(PreviewModel.C_APPLY, QHeaderView.ResizeToContents)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        rlay.addWidget(self.table)

        # Barra de estado + botón aplicar
        bottom_row = QHBoxLayout()
        self.status_lbl = QLabel("Sin archivos cargados.")
        self.status_lbl.setStyleSheet("color:#555;")
        self.apply_btn = QPushButton("✔  Aplicar cambios")
        self.apply_btn.setEnabled(False)
        self.apply_btn.setMinimumHeight(36)
        self.apply_btn.setStyleSheet(
            "QPushButton { background:#2ecc71; color:white; font-weight:bold;"
            "  border-radius:4px; padding:0 20px; }"
            "QPushButton:disabled { background:#cccccc; color:#888; }"
        )
        self.apply_btn.clicked.connect(self._apply)
        bottom_row.addWidget(self.status_lbl, 1)
        bottom_row.addWidget(self.apply_btn)
        rlay.addLayout(bottom_row)

        root.addWidget(right, 1)

    def _build_options(self) -> QGroupBox:
        panel = QGroupBox("Opciones")
        panel.setFixedWidth(280)
        lay = QVBoxLayout(panel)
        lay.setSpacing(5)

        # — Qué renombrar ———————————————————————————————————————
        lay.addWidget(self._head("Renombrar"))
        self.chk_files   = QCheckBox("Archivos")
        self.chk_folders = QCheckBox("Carpetas")
        self.chk_recurse = QCheckBox("Subcarpetas (recursivo)")
        for c in (self.chk_files, self.chk_folders, self.chk_recurse):
            lay.addWidget(c)
        lay.addWidget(self._hr())

        # — Separador ———————————————————————————————————————————
        lay.addWidget(self._head("Separador de palabras"))
        self.sep_grp   = QButtonGroup(self)
        self.rad_hyph  = QRadioButton("Guión  —  papel-trabajo")
        self.rad_under = QRadioButton("Guión bajo  —  papel_trabajo")
        self.sep_grp.addButton(self.rad_hyph,  0)
        self.sep_grp.addButton(self.rad_under, 1)
        lay.addWidget(self.rad_hyph)
        lay.addWidget(self.rad_under)
        lay.addWidget(self._hr())

        # — Transformaciones ————————————————————————————————————
        lay.addWidget(self._head("Transformaciones"))
        self.chk_lower   = QCheckBox("Convertir a minúsculas  (A→a)")
        self.chk_accents = QCheckBox("Quitar acentos  (á→a, ñ→n)")
        lay.addWidget(self.chk_lower)
        lay.addWidget(self.chk_accents)
        lay.addWidget(self._hr())

        # — Palabras de enlace ——————————————————————————————————
        lay.addWidget(self._head("Palabras de enlace"))
        self.chk_sw = QCheckBox("Eliminar palabras de enlace")
        lay.addWidget(self.chk_sw)

        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel("  Idioma:"))
        self.cmb_lang = QComboBox()
        self.cmb_lang.addItems(["Español", "Inglés", "Ambos"])
        lang_row.addWidget(self.cmb_lang)
        lay.addLayout(lang_row)

        self.btn_sw_edit = QPushButton("Editar lista de palabras…")
        self.btn_sw_edit.setFlat(True)
        self.btn_sw_edit.clicked.connect(self._edit_stopwords)
        lay.addWidget(self.btn_sw_edit)

        def _sw_toggle(on: bool):
            self.cmb_lang.setEnabled(on)
            self.btn_sw_edit.setEnabled(on)

        self.chk_sw.toggled.connect(_sw_toggle)
        _sw_toggle(False)
        lay.addWidget(self._hr())

        # — Modo re-separar ————————————————————————————————————
        lay.addWidget(self._head("Modo re-separar"))
        self.chk_resep = QCheckBox("Convertir separador existente\n(guión ↔ guión bajo)")
        lay.addWidget(self.chk_resep)

        resep_note = QLabel(
            "⚠ Divide también guiones actuales.\n"
            "contable-fiscal → contable_fiscal\n"
            "Fechas (04-2026) siempre se preservan."
        )
        resep_note.setWordWrap(True)
        resep_note.setStyleSheet("color:#c0392b; font-size:11px; margin-left:18px;")
        lay.addWidget(resep_note)

        self.chk_resep.toggled.connect(
            lambda on: resep_note.setStyleSheet(
                f"color:{'#c0392b' if on else '#999'}; font-size:11px; margin-left:18px;"
            )
        )
        lay.addStretch()

        # — Nota informativa ————————————————————————————————————
        info = QLabel(
            "<small><b>Preservado automáticamente:</b><br>"
            "• Fechas: 04-2026, 2026-04-30<br>"
            "• Compuestos (sin re-separar): contable-fiscal</small>"
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#666; padding:4px; background:#f8f8f8; border-radius:3px;")
        lay.addWidget(info)

        return panel

    @staticmethod
    def _head(text: str) -> QLabel:
        lbl = QLabel(f"<b>{text}</b>")
        return lbl

    @staticmethod
    def _hr() -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        return line

    # ============================================================= Config ===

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
        self.chk_resep.setChecked(c.get("reseparate", False))
        lang_map = {"es": "Español", "en": "Inglés", "both": "Ambos"}
        idx = self.cmb_lang.findText(lang_map.get(c.get("stopword_lang", "es"), "Español"))
        if idx >= 0:
            self.cmb_lang.setCurrentIndex(idx)

    def _read_options(self) -> dict:
        lang_map = {"Español": "es", "Inglés": "en", "Ambos": "both"}
        opts = {
            "separator":           "-" if self.rad_hyph.isChecked() else "_",
            "lowercase":           self.chk_lower.isChecked(),
            "remove_accents":      self.chk_accents.isChecked(),
            "remove_stopwords":    self.chk_sw.isChecked(),
            "stopword_lang":       lang_map.get(self.cmb_lang.currentText(), "es"),
            "rename_files":        self.chk_files.isChecked(),
            "rename_folders":      self.chk_folders.isChecked(),
            "recursive":           self.chk_recurse.isChecked(),
            "reseparate":          self.chk_resep.isChecked(),
            "custom_stopwords_es": self._cfg.get("custom_stopwords_es", DEFAULT_STOPWORDS_ES),
            "custom_stopwords_en": self._cfg.get("custom_stopwords_en", DEFAULT_STOPWORDS_EN),
        }
        self._cfg.update(opts)
        save_config(self._cfg)
        return opts

    # ============================================================ Actions ===

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Seleccionar carpeta raíz")
        if path:
            self.path_edit.setText(path)
            self._base_path = Path(path)
            self._preview()

    def _on_filter_toggle(self, checked: bool):
        self.proxy_model.set_only_changes(checked)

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

    # --------------------------------------------------------- Collect paths

    def _collect_paths(self, base: Path, opts: dict) -> list[tuple[Path, str]]:
        """
        Recorre `base` y devuelve (ruta, tipo) para cada elemento a procesar.
        El orden garantiza que los archivos dentro de una carpeta aparecen
        antes que la carpeta misma (necesario para renombrar carpetas al final).
        """
        results: list[tuple[Path, str]] = []
        want_files   = opts["rename_files"]
        want_folders = opts["rename_folders"]
        recursive    = opts["recursive"]

        def _walk(directory: Path):
            try:
                entries = sorted(
                    directory.iterdir(),
                    key=lambda e: (e.is_file(), e.name.lower()),
                )
            except PermissionError:
                return

            for entry in entries:
                if entry.name.startswith("."):
                    continue
                if entry.is_dir():
                    if recursive:
                        _walk(entry)                   # primero recursar
                    if want_folders:                   # luego agregar la carpeta
                        results.append((entry, "carpeta"))
                elif entry.is_file() and want_files:
                    results.append((entry, "archivo"))

        _walk(base)
        return results

    # --------------------------------------------------------- Preview

    def _preview(self):
        if not self._base_path or not self._base_path.exists():
            QMessageBox.warning(self, "Error", "Selecciona una carpeta válida.")
            return

        opts = self._read_options()
        raw  = self._collect_paths(self._base_path, opts)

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

        self.source_model.load(self._items)
        changed = sum(1 for i in self._items if i["original"] != i["normalized"])
        total   = len(self._items)
        self.status_lbl.setText(
            f"{total} elemento(s) encontrado(s)  ·  "
            f"{changed} cambiarán  ·  {total - changed} ya normalizados"
        )
        self.apply_btn.setEnabled(bool(self._items))

    # --------------------------------------------------------- Apply

    def _apply(self):
        rows = self.source_model.get_rows()
        to_rename = [
            r for r in rows
            if r.get("apply", True) and r["original"] != r["normalized"]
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
        # para evitar que renombrar una carpeta padre invalide rutas de hijas.
        files   = [r for r in to_rename if r["type"] == "archivo"]
        folders = sorted(
            [r for r in to_rename if r["type"] == "carpeta"],
            key=lambda r: len(str(r["path"])),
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
                # Actualizar rutas hijas que quedaron apuntando al nombre viejo
                old_str = str(src)
                new_str = str(dst)
                for other in self._items:
                    s = str(other["path"])
                    if s.startswith(old_str + os.sep):
                        other["path"] = Path(new_str + s[len(old_str):])
                item["path"]     = dst
                item["original"] = item["normalized"]
                renamed += 1
            except Exception as exc:
                errors.append(f"{src.name}: {exc}")

        self.source_model.load(self._items)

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
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
