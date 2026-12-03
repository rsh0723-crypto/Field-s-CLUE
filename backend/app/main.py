from contextlib import asynccontextmanager
from secrets import token_bytes

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.agent.ask import OpenAIAskProvider
from app.agent.ask_routes import router as ask_router
from app.agent.provider import OpenAIProvider
from app.agent.routes import router as agent_router
from app.agent.symptom_routes import router as symptom_router
from app.agent.symptoms import OpenAISymptomProvider
from app.charset import JsonCharsetMiddleware
from app.checklists import router as checklist_router
from app.config import Settings
from app.database import database_engine
from app.demo_access import DemoAccess, DemoAccessMiddleware
from app.demo_access import router as auth_router
from app.demo_fixture_routes import router as demo_fixture_router
from app.farm_layout import router as layout_router
from app.farm_location import router as location_router
from app.fertilizer import router as fertilizer_router
from app.geocoding import AddressSearch
from app.knowledge.routes import router as knowledge_router
from app.pesticide_registry import router as pesticide_router
from app.photos.routes import router as photo_router
from app.record_drafts import router as record_draft_router
from app.refresh import RefreshGuard
from app.refresh import router as refresh_router
from app.routes import router
from app.soil import router as soil_router
from app.weather.inbox import router as inbox_router
from app.weather.pattern import KmaPattern
from app.weather.pattern import jobs_router as pattern_jobs_router
from app.weather.pattern import router as pattern_router


class HealthResponse(BaseModel):
    status: str
    service: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        yield
        app.state.engine.dispose()

    app = FastAPI(title="밭의단서 API", version="0.2.0", lifespan=lifespan)
    app.state.engine = database_engine(settings.database_url)
    app.state.settings = settings
    app.state.demo_access = DemoAccess(app.state.engine, settings)
    app.state.refresh_guard = RefreshGuard()
    app.state.address_search = AddressSearch()
    api_key = settings.openai_api_key.get_secret_value().strip()
    model = settings.openai_model.strip()
    app.state.agent_provider = OpenAIProvider(api_key, model) if api_key and model else None
    app.state.ask_provider = OpenAIAskProvider(api_key, model) if api_key and model else None
    app.state.symptom_provider = (
        OpenAISymptomProvider(api_key, model, vision_model=settings.openai_vision_model.strip())
        if api_key and model else None
    )
    app.state.agent_draft_key = token_bytes(32)
    app.state.weather_pattern = KmaPattern(settings.forecast_api_key.get_secret_value().strip())
    app.include_router(router)
    app.include_router(auth_router)
    app.include_router(demo_fixture_router)
    app.include_router(location_router)
    app.include_router(knowledge_router)
    app.include_router(photo_router)
    app.include_router(agent_router)
    app.include_router(checklist_router)
    app.include_router(refresh_router)
    app.include_router(soil_router)
    app.include_router(inbox_router)
    app.include_router(record_draft_router)
    app.include_router(pesticide_router)
    app.include_router(layout_router)
    app.include_router(ask_router)
    app.include_router(symptom_router)
    app.include_router(pattern_router)
    app.include_router(pattern_jobs_router)
    app.include_router(fertilizer_router)
    app.add_middleware(DemoAccessMiddleware, service=app.state.demo_access)
    app.add_middleware(JsonCharsetMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Accept", "Content-Type", "Authorization"],
    )

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        # Liveness only: no database or third-party API readiness is implied.
        return HealthResponse(status="ok", service="fields-clue-api")

    return app


app = create_app()
