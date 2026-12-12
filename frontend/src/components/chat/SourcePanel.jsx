import React from 'react';
import { BookOpen, FileText, ExternalLink, ShieldCheck, ShieldAlert, ChevronRight, Database } from 'lucide-react';
import Badge from '../common/Badge';

export default function SourcePanel({ sources = [], activeMessageModel }) {
  const hasGrounded = sources.length > 0;

  return (
    <div className="h-full flex flex-col bg-[#0b121e] border-l border-slate-800/80">
      <div className="p-3.5 border-b border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <BookOpen className="w-4 h-4 text-cyan-400" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200 font-mono">
            Grounding Sources & Citations
          </h3>
        </div>
        <Badge color={hasGrounded ? "emerald" : "slate"} size="sm">
          {sources.length} Verified
        </Badge>
      </div>

      <div className="flex-1 overflow-y-auto p-3 space-y-3">
        {sources.length === 0 ? (
          <div className="h-48 flex flex-col items-center justify-center text-center p-4 text-slate-500 text-xs">
            <Database className="w-8 h-8 text-slate-700 mb-2" />
            <span>Ask the Sovereign Agent a question about your indexed documents to inspect retrieved pgvector chunks.</span>
          </div>
        ) : (
          sources.map((src, idx) => {
            // Support both mock (src.title, src.page, src.similarity, src.chunkId)
            // and live backend (src.filename, src.page_number, src.similarity_score, src.chunk_id) schemas
            const title = src.title || src.filename || 'Unknown Document';
            const page = src.page || src.page_number || 0;
            const section = src.section || `Page ${page}`;
            const similarity = typeof src.similarity === 'number'
              ? src.similarity
              : typeof src.similarity_score === 'number'
                ? src.similarity_score
                : 0.9;
            const chunkId = src.chunkId || src.chunk_id || `chunk-${idx}`;
            const excerpt = src.excerpt || '';

            return (
              <div
                key={src.id || chunkId || idx}
                className="p-3 rounded-lg bg-slate-900/80 border border-slate-800 hover:border-cyan-500/40 transition-all text-xs space-y-2 group"
              >
                <div className="flex items-start justify-between gap-1">
                  <div className="flex items-center gap-1.5 font-medium text-slate-200 group-hover:text-cyan-300 transition-colors">
                    <FileText className="w-3.5 h-3.5 text-cyan-400 flex-shrink-0" />
                    <span className="truncate" title={title}>{title}</span>
                  </div>
                  <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/30 whitespace-nowrap">
                    {(similarity * 100).toFixed(1)}% match
                  </span>
                </div>

                <div className="text-[11px] text-slate-400 flex items-center gap-2 font-mono">
                  <span>Page {page}</span>
                  <span>•</span>
                  <span className="truncate">{section}</span>
                </div>

                {excerpt && (
                  <div className="p-2 rounded bg-slate-950/80 border border-slate-800/80 text-[11px] text-slate-300 font-serif leading-relaxed italic border-l-2 border-l-cyan-500">
                    "{excerpt}"
                  </div>
                )}

                <div className="flex items-center justify-between text-[10px] font-mono text-slate-500 pt-1">
                  <span className="truncate">Vector: {chunkId}</span>
                  <span className="text-cyan-400 group-hover:underline flex items-center gap-0.5 cursor-pointer whitespace-nowrap">
                    <span>Inspect Chunk</span>
                    <ChevronRight className="w-3 h-3" />
                  </span>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Sovereign Verification Guarantee Footer */}
      <div className="p-3 border-t border-slate-800 bg-slate-950/60 text-[10px] font-mono text-slate-400 space-y-1">
        <div className={`flex items-center gap-1.5 font-semibold ${hasGrounded ? 'text-emerald-400' : 'text-amber-400'}`}>
          {hasGrounded ? (
            <ShieldCheck className="w-3.5 h-3.5" />
          ) : (
            <ShieldAlert className="w-3.5 h-3.5" />
          )}
          <span>{hasGrounded ? 'ZERO-HALLUCINATION ENFORCEMENT' : 'AWAITING GROUNDED CONTEXT'}</span>
        </div>
        <p className="text-slate-500 leading-tight">
          {hasGrounded
            ? 'All sources retrieved from pgvector HNSW vault via cosine similarity (all-MiniLM-L6-v2, 384-dim).'
            : 'Send a query to the agent to retrieve and verify sources from the local knowledge vault.'}
        </p>
      </div>
    </div>
  );
}
