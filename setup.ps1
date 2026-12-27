# Planespotter setup: creates the Python environment and downloads the models.
# Safe to run again. Works in Windows PowerShell 5.1 and PowerShell 7.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is very slow otherwise

$root   = $PSScriptRoot
$plugin = Join-Path $root 'planespotter.lrplugin'
$venv   = Join-Path $plugin '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$models = Join-Path $plugin 'engine\models'

# Pinned by revision and SHA-256. Both Apache-2.0 (Roboflow), COCO weights.
$downloads = @(
    @{  # RF-DETR Small, finds the aircraft. ONNX conversion by open-noodle:
        #   https://huggingface.co/open-noodle/rfdetr-small
        File = 'rfdetr-small.onnx'; Label = 'detector (114 MB)'
        Url = 'https://huggingface.co/open-noodle/rfdetr-small/resolve/2273529e3faaf306659186df6da4333bc2a763dc/detection/model.onnx'
        Sha256 = '31fe724f8d5dbff5d09eb4c2c44d2d4083c086c167aec54e11e694e652307f9b'
    }
    @{  # RF-DETR Seg Small, traces its outline. ONNX conversion by Younicorn:
        #   https://huggingface.co/Younicorn/rf-detr-seg-small-ONNX
        File = 'rfdetr-seg-small.onnx'; Label = 'outline model (124 MB)'
        Url = 'https://huggingface.co/Younicorn/rf-detr-seg-small-ONNX/resolve/6d296b3922367529922291eb5497791f6e1ee40a/onnx/model.onnx'
        Sha256 = 'b1eeb8087c84c0249befe815587bd0e08c51e2840839565a412bca8f2cd28066'
    }
)

# 1. Virtual environment (recreated if missing or broken, e.g. after moving the folder)
$ok = $false
if (Test-Path -LiteralPath $python) {
    try { & $python -c "import sys" ; $ok = ($LASTEXITCODE -eq 0) } catch { $ok = $false }
}
if (-not $ok) {
    if (Test-Path -LiteralPath $venv) { Remove-Item -LiteralPath $venv -Recurse -Force }
    Write-Host 'Creating Python environment...'
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3.12 -m venv $venv }
    else { & python -m venv $venv }
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the environment. Is Python 3.12 installed?' }
}

# 2. Pinned packages
Write-Host 'Installing packages...'
& $python -m pip install --disable-pip-version-check --quiet -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Package installation failed.' }

# 3. Models, each verified before it is put where the plugin will load it
function Test-Model($path, $sha256) {
    (Test-Path -LiteralPath $path) -and ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -eq $sha256)
}
foreach ($download in $downloads) {
    $model = Join-Path $models $download.File
    if (Test-Model $model $download.Sha256) { continue }
    Write-Host "Downloading $($download.Label)..."
    New-Item -ItemType Directory -Force -Path $models | Out-Null
    $part = "$model.part"
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $download.Url -OutFile $part -UseBasicParsing -UserAgent 'generic-client'
    if (-not (Test-Model $part $download.Sha256)) {
        Remove-Item -LiteralPath $part -Force
        throw 'Downloaded model failed the SHA-256 check and was deleted.'
    }
    Move-Item -LiteralPath $part -Destination $model -Force
}

Write-Host "Setup complete. In Lightroom: File > Plug-in Manager > Add > $plugin"
