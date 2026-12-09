# PRAGYA UI Screenshots

Place captured UI screenshots in this directory to display them in the root `README.md`.

## Recommended Captures (1440×900, PNG)

1. `01_home.png` — Public landing page (`/`)
2. `02_ask_pragya_verified.png` — Ask PRAGYA (`/workspace/ask`) showing verified claims, citation badges, and `Supported / Partial / Withheld` summary
3. `03_source_inspector.png` — Clickable Source Page Inspector Modal opened on a cited page
4. `04_multilingual_translation.png` — Hindi or Tamil query with Pass 2 `"Machine translation of the verified English claim"` label
5. `05_claim_validation.png` — Claim Validation (`/workspace/claims`) showing `CONTRADICTED` vs `SUPPORTED` detection
6. `06_evidence_library.png` — Evidence Library (`/workspace/evidence`) showing indexed documents and `"Demo document"` badge

## How to Capture Locally

1. Start the backend: `uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 1`
2. Start the frontend: `cd frontend && npm run dev`
3. Open `http://127.0.0.1:5173`, log in with a non-production test account, capture screenshots without real personal data, and save them here.
4. Uncomment or add image embeds in `README.md` (e.g., `![Ask PRAGYA](screenshots/02_ask_pragya_verified.png)`).
