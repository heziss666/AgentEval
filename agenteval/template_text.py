"""Lossless text representation for the two vetted Main N templates, outside formal ingestion."""

import io
import json
import re
import warnings
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
from defusedxml.ElementTree import fromstring

from . import xlsx, benchmark


def sparse_view(raw):
    """Remove styled empty cells in memory. Verify every content node."""
    buffer = io.BytesIO()
    removed = 0
    with (
        ZipFile(io.BytesIO(raw)) as src,
        ZipFile(buffer, "w", compression=ZIP_DEFLATED) as dst,
    ):
        infos = src.infolist()
        if (
            len(raw) > xlsx.MAX_BYTES
            or len(infos) > 200
            or sum(f.file_size for f in infos) > xlsx.MAX_XML
            or len(set(f.filename.lower() for f in infos)) != len(infos)
        ):
            raise ValueError("附件超限或有重名部件")
        for f in infos:
            if f.flag_bits & 1 or f.compress_type not in (ZIP_DEFLATED, ZIP_STORED):
                raise ValueError("不支持的压缩格式")
            body = src.read(f)
            if f.filename.lower().startswith("xl/activex/"):
                # Original template has a button. Only identical source parts may be omitted from the static text view.
                with ZipFile(
                    io.BytesIO(benchmark.material("Donor_Database_Template.xlsx"))
                ) as original:
                    if (
                        f.filename not in original.namelist()
                        or original.read(f.filename) != body
                    ):
                        raise ValueError("控件与模板不一致")
                continue
            if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", f.filename):
                original = fromstring(body, forbid_dtd=True)
                slim, n = re.subn(
                    # Some writers use t="n" and/or explicit closing tags for
                    # style-only cells. Even an empty <v/> must be preserved.
                    rb'<c r="[A-Z]{1,3}[1-9][0-9]{0,4}" s="[0-9]+"(?: t="n")?(?:/>|></c>)',
                    b"",
                    body,
                )
                if n:
                    # Ensure only empty cells without content were removed.
                    def content(tree):
                        return [
                            (
                                c.get("r"),
                                [(e.tag, e.text, dict(e.attrib)) for e in c.iter()],
                            )
                            for c in tree.iter(xlsx.NS + "c")
                            if len(c) or c.text
                        ]

                    def addresses(tree):
                        return [c.get("r") for c in tree.iter(xlsx.NS + "c")]

                    after = fromstring(slim, forbid_dtd=True)
                    cells = addresses(original)
                    if (
                        len(cells) != len(set(cells))
                        or len(cells) - len(addresses(after)) != n
                        or content(original) != content(after)
                    ):
                        raise ValueError("原单元格内容有变化")
                    body = slim
                    removed += n
            dst.writestr(f.filename, body)
    return buffer.getvalue(), removed


def inspect_template(raw):
    sparse, n = sparse_view(raw)
    if len(sparse) > xlsx.MAX_BYTES:
        raise ValueError("工作簿过大")
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        warnings.filterwarnings(
            "ignore",
            message="Data Validation extension is not supported and will be removed",
        )
        book = xlsx._read(sparse)
    return sparse, book, n


def compact(body):
    """Group consecutive single-formula rows only when the entire expansion matches."""
    result = []
    run = []

    def flush():
        if len(run) < 4:
            result.extend(r[0] for r in run)
            return
        first = run[0][1]
        last = run[-1][1]
        template = run[0][2]
        for original, num, _ in run:
            if original != template.replace("{row}", str(num)):
                raise ValueError("公式范围无法还原")
        result.append(
            f"Rows {first}-{last} inclusive. Replace each {{row}} by its row number in this exact cell record: "
            + template
        )

    for line in body.splitlines():
        match = re.match(r'^\{"[A-Z]+([1-9]\d*)":\{"formula":', line)
        if match and len(json.loads(line)) == 1 and "{row}" not in line:
            num = int(match[1])
            template = re.sub(r"(?<=[A-Z])" + str(num) + r"(?!\d)", "{row}", line)
            if run and (template != run[-1][2] or num != run[-1][1] + 1):
                flush()
                run = []
            run.append((line, num, template))
        else:
            flush()
            run = []
            result.append(line)
    flush()
    return "\n".join(result)


def rows_view(text):
    """Use positional columns, with a round-trip check for every address and value."""
    from openpyxl.utils.cell import coordinate_to_tuple, get_column_letter

    out = [
        "Sheet rows are [Excel row number,A,B,C,...] in column order. null = blank. Nested [formula,cache] or [formula] represents an Excel formula with its unverified cached result if present."
    ]
    for line in text.splitlines()[1:]:
        if line.startswith("Sheet "):
            out.append(line)
            continue
        cells = json.loads(line)
        row = coordinate_to_tuple(next(iter(cells)))[0]
        values = [row]
        for key, v in cells.items():
            col = coordinate_to_tuple(key)[1]
            if len(values) <= col:
                values.extend([None] * (col + 1 - len(values)))
            values[col] = (
                [v["formula"]] + ([v["cache"]] if "cache" in v else [])
                if isinstance(v, dict) and "formula" in v
                else v
            )
        packed = json.dumps(values, ensure_ascii=False, separators=(",", ":"))
        check = {}
        for index, v in enumerate(json.loads(packed)[1:], 1):
            if v is None:
                continue
            if isinstance(v, list):
                v = {"formula": v[0], **({"cache": v[1]} if len(v) > 1 else {})}
            check[get_column_letter(index) + str(row)] = v
        if check != cells:
            raise ValueError("行列还原不一致")
        out.append(packed)
    return "\n".join(out)
