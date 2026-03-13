# Debug Trace Viewer

Lightweight web UI for viewing Langfuse traces from driver-assistant-backend.

## Setup

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows/bash
pip install -r requirements.txt
```

## Configuration

Copy `.env` and fill in real values:

```
LANGFUSE_BASE_URL=https://langfuse.ray.app
LANGFUSE_PUBLIC_KEY=pk-lf-xxx
LANGFUSE_SECRET_KEY=sk-lf-xxx
AUTH_TOKEN=your-secret-token
LANGFUSE_ENVIRONMENTS=development,test,production
```

## Run

```bash
uvicorn app:app --reload --port 8001
```

Open http://localhost:8001/ and enter your AUTH_TOKEN.
