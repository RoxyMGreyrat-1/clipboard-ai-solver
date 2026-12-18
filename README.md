# Clipboard AI Solver

Ứng dụng desktop Windows viết bằng Python (chỉ dùng thư viện chuẩn ở runtime) giúp tự động theo dõi clipboard, gửi nội dung vừa sao chép tới AI qua API chuẩn OpenAI Chat Completions, rồi tự động copy lời giải ngược lại vào clipboard để dán ngay (`Ctrl+V`).

---

## Tính năng chính

- **Tự động theo dõi clipboard & chống lặp vô hạn**
  - Kiểm tra clipboard mỗi `400ms` (`POLL_INTERVAL_MS = 400`).
  - Tự chụp snapshot clipboard khi bấm **Bắt đầu theo dõi** để không gửi nhầm nội dung có sẵn trước đó (như API Key vừa copy).
  - Chuẩn hóa xuống dòng (`\r\n` → `\n`) và đọc lại clipboard sau khi ghi để tránh tự kích hoạt lại chính lời giải vừa trả về.
  - Không ghi đè nếu bạn copy nội dung mới trong lúc AI đang xử lý; tự thử lại tối đa 3 lần nếu clipboard tạm thời bị ứng dụng khác khóa.
  - Giới hạn độ dài đầu vào `12.000` ký tự (`MAX_INPUT_CHARS = 12000`) và bỏ qua nội dung rỗng.

- **Nhớ ngữ cảnh 30 lượt gần nhất**
  - Lưu tối đa `30` cặp hỏi/đáp gần nhất (`MAX_HISTORY_TURNS = 30`), giúp bạn chỉ cần copy thông báo lỗi hoặc test case sai ở lần tiếp theo mà AI vẫn hiểu đề bài và đoạn code trước đó.
  - Có nút **Xóa nhớ (`0/30`)** để đặt lại ngữ cảnh khi chuyển sang bài mới.

- **Tương thích nhiều nhà cung cấp AI & tự động thử lại khi quá tải**
  - Hỗ trợ sẵn cấu hình **Gemini** (`gemini-3.5-flash-lite` qua endpoint tương thích OpenAI) và **OpenAI** (`gpt-4o-mini`), đồng thời cho phép nhập tay `API URL` và `Model` bất kỳ tương thích `/v1/chat/completions` (OpenRouter, Groq, DeepSeek, Ollama local…).
  - Tự động retry tối đa 2 lần (`1.5s`, `3.0s`) với các lỗi tạm thời `429`, `500`, `502`, `503`, `504`.
  - Có nút **Thử lại** gửi lại ngay prompt vừa lỗi mà không cần copy lại.

- **System Prompt chuyên giải & sửa bài lập trình Python cơ bản**
  - Hướng dẫn AI đọc kỹ Input/Output, ràng buộc (constraints), tự kiểm tra các test case ví dụ & trường hợp biên, chỉ sử dụng kiến thức Python nhập môn (toán tử, nhập/xuất, điều kiện, vòng lặp `for`/`while`, hàm, `list`/`tuple`/`dict`/`set`/chuỗi, tìm kiếm & sắp xếp, lớp & kế thừa, đệ quy, `try`/`except`, đọc/ghi tệp), viết code đơn giản như người mới bắt đầu và hạn chế import thư viện ngoài khi không cần thiết.

- **Lưu cấu hình cục bộ & ẩn xuống khay hệ thống (System Tray)**
  - Tự lưu `provider`, `url`, `model`, `api_key` tại `%LOCALAPPDATA%\ClipboardAISolver\config.json` (nằm ngoài thư mục mã nguồn).
  - Giao diện tích hợp biểu trưng UET (`uet_logo.ico`) và Win32 System Tray thuần `ctypes` (`tray.py`):
    - Bấm **Ẩn xuống khay** hoặc nút thu nhỏ (`-`) để ẩn khỏi Taskbar vào vùng biểu tượng ẩn (`^`) mà vẫn chạy ngầm.
    - Click trái / double-click icon khay để hiện lại cửa sổ; click phải để mở menu **Hiện cửa sổ**, **Bật / Dừng theo dõi**, **Thoát**.

---

## Luồng hoạt động

```mermaid
flowchart LR
    A["Copy đề bài / lỗi (Ctrl+C)"] --> B["ClipboardWatcher (400ms)"]
    B -->|"Văn bản mới ≤ 12.000 ký tự"| C["call_chat_api (+30 lượt nhớ)"]
    C -->|"Retry tự động (429/500/502/503/504)"| D["AI API (/chat/completions)"]
    D -->|"Lời giải hợp lệ"| E["Ghi lại vào Clipboard"]
    E --> F["Dán kết quả (Ctrl+V)"]
```

---

## Yêu cầu hệ thống

- **Hệ điều hành:** Windows 10 / 11 (tính năng khay hệ thống dùng Win32 API qua `ctypes`; ứng dụng vẫn chạy giao diện Tkinter trên các nền tảng khác khi tắt khay).
- **Python:** Python 3.10+ (đã kiểm thử trên Python 3.13) kèm `tkinter` chuẩn. **Không cần cài đặt thư viện bên thứ ba để chạy.**

---

## Cài đặt & Sử dụng

### 1. Tải mã nguồn

```powershell
git clone https://github.com/RoxyMGreyrat-1/clipboard-ai-solver.git
cd clipboard-ai-solver
```

### 2. Chạy ứng dụng

Chạy có cửa sổ log terminal:

```powershell
python app.py
```

Hoặc chạy ngầm không hiện cửa sổ console (trên Windows):

```powershell
pythonw app.py
```

### 3. Thao tác trên giao diện

1. Chọn **Nhà cung cấp** (`Gemini` hoặc `OpenAI`) hoặc tự nhập **API URL** và **Model** (ví dụ `http://localhost:11434/v1/chat/completions` cho Ollama không cần API Key).
2. Dán **API Key** vào ô tương ứng (hoặc đặt biến môi trường `AI_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `AI_BASE_URL`, `AI_MODEL`).
3. Bấm **Bắt đầu theo dõi** — cấu hình sẽ tự động được lưu cho các lần mở sau.
4. Copy đề bài (`Ctrl+C`) ở bất kỳ ứng dụng nào, chờ trạng thái báo **"Đã copy lời giải vào clipboard!"**, rồi dán (`Ctrl+V`).
5. Khi chuyển sang bài mới, bấm **Xóa nhớ** để xóa ngữ cảnh cũ.

---

## Cấu trúc thư mục

```text
clipboard-ai-solver/
├── app.py          # Giao diện Tkinter, vòng lặp theo dõi clipboard, gọi API & lưu cấu hình
├── tray.py         # Win32 System Tray thuần ctypes (ẩn/hiện Taskbar, menu chuột phải, tooltip)
├── test_app.py     # Bộ kiểm thử đơn vị & tích hợp (unittest)
├── uet_logo.ico    # Biểu tượng ứng dụng đa kích thước (16px – 256px)
└── .gitignore      # Loại trừ file tạm Python, môi trường ảo, build & config cục bộ
```

---

## Kiểm thử

Chạy toàn bộ bộ test tự động (sử dụng mock HTTP/sleep và cấu hình tạm, không làm ghi đè clipboard hay config cá nhân):

```powershell
python -m unittest discover -v
```

---

## Đóng gói file `.exe` độc lập (tùy chọn)

Nếu muốn tạo 1 file `.exe` chạy trên máy Windows chưa cài Python, có thể dùng môi trường ảo riêng với PyInstaller:

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install pyinstaller
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name ClipboardAISolver --icon uet_logo.ico --add-data "uet_logo.ico;." app.py
```

File thực thi sau khi build nằm tại `dist\ClipboardAISolver.exe`.

---

## Lưu ý bảo mật & vận hành

- Khi đang bật **Đang theo dõi**, mọi đoạn văn bản mới bạn copy (tối đa `12.000` ký tự) sẽ được gửi tới API đã cấu hình. Hãy bấm **Dừng theo dõi** trước khi copy mật khẩu, token hoặc dữ liệu nhạy cảm.
- `API Key` được lưu dưới dạng JSON thông thường tại `%LOCALAPPDATA%\ClipboardAISolver\config.json` (không mã hóa DPAPI) và nằm ngoài thư mục mã nguồn để tránh lộ khi push Git.
