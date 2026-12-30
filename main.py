from prometheus_fastapi_instrumentator import Instrumentator
from fastapi import FastAPI, HTTPException
import logging
import requests
import os

app = FastAPI()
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
        params={"query": '{app="incident-assistant"} |= "ERROR"', "since": "168h", "limit": 20},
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

INCIDENTS = [
    {"id": 1, "title": "Database connection timeout", "severity": "high"},
    {"id": 2, "title": "Login page loading slowly", "severity": "medium"},
]


@app.get("/incidents")
def list_incidents():
    return INCIDENTS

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
        INCIDENTS.append({
            "id": len(INCIDENTS) + 1,
            "title": name,
            "severity": "high",
            "explanation": explanation,
        })
    return {"received": True}