import logging

from fastapi import APIRouter, Request

from ..db.schema import check_tables_exist, get_schema_version, ALL_TABLES

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/health")
async def health(request: Request):
    pool = request.app.state.pool
    settings = request.app.state.settings

    pool_info = {"min": 0, "max": 0, "busy": 0, "open": 0}
    if pool:
        pool_info = {
            "min": pool.min,
            "max": pool.max,
            "busy": pool.busy,
            "open": pool.opened,
        }

    tables = {}
    schema_version = "unknown"
    if pool:
        try:
            tables = await check_tables_exist(pool)
        except Exception as exc:
            # Reported as "no tables" below. Log it so a degraded database is visible in the
            # service log instead of only being inferable from the response body.
            logger.warning("health: table probe failed: %s", exc)
            tables = {t: False for t in ALL_TABLES}
        try:
            schema_version = await get_schema_version(pool)
        except Exception as exc:
            # schema_version stays "unknown"; the warning above explains why.
            logger.warning("health: schema version probe failed: %s", exc)

    return {
        "status": "ok",
        "pool": pool_info,
        "onnx_model": settings.oracle_onnx_model,
        "tables": tables,
        "schema_version": schema_version,
    }
