# Deploying PlanCo

## Free, for friends and testers: Render + Neon (no card)

A permanent `https://planco-….onrender.com` link that works while your computer is off. Render runs the app from
`render.yaml` and the `Dockerfile`; Neon keeps the database (accounts and plans). Both have free plans without a card.

1. **Neon** (neon.com): sign up, create a project `planco` in region *Asia Pacific (Singapore)*, and copy the
   **connection string** (`postgresql://…sslmode=require`). Keep it private: it is the database password.
2. **GitHub**: create an empty **private** repository `planco`, and push this folder to it. `.gitignore` keeps out
   `examples/`, `testing/`, `docs/`, `backend/.env`, the databases and `car.glb`.
3. **Render** (render.com): sign up with GitHub, then *New → Blueprint*, pick the `planco` repository. When it asks
   for `DATABASE_URL`, paste the Neon connection string. *Apply*. The first build takes about 10 minutes.
4. Open the `onrender.com` link and create the first account. Every push to GitHub deploys again.

What the free plans mean for testers:
- After 15 minutes without visitors the app sleeps; the next visit waits about a minute while it wakes.
- Accounts, plans, uploaded drawings and site photos are kept (in Neon; `KBP_FILES_IN_DB=1`). Exported files are kept
  only until the app sleeps or restarts, and are simply made again. Neon's free plan holds 1 GB in all.
- 0.1 CPU and 512 MB: PDF and DXF exports are slower than on your computer.
- The assistant runs offline (no AI keys on the server, no paid AI calls). "Forgot password" e-mails need the
  `KBP_SMTP_*` settings in Render's *Environment* page.
- Feedback (account menu) and Contact us (home page) are kept in the database. To have each one e-mailed to you, add in
  Render's *Environment* page: `KBP_FEEDBACK_TO` (your inbox; it is never shown on any page) and the `KBP_SMTP_*`
  settings, for example a Gmail address with an app password: `KBP_SMTP_HOST=smtp.gmail.com`, `KBP_SMTP_PORT=587`,
  `KBP_SMTP_USER`, `KBP_SMTP_PASSWORD` (the 16-letter app password) and `KBP_MAIL_FROM`. The sender's address is set as
  Reply-To, so pressing Reply answers them. Without these, read the messages with
  `python -m app.admin feedback` on your computer, with `DATABASE_URL` set to the Neon address.

## Your own server

PlanCo runs as one container (the API and the app screens) behind Caddy, which serves HTTPS and renews its certificate
on its own. Everything users make (the database, uploaded drawings, exports) is kept in the `planco-data` volume.

A small server is enough: 2 vCPU (shared) and 2 GB memory, 20 GB disk, Docker installed. The steps below use a
Google Cloud VM in Mumbai (asia-south1), close to users in Kerala; any Linux server with Docker works the same way.

## 1. Build the image (on your computer)

The project folder is in OneDrive, and Docker cannot read files OneDrive keeps online-only, so build from a local copy:

```powershell
# from the project folder, in PowerShell
$b = "$env:TEMP\planco-build"; Remove-Item -Recurse -Force $b -ErrorAction SilentlyContinue
robocopy frontend "$b\frontend" /E /XD node_modules dist test-results playwright-report e2e
robocopy backend  "$b\backend"  /E /XD .venv data tests __pycache__ /XF .env *.pyc
Copy-Item Dockerfile, .dockerignore $b
docker build -t planco:latest $b
docker save planco:latest -o planco.tar
```

The image never contains `backend/.env`, `examples/`, `testing/` or anything else listed in `.dockerignore`.

## 2. Create the server (Google Cloud)

```powershell
gcloud config set project YOUR_PROJECT_ID
gcloud compute instances create planco --zone=asia-south1-a --machine-type=e2-small `
  --image-family=debian-12 --image-project=debian-cloud --boot-disk-size=20GB --tags=planco-web
gcloud compute firewall-rules create planco-web --allow=tcp:80,tcp:443 --target-tags=planco-web
gcloud compute ssh planco --zone=asia-south1-a --command "curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker `$USER"
```

Note the server's external IP (`gcloud compute instances list`). Point your domain's A record at it, or use the free
`<ip-with-dashes>.sslip.io` name (for example `34-93-10-20.sslip.io`) until you have a domain.

## 3. Copy and start

```powershell
gcloud compute ssh planco --zone=asia-south1-a --command "mkdir -p ~/planco/deploy"
gcloud compute scp planco.tar deploy\docker-compose.yml deploy\Caddyfile deploy\backup.sh deploy\.env.example planco:~/planco/deploy/ --zone=asia-south1-a
gcloud compute ssh planco --zone=asia-south1-a
```

Then, on the server:

```sh
cd ~/planco/deploy
docker load -i planco.tar && rm planco.tar
cp .env.example .env && nano .env        # SITE_ADDRESS, and the AI keys if you use them
docker compose up -d
docker compose logs -f                   # Caddy prints when the certificate is ready; Ctrl+C to stop watching
```

Open `https://SITE_ADDRESS` and create the first account.

## 4. Backups

`backup.sh` copies the database safely while the app runs and packs the whole data volume into `backups/`, keeping 14 days.
Run it every night and keep a copy off the server:

```sh
chmod +x backup.sh
(crontab -l 2>/dev/null; echo "0 3 * * * cd $HOME/planco/deploy && ./backup.sh") | crontab -
# optional, a copy in Cloud Storage:  gsutil cp backups/planco-$(date +%F).tgz gs://YOUR_BUCKET/
```

To restore: stop the app (`docker compose down`), unpack a backup into the `planco-data` volume, `docker compose up -d`.

## 5. Updating

Build and save a new image as in step 1, copy `planco.tar` to the server, then `docker load -i planco.tar && docker compose up -d`.
The data volume is kept; the database is upgraded in place on start.

## Before going public

- The rule checks are preliminary (they report "review", never "approved") until a registered professional confirms the
  rule values; the drawings say so and the engineer signs them.
- There is no demo login: visitors create an account. The demo account exists only for the automated browser tests.
- AI is optional. Without keys (`KBP_AI_PROVIDER=offline`) plans, checks and all exports still work; reading photos of
  sketches needs a key. API keys go only in `deploy/.env` on the server.
- Third-party content is licensed for this use: 3D models Kenney (CC0), textures Poly Haven (CC0), photos Unsplash
  (credited in `frontend/public/home/credits.json`), fonts with their licence in `frontend/public/fonts/LICENSE.txt`.
- Forgotten passwords: "Forgot password?" e-mails a one-hour link when the `KBP_SMTP_*` settings are filled in (see `.env.example`).
  Without e-mail, the link is written to the server log (`docker compose logs app | grep reset`), or set a temporary password with
  `docker compose exec app python -m app.admin reset-password someone@example.com`.
- Users can share a read-only link to a plan (names, addresses and parcel numbers are left out), download all their data,
  and delete their account from Profile and settings.
