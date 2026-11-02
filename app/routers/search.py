from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database import get_db
from app.schemas.search import SearchResponse
from app.search.postgres import create_search_backend
from app.search.service import SearchService, SearchValidationError


router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse)
def search(
    q: Annotated[str, Query(min_length=2, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    db: Session = Depends(get_db),
):
    service = SearchService(create_search_backend(settings.search_backend, db))
    try:
        return service.search(q, limit)
    except SearchValidationError as error:
        raise HTTPException(status_code=422, detail=error.detail()) from error
