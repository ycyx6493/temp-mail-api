from __future__ import annotations

import uvicorn

from app.api import create_app
from app.config import load_settings

settings = load_settings()
app = create_app(settings=settings, start_smtp=True)


if __name__ == "__main__":
    uvicorn.run(app, host=settings.api_host, port=settings.api_port)
