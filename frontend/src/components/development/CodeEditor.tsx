import { useEffect, useRef, useState, useCallback } from "react";
import Editor, { OnMount } from "@monaco-editor/react";
import {
  AlertTriangle,
  Check,
  Code2,
  File as FileIcon,
  FileCode,
  FileJson,
  FileSpreadsheet,
  FileText,
  Loader2,
  RefreshCw,
  Save,
  WrapText,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type { SaveFileResult } from "../../types";
import { useTheme } from "../../context/ThemeContext";
import { cx } from "../common/ui";

export interface OpenTab {
  path: string;
  name: string;
  content: string;
  savedContent: string;
  mtime: number;
  hash: string;
  isDirty: boolean;
  isBinary?: boolean;
}

interface CodeEditorProps {
  openTabs: OpenTab[];
  activeTabPath: string | null;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onCloseAllTabs: () => void;
  onContentChange: (path: string, newContent: string) => void;
  onSaveFile: (path: string, content: string, lastMtime?: number, force?: boolean) => Promise<SaveFileResult>;
  onReloadFile: (path: string) => Promise<void>;
}

function detectLanguage(filename: string): string {
  const lower = filename.toLowerCase();
  const ext = lower.includes(".") ? lower.slice(lower.lastIndexOf(".")) : "";

  if (lower === "dockerfile" || ext === ".dockerfile") return "dockerfile";
  if (lower.startsWith(".env")) return "ini";
  if ([".js", ".jsx", ".mjs", ".cjs"].includes(ext)) return "javascript";
  if ([".ts", ".tsx"].includes(ext)) return "typescript";
  if ([".py", ".pyw"].includes(ext)) return "python";
  if ([".json", ".jsonc"].includes(ext)) return "json";
  if ([".html", ".htm"].includes(ext)) return "html";
  if ([".css", ".scss", ".sass", ".less"].includes(ext)) return "css";
  if ([".md", ".markdown"].includes(ext)) return "markdown";
  if ([".yml", ".yaml"].includes(ext)) return "yaml";
  if ([".sql"].includes(ext)) return "sql";
  if ([".sh", ".bash", ".zsh"].includes(ext)) return "shell";
  if ([".xml", ".svg"].includes(ext)) return "xml";
  return "plaintext";
}

function getTabIcon(name: string) {
  const lang = detectLanguage(name);
  if (lang === "python") return <FileCode className="h-3.5 w-3.5 text-blue-500 shrink-0" />;
  if (lang === "typescript" || lang === "javascript") return <Code2 className="h-3.5 w-3.5 text-yellow-500 shrink-0" />;
  if (lang === "json" || lang === "yaml") return <FileJson className="h-3.5 w-3.5 text-emerald-500 shrink-0" />;
  if (lang === "html" || lang === "css") return <FileCode className="h-3.5 w-3.5 text-pink-500 shrink-0" />;
  if (lang === "sql") return <FileSpreadsheet className="h-3.5 w-3.5 text-purple-500 shrink-0" />;
  return <FileText className="h-3.5 w-3.5 text-slate-400 shrink-0" />;
}

export default function CodeEditor({
  openTabs,
  activeTabPath,
  onSelectTab,
  onCloseTab,
  onCloseAllTabs,
  onContentChange,
  onSaveFile,
  onReloadFile,
}: CodeEditorProps) {
  const { theme } = useTheme();
  const editorRef = useRef<any>(null);
  const saveTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved" | "error" | "conflict">("idle");
  const [conflictData, setConflictData] = useState<{ path: string; diskContent: string } | null>(null);
  const [wordWrap, setWordWrap] = useState<"on" | "off">("on");
  const [fontSize, setFontSize] = useState<number>(13);

  const activeTab = openTabs.find((t) => t.path === activeTabPath);

  const triggerSave = useCallback(
    async (tab: OpenTab, force = false) => {
      if (!tab.isDirty && !force) return;
      setSaveStatus("saving");
      try {
        const result = await onSaveFile(tab.path, tab.content, tab.mtime, force);
        if (result.conflict) {
          setSaveStatus("conflict");
          setConflictData({ path: tab.path, diskContent: result.disk_content || "" });
        } else if (result.success) {
          setSaveStatus("saved");
          setConflictData(null);
          setTimeout(() => {
            setSaveStatus((s) => (s === "saved" ? "idle" : s));
          }, 2500);
        } else {
          setSaveStatus("error");
        }
      } catch (err) {
        setSaveStatus("error");
      }
    },
    [onSaveFile]
  );

  // Auto-save debounce effect
  useEffect(() => {
    if (!activeTab || !activeTab.isDirty) return;

    if (saveTimeoutRef.current) {
      clearTimeout(saveTimeoutRef.current);
    }

    setSaveStatus("idle");
    saveTimeoutRef.current = setTimeout(() => {
      triggerSave(activeTab);
    }, 1500);

    return () => {
      if (saveTimeoutRef.current) clearTimeout(saveTimeoutRef.current);
    };
  }, [activeTab?.content, activeTab?.path, activeTab?.isDirty, triggerSave]);

  // Handle Ctrl+S / Cmd+S shortcut
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") {
        e.preventDefault();
        if (activeTab) {
          if (saveTimeoutRef.current) clearTimeout(saveTimeoutRef.current);
          triggerSave(activeTab);
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [activeTab, triggerSave]);

  const handleEditorMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;

    // Register Ctrl+S inside Monaco
    editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
      if (activeTab) {
        triggerSave(activeTab);
      }
    });
  };

  const handleReloadConflict = async () => {
    if (!conflictData) return;
    await onReloadFile(conflictData.path);
    setConflictData(null);
    setSaveStatus("idle");
  };

  const handleForceOverwrite = async () => {
    if (!conflictData || !activeTab) return;
    await triggerSave(activeTab, true);
    setConflictData(null);
  };

  if (openTabs.length === 0 || !activeTab) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center p-8 text-center bg-slate-100/50 dark:bg-slate-950/40 text-slate-400 select-none">
        <Code2 className="h-12 w-12 text-slate-300 dark:text-slate-700 mb-3" />
        <h3 className="text-sm font-medium text-slate-600 dark:text-slate-400 mb-1">
          No files open in editor
        </h3>
        <p className="text-xs text-slate-400 max-w-sm">
          Select a file from the Project Explorer on the left to view, edit, and auto-save code.
        </p>
        <div className="mt-4 flex items-center gap-3 text-[11px] text-slate-400">
          <span><kbd className="px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 font-mono">Ctrl + S</kbd> Save</span>
          <span><kbd className="px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 font-mono">Ctrl + F</kbd> Find</span>
          <span><kbd className="px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 font-mono">Ctrl + H</kbd> Replace</span>
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col h-full bg-white dark:bg-slate-900 overflow-hidden">
      {/* Tabs Header Bar */}
      <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/90 overflow-x-auto">
        <div className="flex items-center space-x-0.5 px-1 py-0.5 overflow-x-auto scrollbar-thin">
          {openTabs.map((tab) => {
            const isActive = tab.path === activeTabPath;
            return (
              <div
                key={tab.path}
                className={cx(
                  "group flex items-center gap-1.5 px-3 py-1.5 rounded-t text-xs font-mono select-none cursor-pointer border-t-2 transition-colors",
                  isActive
                    ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 border-indigo-600 font-medium shadow-sm"
                    : "text-slate-500 hover:bg-slate-200/60 dark:hover:bg-slate-800 border-transparent hover:text-slate-800 dark:hover:text-slate-200"
                )}
                onClick={() => onSelectTab(tab.path)}
              >
                {getTabIcon(tab.name)}
                <span className="truncate max-w-[140px]">{tab.name}</span>

                {/* Dirty indicator dot */}
                {tab.isDirty && (
                  <span className="h-1.5 w-1.5 rounded-full bg-amber-500 shrink-0" title="Unsaved changes" />
                )}

                {/* Close button */}
                <button
                  type="button"
                  title="Close file tab"
                  className="p-0.5 rounded-full text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700 hover:text-slate-800 dark:hover:text-slate-100"
                  onClick={(e) => {
                    e.stopPropagation();
                    onCloseTab(tab.path);
                  }}
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            );
          })}
        </div>

        {/* Editor Tool Actions & Auto-Save Badge */}
        <div className="flex items-center gap-2 px-3 py-1 shrink-0 text-xs">
          {/* Status badge */}
          {saveStatus === "saving" && (
            <span className="flex items-center gap-1 text-[11px] text-amber-500 font-medium">
              <Loader2 className="h-3 w-3 animate-spin" /> Saving...
            </span>
          )}
          {saveStatus === "saved" && (
            <span className="flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">
              <Check className="h-3 w-3" /> Saved
            </span>
          )}
          {activeTab.isDirty && saveStatus === "idle" && (
            <span className="flex items-center gap-1 text-[11px] text-amber-600 dark:text-amber-400">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-500" /> Unsaved changes
            </span>
          )}
          {saveStatus === "error" && (
            <span className="flex items-center gap-1 text-[11px] text-red-500 font-medium">
              <AlertTriangle className="h-3 w-3" /> Save failed
            </span>
          )}

          {/* Manual Save button */}
          <button
            type="button"
            title="Manual Save (Ctrl+S)"
            className={cx(
              "p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800 hover:text-slate-800 dark:hover:text-slate-200",
              activeTab.isDirty ? "text-indigo-600 dark:text-indigo-400 font-semibold" : ""
            )}
            onClick={() => triggerSave(activeTab)}
          >
            <Save className="h-3.5 w-3.5" />
          </button>

          {/* Word wrap toggle */}
          <button
            type="button"
            title={`Toggle word wrap (currently ${wordWrap})`}
            className={cx(
              "p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800 hover:text-slate-800 dark:hover:text-slate-200",
              wordWrap === "on" ? "text-indigo-600 dark:text-indigo-400" : ""
            )}
            onClick={() => setWordWrap((w) => (w === "on" ? "off" : "on"))}
          >
            <WrapText className="h-3.5 w-3.5" />
          </button>

          {/* Zoom controls */}
          <div className="flex items-center gap-0.5 border-l border-slate-200 dark:border-slate-800 pl-2">
            <button
              type="button"
              title="Decrease font size"
              className="p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800"
              onClick={() => setFontSize((s) => Math.max(10, s - 1))}
            >
              <ZoomOut className="h-3.5 w-3.5" />
            </button>
            <span className="text-[10px] text-slate-400 font-mono w-4 text-center">{fontSize}</span>
            <button
              type="button"
              title="Increase font size"
              className="p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800"
              onClick={() => setFontSize((s) => Math.min(24, s + 1))}
            >
              <ZoomIn className="h-3.5 w-3.5" />
            </button>
          </div>

          {/* Close all tabs */}
          {openTabs.length > 1 && (
            <button
              type="button"
              className="text-[10px] text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 border-l border-slate-200 dark:border-slate-800 pl-2"
              onClick={onCloseAllTabs}
            >
              Close All
            </button>
          )}
        </div>
      </div>

      {/* Breadcrumb Path Bar */}
      <div className="flex items-center justify-between px-3 py-1 text-[11px] font-mono text-slate-500 dark:text-slate-400 bg-slate-50/70 dark:bg-slate-900/50 border-b border-slate-200 dark:border-slate-800">
        <span className="truncate">{activeTab.path}</span>
        <span className="text-[10px] text-slate-400 uppercase tracking-wider">
          {detectLanguage(activeTab.name)}
        </span>
      </div>

      {/* External conflict alert banner */}
      {saveStatus === "conflict" && conflictData && (
        <div className="flex items-center justify-between bg-amber-50 dark:bg-amber-950/60 border-b border-amber-200 dark:border-amber-800 px-3 py-1.5 text-xs text-amber-800 dark:text-amber-200">
          <div className="flex items-center gap-1.5">
            <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0" />
            <span>
              This file was modified on disk outside the editor. Overwrite or reload external version?
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="px-2 py-0.5 rounded bg-amber-200 dark:bg-amber-800 hover:bg-amber-300 text-amber-900 dark:text-amber-100 font-medium text-[11px]"
              onClick={handleReloadConflict}
            >
              <RefreshCw className="h-3 w-3 inline mr-1" /> Reload from disk
            </button>
            <button
              type="button"
              className="px-2 py-0.5 rounded bg-red-600 hover:bg-red-700 text-white font-medium text-[11px]"
              onClick={handleForceOverwrite}
            >
              Overwrite disk
            </button>
          </div>
        </div>
      )}

      {/* Monaco Editor Container */}
      <div className="flex-1 relative">
        {activeTab.isBinary ? (
          <div className="h-full flex flex-col items-center justify-center p-6 text-center text-slate-400">
            <FileIcon className="h-10 w-10 mb-2 text-slate-300 dark:text-slate-600" />
            <p className="text-xs">Binary file cannot be displayed in text editor.</p>
          </div>
        ) : (
          <Editor
            height="100%"
            path={activeTab.path}
            language={detectLanguage(activeTab.name)}
            value={activeTab.content}
            theme={theme === "dark" ? "vs-dark" : "light"}
            onChange={(val) => onContentChange(activeTab.path, val || "")}
            onMount={handleEditorMount}
            options={{
              fontSize: fontSize,
              lineNumbers: "on",
              wordWrap: wordWrap,
              minimap: { enabled: true },
              automaticLayout: true,
              tabSize: 2,
              folding: true,
              bracketPairColorization: { enabled: true },
              scrollBeyondLastLine: false,
              renderWhitespace: "selection",
              smoothScrolling: true,
            }}
          />
        )}
      </div>
    </div>
  );
}
