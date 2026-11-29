# WorldLens admin dashboard

Start the WorldLens backend and open `/admin-dashboard`. Sign in with a WorldLens account that has access to the phone session. The protected preview tries WebRTC first and switches to approximately one image per second over HTTPS when video fails. The fallback uses the existing session permissions and keeps the latest protected frame in memory for up to three seconds.

## Frontend development

From the repository root, use Node.js 22.12 or newer.

```bash
cd dashboard
npm ci
npm run dev
```

The development server proxies API calls to the local backend at port 8000. To refresh the bundled deployment assets, run the build and copy the complete `dist` directory contents into `backend/web/admin-dashboard`. Remove obsolete hashed assets when refreshing the committed bundle.

```bash
npm run build
```
