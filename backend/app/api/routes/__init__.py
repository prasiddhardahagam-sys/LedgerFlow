from fastapi import APIRouter

from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.demo import router as demo_router
from app.api.routes.invoices import router as invoices_router
from app.api.routes.purchase_orders import router as purchase_orders_router
from app.api.routes.runs import router as runs_router
from app.api.routes.vendors import router as vendors_router

api_router = APIRouter()
api_router.include_router(dashboard_router)
api_router.include_router(demo_router)
api_router.include_router(invoices_router)
api_router.include_router(runs_router)
api_router.include_router(purchase_orders_router)
api_router.include_router(vendors_router)

__all__ = ["api_router"]
