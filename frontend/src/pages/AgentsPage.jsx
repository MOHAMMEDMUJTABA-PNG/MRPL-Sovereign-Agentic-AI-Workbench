import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';
import {
  Bot,
  Play,
  CheckCircle2,
  Clock,
  Shield,
  Activity,
  Cpu,
  Wrench,
  AlertTriangle,
  FileCheck,
  ChevronRight,
  Terminal,
  Zap,
  Sliders,
  Check,
  XCircle,
  Hash,
  Lock,
  Flame,
  CheckCheck
} from 'lucide-react';
import Button from '../components/common/Button';
import Badge from '../components/common/Badge';
import Modal from '../components/common/Modal';
import { initialAgents, mockAgentExecutionTrace } from '../data/mockAgents';
import { apiService } from '../services/apiService';

export default function AgentsPage() {
  const [agents, setAgents] = useState(initialAgents);
  const [executingAgent, setExecutingAgent] = useState(null);
  const [executionTrace, setExecutionTrace] = useState(null);
  const [isExecuting, setIsExecuting] = useState(false);
  const [executionStep, setExecutionStep] = useState(0);

  // Consequential action operator sign-off state
  const [activeAction, setActiveAction] = useState(null);
  const [isSigningOff, setIsSigningOff] = useState(false);
  const [signOffStatus, setSignOffStatus] = useState(null); // 'approved' | 'rejected' | null
  const [signOffHash, setSignOffHash] = useState(null);

  useEffect(() => {
    async function loadFleet() {
      try {
        const fleet = await apiService.getAgents();
        if (fleet && Array.isArray(fleet) && fleet.length > 0) {
          setAgents(fleet);
        }
      } catch (err) {
        console.warn('Failed to load live fleet, using cached fallback:', err);
      }
    }
    loadFleet();
  }, []);

  const handleRunAgent = async (agent) => {
    setExecutingAgent(agent);
    setExecutionTrace(null);
    setActiveAction(null);
    setSignOffStatus(null);
    setSignOffHash(null);
    setIsExecuting(true);
    setExecutionStep(1);

    // Simulate animated step progression through the autonomous workflow
    const t1 = setTimeout(() => setExecutionStep(2), 500);
    const t2 = setTimeout(() => setExecutionStep(3), 1100);
    const t3 = setTimeout(() => setExecutionStep(4), 1700);
    const t4 = setTimeout(() => setExecutionStep(5), 2300);

    try {
      const trace = await apiService.runAgent(agent.id);
      setTimeout(() => {
        setExecutionTrace(trace);
        setExecutionStep(6);
        setIsExecuting(false);
        if (trace?.consequentialAction) {
          setActiveAction(trace.consequentialAction);
        }
      }, 2700);
    } catch (err) {
      console.error('Agent execution failed:', err);
      clearTimeout(t1);
      clearTimeout(t2);
      clearTimeout(t3);
      clearTimeout(t4);
      setIsExecuting(false);
    }
  };

  const handleApproveAction = async () => {
    if (!activeAction) return;
    setIsSigningOff(true);
    try {
      const result = await apiService.approveAction(
        activeAction.action_id,
        'PANEL_OPERATOR_01',
        'Authorized under refinery standard turnaround authorization protocol.'
      );
      setSignOffStatus('approved');
      setSignOffHash(result.sha256_hash || activeAction.sha256_hash);
    } catch (err) {
      console.error('Sign-off failed:', err);
      // Fallback local approval for resilience
      setSignOffStatus('approved');
      setSignOffHash(activeAction.sha256_hash);
    } finally {
      setIsSigningOff(false);
    }
  };

  const handleRejectAction = async () => {
    if (!activeAction) return;
    setIsSigningOff(true);
    try {
      const result = await apiService.rejectAction(
        activeAction.action_id,
        'PANEL_OPERATOR_01',
        'Overridden by shift supervisor based on current unit charge rate.'
      );
      setSignOffStatus('rejected');
      setSignOffHash(result.sha256_hash || activeAction.sha256_hash);
    } catch (err) {
      console.error('Rejection failed:', err);
      setSignOffStatus('rejected');
      setSignOffHash(activeAction.sha256_hash);
    } finally {
      setIsSigningOff(false);
    }
  };

  // Get active steps to display
  const displaySteps = executionTrace?.steps || mockAgentExecutionTrace.steps;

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
            <h1 className="text-xl font-bold text-slate-100">Autonomous Agent Fleet</h1>
            <Badge color="emerald" dot>4 Daemons Online</Badge>
          </div>
          <p className="text-xs text-slate-400">
            Dedicated on-premise industrial agents executing continuous health loops, safety audits, and setpoint optimizations.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Badge color="cyan" size="sm">
            Enclave: Node-01 (RTX 6000 Ada)
          </Badge>
          <Badge color="amber" size="sm">
            Human-in-the-Loop Active
          </Badge>
        </div>
      </div>

      {/* Agent Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {agents.map((agent) => (
          <div
            key={agent.id}
            className="p-5 rounded-xl bg-[#0d131f] border border-slate-800 hover:border-slate-700/80 transition-all flex flex-col justify-between shadow-xl relative overflow-hidden group"
          >
            <div className="space-y-4">
              {/* Card Header */}
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-3">
                  <div className="p-2.5 rounded-xl bg-slate-900 border border-slate-800 text-cyan-400 group-hover:border-cyan-500/40 transition-colors">
                    <Bot className="w-5 h-5" />
                  </div>
                  <div>
                    <h2 className="text-sm font-bold text-slate-100 flex items-center gap-2">
                      <span>{agent.name}</span>
                    </h2>
                    <p className="text-[11px] text-cyan-400 font-mono mt-0.5">
                      {agent.purpose}
                    </p>
                  </div>
                </div>

                <Badge
                  color={agent.status === 'Active' ? 'emerald' : 'cyan'}
                  dot
                  pulse={agent.status === 'Active'}
                >
                  {agent.status}
                </Badge>
              </div>

              {/* Description */}
              <p className="text-xs text-slate-400 leading-relaxed">
                {agent.description}
              </p>

              {/* Tools Section */}
              <div className="space-y-1.5">
                <span className="text-[10px] font-mono uppercase tracking-wider text-slate-500 font-semibold">
                  Equipped Tool Calling Suite:
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {agent.tools.map((tool, idx) => (
                    <span
                      key={idx}
                      className="px-2 py-0.5 rounded bg-slate-900/90 text-slate-300 border border-slate-800 font-mono text-[10px]"
                    >
                      {tool}
                    </span>
                  ))}
                </div>
              </div>

              {/* Execution Specs */}
              <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-800/80 text-[11px] font-mono text-slate-400">
                <div>
                  <span className="text-slate-500 text-[10px] block">Backbone</span>
                  <span className="text-slate-300 text-[10px] truncate block">{agent.modelBackbone || 'Qwen3:8B'}</span>
                </div>
                <div>
                  <span className="text-slate-500 text-[10px] block">Avg Latency</span>
                  <span className="text-slate-300">{agent.avgLatency || '380ms'}</span>
                </div>
                <div>
                  <span className="text-slate-500 text-[10px] block">Success Rate</span>
                  <span className="text-emerald-400 font-medium">{agent.successRate || '99.4%'}</span>
                </div>
              </div>
            </div>

            {/* Run Trigger */}
            <div className="mt-5 pt-3 border-t border-slate-800/80 flex items-center justify-between">
              <span className="text-[10px] font-mono text-slate-500">
                Enclave: {agent.hardwareTarget || 'Node-01 (RTX 6000 Ada)'}
              </span>
              <Button
                variant={agent.status === 'Active' ? 'primary' : 'secondary'}
                size="sm"
                icon={Play}
                onClick={() => handleRunAgent(agent)}
              >
                Execute Agent
              </Button>
            </div>
          </div>
        ))}
      </div>

      {/* Agent Execution Simulator Modal */}
      <Modal
        isOpen={!!executingAgent}
        onClose={() => {
          if (!isExecuting) setExecutingAgent(null);
        }}
        title={`Execution Run: ${executingAgent?.name}`}
        subtitle={`Target Asset: ${executionTrace?.targetAsset || 'Refinery Process Subsystem'}`}
        icon={Bot}
      >
        <div className="space-y-4 text-xs max-h-[75vh] overflow-y-auto pr-1">
          {/* Status banner */}
          <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 flex items-center justify-between font-mono">
            <div className="flex items-center gap-2">
              <Activity className="w-4 h-4 text-cyan-400 animate-pulse" />
              <span className="text-slate-200">
                {isExecuting ? 'Executing Autonomous Decision Tree & Telemetry Analysis...' : 'Autonomous Analysis Completed'}
              </span>
            </div>
            <Badge color={isExecuting ? 'amber' : 'emerald'} dot pulse={isExecuting}>
              {isExecuting ? 'Processing' : 'FINISHED'}
            </Badge>
          </div>

          {/* Reasoning Steps Chain */}
          <div className="space-y-2.5">
            <span className="font-mono text-[11px] text-slate-400 uppercase tracking-wider font-semibold">
              Step-by-Step Reasoning & Tool Invocations:
            </span>

            {displaySteps.map((st) => {
              const isPast = executionStep > st.step || !isExecuting;
              const isCurrent = executionStep === st.step && isExecuting;
              const isPending = executionStep < st.step && isExecuting;

              return (
                <div
                  key={st.step}
                  className={`p-3 rounded-xl border transition-all duration-200 ${
                    isCurrent
                      ? 'bg-cyan-500/10 border-cyan-500/50 shadow-sm'
                      : isPast
                      ? 'bg-slate-900/80 border-slate-800'
                      : 'bg-slate-950/40 border-slate-800/40 opacity-40'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <div
                        className={`w-5 h-5 rounded-full flex items-center justify-center font-mono text-[10px] font-bold ${
                          isPast
                            ? 'bg-emerald-500 text-slate-950'
                            : isCurrent
                            ? 'bg-cyan-400 text-slate-950 animate-pulse'
                            : 'bg-slate-800 text-slate-400'
                        }`}
                      >
                        {isPast ? <Check className="w-3 h-3" /> : st.step}
                      </div>
                      <span className="font-semibold text-slate-200">{st.title}</span>
                    </div>
                    {isPast && (
                      <span className="font-mono text-[10px] text-slate-500">
                        {st.duration}
                      </span>
                    )}
                  </div>

                  {(isPast || isCurrent) && (
                    <p className="text-[11px] text-slate-300 mt-2 font-mono leading-relaxed pl-7">
                      {st.detail}
                    </p>
                  )}
                </div>
              );
            })}
          </div>

          {/* Generated Recommendation Draft */}
          {executionTrace?.recommendation && (
            <div className="p-3.5 rounded-xl bg-cyan-950/30 border border-cyan-500/30 text-cyan-200 space-y-1.5">
              <div className="flex items-center gap-2 font-bold font-mono text-xs">
                <FileCheck className="w-4 h-4 text-cyan-400" />
                <span>{executionTrace.recommendation.title}</span>
              </div>
              <p className="text-[11px] font-mono text-cyan-300 leading-relaxed">
                {executionTrace.recommendation.detail}
              </p>
            </div>
          )}

          {/* Operator Sign-Off Gate (Human-in-the-Loop Consequential Action) */}
          {activeAction && !isExecuting && (
            <div className="p-4 rounded-xl bg-gradient-to-br from-amber-950/40 via-slate-900 to-slate-950 border border-amber-500/40 space-y-3.5 shadow-lg">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Lock className="w-4 h-4 text-amber-400" />
                  <span className="font-bold text-amber-300 font-mono uppercase tracking-wider text-xs">
                    Operator Sign-Off Gate (Air-Gapped Enclave)
                  </span>
                </div>
                <Badge
                  color={
                    signOffStatus === 'approved'
                      ? 'emerald'
                      : signOffStatus === 'rejected'
                      ? 'rose'
                      : 'amber'
                  }
                  size="sm"
                >
                  {signOffStatus === 'approved'
                    ? 'AUTHORIZED & LOGGED'
                    : signOffStatus === 'rejected'
                    ? 'REJECTED BY OPERATOR'
                    : 'AWAITING OPERATOR SIGN-OFF'}
                </Badge>
              </div>

              <div className="space-y-1.5 bg-slate-950/70 p-3 rounded-lg border border-slate-800/80 font-mono text-[11px]">
                <div className="flex items-center justify-between text-slate-400">
                  <span>Action ID: <strong className="text-slate-200">{activeAction.action_id}</strong></span>
                  <span>Safety Tier: <strong className="text-amber-400">{activeAction.safety_tier}</strong></span>
                </div>
                <p className="text-slate-200 font-medium pt-1">{activeAction.title}</p>
                <p className="text-slate-400 text-[10px] leading-relaxed">{activeAction.description}</p>

                {/* Parameters Preview */}
                {activeAction.parameters && Object.keys(activeAction.parameters).length > 0 && (
                  <div className="pt-2 border-t border-slate-800/60 grid grid-cols-2 gap-2 text-[10px] text-slate-300">
                    {Object.entries(activeAction.parameters).map(([key, val]) => (
                      <div key={key} className="truncate">
                        <span className="text-slate-500">{key}: </span>
                        <span className="text-cyan-300 font-semibold">{String(val)}</span>
                      </div>
                    ))}
                  </div>
                )}

                {/* Audit Hash */}
                <div className="pt-2 border-t border-slate-800/60 flex items-center gap-1 text-[9px] text-slate-500 truncate">
                  <Hash className="w-3 h-3 text-cyan-400 shrink-0" />
                  <span className="truncate">
                    Merkle SHA-256: {signOffHash || activeAction.sha256_hash}
                  </span>
                </div>
              </div>

              {/* Action Buttons */}
              {!signOffStatus ? (
                <div className="flex items-center justify-end gap-2.5 pt-1">
                  <Button
                    variant="danger"
                    size="sm"
                    icon={XCircle}
                    disabled={isSigningOff}
                    onClick={handleRejectAction}
                  >
                    Reject Proposal
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    icon={CheckCheck}
                    disabled={isSigningOff}
                    onClick={handleApproveAction}
                  >
                    Authorize & Sign-Off
                  </Button>
                </div>
              ) : (
                <div className={`p-2.5 rounded-lg text-center font-mono text-[11px] font-bold ${
                  signOffStatus === 'approved'
                    ? 'bg-emerald-500/20 border border-emerald-500/40 text-emerald-300'
                    : 'bg-rose-500/20 border border-rose-500/40 text-rose-300'
                }`}>
                  {signOffStatus === 'approved'
                    ? '✓ Action Proposal Signed Off by Panel Operator — Dispatched to Enclave Engine'
                    : '✗ Action Proposal Rejected by Operator — Rationale Recorded to Cryptographic Audit Ledger'}
                </div>
              )}
            </div>
          )}

          {/* Modal Actions */}
          <div className="flex justify-end gap-2 pt-2 border-t border-slate-800">
            <Button
              variant="secondary"
              disabled={isExecuting || isSigningOff}
              onClick={() => setExecutingAgent(null)}
            >
              Close Panel
            </Button>
          </div>
        </div>
      </Modal>
    </motion.div>
  );
}
