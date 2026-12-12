from contextlib import asynccontextmanager
from fastapi import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: runs once before the app starts accepting requests
    app.state.items = []
    print("App starting up")

    yield  # App runs and handles incoming requests here

    # Shutdown: runs once when the app stops
    app.state.items.clear()
    print("App shutting down")