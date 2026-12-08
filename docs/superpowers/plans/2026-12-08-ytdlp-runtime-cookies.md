# YouTube yt-dlp JS Runtime, Error Clarity & Optional Cookies Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tự động dùng `node` làm JS runtime cho `yt-dlp`, hiển thị thông báo tiếng Việt rõ ràng khi YouTube giới hạn `429`/yêu cầu xác minh bot, và hỗ trợ cấu hình tùy chọn file `cookies.txt` qua `VOICE_EVAL_YTDLP_COOKIES_FILE`.

**Architecture:** Cập nhật `youtube_service.py` để chèn `--js-runtimes node:<path>` (nếu có `node`) và `--cookies <path>` (nếu người dùng cấu hình), đồng thời chuẩn hóa thông báo lỗi `429`/anti-bot trong `_run_tool`; nối `Settings.ytdlp_cookies_file` từ `config.py` qua `EvaluationWorker` trong `worker.py` mà vẫn tương thích ngược với các mock hiện có.

**Tech Stack:** Python 3.12 (`pydantic-settings`, `yt-dlp`, `pytest`), FastAPI backend trong `voice-evaluator/backend/`.

**Spec:** `docs/superpowers/specs/2026-12-08-ytdlp-runtime-cookies-design.md`

---

## Global Constraints

- Biến môi trường cấu hình cookie: `VOICE_EVAL_YTDLP_COOKIES_FILE` (ánh xạ tới `Settings.ytdlp_cookies_file: Path | None = None`).
- Chỉ truyền `--js-runtimes node:<path>` khi `shutil.which("node")` tìm thấy; chỉ truyền `--cookies <path>` khi `cookies_file` được cấu hình và tồn tại dạng file.
- Không tự đọc cookie trình duyệt (`--cookies-from-browser`), không vượt CAPTCHA/anti-bot.
- Giữ nguyên 100% 47 backend tests hiện có; không chỉnh sửa `sessions/` hay `Pose-App/`.

## Review Focus

1. **Máy không có `node` trên `PATH`:** `_resolve_js_runtime_args()` trả về `[]` và lệnh `yt-dlp` vẫn chạy bình thường *(tested in Task 1)*.
2. **`VOICE_EVAL_YTDLP_COOKIES_FILE` trỏ tới đường dẫn không tồn tại:** Báo `YouTubeError` rõ ràng ngay trước khi chạy subprocess `yt-dlp` *(tested in Task 1)*.
3. **YouTube trả đồng thời `HTTP Error 429` và `Sign in to confirm you're not a bot`:** Trả thông báo tiếng Việt súc tích có gợi ý tab `Tải file Audio`, `Đoạn văn tiếng Anh` và `VOICE_EVAL_YTDLP_COOKIES_FILE`; các lỗi khác (như `Video unavailable`) vẫn giữ nguyên chi tiết gốc *(tested in Task 1)*.
4. **`worker.py` truyền `cookies_file` xuống `download_youtube_audio`:** Không làm vỡ mock `fake_yt(url, dest_dir, mid, start_sec, end_sec)` 5 tham số hiện có trong `test_shadowing_api.py` *(tested in Task 2)*.

---

## File Structure

- `voice-evaluator/backend/app/config.py:12-20` — Thêm `ytdlp_cookies_file: Path | None = None` vào `Settings`.
- `voice-evaluator/backend/app/services/youtube_service.py:101-195` — Thêm `_resolve_js_runtime_args`, `_resolve_cookies_args`, `_format_tool_error`, và tham số `cookies_file: Path | None = None` cho `download_youtube_audio`.
- `voice-evaluator/backend/app/worker.py:373-386` — Truyền `cookies_file=self.settings.ytdlp_cookies_file` khi được cấu hình.
- `voice-evaluator/backend/tests/test_youtube_and_tts.py` — Thêm test cho JS runtime, cookies validation và thông báo lỗi 429/bot-check.
- `voice-evaluator/backend/tests/test_shadowing_api.py` — Thêm test kiểm tra `Settings.ytdlp_cookies_file` được truyền tới `download_youtube_audio`.

---

### Task 1: `youtube_service.py` — Auto `--js-runtimes node`, Optional `--cookies` Validation & Friendly Errors

**Files:**
- Modify: `voice-evaluator/backend/app/services/youtube_service.py:101-195`
- Test: `voice-evaluator/backend/tests/test_youtube_and_tts.py`

**Interfaces:**
- Consumes: `YouTubeError`, `_resolve_yt_dlp_cmd`, `_run_tool`, `download_youtube_audio` từ `youtube_service.py`.
- Produces:
  - `_resolve_js_runtime_args() -> list[str]`
  - `_resolve_cookies_args(cookies_file: Path | None) -> list[str]`
  - `_format_tool_error(tool_label: str, stderr: str) -> str`
  - `download_youtube_audio(url: str, dest_dir: Path, material_id: str, start_sec: float = 0.0, end_sec: float | None = None, cookies_file: Path | None = None) -> tuple[Path, float, bool, str | None]`

- [ ] **Step 1: Viết failing tests trong `voice-evaluator/backend/tests/test_youtube_and_tts.py`**

```python
def test_js_runtime_and_cookies_args(monkeypatch, tmp_path: Path):
    recorded_cmds: list[list[str]] = []

    def fake_run(cmd, capture_output=True, text=True, check=False):
        recorded_cmds.append(cmd)
        if "--dump-single-json" in cmd:
            return MagicMock(returncode=0, stdout=json.dumps({"title": "Clip", "duration": 20.0}), stderr="")
        if "yt-dlp" in Path(cmd[0]).name or "yt_dlp" in cmd:
            out_idx = cmd.index("-o") + 1
            Path(cmd[out_idx].replace("%(ext)s", "m4a")).write_bytes(b"m4a")
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[0] == "ffmpeg":
            _write_silence_wav(Path(cmd[-1]), duration_sec=5.0)
            return MagicMock(returncode=0, stdout="", stderr="")
        if cmd[0] == "ffprobe":
            return MagicMock(returncode=0, stdout="5.0\n", stderr="")
        raise AssertionError(f"Unexpected cmd: {cmd}")

    monkeypatch.setattr("app.services.youtube_service.subprocess.run", fake_run)
    monkeypatch.setattr("app.services.youtube_service.shutil.which", lambda name: "/usr/local/bin/node" if name == "node" else None)

    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    download_youtube_audio("https://youtu.be/abc123", tmp_path / "out", "m1", cookies_file=cookies)

    yt_cmds = [c for c in recorded_cmds if "--dump-single-json" in c or "-f" in c]
    assert len(yt_cmds) == 2
    for c in yt_cmds:
        assert "--js-runtimes" in c and "node:/usr/local/bin/node" in c
        assert "--cookies" in c and str(cookies) in c

    with pytest.raises(YouTubeError, match="cookies"):
        download_youtube_audio("https://youtu.be/abc123", tmp_path / "out2", "m2", cookies_file=tmp_path / "missing.txt")


def test_youtube_friendly_error_on_429_and_bot_check(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(
        "app.services.youtube_service.subprocess.run",
        lambda *a, **kw: MagicMock(
            returncode=1,
            stdout="",
            stderr="WARNING: [youtube] HTTP Error 429: Too Many Requests\nERROR: Sign in to confirm you're not a bot.",
        ),
    )
    with pytest.raises(YouTubeError) as exc_info:
        download_youtube_audio("https://youtu.be/bot", tmp_path, "mat-bot")
    msg = str(exc_info.value)
    assert "Tải file Audio" in msg
    assert "VOICE_EVAL_YTDLP_COOKIES_FILE" in msg
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_youtube_and_tts.py -v`
  - Expected: FAIL (`TypeError: download_youtube_audio() got an unexpected keyword argument 'cookies_file'`).

- [ ] **Step 3: Implement `_resolve_js_runtime_args`, `_resolve_cookies_args`, `_format_tool_error` và cập nhật `download_youtube_audio` trong `youtube_service.py`**
  - `_resolve_js_runtime_args()`: dùng `shutil.which("node")`, trả `["--js-runtimes", f"node:{node_path}"]` nếu tìm thấy, ngược lại `[]`.
  - `_resolve_cookies_args(cookies_file: Path | None)`: nếu `None` trả `[]`; nếu không tồn tại hoặc không phải file thì raise `YouTubeError(f"Không tìm thấy file cookies yt-dlp tại: {cookies_file}")`; ngược lại trả `["--cookies", str(cookies_file)]`.
  - `_format_tool_error(tool_label: str, stderr: str)`: khi `tool_label == "yt-dlp"` và `stderr.lower()` chứa `"sign in to confirm"` / `"not a bot"` / `"http error 429"` / `"too many requests"`, trả thông báo tiếng Việt ngắn gọn hướng dẫn dùng tab **Tải file Audio**, **Đoạn văn tiếng Anh**, hoặc cấu hình `VOICE_EVAL_YTDLP_COOKIES_FILE`. Ngược lại giữ nguyên `f"{tool_label} thất bại: {detail}"`.
  - Gắn `extra_yt_args = [*_resolve_js_runtime_args(), *_resolve_cookies_args(cookies_file)]` vào cả `meta_cmd` và `dl_cmd`.

- [ ] **Step 4: Chạy test xác nhận PASS và Commit**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_youtube_and_tts.py -v`
  - Expected: `9 passed`.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/services/youtube_service.py voice-evaluator/backend/tests/test_youtube_and_tts.py
    git commit -m "fix(youtube): auto-configure node runtime, optional cookies and clearer errors"
    ```

---

### Task 2: Wire `Settings.ytdlp_cookies_file` into `EvaluationWorker` + Restart Server

**Files:**
- Modify: `voice-evaluator/backend/app/config.py:12-20`
- Modify: `voice-evaluator/backend/app/worker.py:373-386`
- Modify: `voice-evaluator/backend/tests/test_shadowing_api.py:163-210`

**Interfaces:**
- Consumes: `Settings` (`config.py`), `download_youtube_audio(..., cookies_file=...)` (Task 1).
- Produces: `Settings.ytdlp_cookies_file: Path | None = None` (`VOICE_EVAL_YTDLP_COOKIES_FILE`).

- [ ] **Step 1: Viết failing test trong `voice-evaluator/backend/tests/test_shadowing_api.py`**

```python
def test_shadowing_youtube_passes_configured_cookies_file(monkeypatch, tmp_path: Path):
    cookies = tmp_path / "yt_cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n")
    seen_kwargs: list[dict] = []

    def fake_yt(url: str, dest_dir: Path, mid: str, start_sec: float = 0.0, end_sec=None, **kwargs):
        seen_kwargs.append(kwargs)
        dest_dir.mkdir(parents=True, exist_ok=True)
        out = dest_dir / f"{mid}.wav"
        out.write_bytes(b"RIFF")
        return out, 5.0, False, "Video"

    monkeypatch.setattr("app.main.check_ollama_health", lambda url: (True, [], None))
    monkeypatch.setattr("app.worker.download_youtube_audio", fake_yt)
    monkeypatch.setattr(
        "app.worker.transcribe_audio",
        lambda wav, model: TranscriptResult(
            text="Hello.",
            words=[WordItem(index=0, word="Hello.", start=0.1, end=0.5, probability=0.9)],
        ),
    )

    cfg = _settings(tmp_path)
    cfg.ytdlp_cookies_file = cookies
    with TestClient(create_app(cfg)) as client:
        res = client.post("/api/shadowing/materials/youtube", json={"url": "https://youtu.be/abc123"})
        assert res.status_code == 202
        mid = res.json()["id"]
        for _ in range(30):
            mat = client.get(f"/api/shadowing/materials/{mid}").json()
            if mat["status"] in ("ready", "failed"):
                break
            time.sleep(0.05)
        assert mat["status"] == "ready"
        assert seen_kwargs == [{"cookies_file": cookies}]
```

- [ ] **Step 2: Chạy test để xác nhận FAIL**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests/test_shadowing_api.py::test_shadowing_youtube_passes_configured_cookies_file -v`
  - Expected: FAIL (`AttributeError: 'Settings' object has no attribute 'ytdlp_cookies_file'`).

- [ ] **Step 3: Implement `Settings.ytdlp_cookies_file` và truyền từ `worker.py`**
  - Trong `config.py`: thêm `ytdlp_cookies_file: Path | None = None` vào `Settings`.
  - Trong `worker.py` (`_process_shadowing_material`): nếu `self.settings.ytdlp_cookies_file is not None`, gọi `asyncio.to_thread(download_youtube_audio, ..., cookies_file=self.settings.ytdlp_cookies_file)`; ngược lại gọi theo 5 tham số như cũ để tương thích mọi mock không có `**kwargs`.

- [ ] **Step 4: Chạy toàn bộ test suite Backend + Commit + Khởi động lại `./voice-evaluator/start.sh`**
  - Run: `PYTHONPATH=voice-evaluator/backend voice-evaluator/backend/.venv/bin/pytest voice-evaluator/backend/tests -v`
  - Expected: Toàn bộ backend tests (`50 passed`) đều PASS.
  - Commit:
    ```bash
    git add voice-evaluator/backend/app/config.py voice-evaluator/backend/app/worker.py voice-evaluator/backend/tests/test_shadowing_api.py
    git commit -m "feat(shadowing): wire VOICE_EVAL_YTDLP_COOKIES_FILE into worker"
    ```
  - Khởi động lại `./voice-evaluator/start.sh` để backend nhận mã nguồn mới.
