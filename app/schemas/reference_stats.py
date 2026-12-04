from datetime import date
from typing import Literal

from pydantic import BaseModel


class AdjustedStatSource(BaseModel):
    source: Literal["Baseball-Reference"]
    release_date: date
    method: Literal["published", "combined"]
