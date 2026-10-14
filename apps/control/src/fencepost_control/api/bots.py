"""Bot family catalog (read-only)."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.api.deps import Actor, get_actor, get_db
from fencepost_control.models import BotFamily
from fencepost_control.schemas import BotFamilyOut

router = APIRouter(tags=["bot-families"])


@router.get("/bot-families", response_model=list[BotFamilyOut])
async def list_bot_families(
    _: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    return list((await db.scalars(select(BotFamily).order_by(BotFamily.id))).all())


@router.get("/bot-families/{family_id}", response_model=BotFamilyOut)
async def get_bot_family(
    family_id: str, _: Actor = Depends(get_actor), db: AsyncSession = Depends(get_db)
):
    fam = await db.get(BotFamily, family_id)
    if fam is None:
        raise HTTPException(status_code=404, detail="Unknown bot family")
    return fam
