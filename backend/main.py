"""AutoVideo Studio — Backend FastAPI (điểm khởi động).

Chạy:  uvicorn main:app --reload --port 8000

Cấu trúc:
    app/core/      cấu hình, kết nối DB + migration, bảo mật (bcrypt, JWT)
    app/models.py  các bảng ORM: users, projects, scenes, task_runs
    app/stores/    truy vấn dữ liệu (project_store, user_store, task_store)
    app/services/  nghiệp vụ: tác vụ nền, kịch bản AI, nhà cung cấp ảnh/video, giọng đọc, ghép video
    app/api/       các router REST + WebSocket và dependency phân quyền
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import admin, auth, jobs, projects, studio
from app.core import config, database
from app.core.database import init_db
from app.services import script_ai
from app.services.jobs import manager
from app.stores import project_store, task_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    added = project_store.sync_from_disk()
    if added:
        print(f"[db] Đã nhập {added} dự án cũ từ media/ vào database")
        database._seed_admin()  # gán chủ sở hữu (admin) cho các dự án vừa nhập
    if n := task_store.mark_interrupted():
        print(f"[db] {n} tác vụ bị gián đoạn ở lần chạy trước -> đánh dấu 'stopped'")
    yield
    manager.stop_all()


app = FastAPI(title="AutoVideo Studio API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)
# File media nằm trong thư mục có tên ngẫu nhiên 12 ký tự hex (khó đoán) nên phục vụ tĩnh để <img>/<video> dùng được
app.mount("/media", StaticFiles(directory=config.MEDIA_DIR), name="media")

for r in (auth.router, admin.router, studio.router, jobs.router, projects.router):
    app.include_router(r)


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "mode": config.APP_MODE,
        "max_concurrency": config.MAX_CONCURRENCY,
        "providers": {
            "mock": True,
            "pollinations": True,
            "imagen": bool(config.GEMINI_API_KEY),
            "huggingface": bool(config.HF_TOKEN),
            "video": config.video_provider(),
            "script": script_ai.active_engine(),
        },
        "running_jobs": sum(1 for j in manager.jobs.values() if j.status == "running"),
    }
