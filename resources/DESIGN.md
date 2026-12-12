# Frontend Design System & Architecture Specification (DESIGN.md)

## Sovereign On-Premise Agentic AI Workbench

---

## 1. Visual Style & Aesthetic Philosophy

The Sovereign On-Premise Agentic AI Workbench frontend is engineered around an **Industrial Control Room / Cyber-Physical Command Core** aesthetic. Designed for 24/7 mission-critical operations in petroleum refinery control rooms, the visual style prioritizes:
- **Low-Eye-Strain Dark Palette**: Deep navy, slate, and charcoal backgrounds that reduce glare in subdued lighting.
- **High-Information Density**: Compact, precise telemetry metrics with dedicated monospace typographic hierarchy for numbers, timestamps, and equipment tags.
- **Cyber-Physical State Cues**: Glowing accent indicators, pulsing status pings, and air-gap security badges that provide immediate situational awareness.
- **Glassmorphism & Tactical Accents**: Subtle glass borders (`card-glass`), radar gradients (`radar-glow`), and technical background grids (`tech-grid`).

---

## 2. Color Palette & Token System

The design system is defined in `tailwind.config.js` under the custom `sov` namespace and augmented in `src/index.css`:

### 2.1 Core Palette Tokens

| Token Name | Hex Code | Purpose & Usage |
|---|---|---|
| `sov-dark` | `#070b12` | Primary application canvas background and deep container base. |
| `sov-surface` | `#0d131f` | Card bodies, panel backgrounds, and table containers. |
| `sov-card` | `#121a29` | Elevated card surfaces, hovered navigation items, and dropdowns. |
| `sov-card-hover` | `#162033` | Interactive hover state for cards and list rows. |
| `sov-border` | `#1e293b` | Default divider lines, card borders, and table separators. |
| `sov-border-light` | `#2d3e58` | Highlighted borders, focused input rings, and active tab indicators. |
| `sov-accent` | `#06b6d4` | Primary brand cyan; used for primary buttons, active links, and key telemetry. |
| `sov-accent-glow` | `#0891b2` | Deep cyan glow and focus-visible outlines. |
| `sov-emerald` | `#10b981` | Air-gapped operational status, online agents, verified integrity, and success indicators. |
| `sov-amber` | `#f59e0b` | GPU compute thermals, processing queues, warnings, and pending approvals. |
| `sov-red` | `#ef4444` | ISO 10816 Zone D violations, emergency alerts, blocked connections, and error badges. |
| `sov-muted` | `#94a3b8` | Secondary labels, disabled states, and auxiliary timestamps. |
| `sov-text` | `#f1f5f9` | Primary text headings, metric values, and high-contrast content. |

### 2.2 Box Shadow Tokens

| Shadow Token | CSS Value | Usage |
|---|---|---|
| `shadow-glow-cyan` | `0 0 20px -5px rgba(6, 182, 212, 0.25)` | Primary call-to-action buttons and active pipeline nodes. |
| `shadow-glow-emerald` | `0 0 20px -5px rgba(16, 185, 129, 0.25)` | Air-gapped status chips and successful completion modals. |
| `shadow-glow-amber` | `0 0 20px -5px rgba(245, 158, 11, 0.25)` | High GPU load warnings and pending review items. |

### 2.3 Custom CSS Pattern Utilities (`src/index.css`)
- `.tech-grid`: 32px by 32px faint industrial grid overlay generated with dual linear gradients.
- `.radar-glow`: Radial gradient providing subtle cyan ambiance (`radial-gradient(circle at 50% 0%, rgba(6, 182, 212, 0.12), transparent 70%)`).
- `.card-glass`: Frosted glass backing with `backdrop-filter: blur(12px)` and 7% opacity white border.
- `.card-glass-hover`: Elevated glass surface on hover with cyan border highlighting (`rgba(6, 182, 212, 0.35)`).
- `.font-telemetry`: JetBrains Mono fallback with tabular figures (`tnum 1`) and slashed zeros (`zero 1`).
- `.scanline-overlay`: Subtle 4px CRT scanline texture for high-tech telemetry views.
- **Custom Scrollbars**: Sleek 6px thumb in `#1e293b` with `#090e17` track for all overflow viewports.

---

## 3. Typography & Text Hierarchy

The workbench uses a dual-font typographic system:
1. **Sans-Serif (`font-sans`)**: `Inter`, `-apple-system`, `BlinkMacSystemFont`, `Segoe UI`, `Roboto`, `sans-serif`.
   - Used for primary UI labels, headings, chat responses, and descriptive copy.
2. **Monospace / Telemetry (`font-mono` / `font-telemetry`)**: `JetBrains Mono`, `ui-monospace`, `SFMono-Regular`, `Menlo`, `Monaco`, `Consolas`, `monospace`.
   - Used for engineering measurements, token counts, timestamps, equipment tags (e.g. `P-101`, `C-302`), IP addresses, and JSON payloads.

| Element | Font Family | Size / Weight | Color | Example |
|---|---|---|---|---|
| **Page Title** | Sans-Serif | `text-xl` or `text-2xl` / Bold (`700`) | `#ffffff` / `#f1f5f9` | "Plant Operations Overview" |
| **Section Heading** | Monospace | `text-xs` / Semibold (`600`) / Uppercase | `#cbd5e1` / Cyan | "SYSTEM HEALTH & HARDWARE TELEMETRY" |
| **Telemetry Metric** | Monospace (`font-telemetry`) | `text-xl` or `text-2xl` / Bold (`700`) | `#f1f5f9` | "48.6 t/s", "8.4 mm/s" |
| **Body Copy** | Sans-Serif | `text-xs` (`12px`) / Normal (`400`) | `#94a3b8` / `#cbd5e1` | Chat text, descriptions |
| **Micro Labels** | Monospace | `text-[10px]` / Medium (`500`) / Uppercase | `#64748b` | "CHUNK #1 (TOKENS 0-512)" |

---

## 4. Application Layout Architecture

The application layout is implemented in `src/components/layout/AppLayout.jsx` and structured into three primary structural tiers:

```
+-----------------------------------------------------------------------------------+
|  [SIDEBAR]         |  [STICKY HEADER]                                             |
|  Width: 16rem      |  Height: 4rem (h-16), backdrop-blur-md                       |
|  (w-64)            |  Title, Subtitle, Air-Gap Chip, t/s Rate, pgvector, User    |
|                    +--------------------------------------------------------------+
|  Brand Lock Icon   |  [MAIN CONTENT VIEWPORT]                                     |
|  SOVEREIGN v2.4    |  Padding: p-4 to p-6 (lg:p-6)                                |
|                    |  Overflow-y-auto, full dynamic height                        |
|  Command Core      |                                                              |
|  Navigation Items  |  (Rendered Page: Overview, Chat, Documents, Agents, etc.)    |
|  (9 Routes)        |                                                              |
|                    |                                                              |
|  Sovereign Mode    |                                                              |
|  Air-Gapped Status |                                                              |
+--------------------+--------------------------------------------------------------+
```

### 4.1 Header (`src/components/layout/Header.jsx`)
- **Left Side**: Mobile hamburger menu toggle + dynamic route title and subtitle derived from `routeTitles` mapping.
- **Right Side Hardware HUD**:
  - **Air-Gap Shield Badge**: Emerald shield icon with `AIR-GAPPED` text.
  - **Local Inference Speed**: Amber zap icon with live tokens/sec readout (`48.6 t/s`).
  - **Vector DB Latency**: Cyan database icon with `pgvector 4.2ms` indicator.
  - **User Identity Chip**: Monospace user monogram avatar (`EK`) with operator name (`Eng. Kulkarni`) and role (`Reliability Lead`).

### 4.2 Sidebar (`src/components/layout/Sidebar.jsx`)
- **Brand Identity**: Cyan glowing padlock icon with pulsing emerald ping dot, uppercase `SOVEREIGN` title, and `v2.4` badge.
- **Navigation (Command Core)**: 9 distinct routes mapped with active state cyan inset glow (`shadow-[inset_0_0_12px_rgba(6,182,212,0.15)]`):
  1. Overview (`/`)
  2. AI Chat (`/chat` - Live badge)
  3. Documents (`/documents`)
  4. Agents (`/agents` - 4 Active badge)
  5. Knowledge (`/knowledge`)
  6. Models (`/models`)
  7. Monitoring (`/monitoring`)
  8. Audit Logs (`/audit-logs`)
  9. Settings (`/settings`)
- **Footer Status Block**: Enclave card showing `Sovereign Mode: AIR-GAPPED`, `Host Enclave: Node-01 (Dual RTX)`, and `Ext. Telemetry: 0% (Blocked)`.

---

## 5. UI Component Library

### 5.1 Button (`src/components/common/Button.jsx`)
- **Variants**:
  - `primary`: Solid cyan background with dark text, cyan border, and `shadow-glow-cyan`.
  - `secondary`: Slate background `#1e293b` with light text and subtle border.
  - `emerald`: Solid emerald background with dark text and `shadow-glow-emerald`.
  - `outline`: Transparent background with slate border, highlighting on hover.
  - `danger`: Red translucent background with red border and red text.
  - `ghost`: Transparent borderless button for compact action rows.
- **Sizes**: `sm` (text-xs, py-1.5), `md` (text-sm, py-2), `lg` (text-base, py-2.5).
- **Features**: Built-in `Loader2` spinning indicator for async loading states, left and right icon slots, and active scale feedback (`active:scale-[0.98]`).

### 5.2 Card (`src/components/common/Card.jsx`)
- Elevated container with `#0d131f` background, `#1e293b` border, and rounded corners (`rounded-xl`).
- Optional header with lower opacity slate background (`bg-slate-900/40`), optional footer, and hover effect toggle.

### 5.3 Badge (`src/components/common/Badge.jsx`)
- Compact monospace tag supporting 6 color palettes: `emerald`, `cyan`, `amber`, `red`, `slate`, `purple`.
- Supports optional glowing dot and animated pulse ping.

### 5.4 MetricCard (`src/components/common/MetricCard.jsx`)
- Telemetry block rendering uppercase micro-labels, prominent values (`text-xl font-bold font-telemetry`), units, and optional utilization progress bars.

### 5.5 StatusCard (`src/components/common/StatusCard.jsx`)
- Large metric overview card featuring an icon avatar, main value, sub-label, status badge, and trend indicator.

### 5.6 DataTable (`src/components/common/DataTable.jsx`)
- Universal data grid with instant search bar, column configuration, custom render functions, striped hover highlights, and pagination controls.

### 5.7 Modal (`src/components/common/Modal.jsx`)
- Centered dialog with backdrop blur (`backdrop-blur-sm`), custom header icon, dismiss button, and animated entrance.

---

## 6. Page-by-Page Design Inspection

### 6.1 Overview Page (`src/pages/OverviewPage.jsx`)
- **Hero Banner**: Deep gradient banner (`from-[#0d1527] via-[#09101d] to-[#070b12]`) with cyan blurred accent glow, operational status badge, welcoming the plant engineer, and quick CTA buttons to open chat or deploy agents.
- **Top Metrics Grid**: 4 StatusCards tracking Local LLM Status, RAG Knowledge Base vectors, Active Agents, and Air-Gapped System Health.
- **Telemetry Charts**: Integrated Recharts AreaChart showing 7-hour historical inference throughput and GPU utilization.
- **Recent Activities Feed**: Categorized events with custom icons, timestamps, and direct link to the Audit Trail.

### 6.2 AI Engineering Chat (`src/pages/ChatPage.jsx`)
- **Layout**: Full-height three-panel workspace:
  1. *Left Panel (Collapsible)*: Conversation session list with status tags and message counts.
  2. *Center Panel*: Message history feed with markdown rendering, inline telemetry footers, preset prompt pills, and message composer (with attachment, text, voice placeholder, and submit buttons).
  3. *Right Panel (Collapsible)*: Grounding sources and citations panel.
- **Citations Display**: Each AI message shows grounding chips. Clicking them highlights the citation in the right panel with source document name, page, section, and similarity percentage.

### 6.3 Documents & P&ID Vault (`src/pages/DocumentsPage.jsx`)
- **Drag-and-Drop Dropzone**: Border-dashed drop area with drag-active state highlights, token limits, and OCR specifications.
- **Category Filter Pills**: Quick category filters (Equipment Manual, HSE, Engineering Specs, SOPs, Instrumentation).
- **Documents Table**: List showing title, category, file size, chunk count, status badge, and action buttons.
- **Inspection Modal**: Deep-dive chunk viewer rendering sample vectorized tokens and floating-point vector arrays.

### 6.4 Autonomous Agent Fleet (`src/pages/AgentsPage.jsx`)
- **Agent Cards Grid**: High-density cards showing purpose, tool list badges, historical execution statistics (last run, total runs, success rate), and "Execute Agent" trigger.
- **Reasoning Trace Modal**: Animated 5-step decision chain displaying telemetry ingestion, FFT spectral analysis, RAG retrieval, LLM reasoning, and generated SAP PM work order draft.

### 6.5 Knowledge Architecture Pipeline (`src/pages/KnowledgePage.jsx`)
- **Interactive 7-Node Visualizer**: Horizontal (desktop) and vertical (tablet/mobile) connected flow representing the RAG journey from raw PDF to synthesized response.
- **Stage Inspector**: Parameter gauges, runtime descriptions, and live JSON payload viewer.

### 6.6 On-Premise Model Registry (`src/pages/ModelsPage.jsx`)
- **Model Cards**: Detailed cards showing parameter size, quantization method, context window, tokens/sec velocity, and target GPU enclave.
- **Hyperparameter Tuning Modal**: Interactive sliders for Temperature (0.0 - 1.0) and Top-P (0.5 - 1.0), along with system prompt instructions.

### 6.7 Hardware & Monitoring (`src/pages/MonitoringPage.jsx`)
- **Hardware Telemetry**: 8 real-time cards tracking AMD EPYC CPU load, dual RTX 6000 Ada thermals and VRAM usage, ECC RAM, and query latencies.
- **Recharts Analytics**: Compute utilization area charts and multi-fleet agent execution bar charts.
- **Topology Grid**: Node status cards for Compute Node-01, Vector Node-02, and NVMe RAID-10 storage.

### 6.8 Audit Logs (`src/pages/AuditLogsPage.jsx`)
- **Filter Toolbar**: Search input, action-type selector, and status filter.
- **Audit Table**: Monospace table rendering timestamp, operator, role, action, component, status, request UUID, and security tier.
- **Integrity Footer**: Cryptographic Merkle chain indicator and client-side CSV export trigger.

### 6.9 Settings & Governance (`src/pages/SettingsPage.jsx`)
- **Vertical Tab Navigation**: Security, General, Model Runtime, Data Privacy, SCADA Alerts, and System Hardware.
- **Enclave Controls**: Hard-locked On-Premise Processing mode, disabled external cloud AI indicator, endpoint URL inputs, and auto-lockout timers.

---

## 7. Responsive Behavior & Breakpoints

The design uses standard Tailwind CSS breakpoints optimized for industrial devices:
- **Mobile (`< 640px`)**: Single-column layouts, hamburger drawer for sidebar, stacked metric cards.
- **Tablet (`640px - 1024px`)**: Two-column grids, collapsible chat sidebars, scrollable category pill bars.
- **Desktop (`1024px - 1280px`)**: Full sidebar navigation, three-panel chat layout, side-by-side telemetry charts.
- **Large Control Room Displays (`> 1280px` / `xl` / `2xl`)**: Expanded 4-column metric grids, 7-column horizontal pipeline diagrams, and full operator identity chips in the header.

---

## 8. Iconography Standards

All UI icons are sourced from `lucide-react`:
- **Security & Integrity**: `Shield`, `ShieldCheck`, `ShieldAlert`, `Lock`.
- **Compute & Hardware**: `Cpu`, `Server`, `Zap`, `Activity`, `HardDrive`, `Radio`.
- **Data & Documents**: `Database`, `Files`, `FileText`, `FileCheck`, `Layers`, `Network`.
- **Agents & AI**: `Bot`, `Sparkles`, `Terminal`, `Sliders`, `Wrench`.
- **Navigation & Actions**: `LayoutDashboard`, `MessageSquare`, `Send`, `UploadCloud`, `Eye`, `RefreshCw`, `Download`.
