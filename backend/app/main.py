"""FastAPI application entrypoint."""

from fastapi import FastAPI

app = FastAPI(title="Speak2Eat API")


@app.get("/health")
def health() -> dict[str, str]:
    """Return service health status."""
    return {"status": "ok"}
