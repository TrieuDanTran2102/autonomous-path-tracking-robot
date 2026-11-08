## Cấu trúc

```
RaspberryPi/
├── SETUP/        Script cài môi trường (Windows và Pi)
└── Workspace_WIN/    Nơi viết và chạy code Python
```

## Bắt buộc: chạy script setup trước khi dùng Workspace_WIN

Thư mục `Workspace_WIN` cần môi trường ảo (`venv`) và các thư viện Python.
Các thứ này **không** nằm trong repo (đã bị `.gitignore`), nên sau khi clone/pull
bạn phải chạy script setup một lần để tạo ra chúng.

### Trên Windows (laptop)

Mở PowerShell (hoặc terminal của VS Code) rồi chạy:

```powershell
cd RaspberryPi\SETUP
powershell -ExecutionPolicy Bypass -File .\Setup_windows.ps1
```

Script sẽ:
- Cài git, Python, vim qua winget (nếu chưa có)
- Tạo `Workspace_WIN\venv`
- Cài các gói pip: requests, numpy, flask, opencv-python, gpiozero
- Tạo `Workspace_WIN\.vscode\settings.json` để VS Code dùng đúng venv

Chạy lại script nhiều lần là an toàn, thứ gì đã có sẽ được bỏ qua.

### Trên Raspberry Pi

```bash
cd RaspberryPi/SETUP
chmod +x Setup_backup.sh
./Setup_backup.sh
```

(Chạy bằng user thường, không dùng sudo.)

## Sử dụng sau khi setup

1. Mở **thư mục `Workspace_WIN`** trong VS Code (File → Open Folder) để VS Code tự nhận venv.
2. Kích hoạt venv trong terminal:

   ```powershell
   .\venv\Scripts\Activate.ps1
   ```

   Nếu báo lỗi "running scripts is disabled", chạy một lần:

   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   ```

3. Chạy code:

   ```powershell
   python ten_file.py
   ```

## Lưu ý

- Không commit `venv/` và `.vscode/` (đã có trong `Workspace_WIN/.gitignore`).
- Thêm thư viện mới: kích hoạt venv, `pip install <tên gói>`, rồi thêm tên gói
  vào danh sách `PIP_PACKAGES` (trong `.sh`) và `$PipPackages` (trong `.ps1`)
  để người khác cũng có.
- Trên laptop, `gpiozero` chạy bằng pin giả (mock), nên chỉ test được logic.
  Phần điều khiển phần cứng thật cần chạy trên Pi.