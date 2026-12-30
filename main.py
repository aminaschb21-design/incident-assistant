from prometheus_fastapi_instrumentator import Instrumentator
from fastapi import FastAPI, HTTPException
import logging
import requests
import psycopg
from psycopg.rows import dict_row
from contextlib import asynccontextmanager
import os
import html
from fastapi.responses import HTMLResponse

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


PAGE_STYLE = """
body { margin: 0; font-family: system-ui, sans-serif; background: #f6f7f9; color: #16191f; }
main { max-width: 760px; margin: 0 auto; padding: 40px 20px; }
h1 { margin: 0 0 4px; font-size: 28px; }
.subtitle { margin: 0 0 28px; color: #5b6472; }
.card { background: #fff; border: 1px solid #e4e7ec; border-radius: 12px; padding: 20px 24px; margin-bottom: 16px; }
.top { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
h2 { margin: 0; font-size: 18px; }
.time { margin: 4px 0 12px; font-size: 13px; color: #5b6472; }
.explanation { margin: 0; line-height: 1.55; }
.tag { padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; text-transform: uppercase; }
.high { background: #fdebdd; color: #9a3b00; }
.medium { background: #fff4cc; color: #7a5a00; }
.low { background: #e3f4e8; color: #1f6b3a; }
.empty { color: #5b6472; }
"""


@app.get("/incidents/page", response_class=HTMLResponse)
def incidents_page():
    with get_db() as conn:
        incidents = conn.execute("SELECT * FROM incidents ORDER BY id DESC").fetchall()

    cards = ""
    for incident in incidents:
        title = html.escape(incident["title"])
        severity = html.escape(incident["severity"])
        explanation = html.escape(incident["explanation"] or "No explanation.")
        time = incident["created_at"].strftime("%d %b %Y, %H:%M UTC")
        cards += f"""
        <article class="card">
            <div class="top">
                <h2>#{incident["id"]} {title}</h2>
                <span class="tag {severity}">{severity}</span>
            </div>
            <p class="time">{time}</p>
            <p class="explanation">{explanation}</p>
        </article>
        """

    if not incidents:
        cards = '<p class="empty">No incidents yet.</p>'

    return f"""<!doctype html>
<html>
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Incidents</title>
    <style>{PAGE_STYLE}</style>
</head>
<body>
    <main>
        <h1>Incidents</h1>
        <p class="subtitle">Alerts explained by AI, newest first</p>
        {cards}
    </main>
</body>
</html>"""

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