import { useState, type FormEvent } from "react";
import {
  Box,
  CheckCircle2,
  Download,
  HardDrive,
  RefreshCw,
  Trash2,
  Zap,
} from "lucide-react";
import type { SystemStatus } from "../types";

interface Props {
  status: SystemStatus | null;
  onPullModel?: (modelName: string) => Promise<void> | void;
  onDeleteModel?: (modelName: string) => Promise<void> | void;
}

function inferProvider(name: string): string {
  if (name.includes(":")) return name.split(":")[0];
  return "Ollama";
}

function inferQuantization(name: string): string {
  const lower = name.toLowerCase();
  if (lower.includes("q4")) return "Q4";
  if (lower.includes("q5")) return "Q5";
  if (lower.includes("q8")) return "Q8";
  if (lower.includes("fp16")) return "FP16";
  return "—";
}

export function ModelDashboardView({ status, onPullModel, onDeleteModel }: Props) {
  const models = status?.installed_models || [];
  const downloads = status?.downloads || [];
  const hw = status?.hardware;
  const [pullName, setPullName] = useState("");
  const [busyModel, setBusyModel] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const handlePull = async (name: string) => {
    const target = name.trim();
    if (!target || !onPullModel) return;
    setBusyModel(target);
    setActionMessage(null);
    try {
      await onPullModel(target);
      setActionMessage(`Queued pull for ${target}.`);
      setPullName("");
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Failed to pull model.");
    } finally {
      setBusyModel(null);
    }
  };

  const handleSubmitPull = (e: FormEvent) => {
    e.preventDefault();
    void handlePull(pullName);
  };

  const handleDelete = async (name: string) => {
    if (!onDeleteModel) return;
    if (!window.confirm(`Delete local Ollama model "${name}"?`)) return;
    setBusyModel(name);
    setActionMessage(null);
    try {
      await onDeleteModel(name);
      setActionMessage(`Deleted ${name}.`);
    } catch (err) {
      setActionMessage(err instanceof Error ? err.message : "Failed to delete model.");
    } finally {
      setBusyModel(null);
    }
  };

  return (
    <div className="dashboard-view model-dashboard">
      <header className="dashboard-header">
        <div>
          <h1>Models</h1>
          <p>
            Installed local models · {hw?.gpu_name || "CPU mode"}
            {hw?.ram_gb ? ` · ${hw.ram_gb} GB RAM` : ""}
          </p>
        </div>
        {onPullModel && (
          <form
            onSubmit={handleSubmitPull}
            style={{ display: "flex", gap: "8px", alignItems: "center" }}
          >
            <input
              type="text"
              value={pullName}
              onChange={(e) => setPullName(e.target.value)}
              placeholder="e.g. llama3.2:1b or qwen2.5:3b"
              aria-label="Model name to pull"
            />
            <button
              type="submit"
              className="btn-primary"
              disabled={!pullName.trim() || busyModel === pullName.trim()}
            >
              <Download size={14} /> Pull
            </button>
          </form>
        )}
      </header>

      {actionMessage && (
        <div className="dashboard-section glass-panel" role="status" aria-live="polite">
          <span>{actionMessage}</span>
        </div>
      )}

      {downloads.length > 0 && (
        <section className="dashboard-section glass-panel">
          <h2>
            <Download size={16} /> Active Downloads
          </h2>
          <div className="model-download-list">
            {downloads.map((d) => (
              <div key={d.model_name} className="model-download-row">
                <span>{d.model_name}</span>
                <div className="progress-bar">
                  <div className="progress-fill" style={{ width: `${d.progress}%` }} />
                </div>
                <span className="muted">{d.status}</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {models.length === 0 ? (
        <div className="dashboard-empty glass-panel">
          <Box size={32} />
          <p>No models installed yet. Send a chat and Mimir will pull what it needs.</p>
        </div>
      ) : (
        <div className="model-card-grid">
          {models.map((m) => (
            <article key={m.name} className="model-card glass-panel">
              <div className="model-card-top">
                <div className="model-card-icon">
                  <Zap size={18} />
                </div>
                <div>
                  <h3>{m.name}</h3>
                  <span className="model-card-sub">
                    {inferProvider(m.name)} · {inferQuantization(m.name)}
                  </span>
                </div>
                <span
                  className={`status-pill ${m.status === "installed" ? "online" : "muted"}`}
                >
                  {m.status}
                </span>
              </div>

              <div className="model-card-stats">
                <span>
                  <HardDrive size={14} /> {m.size || "—"}
                </span>
                <span>
                  <CheckCircle2 size={14} /> Health: healthy
                </span>
              </div>

              <div className="model-card-actions">
                <button
                  type="button"
                  className="btn-ghost"
                  disabled={!onPullModel || busyModel === m.name}
                  onClick={() => void handlePull(m.name)}
                  title={`Update ${m.name} from Ollama`}
                >
                  <RefreshCw size={14} /> Update
                </button>
                <button
                  type="button"
                  className="btn-ghost danger"
                  disabled={!onDeleteModel || busyModel === m.name}
                  onClick={() => void handleDelete(m.name)}
                  title={`Delete ${m.name} from Ollama`}
                >
                  <Trash2 size={14} /> Delete
                </button>
              </div>

              <p className="model-compat">
                Future: llama.cpp · ONNX · MLX
              </p>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
