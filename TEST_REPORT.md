# GharDoc AI release test report

Date: 6 December 2026. Corrected the supplied upgraded project; did not create a different application.

## Executed automated tests

Command: `python -m pytest tests -q`

**Final result: 46 passed, 0 failed** (Linux, Python 3.13; Streamlit 1.52.2; google-genai 1.75.0; Pillow 12.3.0; pandas 3.0.3; ReportLab 4.5.1; arabic-reshaper 3.0.1; python-bidi 0.6.12).

- Guest diagnosis without signup using a deterministic test-only provider response; no database writes for guests.
- Signup, login, explicit optional report saving, database read-back in a fresh Streamlit session, logout and subsequent login.
- Two-user private history and rejection of cross-user feedback.
- Profile update, password change, salted hashes, one-time recovery and concurrent code-consumption protection.
- Clearing history removes saved photo files and cascading feedback records.
- Gemini error retains photo/note; token truncation retries; all supplied list entries survive normalization; string `false` cannot enable DIY.
- Exact Lahore R01 subtotal: Rs 2,000–8,000 for 100 sq ft; R07 excluded. Missing city/product prices, unit separation, deduplication and invalid areas.
- All 10 product records; ambiguous coverage is blocked, PU Flex 15 kg label, Thermoshield density-derived estimate, no unsupported coat multiplication, wrong-pack verified price rejected, unsafe generic product matches excluded.
- All navigation screens and language switches through Streamlit AppTest.
- English/Roman Urdu/Urdu PDF bytes generated; product names retained; XML-sensitive user text escaped; font-family regular/bold/italic/bold-italic mappings tested without fontconfig; Urdu width-based wrapping/splitting tested.

## Executed browser checks

Chromium against the running Python + Streamlit application, not a substituted web page.

- **Real unconfigured guest flow:** actual file upload and description; missing-key message appears and uploaded photo/description remain.
- **Test-only mocked Gemini flow:** actual image uploads, guest diagnosis, signup, explicit report save to SQLite, browser refresh, login, saved history visible, logout/re-login, saved history visible again.
- Four Quick Tools: product quantity calculation; nonzero contractor quote checked against Rs 20–80 range; all 10 catalogue entries present; seasonal checkbox changes; two dated photos compared in tracker (provider response mocked).
- Actual English, Roman Urdu and Urdu PDF downloads. Required selected-language narrative and download filename checked, avoiding stale previous-language results.
- Input instruction hints hidden; text/password/textarea input still works. Normal keyboard behavior retained; no JavaScript input interception.
- Mobile 390×844 and desktop 1280×900 inspected. Original and corrected four-card positions, sizes, backgrounds and fonts matched. Original logo/robot bytes and upgraded rates file matched exactly. No document horizontal overflow observed in checked screens. No browser page errors in final full flow.

## PDF visual QA

Rendered all six pages (two per language) to images and inspected every page. Found a split Urdu recommendation, potential reversed Latin units/ranges, missing quantity heading, and a ReportLab optional style-property error while iterating. Fixed with keep-together recommendations, LTR embeddings inside RTL lines, separate quantity/cost sections, and guarded optional styling. Re-rendered and inspected the final pages: connected Urdu letters, right alignment, wrapped table text, intact official product names, and no overlapping or clipped content found in the reviewed samples. Urdu visual shaping is not tagged logical-text accessibility; PDF copy/paste order may differ.

Browser testing also found an invisible Streamlit header intercepting the original menu and logout widget cleanup timing; corrected the framework header interception (not the hamburger menu) and moved cleanup to a pre-render callback, then reran relevant flows.

## Not executed / genuine limitations

- **Live Gemini diagnosis and tracker: NOT VERIFIED.** No valid Gemini key was available and the secure key request was declined. Mocked-response tests do not prove live model availability, quota, accuracy, all-language compliance or output completeness. Set your own key and run one real photo diagnosis and tracker comparison in each language before submission.
- **Actual Windows execution: NOT VERIFIED.** Windows instructions are provided; PDFs now use bundled fonts instead of Linux fontconfig. Verify installation/launch on the submission PC.
- **Permanent online/cloud storage: NOT IMPLEMENTED.** SQLite persistence is tested on a retained local disk; Community Cloud restart/redeployment can erase accounts, photos and reports. No multi-device/multi-replica cloud guarantee.
- No existing user database/records were supplied. Current schema is retained, with no identity migration or automatic email recovery service.
- Product prices and verified non-Lahore rates were not supplied. Full cost totals cannot be claimed; source verification statuses are inherited, not independently market-verified.
- Catalogue discrepancies remain explicitly flagged; manufacturer clarification is needed for blocked products. Thermoshield and PU estimates remain qualified theoretical calculations.
- Interface text is translated; saved AI narratives retain original language. This release does not fabricate translations of previously generated diagnoses. Live AI output-language compliance requires live testing.
- SQLite and photos are not encrypted at rest. A trusted local operator, OS permissions, TLS for hosted access, backups and provider retention controls remain necessary. Public hosting penetration/load tests and automatic account throttling were not performed.

**Ready:** corrected source, assets/fonts/licenses, database initialization, product data, 46 passing tests and Windows setup instructions.

**Still needed:** configure a private Gemini key, verify live AI and the Windows submission PC, and use durable storage if hosting. This is a corrected code release, not a claim that every external/live capability is verified.
