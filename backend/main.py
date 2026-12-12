import uvicorn
import websockets
import asyncpg
from fastapi import FastAPI
from backend.core.lifespan import lifespan
app = FastAPI(lifespan=lifespan)

