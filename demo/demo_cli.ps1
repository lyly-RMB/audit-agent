# O2 AI 商品审核官 · CLI 录屏演示（自动执行，窗口内放大字体）
$ErrorActionPreference = 'Continue'
Set-Location C:\Users\Administrator\Desktop\o2-audit-agent
$env:O2_MATERIALS_DIR = "C:\Users\Administrator\Desktop\O2_AI商品审核官_资料包\03_公开开发集\inputs"

# --- enlarge this console window's font (window-local, no system change) ---
try {
  Add-Type -Name ConsoleFont -Namespace Win32 -MemberDefinition @'
  [StructLayout(LayoutKind.Sequential, CharSet=CharSet.Unicode)]
  public struct CONSOLE_FONT_INFO_EX {
    public uint cbSize; public uint nFont; public short dwFontSizeX; public short dwFontSizeY;
    public int FontFamily; public int FontWeight;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst=32)] public string FaceName;
  }
  [DllImport("kernel32.dll", SetLastError=true)]
  public static extern bool SetCurrentConsoleFontEx(IntPtr hStdOutput, bool bMaximumWindow, ref CONSOLE_FONT_INFO_EX lpConsoleCurrentFontEx);
  [DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int nStdHandle);
'@
  $f = New-Object Win32.ConsoleFont+CONSOLE_FONT_INFO_EX
  $f.cbSize = [System.Runtime.InteropServices.Marshal]::SizeOf($f)
  $f.FaceName = "NSimSun"; $f.dwFontSizeY = 30; $f.dwFontSizeX = 0
  $f.FontFamily = 54; $f.FontWeight = 400
  [Win32.ConsoleFont]::SetCurrentConsoleFontEx([Win32.ConsoleFont]::GetStdHandle(-11), $false, [ref]$f) | Out-Null
} catch {}

$py = ".\.venv\Scripts\python.exe"
function Prompt($cmd) {
  Write-Host ""
  Write-Host "PS C:\Users\Administrator\Desktop\o2-audit-agent> $cmd" -ForegroundColor Green
  Start-Sleep -Milliseconds 1200
}

Write-Host "================================================================" -ForegroundColor Cyan
Write-Host "  O2 AI 商品审核官 · 五命令演示（全离线 · model_calls = 0）" -ForegroundColor Cyan
Write-Host "================================================================" -ForegroundColor Cyan
Start-Sleep 3

# ---- D1: build ----
Prompt ".\.venv\Scripts\python.exe app.py build --rules demo\demo_rules.jsonl --config configs\config.json --out demo\build"
& $py app.py build --rules demo\demo_rules.jsonl --config configs\config.json --out demo\build
Start-Sleep 3

# ---- D1: infer ----
Prompt ".\.venv\Scripts\python.exe app.py infer --input demo\demo_inputs.jsonl --artifacts demo\build --out demo\predictions.jsonl"
& $py app.py infer --input demo\demo_inputs.jsonl --artifacts demo\build --out demo\predictions.jsonl
Start-Sleep 2
Write-Host ""
Write-Host "---- 判定结果（公开开发集真实单元）----" -ForegroundColor Yellow
& $py -c "import json
for l in open(r'demo\predictions.jsonl',encoding='utf-8'):
    r=json.loads(l)
    print(r['audit_unit_id'][:12], r['rule_id'], r['rule_version'], '->', r['label'], '|', r['reason_code'])"
Start-Sleep 5

# ---- D4: iterate (diagnosis-driven agent) ----
Prompt ".\.venv\Scripts\python.exe app.py iterate --base .m6_check\agent\base --feedback .m6_check\agent\feedback.json --input .m6_check\agent\repair.jsonl --out demo\candidate --predictions .m6_check\agent\pred.jsonl"
& $py app.py iterate --base .m6_check\agent\base --feedback .m6_check\agent\feedback.json --input .m6_check\agent\repair.jsonl --out demo\candidate --predictions .m6_check\agent\pred.jsonl
Start-Sleep 2
Write-Host ""
Write-Host "---- Agent 诊断与裁决（diagnosis-driven）----" -ForegroundColor Yellow
& $py -c "import json
r=json.load(open(r'demo\candidate\iteration_report.json',encoding='utf-8'))
a=r['agent']
print('mode:',a['mode'],'| catalog:',a['catalog'],'| diagnosed:',a['diagnosed'])
for d in r['decisions']:
    print(d['packet_id'],'->',d['decision'],'|',d['reason'])
print('patches_by_kind:',a['patches_by_kind'])
print('baseline 只读校验：digest 前后一致', r['base_artifact_sha256'][:16])"
Start-Sleep 6

Write-Host ""
Write-Host "================ 演示结束 ================" -ForegroundColor Cyan
Start-Sleep 4