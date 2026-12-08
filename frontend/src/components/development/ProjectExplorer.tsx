import React, { useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  File,
  FileCode,
  FileJson,
  FileSpreadsheet,
  FileText,
  Folder,
  FolderOpen,
  FolderPlus,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Edit2,
  Copy,
  Check,
  X,
  Code2,
} from "lucide-react";
import type { FileNode, SearchResult } from "../../types";
import { cx } from "../common/ui";

interface ProjectExplorerProps {
  tree: FileNode | null;
  loading: boolean;
  selectedPath: string | null;
  onSelectFile: (path: string, line?: number) => void;
  onRefresh: () => void;
  onCreateFile: (parentPath: string, fileName: string) => Promise<void>;
  onCreateDirectory: (parentPath: string, folderName: string) => Promise<void>;
  onRenameItem: (oldPath: string, newPath: string) => Promise<void>;
  onDeleteItem: (path: string) => Promise<void>;
  onSearch: (query: string, type: "name" | "content" | "all") => Promise<SearchResult[]>;
}

function getFileIcon(extension: string, name: string) {
  const ext = extension.toLowerCase();
  const lowerName = name.toLowerCase();

  if (lowerName === "dockerfile" || ext === ".dockerfile") {
    return <FileCode className="h-4 w-4 text-cyan-500 shrink-0" />;
  }
  if (lowerName.startsWith(".env")) {
    return <FileText className="h-4 w-4 text-amber-500 shrink-0" />;
  }
  if ([".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte"].includes(ext)) {
    return <Code2 className="h-4 w-4 text-yellow-500 shrink-0" />;
  }
  if ([".py", ".pyw"].includes(ext)) {
    return <FileCode className="h-4 w-4 text-blue-500 shrink-0" />;
  }
  if ([".json", ".yaml", ".yml", ".toml", ".xml"].includes(ext)) {
    return <FileJson className="h-4 w-4 text-emerald-500 shrink-0" />;
  }
  if ([".md", ".txt", ".rst", ".doc"].includes(ext)) {
    return <FileText className="h-4 w-4 text-slate-400 shrink-0" />;
  }
  if ([".css", ".scss", ".sass", ".less"].includes(ext)) {
    return <FileCode className="h-4 w-4 text-pink-500 shrink-0" />;
  }
  if ([".html", ".htm"].includes(ext)) {
    return <FileCode className="h-4 w-4 text-orange-500 shrink-0" />;
  }
  if ([".sql", ".db"].includes(ext)) {
    return <FileSpreadsheet className="h-4 w-4 text-purple-500 shrink-0" />;
  }
  return <File className="h-4 w-4 text-slate-400 shrink-0" />;
}

export default function ProjectExplorer({
  tree,
  loading,
  selectedPath,
  onSelectFile,
  onRefresh,
  onCreateFile,
  onCreateDirectory,
  onRenameItem,
  onDeleteItem,
  onSearch,
}: ProjectExplorerProps) {
  const [expandedDirs, setExpandedDirs] = useState<Record<string, boolean>>({ "": true });
  const [searchQuery, setSearchQuery] = useState("");
  const [searchType, setSearchType] = useState<"all" | "name" | "content">("all");
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [hasSearched, setHasSearched] = useState(false);

  // Modals / Dialog state
  const [newItemModal, setNewItemModal] = useState<{ type: "file" | "folder"; parentPath: string } | null>(null);
  const [newItemName, setNewItemName] = useState("");
  const [renameModal, setRenameModal] = useState<{ path: string; oldName: string } | null>(null);
  const [renameNewName, setRenameNewName] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [copiedPath, setCopiedPath] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const toggleDir = (path: string) => {
    setExpandedDirs((prev) => ({ ...prev, [path]: !prev[path] }));
  };

  const handleCopyPath = (path: string, e: React.MouseEvent) => {
    e.stopPropagation();
    navigator.clipboard.writeText(path);
    setCopiedPath(path);
    setTimeout(() => setCopiedPath(null), 2000);
  };

  const handleSearchSubmit = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!searchQuery.trim()) {
      setSearchResults([]);
      setHasSearched(false);
      return;
    }
    setIsSearching(true);
    setHasSearched(true);
    try {
      const results = await onSearch(searchQuery.trim(), searchType);
      setSearchResults(results);
    } catch (err: any) {
      setErrorMsg(err?.message || "Search failed");
    } finally {
      setIsSearching(false);
    }
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newItemModal || !newItemName.trim()) return;
    setErrorMsg(null);
    try {
      if (newItemModal.type === "file") {
        await onCreateFile(newItemModal.parentPath, newItemName.trim());
      } else {
        await onCreateDirectory(newItemModal.parentPath, newItemName.trim());
      }
      setNewItemModal(null);
      setNewItemName("");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to create item");
    }
  };

  const handleRenameSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renameModal || !renameNewName.trim()) return;
    setErrorMsg(null);
    try {
      const parts = renameModal.path.split("/");
      parts.pop();
      const parent = parts.join("/");
      const newPath = parent ? `${parent}/${renameNewName.trim()}` : renameNewName.trim();
      await onRenameItem(renameModal.path, newPath);
      setRenameModal(null);
      setRenameNewName("");
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to rename");
    }
  };

  const handleDeleteSubmit = async () => {
    if (!deleteConfirm) return;
    setErrorMsg(null);
    try {
      await onDeleteItem(deleteConfirm);
      setDeleteConfirm(null);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to delete item");
    }
  };

  const renderTree = (node: FileNode, depth = 0) => {
    if (!node) return null;
    const isExpanded = !!expandedDirs[node.path];
    const isSelected = selectedPath === node.path;

    if (node.is_directory) {
      return (
        <div key={node.path || "root"}>
          {node.path !== "" && (
            <div
              className={cx(
                "group flex items-center gap-1.5 py-1 px-2 rounded cursor-pointer text-xs select-none hover:bg-slate-100 dark:hover:bg-slate-800/80 transition-colors",
                isSelected && "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300 font-medium"
              )}
              style={{ paddingLeft: `${Math.max(8, depth * 14)}px` }}
              onClick={() => toggleDir(node.path)}
            >
              {isExpanded ? (
                <ChevronDown className="h-3.5 w-3.5 text-slate-400 shrink-0" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5 text-slate-400 shrink-0" />
              )}
              {isExpanded ? (
                <FolderOpen className="h-4 w-4 text-amber-500 shrink-0" />
              ) : (
                <Folder className="h-4 w-4 text-amber-500 shrink-0" />
              )}
              <span className="truncate flex-1 text-slate-700 dark:text-slate-200">{node.name}</span>

              {/* Hover actions */}
              <div className="hidden group-hover:flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  title="New File in folder"
                  className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                  onClick={(e) => {
                    e.stopPropagation();
                    setNewItemModal({ type: "file", parentPath: node.path });
                    setNewItemName("");
                  }}
                >
                  <Plus className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  title="New Subfolder"
                  className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                  onClick={(e) => {
                    e.stopPropagation();
                    setNewItemModal({ type: "folder", parentPath: node.path });
                    setNewItemName("");
                  }}
                >
                  <FolderPlus className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  title="Rename folder"
                  className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                  onClick={(e) => {
                    e.stopPropagation();
                    setRenameModal({ path: node.path, oldName: node.name });
                    setRenameNewName(node.name);
                  }}
                >
                  <Edit2 className="h-3 w-3" />
                </button>
                <button
                  type="button"
                  title="Delete folder"
                  className="p-0.5 text-slate-400 hover:text-red-500"
                  onClick={(e) => {
                    e.stopPropagation();
                    setDeleteConfirm(node.path);
                  }}
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </div>
            </div>
          )}

          {(isExpanded || node.path === "") && node.children && (
            <div>
              {node.children.map((child) => renderTree(child, depth + (node.path === "" ? 0 : 1)))}
            </div>
          )}
        </div>
      );
    }

    return (
      <div
        key={node.path}
        className={cx(
          "group flex items-center gap-2 py-1 px-2 rounded cursor-pointer text-xs select-none hover:bg-slate-100 dark:hover:bg-slate-800/80 transition-colors",
          isSelected
            ? "bg-indigo-100/70 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300 font-medium border-l-2 border-indigo-600"
            : "text-slate-600 dark:text-slate-300"
        )}
        style={{ paddingLeft: `${Math.max(12, depth * 14 + 8)}px` }}
        onClick={() => onSelectFile(node.path)}
      >
        {getFileIcon(node.extension, node.name)}
        <span className="truncate flex-1">{node.name}</span>

        {/* File hover actions */}
        <div className="hidden group-hover:flex items-center gap-1 shrink-0">
          <button
            type="button"
            title="Copy path"
            className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
            onClick={(e) => handleCopyPath(node.path, e)}
          >
            {copiedPath === node.path ? <Check className="h-3 w-3 text-emerald-500" /> : <Copy className="h-3 w-3" />}
          </button>
          <button
            type="button"
            title="Rename file"
            className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
            onClick={(e) => {
              e.stopPropagation();
              setRenameModal({ path: node.path, oldName: node.name });
              setRenameNewName(node.name);
            }}
          >
            <Edit2 className="h-3 w-3" />
          </button>
          <button
            type="button"
            title="Delete file"
            className="p-0.5 text-slate-400 hover:text-red-500"
            onClick={(e) => {
              e.stopPropagation();
              setDeleteConfirm(node.path);
            }}
          >
            <Trash2 className="h-3 w-3" />
          </button>
        </div>
      </div>
    );
  };

  return (
    <div className="flex flex-col h-full bg-slate-50 dark:bg-slate-900/70 border-r border-slate-200 dark:border-slate-800">
      {/* Header bar */}
      <div className="flex items-center justify-between px-3 py-2 border-b border-slate-200 dark:border-slate-800">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Project Explorer
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            title="New File in root"
            className="p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-100"
            onClick={() => {
              setNewItemModal({ type: "file", parentPath: "" });
              setNewItemName("");
            }}
          >
            <Plus className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="New Folder in root"
            className="p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-100"
            onClick={() => {
              setNewItemModal({ type: "folder", parentPath: "" });
              setNewItemName("");
            }}
          >
            <FolderPlus className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            title="Refresh Explorer"
            className={cx(
              "p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-slate-100",
              loading && "animate-spin"
            )}
            onClick={onRefresh}
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Search Bar */}
      <div className="p-2 border-b border-slate-200 dark:border-slate-800 space-y-1.5">
        <form onSubmit={handleSearchSubmit} className="relative">
          <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            placeholder="Search files or code..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-8 pr-7 py-1 text-xs rounded bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 placeholder-slate-400 focus:outline-none focus:border-indigo-500"
          />
          {searchQuery && (
            <button
              type="button"
              className="absolute right-2 top-2 text-slate-400 hover:text-slate-600"
              onClick={() => {
                setSearchQuery("");
                setSearchResults([]);
                setHasSearched(false);
              }}
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </form>
        {searchQuery && (
          <div className="flex items-center gap-1 text-[11px] text-slate-500">
            <span>In:</span>
            <button
              type="button"
              className={cx(
                "px-1.5 py-0.5 rounded text-[10px]",
                searchType === "all" ? "bg-indigo-100 text-indigo-700 dark:bg-indigo-900 dark:text-indigo-300" : "hover:bg-slate-200 dark:hover:bg-slate-800"
              )}
              onClick={() => setSearchType("all")}
            >
              All
            </button>
            <button
              type="button"
              className={cx(
                "px-1.5 py-0.5 rounded text-[10px]",
                searchType === "name" ? "bg-indigo-100 text-indigo-700 dark:bg-indigo-900 dark:text-indigo-300" : "hover:bg-slate-200 dark:hover:bg-slate-800"
              )}
              onClick={() => setSearchType("name")}
            >
              Files
            </button>
            <button
              type="button"
              className={cx(
                "px-1.5 py-0.5 rounded text-[10px]",
                searchType === "content" ? "bg-indigo-100 text-indigo-700 dark:bg-indigo-900 dark:text-indigo-300" : "hover:bg-slate-200 dark:hover:bg-slate-800"
              )}
              onClick={() => setSearchType("content")}
            >
              Content
            </button>
          </div>
        )}
      </div>

      {/* Error alert */}
      {errorMsg && (
        <div className="p-2 bg-red-50 dark:bg-red-950/40 text-red-600 dark:text-red-300 text-xs flex items-center justify-between">
          <span className="truncate">{errorMsg}</span>
          <button onClick={() => setErrorMsg(null)}><X className="h-3 w-3" /></button>
        </div>
      )}

      {/* Tree content or Search results */}
      <div className="flex-1 overflow-y-auto p-1.5 space-y-0.5 font-mono">
        {hasSearched ? (
          <div>
            <div className="flex items-center justify-between px-2 py-1 text-[11px] text-slate-400 border-b border-slate-200 dark:border-slate-800 mb-1">
              <span>{isSearching ? "Searching..." : `${searchResults.length} results`}</span>
              <button
                type="button"
                className="text-indigo-600 dark:text-indigo-400 hover:underline"
                onClick={() => {
                  setSearchQuery("");
                  setHasSearched(false);
                  setSearchResults([]);
                }}
              >
                Clear
              </button>
            </div>
            {searchResults.length === 0 && !isSearching && (
              <div className="text-center py-6 text-xs text-slate-400">No matching files or code found</div>
            )}
            {searchResults.map((res, idx) => (
              <div
                key={`${res.path}-${res.line || 0}-${idx}`}
                className="p-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800/80 cursor-pointer text-xs"
                onClick={() => onSelectFile(res.path, res.line || undefined)}
              >
                <div className="flex items-center gap-1.5 text-slate-700 dark:text-slate-200 font-medium">
                  {res.type === "content" ? <Code2 className="h-3.5 w-3.5 text-indigo-500 shrink-0" /> : <File className="h-3.5 w-3.5 text-slate-400 shrink-0" />}
                  <span className="truncate">{res.filename}</span>
                  {res.line && <span className="text-[10px] text-slate-400">:{res.line}</span>}
                </div>
                <div className="text-[10px] text-slate-400 truncate pl-5">{res.path}</div>
                {res.preview && (
                  <div className="text-[11px] text-slate-600 dark:text-slate-400 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded mt-1 font-mono truncate">
                    {res.preview}
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : tree ? (
          renderTree(tree)
        ) : loading ? (
          <div className="text-center py-8 text-xs text-slate-400">Loading project structure...</div>
        ) : (
          <div className="text-center py-8 text-xs text-slate-400">No workspace available</div>
        )}
      </div>

      {/* New File / Folder Modal */}
      {newItemModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-lg p-4 w-full max-w-sm shadow-xl">
            <h3 className="text-sm font-semibold mb-2">
              New {newItemModal.type === "file" ? "File" : "Folder"}
            </h3>
            <p className="text-xs text-slate-500 mb-3">
              Location: {newItemModal.parentPath ? `/${newItemModal.parentPath}` : "Workspace Root"}
            </p>
            <form onSubmit={handleCreateSubmit} className="space-y-3">
              <input
                type="text"
                autoFocus
                placeholder={newItemModal.type === "file" ? "example.py" : "my-folder"}
                value={newItemName}
                onChange={(e) => setNewItemName(e.target.value)}
                className="w-full px-3 py-1.5 text-sm rounded bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 focus:outline-none focus:border-indigo-500"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  className="btn-ghost text-xs"
                  onClick={() => setNewItemModal(null)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!newItemName.trim()}
                  className="btn-primary text-xs"
                >
                  Create
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Rename Modal */}
      {renameModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-lg p-4 w-full max-w-sm shadow-xl">
            <h3 className="text-sm font-semibold mb-2">Rename Item</h3>
            <p className="text-xs text-slate-500 mb-3 truncate">Current: {renameModal.path}</p>
            <form onSubmit={handleRenameSubmit} className="space-y-3">
              <input
                type="text"
                autoFocus
                value={renameNewName}
                onChange={(e) => setRenameNewName(e.target.value)}
                className="w-full px-3 py-1.5 text-sm rounded bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 focus:outline-none focus:border-indigo-500"
              />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  className="btn-ghost text-xs"
                  onClick={() => setRenameModal(null)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!renameNewName.trim() || renameNewName === renameModal.oldName}
                  className="btn-primary text-xs"
                >
                  Rename
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Confirmation Modal */}
      {deleteConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-lg p-4 w-full max-w-sm shadow-xl">
            <h3 className="text-sm font-semibold text-red-600 mb-2">Confirm Delete</h3>
            <p className="text-xs text-slate-600 dark:text-slate-300 mb-4 break-all">
              Are you sure you want to permanently delete <strong className="font-mono text-slate-800 dark:text-slate-100">{deleteConfirm}</strong>? This operation cannot be undone.
            </p>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="btn-ghost text-xs"
                onClick={() => setDeleteConfirm(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="px-3 py-1.5 rounded text-xs font-medium text-white bg-red-600 hover:bg-red-700"
                onClick={handleDeleteSubmit}
              >
                Delete Permanently
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
