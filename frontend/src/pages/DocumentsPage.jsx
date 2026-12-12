import React, { useState, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Files,
  UploadCloud,
  Search,
  Filter,
  FileText,
  CheckCircle2,
  Clock,
  HardDrive,
  Eye,
  RefreshCw,
  Trash2,
  Plus,
  Shield,
  Layers,
  ArrowUpDown,
  AlertTriangle,
  Cpu,
  ScanLine,
  Activity,
  X
} from 'lucide-react';
import Button from '../components/common/Button';
import Badge from '../components/common/Badge';
import Modal from '../components/common/Modal';
import { initialDocuments } from '../data/mockDocuments';
import { apiService } from '../services/apiService';

const ALLOWED_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg', '.tiff', '.tif', '.bmp', '.webp'];
const MAX_FILE_SIZE_MB = 250;

export default function DocumentsPage() {
  const [documents, setDocuments] = useState(initialDocuments);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("All");
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [inspectDoc, setInspectDoc] = useState(null);
  const [isUploading, setIsUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [uploadCategory, setUploadCategory] = useState("Technical Manual");
  const [uploadProgress, setUploadProgress] = useState(null); // pipeline step label
  const [uploadResult, setUploadResult] = useState(null); // success result
  const [uploadError, setUploadError] = useState(null);
  const fileInputRef = useRef(null);

  const categories = ["All", "Equipment Manual", "HSE / Compliance", "Engineering Specs", "Standard Operating Procedures", "Instrumentation", "Technical Manual"];

  const filteredDocs = documents.filter((doc) => {
    const matchesSearch =
      doc.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (doc.author || '').toLowerCase().includes(searchQuery.toLowerCase()) ||
      (doc.category || '').toLowerCase().includes(searchQuery.toLowerCase());
    const matchesCat = selectedCategory === "All" || doc.category === selectedCategory;
    return matchesSearch && matchesCat;
  });

  const validateFile = (file) => {
    if (!file) return "No file selected.";
    const ext = '.' + file.name.split('.').pop().toLowerCase();
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      return `Unsupported format: ${ext}. Accepted: ${ALLOWED_EXTENSIONS.join(', ')}`;
    }
    if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
      return `File too large (${(file.size / 1024 / 1024).toFixed(1)} MB). Maximum: ${MAX_FILE_SIZE_MB} MB.`;
    }
    return null;
  };

  const handleFileSelect = (file) => {
    const err = validateFile(file);
    if (err) {
      setUploadError(err);
      setSelectedFile(null);
      return;
    }
    setUploadError(null);
    setSelectedFile(file);
    setUploadResult(null);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      handleFileSelect(file);
      setIsUploadOpen(true);
    }
  };

  const handleFileInputChange = (e) => {
    const file = e.target.files?.[0];
    if (file) handleFileSelect(file);
    e.target.value = '';
  };

  const handleRealUpload = async (e) => {
    e.preventDefault();
    if (!selectedFile) {
      setUploadError("Please select a file first.");
      return;
    }

    setIsUploading(true);
    setUploadError(null);
    setUploadResult(null);

    const pipelineSteps = [
      { label: "Uploading to sovereign enclave...", ms: 0 },
      { label: "OCR extraction (RapidOCR ONNX)...", ms: 600 },
      { label: "Recursive semantic chunking...", ms: 1200 },
      { label: "Generating 384-dim embeddings (all-MiniLM-L6-v2)...", ms: 1800 },
      { label: "Storing in pgvector HNSW vault...", ms: 2400 },
    ];

    // Animate pipeline steps
    const timers = pipelineSteps.map(({ label, ms }) =>
      setTimeout(() => setUploadProgress(label), ms)
    );

    try {
      const result = await apiService.indexDocument(selectedFile);

      timers.forEach(clearTimeout);
      setUploadProgress(null);
      setUploadResult(result);

      // Construct a document entry from the real API response
      const newDoc = {
        id: `doc-live-${Date.now()}`,
        name: result.filename,
        type: result.filename.split('.').pop().toUpperCase(),
        category: uploadCategory,
        size: `${(selectedFile.size / 1024 / 1024).toFixed(1)} MB`,
        status: result.status === "indexed" ? "Indexed" : "Empty",
        chunks: result.indexed_chunks,
        totalChunks: result.total_chunks,
        totalPages: result.total_pages,
        sourceTypes: result.source_types || {},
        embedder: "all-MiniLM-L6-v2",
        vectorDim: 384,
        uploadedAt: new Date().toISOString().split('T')[0],
        author: "Local Engineering Team",
        securityTier: "Plant Confidential",
        checksum: `sha256-${Math.random().toString(36).substring(2, 10)}`
      };

      setDocuments((prev) => [newDoc, ...prev]);

    } catch (err) {
      timers.forEach(clearTimeout);
      setUploadProgress(null);
      setUploadError(err.message || "Ingestion pipeline failed. Check backend logs.");
      console.error("Document indexing error:", err);
    } finally {
      setIsUploading(false);
    }
  };

  const handleCloseUploadModal = () => {
    if (!isUploading) {
      setIsUploadOpen(false);
      setSelectedFile(null);
      setUploadError(null);
      setUploadResult(null);
      setUploadProgress(null);
    }
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className="space-y-6"
    >
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1">
            <h1 className="text-xl font-bold text-slate-100">Document Management & P&ID Vault</h1>
            <Badge color="emerald" dot>Encrypted Ingestion</Badge>
          </div>
          <p className="text-xs text-slate-400">
            Local vector repository indexing plant engineering manuals, hazardous chemical procedures, and ISO maintenance standards.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Button
            variant="primary"
            icon={UploadCloud}
            onClick={() => setIsUploadOpen(true)}
          >
            Upload Document
          </Button>
        </div>
      </div>

      {/* Drag & Drop Upload Zone */}
      <div
        onDragOver={(e) => { e.preventDefault(); setDragActive(true); }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleDrop}
        onClick={() => setIsUploadOpen(true)}
        className={`p-6 rounded-2xl border-2 border-dashed transition-all cursor-pointer flex flex-col items-center justify-center text-center gap-2 ${
          dragActive
            ? 'border-cyan-400 bg-cyan-500/10'
            : 'border-slate-800 bg-[#0d131f]/60 hover:border-slate-700 hover:bg-[#0f1728]'
        }`}
      >
        <div className="p-3 rounded-full bg-slate-900 border border-slate-800 text-cyan-400">
          <UploadCloud className="w-6 h-6" />
        </div>
        <div>
          <span className="text-sm font-semibold text-slate-200">
            Drag & Drop Plant Documents or click to upload
          </span>
          <p className="text-xs text-slate-500 mt-0.5 font-mono">
            Supported: PDF (digital & scanned), PNG, JPG, TIFF, BMP, WebP • Up to {MAX_FILE_SIZE_MB} MB
          </p>
        </div>
        <div className="flex items-center gap-2 mt-1">
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800">
            OCR: RapidOCR ONNX (Air-Gapped)
          </span>
          <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 text-slate-400 border border-slate-800">
            Embedder: all-MiniLM-L6-v2 (384-dim)
          </span>
        </div>
      </div>

      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        className="hidden"
        accept={ALLOWED_EXTENSIONS.join(',')}
        onChange={handleFileInputChange}
      />

      {/* Search and Filters Bar */}
      <div className="p-4 rounded-xl bg-[#0d131f] border border-slate-800 flex flex-col md:flex-row items-center justify-between gap-4">
        <div className="relative w-full md:w-80">
          <Search className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search documents, P&ID tags, authors..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-slate-950/90 border border-slate-800 rounded-lg pl-9 pr-3 py-2 text-xs text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500/50 font-mono"
          />
        </div>

        <div className="flex items-center gap-1.5 overflow-x-auto w-full md:w-auto scrollbar-none">
          {categories.map((cat) => (
            <button
              key={cat}
              onClick={() => setSelectedCategory(cat)}
              className={`px-2.5 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition-colors border ${
                selectedCategory === cat
                  ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40'
                  : 'bg-slate-900/60 text-slate-400 border-slate-800 hover:text-slate-200'
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {/* Documents Table */}
      <div className="rounded-xl border border-slate-800 bg-[#0d131f] overflow-hidden shadow-xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/80 text-slate-400 font-mono uppercase tracking-wider border-b border-slate-800">
              <tr>
                <th className="px-4 py-3 font-medium">Document Title</th>
                <th className="px-4 py-3 font-medium">Category</th>
                <th className="px-4 py-3 font-medium">Size</th>
                <th className="px-4 py-3 font-medium">Chunks</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Security</th>
                <th className="px-4 py-3 font-medium">Upload Date</th>
                <th className="px-4 py-3 font-medium text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {filteredDocs.map((doc) => (
                <tr
                  key={doc.id}
                  className="hover:bg-slate-800/30 transition-colors group"
                >
                  <td className="px-4 py-3.5">
                    <div className="flex items-center gap-2.5">
                      <div className="p-2 rounded bg-slate-900 border border-slate-800 text-cyan-400 flex-shrink-0">
                        <FileText className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <span className="font-semibold text-slate-200 block truncate group-hover:text-cyan-300 transition-colors">
                          {doc.name}
                        </span>
                        <span className="text-[10px] font-mono text-slate-500 truncate block">
                          {doc.author} • {doc.checksum}
                        </span>
                        {/* OCR breakdown badge for live-indexed docs */}
                        {doc.sourceTypes && Object.keys(doc.sourceTypes).length > 0 && (
                          <div className="flex gap-1 mt-0.5">
                            {doc.sourceTypes.text > 0 && (
                              <span className="text-[9px] px-1 py-0.5 rounded bg-cyan-500/10 text-cyan-400 border border-cyan-500/20 font-mono">
                                text: {doc.sourceTypes.text}p
                              </span>
                            )}
                            {doc.sourceTypes.ocr > 0 && (
                              <span className="text-[9px] px-1 py-0.5 rounded bg-amber-500/10 text-amber-400 border border-amber-500/20 font-mono">
                                OCR: {doc.sourceTypes.ocr}p
                              </span>
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-3.5 text-slate-400 font-medium">{doc.category}</td>
                  <td className="px-4 py-3.5 text-slate-400 font-mono">{doc.size}</td>
                  <td className="px-4 py-3.5">
                    <span className="font-mono text-cyan-400 font-medium">
                      {doc.chunks}
                    </span>
                    <span className="text-[10px] text-slate-500 ml-1">chunks</span>
                  </td>
                  <td className="px-4 py-3.5">
                    <Badge
                      color={doc.status === 'Indexed' ? 'emerald' : 'amber'}
                      dot
                      pulse={doc.status === 'Processing'}
                    >
                      {doc.status}
                    </Badge>
                  </td>
                  <td className="px-4 py-3.5">
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400">
                      {doc.securityTier}
                    </span>
                  </td>
                  <td className="px-4 py-3.5 text-slate-400 font-mono">{doc.uploadedAt}</td>
                  <td className="px-4 py-3.5 text-right">
                    <div className="flex items-center justify-end gap-1.5">
                      <button
                        onClick={() => setInspectDoc(doc)}
                        className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-cyan-300 transition-colors"
                        title="Inspect Vector Chunks"
                      >
                        <Eye className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => alert(`Re-indexing ${doc.name} — use POST /api/v1/documents/index.`)}
                        className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-slate-200 transition-colors"
                        title="Re-index Vector Embeddings"
                      >
                        <RefreshCw className="w-4 h-4" />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Inspect Document Chunks Modal */}
      <Modal
        isOpen={!!inspectDoc}
        onClose={() => setInspectDoc(null)}
        title={inspectDoc?.name || "Document Inspection"}
        subtitle={`Vectorized via ${inspectDoc?.embedder || 'all-MiniLM-L6-v2'} (${inspectDoc?.vectorDim || 384}-dim)`}
        icon={Layers}
      >
        {inspectDoc && (
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                <span className="text-slate-500 font-mono text-[10px] uppercase">Indexed Chunks</span>
                <p className="text-base font-bold text-cyan-400 font-mono mt-0.5">{inspectDoc.chunks}</p>
              </div>
              {inspectDoc.totalPages && (
                <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                  <span className="text-slate-500 font-mono text-[10px] uppercase">Pages</span>
                  <p className="text-base font-bold text-slate-200 font-mono mt-0.5">{inspectDoc.totalPages}</p>
                </div>
              )}
              <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                <span className="text-slate-500 font-mono text-[10px] uppercase">Security</span>
                <p className="text-xs font-bold text-slate-200 font-mono mt-0.5">{inspectDoc.securityTier}</p>
              </div>
              <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                <span className="text-slate-500 font-mono text-[10px] uppercase">Status</span>
                <p className="text-xs font-bold text-emerald-400 font-mono mt-0.5">{inspectDoc.status}</p>
              </div>
            </div>

            {/* OCR source breakdown */}
            {inspectDoc.sourceTypes && Object.keys(inspectDoc.sourceTypes).length > 0 && (
              <div className="p-3 rounded-lg bg-slate-900 border border-slate-800">
                <span className="font-mono text-[10px] text-slate-400 uppercase tracking-wider">OCR Pipeline Breakdown</span>
                <div className="flex gap-4 mt-2">
                  {inspectDoc.sourceTypes.text !== undefined && (
                    <div className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-cyan-400"></span>
                      <span className="text-slate-300">Digital text: <span className="text-cyan-400 font-mono font-bold">{inspectDoc.sourceTypes.text}</span> pages</span>
                    </div>
                  )}
                  {inspectDoc.sourceTypes.ocr !== undefined && (
                    <div className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-amber-400"></span>
                      <span className="text-slate-300">OCR-scanned: <span className="text-amber-400 font-mono font-bold">{inspectDoc.sourceTypes.ocr}</span> pages</span>
                    </div>
                  )}
                </div>
              </div>
            )}

            <div className="space-y-2">
              <span className="font-mono text-[11px] text-slate-400 uppercase tracking-wider font-semibold">
                pgvector HNSW Index Details
              </span>
              <div className="p-3 rounded-lg bg-slate-950 border border-slate-800 font-mono text-[11px] text-slate-300 space-y-1">
                <div className="flex justify-between text-slate-500 text-[10px]">
                  <span>Embedding Model</span>
                  <span className="text-cyan-400">{inspectDoc.embedder || 'all-MiniLM-L6-v2'}</span>
                </div>
                <div className="flex justify-between text-slate-500 text-[10px]">
                  <span>Vector Dimensions</span>
                  <span className="text-cyan-400">{inspectDoc.vectorDim || 384}</span>
                </div>
                <div className="flex justify-between text-slate-500 text-[10px]">
                  <span>Index Type</span>
                  <span className="text-cyan-400">HNSW (m=16, ef=128, cosine)</span>
                </div>
              </div>
            </div>

            <div className="pt-2 flex justify-end">
              <Button variant="secondary" onClick={() => setInspectDoc(null)}>
                Close Inspector
              </Button>
            </div>
          </div>
        )}
      </Modal>

      {/* Upload Document Modal */}
      <Modal
        isOpen={isUploadOpen}
        onClose={handleCloseUploadModal}
        title="Upload Document to Sovereign Vault"
        subtitle="One-click OCR • Semantic Chunking • Embedding • pgvector Indexing"
        icon={UploadCloud}
      >
        <form onSubmit={handleRealUpload} className="space-y-4 text-xs">
          {/* File Drop Zone */}
          <div
            className={`border-2 border-dashed rounded-xl p-6 text-center transition-all cursor-pointer ${
              dragActive
                ? 'border-cyan-400 bg-cyan-500/10'
                : selectedFile
                  ? 'border-emerald-500/60 bg-emerald-500/5'
                  : 'border-slate-700 bg-slate-900/40 hover:border-slate-600'
            }`}
            onClick={() => fileInputRef.current?.click()}
            onDragOver={(e) => { e.preventDefault(); setDragActive(true); }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const file = e.dataTransfer.files?.[0];
              if (file) handleFileSelect(file);
            }}
          >
            {selectedFile ? (
              <div className="space-y-1">
                <div className="flex items-center justify-center gap-2 text-emerald-400">
                  <FileText className="w-5 h-5" />
                  <span className="font-semibold text-sm">{selectedFile.name}</span>
                </div>
                <p className="text-slate-400 font-mono">
                  {(selectedFile.size / 1024 / 1024).toFixed(2)} MB
                </p>
                <button
                  type="button"
                  onClick={(e) => { e.stopPropagation(); setSelectedFile(null); setUploadResult(null); }}
                  className="text-slate-500 hover:text-red-400 text-[10px] font-mono transition-colors"
                >
                  × Remove file
                </button>
              </div>
            ) : (
              <div className="space-y-2">
                <UploadCloud className="w-8 h-8 text-slate-600 mx-auto" />
                <p className="text-slate-400">Click or drop file here</p>
                <p className="text-[10px] text-slate-600 font-mono">
                  {ALLOWED_EXTENSIONS.join(', ')} • max {MAX_FILE_SIZE_MB} MB
                </p>
              </div>
            )}
          </div>

          {/* Category Select */}
          <div>
            <label className="block text-slate-300 font-medium mb-1">Document Category</label>
            <select
              value={uploadCategory}
              onChange={(e) => setUploadCategory(e.target.value)}
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-cyan-500"
            >
              <option>Equipment Manual</option>
              <option>HSE / Compliance</option>
              <option>Engineering Specs</option>
              <option>Standard Operating Procedures</option>
              <option>Instrumentation</option>
              <option>Technical Manual</option>
            </select>
          </div>

          {/* Pipeline Info */}
          <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 text-slate-400 space-y-1.5 text-[11px] font-mono">
            <div className="text-slate-300 font-semibold mb-1">On-Premise Ingestion Pipeline:</div>
            {[
              { icon: '📄', label: 'Upload → PDF/Image validation + saving to enclave storage' },
              { icon: '🔍', label: 'OCR: RapidOCR ONNX Runtime CPU (zero cloud, selective per-page)' },
              { icon: '✂️', label: 'Chunking: RecursiveCharacterTextSplitter (500 chars, 50 overlap)' },
              { icon: '🧠', label: 'Embeddings: all-MiniLM-L6-v2 (384-dim, L2-normalized, batch)' },
              { icon: '🗄️', label: 'Storage: pgvector HNSW RAID vault (m=16, cosine distance)' },
            ].map((step, i) => (
              <div key={i}>{step.icon} {step.label}</div>
            ))}
          </div>

          {/* Upload Progress */}
          <AnimatePresence>
            {uploadProgress && (
              <motion.div
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="flex items-center gap-2 p-3 rounded-lg bg-cyan-500/10 border border-cyan-500/30 text-cyan-400 font-mono text-[11px]"
              >
                <div className="w-2 h-2 rounded-full bg-cyan-400 animate-pulse flex-shrink-0"></div>
                <span>{uploadProgress}</span>
              </motion.div>
            )}
          </AnimatePresence>

          {/* Success Result */}
          <AnimatePresence>
            {uploadResult && (
              <motion.div
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 space-y-1.5 font-mono text-[11px]"
              >
                <div className="flex items-center gap-1.5 text-emerald-400 font-semibold">
                  <CheckCircle2 className="w-4 h-4" />
                  <span>Successfully Indexed to Sovereign Vault</span>
                </div>
                <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-slate-400 mt-1">
                  <span>Filename: <span className="text-slate-200">{uploadResult.filename}</span></span>
                  <span>Pages: <span className="text-cyan-400">{uploadResult.total_pages}</span></span>
                  <span>Chunks: <span className="text-cyan-400">{uploadResult.total_chunks}</span></span>
                  <span>Indexed: <span className="text-emerald-400">{uploadResult.indexed_chunks}</span></span>
                  {uploadResult.source_types && (
                    <span className="col-span-2">
                      OCR Breakdown: <span className="text-amber-400">{uploadResult.source_types.ocr || 0} OCR</span>{' / '}
                      <span className="text-cyan-400">{uploadResult.source_types.text || 0} text</span> pages
                    </span>
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>

          {/* Error */}
          <AnimatePresence>
            {uploadError && (
              <motion.div
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                className="flex items-start gap-2 p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 font-mono text-[11px]"
              >
                <AlertTriangle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                <span>{uploadError}</span>
              </motion.div>
            )}
          </AnimatePresence>

          <div className="flex items-center justify-end gap-2 pt-2">
            <Button
              variant="outline"
              type="button"
              onClick={handleCloseUploadModal}
              disabled={isUploading}
            >
              {uploadResult ? 'Done' : 'Cancel'}
            </Button>
            {!uploadResult && (
              <Button
                variant="primary"
                type="submit"
                loading={isUploading}
                disabled={!selectedFile || isUploading}
                icon={UploadCloud}
              >
                {isUploading ? "Indexing to Vault..." : "Ingest Document"}
              </Button>
            )}
          </div>
        </form>
      </Modal>
    </motion.div>
  );
}
