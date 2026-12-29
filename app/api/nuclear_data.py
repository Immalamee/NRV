from __future__ import annotations

import logging
import json
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query

from app.config import STORAGE_ROOT
from app.sessions import SERVER
from app.services.alpha_decay import calculate_alpha_decay
from app.services.chart_decay import metadata as chart_metadata
from app.services.decay_data import evaluated_decay_card
from app.services.mass_table import nuclide_chart

from .schemas import AlphaDecayRequest

router = APIRouter()


@router.post("/alpha-decay/calculate")
def alpha_decay_calculate(req: AlphaDecayRequest):
    try:
        return calculate_alpha_decay(
            req.notation,
            q_alpha_mev=req.q_alpha_mev,
            V0_mev=req.V0_mev,
            r0_fm=req.r0_fm,
            a_fm=req.a_fm,
            L=req.L,
            I=req.I,
            P=req.P,
            card_provider=evaluated_decay_card,
            include_curves=req.include_curves,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


_HUB_CHART_LOCK = threading.Lock()

_HUB_CHART_CACHE: dict[str, object] = {"payload": None, "building": False, "error": None}

_HUB_CHART_PATH = (
    (STORAGE_ROOT if SERVER else Path(__file__).resolve().parents[2] / "data")
    / "cache"
    / "hub_chart_measured_v266.json"
)


def invalidate_chart_cache() -> None:
    with _HUB_CHART_LOCK:
        _HUB_CHART_CACHE.update(payload=None, error=None)
        _HUB_CHART_PATH.unlink(missing_ok=True)


def hub_chart_metadata():
    from app.services.chart_decay import nrv1_map

    return {**chart_metadata(), "decay_display_source": nrv1_map()[1], "preview_schema": 2}


def _build_hub_chart_cache():
    try:
        payload = nuclide_chart(z_min=0, z_max=118, nrv1_display=True)
        payload.update(hub_chart_metadata())
        _HUB_CHART_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _HUB_CHART_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_HUB_CHART_PATH)
        with _HUB_CHART_LOCK:
            _HUB_CHART_CACHE.update(payload=payload, error=None)
    except Exception as exc:
        with _HUB_CHART_LOCK:
            _HUB_CHART_CACHE["error"] = str(exc)
    finally:
        with _HUB_CHART_LOCK:
            _HUB_CHART_CACHE["building"] = False


@router.get("/hub/nuclides/chart-fast")
def hub_nuclide_chart_fast(z_min: int = 0, z_max: int = 118):
    # Пока строится карта, браузер показывает эскиз и повторяет запрос
    with _HUB_CHART_LOCK:
        payload = _HUB_CHART_CACHE["payload"]
        if payload is None and _HUB_CHART_PATH.is_file():
            try:
                payload = json.loads(_HUB_CHART_PATH.read_text(encoding="utf-8"))
                if not isinstance(payload, dict) or any(
                    payload.get(k) != v for k, v in hub_chart_metadata().items()
                ):
                    payload = None
                _HUB_CHART_CACHE["payload"] = payload
            except (OSError, ValueError):
                logging.getLogger(__name__).debug("Кэш карты нуклидов", exc_info=True)
        if payload is None and not _HUB_CHART_CACHE["building"] and not _HUB_CHART_CACHE["error"]:
            _HUB_CHART_CACHE["building"] = True
            threading.Thread(target=_build_hub_chart_cache, name="NRV-chart-cache", daemon=True).start()
        error = _HUB_CHART_CACHE["error"]
    if payload is None:
        return {"items": [], "building": not bool(error), "error": error, "preview": True}
    items = (
        payload
        if isinstance(payload, list)
        else next(
            (
                payload[k]
                for k in ("items", "nuclides", "chart", "data", "records")
                if isinstance(payload.get(k), list)
            ),
            [],
        )
    )
    left, right = max(0, z_min), min(118, z_max)

    def matched(item):
        if not isinstance(item, dict):
            return False
        try:
            z = int(item.get("z", item.get("Z", item.get("protons", -1))))
            return left <= z <= right
        except (TypeError, ValueError):
            return False

    return {
        "items": [item for item in items if matched(item)],
        "building": False,
        "source": "local_disk_cache",
        **hub_chart_metadata(),
    }


@router.get("/hub/nuclides/{notation}")
def hub_nuclide(notation: str, live: bool = False, view: str = "", retry: bool = False):
    from app.services.hub_assistant import nuclear_card

    try:
        if view == "card":
            from app.services.nuclide_panel import panel_card

            return panel_card(notation, live=live, retry=retry)
        if view == "diagnostic":
            from app.services.nuclear_data_gateway import read_ensdf_snapshot

            card = nuclear_card(notation, live=False)
            card.setdefault("external", {})["ensdf"] = read_ensdf_snapshot(notation)
            return card
        return nuclear_card(notation, live=live)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/hub/nuclides/{notation}/levels")
def hub_nuclide_levels(notation: str, offset: int = Query(ge=0, le=10000), local: bool = False):
    from app.services.nuclide_panel import panel_levels

    try:
        return panel_levels(notation, offset, local)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Levels request timed out") from exc
    except OSError as exc:
        raise HTTPException(status_code=502, detail="Levels source unavailable") from exc


@router.get("/nuclides/chart")
def get_nuclide_chart(z_min: int = 0, z_max: int = 118, include_estimated: bool = True):
    try:
        return nuclide_chart(z_min=max(0, z_min), z_max=min(118, z_max), include_estimated=include_estimated)
    except ValueError as exc:
        raise HTTPException(503, detail=str(exc)) from exc


@router.get("/hub/nuclides/{notation}/reference")
def hub_nuclide_reference(notation: str, part: str = "summary", table: str = ""):
    from app.services.nuclide_reference import supplement
    from app.services.nuclear_utils import parse_nucleus

    n = parse_nucleus(notation)
    if not n:
        raise HTTPException(status_code=422, detail="Unknown nuclide")
    try:
        if part == "records":
            from app.services.nuclide_reference import records

            rows = records(n.z, n.a)
            if table:
                if table not in rows:
                    raise HTTPException(status_code=404, detail="No such table for this nuclide")
                rows = {table: rows[table]}
            return {"z": n.z, "a": n.a, "source": "NRV 2026-10-16", "records": rows}
        return supplement(n.z, n.a, part)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/hub/nuclides/{notation}/decays")
def hub_decay_page(notation: str, offset: int = Query(ge=1, le=100000)):
    from app.services.nuclide_panel import panel_decays

    try:
        return panel_decays(notation, offset)
    except (TimeoutError, ValueError, OSError) as exc:
        raise HTTPException(502, detail="Decay page unavailable") from exc
