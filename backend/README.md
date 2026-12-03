# UniMate Backend

The backend is a FastAPI application backed by PostgreSQL. This folder holds the API, the Docker Compose setup, and the server deployment files.

## Structure

```text
backend/
├── api/                  FastAPI app, tests, Dockerfile, requirements, seed data
├── ops/                  `unimate` helper command and its Bash completions
├── docker-compose.yml    PostgreSQL and API services
├── .env.example          Environment template
├── Caddyfile             Example reverse-proxy configuration for HTTPS
├── DEPLOYMENT.md         Server setup and operations
├── demo_university.py    Creates a fictional university for App Store screenshots
└── README.md             This file
```

## Requirements

- Docker Engine and Docker Compose
- Python 3.12 to run the API or tests outside Docker

## Configuration

Create `backend/.env` from the template and set a strong `POSTGRES_PASSWORD`:

```powershell
Copy-Item backend\.env.example backend\.env
```

| Variable                                            | Purpose                                                         |
| --------------------------------------------------- | --------------------------------------------------------------- |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Database name, user, and password.                              |
| `DOMAIN`                                            | Public API domain, used by the Caddy deployment.                |
| `WEB_CONCURRENCY`                                   | Number of API worker processes.                                 |
| `DATABASE_URL`                                      | Optional. Overrides the URL built from the `POSTGRES_*` values. |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `EXAM_AI_PASSWORD` | Gemini API key, model name (default `gemini-4-hydrogen`) and shared generation password; generation is disabled unless the key and password are set. |

## Exams

The API creates the new exam tables on startup without deleting existing data. Students can study published packs for their program; moderators with access to the whole program and admins can create classes and review, publish or delete packs. Classes are grouped by year and term. Pack deletion also deletes its questions and their progress.

The Exams page lists active classes first. Managers select the program in Settings and choose the study year, term, and academic year for each class. The fixed UTC calendar treats September–December as term 1 and January–August as term 2; classes from other terms and academic years remain available for study. Class progress counts passed questions in published packs.

Startup adds the academic-year column and updates the class uniqueness constraint without deleting classes or progress. Existing classes are assigned an academic year based on their old start date, or the current academic year if undated; managers can correct it in the class. Requests from older clients without an academic year use their supplied start date or the current academic year. The old date fields and schedule endpoint remain available for those clients, but active status follows the fixed term calendar.

To generate draft questions, configure `GEMINI_API_KEY` and a strong `EXAM_AI_PASSWORD` privately in `backend/.env`, then recreate the backend container. `GEMINI_MODEL` defaults to `gemini-4-hydrogen`. Moderators enter the password in the app. Each request accepts one to five PDF, PPTX, DOCX or UTF-8 text files, at most 5 MB each and 100,000 locally extracted characters in total. PDFs are limited to 50 pages and bounded decoded streams. Original documents and text are sent to Google Gemini, which can analyze visual content; the request disables stored interaction history. UniMate does not retain source files or extracted text, although upload handling may use temporary files and the mobile picker may use its cache. Google's applicable data handling and retention policies still apply; use only material you are authorized to send. Moderators must check answers, explanations and code formatting before publishing. Questions, choices and explanations support Markdown, including backticks for inline code and fenced code blocks. Inline code is purple; add a language name such as `java`, `python`, `sql` or `rust` after an opening fence for syntax highlighting. Gemini is instructed to format code this way, but existing questions and any incorrectly formatted output need manual editing. Accepted typed answers must remain plain text. Generated questions are stored, and generating again replaces the existing questions and their progress. Editing a question's content or answer also clears its recorded passes. Generation is limited to one request at a time per backend worker; keep the Compose default of one worker on the current small server.

`exam_generation_log` records generation attempts, status, model and token counts reported by xAI without logging uploaded content or the password. Some failed provider requests may not include token usage. Live code execution and interactive SQL databases are not supported.

The exam streak counts days in UTC on which the student answers at least one question correctly. A missed day resets the streak if unanswered published questions were available; when there are no outstanding questions, the streak is paused. The previous home-visit streak is not migrated.

The existing API trusts `X-User-Id` and is not secure authentication. The AI password protects generation only; exam management and student progress inherit the existing impersonation risk. See the deployment guide before exposing the service publicly.

The legacy `/socials` API and its tables remain available for older app versions. Startup preserves existing rows and creates missing tables, but it cannot recover social data already deleted by an earlier deployment; recover that data from a backup if necessary.

## Local development

Run these from the repository root. First start PostgreSQL:

```powershell
docker compose --env-file backend/.env -f backend/docker-compose.yml up -d db
```

The database listens on `127.0.0.1:5433` only. Then run the API from `backend/api/`, so Python can find `backend/.env`:

```powershell
Set-Location backend\api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# Destructive: drops and recreates all application tables.
python -m app.seed
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8001
```

The API is at `http://127.0.0.1:8001`. The health check is `/health` and interactive docs are at `/docs`.

Port 8001 matches what the frontend uses by default. If you use another port, set `EXPO_PUBLIC_API_URL` in the frontend (see the [frontend guide](../frontend/README.md)).

To run both the API and the database in Docker instead, run this from the repository root. The API is then published on `127.0.0.1:8001`:

```powershell
docker compose --env-file backend/.env -f backend/docker-compose.yml up -d --build
```

## Database and seed data

`api/seed-data.json` holds the initial institutions and buttons. `python -m app.seed` loads it, but it **drops and recreates application tables**. That deletes users, news, and poll votes, so only run it on an empty database or when you deliberately want a reset. To protect older clients, seeding is blocked if legacy social tables already exist.

Open a database shell with:

```powershell
docker compose --env-file backend/.env -f backend/docker-compose.yml exec db psql -U unimate -d unimate
```

## Administration

From `backend/api/`, manage admin access by user ID:

```powershell
python -m app.admin list
python -m app.admin grant USER_ID
python -m app.admin revoke USER_ID
```

A user's ID is shown at the bottom of the app's Menu. Moderators are assigned a scope by an admin in the app.

## Tests

The tests drop and recreate their tables, so they need a dedicated PostgreSQL test database. Never point them at production.

```powershell
docker compose --env-file backend/.env -f backend/docker-compose.yml exec db createdb -U unimate unimate_test
Set-Location backend\api
$env:TEST_DATABASE_URL = "postgresql+psycopg://unimate:PASSWORD@127.0.0.1:5433/unimate_test"
python -m unittest discover -s tests
```

Replace `PASSWORD` with your local `POSTGRES_PASSWORD`, URL-encoded if it contains special characters.

The exam API smoke tests use a disposable in-memory database and never touch PostgreSQL:

```powershell
python -m unittest discover -s tests -p test_exams.py -v
```

These smoke tests do not replace testing the additive migration and API against PostgreSQL.

## Helper command: `unimate`

`ops/unimate` wraps the common Docker and admin tasks. Install it once in Bash, from the repository root:

```bash
source backend/ops/install.sh
```

After that it works from any directory:

```bash
unimate start            # start containers
unimate stop             # stop containers
unimate restart          # recreate backend and reload backend/.env; leaves db running
unimate status           # show container state
unimate logs backend     # follow logs; use "db" for the database
unimate update           # git pull, rebuild the API, wait until healthy
unimate update -b BRANCH # switch to an origin branch and update it
unimate list             # list accounts
unimate grant USER_ID    # make a user admin
unimate revoke USER_ID   # remove admin access
unimate delete USER_ID   # delete a user permanently
unimate chuni USER_ID kdg/acs   # move a user to another institution/program
unimate seed             # destructive reset, asks for confirmation; blocked if social tables exist
unimate backup           # write a database dump to ~/unimate-backups/
unimate help
```

It uses `sudo docker compose` and `git pull --ff-only`, and finds the repository relative to its own location. `unimate update` also updates the helper itself (it lives in the repo), so new commands work right after an update; open a new terminal for refreshed tab completion.
With `-b`, it fetches the named branch from `origin`, switches to its local branch (creating a tracking branch if necessary), and fast-forwards it. Git refuses conflicting local changes or divergent history; resolve those before retrying. If the fast-forward fails, the checkout may already have switched, but the backend is not rebuilt.

## Demo data for screenshots

`demo_university.py` adds or removes a fictional university through the admin API:

```powershell
python backend\demo_university.py API_URL ADMIN_USER_ID
python backend\demo_university.py API_URL ADMIN_USER_ID --remove
```

## Deployment

For Ubuntu setup, HTTPS with Caddy, updates, backups, and recovery, see [DEPLOYMENT.md](DEPLOYMENT.md). The API listens on `127.0.0.1:8001` and should only be exposed through Caddy, never directly.
