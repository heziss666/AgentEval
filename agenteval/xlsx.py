"""Read-only, bounded XLSX inspection. Do not run Excel, VBA, formulae or links."""

from collections import Counter
from dataclasses import dataclass
from datetime import date, time, timedelta
import io
import json
import math
from pathlib import PurePosixPath
import re
import warnings
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED, ZIP_STORED
from defusedxml.ElementTree import fromstring
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.utils.cell import coordinate_to_tuple

VERSION = "xlsx-cells-v1"
MAX_BYTES = 2 * 1024**2
MAX_XML = 16 * 1024**2
MAX_CELLS = 50000
MAX_GRID = 500000
MAX_TEXT = 2 * 1024**2
ADDRESS = re.compile(r"[A-Z]{1,3}[1-9][0-9]{0,6}")
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


@dataclass(frozen=True)
class Book:
    sheets: tuple
    cells: dict
    flags: tuple
    chars: int

    def summary(self):
        return dict(
            sheets=list(self.sheets),
            cells=len(self.cells),
            types=dict(Counter(v[0] for v in self.cells.values())),
            flags=list(self.flags),
            chars=self.chars,
        )

    def text(self):
        return "\n".join(_line(k, *v) for k, v in self.cells.items())

    def plain(self):
        if self.flags:
            raise ValueError("工作簿需人工核对 · " + "、".join(self.flags))
        return self.text()


def _line(key, kind, value):
    sheet, addr = key
    # Each line is one reversible record. No row can inject extra evidence lines.
    return json.dumps(
        [sheet, addr, kind, value], ensure_ascii=False, separators=(",", ":")
    )


def _preflight(data):
    flags = set()
    count = grid = 0
    with ZipFile(io.BytesIO(data)) as z:
        entries = z.infolist()
        if (
            len(entries) > 200
            or sum(e.file_size for e in entries) > MAX_XML
            or len({e.filename.casefold() for e in entries}) != len(entries)
        ):
            raise ValueError("工作簿包大小、数量或重名异常")
        names = z.namelist()
        if not {
            "[Content_Types].xml",
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
        }.issubset(names):
            raise ValueError("缺少工作簿部件")
        shapes = {}
        for info in entries:
            n = info.filename
            lower = n.lower()
            if (
                n.startswith("/")
                or "\\" in n
                or ".." in PurePosixPath(n).parts
                or ":" in n
                or info.flag_bits & 1
                or info.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                or "vbaproject" in lower
                or lower.startswith(
                    (
                        "xl/embeddings/",
                        "xl/activex/",
                        "xl/macrosheets/",
                        "xl/connections",
                        "xl/querytables/",
                    )
                )
            ):
                raise ValueError("不支持加密、嵌入对象或活动部件")
            if info.is_dir():
                continue
            if lower.startswith(
                (
                    "xl/charts/",
                    "xl/drawings/",
                    "xl/media/",
                    "xl/comments",
                    "xl/threadedcomments/",
                    "xl/pivot",
                    "xl/tables/",
                )
            ):
                flags.add("drawing-or-annotation")
            if lower.startswith("xl/externallinks/"):
                flags.add("external-link")
            if not lower.endswith((".xml", ".rels")):
                flags.add("non-xml-part")
                continue
            raw = z.read(info)
            tree = fromstring(raw, forbid_dtd=True)
            if n == "[Content_Types].xml" and any(
                "macroenabled" in v.get("ContentType", "").lower() for v in tree
            ):
                raise ValueError("不支持宏工作簿")
            if lower.endswith(".rels") and any(
                x.get("TargetMode") == "External" for x in tree
            ):
                flags.add("external-link")
            if n == "xl/workbook.xml":
                if (
                    tree.tag != NS + "workbook"
                    or not 1 <= len(tree.findall(".//" + NS + "sheet")) <= 24
                ):
                    raise ValueError("工作表数量或格式异常")
                if tree.find(".//" + NS + "definedName") is not None:
                    flags.add("named-expression")
            if not lower.startswith("xl/worksheets/") or not lower.endswith(".xml"):
                continue
            if tree.tag != NS + "worksheet":
                raise ValueError("无效工作表")
            coords = set()
            last = width = 0
            for el in tree.iter():
                tag = el.tag.rsplit("}", 1)[-1]
                if tag in ("row", "col") and el.get("hidden", "0") not in (
                    "0",
                    "false",
                ):
                    flags.add("hidden-range")
                if tag in (
                    "drawing",
                    "legacyDrawing",
                    "conditionalFormatting",
                    "hyperlinks",
                    "dataValidations",
                    "autoFilter",
                    "extLst",
                    "oleObjects",
                    "controls",
                ):
                    flags.add(tag)
                if (
                    (tag == "row" and el.get("ht") in ("0", "0.0"))
                    or (tag == "col" and el.get("width") in ("0", "0.0"))
                    or (
                        tag == "sheetFormatPr" and el.get("zeroHeight") in ("1", "true")
                    )
                ):
                    flags.add("hidden-range")
                if tag == "f":
                    flags.add("formula")
                if tag == "mergeCell":
                    flags.add("merged")
                    if not re.fullmatch(
                        r"[A-Z]{1,3}[1-9]\d{0,6}(:[A-Z]{1,3}[1-9]\d{0,6})?",
                        el.get("ref", ""),
                    ):
                        raise ValueError("合并区域异常")
            for row in tree.findall(NS + "sheetData/" + NS + "row"):
                r = int(row.attrib["r"])
                if not last < r <= 50000:
                    raise ValueError("行号超限或顺序异常")
                last = r
                for c in row.findall(NS + "c"):
                    addr = c.attrib["r"]
                    if not ADDRESS.fullmatch(addr) or addr in coords:
                        raise ValueError("单元格坐标异常")
                    rr, col = coordinate_to_tuple(addr)
                    if rr != r or col > 1024:
                        raise ValueError("列号超限或行号不一致")
                    if c.get("t") == "s" and (c.findtext(NS + "v") or "").startswith(
                        "-"
                    ):
                        raise ValueError("共享字符串编号无效")
                    coords.add(addr)
                    width = max(width, col)
            count += len(coords)
            grid += last * max(width, 1)
            if count > MAX_CELLS or grid > MAX_GRID:
                raise ValueError("工作簿行列范围超限")
            if len(coords) != len(tree.findall(".//" + NS + "c")):
                raise ValueError("单元格结构异常")
            shapes[n] = (last, width, len(coords))
    return shapes, flags


def _read(data):
    shapes, flags = _preflight(data)
    wb = load_workbook(
        io.BytesIO(data),
        read_only=True,
        data_only=False,
        keep_links=False,
        keep_vba=False,
    )
    try:
        sheets = wb.worksheets
        if (
            set(shapes) != {s._worksheet_path for s in sheets}
            or len(sheets) != len(shapes)
            or len(sheets) != len(wb.sheetnames)
        ):
            raise ValueError("非标准或未读取的工作表")
        cells = {}
        chars = 0
        for sh in sheets:
            if sh.sheet_state != "visible":
                flags.add("hidden-sheet")
            if len(sh.title.splitlines()) != 1:
                raise ValueError("表名异常")
            height, width, expected = shapes[sh._worksheet_path]
            sh.reset_dimensions()
            actual = 0
            if not width:
                flags.add("empty-sheet")
            for row in sh.iter_rows(max_row=height, max_col=width) if width else ():
                for cell in row:
                    if not hasattr(cell, "coordinate"):
                        continue
                    actual += 1
                    v = cell.value
                    if v is None:
                        continue
                    if isinstance(v, str):
                        if len(v) > 32767 or any(
                            c in v for c in "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
                        ):
                            raise ValueError("单元格文本异常")
                        kind = {"f": "formula", "e": "error"}.get(
                            cell.data_type, "text"
                        )
                        if kind != "text":
                            flags.add(kind)
                    elif isinstance(v, bool):
                        kind = "bool"
                    elif isinstance(v, (float, int)) and math.isfinite(v):
                        kind = "number"
                        if cell.number_format not in (
                            "General",
                            "0",
                            "0.00",
                            "#,##0",
                            "#,##0.00",
                        ):
                            flags.add("number-format")
                    elif isinstance(v, (date, time, timedelta)):
                        kind, v = "date-or-time", str(v)
                    else:
                        raise ValueError("不支持的值类型或数组公式")
                    key = (sh.title, cell.coordinate)
                    line = _line(key, kind, v)
                    chars += len(line) + 1
                    if chars > MAX_TEXT:
                        raise ValueError("工作簿文本超限")
                    if len(line) > 1800:
                        flags.add("long-line")
                    cells[key] = (kind, v)
            if actual != expected:
                raise ValueError("读取单元格数不一致")
        if not cells:
            raise ValueError("空工作簿")
        return Book(tuple(wb.sheetnames), cells, tuple(sorted(flags)), chars - 1)
    finally:
        wb.close()


def inspect(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("文件为空或过大")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            warnings.filterwarnings(
                "ignore", message="Workbook contains no default style.*"
            )
            return _read(data)
    except ValueError:
        raise
    except (
        BadZipFile,
        InvalidFileException,
        EOFError,
        RuntimeError,
        KeyError,
        IndexError,
        TypeError,
        OSError,
        OverflowError,
        UserWarning,
        AttributeError,
        SyntaxError,
    ) as exc:
        raise ValueError("无法完整解析工作簿") from exc
