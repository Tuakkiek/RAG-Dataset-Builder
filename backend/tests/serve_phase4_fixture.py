"""Loopback-only browser fixture, temporary SQLite + validated query vectors + Mock LLM."""
import os
from pathlib import Path

import uvicorn
from sqlalchemy import insert,select

from backend import config,database as db
from backend.security import hash_password

if __name__=='__main__':
    root=(config.ROOT_DIR/'tmp/phase4-browser').resolve()
    if (config.APP_ENV!='test' or config.DATABASE_BACKEND!='sqlite'
        or not config.APP_DB_PATH.resolve().is_relative_to(root)
        or config.LLM_PROVIDER!='mock' or config.EMBEDDING_PROVIDER!='mock'):
        raise RuntimeError('Browser fixture requires isolated test SQLite and explicit mock providers')
    db.init_db()
    with db.get_conn() as conn:
        if not conn.execute(select(db.users.c.id).where(db.users.c.user_name=='PHASE4BROWSER')).first():
            conn.execute(insert(db.users).values(user_name='PHASE4BROWSER',password_hash=hash_password('TemporaryTest123!'),
                role='USER',is_active=True,created_at=db.utc_now()))
    from backend.main import app
    uvicorn.run(app,host='127.0.0.1',port=int(os.getenv('TEST_SERVER_PORT','8004')),proxy_headers=False,access_log=False)
