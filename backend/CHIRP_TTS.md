# Optional Google HD voice

Enable the [Cloud Text-to-Speech API](https://console.cloud.google.com/apis/library/texttospeech.googleapis.com)
in a Google Cloud project with billing. Configure [Application Default Credentials](https://docs.cloud.google.com/text-to-speech/docs/authentication)
for the account that runs the WorldLens backend. For an Azure deployment, Google recommends workload identity federation.
For a private development demo, you can test with user ADC in the VM account that runs the service.

Install the optional SDK in the same Python environment as the backend:

```sh
python -m pip install google-cloud-texttospeech==2.38.0
```

Set these values in the backend's `.env` and restart the service:

```dotenv
CHIRP_PROJECT_ID=your-google-cloud-project-id
CHIRP_SPEAKER=Achernar
CHIRP_MONTHLY_LIMIT=900000
```

`CHIRP_CREDENTIALS_FILE` is optional. If set, it must point to a trusted ADC
credential file outside the repository and readable by the service account.
Otherwise, the Google library uses its normal ADC discovery. The credentials
need permission to use the Text-to-Speech API in `CHIRP_PROJECT_ID`.

The mobile app selects Google HD voice at sign-in when the server offers it.
Camera and photo permission screens explain that Google receives the speech
text. Turn off **Use Google HD voice** in Settings for local playback in that
sign-in. Achernar supports US English and French from France. If Google is
unavailable or the cap is reached, speech falls back to Piper when installed,
then to the device voice.

The cap counts synthesis attempts, including timeouts. The ledger stores only
the month and the character count in `chirp-usage.sqlite3` under `AUDIT_DIR`.
Keep this file across restarts and use one ledger for the WorldLens deployment.
The cap covers WorldLens requests on this deployment. Other apps on the
same Google billing account can also consume its free allowance.
