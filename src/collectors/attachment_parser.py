"""全格式附件岗位表解析器：完整支持 .pdf / .xlsx / .xls / .docx / .doc，支持带 Playwright Cookie+Referer 下载绕过政务云521。"""
from __future__ import annotations

import hashlib
import re
import ssl
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ATTACH_DIR = ROOT_DIR / "data" / "attachments"

CHEM_PAT = re.compile(r"(高中化学|初中化学|中学化学|化学教师|化学\(实验员\)|化学)")


def download_attachment(
    url: str,
    referer: str = "",
    pw_context: Any = None,
    timeout: int = 20,
) -> Optional[Path]:
    """下载附件，优先走带 521 Cookie 的 Playwright context + Referer，降级走无代理 HTTP。"""
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)
    clean_url = url.split("?")[0]
    ext = Path(clean_url).suffix.lower() or ".bin"
    if ext not in (".pdf", ".xlsx", ".xls", ".docx", ".doc"):
        ext = ".pdf" if "pdf" in url.lower() else ".bin"
    fname = hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ext
    dest = ATTACH_DIR / fname
    if dest.exists() and dest.stat().st_size > 2000:
        return dest

    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    }
    if referer:
        headers["Referer"] = referer

    # 1. 优先复用已过 521 的 Playwright context
    if pw_context is not None:
        try:
            resp = pw_context.request.get(url, headers=headers, timeout=timeout * 1000)
            if resp.status == 200 and len(resp.body()) > 2000:
                dest.write_bytes(resp.body())
                return dest
        except Exception:
            pass

    # 2. 降级直连 HTTP（禁用代理）
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ctx),
    )
    try:
        req = urllib.request.Request(url, headers=headers)
        with opener.open(req, timeout=timeout) as resp:
            data = resp.read(20 * 1024 * 1024)
            if len(data) > 2000:
                dest.write_bytes(data)
                return dest
    except Exception:
        return None
    return None


def _convert_legacy_office(file_path: Path, target_ext: str) -> Optional[Path]:
    """用本机 LibreOffice (soffice) 将旧版 .xls / .doc 转为 .xlsx / .docx。"""
    try:
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(
                ["soffice", "--headless", "--convert-to", target_ext.lstrip("."), "--outdir", td, str(file_path)],
                capture_output=True,
                timeout=30,
                check=False,
            )
            out = Path(td) / (file_path.stem + target_ext)
            if out.exists():
                cached = file_path.with_suffix(target_ext)
                cached.write_bytes(out.read_bytes())
                return cached
    except Exception:
        pass
    return None


def parse_pdf_chem_rows(file_path: Path) -> List[Dict[str, str]]:
    """使用 pdfplumber 精准提取 PDF 岗位表中的化学岗位行；表格为空时降级 pdftotext 文本提取。"""
    rows_out: List[Dict[str, str]] = []
    try:
        import pdfplumber

        with pdfplumber.open(str(file_path)) as pdf:
            header: List[str] = []
            for page in pdf.pages[:35]:
                for tbl in page.extract_tables() or []:
                    for raw_row in tbl:
                        vals = [re.sub(r"\s+", "", str(c or "")) for c in raw_row]
                        joined = " ".join(v for v in vals if v)
                        if not joined:
                            continue
                        if not header and any(k in joined for k in ("岗位代码", "招聘单位", "学科", "专业要求", "学历")):
                            header = vals
                            continue
                        if CHEM_PAT.search(joined):
                            rec: Dict[str, str] = {}
                            if header and len(header) >= 4:
                                for i, val in enumerate(vals):
                                    if val:
                                        k = header[i] if i < len(header) and header[i] else f"列{i+1}"
                                        rec[k] = val
                            else:
                                # 常见合肥岗位表列序兜底
                                cols = ["代码", "地区", "单位/学校", "学科", "学段", "岗位", "学历", "学位", "专业要求", "教资", "普通话", "年龄", "其他", "定向", "人数"]
                                for i, val in enumerate(vals):
                                    if val:
                                        rec[cols[i] if i < len(cols) else f"列{i+1}"] = val
                            rows_out.append(rec)
    except Exception:
        pass

    if not rows_out:
        try:
            proc = subprocess.run(["pdftotext", str(file_path), "-"], capture_output=True, text=True, timeout=15)
            for line in proc.stdout.splitlines():
                if CHEM_PAT.search(line) and len(line.strip()) > 6:
                    rows_out.append({"化学岗摘要": line.strip()[:160]})
        except Exception:
            pass
    return rows_out[:40]


def parse_xlsx_chem_rows(file_path: Path) -> List[Dict[str, str]]:
    """优先使用 openpyxl，降级使用纯标准库 zip+XML 解析 .xlsx。"""
    rows_out: List[Dict[str, str]] = []
    try:
        import openpyxl

        wb = openpyxl.load_workbook(str(file_path), read_only=True, data_only=True)
        for ws in wb.worksheets:
            header: List[str] = []
            for row in ws.iter_rows(values_only=True):
                vals = [re.sub(r"\s+", " ", str(c or "")).strip() for c in row]
                joined = " ".join(v for v in vals if v)
                if not joined:
                    continue
                if not header and any(k in joined for k in ("岗位", "学科", "单位", "人数", "专业", "学历")):
                    header = vals
                    continue
                if CHEM_PAT.search(joined):
                    rec: Dict[str, str] = {}
                    for i, val in enumerate(vals):
                        if val:
                            k = header[i] if i < len(header) and header[i] else f"列{i+1}"
                            rec[k] = val
                    rows_out.append(rec)
        wb.close()
        return rows_out[:40]
    except Exception:
        pass

    # 标准库兜底
    try:
        with zipfile.ZipFile(file_path, "r") as zf:
            shared: List[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
                for si in root.findall("a:si", ns):
                    shared.append("".join(t.text or "" for t in si.findall(".//a:t", ns)).strip())
            ns = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            for sheet_name in sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")):
                sroot = ET.fromstring(zf.read(sheet_name))
                header = []
                for row in sroot.findall(".//a:sheetData/a:row", ns):
                    vals = []
                    for c in row.findall("a:c", ns):
                        ctype = c.attrib.get("t", "")
                        v = c.find("a:v", ns)
                        if ctype == "s" and v is not None and v.text is not None:
                            idx = int(v.text)
                            vals.append(shared[idx] if idx < len(shared) else "")
                        elif v is not None and v.text is not None:
                            vals.append(v.text.strip())
                        else:
                            vals.append("")
                    joined = " ".join(v for v in vals if v)
                    if not joined:
                        continue
                    if not header and any(k in joined for k in ("岗位", "学科", "单位", "人数", "专业")):
                        header = vals
                        continue
                    if CHEM_PAT.search(joined):
                        rows_out.append({(header[i] if i < len(header) and header[i] else f"列{i+1}"): v for i, v in enumerate(vals) if v})
    except Exception:
        return []
    return rows_out[:40]


def parse_docx_chem_rows(file_path: Path) -> List[Dict[str, str]]:
    """解析 .docx 表格中的化学岗位。"""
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
                        rows_out.append({(header[i] if i < len(header) and header[i] else f"列{i+1}"): v for i, v in enumerate(cells) if v})
    except Exception:
        return []
    return rows_out[:40]


def extract_chem_positions_from_attachments(
    attachments: List[Dict[str, str]],
    referer: str = "",
    pw_context: Any = None,
) -> List[Dict[str, Any]]:
    """下载并全格式解析附件（pdf / xlsx / xls / docx / doc），返回命中的化学岗位明细。"""
    all_positions: List[Dict[str, Any]] = []
    for att in attachments[:4]:
        url = att.get("url", "")
        name = att.get("name", "")
        low = (url + " " + name).lower()
        if not any(ext in low for ext in (".pdf", ".xlsx", ".xls", ".docx", ".doc")):
            continue
        fp = download_attachment(url, referer=referer, pw_context=pw_context)
        if not fp:
            continue
        suf = fp.suffix.lower()
        rows: List[Dict[str, str]] = []
        if suf == ".pdf":
            rows = parse_pdf_chem_rows(fp)
        elif suf == ".xlsx":
            rows = parse_xlsx_chem_rows(fp)
        elif suf == ".xls":
            conv = _convert_legacy_office(fp, ".xlsx")
            if conv:
                rows = parse_xlsx_chem_rows(conv)
        elif suf == ".docx":
            rows = parse_docx_chem_rows(fp)
        elif suf == ".doc":
            conv = _convert_legacy_office(fp, ".docx")
            if conv:
                rows = parse_docx_chem_rows(conv)

        for r in rows:
            r["_source_file"] = name or fp.name
            all_positions.append(r)
    return all_positions
