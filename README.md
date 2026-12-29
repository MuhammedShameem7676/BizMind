# BizMind AI

**KLWIC Business Analytics Hackathon**  
Theme: Empowering MSMEs through Data-Driven Intelligence

## Basic Details

**Team Name:** insightX

**Team Members:**
- Fathima M J - Ilahia College of Engineering and Technology
- Ansal C M - Ilahia College of Engineering and Technology
- Muhammed Shameem - Ilahia College of Engineering and Technology

**Hosted Project Link (if available):** [Link]

## Project Description
BizMind AI is an AI-powered, universal Business Intelligence platform built for MSMEs. It accepts unfamiliar CSV, XLSX, and XLS files (including multi-sheet workbooks) without requiring spreadsheet redesign, and turns them into accurate financial metrics, ML forecasts, anomaly alerts, customer segments, Market Basket cross-sell recommendations, and plain-English AI insights.

## Problem Statement
MSMEs store valuable business records across messy Excel files, billing sheets, and POS exports—with different column names and structures across industries. Enterprise BI tools are costly and require technical data modeling, while pasting spreadsheets directly into chatbots risks hallucinated financial numbers and exposed business data.

## Proposed Solution
BizMind AI combines a **Universal Dataset Intelligence Engine** with a strict separation between deterministic math and AI reasoning. Python computes all financial metrics, forecasts, anomalies, RFM segments, inventory reorder points, and Market Basket rules—never inventing values—while real LLMs (Google Gemini primary, Groq/OpenAI optional) use backend tool calling to interpret columns, explain patterns in plain English, and suggest practical actions. When required data such as `Unit_Cost_INR` is missing, the platform transparently reports it instead of fabricating Gross Profit.

## Key Features
- **Universal Dataset Upload & Smart Column Mapping:** Supports multi-sheet CSV/XLSX/XLS files with immutable raw storage, data-quality checks, in-app cleaning, currency-suffix detection (`_INR`, `_USD`), confidence-scored mapping suggestions, cross-sheet lookups (`Product_Master`), and mapping memory.
- **Interactive AI Business Intelligence Command Centre:** Editorial overview with drill-downs, dataset switcher, dynamically generated filters, revenue/profit trends, waterfall breakdown, category & expense treemaps, Pareto chart, price-vs-volume scatter, and weekday sales heatmap.
- **"Products People Buy Together" (Market Basket Analysis):** Transaction-level association mining (Support, Confidence, Lift) with readable product-name resolution, interactive SVG network graph, Smart Store Suggestions for bundling/shelf placement, and AI-generated explanations.
- **ML Forecasting & Anomaly Detection:** Chronological train/test forecasting (7/30/60/90 days) evaluated with MAE, RMSE, and WAPE (avoiding data leakage), plus statistical anomaly alerts for unusual drops or spikes.
- **Customer Intelligence, Inventory & What-If Simulator:** RFM segmentation, churn indicators, reorder-point calculations, industry-adapted wastage/production views, interactive pricing/cost scenario sliders, AI Business Assistant, and downloadable PDF/Excel reports.

## Technical Details
- **Languages:** Python 3.12, TypeScript, SQL
- **Frameworks and Libraries:** Next.js 15 (App Router), React 19, Tailwind CSS v4, Recharts, Framer Motion, Lucide React, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2, Alembic, Pandas, NumPy, SciPy, Statsmodels, Scikit-learn, XGBoost, Pandera, OpenPyXL, xlrd, ReportLab, `google-genai`, `groq`, `openai`
- **Database and Tools:** PostgreSQL 16 (production / Docker Compose via `psycopg`), SQLite (local development fallback), Docker Compose, Fernet encryption, JWT auth, SlowAPI rate limiting, Pytest, Git

### System Architecture
```mermaid
flowchart LR
    U["MSME Owner (Browser)"] --> FE["Next.js 15 Frontend"]
    FE -->|REST API + JWT| BE["FastAPI Backend"]
    BE --> ING["Universal Ingestion & Mapping"]
    ING --> CLEAN["Validation, Cleaning & Cross-Sheet Resolver"]
    CLEAN --> DB[("PostgreSQL / SQLite + Raw Files")]
    DB --> ENG["Deterministic Analytics & ML Engine"]
    ENG --> CACHE["Versioned L1/L2 Cache"]
    CACHE --> FE
    ENG -->|Aggregated Tool Results| AI["AI Layer (Gemini / Groq / OpenAI)"]
    AI -->|Grounded Insights| FE
    ENG --> REP["PDF & Excel Reports"]
```

## Data Analytics and AI
- **Dataset:** Includes 4 built-in synthetic demo businesses (`FreshMart Supermarket`, `SpiceRoute Bistro`, `LoomCraft Textiles`, `PrecisionParts Mfg`) plus `sample_data/BizMind_Complete_Test_Dataset.xlsx` (synthetic multi-sheet test workbook). Also tested with multi-sheet Market Basket retail workbooks (`Transaction_Items`, `Transaction_Summary`, `Product_Master`) and large transaction datasets (`Online Retail.xlsx`, 541,909 rows).
- **Data Analysis:** Profiles sheets, types, nulls, duplicates, and date ranges; preserves immutable raw files (SHA-256); runs vectorized Pandas normalization, optional cleaning, cross-sheet joins for product names and unit costs, and transaction-level basket deduplication.
- **AI and Forecasting:** Evaluates forecasting models with chronological train/test splits using MAE, RMSE, and WAPE (avoiding fragile MAPE on zeros). Mines product associations using Support, Confidence, and Lift. Uses Gemini (default), Groq, or OpenAI via backend tool calling over aggregated results only, with deterministic fallback if no API key is configured. Verified with 16/16 passing `pytest` tests covering calculations, isolation, cross-sheet costs/discounts, and Market Basket math.
- **Insights and Recommendations:** Generates evidence-backed insights grounded in exact dataset metrics—such as highlighting `₹13,144.00` in Discounts Given (`1.4%` of gross) on Market Basket transactions, labeling missing-COGS profit honestly as `Operating Surplus (no COGS)`, flagging inventory reorder quantities, and recommending testable product bundles and shelf placements.

## Business Impact
BizMind AI helps MSMEs make faster, data-driven decisions without hiring analysts—identifying top products, discount/margin leaks, reorder needs, operational wastage, and cross-sell opportunities in **₹ (INR)**. With SQLite for lightweight local use, PostgreSQL 16 + Docker Compose for cloud deployment, multi-business data isolation, backend aggregation, and versioned L1/L2 caching, the platform is both immediately feasible for small businesses and scalable as a SaaS product.

## Installation and Setup

### Installation
```bash
git clone <your-repo-url>
cd <your-repo-folder>
cp .env.example backend/.env

# Backend setup
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd ..

# Frontend setup
cd frontend
npm install
cd ..
```

### Run
```bash
# Terminal 1: Start Backend (FastAPI)
cd backend
.venv\Scripts\uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2: Start Frontend (Next.js)
cd frontend
npm run dev
```

Open `http://localhost:3000` (API docs at `http://127.0.0.1:8000/docs`). Optionally add `GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENAI_API_KEY` in `backend/.env` to enable LLM features—do not commit secrets or API keys. Click **Try Live Demo** on the login page to explore the 4 synthetic businesses, or upload `sample_data/BizMind_Complete_Test_Dataset.xlsx`. For macOS/Linux, use `source .venv/bin/activate` and `uvicorn`. For PostgreSQL, run `docker compose up --build`.

## Screenshots

![Dashboard](screenshots/dashboard.png)
AI Business Intelligence Command Centre featuring editorial overview metrics, Primary Sales Dataset switcher, dynamic filters, revenue/profit trends, treemaps, Pareto chart, and weekday sales heatmap.

![Key Feature](screenshots/feature.png)
"Products People Buy Together" Market Basket Analysis with readable product names, interactive network graph, Support/Confidence/Lift cards, Smart Store Suggestions, and AI-powered insight.

## Project Demo
[Demo video link, if available.]

## Team Contributions
- Fathima M J: [Contribution]
- Ansal C M: [Contribution]
- Muhammed Shameem: [Contribution]

---
Built at the KLWIC Business Analytics Hackathon.
