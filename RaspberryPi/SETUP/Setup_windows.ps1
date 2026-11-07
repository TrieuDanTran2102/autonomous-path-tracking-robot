# =============================================================================
# Setup_windows.ps1 - Cài nhanh môi trường dev trên Windows (tương đương
# Setup_backup.sh của Raspberry Pi), dùng để viết code trước trên laptop.
#
# Cách dùng (mở terminal PowerShell trong VS Code, KHÔNG cần chạy Admin):
#   powershell -ExecutionPolicy Bypass -File .\Setup_windows.ps1
# hoặc:
#   Set-ExecutionPolicy -Scope Process Bypass
#   .\Setup_windows.ps1
# =============================================================================

$ErrorActionPreference = 'Continue'

# ----------------------------- CẤU HÌNH (sửa tại đây) ------------------------
# Tên thư mục gốc cố định của dự án trên GitHub
$ProjectFolderName = 'RaspberryPi'

# Luôn lấy vị trí của file script, không phụ thuộc thư mục đang đứng khi chạy lệnh
$ScriptDir = $PSScriptRoot
if (-not $ScriptDir) {
    Write-Host "[x] Hãy chạy script bằng: powershell -File .\Setup_windows.ps1 (không dán từng dòng vào terminal)" -ForegroundColor Red
    exit 1
}

# Đi ngược lên các thư mục cha để tìm thư mục RaspberryPi
$ProjectDir = $ScriptDir
while ($ProjectDir -and (Split-Path $ProjectDir -Leaf) -ne $ProjectFolderName) {
    $ProjectDir = Split-Path $ProjectDir -Parent
}
if (-not $ProjectDir) {
    Write-Host "[x] Không tìm thấy thư mục '$ProjectFolderName' ở trên $ScriptDir." -ForegroundColor Red
    Write-Host "    Hãy đặt script bên trong thư mục $ProjectFolderName (ví dụ $ProjectFolderName\SETUP)." -ForegroundColor Red
    exit 1
}

$WorkspaceDir = Join-Path $ProjectDir 'Workspace_WIN'
$VenvDir      = Join-Path $WorkspaceDir 'venv'

# Công cụ cài bằng winget (Id = mã gói winget, Cmd = lệnh để kiểm tra đã có chưa)
# Lưu ý: htop, tmux, i2c-tools không có trên Windows nên đã bỏ.
$WingetPackages = @(
    @{ Id = 'Git.Git';            Cmd = 'git'    },
    @{ Id = 'Python.Python.3.12'; Cmd = 'python' }
)

# Gói pip cài vào venv
# Trên Pi: python3-opencv, python3-gpiozero cài bằng apt -> trên Windows cài bằng pip.
# gpiozero trên PC sẽ chạy với "mock pin factory" để bạn test logic mà không cần Pi.
$PipPackages = @(
    'requests',
    'numpy',
    'flask',
    'opencv-python',
    'gpiozero'
    'pyserial'
)

# ----------------------------- HÀM TIỆN ÍCH ----------------------------------
$WingetOk = New-Object System.Collections.Generic.List[string]
$WingetFail = New-Object System.Collections.Generic.List[string]
$PipOk = New-Object System.Collections.Generic.List[string]
$PipFail = New-Object System.Collections.Generic.List[string]
$script:VenvCreated = $false

function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Log($msg)  { Write-Host "[+] $msg" -ForegroundColor Green }
function Warn($msg) { Write-Host "[!] $msg" -ForegroundColor Yellow }
function Err($msg)  { Write-Host "[x] $msg" -ForegroundColor Red }

function Test-Cmd($name) {
    return [bool](Get-Command $name -ErrorAction SilentlyContinue)
}

# Nạp lại PATH sau khi winget cài xong, để dùng ngay trong phiên hiện tại
function Update-SessionPath {
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user    = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$machine;$user"
}

# Tìm Python 3 đã cài sẵn. Chạy thử --version để loại "python" giả của
# Microsoft Store (alias giả trả về mã lỗi), còn Python thật thì chạy bình thường.
# Trả về đường dẫn exe nếu đã có, $null nếu chưa có.
function Get-PythonExe {
    $candidates = @(
        @{ Name = 'python'; Args = @('--version') },
        @{ Name = 'py';     Args = @('-3', '--version') }
    )
    foreach ($c in $candidates) {
        $cmd = Get-Command $c.Name -CommandType Application -ErrorAction SilentlyContinue |
               Select-Object -First 1
        if (-not $cmd) { continue }
        $out = & $cmd.Source @($c.Args) 2>&1
        if ($LASTEXITCODE -eq 0 -and "$out" -match '^Python 3') { return $cmd.Source }
    }
    return $null
}

# Kiểm tra gói pip đã có trong venv chưa (chỉ xét tên gói, không xét phiên bản)
function Test-PipInstalled($venvPython, $spec) {
    $name = $spec -replace '[<>=!~\[ ;].*$', ''
    & $venvPython -m pip show $name *> $null
    return ($LASTEXITCODE -eq 0)
}

# ----------------------------- CÁC BƯỚC --------------------------------------
function New-Workspace {
    Step "Tạo thư mục Workspace_WIN"
    if (Test-Path $WorkspaceDir) {
        Log "Đã tồn tại: $WorkspaceDir"
    } else {
        try {
            New-Item -ItemType Directory -Path $WorkspaceDir -Force | Out-Null
            Log "Đã tạo: $WorkspaceDir"
        } catch {
            Err "Không tạo được $WorkspaceDir"
            exit 1
        }
    }
}

function Install-WingetPackages {
    Step "Cài công cụ bằng winget (git, python, vim)"
    if (-not (Test-Cmd 'winget')) {
        Warn "Không có winget. Hãy cài 'App Installer' từ Microsoft Store, hoặc cài tay git/python."
        foreach ($p in $WingetPackages) {
            if (Test-Cmd $p.Cmd) { $WingetOk.Add($p.Id) } else { $WingetFail.Add($p.Id) }
        }
        return
    }

    foreach ($p in $WingetPackages) {
        # python: phải kiểm tra bản thật, không phải alias Store
        $already = if ($p.Cmd -eq 'python') { [bool](Get-PythonExe) } else { Test-Cmd $p.Cmd }
        if ($already) {
            Log "Đã có sẵn: $($p.Id)"
            $WingetOk.Add($p.Id)
            continue
        }

        winget install --id $($p.Id) -e --silent `
            --accept-package-agreements --accept-source-agreements *> $null
        Update-SessionPath
        if ($LASTEXITCODE -eq 0) {
            Log "Cài xong: $($p.Id)"
            $WingetOk.Add($p.Id)
        } else {
            Err "Cài thất bại: $($p.Id)"
            $WingetFail.Add($p.Id)
        }
    }
}

function Test-PythonPip {
    Step "Kiểm tra python và pip"
    $py = Get-PythonExe
    if (-not $py) {
        Err "Chưa có python. Mở lại VS Code/terminal rồi chạy lại script, hoặc cài từ python.org."
        return $null
    }
    Log "Đã có: $(& $py --version)"
    & $py -m pip --version *> $null
    if ($LASTEXITCODE -eq 0) {
        Log "Đã có pip"
    } else {
        Warn "Chưa có pip, đang cài bằng ensurepip..."
        & $py -m ensurepip --upgrade *> $null
        if ($LASTEXITCODE -eq 0) { Log "Cài pip xong" } else { Err "Cài pip thất bại" }
    }
    return $py
}

function New-Venv($py) {
    Step "Tạo môi trường ảo venv tại $VenvDir"
    $venvPython = Join-Path $VenvDir 'Scripts\python.exe'
    if (Test-Path $venvPython) {
        Log "venv đã tồn tại, bỏ qua bước tạo"
        return $true
    }
    & $py -m venv $VenvDir
    if ($LASTEXITCODE -eq 0 -and (Test-Path $venvPython)) {
        Log "Đã tạo venv"
        $script:VenvCreated = $true
        return $true
    }
    Err "Tạo venv thất bại"
    return $false
}

function Install-PipPackages {
    Step "Cài các gói pip vào venv"
    $venvPython = Join-Path $VenvDir 'Scripts\python.exe'
    if (-not (Test-Path $venvPython)) {
        Err "Không tìm thấy python trong venv, bỏ qua bước này"
        foreach ($p in $PipPackages) { $PipFail.Add($p) }
        return
    }

    # Chỉ nâng cấp pip khi venv vừa tạo mới (venv cũ thì bỏ qua để đỡ tải lại)
    if ($script:VenvCreated) {
        & $venvPython -m pip install --upgrade pip *> $null
        if ($LASTEXITCODE -eq 0) { Log "Đã nâng cấp pip trong venv" }
    }

    foreach ($pkg in $PipPackages) {
        if (Test-PipInstalled $venvPython $pkg) {
            Log "Đã có sẵn: $pkg"
            $PipOk.Add($pkg)
            continue
        }
        & $venvPython -m pip install $pkg *> $null
        if ($LASTEXITCODE -eq 0) {
            Log "Cài xong bằng pip: $pkg"
            $PipOk.Add($pkg)
        } else {
            Err "Cài thất bại: $pkg"
            $PipFail.Add($pkg)
        }
    }
}

# Gợi ý VS Code dùng đúng interpreter của venv
function Set-VSCodeInterpreter {
    Step "Cấu hình VS Code dùng venv"
    $vscodeDir = Join-Path $WorkspaceDir '.vscode'
    $settings  = Join-Path $vscodeDir 'settings.json'
    if (Test-Path $settings) {
        Log "settings.json đã tồn tại, giữ nguyên"
        return
    }
    New-Item -ItemType Directory -Path $vscodeDir -Force | Out-Null
    $json = @"
{
    "python.defaultInterpreterPath": "`${workspaceFolder}/venv/Scripts/python.exe"
}
"@
    Set-Content -Path $settings -Value $json -Encoding UTF8
    Log "Đã tạo $settings"
}

function Show-Summary {
    Step "HOÀN TẤT"
    Write-Host "Workspace : $WorkspaceDir"
    Write-Host "Venv      : $VenvDir   (kích hoạt: & '$VenvDir\Scripts\Activate.ps1')"
    Write-Host ""
    $none = 'không có'
    Write-Host "WINGET thành công ($($WingetOk.Count)): $(if ($WingetOk.Count) { $WingetOk -join ' ' } else { $none })" -ForegroundColor Green
    Write-Host "WINGET thất bại   ($($WingetFail.Count)): $(if ($WingetFail.Count) { $WingetFail -join ' ' } else { $none })" -ForegroundColor Red
    Write-Host "PIP thành công    ($($PipOk.Count)): $(if ($PipOk.Count) { $PipOk -join ' ' } else { $none })" -ForegroundColor Green
    Write-Host "PIP thất bại      ($($PipFail.Count)): $(if ($PipFail.Count) { $PipFail -join ' ' } else { $none })" -ForegroundColor Red
    Write-Host ""
    Write-Host "Nếu kích hoạt venv báo lỗi 'running scripts is disabled', chạy một lần:" -ForegroundColor Yellow
    Write-Host "  Set-ExecutionPolicy -Scope CurrentUser RemoteSigned"
}

# ----------------------------- MAIN ------------------------------------------
New-Workspace
Install-WingetPackages
Update-SessionPath
$python = Test-PythonPip
if ($python) { [void](New-Venv $python) }
Install-PipPackages
Set-VSCodeInterpreter
Show-Summary