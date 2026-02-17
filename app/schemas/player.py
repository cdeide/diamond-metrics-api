from pydantic import BaseModel
from uuid import UUID

class PlayerBase(BaseModel):
    first_name: str
    last_name: str
    position: str
    jersey_number: int
    team_id: UUID

class PlayerCreate(PlayerBase):
    pass

class PlayerResponse(PlayerBase):
    id: UUID

    class Config:
        from_attributes = True