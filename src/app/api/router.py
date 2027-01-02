from fastapi import APIRouter

from app.modules.admin_apps.router import router as admin_apps_router
from app.modules.admin_auth.router import router as admin_auth_router
from app.modules.admin_config.router import router as admin_config_router
from app.modules.admin_keys.router import router as admin_keys_router
from app.modules.admin_overview.router import router as admin_overview_router
from app.modules.ocr_requests.router import router as ocr_requests_router

api_router = APIRouter()
api_router.include_router(admin_auth_router)
api_router.include_router(admin_apps_router)
api_router.include_router(admin_keys_router)
api_router.include_router(admin_config_router)
api_router.include_router(admin_overview_router)
api_router.include_router(ocr_requests_router)
