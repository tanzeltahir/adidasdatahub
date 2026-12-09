# Adidas A&G Master Data Hub

Interactive PO Report (A&G - AQL Outbound - Other Acc.) built from the **PO Lines** data.

Designed & Developed by **Tanzeel Tahir**, Adidas Certified Factory Auditor (CFA).

## Who can do what

| | Everyone with the link | Admin (password) |
|---|---|---|
| Search a PO and read the PO Report | yes | yes |
| See the PO Lines grid | no | yes (read only) |
| Upload, paste, replace or delete data | **no** | **yes** |

The admin logs in from the sidebar (arrow at the top left). The password and the GitHub token live in
Streamlit **Secrets**, never in this repository, so this code repository can stay public.

## One-time setup

1. **Private data repo.** On GitHub create a new **private** repository, e.g. `ag-master-data`, with "Add a README" ticked.
   The published data is stored there as one file (`po_lines.json.gz`). Nobody sees it unless you invite them.
2. **Token.** GitHub > Settings > Developer settings > Personal access tokens > Fine-grained tokens > Generate.
   Repository access: *Only select repositories* > `ag-master-data`. Permissions > Repository permissions > **Contents: Read and write**.
3. **Deploy.** https://share.streamlit.io > New app > this repository, branch `main`, main file `app.py`.
4. **Secrets.** App > Settings > Secrets, paste (see `.streamlit/secrets.toml.example`):

   ```toml
   ADMIN_PASSWORD = "your-password"
   GITHUB_TOKEN   = "github_pat_..."
   DATA_REPO      = "your-github-name/ag-master-data"
   ```
5. Open the app, log in as admin, upload the Excel (sheet `PO Lines`) or paste the sheet, tick the confirmation and press
   **Publish new data**. Everyone now sees the new data. Old data is replaced completely.

Keep UPC and Pack Plan columns formatted as Text in Excel, otherwise they turn into `4.07E+12`.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```
Create `.streamlit/secrets.toml` from the example for the admin login. Without GitHub secrets the data is kept in
`data/po_lines.json.gz` on your computer.

## Files

| File | Purpose |
|---|---|
| `app.py` | Streamlit app, admin login and panel |
| `hub_data.py` | Reads and checks the PO Lines data, saves it locally or to the private GitHub repo |
| `templates/report.html` | The whole report (HTML, CSS, JS, fonts, icons) |
