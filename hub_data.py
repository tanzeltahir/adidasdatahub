"""Data handling for the Adidas A&G Master Data Hub.

- normalise_table(): turns a pasted / uploaded PO Lines table into the 46-column rows the report uses
  (Python port of normaliseTable in the report's JavaScript).
- LocalStore / GitHubStore: where the published data lives.
"""
import base64
import csv
import datetime as dt
import gzip
import io
import json
import re
from pathlib import Path

import requests

COLS = ["PO #", "Line Aggregator", "Item Line Number", "Working Number", "Article Number", "Gender",
        "Variant Article Short Description", "Customer Size", "Manufacturing Size", "Retailer Size", "Quantity",
        "UPC/EAN (GTIN)", "Order Total Qty", "Packing Mode", "Gps Customer Number", "Plant Id",
        "Service Identifier", "Final Destination Country", "PODD", "CRD", "Customer Number", "Market PO Number",
        "Customer PO", "VAS/SHAS L12 – Retailer Number", "Order Type", "VAS/SHAS Order", "VAS/SHAS Ready",
        "Qty per Inner Pack", "Qty per Outer Pack", "Total Carton Piece Qty", "Pack Plan Status",
        "Pack Plan Numbers", "ERP", "Model Number", "Sports Category Description",
        "Technology Concept Description", "Age Group", "Hang Tag #", "Primary Packaging (Pack Accessories)",
        "Secondary Packaging (Carton Accessories)", "UCC128 Placement", "Ship Mark",
        "AQL Stemp & CFA Seal Sticker", "Special Instructions", "Legal Composition", "China Composition"]
I_PO, I_AGG, I_ITEM, I_QTY, I_UPC, I_TOTAL, I_PODD, I_CRD, I_PP = 0, 1, 2, 10, 11, 12, 18, 19, 31
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _norm(h):
    return re.sub(r"[^a-z0-9]", "", str(h if h is not None else "").lower())


def _s(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def pad_po(v):
    s = _s(v)
    return s.zfill(10) if s.isdigit() and len(s) < 10 else s


def _serial(y, m, d):
    if y < 100:
        y += 2000
    try:
        return (dt.date(y, m, d) - dt.date(1899, 12, 30)).days
    except ValueError:
        return ""


def to_serial(v, month_first=False):
    if isinstance(v, dt.datetime):
        v = v.date()
    if isinstance(v, dt.date):
        return (v - dt.date(1899, 12, 30)).days
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return int(v)
    s = _s(v)
    if not s:
        return ""
    if re.fullmatch(r"\d{5}(\.\d+)?", s):
        return int(float(s))
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return _serial(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"(\d{1,2})[-/ .]([A-Za-z]{3})[A-Za-z]*[-/ .,]+(\d{2,4})", s)
    if m and m[2].lower() in MONTHS:
        return _serial(int(m[3]), MONTHS.index(m[2].lower()) + 1, int(m[1]))
    m = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
    if m:
        a, b, y = int(m[1]), int(m[2]), int(m[3])
        return _serial(y, a, b) if month_first else _serial(y, b, a)
    return ""


def normalise_table(table):
    """table: list of rows (lists). Returns (rows, warnings). Raises ValueError with a readable message."""
    want = [_norm(c) for c in COLS]
    head_i = -1
    for i, r in enumerate(table[:10]):
        if "po" in [_norm(x) for x in (r or [])]:
            head_i = i
            break
    missing = []
    if head_i >= 0:
        head = [_norm(x) for x in table[head_i]]
        cmap = [head.index(w) if w in head else -1 for w in want]
        missing = [COLS[j] for j, x in enumerate(cmap) if x < 0]
        body = table[head_i + 1:]
    else:
        width = max((len(r) for r in table), default=0)
        if width < 44:
            raise ValueError("Header row not found and only %d columns arrived. Copy the header row too, "
                             "or copy all 46 columns of the PO Lines sheet." % width)
        cmap = list(range(len(COLS)))
        body = table
    need = [COLS[j] for j in (I_PO, I_AGG, I_ITEM, I_QTY, I_TOTAL) if cmap[j] < 0]
    if need:
        raise ValueError("Required column missing: " + ", ".join(need))

    month_first = False
    for r in body:
        for j in (I_PODD, I_CRD):
            x = cmap[j]
            if x >= 0 and x < len(r) and isinstance(r[x], str):
                m = re.match(r"\s*(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}", r[x])
                if m and int(m[2]) > 12:
                    month_first = True

    rows, bad_dates, sci = [], 0, 0
    for r in body:
        o = []
        for x in cmap:
            v = r[x] if 0 <= x < len(r) else ""
            if v is None:
                v = ""
            elif isinstance(v, float) and v.is_integer():
                v = int(v)
            elif isinstance(v, (dt.datetime, dt.date)):
                v = to_serial(v)
            o.append(v)
        if not _s(o[I_PO]):
            continue
        o[I_PO] = pad_po(o[I_PO])
        for j in (I_PODD, I_CRD):
            raw = _s(o[j])
            o[j] = to_serial(o[j], month_first)
            if raw and o[j] == "":
                bad_dates += 1
        if re.search(r"\dE\+\d", _s(o[I_UPC]) + " " + _s(o[I_PP]), re.I):
            sci += 1
        rows.append(o)
    if not rows:
        raise ValueError("No PO lines found in this data.")
    warn = []
    if missing:
        warn.append("%d column(s) not found and left blank: %s%s" % (len(missing), ", ".join(missing[:4]), "..." if len(missing) > 4 else ""))
    if bad_dates:
        warn.append("%d date value(s) could not be read" % bad_dates)
    if sci:
        warn.append("%d line(s) have UPC or Pack Plan in scientific format (E+). Format those Excel columns as Text and upload again" % sci)
    return rows, warn


def parse_text(text):
    """Pasted Excel cells (tab separated, quoted cells may hold line breaks)."""
    return list(csv.reader(io.StringIO(text), delimiter="\t", quotechar='"'))


def read_excel(file_bytes):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
    ws = wb["PO Lines"] if "PO Lines" in wb.sheetnames else wb.worksheets[0]
    return [list(r) for r in ws.iter_rows(values_only=True)]


# ---------- storage ----------
def pack(rows):
    payload = {"rows": rows, "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    return gzip.compress(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)


def unpack(blob):
    d = json.loads(gzip.decompress(blob).decode("utf-8"))
    return d.get("rows", []), d.get("updated", "")


class LocalStore:
    kind = "server file (lost when the app restarts)"
    persistent = False

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        return self.path.read_bytes() if self.path.exists() else None

    def save(self, blob, message=""):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(blob)


class GitHubStore:
    """Keeps the data file in a PRIVATE GitHub repository, using a token that only the app owner knows."""
    persistent = True

    def __init__(self, token, repo, path="po_lines.json.gz", branch="main", api="https://api.github.com"):
        self.token, self.repo, self.path, self.branch, self.api = token, repo, path, branch, api.rstrip("/")
        self.kind = "private GitHub repo " + repo

    def _url(self):
        return "%s/repos/%s/contents/%s" % (self.api, self.repo, self.path)

    def _h(self, raw=False):
        return {"Authorization": "Bearer " + self.token, "X-GitHub-Api-Version": "2022-11-28",
                "Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json"}

    def _fail(self, r, what):
        hint = {401: "token rejected", 403: "token has no write access to this repo", 404: "repo, branch or token access not found"}.get(r.status_code, "")
        raise RuntimeError("GitHub %s failed (HTTP %d%s)" % (what, r.status_code, ", " + hint if hint else ""))

    def load(self):
        r = requests.get(self._url(), params={"ref": self.branch}, headers=self._h(raw=True), timeout=30)
        if r.status_code == 404:
            return None
        if r.status_code != 200:
            self._fail(r, "read")
        return r.content

    def save(self, blob, message="Update PO Lines data"):
        sha = None
        r = requests.get(self._url(), params={"ref": self.branch}, headers=self._h(), timeout=30)
        if r.status_code == 200:
            sha = r.json().get("sha")
        elif r.status_code != 404:
            self._fail(r, "read")
        body = {"message": message, "content": base64.b64encode(blob).decode(), "branch": self.branch}
        if sha:
            body["sha"] = sha
        r = requests.put(self._url(), headers=self._h(), json=body, timeout=60)
        if r.status_code not in (200, 201):
            self._fail(r, "write")
