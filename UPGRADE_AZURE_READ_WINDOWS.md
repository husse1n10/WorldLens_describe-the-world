# WorldLens Azure Read preview

This update adds an optional Azure OCR button to the Android app. Start from a working WorldLens v0.8.2 backend and phone connection. The ZIP contains an Android debug APK, a small Windows backend update, and these instructions.

## 1. Create the OCR resource

1. Open the [Azure portal](https://portal.azure.com/) on your laptop and search for **Document Intelligence**.
2. Choose **Create**. Select your Azure subscription, a resource group, a supported region, and an available resource name. Choose **Free F0** if your subscription and region offer it. Microsoft lists 500 free pages per month for this tier.
3. After deployment, open the resource and go to **Keys and Endpoint**. Keep this page open on your laptop. The app token and Azure key are separate. Keep the Azure key out of chat, screenshots, and GitHub.

Microsoft's [Document Intelligence setup guide](https://learn.microsoft.com/azure/ai-services/document-intelligence/prebuilt/read?view=doc-intel-4.0.0#get-started-with-read-model) covers resource creation.

## 2. Update the laptop

Download and extract `WorldLens-Azure-0.3.0.zip` to Downloads. The PowerShell example assumes the extracted folder is named `WorldLens-Azure-0.3.0`. Use its actual path if you extracted elsewhere.

Stop WorldLens with **Ctrl+C** in the backend PowerShell window. Run the following from your existing `backend` folder. The commands check for v0.8.2 and back up the current `app` folder before copying the updated Python modules. Your local settings, certificates, database, and models stay in their existing locations.

```powershell
cd "C:\Users\Hussein\Downloads\WorldLens_describe-the-world-main\WorldLens_describe-the-world-main\backend"
$worldLensAzure = Join-Path $env:USERPROFILE 'Downloads\WorldLens-Azure-0.3.0'
$worldLensFiles = Join-Path $worldLensAzure 'backend\app'
if (!(Test-Path "$worldLensFiles\azure_read.py")) { throw 'Set $worldLensAzure to the extracted update folder.' }
if (!(Select-String -LiteralPath '.\app\main.py' -SimpleMatch 'version="0.8.2"' -Quiet)) { throw 'This update requires WorldLens backend v0.8.2.' }
$worldLensBackup = Join-Path 'upgrade-backups' ('azure-read-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $worldLensBackup -ErrorAction Stop | Out-Null
Copy-Item .\app -Destination $worldLensBackup -Recurse -ErrorAction Stop
Copy-Item "$worldLensFiles\*.py" -Destination .\app -Force -ErrorAction Stop
notepad .env
```

Keep the existing `AI_MODE=local` setting. Add these two lines with your resource's actual endpoint and either resource key. Save and close Notepad.

```dotenv
AZURE_READ_ENDPOINT=https://YOUR-RESOURCE.cognitiveservices.azure.com
AZURE_READ_KEY=YOUR_KEY
```

If you have not yet downloaded the Arabic-to-English translation model, run this once. The backend uses it for Arabic signs when the answer language is English or French.

```powershell
.\.venv\Scripts\python scripts/download_models.py --only ar-en
```

Restart the backend and keep the PowerShell window open.

```powershell
.\.venv\Scripts\python scripts/run.py --lan
```

## 3. Read a sign on Android

1. Copy `WorldLens-Azure-0.3.0-debug.apk` to your phone and install it. This test APK opens as **WorldLens Azure** alongside the existing WorldLens app.
2. Open **WorldLens Azure** and connect with the same laptop address and WorldLens app token. On the network used in the demo, the address was `https://192.168.0.29:8000`.
3. Tap **Start with permission**, select **Allow Azure reading for this session**, and confirm that everyone present agrees. Choose **Read**, aim the rear camera at a sign, and tap **Read with Azure**.
4. The answer identifies Azure or local fallback. To compare, hold the phone at the same distance and try **Read sign** on the same sign.

The laptop sends one snapshot for each **Read with Azure** request after it covers detected faces. Aim at signs away from people. WorldLens requests Azure result deletion after reading, and [Microsoft documents storage for up to 24 hours](https://learn.microsoft.com/azure/ai-services/document-intelligence/faq?view=doc-intel-4.0.0#does-document-intelligence-store-my-data). The app asks permission again for each new session. The laptop needs internet access for Azure OCR.

If the Azure button is missing, check both `AZURE_READ` settings, restart the backend, and reconnect the app before starting a new session. If a clear sign repeatedly falls back to local reading, check the Azure endpoint, key, and quota. The existing local translation model can still be uncertain about Arabic numbers even when the OCR succeeds.

To restore the previous backend source, stop the backend and copy the backed-up modules from the `app` folder under `upgrade-backups\azure-read-…` into `backend\app`. Remove the two Azure lines from `.env` and restart.
