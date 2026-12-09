"""Adidas A&G Master Data Hub (Streamlit).

Everyone who opens the app sees the PO Report only.
The owner logs in from the sidebar with the admin password and publishes, replaces or deletes the PO Lines data.

Settings live in Streamlit "Secrets" (never in the repository):
    ADMIN_PASSWORD = "..."                 admin login (admin is switched off when this is missing)
    GITHUB_TOKEN   = "github_pat_..."      token with Contents read/write on the data repo only
    DATA_REPO      = "owner/private-data-repo"
    DATA_PATH      = "po_lines.json.gz"    optional
    DATA_BRANCH    = "main"                optional
Without GITHUB_TOKEN and DATA_REPO the data is kept in a local file (fine for testing, lost on restart).
"""
import base64
import datetime as dt
import gzip
import hmac
import json
import os
import re
import time
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

import hub_data as hd

ROOT = Path(__file__).parent
TEMPLATE = ROOT / "templates" / "report.html"

st.set_page_config(page_title="Adidas A&G Master Data Hub", page_icon=str(ROOT / "logo.png"), layout="wide",
                   initial_sidebar_state="collapsed")
st.markdown(
    """<style>
    header[data-testid="stHeader"]{background:transparent}
    .block-container{padding:0.4rem 0.6rem 0 0.6rem;max-width:100%}
    footer{visibility:hidden}
    </style>""",
    unsafe_allow_html=True,
)


def secret(name, default=""):
    try:
        return str(st.secrets.get(name, default) or default)
    except Exception:  # no secrets file at all
        return default


@st.cache_resource
def get_store():
    token, repo = secret("GITHUB_TOKEN"), secret("DATA_REPO")
    if token and repo:
        return hd.GitHubStore(token, repo, secret("DATA_PATH", "po_lines.json.gz"), secret("DATA_BRANCH", "main"),
                              os.environ.get("GITHUB_API_URL", "https://api.github.com"))
    return hd.LocalStore(ROOT / "data" / "po_lines.json.gz")


@st.cache_data(ttl=120, show_spinner="Loading data...")
def load_published():
    blob = get_store().load()
    if not blob:
        return [], ""
    return hd.unpack(blob)


@st.cache_data(show_spinner="Reading file...")
def parse_upload(file_bytes: bytes):
    return hd.normalise_table(hd.read_excel(file_bytes))


@st.cache_data(show_spinner="Checking pasted data...")
def parse_pasted(text: str):
    return hd.normalise_table(hd.parse_text(text))


@st.cache_data(show_spinner=False, max_entries=4)
def build_html(rows_json: str, label: str, mode: str) -> str:
    """mode: viewer (report only), admin (report + read-only PO Lines grid), download (stand-alone file)."""
    seed = base64.b64encode(gzip.compress(rows_json.encode("utf-8"), 6)).decode()
    label = re.sub(r"[^A-Za-z0-9 .:_-]", "", label)
    html = TEMPLATE.read_text(encoding="utf-8")
    return (html.replace("__SEED__", seed).replace("__SEED_NAME__", label)
            .replace("__HOST__", "false" if mode == "download" else "true")
            .replace("__VIEW__", "true" if mode == "viewer" else "false"))


def pretty(updated):
    try:
        d = dt.datetime.fromisoformat(updated).astimezone()
        return d.strftime("%d %b %Y %H:%M")
    except Exception:
        return ""


# ---------------- admin ----------------
ADMIN_PW = secret("ADMIN_PASSWORD")
ss = st.session_state
ss.setdefault("admin", False)
ss.setdefault("fails", 0)


def login_box():
    with st.sidebar:
        st.markdown("**Admin**")
        if ss.fails >= 5:
            st.error("Too many wrong attempts. Reload the page to try again.")
            return
        with st.form("login", clear_on_submit=True):
            pw = st.text_input("Password", type="password", label_visibility="collapsed", placeholder="Admin password")
            if st.form_submit_button("Log in"):
                if hmac.compare_digest(pw.encode(), ADMIN_PW.encode()):
                    ss.admin, ss.fails = True, 0
                    st.rerun()
                else:
                    ss.fails += 1
                    time.sleep(1.2)
                    st.error("Wrong password.")


def publish(rows, note):
    store = get_store()
    store.save(hd.pack(rows), note)
    load_published.clear()
    build_html.clear()


def admin_panel(rows, updated):
    store = get_store()
    with st.sidebar:
        st.markdown("**Admin panel**")
        if st.button("Log out"):
            ss.admin = False
            st.rerun()
        pos = len({r[hd.I_PO] for r in rows})
        st.info("Published now: **%s lines, %s POs**%s" % (f"{len(rows):,}", f"{pos:,}", (", " + pretty(updated)) if updated else ""))
        if not store.persistent:
            st.warning("Permanent storage is not set up (GITHUB_TOKEN / DATA_REPO secrets). "
                       "Data is kept in a local file and is lost when the app restarts.")
        st.markdown("**Replace data**")
        up = st.file_uploader("Excel file (sheet 'PO Lines')", type=["xlsx", "xlsm"], key="up")
        with st.expander("Or paste from Excel"):
            pasted = st.text_area("Paste", height=90, label_visibility="collapsed",
                                  placeholder="Copy the PO Lines sheet (header row included) and paste here")
        parsed, err = None, ""
        try:
            if up is not None:
                parsed = (parse_upload(up.getvalue()), up.name)
            elif pasted.strip():
                parsed = (parse_pasted(pasted), "pasted data")
        except Exception as e:  # noqa: BLE001
            err = str(e)
        if err:
            st.error(err)
        if parsed:
            (new_rows, warns), src = parsed
            st.success("Ready: %s lines, %s POs from %s" % (f"{len(new_rows):,}", f"{len({r[hd.I_PO] for r in new_rows}):,}", src))
            for w in warns:
                st.warning(w)
            ok = st.checkbox("I understand this DELETES all old data and replaces it", key="ok_replace")
            if st.button("Publish new data", type="primary", disabled=not ok):
                try:
                    publish(new_rows, "Replace PO Lines data (%d lines)" % len(new_rows))
                    st.toast("Published. Old data replaced.")
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(str(e))
        st.divider()
        if rows:
            ok2 = st.checkbox("Delete all published data", key="ok_delete")
            if st.button("Delete all data", disabled=not ok2):
                try:
                    publish([], "Delete all PO Lines data")
                    st.toast("All data deleted.")
                    st.rerun()
                except Exception as e:  # noqa: BLE001
                    st.error(str(e))
            st.download_button("Download report as one HTML file", build_html(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), "published data", "download"),
                               file_name="Adidas_AG_Master_Data_Hub.html", mime="text/html")


# ---------------- page ----------------
try:
    rows, updated = load_published()
except Exception as e:  # noqa: BLE001
    rows, updated = [], ""
    st.error("Could not load the data: %s" % e)

if ADMIN_PW:
    if ss.admin:
        admin_panel(rows, updated)
    else:
        login_box()

label = "published " + pretty(updated) if updated else "no data yet"
html = build_html(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), label, "admin" if ss.admin else "viewer")
if hasattr(st, "iframe"):  # newer Streamlit
    st.iframe(html, height=1500)
else:
    components.html(html, height=1500, scrolling=True)
