# Project Requirements Document (PRD)

## Project Name
**Sovereign On-Premise Agentic AI Workbench**

---

## 1. Executive Summary & Problem Statement

### 1.1 Problem Statement
In mission-critical industrial continuous-process facilities such as the Mangalore Refinery and Petrochemicals Limited (MRPL) complex, operational data, Piping and Instrumentation Diagrams (P&IDs), process safety information, distributed control system (DCS) telemetry, and standard operating procedures (SOPs) contain proprietary intellectual property, critical infrastructure layout secrets, and sensitive plant operating parameters. 

Transmitting these industrial datasets to external cloud-hosted Generative AI APIs (e.g., OpenAI, Anthropic, Google Cloud) introduces existential security risks, regulatory compliance violations, and intellectual property exposure. Concurrently, plant engineers, reliability specialists, and panel operators face acute cognitive load when troubleshooting high-consequence operational anomalies (e.g., pump vibration spikes, compressor thermal drifts, column overpressure). Diagnostic knowledge is siloed across thousands of dense PDF manuals, legacy equipment OEM documentation, and fragmented incident logs.

### 1.2 Solution Vision
The **Sovereign On-Premise Agentic AI Workbench** is an enterprise-grade, air-gapped, sovereign AI operating platform engineered to execute entirely within the physical on-premise industrial plant security perimeter. Powered by quantized open-weight Large Language Models (LLMs) and Vision-Language Models (VLMs) running on local workstation/server GPU clusters, a local `pgvector` vector database, and LangGraph-driven multi-agent orchestration loops, the workbench delivers:
1. Grounded conversational diagnostic intelligence over proprietary plant technical archives.
2. Continuous autonomous monitoring, root-cause analysis, and work-order generation.
3. Strict zero-cloud-egress guarantees, cryptographically verifiable audit logging, and mandatory human-in-the-loop sign-off for consequential engineering interventions.

---

## 2. Target Users & Personas

| Persona | Role in Facility | Primary Jobs-to-be-Done | Core Workbench Needs |
|---|---|---|---|
| **Reliability Lead / Rotating Equipment Engineer** *(e.g., Eng. Kulkarni)* | Monitors rotating equipment (pumps, compressors, turbines); prevents unplanned turnarounds. | Correlate vibration spectra (FFT), bearing defect frequencies (BPFO/BPFI), and ISO 10816 thresholds to draft SAP PM work orders. | Fast P&ID lookup, automated bearing fault classification, interactive chat with equipment manual citations. |
| **DCS Panel / Operations Engineer** | Oversees continuous refining units (Hydrocracker, FCC, CDU/VDU). | Diagnose column differential pressures, adjust reflux ratios, and prevent compressor surge under varying feed conditions. | Real-time setpoint optimization suggestions, operational limit verification, rapid emergency SOP retrieval. |
| **HSE & Process Safety Officer** | Enforces OSHA 1910, OISD standards, HazMat containment, and permit-to-work compliance. | Validate Hot Work / Confined Space permits, review toxic gas dispersion protocols (H2S, SO2), verify LOTO sequences. | Rapid access to Safety Data Sheets (SDS), compliance cross-referencing, zero-hallucination verification. |
| **Instrumentation & Control Specialist** | Maintains field sensors, transmitters, SCADA communication loops, and PLC setpoints. | Verify instrument loop calibrations, valve actuator characteristics, and fail-safe interlock settings. | Schematics analysis, wiring diagram parsing, sensor drift diagnostics. |
| **Plant Cybersecurity & Enclave Admin** | Manages plant server infrastructure, OT network isolation, and access credentials. | Ensure strict physical air-gap enforcement, manage model weights, monitor GPU/VRAM health, audit user activity. | Enclave configuration toggles, immutable audit trail export, RBAC administration. |

---

## 3. Strategic Goals & Key Objectives

1. **Absolute Data Sovereignty**: Ensure 0% of prompt tokens, telemetry data, or ingested document content ever leaves the on-premise hardware perimeter.
2. **Deterministic Grounding & Zero Hallucination**: Condition every technical recommendation on verified local document chunks indexed in PostgreSQL `pgvector`, enforcing explicit citations (document name, page number, section, similarity score).
3. **Sub-Second Engineering Answers**: Achieve end-to-end retrieval and local inference generation with tokens-per-second exceeding 40 t/s on local dual-GPU hardware.
4. **Autonomous Agent Fleet with Human Governance**: Deploy specialized LangGraph agents for predictive maintenance, safety audits, and operations with an unbreakable human-in-the-loop approval gate for any state-changing actions.
5. **Tamper-Evident Accountability**: Cryptographically record every query, agent reasoning step, tool invocation, and human decision into an immutable audit trail.

---

## 4. Core Features

### 4.1 Industrial Plant Overview Dashboard
- High-level control-room HUD displaying real-time enclave operational health.
- Telemetry indicators: Air-gap status, local inference velocity (t/s), `pgvector` query latency (ms), active agent fleet status.
- Real-time time-series charts rendering GPU/CPU utilization and token generation throughput.
- Chronological activity feed highlighting recent document indexings, agent diagnoses, and SCADA sync alerts.

### 4.2 Sovereign AI Engineering Chat
- Multi-session chat interface dedicated to refinery plant engineering queries.
- Live streaming responses powered by local open-weight LLMs (e.g., Llama-3-70B-Instruct, Qwen-2.5-Coder-32B).
- Synchronized three-panel workspace: Conversation History, Active Chat Feed, and Grounding Sources & Citations Panel.
- Preset engineering prompt triggers (e.g., ISO 10816 vibration limits, LOTO checklist generation, NPSH cavitation limits).
- Direct copy, chunk inspection, and model telemetry badges per message (latency, confidence %, model ID).

### 4.3 Plant Documentation & P&ID Vault
- Drag-and-drop secure local ingestion zone supporting PDFs, scanned technical notes, P&ID CAD extracts, and CSV telemetry logs.
- Automated on-premise document processing: Local OCR (Tesseract 5.3), layout extraction, recursive chunking (512 tokens with 64 overlap), and embedding vector generation.
- Categorized document registry with search, status filters (Indexed vs Processing), and security classification tiers.
- Interactive Vector Chunk Inspector modal displaying extracted chunks, raw token boundaries, and high-dimensional float vectors.

### 4.4 Autonomous Agent Fleet
- Multi-agent deployment interface showcasing 4 dedicated industrial agents:
  - **Maintenance Agent**: Vibration spectral analysis (FFT), bearing defect identification, ISO 10816 evaluation, and SAP PM work order draft generation.
  - **Safety Agent**: OSHA 1910 compliance, HazMat gas leak modeling, LOTO verification, and permit auditing.
  - **Operations Agent**: Column delta-P bottleneck analysis, DCS setpoint optimization, and mass-balance checks.
  - **Predictive Diagnostics Agent**: Thermal imaging analysis, acoustic emission correlation, and Weibull reliability degradation forecasting.
- Interactive Step-by-Step Reasoning Trace Modal visualizing agent thoughts, tool invocations, execution latencies, and generated action drafts.

### 4.5 Knowledge Architecture & RAG Pipeline Visualizer
- Interactive 7-stage pipeline schematic representing the end-to-end RAG lifecycle:
  1. Documents Ingestion
  2. Processing & OCR
  3. Chunking & Overlap
  4. Embeddings Vectorization (BAAI `bge-large-en-v1.5`)
  5. Vector Database Storage (`pgvector` HNSW index)
  6. Hybrid Retrieval & Rerank (Dense + BM25 + Cross-Encoder)
  7. Local Sovereign LLM Synthesis
- Deep-dive stage inspector displaying live parameters, active metrics, and JSON runtime payloads.

### 4.6 On-Premise Model Registry
- Model inventory managing local quantized weights (vLLM / Ollama backbones).
- Live metrics: Parameter scale (70B, 32B), quantization format (AWQ, Q4_K_M), context window capacity (128k), VRAM allocation, and tokens/sec velocity.
- Primary LLM toggle and runtime hyperparameter configuration modal (Temperature slider, Top-P sampling, Enclave system instructions).

### 4.7 Hardware & Enclave Telemetry Monitoring
- Real-time monitoring of host cluster resources: AMD EPYC 9654 96-core CPU, Dual NVIDIA RTX 6000 Ada GPUs (96 GB GDDR6), ECC DDR5 system memory, NVMe RAID-10 storage.
- Recharts visualizations: GPU thermal trends, VRAM allocations, and multi-fleet agent execution rates.
- Enclave physical node topology table tracking Compute Node-01, Vector Node-02, and Storage RAID-10.

### 4.8 Enterprise Security Audit Trail
- Centralized audit ledger recording every user prompt, agent tool execution, document upload, and configuration change.
- Metadata capture: Timestamp, user identity, role, action type, component, status, request UUID, and security classification.
- Full-text search and multi-parameter filtering (by action type and status).
- One-click client-side CSV export and SHA-256 Merkle chain integrity status indicator.

### 4.9 Enclave Governance & Air-Gap Settings
- Security management panel enforcing strict Sovereign Mode policies.
- Data Processing Mode lock (enforced ON-PREMISE).
- External Cloud AI Access kill-switch (hardware firewall blocked).
- Configurable endpoints for local vLLM, Ollama, and `pgvector` connections.
- Terminal auto-lockout timers, telemetry masking toggles, and SCADA alarm webhook settings.

---

## 5. Functional Requirements (FR)

- **FR-1: Secure Local Document Ingestion**: System must allow authorized operators to upload engineering documents. Files must be parsed using local OCR engines without transmitting any data over external networks.
- **FR-2: Deterministic Semantic Chunking & Vectorization**: Uploaded documents must be split using recursive text splitters (512 token chunks, 64 token overlap) and embedded via local open-weight embedding models (1024 dimensions).
- **FR-3: Hybrid Vector Search & Reranking**: System must execute cosine distance similarity queries against PostgreSQL `pgvector` HNSW indexes combined with lexical keyword matching (BM25) and local Cross-Encoder reranking.
- **FR-4: Grounded LLM Generation with Citations**: LLM responses must be synthesized exclusively from retrieved context when answering technical plant questions. Every synthesized factual assertion must reference a source chunk with document name, page, and similarity score.
- **FR-5: LangGraph Multi-Agent Execution**: Agents must autonomously execute reasoning chains, call local tools (e.g., vibration calculators, bearing databases), and synthesize findings into structured recommendations.
- **FR-6: Mandatory Human Approval**: Whenever an agent generates a consequential action (e.g., SAP PM work order dispatch, DCS setpoint adjustment, bypass valve opening), the system must halt and present a human approval interface. No action may be applied automatically.
- **FR-7: Immutable Audit Logging**: Every system action, inference, document ingestion, and operator sign-off must create an immutable audit record containing request UUID, timestamp, operator ID, and integrity hash.
- **FR-8: Local Model Runtime Governance**: Administrators must be able to switch primary models, adjust inference sampling temperatures, and monitor VRAM residency without restarting background daemons.

---

## 6. Non-Functional Requirements (NFR)

- **NFR-1 (Security & Air-Gap Compliance)**: Zero outbound network egress to the public Internet or unauthorized subnets. System must operate flawlessly in a strictly isolated OT/LAN enclave.
- **NFR-2 (Latency & Throughput)**: 
  - Vector similarity search latency < 10 ms for 50,000 document chunks.
  - Initial token generation latency (TTFT) < 400 ms.
  - Sustained streaming generation velocity >= 40 tokens/second on Dual RTX 6000 Ada GPUs.
- **NFR-3 (Data Encryption & Protection)**: 
  - All documents, chunk embeddings, and audit logs encrypted at rest via AES-256-GCM.
  - In-transit communication within the internal plant server rack secured via TLS 1.3.
- **NFR-4 (Reliability & High Availability)**: 
  - 99.9% uptime target for the local workbench container cluster.
  - Automatic memory cleanup and VRAM garbage collection to prevent memory leaks during long-running agent loops.
- **NFR-5 (Usability & Ergonomics)**: 
  - Control-room dark mode UI optimized for low-light operator control rooms.
  - High typographic clarity with dedicated monospace telemetry styling (`font-telemetry`) for engineering measurements.
  - Mobile/tablet responsiveness for field engineers using industrial ruggedized tablets.

---

## 7. Expected Prototype Behavior

1. **Initial Load**: Opens directly to the Plant Operations Overview dashboard showing 100% air-gapped system health, active hardware gauges, and live SCADA sync badges.
2. **Chat Interaction**:
   - Operator selects a preset (e.g., *"Why is Pump P-101 showing abnormal vibration?"*).
   - System displays animated synthesis telemetry.
   - LLM produces a structured diagnostic breakdown referencing ISO 10816-3 Zone C standards and bearing defect frequencies (BPFO at 148 Hz).
   - The right-hand Source Panel automatically populates with 3 verified citations from indexed manuals with similarity ratings (>90%).
3. **Document Ingestion**:
   - Operator triggers document upload via drag-and-drop or modal.
   - System updates document list with "Processing" badge, computes chunking statistics, and switches status to "Indexed" within simulated local pipeline timing.
   - Operator can click the eye icon to inspect vectorized chunks and float arrays.
4. **Agent Execution**:
   - Operator clicks "Execute Agent" on Maintenance Agent.
   - Execution Modal opens, stepping through a 5-stage reasoning sequence with live progress indicators.
   - Generates SAP PM Work Order Draft #WO-88412 for mechanical bearing replacement.
5. **Audit Logging & Export**:
   - Every simulated action appends a verified record to the Audit Log.
   - Clicking "Export CSV" dynamically triggers client-side generation and download of `sovereign_audit_trail_YYYY-MM-DD.csv`.

---

## 8. Success Criteria

| Metric | Target Goal | Verification Method |
|---|---|---|
| **External WAN Data Leakage** | Exactly 0 bytes | Firewall packet capture and air-gap network interface monitoring. |
| **Grounded Retrieval Precision** | >= 95% relevant chunks | Technical evaluation of retrieved chunks against plant manual ground truth. |
| **Hallucination Rate** | 0% ungrounded technical claims | Evaluation using automated RAG Triad (Context Relevance, Groundedness, Answer Relevance). |
| **Inference Generation Velocity** | >= 40 tokens/sec | Local vLLM/Ollama streaming telemetry metrics. |
| **Human Sign-off Compliance** | 100% consequential actions approved | Automated audit ledger check ensuring no work orders execute without logged operator ID. |
| **Operator Time-to-Diagnose** | > 60% reduction | Time trial comparing manual PDF manual search vs. Sovereign AI Workbench chat. |

---

## 9. Scope Boundaries: Inside vs. Outside MVP

### Inside MVP Scope
- Fully functional, highly polished React control-room frontend with 9 primary workspaces.
- Complete visual design system adhering to the `sov` industrial dark control-room theme.
- Interactive simulations of local vLLM inference, `pgvector` hybrid search, and LangGraph agent traces.
- Simulated document ingestion pipeline with vector chunk inspection.
- Grounded citations panel linking AI responses directly to excerpted technical manuals.
- Full audit logging interface with search, multi-parameter filtering, and client-side CSV export.
- System hardware telemetry monitoring with Recharts graphs for GPU, CPU, and agent rates.
- Air-gap governance settings panel with strict security toggles and endpoint configurations.

### Outside MVP Scope (Future Production Phases)
- Direct bidirectional write-back to physical plant PLCs or DCS field buses (read-only telemetry or human-staged work orders in MVP).
- On-premise distributed multi-node fine-tuning pipelines (MVP utilizes pre-trained quantized open-weight models with in-context RAG).
- Multi-site federated enclave synchronization across different physical refineries.
- Live audio/speech processing for Whisper on-premise dictation (placeholder UI present in MVP composer).
- Optical barcode/RFID badge scanner hardware integration for physical terminal unlocking.
