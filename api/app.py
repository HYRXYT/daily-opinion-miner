# -*- coding: utf-8 -*-
"""FastAPI 应用工厂"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

from storage.database import init_db

logger = logging.getLogger(__name__)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info("大V舆情分析系统启动")
    yield
    # 关闭 Playwright 浏览器
    try:
        from crawler.xueqiu import _close_browser
        _close_browser()
    except Exception:
        pass
    logger.info("大V舆情分析系统关闭")


app = FastAPI(title="大V舆情分析系统", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from api.bloggers import router as bloggers_router
from api.opinion import router as opinion_router
from api.config import router as config_router
from api.ranking import router as ranking_router
from api.scorer import router as scorer_router
from api.realtime import router as realtime_router
from api.health import router as health_router

app.include_router(bloggers_router, prefix="/api/bloggers", tags=["Bloggers"])
app.include_router(opinion_router, prefix="/api/opinion", tags=["Opinion"])
app.include_router(config_router, prefix="/api/config", tags=["Config"])
app.include_router(ranking_router, prefix="/api/ranking", tags=["Ranking"])
app.include_router(scorer_router, prefix="/api/scorer", tags=["Scorer"])
app.include_router(realtime_router, prefix="/api/realtime", tags=["Realtime"])
app.include_router(health_router, prefix="/api", tags=["Health"])

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


@app.get("/", response_class=HTMLResponse)
async def index():
    index_file = WEB_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file, media_type="text/html")
    return HTMLResponse("<h1>大V舆情分析系统</h1><p>前端文件未找到，请检查 web/index.html</p>")


@app.get("/favicon.ico")
async def favicon():
    return HTMLResponse("", status_code=204)


@app.get("/vue.global.js")
@app.get("/vue.global.prod.js")
async def vue_js():
    vue_file = WEB_DIR / "vue.global.js"
    if vue_file.exists():
        return FileResponse(vue_file, media_type="application/javascript")
    return HTMLResponse("Not Found", status_code=404)
