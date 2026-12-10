from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = PROJECT_ROOT / "app"
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
STORAGE_ROOT = Path(os.getenv("NRV_STORAGE_ROOT", str(APP_ROOT / "storage"))).expanduser().resolve()
KB_ROOT = STORAGE_ROOT / "kb"
EXFOR_ENERGY_REL_TOL = 0.005
EXFOR_ENERGY_ABS_TOL_MEV = 0.025
ARTICLES_ROOT = STORAGE_ROOT / "articles"

EXFOR_BASE_URL = os.getenv("EXFOR_BASE_URL", "https://nds.iaea.org/exfor").rstrip("/")
EXFOR_TIMEOUT = float(os.getenv("EXFOR_TIMEOUT", "35"))
EXFOR_MAX_DOWNLOADS = int(os.getenv("EXFOR_MAX_DOWNLOADS", "4"))

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:9b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "300"))
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "16384"))
ARTICLE_MAX_CHARS = int(os.getenv("ARTICLE_MAX_CHARS", "48000"))
ARTICLE_LLM_NUM_CTX = int(os.getenv("ARTICLE_LLM_NUM_CTX", "4096"))
ARTICLE_LLM_NUM_PREDICT = int(os.getenv("ARTICLE_LLM_NUM_PREDICT", "900"))
ARTICLE_LLM_MAX_RETRIES = int(os.getenv("ARTICLE_LLM_MAX_RETRIES", "0"))
ARTICLE_LLM_TIMEOUT = float(os.getenv("ARTICLE_LLM_TIMEOUT", "120"))
WEB_HTTP_WORKERS = int(os.getenv("WEB_HTTP_WORKERS", "6"))

# Autonomous scholarly web agent
OPENALEX_API_KEY = os.getenv("OPENALEX_API_KEY", "").strip()
SCHOLAR_CONTACT_EMAIL = os.getenv("SCHOLAR_CONTACT_EMAIL", "").strip()
SCHOLAR_TIMEOUT = float(os.getenv("SCHOLAR_TIMEOUT", "45"))
SCHOLAR_MAX_DOWNLOAD_BYTES = int(os.getenv("SCHOLAR_MAX_DOWNLOAD_MB", "35")) * 1024 * 1024
SCHOLAR_USER_AGENT = os.getenv(
    "SCHOLAR_USER_AGENT",
    f"NRV-Scholarly-Agent/1.0 ({'mailto:' + SCHOLAR_CONTACT_EMAIL if SCHOLAR_CONTACT_EMAIL else 'local research tool'})",
)

# Almost-final research workspace and external solver settings
JOBS_ROOT = Path(os.getenv('NRV_JOBS_ROOT', str(STORAGE_ROOT / 'jobs'))).resolve()
RESEARCH_RUNS_ROOT = STORAGE_ROOT / "research_runs"
NRV_JOB_WORKERS = int(os.getenv("NRV_JOB_WORKERS", "2"))
OPTMAN_EXECUTABLE = os.getenv("OPTMAN_EXECUTABLE", "").strip()
OPTMAN_TIMEOUT = float(os.getenv("OPTMAN_TIMEOUT", "300"))
OPTMAN_COMMAND_TEMPLATE = os.getenv("OPTMAN_COMMAND_TEMPLATE", '"{executable}"')

PALETTE = {
    "deep_bluish": "#0D3A35",
    "moderate_green": "#276152",
    "laurel_green": "#B1B7AB",
    "light_cream": "#FBF6F0",
}
