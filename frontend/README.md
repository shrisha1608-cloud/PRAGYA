# PRAGYA Phase 8 Frontend

Premium government product frontend for PRAGYA.

## Run

```powershell
npm install
npm run dev
```

Open http://127.0.0.1:5173

## Backend

Set `VITE_API_BASE_URL` in `.env` to the FastAPI base URL. The Ask PRAGYA page calls `/ask` and displays an explicit error state when the API is unavailable (it does not silently fall back to canned demo evidence).
