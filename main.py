from fastapi import FastAPI

app = FastAPI()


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