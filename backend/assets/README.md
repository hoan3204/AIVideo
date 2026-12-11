# Thư viện cho preset "Viral Shorts" (tab Ghép Video Hậu Kỳ)

- `music/` — nhạc nền (.mp3 .wav .m4a .ogg .aac .flac). Mỗi **thư mục con** là một lựa chọn trên giao diện
  (VD: `music/horror/`, `music/epic/`); app chọn ngẫu nhiên 1 bài (ổn định theo dự án), tự chuẩn hoá
  âm lượng và ép nhỏ ~15 dB mỗi khi có giọng đọc.
- `sfx/` — hiệu ứng âm thanh: file tên bắt đầu bằng `whoosh` (chuyển cảnh) và `boom` (câu hook / twist).
  Không chọn thư mục nào hoặc thiếu file -> app dùng âm thanh tự tổng hợp sẵn.
- `overlays/` — video lớp phủ bụi / hạt sáng / mưa (.mp4 .mov .webm), nền đen, hoà trộn kiểu *screen*.
  Không có file -> app tự sinh lớp hạt bụi lấp lánh.

Chỉ dùng nhạc / SFX bạn có quyền sử dụng (VD: YouTube Audio Library, Pixabay Music).
