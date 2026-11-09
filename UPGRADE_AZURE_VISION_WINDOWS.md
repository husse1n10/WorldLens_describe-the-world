# Azure Vision scene descriptions on Windows

This update adds **Describe image with Azure** to **Test a saved image** in the WorldLens web app. It uses one uploaded photo after permission and face covering, then requests a caption and object detection from the Computer Vision resource. Azure bills those two features as separate transactions. French output uses the existing laptop translation model.

## Update your existing v0.8.2 Azure installation

Stop WorldLens with **Ctrl+C** in its PowerShell window. Paste this in PowerShell to fetch the demo branch, back up the installed source, and copy the files for this feature.

```powershell
Set-Location "$env:USERPROFILE\Downloads\WorldLens_describe-the-world-main\WorldLens_describe-the-world-main\backend" -ErrorAction Stop
$source = Join-Path $env:TEMP ('worldlens-vision-' + [guid]::NewGuid().ToString('N'))
git clone --depth 1 --filter=blob:none --sparse --branch feat/android-assistant https://github.com/husse1n10/WorldLens_describe-the-world.git $source
if ($LASTEXITCODE -ne 0) { throw 'GitHub checkout failed.' }
git -C $source sparse-checkout add backend/app backend/web
if ($LASTEXITCODE -ne 0) { throw 'Could not retrieve the update files.' }

$backup = Join-Path 'upgrade-backups' ('azure-vision-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $backup -ErrorAction Stop | Out-Null
Copy-Item .\app,.\web -Destination $backup -Recurse -ErrorAction Stop
$modules = 'azure_vision.py','config.py','consent.py','main.py','schemas.py'
Copy-Item -LiteralPath ($modules | ForEach-Object { Join-Path "$source\backend\app" $_ }) -Destination .\app -Force -ErrorAction Stop
Copy-Item -LiteralPath "$source\backend\web\app.js","$source\backend\web\index.html" -Destination .\web -Force -ErrorAction Stop
notepad .env
```

In Azure Portal, open your **Computer Vision** resource and go to **Keys and Endpoint**. Add the following lines to your current `.env`. Use the resource's actual endpoint and key. Keep `AI_MODE=local` and the existing `AZURE_READ` settings for OCR.

```dotenv
AZURE_VISION_ENDPOINT=https://YOUR-COMPUTER-VISION-RESOURCE.cognitiveservices.azure.com
AZURE_VISION_KEY=YOUR_COMPUTER_VISION_KEY
```

Save and close Notepad, then restart the backend.

```powershell
.\.venv\Scripts\python scripts/run.py --lan
```

Open `/app` on your WorldLens HTTPS address and connect. Under **Test a saved image**, choose a photo, click **Describe image with Azure**, and confirm both permissions. The laptop first processes the uploaded photo for local history. The result then shows **Described with Azure** on success. If Azure is unavailable or unsure, the local description stays visible.
