from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FieldingStatsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    player_id: UUID
    team_id: UUID | None
    position: str
    uzr: float | None
    season: int
    source: str
    imported_at: datetime
