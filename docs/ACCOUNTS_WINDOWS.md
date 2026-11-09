# Switch WorldLens to user accounts on Windows

The accounts branch includes browser signup and sign-in, private session memory, Azure Read, and Azure Vision descriptions. Use `/app` in the phone browser and `/dashboard` on the laptop. The installed Android preview needs an updated build to sign in to an accounts-mode server.

## 1. Update the laptop

If you use a Git checkout, switch to `feat/worldlens-accounts` and pull the update with a clean working tree. For the existing Azure-enabled v0.8.2 folder installed from a ZIP, stop WorldLens with **Ctrl+C**. Paste this block in PowerShell to update that installation. Adjust the first path if you installed WorldLens elsewhere.

```powershell
Set-Location "$env:USERPROFILE\Downloads\WorldLens_describe-the-world-main\WorldLens_describe-the-world-main\backend" -ErrorAction Stop
$source = Join-Path $env:TEMP ("worldlens-accounts-" + [guid]::NewGuid().ToString("N"))
git clone --depth 1 --filter=blob:none --sparse --branch feat/worldlens-accounts https://github.com/husse1n10/WorldLens_describe-the-world.git $source
if ($LASTEXITCODE -ne 0) { throw 'GitHub checkout failed.' }
git -C $source sparse-checkout add backend/app backend/scripts backend/web
if ($LASTEXITCODE -ne 0) { throw 'Could not retrieve the account files.' }

$sourceBackend = Join-Path $source 'backend'
$files = @(
    'app\accounts.py', 'app\azure_read.py', 'app\azure_vision.py', 'app\config.py',
    'app\consent.py', 'app\main.py', 'app\middleware.py', 'app\models.py',
    'app\repository.py', 'app\schema_upgrade.py', 'app\schemas.py', 'app\streaming.py',
    'scripts\create_user.py', 'web\app.js', 'web\index.html', 'web\styles.css'
)
foreach ($file in $files) {
    if (!(Test-Path -LiteralPath (Join-Path $sourceBackend $file) -PathType Leaf)) {
        throw "Missing update file $file."
    }
}
$backup = Join-Path 'upgrade-backups' ('accounts-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $backup -ErrorAction Stop | Out-Null
Copy-Item -LiteralPath '.\app','.\web','.\.env' -Destination $backup -Recurse -ErrorAction Stop
foreach ($file in $files) {
    Copy-Item -LiteralPath (Join-Path $sourceBackend $file) -Destination $file -Force -ErrorAction Stop
}
Write-Host "Backed up your source and settings to $backup"
notepad .env
```

## 2. Enable sign-in

In Notepad, set these values in `.env`. Replace the existing lines if they are already present. `ALLOW_ACCOUNT_SIGNUP=true` lets people who can reach the server create regular user accounts from the sign-in page.

```dotenv
AUTH_MODE=accounts
ALLOW_ACCOUNT_SIGNUP=true
```

Delete the `APP_TOKEN` line from `.env`. Keep your `DATABASE_URL`, media directory, `AI_MODE=local`, and the existing `AZURE_READ_*` and `AZURE_VISION_*` settings. Save and close Notepad. The database upgrade adds account tables and ownership fields to your existing database. Previous token-mode captures remain subject to normal expiry and are outside the new accounts' history.

## 3. Start WorldLens and create a user

Run these commands in the same terminal.

```powershell
.\.venv\Scripts\python scripts/init_db.py
if ($LASTEXITCODE -ne 0) { throw 'Database setup failed.' }
.\.venv\Scripts\python scripts/run.py --lan --port 8001
```

Open `https://YOUR-LAPTOP-IP:8001/app` and select **Create account**. Enter a username and a password of at least 15 characters, confirm the password, then create the account. Sign in with those credentials. The laptop dashboard is at `/dashboard` on the same address. If a different port is used, match the port in the startup log.

To create a demo administrator, run this from a PowerShell window in `backend`. Admin viewing requires the session owner's permission.

```powershell
.\.venv\Scripts\python scripts/create_user.py monitor --role admin
```

## Check separate identities when testing

1. Open `/app` and sign in as `hussein`. Upload a permitted test image with admin sharing unchecked. Confirm the image appears in your memory.
2. Sign in as a second user in `/dashboard` in a separate browser tab. Confirm your private session stays absent from the list.
3. Sign in as an administrator in a third tab. In **Settings**, open **Registered accounts**. Confirm that your private session stays absent from the admin session list too.
4. As `hussein`, start a new camera session or upload another permitted photo and explicitly allow admin viewing. In the admin dashboard, refresh the session list and open the shared session. Admin access covers viewing protected video and memory. The owner can stop and delete the session.
5. Stop and delete the session as `hussein`. Refresh the admin dashboard and confirm the shared content is gone.

For rollback, set `AUTH_MODE=legacy` and restore the `APP_TOKEN` from the private `.env` backup, then restart. The added database fields can stay in place. Legacy sessions and account sessions have separate access scopes.
