from fastapi import FastAPI

app = FastAPI(
    title="Diamond Metrics API",
    description="Baseball stats and roster management API",
    version="0.1.0"
)

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "Diamond Metrics API is running"}