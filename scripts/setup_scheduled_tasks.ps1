# ============================================================================
# setup_scheduled_tasks.ps1
# ============================================================================
# Create 4 Windows Scheduled Tasks for vnstock_dashboard pipeline:
#
#   1. VnStock Daily Pipeline     — 18:00 Mon-Fri
#      sync → validate → screener → news → ... → audit → train → doctor
#      → brief chiều Telegram (14 steps; brief added 2026-07-29 — trước đây
#      user chạy tay; guard chống gửi trùng + không đẩy trước 15:00)
#      Command: python run.py --warehouse data_warehouse all
#
#   2. VnStock Weekend Pipeline   — 09:00 Saturday (gộp 3 task cũ, 2026-07-29)
#      rates-weekly (Telegram) → vietstock corp actions → fundamentals --force
#      Command: python run.py --warehouse data_warehouse weekend
#      Máy tắt lúc 09:00 T7 → StartWhenAvailable chạy lúc mở máy sớm nhất
#      cuối tuần. (3 task cũ Corp Actions CN / Fundamentals T2 / Rates T7
#      được script TỰ GỠ khi chạy lại — không cần xoá tay.)
#
#   3. VnStock News Alert         — moi gio 24/7 ca CN (them 2026-10-02, #31; 24/7 tu 2026-10-04)
#      RSS (11 feed VN+EN + 20 nguon nuoc ngoai + Bluesky) -> loc tin moi 3h -> Claude Code cham muc do 1-5
#      -> tin >= 3 day Telegram. Khong tin moi = im lang, khong goi LLM.
#      Command: python run.py --warehouse data_warehouse news-alert
#      Chi dang ky o MOT may — so da-gui nam trong kho (Dropbox) nhung hai may
#      cung no luc :00 thi Dropbox chua kip dong bo => gui trung. Chuyen may:
#      may cu `Disable-ScheduledTask -TaskName 'VnStock News Alert'`, may moi
#      `-OnlyNewsAlert`. Tat: VNSTOCK_NEWS_ALERT=0 trong .env.
#
#   4. VnStock Fundamentals Catchup — 09:00 Sunday (them 2026-12-01)
#      Chay bu co ban: ma chua duoc kiem trong 7 ngay (phan luot T7 bo do).
#      Command: python run.py --warehouse data_warehouse fundamentals-catchup
#      Vi sao: may tat luc 09:00 T7 => luot T7 chay bu buoi toi, ma nguon ngung tra so
#      quanh nua dem (21/11 + 28/11: VNSTOCK_SOURCE_UNAVAILABLE tu ~00:00) => moi tuan
#      chi phu ~700/1.754 ma. T7 da phu du => luot CN gan nhu khong co gi de hoi.
#      Dang ky CUNG may voi Daily/Weekend (desktop); -OnlyNewsAlert KHONG dang ky.
#      Hai luot bat cung luc (may tat ca cuoi tuan) => updater tu bo qua luot den sau.
#
# Note: News sentiment (run.py news) is now a built-in step of the daily
# pipeline — no separate task needed. Skip with --no-news if desired.
#
# All tasks have StartWhenAvailable = ON:
#   If the machine is off at scheduled time → task runs automatically
#   the next time the machine boots (no manual intervention needed).
#
# Usage (run PowerShell AS ADMINISTRATOR):
#   .\scripts\setup_scheduled_tasks.ps1              # create / update all tasks
#   .\scripts\setup_scheduled_tasks.ps1 -Remove      # remove all tasks
#   .\scripts\setup_scheduled_tasks.ps1 -DryRun      # preview only (no admin)
#
# Optional:
#   -PythonExe "C:\path\to\python.exe"  # override auto-detected Python
#   -DailyTime "18:00"                  # daily pipeline time (default 18:00)
#   -WeekendTime "09:00"                # weekend pipeline time Sat (default 09:00)
#   -CatchupTime "09:00"                # fundamentals catch-up time Sun (default 09:00)
#   -NewsAlertStart "00:00" -NewsAlertEnd "23:00"   # khung gio news-alert (moi gio)
#   -NewsAlertDays Monday,Tuesday,...                # ngay chay (mac dinh ca 7 ngay)
#   -NoNewsAlert                        # khong dang ky task 3 (go neu da co)
#   -OnlyNewsAlert                      # CHI dang ky task 3 (laptop chay tin moi gio,
#                                       #  KHONG dang ky Daily/Weekend — hai may cung chay
#                                       #  pipeline tren kho Dropbox chung = conflicted copy)
# ============================================================================

param(
    [switch]$Remove,
    [switch]$DryRun,
    [switch]$AllowSystemPython,     # co y dang ky Python HE THONG (mac dinh: tu choi)
    [string]$PythonExe        = "",
    [string]$DailyTime   = "18:00",
    [string]$WeekendTime = "09:00",
    [string]$CatchupTime = "09:00",
    [string]$NewsAlertStart = "00:00",
    [string]$NewsAlertEnd   = "23:00",
    [string[]]$NewsAlertDays = @("Sunday","Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"),
    [switch]$NoNewsAlert,
    [switch]$OnlyNewsAlert
)

$ErrorActionPreference = "Stop"

# ---- Admin check ------------------------------------------------------------
$currentPrincipal = New-Object Security.Principal.WindowsPrincipal(
    [Security.Principal.WindowsIdentity]::GetCurrent()
)
$isAdmin = $currentPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $isAdmin -and -not $DryRun) {
    Write-Host ""
    Write-Host "[ERROR] This script must be run as Administrator." -ForegroundColor Red
    Write-Host ""
    Write-Host "How to fix:" -ForegroundColor Yellow
    Write-Host "  1. Close this PowerShell window"
    Write-Host "  2. Right-click Start -> 'Windows PowerShell (Admin)' (or Terminal Admin)"
    Write-Host "  3. cd to project directory:"
    Write-Host "     cd '$((Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Definition)))'"
    Write-Host "  4. Re-run: .\scripts\setup_scheduled_tasks.ps1"
    Write-Host ""
    Write-Host "Preview without admin: .\scripts\setup_scheduled_tasks.ps1 -DryRun"
    exit 1
}

# ---- Paths ------------------------------------------------------------------
$ScriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Definition
$ProjectRoot = Split-Path -Parent $ScriptDir
$VenvPython  = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
# venv DANG KICH HOAT (may user: C:\Users\<user>\.venv, KHONG nam trong repo)
$ActiveVenvPython = ""
if ($env:VIRTUAL_ENV) { $ActiveVenvPython = Join-Path $env:VIRTUAL_ENV "Scripts\python.exe" }
$SystemPython = (Get-Command python.exe -ErrorAction SilentlyContinue).Source

if ($PythonExe -ne "") {
    if (-not (Test-Path $PythonExe)) { Write-Error "Python not found: $PythonExe"; exit 1 }
    Write-Host "Using custom Python : $PythonExe" -ForegroundColor Cyan
}
elseif (Test-Path $VenvPython) {
    $PythonExe = $VenvPython
    Write-Host "Using venv Python   : $PythonExe" -ForegroundColor Cyan
}
elseif ($ActiveVenvPython -ne "" -and (Test-Path $ActiveVenvPython)) {
    $PythonExe = $ActiveVenvPython
    Write-Host "Using active venv   : $PythonExe" -ForegroundColor Cyan
}
elseif ($SystemPython) {
    # 30/09: cua so Admin chua kich hoat venv -> script lang le dang ky
    # C:\Python314\python.exe (3.14, khong co thu vien) thay cho venv 3.13
    # -> pipeline dem se chet ngay khi import. Tu choi, tru khi co y.
    if (-not $AllowSystemPython) {
        Write-Host ""
        Write-Host "[ERROR] Khong thay venv - script SE dang ky task voi Python HE THONG:" -ForegroundColor Red
        Write-Host "        $SystemPython" -ForegroundColor Red
        Write-Host "        Pipeline dem chay bang Python nay se thieu thu vien (vnstock, pandas...)." -ForegroundColor Red
        Write-Host ""
        Write-Host "Cach sua (mot trong hai):" -ForegroundColor Yellow
        Write-Host "  1. Kich hoat venv trong CHINH cua so Admin nay roi chay lai:"
        Write-Host "     & 'C:\Users\<user>\.venv\Scripts\Activate.ps1'"
        Write-Host "  2. Hoac truyen thang: .\scripts\setup_scheduled_tasks.ps1 -PythonExe 'C:\Users\<user>\.venv\Scripts\python.exe'"
        Write-Host "  Co y dung Python he thong: them -AllowSystemPython." -ForegroundColor DarkGray
        exit 1
    }
    $PythonExe = $SystemPython
    Write-Host "Using system Python : $PythonExe" -ForegroundColor Yellow
    Write-Host "(Tip: create .venv to isolate dependencies)" -ForegroundColor DarkGray
}
else {
    Write-Error "Python not found. Install Python or create .venv"
    exit 1
}

$RunPy     = Join-Path $ProjectRoot "run.py"
$WareHouse = "data_warehouse"

# ---- Task definitions -------------------------------------------------------
# Each entry: Name, Execute (python exe), Args, Trigger block
$TaskDefinitions = @(
    @{
        Name        = "VnStock Daily Pipeline"
        Execute     = $PythonExe
        Args        = "`"$RunPy`" --warehouse $WareHouse all"
        TriggerDesc = "Weekly $DailyTime Mon-Fri  (+run-on-boot if missed)"
        Trigger     = {
            New-ScheduledTaskTrigger `
                -Weekly `
                -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday `
                -At $DailyTime
        }
        # 120 -> 180 (19/08): phat 18/08 chay 96.6' MOI DEN buoc 9 (sync 60' +
        # screener 28'), con 4 buoc nua moi toi brief. Du dia chi 16' — mot dem
        # sync phinh nhu 17/08 (74') la task bi cham dut TRUOC brief, dung cai
        # da xay ra. Weekend da dung 180 tu dau.
        # 180 -> 240 (29/09): 21/09 khoi dong 20:12, sync 99' (VCI om) + screener
        # 23' + news 17' + train 12' => buoc brief bat dau o phut 168, bi giet o
        # phut 180 giua chung (khong TONG, khong Telegram); 28/09 178.2' chi con 2'.
        # Buoc brief dem Gemini om mat 23-42' (viec #21) nen 180 khong du.
        MaxMinutes  = 240
        Description = "14 buoc: sync -> validate -> screener -> ... -> audit -> train -> doctor -> brief chieu Telegram"
    },
    @{
        Name        = "VnStock Weekend Pipeline"
        Execute     = $PythonExe
        Args        = "`"$RunPy`" --warehouse $WareHouse weekend"
        TriggerDesc = "Weekly $WeekendTime Saturday  (+run-on-boot if missed)"
        Trigger     = {
            New-ScheduledTaskTrigger `
                -Weekly `
                -DaysOfWeek Saturday `
                -At $WeekendTime
        }
        MaxMinutes  = 180
        Description = "Gop 3 viec cuoi tuan (2026-07-29): rates-weekly Telegram -> vietstock corp actions -> fundamentals --force (~30-40 phut)"
    },
    @{
        Name        = "VnStock Fundamentals Catchup"
        Execute     = $PythonExe
        Args        = "`"$RunPy`" --warehouse $WareHouse fundamentals-catchup"
        TriggerDesc = "Weekly $CatchupTime Sunday  (+run-on-boot if missed)"
        Trigger     = {
            New-ScheduledTaskTrigger `
                -Weekly `
                -DaysOfWeek Sunday `
                -At $CatchupTime
        }
        # ~1.000 ma con lai x 5,8 ma/phut (do 14/11) ~ 3 gio. Bi cat thi luot T7 sau di tiep.
        MaxMinutes  = 240
        Description = "Chay bu co ban (2026-12-01): ma chua kiem trong 7 ngay - phan luot T7 bo do vi tran 180 phut hoac nguon ngung quanh nua dem"
    },
    @{
        Name        = "VnStock News Alert"
        Execute     = $PythonExe
        Args        = "`"$RunPy`" --warehouse $WareHouse news-alert"
        TriggerDesc = "Weekly $($NewsAlertDays.Count) ngay/tuan, moi gio tu $NewsAlertStart den $NewsAlertEnd  (+run-on-boot if missed)"
        Trigger     = {
            # Weekly trigger KHONG nhan -RepetitionInterval truc tiep; muon
            # Repetition tu mot trigger -Once roi gan vao (cach chuan cua
            # ScheduledTasks module). Duration = End - Start + 1 phut de lan
            # cuoi (23:00) van no.
            $span = ([datetime]$NewsAlertEnd - [datetime]$NewsAlertStart).Add([timespan]::FromMinutes(1))
            $t = New-ScheduledTaskTrigger `
                -Weekly `
                -DaysOfWeek $NewsAlertDays `
                -At $NewsAlertStart
            $rep = (New-ScheduledTaskTrigger -Once -At $NewsAlertStart `
                        -RepetitionInterval (New-TimeSpan -Hours 1) `
                        -RepetitionDuration $span).Repetition
            $t.Repetition = $rep
            $t
        }
        # Mot luot binh thuong < 1 phut (fetch ~32 nguon song song ~15-30s + 1 call Claude);
        # 15' la tran an toan khi Claude CLI treo (timeout 180s) + feed cham.
        MaxMinutes  = 15
        Description = "Canh bao tin quan trong moi gio 24/7 (#31, 2026-10-02; 24/7 tu 2026-10-04): RSS -> loc tin 3h -> Claude cham muc do 1-5 -> Telegram. Code gac khung gio: VNSTOCK_NEWS_ALERT_HOURS/DAYS; tat: VNSTOCK_NEWS_ALERT=0"
    }
)

if ($NoNewsAlert -and $OnlyNewsAlert) {
    Write-Error "-NoNewsAlert va -OnlyNewsAlert loai tru nhau"
    exit 1
}

# -OnlyNewsAlert: chi giu task 3. Khong dung toi Daily/Weekend dang co tren may (neu co).
if ($OnlyNewsAlert) {
    $TaskDefinitions = @($TaskDefinitions | Where-Object { $_.Name -eq "VnStock News Alert" })
    $others = @(Get-ScheduledTask -TaskName "VnStock *" -ErrorAction SilentlyContinue |
                Where-Object { $_.TaskName -ne "VnStock News Alert" })
    if ($others.Count -gt 0) {
        Write-Host "[WARN] May nay CON task pipeline: $(($others | ForEach-Object { $_.TaskName }) -join ', ')" -ForegroundColor Yellow
        Write-Host "       -OnlyNewsAlert KHONG go chung. Hai may cung chay pipeline tren kho chung la sai." -ForegroundColor Yellow
    }
}

# -NoNewsAlert: bo task 3 khoi danh sach dang ky (va go neu da co tu lan truoc)
if ($NoNewsAlert) {
    $TaskDefinitions = @($TaskDefinitions | Where-Object { $_.Name -ne "VnStock News Alert" })
    $existingNa = Get-ScheduledTask -TaskName "VnStock News Alert" -ErrorAction SilentlyContinue
    if ($existingNa -and -not $DryRun) {
        Unregister-ScheduledTask -TaskName "VnStock News Alert" -Confirm:$false
        Write-Host "[OK] Removed task (-NoNewsAlert): VnStock News Alert" -ForegroundColor Yellow
    }
}

# Task cu da GOP vao Weekend Pipeline (2026-07-29) — tu go khi chay lai script
$LegacyTaskNames = @(
    "VnStock Weekly Corp Actions",
    "VnStock Fundamentals",
    "VnStock Rates Weekly"
)

# ---- Remove mode ------------------------------------------------------------
if ($Remove) {
    Write-Host "`n=== Removing VnStock Scheduled Tasks ===" -ForegroundColor Yellow
    $allNames = @($TaskDefinitions | ForEach-Object { $_.Name }) + $LegacyTaskNames
    foreach ($name in $allNames) {
        $existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        if ($existing) {
            if ($DryRun) {
                Write-Host "[dry-run] Would remove: $name" -ForegroundColor Cyan
            } else {
                Unregister-ScheduledTask -TaskName $name -Confirm:$false
                Write-Host "[OK] Removed: $name" -ForegroundColor Green
            }
        } else {
            Write-Host "     Not found: $name (skip)" -ForegroundColor Gray
        }
    }
    exit 0
}

# ---- Gỡ task cũ đã gộp (create mode) ----------------------------------------
foreach ($name in $LegacyTaskNames) {
    $existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($existing) {
        if ($DryRun) {
            Write-Host "[dry-run] Would remove legacy task: $name" -ForegroundColor Yellow
        } else {
            Unregister-ScheduledTask -TaskName $name -Confirm:$false
            Write-Host "[OK] Removed legacy task (da gop vao Weekend): $name" -ForegroundColor Yellow
        }
    }
}

# ---- Create mode ------------------------------------------------------------
Write-Host ""
Write-Host "=== Setting up VnStock Scheduled Tasks ===" -ForegroundColor Cyan
Write-Host "Hostname    : $env:COMPUTERNAME"
Write-Host "Project root: $ProjectRoot"
Write-Host "Python      : $PythonExe"
Write-Host ""
Write-Host "  StartWhenAvailable = ON" -ForegroundColor Green
Write-Host "  => If machine is OFF at scheduled time, task runs automatically" -ForegroundColor Green
Write-Host "     the next time Windows boots. No manual action needed." -ForegroundColor Green
Write-Host ""

foreach ($task in $TaskDefinitions) {
    $name    = $task.Name
    $exe     = $task.Execute
    $argList = $task.Args

    Write-Host "---- $name ----" -ForegroundColor Cyan
    Write-Host "  Trigger : $($task.TriggerDesc)"
    Write-Host "  Command : $exe $argList"
    Write-Host "  Workdir : $ProjectRoot"
    Write-Host "  Timeout : $($task.MaxMinutes) min"

    if ($DryRun) {
        Write-Host "  [dry-run] Would create task" -ForegroundColor Yellow
        Write-Host ""
        continue
    }

    try {
        # Remove old task with same name if present
        $existing = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
        if ($existing) {
            Unregister-ScheduledTask -TaskName $name -Confirm:$false
            Write-Host "  (replaced existing task)" -ForegroundColor Gray
        }

        $action = New-ScheduledTaskAction `
            -Execute        $exe `
            -Argument       $argList `
            -WorkingDirectory $ProjectRoot

        $trigger = & $task.Trigger

        $settings = New-ScheduledTaskSettingsSet `
            -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries `
            -StartWhenAvailable `
            -ExecutionTimeLimit (New-TimeSpan -Minutes $task.MaxMinutes)

        Register-ScheduledTask `
            -TaskName    $name `
            -Action      $action `
            -Trigger     $trigger `
            -Settings    $settings `
            -Description $task.Description `
            -RunLevel    Limited `
            -ErrorAction Stop | Out-Null

        Write-Host "  [OK] Created" -ForegroundColor Green
    }
    catch {
        Write-Host "  [FAIL] $($_.Exception.Message)" -ForegroundColor Red
    }
    Write-Host ""
}

Write-Host "=== Done ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "Useful commands:" -ForegroundColor DarkGray
Write-Host "  List tasks       : Get-ScheduledTask -TaskName 'VnStock *' | Get-ScheduledTaskInfo | Select TaskName,LastRunTime,LastTaskResult,NextRunTime"
Write-Host "  Run daily        : Start-ScheduledTask -TaskName 'VnStock Daily Pipeline'"
Write-Host "  Run weekend      : Start-ScheduledTask -TaskName 'VnStock Weekend Pipeline'"
Write-Host "  Run catchup      : Start-ScheduledTask -TaskName 'VnStock Fundamentals Catchup'"
Write-Host "  Run news alert   : Start-ScheduledTask -TaskName 'VnStock News Alert'   (thu tay: python run.py news-alert --dry-run)"
Write-Host "  Remove all       : .\scripts\setup_scheduled_tasks.ps1 -Remove"
Write-Host "  Update all       : .\scripts\setup_scheduled_tasks.ps1  (re-run same script)"
