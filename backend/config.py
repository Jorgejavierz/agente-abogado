from dotenv import load_dotenv
load_dotenv()

import os
from openai import OpenAI
from backend.db import MemoriaDB

# ============================================================
# LLM (Groq / DeepSeek / cualquier API compatible con OpenAI)
# ============================================================

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise ValueError(
        "Falta OPENAI_API_KEY. Configurala en .env o en Render (Environment)."
    )

OPENAI_BASE_URL = os.getenv(
    "OPENAI_BASE_URL",
    "https://api.groq.com/openai/v1"
)

MODEL_NAME = os.getenv(
    "MODEL_NAME",
    "llama-3.3-70b-versatile"
)

llm_client = OpenAI(
    api_key=OPENAI_API_KEY,
    base_url=OPENAI_BASE_URL,
)

# ============================================================
# FAISS (por ahora lo dejamos; después lo hacemos embebido)
# ============================================================

FAISS_SERVER = os.getenv("FAISS_URL", "http://127.0.0.1:8081")

# ============================================================
# SAIJ (sin key hardcodeada)
# ============================================================

SAIJ_API_KEY = os.getenv("SAIJ_API_KEY", "")

# ============================================================
# Base de datos
# ============================================================

DB_PATH = os.getenv("DB_PATH", "memoria_agente.db")
db = MemoriaDB(DB_PATH)

# ============================================================
# OCR
# ============================================================

TESSERACT_PATH = os.getenv(
    "TESSERACT_PATH",
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)