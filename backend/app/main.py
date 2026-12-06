from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.api.routes import router, shutdown_games


@asynccontextmanager
async def lifespan(app):
    yield
    await shutdown_games()


app = FastAPI(title='AI Mafia', version='0.1.0', lifespan=lifespan)
app.include_router(router)


@app.get('/health')
def health():
    return {'status': 'ok', 'stage': 'live-procedural-games'}
