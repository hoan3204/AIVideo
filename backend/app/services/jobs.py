"""Quản lý job: chạy song song có giới hạn bằng asyncio.Semaphore và phát sự kiện realtime.

Sự kiện gửi qua WebSocket (khớp với frontend/src/hooks/useJobRunner.js):
    { type: 'log',   level, message, ts }
    { type: 'scene', index, status, progress?, media_url?, media_type?, error? }
    { type: 'job',   status: 'running'|'done'|'stopped'|'error' }
    { type: 'result', ... }   (chỉ tác vụ ghép video: video_url, duration...)
"""
import asyncio
import json
import math
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone

from app.core import config
from app.services import cf_usage, providers
from app.stores import project_store, task_store

MAX_JOBS_KEPT = 50


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_engine(model: str, media_type: str) -> tuple[str, str | None]:
    """Chọn engine cho cả job. Trả về (engine, cảnh_báo)."""
    if config.APP_MODE == "mock" or model.startswith("mock"):
        return "mock", None
    if media_type == "image":
        if model == "imagen" and config.GEMINI_API_KEY:
            return "imagen", None
        no_token = None if config.HF_TOKEN else " (chưa có HF_TOKEN trong .env -> quota GPU ẩn danh rất thấp)"
        if model == "hf-space-flux":
            return "hf-space", (f"Hugging Face Space{no_token}" if no_token else None)
        if model == "cf-flux-schnell":
            if config.CF_ACCOUNT_ID and config.CF_API_TOKEN:
                return "cloudflare", None
            if config.APP_MODE == "real":
                return "missing-cf", None
            return "hf-space", ("Chưa có CF_ACCOUNT_ID / CF_API_TOKEN trong .env -> FLUX.1 Schnell chạy qua "
                                f"Hugging Face Space{no_token or ''}")
        if model == "flux-schnell":
            if config.HF_TOKEN:
                return "hf", None
            if config.APP_MODE == "real":
                return "missing-hf", None
            return "hf-space", f"Chưa có HF_TOKEN trong .env -> FLUX.1 Schnell chạy qua Hugging Face Space{no_token}"
        return "pollinations", None  # chỉ khi người dùng chọn thẳng model Pollinations (FLUX Pro / SDXL)
    provider = config.video_provider()
    if provider:
        return provider, None
    if config.APP_MODE == "real":
        return "missing-key", None
    return "mock", "Chưa có FAL_KEY / REPLICATE_API_TOKEN trong .env -> video chạy ở chế độ MOCK"


ENGINE_LABEL = {
    "mock": "MOCK (Pillow)",
    "pollinations": "Pollinations.ai",
    "imagen": "Google Imagen",
    "hf": "Hugging Face Inference · FLUX.1-schnell",
    "hf-space": "Hugging Face Space (miễn phí) · FLUX.1-schnell",
    "cloudflare": "Cloudflare Workers AI · FLUX.1-schnell",
    "fal": "Fal.ai",
    "replicate": "Replicate",
}


class BaseTask:
    """Nền chung cho mọi tác vụ chạy nền (tạo media, tạo voice, ghép video).

    - `id`: mã tác vụ (dùng cho /ws/jobs/{id} và /api/jobs/{id}/stop)
    - `project_id`: thư mục media/{project_id} chứa sản phẩm (ảnh, audio, video cuối)
    """

    kind = "task"
    PRIVATE_SCENE_KEYS: tuple[str, ...] = ()

    def __init__(self, project_id: str | None = None, user_id: int | None = None):
        self.id = uuid.uuid4().hex[:12]
        self.user_id = user_id  # chủ sở hữu (người bấm chạy) — dùng để kiểm tra quyền xem/dừng
        self.project_id = project_id or self.id
        self.status = "running"
        self.created_at = now_iso()
        self.scenes: dict[int, dict] = {}
        self.logs: list[dict] = []
        self.result: dict | None = None
        self.out_dir = config.MEDIA_DIR / self.project_id
        self.out_dir.mkdir(parents=True, exist_ok=True)

        self._subscribers: set[asyncio.Queue] = set()
        self._tasks: list[asyncio.Task] = []
        self._stopped = False
        self._runner: asyncio.Task | None = None

    # ------------------------------------------------------------ events ---
    def _publish(self, event: dict) -> None:
        for q in list(self._subscribers):
            q.put_nowait(event)
        manager.broadcast({**event, "job_id": self.id})

    def log(self, message: str, level: str = "info") -> None:
        ev = {"type": "log", "level": level, "message": message, "ts": now_iso()}
        self.logs.append(ev)
        del self.logs[:-1000]
        self._publish(ev)

    def patch_scene(self, index: int, **patch) -> None:
        self.scenes[index].update(patch)
        self._publish({"type": "scene", "index": index, **patch})

    def set_result(self, **result) -> None:
        self.result = result
        self._publish({"type": "result", **result})

    def set_status(self, status: str) -> None:
        self.status = status
        if status != "running":
            states = [sc.get("status") for sc in self.scenes.values()]
            try:
                task_store.finish(self.id, status=status, ok=states.count("done"), failed=states.count("error"))
            except Exception as e:  # ghi nhật ký lỗi không được làm hỏng tác vụ
                print(f"[task_runs] {e!r}")
        self._publish({"type": "job", "status": status})

    def snapshot_events(self) -> list[dict]:
        evs = list(self.logs)
        for s in self.scenes.values():
            evs.append({"type": "scene", **{k: v for k, v in s.items() if k not in self.PRIVATE_SCENE_KEYS}})
        if self.result:
            evs.append({"type": "result", **self.result})
        evs.append({"type": "job", "status": self.status})
        return evs

    def subscribe(self) -> tuple[asyncio.Queue, list[dict]]:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.add(q)
        return q, self.snapshot_events()  # không có await ở giữa -> không mất sự kiện

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def to_dict(self) -> dict:
        return {
            "job_id": self.id, "project_id": self.project_id, "kind": self.kind, "status": self.status,
            "created_at": self.created_at, "scenes": list(self.scenes.values()), "result": self.result,
        }

    # ------------------------------------------------------------ running ---
    def detail(self) -> str | None:
        """Mô tả ngắn lưu vào task_runs (model / giọng đọc / khung hình)."""
        return None

    def start(self) -> None:
        task_store.start(self.id, user_id=self.user_id, project_id=self.project_id, kind=self.kind,
                         detail=self.detail(), scene_count=len(self.scenes))
        self._runner = asyncio.create_task(self._safe_run())

    async def _safe_run(self) -> None:
        try:
            await self._run()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # lỗi ngoài dự kiến: báo về client thay vì treo trạng thái "running"
            self.log(f"Lỗi không mong muốn: {e!r}", "error")
            self.set_status("error")

    async def _run(self) -> None:
        raise NotImplementedError

    def on_stop(self) -> None:
        """Hook cho lớp con (vd. kill tiến trình FFmpeg)."""

    def stop(self) -> None:
        if self.status != "running" or self._stopped:
            return
        self._stopped = True
        self.log("Nhận yêu cầu dừng — huỷ các tác vụ đang chạy...", "warn")
        self.on_stop()
        for t in self._tasks:
            t.cancel()


def project_seed(character_sheet: str | None, project_id: str) -> int:
    """Seed ổn định: cùng character_sheet -> cùng seed (kể cả khi tạo lại lô), không có thì theo project."""
    import hashlib
    key = " ".join((character_sheet or "").lower().split()) or project_id
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16) % (2**31 - 1) + 1


class Job(BaseTask):
    """Tạo ảnh/video hàng loạt. id == project_id."""

    kind = "media"
    PRIVATE_SCENE_KEYS = ("prompt",)

    def __init__(self, prompts: list[str], model: str, media_type: str, aspect_ratio: str, concurrency: int,
                 script: dict | None = None, user_id: int | None = None, seed: int | None = None):
        super().__init__(user_id=user_id)
        self._fallback_reason: str | None = None  # nhà cung cấp chính hết credit -> cả lô chuyển sang HF Space
        self._space_quota_reason: str | None = None  # HF Space hết ZeroGPU quota -> không gọi lại trong lô này
        self.model = model
        self.media_type = media_type
        self.aspect_ratio = aspect_ratio
        self.concurrency = max(1, min(concurrency, config.MAX_CONCURRENCY))
        # Một seed cho mọi cảnh của dự án -> khuôn mặt nhân vật đồng nhất giữa các ảnh
        self.seed = seed or project_seed((script or {}).get("character_sheet"), self.id)
        self.scenes = {
            i: {"index": i, "prompt": p, "status": "pending", "progress": 0,
                "media_url": None, "media_type": None, "error": None}
            for i, p in enumerate(prompts, start=1)
        }
        (self.out_dir / "prompts.json").write_text(
            json.dumps({"aspect_ratio": aspect_ratio, "media_type": media_type, "model": model,
                        "seed": self.seed, "prompts": prompts}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        script = script or {}
        project_store.create_project(
            self.id, prompts, user_id=user_id, media_type=media_type, model=model, aspect_ratio=aspect_ratio,
            title=script.get("title"), narrations=script.get("narrations"), topic=script.get("topic"),
            language=script.get("language"), style=script.get("style"), script_source=script.get("source"),
            character_sheet=script.get("character_sheet"),
        )

    def detail(self) -> str:
        return f"{self.media_type} · {self.model} · {self.aspect_ratio}"

    def to_dict(self) -> dict:
        return {
            **super().to_dict(), "model": self.model, "media_type": self.media_type,
            "aspect_ratio": self.aspect_ratio, "concurrency": self.concurrency,
        }

    async def _progress_ticker(self, index: int, engine: str) -> None:
        """Ước lượng tiến độ (API thật không trả % nên dùng đường cong tiệm cận)."""
        start = time.monotonic()
        last = -1
        tau = {"mock": None, "pollinations": 20, "imagen": 8, "hf": 3, "cloudflare": 3, "hf-space": 12}.get(engine, 60)
        while True:
            await asyncio.sleep(0.25)
            t = time.monotonic() - start
            if tau is None:
                p = min(99, int(t / config.MOCK_DELAY_SECONDS * 100))
            else:
                p = int(95 * (1 - math.exp(-t / tau)))
            if p != last:
                self.patch_scene(index, progress=p)
                last = p

    def _active_engine(self, engine: str) -> str:
        """Engine thực sự dùng cho cảnh kế tiếp (sau khi engine chính đã hết hạn mức thì là HF Space)."""
        return "hf-space" if engine in ("cloudflare", "hf") and self._fallback_reason else engine

    def _switch_to_space(self, engine: str, reason: str) -> None:
        if self._fallback_reason is None:  # chỉ cảnh báo 1 lần cho cả lô
            self._fallback_reason = reason
            self.log(f"{reason} → các cảnh còn lại tự chuyển từ {ENGINE_LABEL[engine]} sang "
                     f"{ENGINE_LABEL['hf-space']}", "warn")

    async def _hf_space(self, index: int, prompt: str, on_status) -> tuple[str, str]:
        if self._space_quota_reason:  # đã hết ZeroGPU quota -> báo lỗi ngay, không gọi lại Space
            raise providers.HFSpaceQuotaError(self._space_quota_reason)
        try:
            name = await providers.hf_space_image(self.out_dir, index, prompt, self.aspect_ratio, on_status,
                                                  seed=self.seed)
            return name, "hf-space"
        except providers.HFSpaceQuotaError as e:
            if self._space_quota_reason is None:
                self._space_quota_reason = str(e)
                self.log(f"⛔ {e}. Không thử lại Space nữa — các cảnh còn lại của lô sẽ báo lỗi; "
                         "chạy lại lô sau khi quota GPU hồi (hoặc Cloudflare reset lúc 7h sáng).", "error")
            raise

    async def _generate(self, engine: str, index: int, prompt: str, worker: int) -> tuple[str, str]:
        """Tạo media cho 1 cảnh. Trả về (tên_file, engine_thực_sự_đã_dùng)."""
        on_status = lambda msg: self.log(f"[Luồng {worker}] #{index}: {msg}")  # noqa: E731
        if engine == "mock":
            await asyncio.sleep(config.MOCK_DELAY_SECONDS)
            return await providers.mock_generate(self.out_dir, index, prompt, self.aspect_ratio, self.media_type), engine
        if engine == "pollinations":
            return await providers.pollinations_image(self.out_dir, index, prompt, self.aspect_ratio, self.model,
                                                      on_status, seed=self.seed), engine
        if engine == "imagen":
            return await providers.imagen_image(self.out_dir, index, prompt, self.aspect_ratio), engine
        if engine == "hf-space":
            return await self._hf_space(index, prompt, on_status)
        if engine == "hf":  # HF Inference Providers (trả phí theo credit) -> hết credit thì sang HF Space
            if self._fallback_reason is None:
                try:
                    return await providers.hf_image(self.out_dir, index, prompt, self.aspect_ratio, on_status,
                                                    seed=self.seed), engine
                except providers.QuotaError as e:
                    self._switch_to_space(engine, str(e))
            return await self._hf_space(index, prompt, on_status)
        if engine == "cloudflare":  # Cloudflare → Hugging Face Space → báo lỗi
            if self._fallback_reason is None and not cf_usage.budget_left():
                u = cf_usage.snapshot()
                self._switch_to_space(engine, f"Cloudflare: đã dùng {u['used']:,.0f}/{u['limit']:,.0f} neuron hôm nay"
                                      if not u["exhausted"] else "Cloudflare: đã hết neuron miễn phí hôm nay")
            if self._fallback_reason is None:
                try:
                    return await providers.cloudflare_image(self.out_dir, index, prompt, self.aspect_ratio,
                                                            on_status, seed=self.seed), engine
                except providers.QuotaError as e:  # chỉ khi hết neuron thật; 429 "gọi quá nhanh" đã tự chờ ở trong
                    self._switch_to_space(engine, str(e))
            return await self._hf_space(index, prompt, on_status)
        if engine == "missing-cf":
            raise providers.ProviderError("Thiếu CF_ACCOUNT_ID / CF_API_TOKEN trong .env cho model FLUX.1 Schnell (Cloudflare)")
        if engine == "missing-hf":
            raise providers.ProviderError("Thiếu HF_TOKEN trong .env cho model FLUX.1 Schnell")
        if engine == "fal":
            return await providers.fal_video(self.out_dir, index, prompt, self.aspect_ratio, self.model, on_status), engine
        if engine == "replicate":
            return await providers.replicate_video(self.out_dir, index, prompt, self.aspect_ratio, self.model,
                                                   on_status), engine
        raise providers.ProviderError("Thiếu API key cho model video (đặt FAL_KEY hoặc REPLICATE_API_TOKEN trong .env)")

    async def _process(self, scene: dict, engine: str, sem: asyncio.Semaphore, slots: asyncio.Queue) -> bool:
        index, prompt = scene["index"], scene["prompt"]
        async with sem:  # giới hạn đúng số luồng frontend yêu cầu
            worker = await slots.get()
            ticker = None
            try:
                self.patch_scene(index, status="processing", progress=0, error=None, media_url=None, media_type=None)
                current = self._active_engine(engine)
                self.log(f"[Luồng {worker}] Bắt đầu phân cảnh #{index} ({self.model} · {ENGINE_LABEL.get(current, current)})")
                t0 = time.monotonic()
                ticker = asyncio.create_task(self._progress_ticker(index, current))
                filename, used = await self._generate(engine, index, prompt, worker)
                ticker.cancel()
                media_type = "video" if filename.endswith(".mp4") else "image"
                project_store.set_scene_media(self.id, index, path=self.out_dir / filename,
                                              media_type=media_type, status="done")
                self.patch_scene(
                    index, status="done", progress=100,
                    media_url=f"/media/{self.id}/{filename}", media_type=media_type,
                )
                self.log(f"[Luồng {worker}] Hoàn thành phân cảnh #{index} sau {time.monotonic() - t0:.1f}s "
                         f"· {ENGINE_LABEL.get(used, used)}", "success")
                return True
            except asyncio.CancelledError:
                self.patch_scene(index, status="pending", progress=0)
                raise
            except Exception as e:  # lỗi của 1 cảnh không làm hỏng cả job
                msg = str(e) or e.__class__.__name__
                self.patch_scene(index, status="error", progress=0, error=msg[:200])
                project_store.set_scene_media(self.id, index, status="error", error=msg[:300])
                self.log(f"[Luồng {worker}] Phân cảnh #{index} thất bại: {msg}", "error")
                return False
            finally:
                if ticker:
                    ticker.cancel()
                slots.put_nowait(worker)

    async def _run(self) -> None:
        engine, warning = resolve_engine(self.model, self.media_type)
        self.log(
            f"Job {self.id}: {len(self.scenes)} phân cảnh · {self.media_type} · {self.aspect_ratio} · "
            f"{self.concurrency} luồng · engine={ENGINE_LABEL.get(engine, engine)} · seed chung={self.seed}"
        )
        if warning:
            self.log(warning, "warn")

        sem = asyncio.Semaphore(self.concurrency)
        slots: asyncio.Queue = asyncio.Queue()
        for i in range(1, self.concurrency + 1):
            slots.put_nowait(i)

        self._tasks = [asyncio.create_task(self._process(s, engine, sem, slots)) for s in self.scenes.values()]
        results = await asyncio.gather(*self._tasks, return_exceptions=True)

        ok = sum(1 for r in results if r is True)
        failed = sum(1 for r in results if r is False)
        if engine == "cloudflare":
            u = cf_usage.snapshot()
            self.log(f"Cloudflare hôm nay: ~{u['used']:,.0f}/{u['limit']:,.0f} neuron ({u['images']} ảnh, "
                     "reset 7h sáng giờ VN)")
        if self._stopped:
            self.log(f"Đã dừng tiến trình. Thành công {ok}, lỗi {failed}, bỏ dở {len(results) - ok - failed}.", "warn")
            self.set_status("stopped")
        else:
            level = "success" if failed == 0 else "warn"
            self.log(f"Đã xử lý xong toàn bộ phân cảnh: {ok} thành công, {failed} lỗi.", level)
            self.set_status("done")


class JobManager:
    def __init__(self):
        self.jobs: OrderedDict[str, Job] = OrderedDict()
        self._global_subs: set[asyncio.Queue] = set()

    def create(self, **kwargs) -> Job:
        return self.add(Job(**kwargs))

    def add(self, job: BaseTask) -> BaseTask:
        self.jobs[job.id] = job
        while len(self.jobs) > MAX_JOBS_KEPT:
            old_id, old = next(iter(self.jobs.items()))
            if old.status == "running":
                break
            self.jobs.pop(old_id)
        job.start()
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def stop_all(self) -> None:
        for j in self.jobs.values():
            j.stop()

    # kênh /ws chung: theo dõi mọi job
    def broadcast(self, event: dict) -> None:
        for q in list(self._global_subs):
            q.put_nowait(event)

    def subscribe_all(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._global_subs.add(q)
        return q

    def unsubscribe_all(self, q: asyncio.Queue) -> None:
        self._global_subs.discard(q)


manager = JobManager()
