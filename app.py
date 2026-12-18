import json
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Sequence

from tray import Win32TrayIcon

POLL_INTERVAL_MS = 400
MAX_INPUT_CHARS = 12000
MAX_HISTORY_TURNS = 30
_BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ICON_PATH = os.path.join(_BASE_DIR, "uet_logo.ico")
SYSTEM_PROMPT = (
    "Giải bài code sau (hoặc sửa code/lỗi dựa trên ngữ cảnh trước đó) bằng cùng ngôn ngữ với đề bài:\n"
    "1. Đọc kỹ đề bài, định dạng Input/Output và các ràng buộc (constraints).\n"
    "2. Chỉ được dùng kiến thức trong chương trình Python nhập môn sau:\n"
    "   - Toán tử, biểu thức, nhập - xuất (input/print)\n"
    "   - Câu lệnh điều kiện (if/elif/else)\n"
    "   - Vòng lặp (for, while)\n"
    "   - Hàm, đặc tả và kiểm thử\n"
    "   - Lists, Tuples, Dictionaries, Iterable và Sets, xử lý chuỗi cơ bản\n"
    "   - Tìm kiếm và sắp xếp\n"
    "   - Lớp, phương thức và lớp con\n"
    "   - Đệ quy\n"
    "   - Ngoại lệ & gỡ lỗi (try/except)\n"
    "   - Đọc/ghi tệp\n"
    "3. Viết code thật đơn giản, dễ hiểu đúng phong cách người mới bắt đầu nhưng vẫn hiệu quả và chạy đúng; KHÔNG gọi/import thêm thư viện nếu có thể tự viết trực tiếp.\n"
    "4. Tự kiểm tra code với mọi test case ví dụ (Input -> Output) và các trường hợp biên (edge cases) xem đã chạy đúng hoàn toàn chưa.\n"
    "5. Nếu có code lỗi, kết quả sai test case hoặc thông báo lỗi được gửi tiếp, hãy chỉ rõ nguyên nhân sai và sửa lại code hoàn chỉnh.\n"
    "6. Trả lời ngắn gọn, rõ ràng, kèm code sạch đúng chuẩn Input/Output để dùng ngay."
)

PROVIDERS: dict[str, tuple[str, str]] = {
    "Gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
        "gemini-3.5-flash-lite",
    ),
    "OpenAI": (
        "https://api.openai.com/v1/chat/completions",
        "gpt-4o-mini",
    ),
}


def normalize_text(text: str) -> str:
    """Normalize line endings so Windows CRLF roundtrips do not retrigger polling."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def validate_config(url: str, api_key: str, model: str) -> tuple[str, str, str]:
    """Validate API endpoint, key, and model before sending clipboard data."""
    clean_url = url.strip()
    clean_key = api_key.strip()
    clean_model = model.strip()
    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("API URL phải bắt đầu bằng http:// hoặc https://")
    if not clean_model:
        raise ValueError("Chưa nhập tên Model.")
    is_local = parsed.hostname in ("localhost", "127.0.0.1")
    if not clean_key and not is_local:
        raise ValueError("Chưa nhập API Key.")
    return clean_url, clean_key, clean_model


def _extract_error_detail(raw_body: str, fallback: str) -> str:
    try:
        parsed = json.loads(raw_body)
        if isinstance(parsed, list) and parsed:
            parsed = parsed[0]
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict) and isinstance(err.get("message"), str):
                return err["message"].strip()
    except (json.JSONDecodeError, TypeError):
        pass
    collapsed = " ".join(raw_body.split())
    return collapsed[:300] if collapsed else fallback


TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}


def call_chat_api(
    url: str,
    api_key: str,
    model: str,
    content: str,
    timeout: float = 45.0,
    history: Sequence[dict[str, str]] | None = None,
    retries: int = 2,
    retry_delay: float = 1.5,
) -> str:
    """Send clipboard text (with optional recent history) to an OpenAI-compatible endpoint."""
    clean_url, clean_key, clean_model = validate_config(url, api_key, model)
    messages: list[dict[str, str]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": content})
    payload = {
        "model": clean_model,
        "messages": messages,
    }
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "ClipboardAISolver/1.0",
    }
    if clean_key:
        headers["Authorization"] = f"Bearer {clean_key}"

    body_bytes = json.dumps(payload).encode("utf-8")
    raw = ""
    for attempt in range(retries + 1):
        req = urllib.request.Request(
            clean_url,
            data=body_bytes,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="replace")
            if exc.code in TRANSIENT_HTTP_CODES and attempt < retries:
                time.sleep(retry_delay * (attempt + 1))
                continue
            detail = _extract_error_detail(raw_err, str(exc.reason))
            raise RuntimeError(f"Lỗi API ({exc.code}): {detail}") from exc
        except TimeoutError as exc:
            raise RuntimeError("Quá thời gian chờ phản hồi API (timeout).") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise RuntimeError("Quá thời gian chờ phản hồi API (timeout).") from exc
            raise RuntimeError(f"Lỗi kết nối API: {exc.reason}") from exc

    try:
        data = json.loads(raw)
        answer = data["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Phản hồi API không đúng định dạng chat completions.") from exc

    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("AI trả về nội dung rỗng.")
    return answer.strip()


class ClipboardWatcher:
    """Tracks clipboard changes and prevents self-trigger loops after writing answers."""

    def __init__(
        self,
        max_chars: int = MAX_INPUT_CHARS,
        max_history_turns: int = MAX_HISTORY_TURNS,
    ) -> None:
        self.max_chars = max_chars
        self.max_history_turns = max_history_turns
        self.running = False
        self.in_flight = False
        self.last_clipboard: str | None = None
        self.last_answer: str | None = None
        self.history: list[dict[str, str]] = []
        self._history_epoch = 0
        self._pending_epoch = 0

    def clear_history(self) -> None:
        self.history.clear()
        self._history_epoch += 1

    @property
    def history_turns(self) -> int:
        return len(self.history) // 2

    def start(self, current_clipboard: str | None) -> None:
        """Enable watching and ignore whatever text is already in the clipboard."""
        self.running = True
        self.last_clipboard = (
            normalize_text(current_clipboard) if current_clipboard is not None else None
        )

    def stop(self) -> None:
        self.running = False

    def begin_retry(self) -> bool:
        if not self.running or self.in_flight:
            return False
        self.in_flight = True
        self._pending_epoch = self._history_epoch
        return True

    def poll(self, current_clipboard: str | None) -> str | None:
        """Return new clipboard text to solve, or None when unchanged/busy/ignored."""
        if not self.running or self.in_flight or current_clipboard is None:
            return None
        norm = normalize_text(current_clipboard)
        if norm == self.last_clipboard:
            return None
        self.last_clipboard = norm
        if not norm.strip():
            return None
        if self.last_answer is not None and norm == normalize_text(self.last_answer):
            return None
        if len(norm) > self.max_chars:
            raise ValueError(
                f"Nội dung quá dài ({len(norm)} > {self.max_chars} ký tự), đã bỏ qua."
            )
        self.in_flight = True
        self._pending_epoch = self._history_epoch
        return norm

    def finish(
        self,
        source_text: str,
        answer: str | None,
        current_clipboard: str | None,
        write_fn: Callable[[str], None],
    ) -> bool:
        """Write AI solution back unless paused or user copied something newer."""
        self.in_flight = False
        if not self.running or not answer or not answer.strip():
            return False
        if (
            current_clipboard is not None
            and normalize_text(current_clipboard) != source_text
        ):
            return False
        clean_answer = answer.strip()
        write_fn(clean_answer)
        self.last_answer = clean_answer
        self.last_clipboard = normalize_text(clean_answer)
        if self._pending_epoch == self._history_epoch and self.max_history_turns > 0:
            self.history.append({"role": "user", "content": source_text})
            self.history.append({"role": "assistant", "content": clean_answer})
            self.history = self.history[-(self.max_history_turns * 2) :]
        return True


def _default_config_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "ClipboardAISolver", "config.json")


def load_saved_config(path: str) -> dict[str, str]:
    """Load saved UI settings from disk, returning empty dict on missing or corrupt JSON."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)}


def save_config(path: str, provider: str, url: str, model: str, api_key: str) -> None:
    """Persist provider, endpoint, model, and API key locally."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    data = {
        "provider": provider,
        "url": url.strip(),
        "model": model.strip(),
        "api_key": api_key.strip(),
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def _default_settings() -> tuple[str, str]:
    if os.environ.get("OPENAI_API_KEY") and not os.environ.get("GEMINI_API_KEY"):
        return "OpenAI", os.environ["OPENAI_API_KEY"]
    key = os.environ.get("AI_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
    return "Gemini", key


class ClipboardSolverApp:
    """Minimal Tkinter GUI that watches the clipboard and copies AI solutions back."""

    def __init__(
        self,
        root: tk.Tk,
        config_path: str | None = None,
        enable_tray: bool = True,
    ) -> None:
        self.root = root
        self.root.title("Clipboard AI Solver")
        self.root.geometry("640x480")
        self.root.minsize(540, 380)
        if os.path.isfile(ICON_PATH):
            try:
                self.root.iconbitmap(ICON_PATH)
            except tk.TclError:
                pass
        self.watcher = ClipboardWatcher()
        self._poll_job: str | None = None
        self._last_failed_text: str | None = None
        self._closed = False
        self.tray: Win32TrayIcon | None = None
        self.config_path = config_path or _default_config_path()

        saved = load_saved_config(self.config_path)
        default_provider, default_key = _default_settings()
        provider = saved.get("provider", default_provider)
        if provider not in PROVIDERS:
            provider = default_provider
        default_url, default_model = PROVIDERS[provider]

        self.provider_var = tk.StringVar(value=provider)
        self.url_var = tk.StringVar(
            value=saved.get("url") or os.environ.get("AI_BASE_URL", default_url)
        )
        self.model_var = tk.StringVar(
            value=saved.get("model") or os.environ.get("AI_MODEL", default_model)
        )
        self.key_var = tk.StringVar(value=saved.get("api_key") or default_key)
        initial_status = (
            "Đã tải cấu hình — bấm Bắt đầu theo dõi."
            if self.key_var.get().strip()
            else "Đang dừng — nhập API Key rồi bấm Bắt đầu."
        )
        self.status_var = tk.StringVar(value=initial_status)

        self._build_ui()
        if enable_tray and sys.platform == "win32":
            self._init_tray()
        if self.tray is None:
            self.hide_btn.configure(state=tk.DISABLED)
        self.root.bind("<Unmap>", self._on_unmap)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        frame = ttk.Frame(self.root, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(6, weight=1)

        ttk.Label(frame, text="Nhà cung cấp:").grid(row=0, column=0, sticky="w", pady=4)
        provider_box = ttk.Combobox(
            frame,
            textvariable=self.provider_var,
            values=list(PROVIDERS.keys()),
            state="readonly",
        )
        provider_box.grid(row=0, column=1, sticky="ew", pady=4)
        provider_box.bind("<<ComboboxSelected>>", self._on_provider_change)

        ttk.Label(frame, text="API URL:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.url_var).grid(
            row=1, column=1, sticky="ew", pady=4
        )

        ttk.Label(frame, text="Model:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.model_var).grid(
            row=2, column=1, sticky="ew", pady=4
        )

        ttk.Label(frame, text="API Key:").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.key_var, show="*").grid(
            row=3, column=1, sticky="ew", pady=4
        )

        controls = ttk.Frame(frame)
        controls.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 4))
        self.toggle_btn = ttk.Button(
            controls, text="Bắt đầu theo dõi", command=self.toggle
        )
        self.toggle_btn.pack(side=tk.LEFT)
        self.clear_btn = ttk.Button(
            controls,
            text=f"Xóa nhớ (0/{MAX_HISTORY_TURNS})",
            command=self.clear_history,
        )
        self.clear_btn.pack(side=tk.LEFT, padx=(6, 0))
        self.retry_btn = ttk.Button(
            controls,
            text="Thử lại",
            command=self.retry_last,
            state=tk.DISABLED,
        )
        self.retry_btn.pack(side=tk.LEFT, padx=(6, 0))
        self.hide_btn = ttk.Button(
            controls,
            text="Ẩn xuống khay",
            command=self.hide_to_tray,
        )
        self.hide_btn.pack(side=tk.LEFT, padx=(6, 0))

        ttk.Label(frame, textvariable=self.status_var).grid(
            row=5, column=0, columnspan=2, sticky="ew", pady=(0, 6)
        )

        log_frame = ttk.Frame(frame)
        log_frame.grid(row=6, column=0, columnspan=2, sticky="nsew")
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_box = tk.Text(log_frame, wrap=tk.WORD, state=tk.DISABLED, height=14)
        self.log_box.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.log_box.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_box.configure(yscrollcommand=scroll.set)

    def _schedule_ui(self, fn: Callable[[], None]) -> None:
        if not self._closed:
            try:
                self.root.after(0, fn)
            except (RuntimeError, tk.TclError):
                pass

    def _init_tray(self) -> None:
        tray = Win32TrayIcon(
            icon_path=ICON_PATH if os.path.isfile(ICON_PATH) else "",
            tip="Clipboard AI Solver - Đang dừng",
            on_show=lambda: self._schedule_ui(self.show_from_tray),
            on_toggle=lambda: self._schedule_ui(self.toggle),
            on_exit=lambda: self._schedule_ui(self._on_close),
            is_running=lambda: self.watcher.running,
        )
        if tray.start():
            self.tray = tray
        else:
            tray.stop()

    def hide_to_tray(self) -> None:
        if self._closed or self.tray is None:
            return
        self.root.withdraw()

    def show_from_tray(self) -> None:
        if self._closed:
            return
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()

    def _on_unmap(self, event: object) -> None:
        widget = getattr(event, "widget", None)
        if (
            widget is self.root
            and not self._closed
            and self.tray is not None
            and self.root.state() == "iconic"
        ):
            self.hide_to_tray()

    def _update_history_btn(self) -> None:
        self.clear_btn.configure(
            text=f"Xóa nhớ ({self.watcher.history_turns}/{self.watcher.max_history_turns})"
        )

    def clear_history(self) -> None:
        self.watcher.clear_history()
        self._update_history_btn()
        if self.watcher.running:
            self.status_var.set("Đã xóa ngữ cảnh — đang theo dõi clipboard...")
        else:
            self.status_var.set("Đã xóa ngữ cảnh hội thoại.")

    def _save_settings(self) -> None:
        try:
            save_config(
                self.config_path,
                self.provider_var.get(),
                self.url_var.get(),
                self.model_var.get(),
                self.key_var.get(),
            )
        except OSError:
            pass

    def _on_provider_change(self, _event: object) -> None:
        url, model = PROVIDERS[self.provider_var.get()]
        self.url_var.set(url)
        self.model_var.set(model)

    def _read_clipboard(self) -> str | None:
        try:
            return self.root.clipboard_get()
        except tk.TclError:
            return None

    def _write_clipboard(self, text: str) -> None:
        last_err: tk.TclError | None = None
        for attempt in range(3):
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(text)
                self.root.update()
                return
            except tk.TclError as exc:
                last_err = exc
                time.sleep(0.05 * (attempt + 1))
        if last_err is not None:
            raise last_err

    def _show_log(
        self, heading: str, body: str, keep_existing: bool = False
    ) -> None:
        self.log_box.configure(state=tk.NORMAL)
        if keep_existing:
            self.log_box.insert("1.0", f"[{heading}]\n{body}\n\n")
        else:
            self.log_box.delete("1.0", tk.END)
            self.log_box.insert(tk.END, f"[{heading}]\n{body}")
        self.log_box.configure(state=tk.DISABLED)

    def toggle(self) -> None:
        if self.watcher.running:
            self.watcher.stop()
            if self._poll_job is not None:
                self.root.after_cancel(self._poll_job)
                self._poll_job = None
            self.toggle_btn.configure(text="Bắt đầu theo dõi")
            self.status_var.set("Đã dừng.")
            if self.tray is not None:
                self.tray.update_tip("Clipboard AI Solver - Đang dừng")
            return

        try:
            validate_config(self.url_var.get(), self.key_var.get(), self.model_var.get())
        except ValueError as exc:
            self.status_var.set(str(exc))
            return

        self._save_settings()
        self.watcher.start(self._read_clipboard())
        self.toggle_btn.configure(text="Dừng theo dõi")
        self.status_var.set("Đang theo dõi clipboard...")
        if self.tray is not None:
            self.tray.update_tip("Clipboard AI Solver - Đang theo dõi")
        self._schedule_poll()

    def _schedule_poll(self) -> None:
        if self._poll_job is not None:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None
        if self.watcher.running and not self._closed:
            self._poll_job = self.root.after(POLL_INTERVAL_MS, self._poll_tick)

    def _poll_tick(self) -> None:
        self._poll_job = None
        if not self.watcher.running or self._closed:
            return
        try:
            text = self.watcher.poll(self._read_clipboard())
        except ValueError as exc:
            self.status_var.set(str(exc))
            self._schedule_poll()
            return

        if text is not None:
            self._dispatch_solve(text)
        self._schedule_poll()

    def _dispatch_solve(self, text: str) -> None:
        self._last_failed_text = None
        self.retry_btn.configure(state=tk.DISABLED)
        self.status_var.set("Đang gửi AI giải...")
        self._show_log("Đã đọc từ clipboard", text)
        url = self.url_var.get()
        key = self.key_var.get()
        model = self.model_var.get()
        history_snapshot = list(self.watcher.history)
        threading.Thread(
            target=self._solve_worker,
            args=(text, url, key, model, history_snapshot),
            daemon=True,
        ).start()

    def retry_last(self) -> None:
        if self._closed or not self._last_failed_text:
            return
        if not self.watcher.running:
            self.status_var.set("Hãy bật theo dõi trước khi thử lại.")
            return
        try:
            validate_config(self.url_var.get(), self.key_var.get(), self.model_var.get())
        except ValueError as exc:
            self.status_var.set(str(exc))
            return
        if self.watcher.begin_retry():
            self._save_settings()
            self._dispatch_solve(self._last_failed_text)

    def _solve_worker(
        self,
        text: str,
        url: str,
        key: str,
        model: str,
        history: list[dict[str, str]],
    ) -> None:
        try:
            answer = call_chat_api(url, key, model, text, history=history)
            error = None
        except Exception as exc:
            answer = None
            error = str(exc)
        if not self._closed:
            try:
                self.root.after(0, self._on_solve_done, text, answer, error)
            except (RuntimeError, tk.TclError):
                pass

    def _on_solve_done(
        self, source_text: str, answer: str | None, error: str | None
    ) -> None:
        if self._closed:
            return
        current = self._read_clipboard()
        try:
            wrote = self.watcher.finish(
                source_text, answer, current, self._write_clipboard
            )
        except tk.TclError:
            self.status_var.set(
                "Không ghi được clipboard (app khác đang giữ), xem lời giải bên dưới."
            )
            self._show_log("Lời giải (chưa copy được)", answer or "")
            return
        if wrote:
            # Re-read clipboard in case the OS normalized line endings or whitespace on write.
            actual = self._read_clipboard()
            if actual is not None:
                self.watcher.last_clipboard = normalize_text(actual)
            self.status_var.set("Đã copy lời giải vào clipboard!")
            self._update_history_btn()
            self._show_log("Lời giải đã copy", answer or "")
        elif error:
            self._last_failed_text = source_text
            self.retry_btn.configure(state=tk.NORMAL)
            self.status_var.set("Lỗi gọi API (xem chi tiết bên dưới — bấm Thử lại nếu cần).")
            self._show_log("Lỗi", error, keep_existing=True)
        elif self.watcher.running:
            self.status_var.set("Clipboard đã đổi trong lúc chờ, đang xử lý mục mới...")

    def _on_close(self) -> None:
        self._closed = True
        self._save_settings()
        self.watcher.stop()
        if self._poll_job is not None:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None
        if self.tray is not None:
            self.tray.stop()
            self.tray = None
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    ClipboardSolverApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
