# GharDoc AI – December 8, 2026 update

## Changes in this package
- Updated Gemini model preference list to four current multimodal model IDs documented by Google: `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemini-3.6-flash`, and `gemini-3.1-flash-lite`.
- Added `GEMINI_MODELS` comma-separated environment override; legacy `GEMINI_MODEL` remains supported.
- Improved provider error classification: invalid credentials stop immediately; missing model IDs move to the next model; transient server/network failures get bounded retries; quota errors do not cause repeated hammering of the same model.
- Added regression tests for model-not-found fallback, invalid-key stop, and transient retry/fallback.

## Verification performed for this update
- Python syntax compilation: all 20 Python files passed.
- Full pytest suite could not be executed in this environment because required packages (including Streamlit and arabic-reshaper) are not installed and network access prevented installing `requirements.txt`.
- Therefore, the previous release report's 46 passing tests are historical results for the supplied release, not a new test result for this modified package.
- Actual Windows 11 launch and live Gemini calls are not verified here.

## Important credential safety
A Gemini key previously pasted into chat must be treated as exposed. Revoke it in Google AI Studio and create a new key. Do not send the new key in chat or place it in the ZIP. Put it only in `.streamlit/secrets.toml` on your own computer:
```toml
GEMINI_API_KEY = "YOUR_NEW_PRIVATE_KEY"
```
If `GEMINI_API_KEY` is set as a Windows environment variable, it takes precedence over Streamlit secrets.

## Windows quick start
1. Install Python 3.11 or 3.12.
2. Extract this ZIP.
3. Open PowerShell in the `GharDoc_AI` folder.
4. Run:
   `py -3.12 -m venv .venv`
   `.\.venv\Scripts\Activate.ps1`
   `python -m pip install -r requirements.txt`
5. Create `.streamlit\secrets.toml` and add your new private key.
6. Run `streamlit run app.py`.

## Remaining checks
On the Windows laptop, run `python -m pytest tests -q`, then start the app and test one real wall-photo diagnosis and one two-photo tracker comparison in each of English, Roman Urdu, and Urdu. Model availability and quota depend on the user's Google AI Studio project; a fallback list cannot repair an invalid key or exhausted project-wide quota.
