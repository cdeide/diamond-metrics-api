from pydantic import BaseModel
from uuid import UUID

class TeamBase(BaseModel):
    name: str
    city: str
    abbreviation: str
    league: str
    division: str

class TeamCreate(TeamBase):
    pass

class TeamResponse(TeamBase):
    id: UUID

    class Config:
        from_attributes = True