# Technical Architecture Specification

## Sovereign On-Premise Agentic AI Workbench

---

## 1. End-to-End System Flow Diagram

The diagram below outlines the end-to-end data, inference, and governance lifecycle of the Sovereign On-Premise Agentic AI Workbench:

```
+----------------------------------------------------------------------------------------------------+
|                                      AIR-GAPPED PLANT ENCLAVE                                      |
|                                                                                                    |
|  [ Engineer / Operator ]                                                                           |
|          |                                                                                         |
|          v                                                                                         |
|  [ React 19 + Vite Frontend (Control-Room UI) ]                                                    |
|          |                                                                                         |
|          | HTTPS (TLS 1.3 Internal OT Subnet)                                                      |
|          v                                                                                         |
|  [ FastAPI High-Throughput Async Backend ] <====================+                                  |
|          |                                                      |                                  |
|          +--------------------------------------+               |                                  |
|          | Ingestion Flow                       | Query Flow    |                                  |
|          v                                      v               |                                  |
|  [ Secure Data Ingestion ]              [ LangGraph Agent ] ----+                                  |
|          |                                      |                                                  |
|          v                                      +-------------> [ Tool Invocations ]               |
|  [ Document Processing (OCR/Chunking) ]         |                (FFT, ISO 10816, SAP-PM draft)    |
|          |                                      v                                                  |
|          v                              [ Local RAG Engine ]                                       |
|  [ Local Embeddings Transformer ]               |                                                  |
|    (BAAI/bge-large-en-v1.5)                     +-------------> [ Hybrid Vector Search ]           |
|          |                                                               |                         |
|          v                                                               v                         |
|  [ PostgreSQL 16 + pgvector ] <==========================================+                         |
|    (HNSW Index, 1024-dim, AES-256 NVMe)                                                            |
|                                                                                                    |
|                                                                                                    |
|  [ Local LLM / VLM Inference (Ollama / vLLM) ] <----------------+                                  |
|    (Llama-3-70B-Instruct-Q4 / Qwen2-VL on Dual RTX 6000 Ada)     | Context & Tool Results           |
|          |                                                       |                                 |
|          v                                                       |                                 |
|  [ Grounded Response + Citations Synthesis ] --------------------+                                 |
|          |                                                                                         |
|          v                                                                                         |
|  [ Consequential Action Gate? ]                                                                    |
|          |                                                                                         |
|    +-----+-----+                                                                                   |
|    | YES       | NO                                                                                |
|    v           v                                                                                   |
|  [ Mandatory Human Operator Approval ]                                                             |
|    (Approve / Reject / Modify)                                                                     |
|          |                                                                                         |
|          +----------------------+                                                                  |
|                                 |                                                                  |
|                                 v                                                                  |
|  [ Cryptographic Tamper-Evident Audit Log ]                                                        |
|    (SHA-256 Merkle Chain, SQLite / PostgreSQL Append-Only Ledger)                                 |
|          |                                                                                         |
|          v                                                                                         |
|  [ Verified Response Displayed on Frontend ]                                                       |
+----------------------------------------------------------------------------------------------------+
```

---

## 2. Core Architectural Components

### 2.1 Frontend Layer (Presentation & Human-in-the-Loop HUD)
- **Framework & Build**: React 19, Vite, React Router v7.
- **Styling Architecture**: Vanilla CSS + Tailwind CSS extended with custom industrial control-room tokens (`sov` color system, dark control-room theme, hardware telemetry font styling, scanline overlays, and glow effects).
- **Component Design System**:
  - `AppLayout`: Persistent frame featuring a sticky telemetry header and collapsible navigation sidebar.
  - `Header`: Real-time hardware health HUD (Air-Gap Shield, Tokens/sec throughput, pgvector latency, operator badge).
  - `Sidebar`: Command Core navigation routing across 9 operational workspaces with host enclave status (`Node-01`, `0% WAN Telemetry`).
  - `ChatPage`: Tri-pane workspace providing Session History, Message Feed with markdown rendering, and Grounding Sources & Citations inspection.
  - `DocumentsPage`: Local drag-and-drop ingestion zone, category filtration, and vectorized chunk inspector.
  - `AgentsPage`: Autonomous fleet dashboard with interactive step-by-step reasoning trace modal.
  - `KnowledgePage`: 7-stage interactive RAG pipeline architecture visualizer.
  - `ModelsPage`: On-premise model registry with live parameter gauges and hyperparameter tuning modal.
  - `MonitoringPage`: Hardware telemetry suite with Recharts time-series graphs and cluster node topology.
  - `AuditLogsPage`: Enterprise security log table with full-text search, action filtration, and CSV export.
  - `SettingsPage`: Strict enclave governance toggles (Air-Gap mode lock, endpoint configuration, data privacy masks).
- **State & Communication**: Local reactive state, memoized search filters, and asynchronous service layer (`mockApiService.js`) designed for zero-refactor binding to FastAPI REST and WebSocket endpoints.

### 2.2 Backend & API Layer (Orchestration Engine)
- **Framework**: Python 3.11+ FastAPI asynchronous framework.
- **Server**: Uvicorn running ASGI workers managed by systemd or Docker container runtimes on local Linux host.
- **Protocol Standards**:
  - **REST Endpoints**: CRUD operations for documents, model hyperparameters, audit log queries, and agent configurations.
  - **WebSocket / Server-Sent Events (SSE)**: Streaming token generation, real-time agent reasoning progress, and SCADA telemetry metrics.
- **Data Validation & Schemas**: Pydantic v2 models guaranteeing strict typing for inbound telemetry, chat queries, and tool execution payloads.
- **API Endpoints Architecture**:
  - `/api/v1/auth`: Local authentication and session token issuance.
  - `/api/v1/chat`: Streaming completions, session management, and citation attribution.
  - `/api/v1/documents`: File ingestion, OCR triggers, chunking inspection, and re-indexing.
  - `/api/v1/agents`: Multi-agent trigger, status polling, and execution trace retrieval.
  - `/api/v1/models`: Active model inventory, primary model switching, and hyperparameter updates.
  - `/api/v1/monitoring`: System metrics polling (CPU, GPU, VRAM, RAM, disk I/O).
  - `/api/v1/audit`: Cryptographic log ledger retrieval and CSV export streaming.

### 2.3 Agent Orchestration Layer (LangGraph Engine)
- **Engine**: LangGraph (StateGraph-based multi-agent architecture).
- **Execution Architecture**:
  - **State Graph Pattern**: Directed acyclic and cyclic graphs maintaining conversational state, tool invocation histories, and intermediate reasoning tokens.
  - **Supervisor Pattern**: Central routing supervisor agent dispatching sub-tasks to specialized domain agents (`Maintenance Agent`, `Safety Agent`, `Operations Agent`, `Predictive Diagnostics Agent`).
  - **Checkpointing & Persistence**: Memory-backed or local SQLite checkpointing enabling session recovery and state resumption across long-running diagnostic cycles.
  - **Human-in-the-Loop Interrupts**: Pre-execution validation hooks (`interrupt_before=["consequential_action"]`). Whenever an agent proposes a state-changing operation (e.g., creating a work order, adjusting DCS setpoints), the graph halts execution, persists current state, and pushes an approval request to the frontend.

### 2.4 Local LLM & VLM Inference Engine
- **Runtimes**:
  - **Ollama**: Local containerized inference runner optimized for rapid deployment of GGUF quantized models (e.g., Llama-3-70B-Instruct-Q4_K_M).
  - **vLLM**: High-throughput distributed PagedAttention inference engine optimized for concurrent operator requests and batch tool execution on NVIDIA Tensor Cores.
- **Model Portfolio**:
  - **Primary Diagnostic LLM**: `Llama-3-70B-Instruct-Q4_K_M` (AWQ/GGUF quantized for dual-GPU memory budget).
  - **Code & Logic LLM**: `Qwen-2.5-Coder-32B-Instruct` (high accuracy on complex mathematical balance equations and DCS automation scripts).
  - **Vision-Language Model (VLM)**: `Llama-3.2-Vision-11B` or `Qwen2-VL-7B` for parsing technical P&ID schematics, single-line diagrams, piping isometric drawings, and thermal imaging camera captures.
- **Hardware Acceleration**: CUDA 12.4+, TensorRT-LLM, AWQ 4-bit quantization, and FlashAttention-2.

### 2.5 Retrieval-Augmented Generation (RAG) Architecture
The RAG pipeline operates across 7 deterministic on-premise stages:
1. **Raw Document Ingestion**: Ingests multi-format plant documentation (PDF, TIFF scans, CSV telemetry, CAD text extracts) into an encrypted local staging vault.
2. **Sanitization & OCR**: Strips metadata, cleans OCR artifacts, and extracts tabular engineering data using local Tesseract 5.3 and Camelot/Tabula engines.
3. **Deterministic Chunking**: Splits text into 512-token chunks with 64-token sliding window overlap using `RecursiveCharacterTextSplitter`, preserving section headers and equipment tags.
4. **Vector Embeddings Generation**: Generates 1024-dimensional semantic dense vectors using `BAAI/bge-large-en-v1.5` executing locally on GPU 0 Tensor Cores.
5. **pgvector Storage & Indexing**: Inserts vectors into local PostgreSQL tables equipped with Hierarchical Navigable Small World (HNSW) indexes using cosine distance metric (`m=16, ef_construction=128`).
6. **Hybrid Retrieval & Reranking**: Combines dense vector similarity with sparse lexical matching (BM25) via Reciprocal Rank Fusion (RRF). Top-25 candidates are passed to a local Cross-Encoder (`BAAI/bge-reranker-large`), selecting the top-3 highest-confidence passages.
7. **Conditioned LLM Synthesis**: Formulates prompt with strictly bounded system instructions, injecting verified chunks. The LLM generates the response with mandatory inline citation brackets.

### 2.6 Document Processing & Storage
- **Local OCR**: Tesseract 5.3 Local Engine executing on multi-core CPU threads.
- **Table & Layout Parsing**: Camelot / Tabula / PyMuPDF for extracting pump curve tables, valve calibration matrices, and chemical exposure limits.
- **Storage Subsystem**:
  - **Hot Document Storage**: Local enterprise NVMe RAID-10 partition formatted with ext4/XFS, encrypted with Linux LUKS / AES-256-XTS.
  - **Database Persistence**: Dedicated PostgreSQL data directory with synchronous WAL write-ahead logging.

### 2.7 Authentication, Authorization & RBAC
- **Authentication**: Local JSON Web Token (JWT) with HMAC-SHA256 or optional mutual TLS (mTLS) for workstation-to-server communication.
- **Role-Based Access Control (RBAC)**:
  - `Enclave Admin`: Full access to settings, model registry, audit logs, and hardware parameters.
  - `Reliability Lead`: Access to all plant diagnostics, document ingestion, agent execution, and work order approval.
  - `Plant Engineer / Panel Operator`: Interactive chat, document search, telemetry inspection, and agent execution initiation.
  - `Safety Auditor`: Read-only access to audit logs, safety documents, and compliance records.

### 2.8 Audit Logging & Cryptographic Integrity
- **Log Architecture**: Append-only audit table recording user identity, timestamp, action type, request UUID, security tier, input parameters, and output summary.
- **Tamper-Evidence**:
  - Each audit entry computes a SHA-256 hash incorporating the previous entry's hash, establishing an immutable cryptographic Merkle chain.
  - Regular integrity verification routines detect any database modification, truncation, or row substitution.
- **Export Capabilities**: Client-side and server-side streaming CSV export with RFC 4180 compliance for regulatory inspections.

### 2.9 Industrial Cybersecurity Architecture
- **Air-Gap Boundary**: The host machine has no physical WAN uplink or gateway route to the Internet.
- **Firewall Rules**: Hardware-enforced `iptables` rules dropping all non-local outbound TCP/UDP traffic.
- **Zero Cloud API Egress**: No outbound connections to OpenAI, Anthropic, Hugging Face Hub, or telemetry analytics providers.
- **Memory Security**: Ephemeral prompt and response buffers purged from RAM/VRAM after inference completion; no unencrypted temporary files on disk.

---

## 3. Physical Hardware & Deployment Architecture

### 3.1 On-Premise Host Specifications
The workbench is deployed on dedicated on-premise industrial rack-mount server hardware:
- **Server Chassis**: Supermicro AS-4125GS-TNRT 4U Rackmount Enclave Server.
- **Central Processor**: AMD EPYC 9654 (96 Cores, 192 Threads, 2.4 GHz base, 3.7 GHz boost, 384 MB L3 Cache).
- **GPU Accelerators**: 2x NVIDIA RTX 6000 Ada Generation (48 GB GDDR6 with ECC each = 96 GB Total VRAM).
  - *GPU 0*: Dedicated to primary LLM inference (vLLM / Ollama) and embedding generation.
  - *GPU 1*: Dedicated to auxiliary agent models (Qwen-2.5-Coder), VLM visual processing, and Cross-Encoder reranking.
- **System Memory**: 256 GB ECC DDR5-4800 MHz (8-channel memory architecture).
- **Storage Subsystem**: 8 TB Enterprise NVMe SSD configured in hardware RAID-10 (Read: 4,200 MB/s, Write: 3,800 MB/s).
- **Network Interface**: Dual 25GbE SFP28 connected exclusively to the plant internal DCS/SCADA isolated VLAN (Subnet `10.14.1.0/24`).

### 3.2 Enclave Deployment Topology

```
+----------------------------------------------------------------------------------------------------+
|                                    ON-PREMISE RACK ENCLAVE A-04                                    |
|                                                                                                    |
|  +----------------------------------------------------------------------------------------------+  |
|  | [ COMPUTE NODE-01 ] (IP: 10.14.1.10)                                                         |  |
|  |  - Docker / Podman Container Engine (Air-Gapped)                                             |  |
|  |    * Container 1: React 19 Frontend Web Server (Nginx, port 80/443)                           |  |
|  |    * Container 2: FastAPI Backend Gateway (Uvicorn, port 8000)                               |  |
|  |    * Container 3: vLLM Inference Engine (CUDA 12.4, port 8001)                               |  |
|  |    * Container 4: Ollama Local Inference Runner (port 11434)                                 |  |
|  |    * Container 5: LangGraph Multi-Agent Worker Daemons                                       |  |
|  |    * Container 6: Document Ingestion & Tesseract OCR Pipeline                                |  |
|  +----------------------------------------------------------------------------------------------+  |
|                                                  |                                                 |
|                                                  | Private 25GbE Enclave Interconnect              |
|                                                  v                                                 |
|  +----------------------------------------------------------------------------------------------+  |
|  | [ DATABASE & VECTOR NODE-02 ] (IP: 10.14.1.11)                                               |  |
|  |  - PostgreSQL 16 Enterprise Instance with pgvector Extension                                 |  |
|  |  - Encrypted NVMe Storage Volume (/var/lib/postgresql/data on AES-256 RAID)                   |  |
|  |  - Tamper-Evident Audit Ledger with Cryptographic Merkle Chain                               |  |
|  |  - Automated Local Snapshot & Hot Standby Replication                                        |  |
|  +----------------------------------------------------------------------------------------------+  |
+----------------------------------------------------------------------------------------------------+
```
