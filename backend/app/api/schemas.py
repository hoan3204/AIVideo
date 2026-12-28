"""Schema (Pydantic) cho request của các API sản xuất video — tự validate dữ liệu đầu vào."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core import config
from app.services import voice


class ScriptMeta(BaseModel):
    """Kịch bản gắn với lô ảnh (từ tab Tạo Kịch Bản AI) -> lưu vào bảng projects/scenes."""
    title: str | None = Field(None, max_length=300)
    topic: str | None = Field(None, max_length=2000)
    language: str | None = Field(None, max_length=8)
    style: str | None = Field(None, max_length=40)
    source: str | None = Field(None, max_length=20)
    narrations: list[str] | None = Field(None, max_length=500)
    character_sheet: str | None = Field(None, max_length=2000)
    # Kịch bản nhập từ JSON đã được lưu nháp -> lô ảnh sẽ thay thế dự án nháp này
    draft_project_id: str | None = Field(None, pattern=r"^[a-f0-9]{12}$")


class JobRequest(BaseModel):
    prompts: list[str] = Field(min_length=1, max_length=500)
    model: str = Field("cf-flux-schnell", max_length=60)  # = độ dài cột projects.model
    script: ScriptMeta | None = None
    media_type: Literal["image", "video"] = "image"
    aspect_ratio: Literal["16:9", "9:16"] = "16:9"
    concurrency: int = Field(3, ge=1, le=config.MAX_CONCURRENCY)
    # Seed dùng chung cho mọi cảnh của lô (giữ khuôn mặt nhân vật); bỏ trống -> tự sinh theo character_sheet
    seed: int | None = Field(None, ge=1, le=2**31 - 1)

    @field_validator("prompts")
    @classmethod
    def _clean(cls, v: list[str]) -> list[str]:
        v = [p.strip() for p in v if p and p.strip()]
        if not v:
            raise ValueError("Danh sách prompt rỗng")
        return v


class ScriptRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=2000)
    num_scenes: int = Field(5, ge=1, le=30)
    language: Literal["vi", "en"] = "vi"
    style: str = "storytelling"


class ImportScene(BaseModel):
    scene_number: int | None = None
    narration: str = Field(min_length=1, max_length=5000)
    image_prompt: str = Field(min_length=1, max_length=4000)

    @field_validator("narration", "image_prompt")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("không được để trống")
        return v


class ScriptImport(BaseModel):
    """Kịch bản tự viết bên ngoài (VD: Claude Web) dán vào dưới dạng JSON."""
    title: str = Field(min_length=1, max_length=300)
    scenes: list[ImportScene] = Field(min_length=1, max_length=500)
    language: Literal["vi", "en"] = "vi"
    topic: str | None = Field(None, max_length=2000)
    character_sheet: str | None = Field(None, max_length=2000)


class VoiceItem(BaseModel):
    index: int = Field(ge=1, le=999)
    text: str = Field(min_length=1, max_length=5000)


class VoiceRequest(BaseModel):
    project_id: str | None = Field(None, pattern=r"^[a-f0-9]{12}$")
    items: list[VoiceItem] = Field(min_length=1, max_length=500)
    voice: str = "vi-VN-HoaiMyNeural"
    rate: int = Field(0, ge=-50, le=50)
    concurrency: int = Field(3, ge=1, le=8)
    trim_silence: bool = True  # cắt khoảng lặng ngay sau khi đọc từng cảnh

    @field_validator("voice")
    @classmethod
    def _voice(cls, v: str) -> str:
        if v not in voice.VOICE_IDS:
            raise ValueError("Giọng đọc không hợp lệ")
        return v

    @field_validator("items")
    @classmethod
    def _items(cls, v: list[VoiceItem]) -> list[VoiceItem]:
        v = [VoiceItem(index=i.index, text=" ".join(i.text.split())) for i in v if i.text.strip()]
        if not v:
            raise ValueError("Không có lời thoại nào")
        if len({i.index for i in v}) != len(v):
            raise ValueError("Số thứ tự cảnh bị trùng")
        return v


class RenderRequest(BaseModel):
    project_id: str = Field(pattern=r"^[a-f0-9]{12}$")
    aspect_ratio: Literal["auto", "16:9", "9:16"] = "auto"
    subtitles: bool = True
    motion: bool = True
    concurrency: int = Field(config.RENDER_CONCURRENCY, ge=1, le=4)
    # ---- Viral Shorts: mỗi mục một công tắc (tắt hết = pipeline ghép video cũ) ----
    shots: bool = False          # chia cảnh > 3s thành shot 1,5-2,5s với khung khác nhau
    transitions: bool = False    # xfade theo cảm xúc (flash, glitch, zoom-blur, whip pan, fade đen)
    viral_subs: bool = False     # phụ đề .ass 2-4 chữ, chữ to viền đen, tô vàng từ khoá
    fx: bool = False             # film grain + vignette + letterbox + lớp bụi/mưa (screen)
    shake: bool = False          # camera shake + punch-in 1,1x ở câu hook và câu twist
    audio_mix: bool = False      # nhạc nền ducking (sidechain) + whoosh/boom
    trim_silence: bool = False   # cắt khoảng lặng đầu/cuối, giữ video < 60s (atempo ≤ 1,15x)
    hook_frame: bool = False     # 0,5s đầu: ảnh mạnh nhất + chữ hook lớn, không fade
    progress_bar: bool = False   # thanh tiến trình mỏng ở mép trên
    music_dir: str | None = Field(None, max_length=80, pattern=r"^[\w\- .]*$")  # thư mục con trong assets/music
    sfx_dir: str | None = Field(None, max_length=80, pattern=r"^[\w\- .]*$")    # thư mục con trong assets/sfx


class ProjectPatch(BaseModel):
    title: str = Field(min_length=1, max_length=300)
