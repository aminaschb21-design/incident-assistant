from prometheus_fastapi_instrumentator import Instrumentator
from fastapi import FastAPI, HTTPException
import logging

app = FastAPI()
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("incident-assistant")
Instrumentator().instrument(app).expose(app)


@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/incidents")
def list_incidents():
    return [
        {
            "id": 1,
            "title": "Database connection timeout",
            "severity": "high",
        },
        {
            "id": 2,
            "title": "Login page loading slowly",
            "severity": "medium",
        },
    ]

@app.get("/simulate-error")
def simulate_error():
    logger.error("Database connection failed: timeout after 5 seconds")
    raise HTTPException(status_code=500, detail="Simulated failure")