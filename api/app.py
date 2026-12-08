import os
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from time import monotonic

import anyio
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, FiniteFloat, PositiveInt

from agent import DEFAULT_API, ROOT, InventoryAgent, Adjustment, ProductInput, build_agent
from api.storage import Inventory, InventoryConflict, ProductNotFound

PREVIEW = ROOT / "preview"


SESSION_IDLE_SECONDS = 30 * 60
SWEEP_SECONDS = 60


@dataclass
class ChatSession:
    agent: InventoryAgent
    turn_lock: Lock = field(default_factory=Lock)
    last_used: float = field(default_factory=monotonic)


class Product(ProductInput):
    id: PositiveInt


class ChatInput(BaseModel):
    session_id: UUID | None = None
    message: str = Field(min_length=1, max_length=2000)


class ChatReply(BaseModel):
    session_id: UUID
    reply: str


def create_app(products_path=None, conversation_log_path=None):
    inventory = Inventory(Path(products_path or os.getenv("PRODUCTS_PATH", ROOT / "products.csv")))
    log_path = Path(conversation_log_path or os.getenv("CONVERSATION_LOG_PATH", ROOT / "conversation_log.csv"))
    sessions = {}
    sessions_lock = Lock()

    def close_idle_sessions():
        with sessions_lock:
            cutoff = monotonic() - SESSION_IDLE_SECONDS
            expired = [key for key, session in sessions.items()
                       if session.last_used <= cutoff and not session.turn_lock.locked()]
            removed = [sessions.pop(key) for key in expired]
        for session in removed:
            session.agent.model_client.close()

    async def sweep_sessions():
        while True:
            await anyio.sleep(SWEEP_SECONDS)
            await anyio.to_thread.run_sync(close_idle_sessions)

    @asynccontextmanager
    async def lifespan(_app):
        with httpx.Client(base_url=os.getenv("INVENTORY_API_URL", DEFAULT_API), timeout=6.0) as client:
            _app.state.inventory_client = client
            try:
                async with anyio.create_task_group() as tasks:
                    tasks.start_soon(sweep_sessions)
                    try:
                        yield
                    finally:
                        tasks.cancel_scope.cancel()
            finally:
                for session in sessions.values():
                    session.agent.model_client.close()
                sessions.clear()

    app = FastAPI(title="Inventory Agent", version="1.0.0", lifespan=lifespan)
    app.mount("/preview", StaticFiles(directory=PREVIEW), name="preview")

    @app.get("/", include_in_schema=False)
    def preview():
        return FileResponse(PREVIEW / "index.html")

    @app.get("/inventory", response_model=list[Product])
    def list_inventory():
        return inventory.list()

    @app.post("/inventory", response_model=Product, status_code=201)
    def add_product(product: ProductInput):
        try:
            return inventory.add(product.model_dump())
        except InventoryConflict as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/inventory/alerts", response_model=list[Product])
    def alerts(threshold: Annotated[FiniteFloat, Query(ge=0)] = 10):
        return [product for product in inventory.list() if product["quantity"] < threshold]

    @app.patch("/inventory/{product_id}", response_model=Product)
    def adjust_quantity(product_id: PositiveInt, adjustment: Adjustment):
        try:
            return inventory.adjust(product_id, adjustment.delta)
        except ProductNotFound as error:
            raise HTTPException(404, str(error)) from error
        except InventoryConflict as error:
            raise HTTPException(409, str(error)) from error

    @app.post("/chat", response_model=ChatReply, include_in_schema=False)
    def chat(body: ChatInput):
        message = body.message.strip()
        if not message:
            raise HTTPException(422, "Enter a message.")
        with sessions_lock:
            session_id = body.session_id
            if session_id not in sessions:
                try:
                    agent = build_agent(app.state.inventory_client, log_path)
                except ValueError as error:
                    raise HTTPException(503, str(error)) from error
                session_id = uuid4()
                sessions[session_id] = ChatSession(agent)
            session = sessions[session_id]
            if not session.turn_lock.acquire(blocking=False):
                raise HTTPException(409, "Wait for the current reply before sending another message.")
        try:
            return ChatReply(session_id=session_id, reply=session.agent.reply(message))
        finally:
            with sessions_lock:
                session.last_used = monotonic()
                session.turn_lock.release()

    return app


app = create_app()
