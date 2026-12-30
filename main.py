from prometheus_fastapi_instrumentator import Instrumentator
from fastapi import FastAPI, HTTPException
import logging
import requests
import psycopg
from psycopg.rows import dict_row
from contextlib import asynccontextmanager
import os

def get_db():
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        user=os.getenv("POSTGRES_USER"),
        password=os.getenv("POSTGRES_PASSWORD"),
        dbname=os.getenv("POSTGRES_DB"),
        row_factory=dict_row,
    )


@asynccontextmanager
async def lifespan(app):
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS incidents (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                severity TEXT NOT NULL,
                explanation TEXT,
                created_at TIMESTAMPTZ DEFAULT now()
            )
        """)
    yield


app = FastAPI(lifespan=lifespan)


logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("incident-assistant")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434") + "/api/generate"
LOKI_URL = os.getenv("LOKI_URL", "http://localhost:3100") + "/loki/api/v1/query_range"


def ask_ollama(question: str) -> str:
    response = requests.post(
        OLLAMA_URL,
        json={"model": "llama3.2", "prompt": question, "stream": False},
        timeout=120,
    )
    response.raise_for_status()
    return response.json()["response"]

def get_error_logs() -> list[str]:
    response = requests.get(
        LOKI_URL,
        params={"query": '{app="incident-assistant"} |= "ERROR"', "since": "10m", "limit": 20},
        timeout=10,
    )
    response.raise_for_status()
    logs = []
    for stream in response.json()["data"]["result"]:
        for timestamp, line in stream["values"]:
            logs.append(line)
    return logs

Instrumentator().instrument(app).expose(app)



@app.get("/health")
def health():
    return {"status": "ok"}



@app.get("/incidents")
def list_incidents():
    with get_db() as conn:
        return conn.execute("SELECT * FROM incidents ORDER BY id").fetchall()

@app.get("/simulate-error")
def simulate_error():
    logger.error("Database connection failed: timeout after 5 seconds")
    raise HTTPException(status_code=500, detail="Simulated failure")


@app.post("/alert")
def receive_alert(payload: dict):
    for alert in payload.get("alerts", []):
        name = alert["labels"]["alertname"]
        status = alert["status"]
        logger.warning(f"Alert received: {name} ({status})")
        logs = "\n".join(get_error_logs())
        question = (
            f"The alert {name} is {status}.\n"
            f"Recent error logs from the app:\n{logs}\n"
            "In 2 sentences, explain what went wrong based only on these logs, and what to check first."
        )        
        explanation = ask_ollama(question)
        logger.warning(f"AI explanation: {explanation}")
        with get_db() as conn:
            conn.execute(
                "INSERT INTO incidents (title, severity, explanation) VALUES (%s, %s, %s)",
                (name, "high", explanation),
            )
    return {"received": True}