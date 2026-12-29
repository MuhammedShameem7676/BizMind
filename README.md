# BizMind AI — Universal Business Intelligence Platform

BizMind AI is a full-stack, AI-powered Business Intelligence platform built for MSMEs. It accepts unfamiliar CSV, XLSX, and XLS files (including multi-sheet workbooks) from any industry—without requiring users to redesign spreadsheets—and turns them into verified financial metrics, ML forecasts, anomaly alerts, customer segments, inventory recommendations, and grounded conversational analytics.

## Architecture

- **Frontend (`frontend/`)**: Next.js 15 App Router, React 19, TypeScript, Tailwind CSS v4, Recharts, Lucide React, Framer Motion.
- **Backend (`backend/`)**: Python 3.12 FastAPI, Pandas, NumPy, SQLAlchemy, Alembic, PostgreSQL (with automatic SQLite dev fallback), Pandera validation, Scikit-learn, Statsmodels, XGBoost, ReportLab (PDF), OpenPyXL (Excel).
- **AI Layer (`backend/app/ai/`)**: Real multi-provider abstraction supporting **Google Gemini (`google-genai`, primary default)**, **OpenAI**, and **Groq**, with tool/function calling over 11 deterministic Python analytical tools.
- **Zero Fabrication Rule**: All financial calculations, forecasts, RFM segmentation, reorder points, and anomalies are computed deterministically in Python. When no LLM API key is configured, BizMind remains fully functional in transparent Deterministic Analytical Mode.

## Quick Start (Local Development)

### 1. Environment Configuration
Copy `.env.example` to `.env` and optionally add your AI provider key(s) (`GEMINI_API_KEY`, `OPENAI_API_KEY`, or `GROQ_API_KEY`). API keys are **never** exposed to the frontend.

### 2. Backend (FastAPI + ML Engine)
```powershell
cd backend
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000
```
API docs: `http://localhost:8000/docs`

### 3. Frontend (Next.js)
```powershell
cd frontend
npm run dev
```
App URL: `http://localhost:3000`

### 4. Demonstration Mode
Click **"Try Live Demo"** on the login page to launch a sandboxed demo account with 4 synthetic businesses (each with completely different column names & sheet structures):
1. **FreshMart Supermarket** (Retail POS + Warehouse Stock + Expenses)
2. **SpiceRoute Bistro** (Restaurant Orders + Ingredients/Wastage + Expenses)
3. **LoomCraft Textiles** (Apparel Invoices + Size/Color Variants + Stock)
4. **PrecisionParts Mfg** (Production Batches + Scrap/Shift Hours + Raw Materials)

*All demo datasets are explicitly labeled as synthetic.*

## Docker Compose (PostgreSQL Production Stack)
```bash
docker compose up --build
```
Starts PostgreSQL 16, FastAPI backend (with `DATABASE_URL` pointing to Postgres), and Next.js frontend.

## Testing
```powershell
cd backend
.\.venv\Scripts\pytest -v
```
Tests cover authentication, strict multi-business user isolation, CSV/Excel ingestion with unfamiliar headers, missing data & duplicate detection, mapping confirmation & memory, dynamic industry modules, ML forecasting (chronological split + WAPE/RMSE), anomaly detection, RFM segmentation, inventory ROP formulas, What-If simulator, AI provider fallback, and PDF/Excel report exports.

## Security & Reliability Highlights
- Immutable raw file storage with SHA-256 checksums; analysis runs on processed copies.
- Backend-only encrypted AI provider API keys (`Fernet`); masked keys only in API responses.
- Strict user-level business isolation enforced on every endpoint.
- No raw spreadsheets sent to third-party LLM providers—only aggregated tool results.
- Forecasts use chronological train/test splits and WAPE instead of fragile MAPE on zeros.
- Statistical anomalies are explicitly flagged as patterns for investigation, never fraud.
