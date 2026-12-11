from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.routers import (
    auth,
    batting_stats,
    fielding_stats,
    games,
    pitching_stats,
    players,
    search,
    season_history,
    teams,
)

app = FastAPI(
    title="Diamond Metrics API",
    description="Baseball stats and roster management API",
    version="0.1.0",
)

# Expo Web supports loopback origins and LAN browsers during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.auth_browser_origins,
    allow_origin_regex=(
        r"http://(?:localhost|127\.0\.0\.1|10(?:\.[0-9]{1,3}){3}|"
        r"192\.168(?:\.[0-9]{1,3}){2}|172\.(?:1[6-9]|2[0-9]|3[01])"
        r"(?:\.[0-9]{1,3}){2}):[0-9]+"
    )
    if settings.debug
    else None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(teams.router)
app.include_router(players.router)
app.include_router(batting_stats.router)
app.include_router(season_history.router)
app.include_router(pitching_stats.router)
app.include_router(fielding_stats.router)
app.include_router(search.router)
app.include_router(games.router)


@app.get("/health")
def health_check():
    return {"status": "ok", "message": "Diamond Metrics API is running"}
