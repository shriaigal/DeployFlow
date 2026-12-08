import { useEffect, useState, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Code,
  Key,
  Rocket,
  Terminal,
  ChevronDown,
} from "lucide-react";
import type { FileNode, SearchResult, WorkspaceProject } from "../../types";
import { workspaceApi, deploymentsApi } from "../../services/endpoints";
import ProjectExplorer from "../../components/development/ProjectExplorer";
import CodeEditor, { OpenTab } from "../../components/development/CodeEditor";
import IntegratedTerminal from "../../components/development/IntegratedTerminal";
import EnvConfigModal from "../../components/development/EnvConfigModal";
import { cx } from "../../components/common/ui";

export default function DevelopmentPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialProjectId = searchParams.get("project_id") || "";

  const [projects, setProjects] = useState<WorkspaceProject[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>(initialProjectId);

  // Workspace tree
  const [tree, setTree] = useState<FileNode | null>(null);
  const [loadingTree, setLoadingTree] = useState(false);

  // Editor tabs
  const [openTabs, setOpenTabs] = useState<OpenTab[]>([]);
  const [activeTabPath, setActiveTabPath] = useState<string | null>(null);

  // Terminal state
  const [isTerminalOpen, setIsTerminalOpen] = useState(true);
  const [terminalHeight, setTerminalHeight] = useState(240);

  // Environment Modal
  const [isEnvModalOpen, setIsEnvModalOpen] = useState(false);

  // Active project
  const activeProject = projects.find((p) => p.id === selectedProjectId);

  // Load available workspaces
  const loadProjects = useCallback(async () => {
    try {
      const list = await workspaceApi.projects();
      setProjects(list);
      if (list.length > 0 && (!selectedProjectId || !list.some((p) => p.id === selectedProjectId))) {
        const targetId = initialProjectId && list.some((p) => p.id === initialProjectId) ? initialProjectId : list[0].id;
        setSelectedProjectId(targetId);
      }
    } catch (err) {
      console.error("Failed to load workspace projects:", err);
    }
  }, [initialProjectId, selectedProjectId]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  // Load tree when selected project changes
  const loadTree = useCallback(async () => {
    if (!selectedProjectId) return;
    setLoadingTree(true);
    try {
      const data = await workspaceApi.tree(selectedProjectId);
      setTree(data.tree);
    } catch (err) {
      console.error("Failed to load project tree:", err);
      setTree(null);
    } finally {
      setLoadingTree(false);
    }
  }, [selectedProjectId]);

  useEffect(() => {
    if (selectedProjectId) {
      setSearchParams({ project_id: selectedProjectId });
      setOpenTabs([]);
      setActiveTabPath(null);
      loadTree();
    }
  }, [selectedProjectId, loadTree, setSearchParams]);

  // Handle open file in editor
  const handleSelectFile = async (path: string, _line?: number) => {
    if (!selectedProjectId) return;

    // Check if tab already exists
    const existing = openTabs.find((t) => t.path === path);
    if (existing) {
      setActiveTabPath(path);
      return;
    }

    try {
      const fileData = await workspaceApi.file(selectedProjectId, path);
      const newTab: OpenTab = {
        path: fileData.path,
        name: fileData.name,
        content: fileData.content || "",
        savedContent: fileData.content || "",
        mtime: fileData.mtime,
        hash: fileData.hash,
        isDirty: false,
        isBinary: fileData.is_binary,
      };
      setOpenTabs((prev) => [...prev, newTab]);
      setActiveTabPath(path);
    } catch (err: any) {
      alert(`Could not open file: ${err?.message || "File error"}`);
    }
  };

  const handleCloseTab = (path: string) => {
    const remaining = openTabs.filter((t) => t.path !== path);
    setOpenTabs(remaining);
    if (activeTabPath === path) {
      setActiveTabPath(remaining.length > 0 ? remaining[remaining.length - 1].path : null);
    }
  };

  const handleCloseAllTabs = () => {
    setOpenTabs([]);
    setActiveTabPath(null);
  };

  const handleContentChange = (path: string, newContent: string) => {
    setOpenTabs((prev) =>
      prev.map((tab) => {
        if (tab.path === path) {
          const isDirty = newContent !== tab.savedContent;
          return { ...tab, content: newContent, isDirty };
        }
        return tab;
      })
    );
  };

  const handleSaveFile = async (path: string, content: string, lastMtime?: number, force = false) => {
    if (!selectedProjectId) throw new Error("No project selected");
    const result = await workspaceApi.saveFile(selectedProjectId, {
      path,
      content,
      last_known_mtime: lastMtime,
      force,
    });

    if (result.success) {
      setOpenTabs((prev) =>
        prev.map((tab) => {
          if (tab.path === path) {
            return {
              ...tab,
              savedContent: content,
              mtime: result.mtime || Date.now() / 1000,
              isDirty: false,
            };
          }
          return tab;
        })
      );
    }
    return result;
  };

  const handleReloadFile = async (path: string) => {
    if (!selectedProjectId) return;
    try {
      const fileData = await workspaceApi.file(selectedProjectId, path);
      setOpenTabs((prev) =>
        prev.map((tab) => {
          if (tab.path === path) {
            return {
              ...tab,
              content: fileData.content || "",
              savedContent: fileData.content || "",
              mtime: fileData.mtime,
              hash: fileData.hash,
              isDirty: false,
              isBinary: fileData.is_binary,
            };
          }
          return tab;
        })
      );
    } catch (err: any) {
      console.error("Failed to reload file from disk:", err);
    }
  };

  const handleCreateFile = async (parentPath: string, fileName: string) => {
    if (!selectedProjectId) return;
    const relPath = parentPath ? `${parentPath}/${fileName}` : fileName;
    await workspaceApi.createFile(selectedProjectId, { path: relPath });
    await loadTree();
    await handleSelectFile(relPath);
  };

  const handleCreateDirectory = async (parentPath: string, folderName: string) => {
    if (!selectedProjectId) return;
    const relPath = parentPath ? `${parentPath}/${folderName}` : folderName;
    await workspaceApi.createDirectory(selectedProjectId, { path: relPath });
    await loadTree();
  };

  const handleRenameItem = async (oldPath: string, newPath: string) => {
    if (!selectedProjectId) return;
    await workspaceApi.rename(selectedProjectId, { old_path: oldPath, new_path: newPath });
    // Update any open tab matching oldPath
    setOpenTabs((prev) =>
      prev.map((tab) => {
        if (tab.path === oldPath) {
          const parts = newPath.split("/");
          return { ...tab, path: newPath, name: parts[parts.length - 1] };
        }
        return tab;
      })
    );
    if (activeTabPath === oldPath) {
      setActiveTabPath(newPath);
    }
    await loadTree();
  };

  const handleDeleteItem = async (path: string) => {
    if (!selectedProjectId) return;
    await workspaceApi.deleteItem(selectedProjectId, path);
    // Close tab if opened
    handleCloseTab(path);
    await loadTree();
  };

  const handleSearch = async (query: string, type: "name" | "content" | "all"): Promise<SearchResult[]> => {
    if (!selectedProjectId) return [];
    const res = await workspaceApi.search(selectedProjectId, query, type);
    return res.results || [];
  };

  const handleTriggerDeploy = async () => {
    if (!selectedProjectId) return;
    try {
      const dep = await deploymentsApi.create(selectedProjectId);
      window.location.href = `/deployments/${dep.id}`;
    } catch (err: any) {
      alert(`Deployment trigger failed: ${err?.message || "Error"}`);
    }
  };

  return (
    <div className="-m-4 sm:-m-6 flex flex-col h-[calc(100vh-4rem)] overflow-hidden bg-slate-100 dark:bg-slate-950">
      {/* Top Workspace Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2 bg-white dark:bg-slate-900 border-b border-slate-200 dark:border-slate-800 z-10">
        {/* Project Selector */}
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-800 dark:text-slate-100">
            <Code className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
            <span className="hidden sm:inline">Development Environment</span>
          </div>

          <div className="relative">
            <select
              value={selectedProjectId}
              onChange={(e) => setSelectedProjectId(e.target.value)}
              className="pl-3 pr-8 py-1.5 text-xs font-semibold rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-indigo-500 cursor-pointer appearance-none"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  📁 {p.name} ({p.detected_framework || p.detected_language || p.environment})
                </option>
              ))}
            </select>
            <ChevronDown className="absolute right-2.5 top-2.5 h-3.5 w-3.5 text-slate-400 pointer-events-none" />
          </div>

          {activeProject?.workspace_path && (
            <span className="hidden md:inline-block text-[11px] font-mono text-slate-500 dark:text-slate-400 truncate max-w-[280px]">
              {activeProject.workspace_path}
            </span>
          )}
        </div>

        {/* Quick Actions */}
        <div className="flex items-center gap-2">
          {/* Environment Config button */}
          <button
            type="button"
            className="btn-secondary text-xs flex items-center gap-1.5 py-1.5"
            onClick={() => setIsEnvModalOpen(true)}
            title="Configure centralized environment variables (.env)"
          >
            <Key className="h-3.5 w-3.5 text-amber-500" />
            <span>Environment Config</span>
          </button>

          {/* Toggle Terminal button */}
          <button
            type="button"
            className={cx(
              "btn-secondary text-xs flex items-center gap-1.5 py-1.5",
              isTerminalOpen && "bg-slate-200 dark:bg-slate-800"
            )}
            onClick={() => setIsTerminalOpen((o) => !o)}
            title="Toggle integrated terminal"
          >
            <Terminal className="h-3.5 w-3.5 text-indigo-500" />
            <span className="hidden sm:inline">Terminal</span>
          </button>

          {/* Deploy / Run project button */}
          <button
            type="button"
            className="btn-primary text-xs flex items-center gap-1.5 py-1.5"
            onClick={handleTriggerDeploy}
            title="Deploy this project"
          >
            <Rocket className="h-3.5 w-3.5" />
            <span>Deploy</span>
          </button>
        </div>
      </div>

      {/* Main Workspace Layout (Explorer + Editor + Terminal) */}
      <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
        {/* Upper Workspace: Explorer & Editor */}
        <div className="flex-1 flex min-h-0 overflow-hidden">
          {/* Left Panel: Project Explorer */}
          <div className="w-64 sm:w-72 shrink-0 h-full overflow-hidden">
            <ProjectExplorer
              tree={tree}
              loading={loadingTree}
              selectedPath={activeTabPath}
              onSelectFile={handleSelectFile}
              onRefresh={loadTree}
              onCreateFile={handleCreateFile}
              onCreateDirectory={handleCreateDirectory}
              onRenameItem={handleRenameItem}
              onDeleteItem={handleDeleteItem}
              onSearch={handleSearch}
            />
          </div>

          {/* Right Panel: Code Editor */}
          <div className="flex-1 flex flex-col h-full min-w-0 overflow-hidden">
            <CodeEditor
              openTabs={openTabs}
              activeTabPath={activeTabPath}
              onSelectTab={setActiveTabPath}
              onCloseTab={handleCloseTab}
              onCloseAllTabs={handleCloseAllTabs}
              onContentChange={handleContentChange}
              onSaveFile={handleSaveFile}
              onReloadFile={handleReloadFile}
            />
          </div>
        </div>

        {/* Lower Workspace: Integrated Terminal */}
        {selectedProjectId && (
          <IntegratedTerminal
            projectId={selectedProjectId}
            projectName={activeProject?.name || "project"}
            isOpen={isTerminalOpen}
            onToggleOpen={() => setIsTerminalOpen((o) => !o)}
            height={terminalHeight}
            onHeightChange={setTerminalHeight}
          />
        )}
      </div>

      {/* Centralized Environment Configuration Modal */}
      {selectedProjectId && (
        <EnvConfigModal
          projectId={selectedProjectId}
          projectName={activeProject?.name || "project"}
          isOpen={isEnvModalOpen}
          onClose={() => setIsEnvModalOpen(false)}
        />
      )}
    </div>
  );
}
