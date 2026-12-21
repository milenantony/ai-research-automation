# Windows frontend and Linux backend

Run React and Vite on Windows. Run FastAPI, PostgreSQL and pgvector on Linux using Docker Compose. The backend calls Gemini and the paper discovery services over the internet.

## Linux

Copy the project to the Linux machine. From the repository root, copy `.env.linux.example` to `.env.linux` and fill in `POSTGRES_PASSWORD`, `GEMINI_API_KEY` and `GEMINI_MODEL`. Use a long random hexadecimal database password and a Gemini model available to your account.

With Docker and Docker Compose installed, start the services.

```bash
docker compose --env-file .env.linux -f compose.linux.yaml up --build -d
docker compose --env-file .env.linux -f compose.linux.yaml logs -f backend
```

The backend runs database migrations and enables pgvector at startup. The database uses a persistent Docker volume. This setup creates a new database. To retain existing research jobs, migrate the existing PostgreSQL data before using the new database.

The Windows computer must be able to reach the Linux backend on port 8000. Check `http://LINUX_HOST:8000/healthz` using the Linux machine's reachable address.

## Windows

From the repository root, enter `frontend` and copy `.env.example` to `.env.local`. Set `PAPERX_API_URL` to the Linux backend address, for example `http://192.168.1.50:8000`.

```cmd
cd frontend
copy .env.example .env.local
```

After editing `.env.local`, start the frontend.

```cmd
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173/#/workspace`. Vite forwards the application's API requests to Linux. Restart Vite after changing `.env.local`. The existing all-local Windows setup still works when `PAPERX_API_URL` is unset.
