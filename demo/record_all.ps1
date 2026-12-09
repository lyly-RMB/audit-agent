Set-Location C:\Users\Administrator\Desktop\o2-audit-agent
$ff = ".\.pdf_venv\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"

function Record($clip, $seconds, $mode) {
  $rec = Start-Process -FilePath $ff -ArgumentList @(
    "-hide_banner","-loglevel","error","-y",
    "-f","gdigrab","-framerate","15","-video_size","1568x1080","-i","desktop",
    "-t","$seconds","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p",
    "demo\${clip}_raw.mp4") -PassThru -WindowStyle Hidden
  Start-Sleep 2
  if ($mode -eq "cli") {
    Start-Process pwsh -ArgumentList "-NoExit","-File","demo\demo_cli.ps1" -WindowStyle Maximized
  } else {
    $env:O2_DEMO_HEADLESS = "0"
    Start-Process -FilePath ".\.pdf_venv\Scripts\python.exe" -ArgumentList "demo\demo_web.py" -WindowStyle Hidden
  }
  $rec.WaitForExit()
  if ($mode -eq "cli") {
    Get-CimInstance Win32_Process -Filter "Name='pwsh.exe'" |
      Where-Object { $_.CommandLine -like '*demo_cli*' } |
      ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
  }
  Start-Sleep 2
  Write-Output "recorded: demo\${clip}_raw.mp4"
}

# fresh CLI outputs
Remove-Item demo\build,demo\candidate,demo\predictions.jsonl -Recurse -Force -ErrorAction SilentlyContinue
Record "cli" 78 "cli"
Record "web" 135 "web"
Write-Output "ALL RECORDINGS DONE"