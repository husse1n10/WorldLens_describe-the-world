# Try WorldLens user accounts on Windows

Use this branch with a disposable database for the first account test. The existing Azure setup can continue in legacy mode until both clients are ready.

## Update the source

If you run WorldLens from a Git checkout, switch to the accounts branch with a clean working tree. For the v0.8.2 Windows folder installed from a ZIP, stop the server with **Ctrl+C** and run this in its existing `backend` folder. This applies the account changes over the earlier Azure backend and web updates.

```powershell
$source = Join-Path $env:TEMP ("worldlens-accounts-" + [guid]::NewGuid().ToString("N"))
git clone --depth 1 --filter=blob:none --sparse --branch feat/worldlens-accounts https://github.com/husse1n10/WorldLens_describe-the-world.git $source
if ($LASTEXITCODE -ne 0) { throw 'GitHub checkout failed.' }
git -C $source sparse-checkout add backend/app backend/scripts backend/web
if ($LASTEXITCODE -ne 0) { throw 'Could not retrieve the account files.' }

$backup = Join-Path 'upgrade-backups' ('accounts-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $backup -ErrorAction Stop | Out-Null
Copy-Item .\app,.\web -Destination $backup -Recurse -ErrorAction Stop
$modules = 'accounts.py','config.py','consent.py','main.py','middleware.py','models.py','repository.py','schema_upgrade.py','schemas.py','streaming.py'
Copy-Item -LiteralPath ($modules | ForEach-Object { Join-Path "$source\backend\app" $_ }) -Destination .\app -Force -ErrorAction Stop
Copy-Item -LiteralPath "$source\backend\web\app.js","$source\backend\web\index.html" -Destination .\web -Force -ErrorAction Stop
Copy-Item -LiteralPath "$source\backend\scripts\create_user.py" -Destination .\scripts -Force -ErrorAction Stop
```

Your `.env`, models, media directory, and TLS certificates stay in place. Back up the database before running the migration. Keep each test database with its own media directory. For a separate SQLite test in the current folder, copy `.env` to a private backup and edit these values while the server is stopped.

```dotenv
DATABASE_URL=sqlite:///./worldlens_accounts_test.db
MEDIA_DIR=media-accounts-test
AUTH_MODE=accounts
```

Run the migration and create accounts. Each account command prompts privately for a password of at least 15 characters.

```powershell
.\.venv\Scripts\python scripts/init_db.py
if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' }
.\.venv\Scripts\python scripts/create_user.py alice
.\.venv\Scripts\python scripts/create_user.py bob
.\.venv\Scripts\python scripts/create_user.py monitor --role admin
.\.venv\Scripts\python scripts/run.py --lan
```

In `AUTH_MODE=accounts`, the server accepts sign-in sessions and rejects the shared `APP_TOKEN`. You can remove the `APP_TOKEN` line from the account-mode configuration. Keep `AZURE_READ_ENDPOINT` and `AZURE_READ_KEY` if you use Azure reading. On the LAN, open the existing HTTPS address with the trusted WorldLens certificate.

To return to the original demo installation, restore the previous database and media settings and select `AUTH_MODE=legacy` with a valid shared token. The account tables can stay in the upgraded schema. Earlier unowned sessions stay accessible only in legacy mode while they are still retained.

## Try separate identities

1. Open `/app` and sign in as Alice. Upload a permitted test image and leave admin sharing off. Confirm the image appears in Alice's memory.
2. Sign in as Bob in a separate browser tab. In **Settings → Device role**, choose **Laptop dashboard**, then go to **Live**. Confirm Alice's session stays private.
3. Sign in as Monitor in a third tab. In **Settings**, open **Registered accounts**. Confirm that Alice's private session stays absent from the session list.
4. As Alice, start a new camera session or upload another permitted photo, this time explicitly allowing admin viewing. In Monitor's dashboard, refresh the session list and open the shared session. Admin access covers viewing protected video and memory. The owner can stop and delete the session.
5. Stop and delete the session as Alice. Refresh Monitor's dashboard and confirm the shared content is gone.

The Android source on this branch has username and password sign-in. The current installed preview uses the legacy shared token. Test the account-capable APK on the phone before switching a shared demo installation to account mode.
