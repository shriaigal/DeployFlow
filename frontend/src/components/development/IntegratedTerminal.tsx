import React, { useEffect, useRef, useState, useCallback } from "react";
import { Terminal } from "@xterm/xterm";
import { FitAddon } from "@xterm/addon-fit";
import "@xterm/xterm/css/xterm.css";
import {
  ChevronDown,
  ChevronUp,
  Maximize2,
  Minimize2,
  Octagon,
  Plus,
  RefreshCw,
  Terminal as TerminalIcon,
  Trash2,
  X,
} from "lucide-react";
import { terminalApi } from "../../services/endpoints";
import { tokenStore, refreshAccessToken } from "../../services/api";
import { useTheme } from "../../context/ThemeContext";
import { cx } from "../common/ui";

export interface TerminalTab {
  id: string;
  session_id: string;
  title: string;
  project_name: string;
  workspace: string;
}

interface IntegratedTerminalProps {
  projectId: string;
  projectName: string;
  isOpen: boolean;
  onToggleOpen: () => void;
  height: number;
  onHeightChange?: (newHeight: number) => void;
}

export default function IntegratedTerminal({
  projectId,
  projectName,
  isOpen,
  onToggleOpen,
  height,
}: IntegratedTerminalProps) {
  const { theme } = useTheme();
  const [tabs, setTabs] = useState<TerminalTab[]>([]);
  const [activeTabId, setActiveTabId] = useState<string | null>(null);
  const [isMaximized, setIsMaximized] = useState(false);
  const [isCreating, setIsCreating] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);
  const instancesRef = useRef<
    Record<
      string,
      {
        term: Terminal;
        fitAddon: FitAddon;
        socket: WebSocket | null;
        domElement: HTMLDivElement;
      }
    >
  >({});

  const activeTab = tabs.find((t) => t.id === activeTabId);

  // Helper to parse JWT payload and check if token is expired (or about to expire)
  const isTokenExpired = (jwtToken: string | null): boolean => {
    if (!jwtToken) return true;
    try {
      const parts = jwtToken.split(".");
      if (parts.length !== 3) return true;
      const payload = JSON.parse(atob(parts[1].replace(/-/g, "+").replace(/_/g, "/")));
      return typeof payload.exp === "number" && payload.exp * 1000 <= Date.now() + 15000;
    } catch {
      return true;
    }
  };

  // Helper to get raw JWT access token + refresh token, ensuring a non-expired token
  const getTokens = async (): Promise<{ access: string; refresh: string }> => {
    let access = tokenStore.access();
    const refresh = tokenStore.refresh() || "";
    if ((!access || isTokenExpired(access)) && refresh) {
      try {
        access = await refreshAccessToken();
      } catch (err) {
        console.warn("Failed to refresh access token for terminal:", err);
      }
    }
    return { access: access || "", refresh };
  };

  // Create a new terminal session
  const createNewTerminal = useCallback(async () => {
    if (!projectId || isCreating) return;
    setIsCreating(true);
    try {
      const session = await terminalApi.createSession(projectId);
      const newTab: TerminalTab = {
        id: session.session_id,
        session_id: session.session_id,
        title: `Terminal ${tabs.length + 1}`,
        project_name: session.project_name || projectName,
        workspace: session.workspace,
      };
      setTabs((prev) => [...prev, newTab]);
      setActiveTabId(newTab.id);
    } catch (err: any) {
      console.error("Failed to create terminal session:", err);
    } finally {
      setIsCreating(false);
    }
  }, [projectId, projectName, tabs.length, isCreating]);

  // Initial terminal creation if none open
  useEffect(() => {
    if (isOpen && tabs.length === 0 && projectId) {
      createNewTerminal();
    }
  }, [isOpen, tabs.length, projectId, createNewTerminal]);

  // Attach and mount active terminal
  useEffect(() => {
    if (!isOpen || !activeTabId || !containerRef.current) return;

    const currentTab = tabs.find((t) => t.id === activeTabId);
    if (!currentTab) return;

    let instance = instancesRef.current[activeTabId];

    if (!instance) {
      // Create xterm.js instance
      const isDark = theme === "dark";
      const term = new Terminal({
        cursorBlink: true,
        fontSize: 12,
        fontFamily: 'Menlo, Monaco, "Courier New", monospace',
        theme: isDark
          ? {
              background: "#0f172a", // slate-900
              foreground: "#f8fafc", // slate-50
              cursor: "#38bdf8",
              selectionBackground: "#334155",
            }
          : {
              background: "#f8fafc",
              foreground: "#0f172a",
              cursor: "#0284c7",
              selectionBackground: "#cbd5e1",
            },
        convertEol: true,
      });

      const fitAddon = new FitAddon();
      term.loadAddon(fitAddon);

      // Dedicated child DOM wrapper for this tab
      const domElement = document.createElement("div");
      domElement.style.width = "100%";
      domElement.style.height = "100%";
      containerRef.current.appendChild(domElement);

      term.open(domElement);
      try {
        fitAddon.fit();
      } catch {}

      instance = {
        term,
        fitAddon,
        socket: null,
        domElement,
      };
      instancesRef.current[activeTabId] = instance;

      // Establish WebSocket connection with verified JWT token & refresh token
      (async () => {
        const { access, refresh } = await getTokens();
        const wsProtocol = window.location.protocol === "https:" ? "wss:" : "ws:";
        const wsHost = window.location.host;
        let wsUrl = `${wsProtocol}//${wsHost}/api/v1/terminal/ws/${currentTab.session_id}?token=${encodeURIComponent(
          access
        )}`;
        if (refresh) {
          wsUrl += `&refresh_token=${encodeURIComponent(refresh)}`;
        }

        const socket = new WebSocket(wsUrl);
        if (instancesRef.current[activeTabId]) {
          instancesRef.current[activeTabId].socket = socket;
        }

        socket.onopen = () => {
          try {
            socket.send(
              JSON.stringify({
                type: "auth",
                token: access,
                refresh_token: refresh,
              })
            );
            fitAddon.fit();
            socket.send(
              JSON.stringify({
                type: "resize",
                cols: term.cols,
                rows: term.rows,
              })
            );
          } catch {}
        };

        socket.onmessage = (event) => {
          if (typeof event.data === "string") {
            term.write(event.data);
          }
        };

        socket.onclose = () => {
          term.write("\r\n\x1b[33m[Session disconnected]\x1b[0m\r\n");
        };

        term.onData((data) => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(data);
          }
        });

        term.onResize(({ cols, rows }) => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "resize", cols, rows }));
          }
        });
      })();
    }

    // Show only active tab element, hide others
    Object.entries(instancesRef.current).forEach(([tabId, inst]) => {
      inst.domElement.style.display = tabId === activeTabId ? "block" : "none";
      if (tabId === activeTabId) {
        setTimeout(() => {
          try {
            inst.fitAddon.fit();
            inst.term.focus();
          } catch {}
        }, 50);
      }
    });
  }, [activeTabId, isOpen, tabs, theme]);

  // Window resize handler
  useEffect(() => {
    const handleResize = () => {
      if (activeTabId && instancesRef.current[activeTabId]) {
        try {
          instancesRef.current[activeTabId].fitAddon.fit();
        } catch {}
      }
    };
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, [activeTabId]);

  // Close tab and kill session
  const handleCloseTab = async (tabId: string, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    const inst = instancesRef.current[tabId];
    if (inst) {
      if (inst.socket && inst.socket.readyState === WebSocket.OPEN) {
        inst.socket.close();
      }
      inst.term.dispose();
      inst.domElement.remove();
      delete instancesRef.current[tabId];
    }

    try {
      await terminalApi.close(tabId);
    } catch {}

    const remaining = tabs.filter((t) => t.id !== tabId);
    setTabs(remaining);
    if (activeTabId === tabId) {
      setActiveTabId(remaining.length > 0 ? remaining[0].id : null);
    }
  };

  // Stop running process (SIGINT / Ctrl+C)
  const handleStopProcess = async () => {
    if (!activeTabId) return;
    const inst = instancesRef.current[activeTabId];
    if (inst?.socket && inst.socket.readyState === WebSocket.OPEN) {
      inst.socket.send(JSON.stringify({ type: "sigint" }));
    } else {
      try {
        await terminalApi.stop(activeTabId);
      } catch {}
    }
  };

  // Reconnect active terminal session
  const handleReconnect = () => {
    if (!activeTabId) return;
    const inst = instancesRef.current[activeTabId];
    if (inst) {
      try {
        if (inst.socket) {
          inst.socket.close();
        }
      } catch {}
      try {
        if (inst.domElement.parentNode) {
          inst.domElement.parentNode.removeChild(inst.domElement);
        }
      } catch {}
      try {
        inst.term.dispose();
      } catch {}
      delete instancesRef.current[activeTabId];
    }
    const currentId = activeTabId;
    setActiveTabId(null);
    setTimeout(() => {
      setActiveTabId(currentId);
    }, 60);
  };

  // Clear active terminal screen
  const handleClearTerminal = () => {
    if (!activeTabId) return;
    const inst = instancesRef.current[activeTabId];
    if (inst) {
      inst.term.clear();
      if (inst.socket && inst.socket.readyState === WebSocket.OPEN) {
        inst.socket.send("clear\n");
      }
    }
  };

  if (!isOpen) {
    return (
      <button
        type="button"
        title="Open Terminal"
        className="fixed bottom-3 right-4 z-20 flex items-center gap-2 px-3 py-1.5 rounded-full bg-slate-900 text-white dark:bg-indigo-600 shadow-lg hover:bg-slate-800 dark:hover:bg-indigo-700 text-xs font-mono transition-all"
        onClick={onToggleOpen}
      >
        <TerminalIcon className="h-4 w-4" />
        <span>Terminal ({tabs.length})</span>
        <ChevronUp className="h-3.5 w-3.5" />
      </button>
    );
  }

  const effectiveHeight = isMaximized ? "85vh" : `${height}px`;

  return (
    <div
      className="flex flex-col border-t border-slate-200 dark:border-slate-800 bg-slate-900 text-slate-100 z-10 transition-all duration-150 select-none"
      style={{ height: effectiveHeight }}
    >
      {/* Terminal Title & Tabs Bar */}
      <div className="flex items-center justify-between px-2 bg-slate-950 border-b border-slate-800 text-xs">
        <div className="flex items-center space-x-1 overflow-x-auto scrollbar-thin">
          <span className="flex items-center gap-1.5 px-2 py-1.5 text-slate-400 font-semibold tracking-wider uppercase text-[10px]">
            <TerminalIcon className="h-3.5 w-3.5 text-indigo-400" />
            Terminal
          </span>

          {tabs.map((tab) => {
            const isActive = tab.id === activeTabId;
            return (
              <div
                key={tab.id}
                className={cx(
                  "group flex items-center gap-1.5 px-3 py-1 rounded text-xs font-mono cursor-pointer transition-colors",
                  isActive
                    ? "bg-slate-800 text-slate-100 font-medium border-b-2 border-indigo-500"
                    : "text-slate-400 hover:bg-slate-800/50 hover:text-slate-200"
                )}
                onClick={() => setActiveTabId(tab.id)}
              >
                <span>{tab.title}</span>
                <button
                  type="button"
                  title="Close Terminal"
                  className="p-0.5 rounded-full text-slate-400 hover:text-white hover:bg-slate-700"
                  onClick={(e) => handleCloseTab(tab.id, e)}
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            );
          })}

          <button
            type="button"
            title="New Terminal"
            disabled={isCreating}
            className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
            onClick={createNewTerminal}
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* Action buttons */}
        <div className="flex items-center gap-1 shrink-0 py-1">
          {activeTab && (
            <span className="hidden sm:inline-block text-[11px] text-slate-400 font-mono mr-2 truncate max-w-[260px]">
              {activeTab.workspace}
            </span>
          )}

          <button
            type="button"
            title="Reconnect Terminal Session"
            className="flex items-center gap-1 px-2 py-0.5 rounded text-[11px] text-sky-400 hover:bg-sky-950/60 hover:text-sky-300 border border-sky-900/50"
            onClick={handleReconnect}
          >
            <RefreshCw className="h-3 w-3" /> Reconnect
          </button>

          <button
            type="button"
            title="Stop Running Process (SIGINT / Ctrl+C)"
            className="flex items-center gap-1 px-2 py-0.5 rounded text-[11px] text-red-400 hover:bg-red-950/60 hover:text-red-300 border border-red-900/50"
            onClick={handleStopProcess}
          >
            <Octagon className="h-3 w-3" /> Stop
          </button>

          <button
            type="button"
            title="Clear Terminal Output"
            className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800"
            onClick={handleClearTerminal}
          >
            <Trash2 className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            title={isMaximized ? "Restore Height" : "Maximize Terminal"}
            className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800"
            onClick={() => setIsMaximized((m) => !m)}
          >
            {isMaximized ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </button>

          <button
            type="button"
            title="Collapse Terminal"
            className="p-1 rounded text-slate-400 hover:text-white hover:bg-slate-800"
            onClick={onToggleOpen}
          >
            <ChevronDown className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Terminal Canvas Container */}
      <div
        ref={containerRef}
        className="flex-1 w-full p-2 bg-slate-900 overflow-hidden font-mono text-xs"
      />
    </div>
  );
}
