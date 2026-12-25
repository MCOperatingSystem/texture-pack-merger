# Installs the built installer, opens the app like a person would, and removes it again.
$ErrorActionPreference = "Stop"
$setup = Get-ChildItem out\*-windows-setup.exe | Select-Object -First 1
$p = Start-Process $setup.FullName "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=$env:RUNNER_TEMP\setup.log" -PassThru -Wait
if ($p.ExitCode -ne 0) { Get-Content "$env:RUNNER_TEMP\setup.log"; throw "the installer failed: $($p.ExitCode)" }
$app = "$env:LOCALAPPDATA\Programs\Texture Pack Merger"
if (-not (Test-Path "$app\Texture Pack Merger.exe")) { $app = "$env:ProgramFiles\Texture Pack Merger" }
# merging without the window
$t = "$env:RUNNER_TEMP\pack"
New-Item -ItemType Directory -Force "$t\assets\minecraft\textures\block" | Out-Null
Set-Content "$t\pack.mcmeta" '{"pack":{"pack_format":34,"description":"x"}}'
[IO.File]::WriteAllBytes("$t\assets\minecraft\textures\block\stone.png", [byte[]](1,2,3))
& "$app\texture-pack-merger.exe" --merge "$env:RUNNER_TEMP\merged.zip" --version 1.21.11 $t
if ($LASTEXITCODE -ne 0 -or -not (Test-Path "$env:RUNNER_TEMP\merged.zip")) { throw "merging failed" }
$p = Start-Process "$app\Texture Pack Merger.exe" -PassThru
$title = ""
for ($i = 0; $i -lt 60 -and -not $title; $i++) { Start-Sleep 1; $p.Refresh(); $title = $p.MainWindowTitle }
Start-Sleep 8
$p.Refresh()
# a look at it, in the log of pull requests (base64 of a .jpg)
if ($env:GITHUB_EVENT_NAME -eq "pull_request") {
  Add-Type -AssemblyName System.Windows.Forms, System.Drawing
  $b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
  $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
  [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen(0, 0, 0, 0, $bmp.Size)
  $bmp.Save("$env:RUNNER_TEMP\look.jpg", [System.Drawing.Imaging.ImageFormat]::Jpeg)
  "PICTURE " + [Convert]::ToBase64String([IO.File]::ReadAllBytes("$env:RUNNER_TEMP\look.jpg"))
}
if ($p.HasExited) { throw "the app closed by itself: $($p.ExitCode)" }
Write-Host "Window: $($p.MainWindowTitle)"
if ($p.MainWindowTitle -notlike "*Texture Pack Merger*") { throw "the app's window didn't open" }
taskkill /F /T /PID $p.Id
Start-Sleep 2
$p = Start-Process "$app\unins000.exe" "/VERYSILENT /SUPPRESSMSGBOXES" -PassThru -Wait
if ($p.ExitCode -ne 0) { throw "removing it failed" }
Write-Host "Installed, opened and removed."
exit 0
