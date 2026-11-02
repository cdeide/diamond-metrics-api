from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import teams, players, batting_stats, pitching_stats, search
from app.routers import auth
from app.routers import games

app = FastAPI(
    title="Diamond Metrics API",
    description="Baseball stats and roster management API",
    version="0.1.0"
)

# Expo Web is served from a separate local origin during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8081", "http://127.0.0.1:8081"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(teams.router)
app.include_router(players.router)
app.include_router(batting_stats.router)
app.include_router(pitching_stats.router)
app.include_router(search.router)
app.include_router(games.router)

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "Diamond Metrics API is running"}
