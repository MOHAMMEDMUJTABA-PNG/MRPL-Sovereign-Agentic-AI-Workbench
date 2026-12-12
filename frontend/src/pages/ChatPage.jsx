import React, { useState, useRef, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Send,
  Paperclip,
  Mic,
  Sparkles,
  Bot,
  Layers,
  Terminal,
  RefreshCw,
  SlidersHorizontal,
  ChevronRight,
  PanelLeftClose,
  PanelRightClose,
  AlertTriangle,
  Wifi,
  WifiOff,
  Square,
  X
} from 'lucide-react';
import ConversationHistory from '../components/chat/ConversationHistory';
import ChatMessage from '../components/chat/ChatMessage';
import SourcePanel from '../components/chat/SourcePanel';
import Button from '../components/common/Button';
import Badge from '../components/common/Badge';
import { initialMessages, initialSessions, quickPromptPresets } from '../data/mockChat';
import { apiService } from '../services/apiService';

export default function ChatPage() {
  const [sessions, setSessions] = useState(initialSessions);
  const [activeSessionId, setActiveSessionId] = useState("session-1");
  const [messages, setMessages] = useState(initialMessages);
  const [inputText, setInputText] = useState("");
  const [isTyping, setIsTyping] = useState(false);
  const [activeSources, setActiveSources] = useState(initialMessages[1]?.sources || []);
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [backendOnline, setBackendOnline] = useState(null); // null = unknown, true/false
  const [backendError, setBackendError] = useState(null);

  const messagesEndRef = useRef(null);
  const abortControllerRef = useRef(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isTyping]);

  // Check backend health on mount
  useEffect(() => {
    apiService.checkHealth().then((health) => {
      setBackendOnline(health.online);
    });
  }, []);

  const handleStopGeneration = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
      setIsTyping(false);
    }
  };

  const handleSendMessage = async (textToSend) => {
    const text = textToSend || inputText;
    if (!text.trim() || isTyping) return;

    const userMessage = {
      id: `msg-${Date.now()}`,
      sender: 'user',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      content: text
    };

    const aiMsgId = `msg-ai-${Date.now()}`;
    const initialAiMessage = {
      id: aiMsgId,
      sender: 'ai',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      model: 'Qwen3:8B (Local Ollama)',
      inferenceTime: 'Streaming...',
      confidence: 0,
      sovereignMode: 'On-Premise (Air-Gapped Enclave)',
      content: '',
      grounded: undefined,
      sources: []
    };

    setMessages((prev) => [...prev, userMessage, initialAiMessage]);
    setInputText("");
    setIsTyping(true);
    setBackendError(null);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await apiService.queryAgentStream(
        { question: text },
        {
          signal: controller.signal,
          onToken: (token) => {
            setMessages((prev) =>
              prev.map((msg) =>
                msg.id === aiMsgId ? { ...msg, content: msg.content + token } : msg
              )
            );
          },
          onMetadata: (metadata) => {
            setMessages((prev) =>
              prev.map((msg) =>
                msg.id === aiMsgId
                  ? {
                      ...msg,
                      ...metadata,
                      content: msg.content.trim() || metadata.content || msg.content
                    }
                  : msg
              )
            );
            setBackendOnline(true);
            if (metadata.sources && metadata.sources.length > 0) {
              setActiveSources(metadata.sources);
              setRightOpen(true);
            }
          },
          onError: (err) => {
            console.error('SSE Stream error:', err);
            setMessages((prev) =>
              prev.map((msg) =>
                msg.id === aiMsgId
                  ? {
                      ...msg,
                      inferenceTime: 'Error',
                      content: msg.content
                        ? msg.content + `\n\n⚠️ _[Stream connection interrupted: ${err.message}]_`
                        : `⚠️ **Inference Failed**\n\n_${err.message}_`
                    }
                  : msg
              )
            );
          }
        }
      );
    } catch (err) {
      if (err.name !== 'AbortError') {
        console.error('Agent query stream failed:', err);
        setBackendOnline(false);
        setBackendError(err.message);
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === aiMsgId
              ? {
                  ...msg,
                  inferenceTime: 'Failed',
                  grounded: false,
                  content: `⚠️ **Backend Unreachable**\n\nUnable to reach the sovereign FastAPI streaming endpoint at \`${apiService.getBaseUrl()}/api/v1/agent/query/stream\`.\n\nTo start the backend:\n\`\`\`\ncd backend\n.venv\\Scripts\\uvicorn app.main:app --reload --host 127.0.0.1 --port 8000\n\`\`\`\n\n_Error: ${err.message}_`
                }
              : msg
          )
        );
      }
    } finally {
      setIsTyping(false);
      abortControllerRef.current = null;
    }
  };

  const handleNewSession = () => {
    if (isTyping) handleStopGeneration();
    const newSession = {
      id: `session-${Date.now()}`,
      title: `Engineering Session #${sessions.length + 1}`,
      timestamp: 'Just now',
      system: 'General Plant Enclave',
      status: 'Active',
      messageCount: 0
    };
    setSessions([newSession, ...sessions]);
    setActiveSessionId(newSession.id);
    setMessages([
      {
        id: `msg-welcome-${Date.now()}`,
        sender: 'ai',
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        model: 'Qwen3:8B (Local Ollama)',
        inferenceTime: '—',
        confidence: 100,
        sovereignMode: 'On-Premise (Air-Gapped Enclave)',
        grounded: true,
        content: `Sovereign AI diagnostic session initialized. All queries are streamed token-by-token locally via **LangGraph Agent + Qwen3:8B** without network egress.\n\nPlease upload and index a document first, then ask questions grounded in your plant knowledge vault.`,
        sources: []
      }
    ]);
    setActiveSources([]);
  };

  const handleRetryHealth = async () => {
    const health = await apiService.checkHealth();
    setBackendOnline(health.online);
    if (health.online) setBackendError(null);
  };

  return (
    <div className="h-[calc(100vh-6.5rem)] rounded-2xl border border-slate-800 bg-[#070b12] overflow-hidden flex flex-col shadow-2xl">
      {/* Workspace Subheader */}
      <div className="h-11 px-4 border-b border-slate-800/80 bg-[#09101d] flex items-center justify-between text-xs">
        <div className="flex items-center gap-2 font-mono">
          <button
            onClick={() => setLeftOpen(!leftOpen)}
            className="p-1 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors hidden md:block"
            title="Toggle Sessions"
          >
            <PanelLeftClose className={`w-3.5 h-3.5 ${!leftOpen ? 'rotate-180 text-cyan-400' : ''}`} />
          </button>
          <span className="text-slate-400">Model:</span>
          <span className="text-cyan-400 font-semibold">Qwen3:8B (Local Ollama)</span>
          <span className="text-slate-600">|</span>
          <span className="text-slate-400">Agent:</span>
          <span className="text-slate-300">LangGraph SSE Stream</span>
        </div>

        <div className="flex items-center gap-2">
          {/* Backend status indicator */}
          {backendOnline === true && (
            <Badge color="emerald" dot>ENCLAVE ONLINE</Badge>
          )}
          {backendOnline === false && (
            <button
              onClick={handleRetryHealth}
              className="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-red-500/10 border border-red-500/30 text-red-400 text-[10px] font-mono hover:bg-red-500/20 transition-colors"
            >
              <WifiOff className="w-3 h-3" />
              <span>BACKEND OFFLINE — RETRY</span>
            </button>
          )}
          {backendOnline === null && (
            <Badge color="amber" dot>CONNECTING...</Badge>
          )}
          <Badge color="emerald" dot>AIR-GAPPED INFERENCE</Badge>
          <button
            onClick={() => setRightOpen(!rightOpen)}
            className="p-1 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors hidden lg:block"
            title="Toggle Sources"
          >
            <PanelRightClose className={`w-3.5 h-3.5 ${!rightOpen ? 'rotate-180 text-cyan-400' : ''}`} />
          </button>
        </div>
      </div>

      {/* 3-Column Workspace */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Column: Conversation History */}
        {leftOpen && (
          <div className="w-72 flex-shrink-0 hidden md:block">
            <ConversationHistory
              sessions={sessions}
              activeSessionId={activeSessionId}
              onSelectSession={setActiveSessionId}
              onNewSession={handleNewSession}
            />
          </div>
        )}

        {/* Center Column: Chat Stream & Message Input */}
        <div className="flex-1 flex flex-col bg-[#070b12] overflow-hidden">
          {/* Messages Feed */}
          <div className="flex-1 overflow-y-auto p-4 lg:p-6 space-y-4">
            {messages.map((msg) => (
              <ChatMessage
                key={msg.id}
                message={msg}
                onSelectSources={(srcs) => {
                  setActiveSources(srcs);
                  setRightOpen(true);
                }}
              />
            ))}

            {isTyping && (
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                className="flex items-center justify-between gap-3 p-3 rounded-lg bg-slate-900/40 border border-slate-800 text-xs font-mono text-cyan-400"
              >
                <div className="flex items-center gap-2.5">
                  <div className="flex gap-1">
                    <span className="w-2 h-2 rounded-full bg-cyan-400 animate-bounce"></span>
                    <span className="w-2 h-2 rounded-full bg-cyan-400 animate-bounce [animation-delay:0.2s]"></span>
                    <span className="w-2 h-2 rounded-full bg-cyan-400 animate-bounce [animation-delay:0.4s]"></span>
                  </div>
                  <span>Streaming grounded tokens from Qwen3:8B via SSE...</span>
                </div>
                <button
                  onClick={handleStopGeneration}
                  className="flex items-center gap-1 px-2 py-1 rounded bg-red-500/15 border border-red-500/30 text-red-400 hover:bg-red-500/25 text-[11px] transition-colors"
                  title="Stop generating response"
                >
                  <Square className="w-3 h-3 fill-current" />
                  <span>Stop</span>
                </button>
              </motion.div>
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Quick Prompts Bar */}
          <div className="px-4 py-2 bg-[#090f1a] border-t border-slate-800/80 flex items-center gap-2 overflow-x-auto text-[11px] scrollbar-none">
            <span className="text-slate-500 font-mono whitespace-nowrap flex items-center gap-1">
              <Sparkles className="w-3 h-3 text-cyan-400" />
              <span>Presets:</span>
            </span>
            {quickPromptPresets.map((preset, idx) => (
              <button
                key={idx}
                disabled={isTyping}
                onClick={() => handleSendMessage(preset)}
                className="px-2.5 py-1 rounded-full bg-slate-800/80 hover:bg-slate-700/80 text-slate-300 border border-slate-700/60 whitespace-nowrap transition-colors hover:border-cyan-500/40 text-[11px] disabled:opacity-50"
              >
                {preset}
              </button>
            ))}
          </div>

          {/* Message Composer */}
          <div className="p-3 bg-[#0d131f] border-t border-slate-800">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSendMessage();
              }}
              className="flex items-end gap-2"
            >
              {/* Attachment Placeholder */}
              <button
                type="button"
                title="Attach plant document/telemetry log"
                className="p-2.5 rounded-xl bg-slate-900 border border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors"
              >
                <Paperclip className="w-4 h-4" />
              </button>

              {/* Text Input */}
              <div className="flex-1 relative">
                <textarea
                  rows={2}
                  value={inputText}
                  onChange={(e) => setInputText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      handleSendMessage();
                    }
                  }}
                  placeholder="Ask about equipment vibration, ISO thresholds, P&ID specs, or safe operating envelopes..."
                  className="w-full bg-slate-950/80 border border-slate-700/80 rounded-xl px-3.5 py-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500/60 resize-none font-sans leading-relaxed"
                />
              </div>

              {/* Voice Placeholder */}
              <button
                type="button"
                title="Voice input (Whisper on-premise placeholder)"
                className="p-2.5 rounded-xl bg-slate-900 border border-slate-800 text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors"
              >
                <Mic className="w-4 h-4" />
              </button>

              {/* Send / Stop Button */}
              {isTyping ? (
                <Button
                  type="button"
                  variant="secondary"
                  onClick={handleStopGeneration}
                  className="h-[42px] px-3.5 rounded-xl bg-red-500/10 border-red-500/30 text-red-400 hover:bg-red-500/20"
                  title="Stop generating"
                >
                  <Square className="w-4 h-4 fill-current" />
                </Button>
              ) : (
                <Button
                  type="submit"
                  variant="primary"
                  disabled={!inputText.trim()}
                  className="h-[42px] px-4 rounded-xl"
                >
                  <Send className="w-4 h-4" />
                </Button>
              )}
            </form>
          </div>
        </div>

        {/* Right Column: Context & Sources Panel */}
        {rightOpen && (
          <div className="w-80 flex-shrink-0 hidden lg:block">
            <SourcePanel sources={activeSources} />
          </div>
        )}
      </div>
    </div>
  );
}
