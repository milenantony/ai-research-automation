# Windows frontend and Linux backend

Run the React development server on Windows and the FastAPI backend with PostgreSQL and pgvector on Linux. The backend uses Gemini and the academic paper services over the internet.

## Linux with Docker Compose

Copy the repository to the Linux machine. From its root, copy .env.linux.example to .env.linux. Set POSTGRES_PASSWORD, GEMINI_API_KEY, and GEMINI_MODEL. Use a URL-compatible database password and a model available to your Gemini account.

```bash
docker compose --env-file .env.linux -f compose.linux.yaml up --build -d
docker compose --env-file .env.linux -f compose.linux.yaml logs -f backend
```

The backend startup script runs Alembic migrations and the passage storage SQL before starting Uvicorn. The database persists in the paperx_data Docker volume. This Compose configuration creates its own database; migrate existing PostgreSQL data separately if needed.

From Windows, check http://LINUX_HOST:8000/healthz using the Linux machine's reachable address.

## Windows frontend

From the repository root in PowerShell, run

```powershell
cd frontend
Copy-Item .env.example .env.local
```

Set PAPERX_API_URL in .env.local to the backend address, such as http://192.168.1.50:8000. Then run

```powershell
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open http://127.0.0.1:5173/#/workspace. Vite proxies /research-jobs and /auth to the configured backend. Restart Vite after changing the environment file. With PAPERX_API_URL unset, the proxy defaults to http://127.0.0.1:8000.

## Full application image

The root Dockerfile builds the frontend and serves its assets from FastAPI. Provide DATABASE_URL, GEMINI_API_KEY, and GEMINI_MODEL for a PostgreSQL database with pgvector support. The startup script uses PORT, defaulting to 10000. The repository also includes render.yaml for hosted deployment.
