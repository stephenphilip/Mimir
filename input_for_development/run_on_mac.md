# Running Mimir on macOS (External SSD & Custom Storage Guide)

This guide provides complete instructions for running Mimir on **macOS**, specifically configured to store all **LLM models, Python packages, Node modules, databases, and artifacts on an External SSD** to save internal Mac storage.

---

## Prerequisites

Ensure the following are installed on your Mac:
1. **Python 3.9+** (`python3 --version`)
2. **Node.js 18+ & npm** (`node -v` and `npm -v`)
3. **Git**
4. **Ollama CLI** (Download once from [ollama.com/download/mac](https://ollama.com/download/mac) or run `brew install ollama`)

---

## Step-by-Step Setup (100% External SSD Storage)

### Step 1: Place the Repository on the External SSD
Clone or move the `Mimir` repository folder directly onto your external SSD:

```bash
# Example path: /Volumes/MySSD/Mimir
cd /Volumes/MySSD
git clone https://github.com/stephenphilip/Mimir.git
cd Mimir
```

When Mimir lives on your external SSD:
- Python virtual environment (`venv/`) will be created on the SSD.
- Node modules (`frontend/node_modules/`) will be installed on the SSD.
- SQLite databases & generated artifacts (`backend/data/` and `artifacts/`) will save to the SSD.

---

### Step 2: Configure Environment Variables (`mimir.env`)
Create a `mimir.env` file in the root of the project on your SSD:

```bash
cp mimir.env.example mimir.env
```

Open `mimir.env` and set the following paths to direct all multi-GB AI models and package caches to the external SSD:

```env
# Forces Ollama to store all downloaded AI models on the external SSD
OLLAMA_MODELS=/Volumes/MySSD/Mimir/ollama_models

# Directs pip package download cache to the external SSD
PIP_CACHE_DIR=/Volumes/MySSD/Mimir/.pip_cache
```

*(Replace `/Volumes/MySSD/Mimir` with the actual mount path of your external drive).*

---

### Step 3: Initialize Virtual Environment & Install Backend Dependencies

Run the following commands inside the project directory on your external SSD:

```bash
cd /Volumes/MySSD/Mimir

# Create Python virtual environment on the SSD
python3 -m venv venv

# Activate virtual environment
source venv/bin/activate

# Install backend dependencies
pip install -r backend/requirements.txt
```

---

### Step 4: Launch the Platform

Run the platform launcher:

```bash
python3 run_platform.py
```

### What `run_platform.py` Handles Automatically:
1. Reads `mimir.env` and sets `OLLAMA_MODELS` and `PIP_CACHE_DIR`.
2. Starts `ollama serve` pointing to your external SSD model folder.
3. Automatically runs `npm install` inside `frontend/` (if `node_modules` is not yet installed).
4. Launches **FastAPI Backend** on `http://localhost:8000`.
5. Launches **Vite Frontend** on `http://localhost:5173`.

---

## Accessing the Application

Once launched, open your web browser:
- **Web Interface**: `http://localhost:5173`
- **API Documentation**: `http://localhost:8000/docs`

To stop both backend and frontend servers, press `Ctrl + C` in the terminal.
