"""Development/SSH-tunnel launch, never bind an Internet-facing listener."""
import uvicorn

if __name__ == "__main__":
    uvicorn.run("web.backend.app:create_app", factory=True, host="127.0.0.1",
                port=8765, proxy_headers=False, access_log=False,
                limit_concurrency=32, timeout_keep_alive=5)
