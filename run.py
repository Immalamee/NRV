from __future__ import annotations

import os
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.getenv("NRV_HOST", "127.0.0.1"),
        port=int(os.getenv("NRV_PORT", "18081")),
        proxy_headers=False,
        reload=os.getenv("NRV_RELOAD", "0").strip() == "1",
        timeout_graceful_shutdown=5,
    )
