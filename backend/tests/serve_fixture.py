"""Explicit local browser-test server. Never use as the deployed entry point."""
import os
import uvicorn
from backend import config
from backend.tests.fixtures import fixture_rag

if __name__ == "__main__":
    if config.APP_ENV != "test":
        raise RuntimeError("Fixture server requires APP_ENV=test")
    if config.DATABASE_BACKEND == "mysql" and (
        config.MYSQL_HOST not in {"localhost","127.0.0.1"}
        or not config.MYSQL_DATABASE.startswith("rag_phase1_test_")
    ):
        raise RuntimeError("Fixture server only accepts an isolated loopback test database")
    with fixture_rag():
        from backend.main import app
        uvicorn.run(app,host="127.0.0.1",port=int(os.getenv("TEST_SERVER_PORT","8000")),
                    proxy_headers=False,access_log=False)
