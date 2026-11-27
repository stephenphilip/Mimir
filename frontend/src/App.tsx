import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { api } from "./api/client";
import { CursorGlow } from "./components/CursorGlow";
import { ChatWindow, type ChatWindowHandle } from "./components/ChatWindow";
import { ComingSoon } from "./components/ComingSoon";
import { DownloadTray } from "./components/DownloadTray";
import { FileManagerView } from "./components/FileManagerView";
import { Greeting } from "./components/Greeting";
import { MarketplaceView } from "./components/MarketplaceView";
import { ModelDashboardView } from "./components/ModelDashboardView";
import { PromptInput } from "./components/PromptInput";
import { buildPromptWithAttachments } from "./utils/attachments";
import { PromptStudio } from "./components/PromptStudio";
import { RuntimeDashboardView } from "./components/RuntimeDashboardView";
import { SettingsPanel } from "./components/SettingsPanel";
import { Sidebar } from "./components/Sidebar";
import { StatusBar } from "./components/StatusBar";
import type {
  AttachedFile,
  Conversation,
  ExecutionResult,
  Message,
  NavView,
  PromptStudioResult,
  SystemStatus,
} from "./types";
import {
  mergeArtifacts,
  normalizeArtifact,
  parseArtifactsFromText,
  stripDownloadPlaceholders,
} from "./utils/artifacts";
import { buildTimeline } from "./utils/timeline";
import {
  enrichConversations,
  loadWorkspace,
  newId,
  saveWorkspace,
  type WorkspaceState,
} from "./utils/workspace";

export default function App() {
  const chatRef = useRef<ChatWindowHandle>(null);
  /** Full prompts (including attachments) for reliable Try again */
  const promptHistory = useRef<string[]>([]);
  const [view, setView] = useState<NavView>("chats");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConvId, setActiveConvId] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [prompt, setPrompt] = useState("");
  const [files, setFiles] = useState<AttachedFile[]>([]);
  const [isGenerating, setIsGenerating] = useState(false);
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [connected, setConnected] = useState(false);
  const [search, setSearch] = useState("");
  const [workspace, setWorkspace] = useState<WorkspaceState>(() => loadWorkspace());
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [promptStudioEnabled, setPromptStudioEnabled] = useState(false);
  const [promptStudioOpen, setPromptStudioOpen] = useState(false);
  const [promptStudioLoading, setPromptStudioLoading] = useState(false);
  const [promptStudioResult, setPromptStudioResult] = useState<PromptStudioResult | null>(null);
  const [pendingStudioPrompt, setPendingStudioPrompt] = useState("");
  const [settingsSaving, setSettingsSaving] = useState(false);
  const [settingsSaveMessage, setSettingsSaveMessage] = useState<string | null>(null);
  const [showCreateProjectModal, setShowCreateProjectModal] = useState(false);
  const [newProjectName, setNewProjectName] = useState("");
  const [settingsSaved, setSettingsSaved] = useState(false);

  const persistWorkspace = (next: WorkspaceState) => {
    setWorkspace(next);
    saveWorkspace(next);
  };

  const displayConversations = useMemo(
    () => enrichConversations(conversations, workspace),
    [conversations, workspace]
  );

  const [userName, setUserName] = useState("User");
  const [personality, setPersonality] = useState(
    "helpful, concise expert data analyst and assistant"
  );
  const [theme, setTheme] = useState("dark");
  const [responsiveLayoutEnabled, setResponsiveLayoutEnabled] = useState(true);
  const [promptStudioDefault, setPromptStudioDefault] = useState(false);
  const [developerToolsEnabled, setDeveloperToolsEnabled] = useState(false);
  const [showRuntimeTaskManager, setShowRuntimeTaskManager] = useState(false);
  const [ollamaKeepAlive, setOllamaKeepAlive] = useState("15m");
  const [backgroundMemoryEnabled, setBackgroundMemoryEnabled] = useState(true);
  const [researchModeEnabled, setResearchModeEnabled] = useState(false);

  const [pipeline, setPipeline] = useState<string[]>([]);
  const [streamText, setStreamText] = useState("");
  const [streamExecution, setStreamExecution] = useState<ExecutionResult | null>(null);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [activeModel, setActiveModel] = useState<string | null>(null);
  const [liveDownloads, setLiveDownloads] = useState<Record<string, number>>({});

  const fetchConversations = useCallback(async () => {
    try {
      const data = await api.getConversations();
      setConversations(data);
      setConnected(true);
    } catch {
      setConnected(false);
    }
  }, []);

  const fetchMessages = useCallback(async (convId: string) => {
    try {
      const data = await api.getMessages(convId);
      setMessages((prev) => {
        const normalized = data.map((m) => ({
          ...m,
          artifacts: (m.artifacts || []).map((a) => normalizeArtifact(a)),
        }));

        // Preserve richer client-side artifacts if the DB row lags behind SSE
        if (prev.length && normalized.length) {
          const lastPrev = prev[prev.length - 1];
          const lastNext = normalized[normalized.length - 1];
          if (
            lastPrev.sender === "assistant" &&
            lastNext.sender === "assistant" &&
            (lastPrev.artifacts?.length || 0) > (lastNext.artifacts?.length || 0)
          ) {
            lastNext.artifacts = mergeArtifacts(lastNext.artifacts, lastPrev.artifacts);
            lastNext.executionResult = lastNext.executionResult || lastPrev.executionResult;
            if (!lastNext.content && lastPrev.content) {
              lastNext.content = lastPrev.content;
            }
          }
        }
        return normalized;
      });
    } catch (err) {
      console.error(err);
    }
  }, []);

  const fetchSystemStatus = useCallback(async () => {
    try {
      const data = await api.getSystemStatus();
      setSystemStatus(data);
      setConnected(true);
      // Drop finished pulls from the live overlay
      setLiveDownloads((prev) => {
        const next = { ...prev };
        for (const d of data.downloads || []) {
          if (d.status === "completed" || d.progress >= 100) {
            delete next[d.model_name];
          }
        }
        return next;
      });
    } catch {
      setConnected(false);
    }
  }, []);

  const fetchSettings = useCallback(async () => {
    try {
      const data = await api.getSettings();
      if (data.user_name) setUserName(data.user_name);
      if (data.personality) setPersonality(data.personality);
      if (data.theme) setTheme(data.theme);
      const parseBool = (v?: string) =>
        String(v || "").trim().toLowerCase() === "true";
      if (data.ui_responsive_layout != null) {
        setResponsiveLayoutEnabled(parseBool(data.ui_responsive_layout));
      }
      if (data.prompt_studio_default != null) {
        const next = parseBool(data.prompt_studio_default);
        setPromptStudioDefault(next);
        setPromptStudioEnabled(next);
      }
      if (data.developer_tools_enabled != null) {
        setDeveloperToolsEnabled(parseBool(data.developer_tools_enabled));
      }
      if (data.show_runtime_task_manager != null) {
        setShowRuntimeTaskManager(
          parseBool(data.show_runtime_task_manager) &&
            parseBool(data.developer_tools_enabled)
        );
      }
      if (data.ollama_keep_alive) {
        setOllamaKeepAlive(data.ollama_keep_alive);
      }
      if (data.background_memory_enabled != null) {
        setBackgroundMemoryEnabled(parseBool(data.background_memory_enabled));
      }
    } catch (err) {
      console.error(err);
    }
  }, []);

  useEffect(() => {
    // Toggle a global class to reflow the desktop layout on smaller window sizes.
    if (responsiveLayoutEnabled) {
      document.body.classList.add("ui-responsive");
    } else {
      document.body.classList.remove("ui-responsive");
    }
  }, [responsiveLayoutEnabled]);

  const fetchWorkspaces = useCallback(async () => {
    try {
      const data = await api.getWorkspaces();
      setActiveWorkspaceId((prev) => {
        if (prev) return prev;
        const def = data.find((w) => w.is_default) || data[0];
        return def?.id ?? null;
      });
    } catch {
      /* keep default null */
    }
  }, []);

  const fetchProjects = useCallback(async () => {
    try {
      const serverProjects = await api.getProjects();
      setWorkspace((prev) => {
        const merged = [...serverProjects.map((p) => ({ id: p.id, name: p.name }))];
        for (const local of prev.projects) {
          if (!merged.some((s) => s.id === local.id)) {
            merged.push(local);
            void api.createProject(local.name, local.id).catch(() => {});
          }
        }
        const next = { ...prev, projects: merged };
        saveWorkspace(next);
        return next;
      });
    } catch {
      /* keep localStorage projects if backend is offline */
    }
  }, []);

  useEffect(() => {
    void fetchConversations();
    void fetchSystemStatus();
    void fetchSettings();
    void fetchWorkspaces();
    void fetchProjects();
    const id = window.setInterval(() => void fetchSystemStatus(), 5000);
    return () => window.clearInterval(id);
  }, [fetchConversations, fetchSystemStatus, fetchSettings, fetchWorkspaces, fetchProjects]);

  useEffect(() => {
    if (activeConvId && view === "chats") {
      void fetchMessages(activeConvId);
    }
  }, [activeConvId, view, fetchMessages]);

  useEffect(() => {
    if (view === "home") {
      setActiveConvId("");
      setMessages([]);
    }
  }, [view]);

  const liveTimeline = useMemo(
    () =>
      buildTimeline(pipeline, {
        hasContent: Boolean(streamText),
        error: Boolean(streamError),
      }),
    [pipeline, streamText, streamError]
  );

  const liveMessage: Message | null = useMemo(() => {
    if (!isGenerating) return null;
    const artifacts = mergeArtifacts(
      streamExecution?.artifacts,
      parseArtifactsFromText(`${streamText}\n${streamExecution?.stdout || ""}`)
    );
    return {
      sender: "assistant",
      content: stripDownloadPlaceholders(streamText),
      artifacts,
      executionResult: streamExecution || undefined,
      isStreaming: true,
    };
  }, [isGenerating, streamText, streamExecution]);

  const ensureConversation = async (): Promise<string | null> => {
    if (activeConvId) return activeConvId;
    try {
      const data = await api.createConversation(activeProjectId);
      if (activeProjectId) {
        persistWorkspace({
          ...workspace,
          projectByChat: { ...workspace.projectByChat, [data.id]: activeProjectId },
        });
      }
      setConversations((prev) => [data, ...prev]);
      setActiveConvId(data.id);
      return data.id;
    } catch {
      return null;
    }
  };

  const handleSend = async (finalPrompt: string) => {
    if (!finalPrompt.trim() || isGenerating) return;

    const convId = await ensureConversation();
    if (!convId) return;

    // Upload attached files to the backend first so they are processed and stored
    if (files.length > 0) {
      try {
        setIsGenerating(true);
        setPipeline(["Uploading files..."]);
        for (const attached of files) {
          if (attached.file) {
            await api.uploadFile(attached.file, activeWorkspaceId || undefined);
          }
        }
      } catch (err) {
        console.error("File upload failed:", err);
        setStreamError("Failed to upload attached files. Make sure the backend is online.");
        setIsGenerating(false);
        return;
      }
    }

    const RESEARCH_MARKER = "[[RESEARCH_MODE]]";
    const RESEARCH_INSTRUCTION = [
      "Research Mode: Focus entirely on researching and producing an evidence-backed, deeply structured answer.",
      "If you cannot access web browsing or external sources, clearly state that and rely on internal knowledge; mark uncertain claims as uncertain.",
      "Include: (1) assumptions, (2) research plan, (3) detailed findings, (4) risks/limitations, (5) next steps."
    ].join(" ");

    const applyResearchMode = (p: string) => {
      if (p.startsWith(RESEARCH_MARKER)) return p; // already wrapped (e.g. retry)
      if (!researchModeEnabled) return p;
      return `${RESEARCH_MARKER}\n${RESEARCH_INSTRUCTION}\n\n${p}`;
    };

    const stripResearchForDisplay = (p: string) => {
      if (!p.startsWith(RESEARCH_MARKER)) return p;
      const rest = p.slice(RESEARCH_MARKER.length).replace(/^\s*\n/, "");
      const parts = rest.split("\n\n");
      if (parts.length >= 2) return parts.slice(1).join("\n\n");
      return p;
    };

    const effectivePrompt = applyResearchMode(finalPrompt);

    setView("chats");
    setPrompt("");
    setFiles([]);
    setIsGenerating(true);
    setStreamError(null);
    setPipeline([]);
    setStreamText("");
    setStreamExecution(null);

    const userVisible = stripResearchForDisplay(finalPrompt)
      .split("\n\n--- Attached file:")[0]
      .trim() || stripResearchForDisplay(finalPrompt);
    promptHistory.current = [...promptHistory.current, effectivePrompt];
    setMessages((prev) => [...prev, { sender: "user", content: userVisible }]);

    // Locals avoid stale closures and preserve artifacts across "done"
    let contentAcc = "";
    let execAcc: ExecutionResult | null = null;
    const statusAcc: string[] = [];

    try {
      const response = await api.chatStream(
        convId,
        effectivePrompt,
        activeWorkspaceId || undefined
      );
      if (!response.body) throw new Error("No response stream");

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split("\n\n");
        buffer = parts.pop() || "";

        for (const part of parts) {
          const line = part.trim();
          if (!line.startsWith("data: ")) continue;
          try {
            const payload = JSON.parse(line.slice(6));
            if (payload.type === "status") {
              statusAcc.push(payload.status);
              setPipeline([...statusAcc]);
              const m = String(payload.status).match(/model[:\s]+([^\s.]+)/i);
              if (m) setActiveModel(m[1]);
              if (String(payload.status).toLowerCase().includes("generating response using")) {
                const name = String(payload.status).replace(/^.*using\s+/i, "").replace(/\.\.\.$/, "");
                if (name) setActiveModel(name);
              }
            } else if (payload.type === "download_progress") {
              statusAcc.push(`Downloading ${payload.model} (${payload.progress}%)`);
              setPipeline([...statusAcc]);
              setLiveDownloads((prev) => ({
                ...prev,
                [payload.model]: Number(payload.progress) || 0,
              }));
            } else if (payload.type === "content") {
              contentAcc += payload.text;
              setStreamText(contentAcc);
            } else if (payload.type === "execution_result") {
              execAcc = {
                success: payload.success,
                stdout: payload.stdout,
                stderr: payload.stderr,
                exit_code: payload.exit_code,
                artifacts: (payload.artifacts || []).map((a: Record<string, unknown>) =>
                  normalizeArtifact({
                    id: a.id as number | string | undefined,
                    file_name: String(a.file_name || ""),
                    file_path: String(a.file_path || ""),
                    file_type: String(a.file_type || ""),
                    file_size: Number(a.file_size || 0),
                    source: "execution",
                  })
                ),
              };
              setStreamExecution(execAcc);
              statusAcc.push(
                execAcc.artifacts.some((a) => a.file_type === "pdf")
                  ? "Generating PDF"
                  : "Running Python"
              );
              setPipeline([...statusAcc]);
            } else if (payload.type === "error") {
              if (contentAcc.trim()) {
                const artifacts = mergeArtifacts(
                  execAcc?.artifacts,
                  parseArtifactsFromText(`${contentAcc}\n${execAcc?.stdout || ""}`)
                );
                setMessages((prev) => [
                  ...prev,
                  {
                    sender: "assistant",
                    content: stripDownloadPlaceholders(contentAcc),
                    artifacts,
                    executionResult: execAcc || undefined,
                    created_at: new Date().toISOString(),
                  },
                ]);
                setStreamText("");
                setStreamExecution(null);
                setPipeline([]);
              }
              setStreamError(payload.message);
              setIsGenerating(false);
            } else if (payload.type === "done") {
              const artifacts = mergeArtifacts(
                execAcc?.artifacts,
                parseArtifactsFromText(`${contentAcc}\n${execAcc?.stdout || ""}`)
              );
              const assistantMessage: Message = {
                sender: "assistant",
                content: stripDownloadPlaceholders(contentAcc),
                artifacts,
                executionResult: execAcc || undefined,
                created_at: new Date().toISOString(),
              };

              // Commit structured message immediately so cards never flash away
              setMessages((prev) => [...prev, assistantMessage]);
              setIsGenerating(false);
              setPipeline([]);
              setStreamText("");
              setStreamExecution(null);

              // Reconcile with server (artifacts from DB may include sizes)
              void fetchMessages(convId);
              void fetchConversations();
              void fetchSystemStatus();
            }
          } catch (err) {
            console.error("SSE parse error", err);
          }
        }
      }
    } catch (err) {
      console.error(err);
      setStreamError("Failed to reach Mimir backend. Is the API running on :8000?");
      setIsGenerating(false);
    }
  };

  const handleRetryMessage = (assistantIndex: number) => {
    if (isGenerating) return;
    // Find nearest preceding user message
    let userIndex = -1;
    for (let i = assistantIndex - 1; i >= 0; i -= 1) {
      if (messages[i]?.sender === "user") {
        userIndex = i;
        break;
      }
    }
    if (userIndex < 0) return;

    const userTurnNumber = messages
      .slice(0, userIndex + 1)
      .filter((m) => m.sender === "user").length;
    const fullPrompt =
      promptHistory.current[userTurnNumber - 1] || messages[userIndex].content;

    // Remove the user turn + failed reply so handleSend can re-append cleanly
    setMessages((prev) => prev.slice(0, userIndex));
    promptHistory.current = promptHistory.current.slice(0, Math.max(0, userTurnNumber - 1));
    void handleSend(fullPrompt);
  };

  const handleDeleteChat = async (id: string) => {
    await api.deleteConversation(id);
    setConversations((prev) => prev.filter((c) => c.id !== id));
    const next = { ...workspace };
    next.pinned = next.pinned.filter((x) => x !== id);
    next.archived = next.archived.filter((x) => x !== id);
    delete next.projectByChat[id];
    delete next.titleOverrides[id];
    persistWorkspace(next);
    if (activeConvId === id) {
      setActiveConvId("");
      setMessages([]);
      setView("chats");
    }
  };

  const handlePinChat = (id: string) => {
    const currentlyPinned =
      displayConversations.find((c) => c.id === id)?.pinned ?? workspace.pinned.includes(id);
    const nextPinned = !currentlyPinned;
    const pinned = nextPinned
      ? [id, ...workspace.pinned.filter((x) => x !== id)]
      : workspace.pinned.filter((x) => x !== id);
    persistWorkspace({ ...workspace, pinned });
    setConversations((prev) =>
      prev.map((c) => (c.id === id ? { ...c, is_pinned: nextPinned } : c))
    );
    void api.updateConversationFlags(id, { is_pinned: nextPinned });
  };

  const handleArchiveChat = (id: string) => {
    const currentlyArchived =
      displayConversations.find((c) => c.id === id)?.archived ??
      workspace.archived.includes(id);
    const nextArchived = !currentlyArchived;
    const archived = nextArchived
      ? [id, ...workspace.archived.filter((x) => x !== id)]
      : workspace.archived.filter((x) => x !== id);
    const pinned = workspace.pinned.filter((x) => x !== id);
    persistWorkspace({ ...workspace, archived, pinned });
    setConversations((prev) =>
      prev.map((c) =>
        c.id === id
          ? {
              ...c,
              is_archived: nextArchived,
              is_pinned: nextArchived ? false : c.is_pinned,
            }
          : c
      )
    );
    void api.updateConversationFlags(id, {
      is_archived: nextArchived,
      ...(nextArchived ? { is_pinned: false } : {}),
    });
    if (activeConvId === id && nextArchived) {
      setActiveConvId("");
      setMessages([]);
    }
  };

  const handleRenameChat = (id: string) => {
    const current = displayConversations.find((c) => c.id === id)?.title || "";
    const title = window.prompt("Rename chat", current);
    if (title == null) return;
    const trimmed = title.trim();
    if (!trimmed) return;
    persistWorkspace({
      ...workspace,
      titleOverrides: { ...workspace.titleOverrides, [id]: trimmed },
    });
    setConversations((prev) =>
      prev.map((c) => (c.id === id ? { ...c, title: trimmed } : c))
    );
    void api.updateConversationFlags(id, { title: trimmed });
  };

  const handleShareChat = async (id: string) => {
    const conv = displayConversations.find((c) => c.id === id);
    const text = conv?.title || id;
    try {
      await navigator.clipboard.writeText(`Mimir chat: ${text}`);
      window.alert("Chat title copied to clipboard.");
    } catch {
      window.alert("Could not copy share text.");
    }
  };

  const handleMoveChatToProject = (chatId: string, projectId: string | null) => {
    const projectByChat = { ...workspace.projectByChat };
    if (projectId) projectByChat[chatId] = projectId;
    else delete projectByChat[chatId];
    persistWorkspace({ ...workspace, projectByChat });
    setConversations((prev) =>
      prev.map((c) =>
        c.id === chatId ? { ...c, project_id: projectId || undefined } : c
      )
    );
    void api.updateConversationProject(chatId, projectId);
  };

  const handleCreateProject = () => {
    setNewProjectName("");
    setShowCreateProjectModal(true);
  };

  const submitCreateProject = () => {
    const name = newProjectName.trim();
    if (!name) return;
    const project = { id: newId("proj"), name };
    persistWorkspace({ ...workspace, projects: [...workspace.projects, project] });
    setActiveProjectId(project.id);
    setShowCreateProjectModal(false);
    void api.createProject(name, project.id);
  };

  const handleRenameProject = (id: string) => {
    const current = workspace.projects.find((p) => p.id === id)?.name || "";
    const name = window.prompt("Rename project", current);
    if (!name?.trim()) return;
    const trimmed = name.trim();
    persistWorkspace({
      ...workspace,
      projects: workspace.projects.map((p) =>
        p.id === id ? { ...p, name: trimmed } : p
      ),
    });
    void api.renameProject(id, trimmed);
  };

  const handleStartGroup = () => {
    window.alert("Group chats are coming soon in a future Mimir update.");
  };

  const handleCreateChat = async () => {
    const data = await api.createConversation(activeProjectId);
    if (activeProjectId) {
      persistWorkspace({
        ...workspace,
        projectByChat: { ...workspace.projectByChat, [data.id]: activeProjectId },
      });
    }
    setConversations((prev) => [data, ...prev]);
    setActiveConvId(data.id);
    setMessages([]);
    promptHistory.current = [];
    setView("chats");
  };

  const focusChatSearch = () => {
    // Keep chat context, but expose chat search immediately (developer UX).
    setView("chats");
    window.setTimeout(() => {
      const el = document.querySelector<HTMLInputElement>(
        "aside .side-search input"
      );
      el?.focus();
      el?.select?.();
    }, 0);
  };

  const openPromptStudio = async () => {
    const trimmed = prompt.trim();
    if (!trimmed) return;
    const withFiles = buildPromptWithAttachments(trimmed, files);
    setPendingStudioPrompt(withFiles);
    setPromptStudioOpen(true);
    setPromptStudioLoading(true);
    setPromptStudioResult(null);
    try {
      const result = await api.enhancePrompt(trimmed);
      setPromptStudioResult(result);
    } catch {
      setPromptStudioResult({
        original: trimmed,
        variants: [
          { id: "professional", label: "Professional", prompt: trimmed },
          { id: "creative", label: "Creative", prompt: trimmed },
          { id: "technical", label: "Technical", prompt: trimmed },
        ],
      });
    } finally {
      setPromptStudioLoading(false);
    }
  };

  const closePromptStudio = () => {
    setPromptStudioOpen(false);
    setPromptStudioResult(null);
    setPendingStudioPrompt("");
  };

  const sendFromStudio = (chosen: string) => {
    closePromptStudio();
    setPrompt("");
    setFiles([]);
    void handleSend(chosen);
  };

  const saveSettings = async (e: FormEvent) => {
    e.preventDefault();
    setSettingsSaving(true);
    setSettingsSaveMessage("Saving…");
    await api.saveSettings({
      user_name: userName,
      personality,
      theme,
      ui_responsive_layout: String(responsiveLayoutEnabled),
      prompt_studio_default: String(promptStudioDefault),
      developer_tools_enabled: String(developerToolsEnabled),
      show_runtime_task_manager: String(showRuntimeTaskManager),
      ollama_keep_alive: ollamaKeepAlive,
      background_memory_enabled: String(backgroundMemoryEnabled),
    })
      .then(() => {
        setSettingsSaveMessage("Saved ✓");
        setSettingsSaved(true);
        if (!developerToolsEnabled && view === "runtime") {
          setView("chats");
        }
        setTimeout(() => { setSettingsSaveMessage(null); setSettingsSaved(false); }, 3000);
      })
      .catch((err) => {
        console.error(err);
        setSettingsSaveMessage("Save failed. Please try again.");
      })
      .finally(() => setSettingsSaving(false));
  };

  const showHomeComposer = false;
  const showChatComposer = view === "chats";

  return (
    <div className={`app-shell theme-${theme}`}>
      <div className="ambient-glow" aria-hidden="true" />
      <CursorGlow />

      <DownloadTray
        downloads={systemStatus?.downloads || []}
        live={liveDownloads}
      />

      <Sidebar
        view={view}
        onNavigate={setView}
        developerToolsEnabled={developerToolsEnabled}
        conversations={displayConversations}
        activeConvId={activeConvId}
        onSelectChat={(id) => {
          setActiveConvId(id);
          promptHistory.current = [];
          setView("chats");
        }}
        onNewChat={() => void handleCreateChat()}
        onFocusChatSearch={focusChatSearch}
        onDeleteChat={(id) => void handleDeleteChat(id)}
        search={search}
        onSearchChange={setSearch}
        projects={workspace.projects}
        activeProjectId={activeProjectId}
        onSelectProject={setActiveProjectId}
        onCreateProject={handleCreateProject}
        onRenameProject={handleRenameProject}
        onPinChat={handlePinChat}
        onArchiveChat={handleArchiveChat}
        onRenameChat={handleRenameChat}
        onShareChat={(id) => void handleShareChat(id)}
        onMoveChatToProject={handleMoveChatToProject}
        onStartGroup={handleStartGroup}
      />

      <div className="main-column">
        <main className={`main-stage ${view === "chats" ? "is-chat" : ""}`}>
          {view === "chats" && (
            <div className="chat-stage">
              <div className="chat-stage-header">
                <div className="chat-header-title">
                  {activeConvId ? (
                    <span className="chat-title-text">
                      {conversations.find((c) => c.id === activeConvId)?.title || "Chat"}
                    </span>
                  ) : (
                    <span className="chat-title-text">New Chat</span>
                  )}
                </div>
                <div className="chat-header-actions">
                  <label className="project-select-label">
                    <span>Project:</span>
                    <select
                      value={
                        activeConvId
                          ? (conversations.find((c) => c.id === activeConvId)?.project_id || "")
                          : (activeProjectId || "")
                      }
                      onChange={(e) => {
                        const val = e.target.value || null;
                        if (activeConvId) {
                          handleMoveChatToProject(activeConvId, val);
                        } else {
                          setActiveProjectId(val);
                        }
                      }}
                    >
                      <option value="">No Project (Direct Chat)</option>
                      {workspace.projects.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              </div>

              {messages.length === 0 && !isGenerating ? (
                <div className="chat-empty">
                  <Greeting
                    userName={userName}
                    onQuickAction={(p) => {
                      setPrompt(p);
                    }}
                  />
                </div>
              ) : (
                <ChatWindow
                  ref={chatRef}
                  messages={messages}
                  liveMessage={liveMessage}
                  liveTimeline={liveTimeline}
                  streamError={streamError}
                  isGenerating={isGenerating}
                  onRetryMessage={handleRetryMessage}
                />
              )}
            </div>
          )}

          {view === "models" && (
            <ModelDashboardView
              status={systemStatus}
              onPullModel={async (name) => {
                await api.pullModel(name);
                await fetchSystemStatus();
              }}
              onDeleteModel={async (name) => {
                await api.deleteModel(name);
                await fetchSystemStatus();
              }}
            />
          )}
          {view === "files" && <FileManagerView workspaceId={activeWorkspaceId} />}
          {view === "runtime" && (
            <RuntimeDashboardView
              showRuntimeTaskManager={showRuntimeTaskManager}
            />
          )}
          {view === "marketplace" && <MarketplaceView />}
          {view === "memory" && (
            <ComingSoon
              title="Memory"
              blurb="Long-term preferences and project context will live here."
            />
          )}
          {view === "settings" && (
            <SettingsPanel
              userName={userName}
              personality={personality}
              theme={theme}
              responsiveLayoutEnabled={responsiveLayoutEnabled}
              promptStudioDefault={promptStudioDefault}
              developerToolsEnabled={developerToolsEnabled}
              showRuntimeTaskManager={showRuntimeTaskManager}
              ollamaKeepAlive={ollamaKeepAlive}
              backgroundMemoryEnabled={backgroundMemoryEnabled}
              isSaving={settingsSaving}
              saveMessage={settingsSaveMessage}
              onUserName={setUserName}
              onPersonality={setPersonality}
              onTheme={setTheme}
              onResponsiveLayoutEnabled={setResponsiveLayoutEnabled}
              onPromptStudioDefault={(v) => {
                setPromptStudioDefault(v);
                setPromptStudioEnabled(v);
              }}
              onDeveloperToolsEnabled={setDeveloperToolsEnabled}
              onShowRuntimeTaskManager={(v) => setShowRuntimeTaskManager(v)}
              onOllamaKeepAlive={setOllamaKeepAlive}
              onBackgroundMemoryEnabled={setBackgroundMemoryEnabled}
              onSave={(e) => void saveSettings(e)}
              saved={settingsSaved}
            />
          )}
        </main>

        {(showHomeComposer || showChatComposer) && (
          <div className={`composer-dock ${showHomeComposer ? "is-home" : ""}`}>
            <PromptInput
              value={prompt}
              onChange={setPrompt}
              files={files}
              onFilesChange={setFiles}
              onSend={(p) => void handleSend(p)}
              disabled={isGenerating}
              compact={showChatComposer}
              promptStudioEnabled={promptStudioEnabled}
              onPromptStudioToggle={setPromptStudioEnabled}
              onOpenPromptStudio={() => void openPromptStudio()}
              researchModeEnabled={researchModeEnabled}
              onResearchModeToggle={setResearchModeEnabled}
            />
          </div>
        )}

        <StatusBar status={systemStatus} currentModel={activeModel} connected={connected} />
      </div>

      <PromptStudio
        open={promptStudioOpen}
        loading={promptStudioLoading}
        result={promptStudioResult}
        onClose={closePromptStudio}
        onUseOriginal={() => sendFromStudio(pendingStudioPrompt || prompt)}
        onReplace={(p) => {
          setPrompt(p);
          sendFromStudio(buildPromptWithAttachments(p, files));
        }}
      />

      {showCreateProjectModal && (
        <div className="modal-overlay">
          <div className="modal-card glass-card">
            <h3>Create New Project</h3>
            <p className="modal-subtitle">Organize your chats and share memory context.</p>
            <input
              autoFocus
              value={newProjectName}
              onChange={(e) => setNewProjectName(e.target.value)}
              placeholder="Project name (e.g. Sales Q3, Web App Refactor)"
              onKeyDown={(e) => {
                if (e.key === "Enter") submitCreateProject();
                if (e.key === "Escape") setShowCreateProjectModal(false);
              }}
            />
            <div className="modal-actions">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setShowCreateProjectModal(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={submitCreateProject}
                disabled={!newProjectName.trim()}
              >
                Create Project
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
