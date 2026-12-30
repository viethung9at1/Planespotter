# Planespotter setup: creates the Python environment and downloads the models and the
# aircraft database.
# Safe to run again. Works in Windows PowerShell 5.1 and PowerShell 7.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # Invoke-WebRequest is very slow otherwise

$root   = $PSScriptRoot
$plugin = Join-Path $root 'planespotter.lrplugin'
$venv   = Join-Path $plugin '.venv'
$python = Join-Path $venv 'Scripts\python.exe'
$models = Join-Path $plugin 'engine\models'

# Pinned by revision and SHA-256. All Apache-2.0: the RF-DETR models by Roboflow
# (COCO weights), the text models by PaddlePaddle, DINOv2 by Meta.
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
    @{  # PP-OCRv5 mobile detector, finds text on the aircraft
        File = 'ocr-det.onnx'; Label = 'text detector (5 MB)'
        Url = 'https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_onnx/resolve/e6f4fa85f00e168c862bc462aebca69eef9b3d3d/inference.onnx'
        Sha256 = 'a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d'
    }
    @{  # English PP-OCRv5 mobile recogniser, reads it
        File = 'ocr-rec.onnx'; Label = 'text reader (8 MB)'
        Url = 'https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx/resolve/3fafbc3b5dcf93dd72add9f48368be8a3a2cd33b/inference.onnx'
        Sha256 = 'b5f833dfc5d0eb71da397b4efa06ebeee9b431b690a47d6af40d77d8eabc557f'
    }
    @{  # its character list
        File = 'ocr-rec.yml'; Label = 'character list (4 KB)'
        Url = 'https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec_onnx/resolve/3fafbc3b5dcf93dd72add9f48368be8a3a2cd33b/inference.yml'
        Sha256 = '27e91d0582f40168aa218303c76e184bc78fa7a5d105aad0cfbad8458b441067'
    }
    @{  # DINOv2 Small, tells whether two photos show alike aircraft. ONNX conversion by
        #   onnx-community: https://huggingface.co/onnx-community/dinov2-small
        File = 'dinov2-small.onnx'; Label = 'similarity model (89 MB)'
        Url = 'https://huggingface.co/onnx-community/dinov2-small/resolve/8b1f705a3a7f6f062f6bdd21986c1583d3ef105d/onnx/model.onnx'
        Sha256 = 'f22797eabf810a75e41de68d378541ebea372122b25c4ce3ef25ff618250c20a'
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

# 4. Aircraft database (tar1090-db). It is replaced upstream, so it cannot be pinned:
#    it is checked by reading it. If a refresh fails, the old one is kept.
$database = Join-Path $models 'aircraft.sqlite'
$csv = Join-Path $models 'aircraft.csv.gz.part'
Write-Host 'Downloading the aircraft database (9 MB)...'
try {
    New-Item -ItemType Directory -Force -Path $models | Out-Null
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri 'https://github.com/wiedehopf/tar1090-db/raw/csv/aircraft.csv.gz' -OutFile $csv -UseBasicParsing -UserAgent 'generic-client'
    # Windows PowerShell 5.1 can turn a program's error output into a script error.
    $ErrorActionPreference = 'Continue'
    & $python (Join-Path $plugin 'engine\registry.py') $csv $database
    $built = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($built -ne 0) { throw 'The downloaded aircraft database could not be used.' }
} catch {
    $ErrorActionPreference = 'Stop'
    if (-not (Test-Path -LiteralPath $database)) { throw }
    Write-Warning "The aircraft database was not refreshed; the old one is kept. $($_.Exception.Message)"
} finally {
    if (Test-Path -LiteralPath $csv) { Remove-Item -LiteralPath $csv -Force }
}

Write-Host "Setup complete. In Lightroom: File > Plug-in Manager > Add > $plugin"
