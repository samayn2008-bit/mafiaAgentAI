from contextlib import asynccontextmanager
import os
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

# Load the CLI-created project key before constructing any ElevenLabs client.
project_env = Path(__file__).resolve().parents[2] / '.env'
load_dotenv(project_env)
# Accept model settings from backend/.env when they are absent from the root
# file. Local file settings take precedence over stale shell exports.
project_values = dotenv_values(project_env)
backend_values = dotenv_values(Path(__file__).resolve().parents[1] / '.env')
for name in ('MODEL_PROVIDER', 'MODEL_API_KEY', 'MODEL_NAME'):
    value = project_values.get(name) or backend_values.get(name)
    if value:
        os.environ[name] = value
# The onboarding CLI writes its current credential here. An older exported
# ELEVENLABS_API_KEY from backend/.env must not silently override that key.
project_voice_key = project_values.get('ELEVENLABS_API_KEY')
if project_voice_key:
    os.environ['ELEVENLABS_API_KEY'] = project_voice_key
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
