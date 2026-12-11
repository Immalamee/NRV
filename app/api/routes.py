from fastapi import APIRouter

from . import (
    administration,
    articles,
    calculators,
    experiments,
    hub,
    jobs,
    knowledge,
    legacy,
    libraries,
    modules,
    nuclear_data,
    optical_workflows,
    reactions,
    research_runs,
    status,
    workspace,
)

router = APIRouter()
router.include_router(status.router)
router.include_router(hub.router)
router.include_router(nuclear_data.router)
router.include_router(reactions.router)
router.include_router(knowledge.router)
router.include_router(experiments.router)
router.include_router(optical_workflows.router)
router.include_router(modules.router)
router.include_router(calculators.router)
router.include_router(articles.router)
router.include_router(legacy.router)
router.include_router(libraries.router)
router.include_router(workspace.router)
router.include_router(research_runs.router)
router.include_router(jobs.router)
router.include_router(administration.router)
