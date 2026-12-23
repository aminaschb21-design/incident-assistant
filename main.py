from prometheus_fastapi_instrumentator import Instrumentator
from fastapi import FastAPI

app = FastAPI()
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