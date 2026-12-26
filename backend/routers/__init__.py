from routers.auth import router as auth_router
from routers.articles import router as articles_router
from routers.admin import router as admin_router
from routers.crawler import router as crawler_router

__all__ = ["auth_router", "articles_router", "admin_router", "crawler_router"]
