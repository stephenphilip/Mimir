import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Cpu,
  Gamepad2,
  Loader2,
  Play,
  RotateCcw,
  Sparkles,
  HelpCircle,
  Trophy,
  Lightbulb,
  BookOpen,
  ShieldAlert,
  Check,
  ChevronRight,
} from "lucide-react";
import { api } from "../api/client";

interface Props {
  onComplete: () => void;
}

type Step = "intro" | "mode_select" | "automatic_run" | "manual_run" | "success";
type ArcadeTab = "snake" | "trivia" | "facts";

interface SetupProgress {
  status: "idle" | "installing_ollama" | "starting_service" | "pulling_model" | "completed" | "failed";
  step?: string;
  message?: string;
  progress: number;
  error: string | null;
}

// AI Trivia Questions
interface TriviaQuestion {
  question: string;
  options: string[];
  answerIndex: number;
  fact: string;
}

const TRIVIA_QUESTIONS: TriviaQuestion[] = [
  {
    question: "What does LLM stand for?",
    options: ["Large Language Model", "Little Logical Machine", "Local Language Manager", "Latency Loop Model"],
    answerIndex: 0,
    fact: "Large Language Models are neural networks trained on massive datasets to understand and generate human-like text.",
  },
  {
    question: "Which model size runs fastest on typical consumer laptops?",
    options: ["70 Billion parameters", "32 Billion parameters", "7 Billion parameters", "1 Billion parameters"],
    answerIndex: 3,
    fact: "Lightweight 1B-3B models run incredibly fast, using less memory and CPU, making them perfect for local onboarding!",
  },
  {
    question: "Where does Mimir store your files and conversation history?",
    options: ["On Mimir's cloud servers", "100% locally on your own machine", "In a public database", "They are never saved anywhere"],
    answerIndex: 1,
    fact: "Mimir runs completely offline. Your documents, logs, and database never leave your physical device, keeping your data 100% private.",
  },
  {
    question: "What is a 'token' in the context of Large Language Models?",
    options: ["A digital coin used for payment", "A word or sub-word piece analyzed by the AI", "A security password", "A physical hardware connector"],
    answerIndex: 1,
    fact: "LLMs process text by breaking it down into chunks called tokens. A token represents roughly 4 characters, or about 0.75 words.",
  },
  {
    question: "What does it mean when an AI model 'hallucinates'?",
    options: ["It shuts down automatically", "It works faster than normal", "It generates plausible-sounding but incorrect information", "It refuses to answer a question"],
    answerIndex: 2,
    fact: "AI models sometimes create false facts due to training data patterns. Mimir resolves this by verifying info using local tools!",
  },
];

const FUN_FACTS = [
  {
    title: "Offline Freedom",
    content: "Once Mimir and the model are installed, you can use them in the middle of a forest, on an airplane, or during a network outage!",
    icon: Sparkles,
  },
  {
    title: "1.3 GB Weights",
    content: "Llama 3.2:1b is trained by Meta and packs a huge amount of general reasoning capabilities into a tiny 1.3 GB download.",
    icon: Cpu,
  },
  {
    title: "Local Database",
    content: "Mimir builds a vector memory database of your notes, which allows it to fetch relevant history without leaking data to the cloud.",
    icon: BookOpen,
  },
  {
    title: "GPU Acceleration",
    content: "Ollama automatically checks if your computer has a GPU (like NVIDIA CUDA, Apple Metal, or Vulkan) to speed up response generation.",
    icon: Lightbulb,
  },
];

export function OnboardingWizard({ onComplete }: Props) {
  const [step, setStep] = useState<Step>("intro");
  const [setupMode, setSetupMode] = useState<"auto" | "manual" | null>(null);
  const [arcadeTab, setArcadeTab] = useState<ArcadeTab>("facts");

  // Setup progress state
  const [ollamaStatus, setOllamaStatus] = useState({
    installed: false,
    running: false,
    default_model_installed: false,
  });
  const [progress, setProgress] = useState<SetupProgress>({
    status: "idle",
    progress: 0,
    error: null,
  });

  // Manual step controls
  const [manualActiveStep, setManualActiveStep] = useState<1 | 2 | 3>(1);

  // Poll intervals
  const pollTimer = useRef<number | null>(null);

  // Load initial status
  const checkStatus = async () => {
    try {
      const res = await api.getOllamaStatus();
      setOllamaStatus(res);
      return res;
    } catch (e) {
      console.error("Failed to check status", e);
      return null;
    }
  };

  useEffect(() => {
    checkStatus();
    return () => {
      if (pollTimer.current) window.clearInterval(pollTimer.current);
    };
  }, []);

  // Polling progress function
  const startPollingProgress = (onDone: () => void, onFailure: (err: string) => void) => {
    if (pollTimer.current) window.clearInterval(pollTimer.current);

    pollTimer.current = window.setInterval(async () => {
      try {
        const prog = await api.getSetupProgress();
        setProgress(prog);

        if (prog.status === "failed") {
          if (pollTimer.current) window.clearInterval(pollTimer.current);
          onFailure(prog.error || "An unknown error occurred during setup.");
        } else if (prog.status === "completed") {
          if (pollTimer.current) window.clearInterval(pollTimer.current);
          onDone();
        }
      } catch (err) {
        console.error("Error polling setup progress", err);
      }
    }, 1000);
  };

  // ── Setup Runners ──────────────────────────────────────────────────────────

  const runAutoSetup = async () => {
    setStep("automatic_run");
    setSetupMode("auto");
    setArcadeTab("trivia"); // focus trivia game on auto-setup
    setProgress({
      status: "installing_ollama",
      step: "install",
      message: "Checking local environment...",
      progress: 5,
      error: null
    });

    const status = await checkStatus();
    if (!status) {
      setProgress({
        status: "failed",
        step: "error",
        progress: 0,
        error: "Cannot reach backend. Make sure the FastAPI server is running.",
      });
      return;
    }

    if (status.installed && status.running && status.default_model_installed) {
      setProgress({ status: "completed", progress: 100, error: null });
      setStep("success");
      return;
    }

    try {
      await api.startAutoSetup();
      startPollingProgress(
        async () => {
          await checkStatus();
          setProgress({
            status: "completed",
            step: "complete",
            message: "Setup completed successfully!",
            progress: 100,
            error: null
          });
          setStep("success");
        },
        (err) => setProgress((prev) => ({ ...prev, status: "failed", error: err }))
      );
    } catch (e: any) {
      setProgress({
        status: "failed",
        step: "error",
        progress: 0,
        error: e.message || "Failed to start automated setup."
      });
    }
  };

  const runManualStep = async (stepNum: 1 | 2 | 3) => {
    setProgress({ status: "idle", progress: 0, error: null });
    try {
      if (stepNum === 1) {
        setProgress({
          status: "installing_ollama",
          step: "install",
          message: "Downloading and running installer...",
          progress: 10,
          error: null
        });
        await api.installOllama();
        startPollingProgress(
          async () => {
            await checkStatus();
            setManualActiveStep(2);
            setProgress({ status: "idle", progress: 100, error: null });
          },
          (err) => setProgress((prev) => ({ ...prev, status: "failed", error: err }))
        );
      } else if (stepNum === 2) {
        setProgress({
          status: "starting_service",
          step: "service",
          message: "Starting background daemon...",
          progress: 50,
          error: null
        });
        const res = await api.startOllamaService();
        if (res.status === "success") {
          await checkStatus();
          setManualActiveStep(3);
          setProgress({ status: "idle", progress: 100, error: null });
        } else {
          setProgress({ status: "failed", progress: 0, error: "Failed to start service." });
        }
      } else if (stepNum === 3) {
        setProgress({
          status: "pulling_model",
          step: "model",
          message: "Downloading Llama 3.2:1b...",
          progress: 10,
          error: null
        });
        await api.pullDefaultModel();
        startPollingProgress(
          async () => {
            await checkStatus();
            setStep("success");
          },
          (err) => setProgress((prev) => ({ ...prev, status: "failed", error: err }))
        );
      }
    } catch (e: any) {
      setProgress({ status: "failed", progress: 0, error: e.message || "Manual action failed." });
    }
  };

  // ── Retro Snake Mini-Game ──────────────────────────────────────────────────

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [score, setScore] = useState(0);
  const [highScore, setHighScore] = useState(() => {
    return Number(localStorage.getItem("mimir_onboarding_high") || "0");
  });
  const [gameState, setGameState] = useState<"idle" | "playing" | "gameover">("idle");
  const gameLoop = useRef<number | null>(null);

  // Snake coordinates & movement
  const snake = useRef<{ x: number; y: number }[]>([]);
  const food = useRef<{ x: number; y: number }>({ x: 10, y: 10 });
  const direction = useRef<{ x: number; y: number }>({ x: 1, y: 0 });
  const nextDirection = useRef<{ x: number; y: number }>({ x: 1, y: 0 });

  const startSnakeGame = () => {
    snake.current = [
      { x: 10, y: 10 },
      { x: 9, y: 10 },
      { x: 8, y: 10 },
    ];
    direction.current = { x: 1, y: 0 };
    nextDirection.current = { x: 1, y: 0 };
    setScore(0);
    setGameState("playing");
    spawnFood();
  };

  const spawnFood = () => {
    const gridWidth = 25;
    const gridHeight = 20;
    let rx: number = 0;
    let ry: number = 0;
    let isOnSnake = true;
    while (isOnSnake) {
      rx = Math.floor(Math.random() * gridWidth);
      ry = Math.floor(Math.random() * gridHeight);
      isOnSnake = snake.current.some((s) => s.x === rx && s.y === ry);
    }
    food.current = { x: rx, y: ry };
  };

  // Handle keys
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (gameState !== "playing" || arcadeTab !== "snake") return;
      const currentDir = direction.current;
      switch (e.key) {
        case "ArrowUp":
          if (currentDir.y === 0) nextDirection.current = { x: 0, y: -1 };
          e.preventDefault();
          break;
        case "ArrowDown":
          if (currentDir.y === 0) nextDirection.current = { x: 0, y: 1 };
          e.preventDefault();
          break;
        case "ArrowLeft":
          if (currentDir.x === 0) nextDirection.current = { x: -1, y: 0 };
          e.preventDefault();
          break;
        case "ArrowRight":
          if (currentDir.x === 0) nextDirection.current = { x: 1, y: 0 };
          e.preventDefault();
          break;
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [gameState, arcadeTab]);

  // Main loop logic
  useEffect(() => {
    if (gameState !== "playing" || arcadeTab !== "snake") return;

    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const gridWidth = 25;
    const gridHeight = 20;
    const scale = 16;

    const tick = () => {
      // Update direction
      direction.current = nextDirection.current;
      const dir = direction.current;

      const head = snake.current[0];
      if (!head) return;
      const newHead = { x: head.x + dir.x, y: head.y + dir.y };

      // Boundary collision
      if (newHead.x < 0 || newHead.x >= gridWidth || newHead.y < 0 || newHead.y >= gridHeight) {
        handleGameOver();
        return;
      }

      // Tail collision
      if (snake.current.some((segment) => segment.x === newHead.x && segment.y === newHead.y)) {
        handleGameOver();
        return;
      }

      snake.current.unshift(newHead);

      // Check if food eaten
      if (newHead.x === food.current.x && newHead.y === food.current.y) {
        setScore((s) => {
          const next = s + 10;
          if (next > highScore) {
            setHighScore(next);
            localStorage.setItem("mimir_onboarding_high", String(next));
          }
          return next;
        });
        spawnFood();
      } else {
        snake.current.pop();
      }

      // Draw Grid & Elements
      ctx.fillStyle = "#0a0c10";
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      // Subtle gridlines
      ctx.strokeStyle = "#161b22";
      ctx.lineWidth = 0.5;
      for (let i = 0; i <= gridWidth; i++) {
        ctx.beginPath();
        ctx.moveTo(i * scale, 0);
        ctx.lineTo(i * scale, canvas.height);
        ctx.stroke();
      }
      for (let j = 0; j <= gridHeight; j++) {
        ctx.beginPath();
        ctx.moveTo(0, j * scale);
        ctx.lineTo(canvas.width, j * scale);
        ctx.stroke();
      }

      // Food draw (glowing neon red dot)
      ctx.fillStyle = "#ff4d4d";
      ctx.shadowColor = "#ff3333";
      ctx.shadowBlur = 12;
      ctx.beginPath();
      ctx.arc(food.current.x * scale + scale / 2, food.current.y * scale + scale / 2, scale / 2.5, 0, 2 * Math.PI);
      ctx.fill();
      ctx.shadowBlur = 0;

      // Snake draw (neon cyan glowing body)
      snake.current.forEach((segment, index) => {
        ctx.fillStyle = index === 0 ? "#00f0ff" : "#00a3cc";
        ctx.shadowColor = "#00f0ff";
        ctx.shadowBlur = index === 0 ? 10 : 4;
        ctx.fillRect(segment.x * scale + 1, segment.y * scale + 1, scale - 2, scale - 2);
      });
      ctx.shadowBlur = 0;
    };

    gameLoop.current = window.setInterval(tick, 100);
    return () => {
      if (gameLoop.current) window.clearInterval(gameLoop.current);
    };
  }, [gameState, arcadeTab]);

  const handleGameOver = () => {
    if (gameLoop.current) window.clearInterval(gameLoop.current);
    setGameState("gameover");
  };

  // ── AI Trivia Challenge Logic ──────────────────────────────────────────────

  const [triviaIndex, setTriviaIndex] = useState(0);
  const [selectedOption, setSelectedOption] = useState<number | null>(null);
  const [triviaScore, setTriviaScore] = useState(0);
  const [triviaState, setTriviaState] = useState<"question" | "answered" | "complete">("question");

  const handleAnswerSelect = (optionIndex: number) => {
    if (triviaState !== "question") return;
    setSelectedOption(optionIndex);
    const correct = optionIndex === TRIVIA_QUESTIONS[triviaIndex].answerIndex;
    if (correct) {
      setTriviaScore((s) => s + 1);
    }
    setTriviaState("answered");
  };

  const handleNextTrivia = () => {
    setSelectedOption(null);
    if (triviaIndex + 1 < TRIVIA_QUESTIONS.length) {
      setTriviaIndex((idx) => idx + 1);
      setTriviaState("question");
    } else {
      setTriviaState("complete");
    }
  };

  const restartTrivia = () => {
    setTriviaIndex(0);
    setSelectedOption(null);
    setTriviaScore(0);
    setTriviaState("question");
  };

  // ── Fun Facts Carousel Logic ────────────────────────────────────────────────

  const [factIndex, setFactIndex] = useState(0);
  const nextFact = () => {
    setFactIndex((prev) => (prev + 1) % FUN_FACTS.length);
  };
  const prevFact = () => {
    setFactIndex((prev) => (prev - 1 + FUN_FACTS.length) % FUN_FACTS.length);
  };

  // Auto-advance fun facts every 8 seconds
  useEffect(() => {
    if (arcadeTab !== "facts") return;
    const interval = window.setInterval(nextFact, 8000);
    return () => window.clearInterval(interval);
  }, [arcadeTab]);

  // ── Render Helpers ─────────────────────────────────────────────────────────

  const getStepTitle = () => {
    if (progress.step === "install" || progress.status === "installing_ollama") {
      return "🛠️ Setting Up local Ollama Engine...";
    }
    if (progress.step === "service" || progress.status === "starting_service") {
      return "⚡ Igniting Background Engine Daemon...";
    }
    if (progress.step === "model" || progress.status === "pulling_model") {
      return "🧠 Installing Llama 3.2:1b Thinking Brain...";
    }
    if (progress.status === "failed") {
      return "⚠️ Onboarding Encountered a Snag";
    }
    if (progress.status === "completed") {
      return "🎉 Intelligence Ready!";
    }
    return "🤖 Activating Your Offline Assistant";
  };

  const getFriendlyStatusText = () => {
    if (progress.error) {
      return progress.error;
    }
    if (progress.message) {
      return progress.message;
    }
    switch (progress.status) {
      case "installing_ollama":
        return "I am downloading Ollama setup file and running installation. Standard Windows UAC prompt might pop up—please authorize it! (~300MB)";
      case "starting_service":
        return "Setting up background connections and binding listening ports on localhost:11434...";
      case "pulling_model":
        return `Downloading Llama 3.2 (1.3 GB) from Ollama library. Mimir runs it completely locally. Progress: ${Math.floor(progress.progress)}%`;
      case "failed":
        return progress.error || "An unexpected error occurred. Let's try that step again.";
      case "completed":
        return "Setup successfully finalized! Ready to launch.";
      default:
        return "All systems ready to assemble!";
    }
  };

  const getStepProgressPercent = () => {
    return Math.floor(progress.progress);
  };

  const currentTrivia = TRIVIA_QUESTIONS[triviaIndex];

  return (
    <div className="onboarding-overlay">
      <div className="onboarding-card glass-card">
        {step === "intro" && (
          <div className="onboarding-slide fade-in text-center max-w-xl mx-auto">
            <div className="wizard-icon-wrapper pulse mx-auto flex items-center justify-center">
              <Sparkles size={44} className="text-cyan animate-pulse" />
            </div>
            <h1 className="wizard-title text-glow">Welcome, I'm Mimir! 🌟</h1>
            <p className="wizard-desc">
              I am your new offline AI companion. To protect your data, I run 100% locally on your machine.
              Before we start, let's make sure our local intelligence engine is ready.
            </p>
            <div className="wizard-status-box">
              <div className="status-row">
                <span className="label">Ollama Engine:</span>
                <span className={`status-badge ${ollamaStatus.installed ? "ok" : "missing"}`}>
                  {ollamaStatus.installed ? "Detected" : "Not Found"}
                </span>
              </div>
              <div className="status-row">
                <span className="label">Engine Status:</span>
                <span className={`status-badge ${ollamaStatus.running ? "ok" : "missing"}`}>
                  {ollamaStatus.running ? "Active" : "Not Running"}
                </span>
              </div>
              <div className="status-row">
                <span className="label">Local Brain (llama3.2:1b):</span>
                <span className={`status-badge ${ollamaStatus.default_model_installed ? "ok" : "missing"}`}>
                  {ollamaStatus.default_model_installed ? "Installed" : "Missing"}
                </span>
              </div>
            </div>

            {!ollamaStatus.installed || !ollamaStatus.running || !ollamaStatus.default_model_installed ? (
              <div className="onboarding-info-banner">
                <p className="text-sm">
                  📢 <strong>Note:</strong> We need to download and launch the local elements. Mimir will guide you through this setup!
                </p>
              </div>
            ) : (
              <div className="onboarding-info-banner success-banner">
                <p className="text-sm text-emerald">
                  🎉 <strong>Excellent:</strong> Everything is already set up and configured on your device!
                </p>
              </div>
            )}

            <button className="wizard-btn primary" onClick={() => setStep("mode_select")}>
              Get Started <ArrowRight size={16} />
            </button>
          </div>
        )}

        {step === "mode_select" && (
          <div className="onboarding-slide fade-in">
            <h2 className="wizard-title text-center">How would you like to fly? ✈️</h2>
            <p className="wizard-desc text-center mx-auto">
              Choose how you want to configure Mimir. I can handle the full installation automatically,
              or you can guide me through each step manually.
            </p>
            <div className="mode-options">
              <div className="mode-card auto" onClick={runAutoSetup}>
                <div className="mode-badge">Recommended</div>
                <h3 className="mode-title">🚀 Auto-Drive Setup</h3>
                <p className="mode-desc">
                  Mimir automatically downloads Ollama, starts the local daemon service, and pulls the fast 1.3 GB default model.
                  Best for a quick, hassle-free startup!
                </p>
                <div className="mode-action text-cyan">Start Auto Driver &rarr;</div>
              </div>
              <div
                className="mode-card manual"
                onClick={() => {
                  setStep("manual_run");
                  setSetupMode("manual");
                }}
              >
                <h3 className="mode-title">🛠️ Manual Co-Pilot</h3>
                <p className="mode-desc">
                  Guide each step yourself. I will request your permission for each installation and engine boot trigger.
                  Perfect for inspecting setup layers!
                </p>
                <div className="mode-action text-muted">Walkthrough Steps &rarr;</div>
              </div>
            </div>
            <button className="wizard-btn link mx-auto" onClick={() => setStep("intro")}>
              &larr; Go Back
            </button>
          </div>
        )}

        {(step === "automatic_run" || step === "manual_run") && (
          <div className="onboarding-slide split-layout fade-in">
            {/* Left side: Setup instructions */}
            <div className="setup-controls">
              <h2 className="wizard-title text-left">{getStepTitle()}</h2>
              <p className="wizard-desc text-left text-xs mb-4">
                {step === "automatic_run"
                  ? "I am automating your setup. While you wait, test your knowledge in the AI Trivia quiz or play Neon Snake on the right!"
                  : "Click each step card below. I will ask for permission before running each action."}
              </p>

              {/* Windows UAC Note Alert */}
              {progress.status === "installing_ollama" && (
                <div className="windows-uac-alert">
                  <ShieldAlert size={18} className="text-cyan animate-pulse shrink-0" />
                  <div className="text-xs">
                    <strong>Windows Alert:</strong> You may see a User Account Control prompt asking for permission. Please click <strong>Yes</strong> to authorize the Ollama Setup installer!
                  </div>
                </div>
              )}

              {progress.error && (
                <div className="wizard-error-alert animate-bounce">
                  <AlertCircle size={18} />
                  <div className="err-msg">
                    <strong>Setup Obstacle:</strong> {progress.error}
                  </div>
                </div>
              )}

              {/* Progress bar container */}
              {step === "automatic_run" && !progress.error && (
                <div className="progress-container">
                  <div className="progress-labels">
                    <span>Task Status</span>
                    <strong>{getStepProgressPercent()}%</strong>
                  </div>
                  <div className="progress-bar-bg">
                    <div className="progress-bar-fill" style={{ width: `${progress.progress}%` }}></div>
                  </div>
                  <div className="progress-footer text-muted">
                    <Loader2 className="animate-spin text-cyan" size={13} />
                    <span>{getFriendlyStatusText()}</span>
                  </div>
                </div>
              )}

              {/* Manual mode checklist */}
              {step === "manual_run" && (
                <div className="manual-steps-list">
                  <div
                    className={`manual-step-item ${manualActiveStep === 1 ? "active" : ""} ${
                      ollamaStatus.installed ? "done" : ""
                    }`}
                  >
                    <div className="step-num">{ollamaStatus.installed ? <Check size={14} /> : "1"}</div>
                    <div className="step-content">
                      <h4>Download & Install Ollama</h4>
                      <p>Retrieve and silently execute the Ollama CLI package onto your workspace.</p>
                      {manualActiveStep === 1 && !ollamaStatus.installed && (
                        <button
                          className="manual-action-btn"
                          disabled={progress.status === "installing_ollama"}
                          onClick={() => runManualStep(1)}
                        >
                          {progress.status === "installing_ollama" ? (
                            <Loader2 className="animate-spin" size={13} />
                          ) : (
                            "Start Install 🚀"
                          )}
                        </button>
                      )}
                    </div>
                  </div>

                  <div
                    className={`manual-step-item ${manualActiveStep === 2 ? "active" : ""} ${
                      ollamaStatus.running ? "done" : ""
                    }`}
                  >
                    <div className="step-num">{ollamaStatus.running ? <Check size={14} /> : "2"}</div>
                    <div className="step-content">
                      <h4>Activate Background Engine</h4>
                      <p>Start the local background port listener at 127.0.0.1:11434.</p>
                      {manualActiveStep === 2 && !ollamaStatus.running && (
                        <button
                          className="manual-action-btn"
                          disabled={progress.status === "starting_service"}
                          onClick={() => runManualStep(2)}
                        >
                          {progress.status === "starting_service" ? (
                            <Loader2 className="animate-spin" size={13} />
                          ) : (
                            "Boot Daemon ⚡"
                          )}
                        </button>
                      )}
                    </div>
                  </div>

                  <div
                    className={`manual-step-item ${manualActiveStep === 3 ? "active" : ""} ${
                      ollamaStatus.default_model_installed ? "done" : ""
                    }`}
                  >
                    <div className="step-num">{ollamaStatus.default_model_installed ? <Check size={14} /> : "3"}</div>
                    <div className="step-content">
                      <h4>Pull Default Model (llama3.2:1b)</h4>
                      <p>Download Meta's fast 1.3 GB language model directly to your disk.</p>
                      {manualActiveStep === 3 && !ollamaStatus.default_model_installed && (
                        <button
                          className="manual-action-btn"
                          disabled={progress.status === "pulling_model"}
                          onClick={() => runManualStep(3)}
                        >
                          {progress.status === "pulling_model" ? (
                            <Loader2 className="animate-spin" size={13} />
                          ) : (
                            "Download Brain 🧠"
                          )}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* Progress bar for manual steps */}
              {step === "manual_run" && progress.status !== "idle" && !progress.error && (
                <div className="progress-container mini">
                  <div className="progress-labels">
                    <span>Task Progress</span>
                    <strong>{getStepProgressPercent()}%</strong>
                  </div>
                  <div className="progress-bar-bg">
                    <div className="progress-bar-fill" style={{ width: `${progress.progress}%` }}></div>
                  </div>
                  <div className="progress-footer text-xs text-muted mt-2">
                    <span>{getFriendlyStatusText()}</span>
                  </div>
                </div>
              )}

              <div className="btn-row">
                <button
                  className="wizard-btn link text-muted"
                  onClick={() => {
                    if (pollTimer.current) window.clearInterval(pollTimer.current);
                    setStep("mode_select");
                    setProgress({ status: "idle", progress: 0, error: null });
                  }}
                >
                  &larr; Cancel & Back
                </button>
                {progress.error && (
                  <button
                    className="wizard-btn primary"
                    onClick={setupMode === "auto" ? runAutoSetup : () => runManualStep(manualActiveStep)}
                  >
                    <RotateCcw size={14} /> Retry Step
                  </button>
                )}
              </div>
            </div>

            {/* Right side: Interactive Arcade Console */}
            <div className="game-arcade">
              <div className="arcade-tab-header">
                <button
                  className={`arcade-tab-btn ${arcadeTab === "trivia" ? "active" : ""}`}
                  onClick={() => setArcadeTab("trivia")}
                >
                  <HelpCircle size={13} />
                  <span>AI Trivia</span>
                </button>
                <button
                  className={`arcade-tab-btn ${arcadeTab === "snake" ? "active" : ""}`}
                  onClick={() => setArcadeTab("snake")}
                >
                  <Gamepad2 size={13} />
                  <span>Neon Snake</span>
                </button>
                <button
                  className={`arcade-tab-btn ${arcadeTab === "facts" ? "active" : ""}`}
                  onClick={() => setArcadeTab("facts")}
                >
                  <Lightbulb size={13} />
                  <span>Fun Facts</span>
                </button>
              </div>

              <div className="arcade-body-container">
                {arcadeTab === "facts" && (
                  <div className="facts-card-container fade-in">
                    <div className="facts-display">
                      <div className="fact-badge">
                        {(() => {
                          const IconComp = FUN_FACTS[factIndex].icon;
                          return <IconComp size={16} className="text-cyan animate-pulse" />;
                        })()}
                        <span>AI Facts Desk</span>
                      </div>
                      <h3 className="fact-title">{FUN_FACTS[factIndex].title}</h3>
                      <p className="fact-content">{FUN_FACTS[factIndex].content}</p>
                    </div>
                    <div className="fact-controls">
                      <button className="fact-nav-btn" onClick={prevFact}>
                        &larr; Prev
                      </button>
                      <span className="fact-indicator">
                        {factIndex + 1} / {FUN_FACTS.length}
                      </span>
                      <button className="fact-nav-btn" onClick={nextFact}>
                        Next &rarr;
                      </button>
                    </div>
                  </div>
                )}

                {arcadeTab === "trivia" && (
                  <div className="trivia-card-container fade-in">
                    {triviaState === "question" && (
                      <div className="trivia-question-view">
                        <div className="trivia-quiz-header">
                          <Trophy size={14} className="text-cyan animate-bounce" />
                          <span>Question {triviaIndex + 1} of {TRIVIA_QUESTIONS.length}</span>
                        </div>
                        <h3 className="trivia-question">{currentTrivia.question}</h3>
                        <div className="trivia-options-grid">
                          {currentTrivia.options.map((opt, oIdx) => (
                            <button
                              key={oIdx}
                              className="trivia-option-btn"
                              onClick={() => handleAnswerSelect(oIdx)}
                            >
                              {opt}
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {triviaState === "answered" && (
                      <div className="trivia-result-view">
                        <div className="trivia-feedback-box">
                          {selectedOption === currentTrivia.answerIndex ? (
                            <div className="feedback-badge correct">
                              <CheckCircle2 size={16} />
                              <span>Correct! +1 Point</span>
                            </div>
                          ) : (
                            <div className="feedback-badge incorrect">
                              <AlertCircle size={16} />
                              <span>Not Quite!</span>
                            </div>
                          )}
                          <h3 className="trivia-question mt-2">{currentTrivia.question}</h3>
                          <div className="feedback-fact-card">
                            <p className="text-xs font-semibold text-cyan">💡 Did you know?</p>
                            <p className="text-xs mt-1 text-muted">{currentTrivia.fact}</p>
                          </div>
                        </div>
                        <button className="trivia-next-btn" onClick={handleNextTrivia}>
                          Next Question <ChevronRight size={14} />
                        </button>
                      </div>
                    )}

                    {triviaState === "complete" && (
                      <div className="trivia-score-view text-center">
                        <Trophy size={38} className="text-cyan mx-auto animate-pulse mb-2" />
                        <h3>Trivia Complete!</h3>
                        <p className="text-sm mt-1">
                          You scored <strong>{triviaScore}</strong> out of <strong>{TRIVIA_QUESTIONS.length}</strong>!
                        </p>
                        <p className="text-xs text-muted mt-2">
                          {triviaScore === TRIVIA_QUESTIONS.length
                            ? "Absolute genius! You're ready to command Mimir. 🌟"
                            : "Great job! Ready to tackle local AI tasks."}
                        </p>
                        <button className="trivia-restart-btn" onClick={restartTrivia}>
                          Play Again
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {arcadeTab === "snake" && (
                  <div className="snake-game-container">
                    <div className="arcade-header">
                      <div className="arcade-title">
                        <span>Arcade Score: {score}</span>
                      </div>
                      <div className="score-board">
                        <span className="high-score text-cyan font-bold">High: {highScore}</span>
                      </div>
                    </div>

                    <div className="canvas-wrapper">
                      <canvas ref={canvasRef} width={400} height={320} className="arcade-canvas" />

                      {gameState === "idle" && (
                        <div className="arcade-overlay">
                          <Gamepad2 size={36} className="text-cyan mb-2 animate-bounce" />
                          <h3>Neon Snake</h3>
                          <p className="text-muted text-xxs mb-4 px-6 text-center">
                            Grow the neon cyan snake. Don't crash into walls or yourself!
                          </p>
                          <button className="arcade-btn" onClick={startSnakeGame}>
                            <Play size={11} fill="currentColor" className="mr-1" /> Play Game
                          </button>
                        </div>
                      )}

                      {gameState === "gameover" && (
                        <div className="arcade-overlay game-over">
                          <h2 className="text-red font-bold text-lg mb-1">GAME OVER</h2>
                          <p className="text-muted text-xs mb-3">Score: {score}</p>
                          <button className="arcade-btn restart" onClick={startSnakeGame}>
                            <RotateCcw size={12} className="mr-1" /> Play Again
                          </button>
                        </div>
                      )}
                    </div>

                    <div className="arcade-controls">
                      <div className="controls-row">
                        <button
                          className="control-btn up"
                          onClick={() => {
                            if (gameState === "playing" && direction.current.y === 0)
                              nextDirection.current = { x: 0, y: -1 };
                          }}
                        >
                          &uarr;
                        </button>
                      </div>
                      <div className="controls-row">
                        <button
                          className="control-btn left"
                          onClick={() => {
                            if (gameState === "playing" && direction.current.x === 0)
                              nextDirection.current = { x: -1, y: 0 };
                          }}
                        >
                          &larr;
                        </button>
                        <button
                          className="control-btn down"
                          onClick={() => {
                            if (gameState === "playing" && direction.current.y === 0)
                              nextDirection.current = { x: 0, y: 1 };
                          }}
                        >
                          &darr;
                        </button>
                        <button
                          className="control-btn right"
                          onClick={() => {
                            if (gameState === "playing" && direction.current.x === 0)
                              nextDirection.current = { x: 1, y: 0 };
                          }}
                        >
                          &rarr;
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {step === "success" && (
          <div className="onboarding-slide fade-in text-center max-w-xl mx-auto">
            <div className="wizard-icon-wrapper success mx-auto flex items-center justify-center">
              <CheckCircle2 size={44} className="text-emerald" />
            </div>
            <h1 className="wizard-title text-glow">Intelligence Active! 🎉</h1>
            <p className="wizard-desc">
              All systems are online and running completely locally on your hardware. Your files, embeddings database, and memory are stored 100% private.
            </p>
            <div className="success-stats">
              <div className="stat-badge">
                <Cpu size={14} className="text-cyan animate-pulse" />
                <span>Local Ollama Daemon Online</span>
              </div>
              <div className="stat-badge">
                <Sparkles size={14} className="text-cyan animate-pulse" />
                <span>llama3.2:1b Ready</span>
              </div>
            </div>
            <button className="wizard-btn primary launch" onClick={onComplete}>
              Launch Mimir
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
