param([string]$clip, [int]$seconds, [string]$mode)
Set-Location C:\Users\Administrator\Desktop\o2-audit-agent
$ff = ".\.pdf_venv\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v9.0.2.exe"
$rec = Start-Process -FilePath $ff -ArgumentList @(
  "-hide_banner","-loglevel","error","-y",
  "-f","gdigrab","-framerate","15","-video_size","1568x1080","-i","desktop",
  "-t","$seconds","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p",
  "demo\${clip}_raw.mp4") -PassThru -WindowStyle Hidden
Start-Sleep 2
if ($mode -eq "cli") {
  Start-Process pwsh -ArgumentList "-NoExit","-File","demo\demo_cli.ps1" -WindowStyle Maximized
} elseif ($mode -eq "web") {
  Start-Process -FilePath ".\.pdf_venv\Scripts\python.exe" -ArgumentList "demo\demo_web.py" -WindowStyle Hidden
}
$rec.WaitForExit()
Write-Output "recording finished: demo\${clip}_raw.mp4"