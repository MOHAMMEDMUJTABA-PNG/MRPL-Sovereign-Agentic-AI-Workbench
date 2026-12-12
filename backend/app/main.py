import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.documents import router as documents_router
from app.api.rag import router as rag_router
from app.api.agent import router as agent_router
from app.api.agents import router as agents_fleet_router
from app.rag.bm25 import bm25_index
from app.rag.vector_store import vector_store_service

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Air-gapped server lifespan management.
    On startup, reconstructs the BM25 keyword index from stored document chunks
    in PostgreSQL / fallback store so hybrid retrieval is immediately operational.
    """
    try:
        chunks = vector_store_service.get_all_chunks()
        if chunks:
            chunk_map = {c.chunk_id: c for c in chunks}
            bm25_index.build(chunk_map)
            logger.info(f"BM25 index successfully reconstructed with {len(chunk_map)} chunks on startup.")
        else:
            logger.info("Vault storage empty on startup; BM25 index initialized empty.")
    except Exception as err:
        logger.warning(f"Non-fatal error rebuilding BM25 index on startup: {err}")
    yield


app = FastAPI(
    title="MRPL Sovereign AI Backend",
    description="Air-Gapped Sovereign On-Premise Agentic AI Backend for Mangalore Refinery & Petrochemicals Limited",
    version="0.2.0",
    lifespan=lifespan,
)

# Enable CORS for air-gapped sovereign control room interface
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "*",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount document ingestion routes
app.include_router(documents_router, prefix="/api/v1/documents", tags=["documents"])
app.include_router(documents_router, prefix="/api/documents", tags=["documents"])

# Mount RAG query routes
app.include_router(rag_router, prefix="/api/v1/rag", tags=["rag"])

# Mount LangGraph sovereign query agent routes
app.include_router(agent_router, prefix="/api/v1/agent", tags=["agent"])

# Mount specialized autonomous agent fleet & operator sign-off routes
app.include_router(agents_fleet_router, prefix="/api/v1/agents", tags=["agents"])
app.include_router(agents_fleet_router, prefix="/api/agents", tags=["agents"])


@app.get("/")
def root():
    return {
        "message": "MRPL Backend is running",
        "status": "online"
    }
