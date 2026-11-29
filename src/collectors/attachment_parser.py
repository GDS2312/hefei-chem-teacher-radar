"""附件岗位表解析器：零外部依赖支持 .xlsx / .docx，自动提取含“化学”的岗位行。"""
from __future__ import annotations

import hashlib
import re
import ssl
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ATTACH_DIR = ROOT_DIR / "data" / "attachments"

CHEM_PAT = re.compile(r"(高中化学|初中化学|中学化学|化学教师|化学)")


def _download_file(url: str, timeout: int = 20) -> Path | None:
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)
    ext = Path(url.split("?")[0]).suffix.lower() or ".bin"
    fname = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ext
    dest = ATTACH_DIR / fname
    if dest.exists() and dest.stat().st_size > 100:
        return dest

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            data = resp.read(15 * 1024 * 1024)  # 上限 15MB
            dest.write_bytes(data)
            return dest
    except Exception:
        return None


def parse_xlsx_chem_rows(file_path: Path) -> List[Dict[str, str]]:
    """纯标准库解析 .xlsx，抽出含“化学”的行并尽量映射表头。"""
    rows_out: List[Dict[str, str]] = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            shared: List[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for si in root.findall("a:si", ns):
                    txt = "".join(t.text or "" for t in si.findall(".//a:t", ns))
                    shared.append(txt.strip())

            sheets = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            for sheet_name in sheets:
                sroot = ET.fromstring(zf.read(sheet_name))
                header: List[str] = []
                for row in sroot.findall(".//a:sheetData/a:row", ns):
                    vals: List[str] = []
                    for c in row.findall("a:c", ns):
                        ctype = c.attrib.get("t", "")
                        v = c.find("a:v", ns)
                        if ctype == "s" and v is not None and v.text is not None:
                            idx = int(v.text)
                            vals.append(shared[idx] if idx < len(shared) else "")
                        elif ctype == "inlineStr":
                            vals.append("".join(t.text or "" for t in c.findall(".//a:t", ns)).strip())
                        elif v is not None and v.text is not None:
                            vals.append(v.text.strip())
                        else:
                            vals.append("")
                    joined = " ".join(v for v in vals if v)
                    if not joined:
                        continue
                    if not header and any(k in joined for k in ("岗位", "学科", "单位", "人数", "专业", "学历")):
                        header = vals
                        continue
                    if CHEM_PAT.search(joined):
                        rec: Dict[str, str] = {}
                        if header:
                            for i, val in enumerate(vals):
                                if val:
                                    k = header[i] if i < len(header) and header[i] else f"列{i+1}"
                                    rec[k] = val
                        else:
                            rec["原始行"] = " | ".join(v for v in vals if v)
                        rows_out.append(rec)
    except Exception:
        return []
    return rows_out[:40]


def parse_docx_chem_rows(file_path: Path) -> List[Dict[str, str]]:
    """纯标准库解析 .docx 表格与段落中的化学岗位。"""
    rows_out: List[Dict[str, str]] = []
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return []
            root = ET.fromstring(zf.read("word/document.xml"))
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for tbl in root.findall(".//w:tbl", ns):
                header: List[str] = []
                for tr in tbl.findall(".//w:tr", ns):
                    cells = [
                        "".join(t.text or "" for t in tc.findall(".//w:t", ns)).strip()
                        for tc in tr.findall(".//w:tc", ns)
                    ]
                    joined = " ".join(c for c in cells if c)
                    if not joined:
                        continue
                    if not header and any(k in joined for k in ("岗位", "学科", "专业", "学历", "人数")):
                        header = cells
                        continue
                    if CHEM_PAT.search(joined):
                        rec = {}
                        for i, val in enumerate(cells):
                            if val:
                                k = header[i] if i < len(header) and header[i] else f"列{i+1}"
                                rec[k] = val
                        rows_out.append(rec)
    except Exception:
        return []
    return rows_out[:40]


def extract_chem_positions_from_attachments(attachments: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """下载并解析附件列表，返回所有命中的化学岗位记录。"""
    all_positions: List[Dict[str, Any]] = []
    for att in attachments[:5]:
        url = att.get("url", "")
        name = att.get("name", "")
        low = (url + " " + name).lower()
        if not any(low.endswith(ext) or f"{ext}?" in low for ext in (".xlsx", ".docx")):
            continue
        fp = _download_file(url)
        if not fp:
            continue
        if fp.suffix.lower() == ".xlsx":
            rows = parse_xlsx_chem_rows(fp)
        elif fp.suffix.lower() == ".docx":
            rows = parse_docx_chem_rows(fp)
        else:
            rows = []
        for r in rows:
            r["_source_file"] = name or fp.name
            all_positions.append(r)
    return all_positions
