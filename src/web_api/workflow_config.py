"""Centralized workflow feature flags and rollout limits endpoint (U30)."""

import os

from fastapi import APIRouter

from .workflows import MAX_ACTIVE_WORKFLOWS


def workflow_flags() -> dict:
    """Return current non-secret workflow rollout flags and limits."""
    return {
        "flags": {
            "WORKFLOW_AUTOMATION_ENABLED": os.environ.get("WORKFLOW_AUTOMATION_ENABLED") == "1",
            "WORKFLOW_DRAFTS_ENABLED": os.environ.get("WORKFLOW_DRAFTS_ENABLED", "1") == "1",
            "WORKFLOW_BATCH_ENABLED": os.environ.get("WORKFLOW_BATCH_ENABLED", "1") == "1",
            "WORKFLOW_MAPPING_PROPOSAL_ENABLED": os.environ.get("WORKFLOW_MAPPING_PROPOSAL_ENABLED", "1") == "1",
            "WORKFLOW_DOCUMENT_IMPORT_ENABLED": os.environ.get("WORKFLOW_DOCUMENT_IMPORT_ENABLED", "1") == "1",
            "WORKFLOW_DISPATCH_PAUSED": os.environ.get("WORKFLOW_DISPATCH_PAUSED") == "1",
        },
        "limits": {
            "maxQueuedOrRunningWorkflows": MAX_ACTIVE_WORKFLOWS,
            "maxSourceBytes": 30 * 1024 * 1024,
            "maxSourcePages": 100,
            "maxSourceChars": 200_000,
        },
    }


def workflow_config_router():
    router = APIRouter()

    @router.get("/api/v1/workflow-config")
    def get_workflow_config():
        return workflow_flags()

    return router
