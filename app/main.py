from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import teams, players, batting_stats, pitching_stats
from app.routers import auth

app = FastAPI(
    title="Diamond Metrics API",
    description="Baseball stats and roster management API",
    version="0.1.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins in development
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(teams.router)
app.include_router(players.router)
app.include_router(batting_stats.router)
app.include_router(pitching_stats.router)

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "Diamond Metrics API is running"}