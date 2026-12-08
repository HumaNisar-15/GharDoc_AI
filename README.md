# GharDoc AI — corrected Streamlit release

This is the supplied upgraded **Python + Streamlit** application, corrected in place. The logo, robot, royal-purple/lavender appearance, hamburger menu, bottom navigation and four coloured Quick Tools retain the upgraded design. No replacement React application is included.

## Windows setup and launch

1. Install **Python 3.11 or 3.12 (64-bit)** from https://www.python.org/downloads/ and select **Add Python to PATH**. Tests here ran on Linux/Python 3.13; actual Windows execution was not available.
2. Extract this ZIP into a writable folder, for example `C:\GharDoc_AI`. Open PowerShell in that folder.
3. Run:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```
   If PowerShell prevents activation, use Command Prompt with `.venv\Scripts\activate.bat`, or run `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` directly.
4. In Google AI Studio → **API keys**, create/use your own Gemini key. Create `.streamlit\secrets.toml` locally:
   ```toml
   GEMINI_API_KEY = "YOUR_OWN_KEY"
   ```
   Never share or commit that file. `GEMINI_API_KEY` can also be a private environment variable. Optional `GEMINI_MODEL` selects the primary model; default `gemini-2.5-flash`, fallback `gemini-2.5-flash-lite`. Availability/quota must be checked against your Google account.
5. Launch from the extracted project folder:
   ```powershell
   streamlit run app.py
   ```
   Open http://localhost:8501. Stop with Ctrl+C. Without activation: `.\.venv\Scripts\python.exe -m streamlit run app.py`.

**Exact launch command: `streamlit run app.py`**

## Accounts, reports and privacy

- Guest photo diagnosis does not require signup. Guests can download PDFs; photos/results remain in server session memory and can be lost after refresh/disconnection.
- Signup/login is optional. After diagnosis, a signed-in user can choose **Save report to my account**. Diagnosis does not automatically write photos to disk.
- SQLite initializes its tables automatically at `data/ghardoc.db`. Account-owned reports survive refresh, logout and subsequent login **on this same retained installation**. Refresh requires signing in again; browser sessions are not persisted.
- Saved photos are in `data/uploads`; report JSON, thumbnails and feedback are in SQLite. PDFs regenerate from the stored report rather than being separately stored. Clear history deletes the user's report/feedback rows and saved photos. Operator backups are not erased by this action.
- Passwords and recovery codes use salted PBKDF2-HMAC-SHA256, 260,000 iterations. A recovery code is shown after signup and retained on that screen until logout/login; save it privately. Successful recovery atomically consumes it. There is no email-based recovery service.
- Local database access is owner-scoped by the authenticated server session. Operators with disk access can read account profiles/photos/reports. Files are **not encrypted at rest**. Use disk encryption, restricted OS permissions, TLS for hosting, and a trusted operator.
- Photos and notes are sent to **Google Gemini**, subject to Google's API terms/retention. This project does not promise that Google retains no data.
- **Permanent cloud storage is not implemented.** Streamlit Community Cloud disks may be erased by reboot/redeployment, including accounts and history. Use a persistent disk on a single-instance host for this SQLite edition. Do not describe Community Cloud storage as permanent, or deploy multiple independent replicas with separate local databases.
- Optional operator environment settings: `GHARDOC_DB_PATH` (full SQLite path) and `GHARDOC_UPLOAD_DIR` (photo directory). Keep both outside publicly served folders. Stop the application before backing up the database and photo folder together. To retain existing users, keep the existing database and uploads in these paths; no existing user database was supplied in the ZIP.

## Diagnosis and language behavior

Available AI observations, causes, urgency, repair steps, safety notes and questions are no longer cut off by small list limits. Gemini output token limit is increased; token-truncated/invalid JSON responses are retried or reported as an error. User uploads/notes remain available on errors. This cannot guarantee that a provider supplies every section; missing content is not fabricated. Safety rules are conservative visual triage, not certified engineering advice.

English, Roman Urdu and Urdu interface/catalogue summaries are provided; official names/units are preserved. A saved diagnosis and its PDF use the **original analysis language**, rather than translating or relabelling an old AI narrative into a different language. Run another diagnosis to get a report in another language. Bundled static DejaVu/Noto fonts include family mappings; Urdu wraps in logical order, shapes each line, uses RTL alignment and Latin fallback. No Windows fontconfig installation is required. Internet access is used for the original interface fonts/icons and Gemini; PDF fonts are local.

## Products and prices

See `CATALOGUE_AUDIT.md` for all 10 products and PDF page evidence. Original upgraded `data/rates.csv` is byte-for-byte preserved: 18 Lahore entries; R01/R02/R03 retain their supplied verified status, and other entries remain unverified. These statuses are **inherited from the supplied project, not independently market-verified**. Original numeric rates also match the original archive.

Confirmed subtotals exclude unverified entries. Missing prices, missing quantities and unknown additional costs remain separate; an incomplete subtotal is not the full cost. Area is never used as linear feet, jobs, days or rooms. Original job rates may already include materials: avoid adding another material charge until a contractor confirms scope. Product prices stay in `data/product_prices.csv`; none were supplied as verified prices. A verified price must match the calculated pack size.

Quantity uses only documented pack/coverage evidence, rounds packs up, never multiplies complete-system coverage by arbitrary coat count, and never invents kg/L conversion. Conflicting/missing coverage is explicitly unavailable, not a placeholder.

## Tests

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

46 tests passed in the final Linux run. `TEST_REPORT.md` distinguishes executed tests from live-provider and Windows limitations. Test fixtures and mocked Gemini responses are used **only by tests**; the application has no fake diagnosis fallback. The test dependencies are separate from runtime requirements.
