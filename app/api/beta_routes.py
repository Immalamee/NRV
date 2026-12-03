"""Fast, offline endpoints. Existing NRV data are loaded only for one nuclide."""
from functools import lru_cache
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.services.beta_decay import calculate_beta_decay, recalculate_rates, snapshot_info, _snapshot, parse_nuclide

router=APIRouter()

class BetaRequest(BaseModel):
    notation: str = Field('Ti-51',min_length=2,max_length=32)
    alpha_overrides: dict[str,float|None] = Field(default_factory=dict,max_length=500)


def _local_card(name):
    # The shipped controls always use the same versioned AME/ENSDF data.
    snapshot=_snapshot()['nuclides'].get(name)
    if snapshot is not None:return snapshot
    from app.services.decay_data import evaluated_decay_card
    return evaluated_decay_card(name)


@lru_cache(maxsize=64)
def prepared(notation):
    result=calculate_beta_decay(notation,card_provider=_local_card)
    result['data_version']=_snapshot()['version']+' + installed local evaluated cards for other nuclei'
    result['sources']=_snapshot()['sources']
    return result


@router.get('/beta-decay/data-info')
def data_info():return snapshot_info()


@router.post('/beta-decay/calculate')
def calculate(req: BetaRequest):
    try:
        name=parse_nuclide(req.notation)['notation']
        return recalculate_rates(prepared(name),req.alpha_overrides)
    except (ValueError,OverflowError) as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc
