# Ubuntu Server Deployment and Operations

This guide runs the UniMate FastAPI backend and PostgreSQL in Docker Compose, with Caddy installed on Ubuntu providing public HTTPS. The frontend is a separate Expo mobile app and is built for users' phones; it is not served by this backend deployment.

The Compose project is `unimate`; its services are named `backend` and `db`. PostgreSQL and the backend are published only on loopback (`127.0.0.1:5433` and `127.0.0.1:8001`); Caddy proxies requests from ports 80 and 443 to the backend. Run Compose commands from the repository root using `backend/docker-compose.yml` and `backend/.env`. Use `sudo` with Docker unless you intentionally configure Docker access for your account. Membership in the `docker` group grants root-equivalent access.

## Quick helper command: `unimate`

Install the helper from the repository root:

```bash
source backend/ops/install.sh
```

Then use the shortcut for common operations:

```bash
unimate start
unimate restart
unimate status
unimate logs backend
unimate logs db
unimate update
unimate update -b BRANCH
unimate list
unimate grant USER_ID
unimate revoke USER_ID
unimate delete USER_ID
unimate chuni USER_ID kdg/acs
unimate backup
unimate seed      # destructive, asks for confirmation
unimate help
```

The helper finds the repository relative to its own location, so `unimate` works from any directory. It uses `sudo docker compose` for Compose commands and `git pull --ff-only` for updates. `unimate update` pulls the latest code, which includes the helper itself, and rebuilds the API, so new commands are available as soon as it finishes. Open a new terminal (or run `source backend/ops/install.sh` again) to refresh tab completions.

Use `unimate restart` after changing `backend/.env` to recreate the backend and load the new settings. It leaves the database container running and briefly interrupts the API.

Use `unimate update -b BRANCH` to fetch a branch from `origin`, switch to its local branch (creating a tracking branch if needed), and fast-forward before rebuilding. Conflicting local changes or divergent local history must be resolved first. If the fast-forward fails, the checkout may already have switched, but the backend is not rebuilt. This switches the server's checkout and deploys that branch; check that it is compatible with the existing database and deployed mobile clients before running it.

## Current deployment: finish setup

If Compose has already started `db` and `backend` and the database has already been seeded, **do not seed again**. Follow these steps to finish HTTPS and verify the deployment.

### 1. Check DNS and the API

Make sure the A record for the API hostname (for example, `api.unimate.be`) points to this server's public IPv4 address. Only create an AAAA record if the server is reachable at that public IPv6 address. Check DNS and the backend from the server:

```bash
getent ahostsv4 api.unimate.be
curl -fsS http://127.0.0.1:8001/health
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml ps
```

The health endpoint should return `{"status":"ok"}`, and `db` should be healthy. Replace `api.unimate.be` in commands and configuration below if using another hostname. Ports 80 and 443 must be allowed by both UFW and the hosting provider's firewall; SSH must remain allowed.

### 2. Rotate the database password if it has been shared

If the current database password was posted in chat, email, a screenshot, or another shared place, treat it as compromised and replace it. Changing `backend/.env` alone does **not** change the password inside an already-initialized PostgreSQL volume.

Generate a fresh password:

```bash
openssl rand -hex 32
```

Copy it privately. First update `POSTGRES_PASSWORD` in `backend/.env` to the new value and save the file. Then change the password stored in the running database; `\password` prompts without echoing the value:

```bash
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec db psql -U unimate -d unimate
```

At the `psql` prompt, enter:

```text
\password unimate
```

Enter the same new password twice, then exit with `\q`. Recreate the backend container so it reads the updated `.env`:

```bash
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml up -d --force-recreate backend
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml ps
curl -fsS http://127.0.0.1:8001/health
```

If the database role or database has a different name, use the values of `POSTGRES_USER` and `POSTGRES_DB` in `backend/.env`. If the password has already been rotated this way, do not repeat these steps.

Protect `backend/.env` and keep it out of version control:

```bash
chmod 600 backend/.env
git status --short
```

Never paste `backend/.env`, database passwords, or unredacted `docker compose --env-file backend/.env -f backend/docker-compose.yml config` output into chat or public logs.

### 3. Install and configure Caddy for HTTPS

Install Caddy using its official [Debian/Ubuntu instructions](https://caddyserver.com/docs/install#debian-ubuntu-raspbian). The repository [Caddyfile](Caddyfile) is an example; replace `api.example.com` with your real hostname before using it. The system service does not automatically read the project's `backend/.env`. Create `/etc/caddy/Caddyfile` with the real hostname:

```caddyfile
api.unimate.be {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8001
}
```

Then validate, reload, and test:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
curl --fail https://api.unimate.be/health
```

Caddy obtains and renews HTTPS certificates automatically when DNS resolves to this server and the internet can reach ports 80 and 443. If HTTPS fails, check the DNS record, both firewalls, and Caddy logs:

```bash
sudo journalctl -u caddy -n 100 --no-pager
```

The API docs are available at `https://api.unimate.be/docs`. The current API's client-supplied `X-User-Id` identity is not secure authentication; do not expose real users' private data or admin operations publicly until proper authentication and authorization have been implemented.

Exam tables are added automatically on backend startup; back up the database before deploying and do not run the destructive test suite or seed command against production. To enable question generation, set `GEMINI_API_KEY` and `EXAM_AI_PASSWORD` in `backend/.env`, optionally set `GEMINI_MODEL` (default `gemini-4-hydrogen`), and run `unimate restart`. Existing `XAI_API_KEY` and `XAI_MODEL` settings no longer enable generation. Older app builds still say that material is sent to Grok, so update the app or inform moderators that it is now sent to Google Gemini. Keep both secrets out of the app build and logs. The password only protects AI generation: other exam-management actions still inherit the insecure identity scheme described above. Uploaded documents and text are sent to Google Gemini with interaction storage disabled; Google's applicable data handling and retention policies still apply. Token usage is recorded in `exam_generation_log` when returned by the provider.

### 4. Configure the mobile app

Set `EXPO_PUBLIC_API_URL` to `https://api.unimate.be` in the Expo/EAS production environment **before** building the mobile app. The value is compiled into the app; changing the server's `.env` does not update an existing mobile build. Never use `localhost`, `127.0.0.1`, or port `8001` in a production mobile build.

From `frontend/`, configure EAS if it is not already configured, then build:

```bash
npx eas-cli@latest login
npx eas-cli@latest init
npx eas-cli@latest build:configure
npx eas-cli@latest build --platform android --profile production --environment production
```

For iOS, use `--platform ios` and test the resulting build with TestFlight. Configure the app identifiers in `frontend/app.json` and the production API URL in the EAS production environment. Store publication also requires the corresponding Apple or Google developer account and store review setup.

## First-time deployment reference

Use this section only when setting up a new server and empty database. If the database was already seeded, skip the seed step; it is destructive.

1. Point the API hostname's DNS A record to the server's public IPv4 address. Only add an AAAA record if public IPv6 is configured and working.
2. Allow SSH, TCP 80, and TCP 443 in UFW and in the hosting provider's firewall. Do not expose PostgreSQL or backend port 8001 publicly.
3. Install Docker Engine and Compose from Docker's official Ubuntu apt repository, then enable Docker:

   ```bash
   sudo apt-get update
   sudo apt-get install -y ca-certificates curl
   sudo install -m 0755 -d /etc/apt/keyrings
   sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
   sudo chmod a+r /etc/apt/keyrings/docker.asc
   sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null <<EOF
   Types: deb
   URIs: https://download.docker.com/linux/ubuntu
   Suites: $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
   Components: stable
   Architectures: $(dpkg --print-architecture)
   Signed-By: /etc/apt/keyrings/docker.asc
   EOF
   sudo apt-get update
   sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
   sudo systemctl enable --now docker
   sudo docker version
   sudo docker compose version
   ```

4. Clone the repository and configure secrets:

   ```bash
   git clone <your-repository-url> unimate
   cd unimate
   cp backend/.env.example backend/.env
   openssl rand -hex 32
   nano backend/.env
   chmod 600 backend/.env
   ```

   Put the generated password in `POSTGRES_PASSWORD` and the API hostname in `DOMAIN`. Keep the generated password private. `WEB_CONCURRENCY` is set to `1` by Compose for the API container; this is suitable as a conservative starting point for a 1-vCPU, 1-GB server.

5. Validate without printing resolved secrets, build the backend, and start PostgreSQL:

   ```bash
   sudo docker compose --env-file backend/.env -f backend/docker-compose.yml config --quiet
   sudo docker compose --env-file backend/.env -f backend/docker-compose.yml build backend
   sudo docker compose --env-file backend/.env -f backend/docker-compose.yml up -d db
   sudo docker compose --env-file backend/.env -f backend/docker-compose.yml ps
   ```

   Wait until `db` reports healthy before proceeding. If it does not, inspect `sudo docker compose --env-file backend/.env -f backend/docker-compose.yml logs --tail=100 db`.

6. Seed a new, empty database once:

   ```bash
   sudo docker compose --env-file backend/.env -f backend/docker-compose.yml run --rm backend python -m app.seed
   ```

   **Seeding drops and recreates application tables and deletes app data**, including users, news, and poll votes. It refuses to run when legacy social tables exist, to preserve their data. Never run this for normal starts, updates, or troubleshooting.

7. Start and check the backend:

   ```bash
   sudo docker compose --env-file backend/.env -f backend/docker-compose.yml up -d backend
   sudo docker compose --env-file backend/.env -f backend/docker-compose.yml ps
   curl -fsS http://127.0.0.1:8001/health
   ```

8. Install and configure Caddy as described in “Install and configure Caddy for HTTPS” above. Then set the mobile app's production API URL and build it as described above.

## Day-to-day management

Run Compose commands from `~/unimate` (the repository root):

```bash
# Show service state (db should be healthy)
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml ps

# Follow logs; Ctrl+C stops following, not the services
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml logs -f backend
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml logs -f db

# Restart one service
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml restart backend
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml restart db

# Stop containers but retain database files
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml down

# Start existing services again
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml up -d
```

To check the API externally, use `curl -fsS https://api.unimate.be/health` from a machine with network access. Replace the example hostname with yours. The backend's local-only port can also be checked on the server using `curl -fsS http://127.0.0.1:8001/health`.

### Update application code

Before updating, make a database backup using the instructions below. Then, from the repository root:

```bash
git pull
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml build backend
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml up -d backend
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml ps
curl -fsS https://api.unimate.be/health
```

Routine code updates do not need a database seed or volume removal. If a change specifically requires a schema migration, follow that change's migration instructions; do not run the destructive seed as a substitute.

### Manage admin accounts

From the repository root on the server:

```bash
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec backend python -m app.admin list
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec backend python -m app.admin grant USER_ID
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec backend python -m app.admin revoke USER_ID
```

Replace `USER_ID` with the user's ID. Grant admin access only to trusted accounts. This app's current identity mechanism is not safe for public admin access until real authentication is implemented.

Delete a user or move them to another program (format `institution/program`, e.g. `kdg/acs`; a bare institution works only if it has a single program):

```bash
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec backend python -m app.admin delete USER_ID
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec backend python -m app.admin chuni USER_ID kdg/acs
```

Deleting is permanent and asks for no confirmation. Changing a program keeps the user's role and moderator scope.

## Local development commands

Run from the repository root; secrets live in `backend/.env` (copy `backend/.env.example` first). Locally, `docker compose` is used without `sudo`.

```bash
# PostgreSQL only
docker compose --env-file backend/.env -f backend/docker-compose.yml up -d db

# API and database in Docker (API on 127.0.0.1:8001)
docker compose --env-file backend/.env -f backend/docker-compose.yml up -d --build

# Database shell
docker compose --env-file backend/.env -f backend/docker-compose.yml exec db psql -U unimate -d unimate
```

To run the API directly, from `backend/api/` with its virtual environment activated (`python -m app.seed` is destructive: use it only on an empty database):

```bash
python -m app.seed
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
python -m app.admin list    # also grant / revoke / delete USER_ID, chuni USER_ID INSTITUTION/PROGRAM
```

## Never do this

- `python -m app.seed` (or `unimate seed`) on a live database: it deletes users, news and votes.
- `docker compose ... down -v`: it deletes the persistent PostgreSQL volume.
- Expose port 8001: Caddy should be the public API entry point.

## Database backups and restore

Store backups outside the repository, restrict access, and copy them off the server. A backup on the same server will not protect against server or disk loss:

```bash
mkdir -p "$HOME/unimate-backups"
chmod 700 "$HOME/unimate-backups"
umask 077
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' \
  > "$HOME/unimate-backups/unimate-$(date +%F-%H%M%S).sql"
```

Verify that the backup file is non-empty and arrange encrypted off-server storage. Periodically test restoring into a separate, disposable database.

Restoring replaces the current database contents. Only do this deliberately after preserving a current backup. The commands below **delete and recreate the configured database** before restoring; replace the path with the exact backup to restore:

```bash
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml stop backend
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec db sh -c 'dropdb --if-exists -U "$POSTGRES_USER" --maintenance-db=postgres "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" -O "$POSTGRES_USER" "$POSTGRES_DB"'
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < "$HOME/unimate-backups/backup-to-restore.sql"
sudo docker compose --env-file backend/.env -f backend/docker-compose.yml start backend
```

If the restore command fails, keep the backend stopped and resolve the restore error before restarting it. Do not use `docker compose --env-file backend/.env -f backend/docker-compose.yml down -v` to troubleshoot: it deletes the persistent database volume.

## Security and capacity notes

- Keep ports 5433 and 8001 private. Compose binds both services to loopback; only Caddy should provide the public API entry point.
- `backend/.env` contains the database password. Keep it private, use strong unique secrets, and rotate any secret that has been shared.
- Docker-published ports can bypass assumptions about UFW filtering; the loopback bind is intentional.
- The current API trusts a client-provided `X-User-Id` header as identity. It is not proof of identity and may permit impersonation. Implement verified authentication and authorization before public use with real user data or admin actions.
- This is a single small server, not a highly available deployment. Monitor disk space, memory, logs, and backups. The Compose configuration uses one API worker to limit memory use on a 1-GB server.
