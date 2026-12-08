# JuruIF — AI-Powered Academic Information Chatbot

**JuruIF** is a web-based academic and administrative information chatbot for Informatics Engineering students at **UIN Sunan Gunung Djati Bandung**.

This repository contains the **Guest & Student** application powered by **IndoBERT** intent classification, a **FastAPI** backend, **PostgreSQL**, and a **Next.js** frontend.

---

## Features

- **Guest Mode:** Ask academic and administrative questions immediately without creating an account (local browser session).
- **Student Mode:** Register and log in using NIM to persist and manage chat history across sessions.
- **IndoBERT Intent Classification:** Classifies Indonesian academic queries with confidence scoring and out-of-scope (OOS) fallback handling.

---

## Project Structure

```text
JuruIF/
├── data/          # Paired YAML intent & answer datasets + processed splits
├── db/            # PostgreSQL schema migrations (001_initial_schema.sql)
├── ml/            # Decoupled IndoBERT training, evaluation & inference service
├── backend/       # FastAPI Core Backend API + DB init & dataset seeding scripts
├── frontend/      # Next.js (TypeScript + Tailwind CSS) Guest & Student chat UI
└── README.md      # Setup and running instructions
```

---

## Prerequisites

- **Python 3.12**
- **Node.js 20+** and **npm**
- **PostgreSQL 15+** (running locally or accessible via connection URL)
- *(Optional)* NVIDIA GPU with CUDA for faster IndoBERT training (CPU works as well, though training will be slower)

---

## Step-by-Step Setup & Running Guide

### 1. Clone the Repository & Create Python Environment

```bash
git clone <your-github-repo-url>
cd JuruIF
```

Create and activate a Python 3.12 virtual environment:

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

Install Python dependencies for both the backend and ML service:

```bash
pip install -r backend/requirements.txt
pip install -r ml/requirements.txt
```

---

### 2. Setup PostgreSQL Database (`db/`)

1. Create a PostgreSQL database named `juruif` (for example, using `psql` or pgAdmin):
   ```sql
   CREATE DATABASE juruif;
   ```

2. Create `backend/.env` from the template:
   ```bash
   cp backend/.env.example backend/.env
   ```
   *(On Windows PowerShell: `Copy-Item backend\.env.example backend\.env`)*

3. Edit `backend/.env` and set your real local values:
   - `DATABASE_URL` — your PostgreSQL connection string (e.g. `postgresql://postgres:yourpassword@localhost:5432/juruif`)
   - `JWT_SECRET` — a strong random 64-character hex string
   - `INTERNAL_ML_API_KEY` — a strong random secret (must match `ml/.env`)

4. Apply the SQL schema migration (`db/migrations/001_initial_schema.sql`):
   ```bash
   python -m backend.scripts.init_db
   ```

5. Seed the intents and question variations from `data/` into PostgreSQL:
   ```bash
   python -m backend.scripts.seed_dataset --apply
   ```

---

### 3. Prepare Dataset, Train Model & Run ML Service (`ml/`)

Because trained model weights (`ml/artifacts/`) are excluded from Git, train and activate the IndoBERT model locally on first setup.

1. Create `ml/.env` from the template:
   ```bash
   cp ml/.env.example ml/.env
   ```
   *(On Windows PowerShell: `Copy-Item ml\.env.example ml\.env`)*

2. Edit `ml/.env` so `INTERNAL_ML_API_KEY` **exactly matches** the `INTERNAL_ML_API_KEY` in `backend/.env`.

3. *(Optional)* Regenerate deterministic train/val/test splits into `data/processed/`:
   ```bash
   python -m ml.prepare_dataset
   ```

4. Train the IndoBERT model (`indobenchmark/indobert-base-p1`) and activate the checkpoint:
   ```bash
   python -m ml.trainer --activate
   ```
   > **Note:** On the first run, Hugging Face will download `indobenchmark/indobert-base-p1`. The trained checkpoint is saved to `ml/artifacts/` and set as active in `ml/artifacts/active_model.json`.

5. Start the ML microservice (Terminal 1):
   ```bash
   uvicorn ml.app:app --host 127.0.0.1 --port 8001
   ```
   Verify it is running at `http://127.0.0.1:8001/internal/v1/health`.

---

### 4. Run the Core Backend API (`backend/`)

Open **Terminal 2** (with `.venv` activated) and start FastAPI:

```bash
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify it is running at `http://127.0.0.1:8000/api/v1/health`.

---

### 5. Run the Frontend Web App (`frontend/`)

Open **Terminal 3**:

1. Create `frontend/.env.local` from the template:
   ```bash
   cp frontend/.env.example frontend/.env.local
   ```
   *(On Windows PowerShell: `Copy-Item frontend\.env.example frontend\.env.local`)*

2. Install Node.js dependencies and start the development server:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

3. Open **[http://localhost:3000](http://localhost:3000)** in your browser.
   - Start chatting immediately as a **Guest**, or
   - Click **Login / Register** to sign up with a Student NIM and save your chat history.

---

## Troubleshooting

- **`503` / ML Service Unavailable:** Ensure the ML service is running on port `8001`, that you ran `python -m ml.trainer --activate`, and that `INTERNAL_ML_API_KEY` matches in both `backend/.env` and `ml/.env`.
- **Database Connection Error:** Verify PostgreSQL is running and `DATABASE_URL` in `backend/.env` uses the correct username, password, port, and database name (`juruif`).
- **Out of GPU Memory during Training:** Lower `TRAIN_BATCH_SIZE` or set `USE_FP16=true` in `ml/.env`.
