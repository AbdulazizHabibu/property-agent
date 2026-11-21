"""Read local credentials without printing them or depending on the working folder."""
import os
from pathlib import Path
from dotenv import dotenv_values

ENV_PATH = Path(__file__).resolve().parent / ".env"


def get_api_key():
    values = dotenv_values(ENV_PATH, encoding="utf-8-sig", interpolate=False)
    # A populated .env setting takes priority over a terminal's older key.
    return (values.get("OPENAI_API_KEY") or os.environ.get("OPENAI_API_KEY", "")).strip()


def get_haven_api_key():
    values = dotenv_values(ENV_PATH, encoding="utf-8-sig", interpolate=False)
    return (values.get("HAVEN_AGENT_API_KEY") or os.environ.get("HAVEN_AGENT_API_KEY", "")).strip()
