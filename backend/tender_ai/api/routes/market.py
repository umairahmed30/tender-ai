"""Past winners and prices, contracts that end soon, and early notices."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query

from tender_ai.api.common import Database
from tender_ai.api.models import Award, AwardHistory, EarlyNotice, MarketOverview
from tender_ai.matching.records import kinds
from tender_ai.services import alerts, market

router = APIRouter(tags=["market"])


def market_filter(
    db: Database,
    work: Annotated[str | None, Query(description="A kind of work from /catalogue")] = None,
    company: Annotated[int | None, Query(description="Only the CPV codes of this saved company")] = None,
    region: Annotated[str | None, Query(description="An Italian region from /catalogue")] = None,
) -> dict[str, Any]:
    """Read the choice that all market pages share. A kind of work goes before a company."""
    codes: list[str] = []
    if work:
        found_kind = next((kind for kind in kinds() if kind["name"] == work), None)
        if not found_kind:
            raise HTTPException(status_code=422, detail="Unknown kind of work.")
        codes = found_kind["cpv"]
    elif company is not None:
        found = next((item for item in alerts.companies(db) if item["id"] == company), None)
        if not found:
            raise HTTPException(status_code=422, detail="This company is no longer saved.")
        codes = found["profile"].get("cpv_prefixes") or []
    return dict(cpv=codes, region=region)


Filter = Annotated[dict[str, Any], Depends(market_filter)]
Months = Annotated[int, Query(ge=1, le=60, description="Results published in this many months")]


@router.get("/market", response_model=MarketOverview)
def market_overview(db: Database, chosen: Filter, months: Months = 12) -> dict[str, Any]:
    """Show who wins, who buys and at what prices, in the saved notices."""
    return market.overview(db, **chosen, months=months)


@router.get("/market/awards", response_model=AwardHistory)
def award_history(
    db: Database,
    chosen: Filter,
    buyer: Annotated[str | None, Query(max_length=500, description="Name of a buyer")] = None,
    winner: Annotated[str | None, Query(max_length=500, description="Key of a winner from /market")] = None,
    months: Months = 12,
) -> dict[str, Any]:
    """List the awards of one buyer or one winner, each with its public page."""
    if not buyer and not winner:
        raise HTTPException(status_code=422, detail="Name a buyer or a winner.")
    return market.history(db, buyer=buyer, winner=winner, **chosen, months=months)


@router.get("/market/ending", response_model=list[Award])
def ending_contracts(
    db: Database,
    chosen: Filter,
    within: Annotated[int, Query(ge=1, le=36, description="Months from now")] = 12,
) -> list[dict[str, Any]]:
    """List contracts that end soon, because buyers often look for a new supplier before that."""
    return market.ending(db, **chosen, within=within)


@router.get("/market/early", response_model=list[EarlyNotice])
def early_notices(
    db: Database, chosen: Filter, kind: Literal["survey", "plan"] | None = None
) -> list[dict[str, Any]]:
    """List market surveys and plans, which come before a call for tenders."""
    return market.early_notices(db, **chosen, kind=kind)
