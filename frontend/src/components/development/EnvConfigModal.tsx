import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  Check,
  Copy,
  Download,
  Eye,
  EyeOff,
  Key,
  Loader2,
  Plus,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import type { EnvVariableItem, TemplateComparison } from "../../types";
import { envConfigApi } from "../../services/endpoints";
import { cx } from "../common/ui";

interface EnvConfigModalProps {
  projectId: string;
  projectName: string;
  isOpen: boolean;
  onClose: () => void;
}

export default function EnvConfigModal({
  projectId,
  projectName,
  isOpen,
  onClose,
}: EnvConfigModalProps) {
  const [activeEnv, setActiveEnv] = useState<string>("dev");
  const [variables, setVariables] = useState<EnvVariableItem[]>([]);
  const [revealedValues, setRevealedValues] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // New variable form
  const [newName, setNewName] = useState("");
  const [newValue, setNewValue] = useState("");
  const [newEnabled, setNewEnabled] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Template comparison
  const [template, setTemplate] = useState<TemplateComparison | null>(null);
  const [activeTab, setActiveTab] = useState<"variables" | "template">("variables");

  const loadVariables = async () => {
    if (!projectId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await envConfigApi.list(projectId, activeEnv);
      setVariables(data.variables || []);

      // Load template comparison in parallel
      try {
        const tmpl = await envConfigApi.template(projectId, activeEnv);
        setTemplate(tmpl);
      } catch {}
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to load environment variables");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      setRevealedValues({});
      loadVariables();
    }
  }, [isOpen, projectId, activeEnv]);

  const handleReveal = async (name: string) => {
    if (revealedValues[name]) {
      // Toggle off
      setRevealedValues((prev) => {
        const next = { ...prev };
        delete next[name];
        return next;
      });
      return;
    }

    try {
      const res = await envConfigApi.reveal(projectId, name, activeEnv);
      setRevealedValues((prev) => ({ ...prev, [name]: res.value }));
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to decrypt variable value");
    }
  };

  const handleAddVariable = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim() || !newValue) return;
    setIsSubmitting(true);
    setErrorMsg(null);
    try {
      await envConfigApi.set(projectId, {
        name: newName.trim().toUpperCase(),
        value: newValue,
        enabled: newEnabled,
        environment: activeEnv,
      });
      setNewName("");
      setNewValue("");
      setNewEnabled(true);
      setSuccessMsg(`Added variable ${newName.trim().toUpperCase()}`);
      setTimeout(() => setSuccessMsg(null), 3000);
      await loadVariables();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to set variable");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleToggleEnabled = async (v: EnvVariableItem) => {
    setErrorMsg(null);
    try {
      // If we don't have the unmasked value yet, reveal it first
      let val = revealedValues[v.name];
      if (val === undefined) {
        const res = await envConfigApi.reveal(projectId, v.name, activeEnv);
        val = res.value;
      }
      await envConfigApi.set(projectId, {
        name: v.name,
        value: val,
        enabled: !v.enabled,
        environment: activeEnv,
      });
      await loadVariables();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to update variable status");
    }
  };

  const handleDeleteVariable = async (name: string) => {
    setErrorMsg(null);
    try {
      await envConfigApi.delete(projectId, name, activeEnv);
      setRevealedValues((prev) => {
        const next = { ...prev };
        delete next[name];
        return next;
      });
      await loadVariables();
      setSuccessMsg(`Deleted variable ${name}`);
      setTimeout(() => setSuccessMsg(null), 3000);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to delete variable");
    }
  };

  const handleApplyToWorkspace = async () => {
    setErrorMsg(null);
    try {
      const res = await envConfigApi.applyToWorkspace(projectId, activeEnv, true);
      setSuccessMsg(res.message || "Successfully applied configuration to .env");
      setTimeout(() => setSuccessMsg(null), 4000);
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to apply environment to workspace");
    }
  };

  const handleImportFromWorkspace = async () => {
    setErrorMsg(null);
    try {
      const res = await envConfigApi.importFromWorkspace(projectId, activeEnv);
      setSuccessMsg(`Imported ${res.imported_count} variables from .env`);
      setTimeout(() => setSuccessMsg(null), 4000);
      await loadVariables();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to import from workspace");
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl w-full max-w-3xl shadow-2xl flex flex-col max-h-[90vh] overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-2">
            <Key className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
            <div>
              <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Centralized Environment Configuration
              </h2>
              <p className="text-xs text-slate-500">
                Project: <span className="font-mono font-medium text-slate-700 dark:text-slate-300">{projectName}</span>
              </p>
            </div>
          </div>
          <button
            type="button"
            className="p-1 rounded-full text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
            onClick={onClose}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Environment Selector Tabs & Action bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-3 bg-slate-50 dark:bg-slate-950/60 border-b border-slate-200 dark:border-slate-800">
          <div className="flex items-center gap-1 bg-slate-200 dark:bg-slate-800 p-0.5 rounded-lg text-xs font-medium">
            {(["dev", "testing", "prod"] as const).map((env) => (
              <button
                key={env}
                type="button"
                className={cx(
                  "px-3 py-1 rounded-md capitalize transition-colors",
                  activeEnv === env
                    ? "bg-white dark:bg-slate-900 text-indigo-600 dark:text-indigo-400 font-semibold shadow-sm"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100"
                )}
                onClick={() => setActiveEnv(env)}
              >
                {env === "dev" ? "Development (dev)" : env === "testing" ? "Testing (test)" : "Production (prod)"}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              className={cx(
                "px-2.5 py-1 rounded text-xs font-medium transition-colors",
                activeTab === "variables"
                  ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
                  : "text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800"
              )}
              onClick={() => setActiveTab("variables")}
            >
              Variables ({variables.length})
            </button>
            <button
              type="button"
              className={cx(
                "px-2.5 py-1 rounded text-xs font-medium transition-colors flex items-center gap-1",
                activeTab === "template"
                  ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
                  : "text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-800"
              )}
              onClick={() => setActiveTab("template")}
            >
              <span>Template Comparison</span>
              {template && template.missing_variables.length > 0 && (
                <span className="rounded-full bg-amber-500 text-white text-[10px] px-1.5 py-0.2">
                  {template.missing_variables.length}
                </span>
              )}
            </button>
          </div>
        </div>

        {/* Alerts */}
        {errorMsg && (
          <div className="px-6 py-2 bg-red-50 dark:bg-red-950/40 text-red-600 dark:text-red-300 text-xs flex items-center justify-between border-b border-red-200 dark:border-red-900/40">
            <span>{errorMsg}</span>
            <button onClick={() => setErrorMsg(null)}><X className="h-3.5 w-3.5" /></button>
          </div>
        )}
        {successMsg && (
          <div className="px-6 py-2 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-600 dark:text-emerald-300 text-xs flex items-center justify-between border-b border-emerald-200 dark:border-emerald-900/40">
            <span className="flex items-center gap-1.5"><Check className="h-3.5 w-3.5" />{successMsg}</span>
            <button onClick={() => setSuccessMsg(null)}><X className="h-3.5 w-3.5" /></button>
          </div>
        )}

        {/* Main Content Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {activeTab === "variables" ? (
            <>
              {/* Add Variable Form */}
              <form onSubmit={handleAddVariable} className="bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 rounded-lg p-4 space-y-3">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Add / Update Variable ({activeEnv})
                </span>
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
                  <div className="sm:col-span-5">
                    <input
                      type="text"
                      placeholder="VARIABLE_NAME (e.g. DATABASE_URL)"
                      value={newName}
                      onChange={(e) => setNewName(e.target.value)}
                      className="w-full px-3 py-1.5 text-xs font-mono rounded bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="sm:col-span-5">
                    <input
                      type="text"
                      placeholder="Value (e.g. postgresql://user:pass@host:5432/db)"
                      value={newValue}
                      onChange={(e) => setNewValue(e.target.value)}
                      className="w-full px-3 py-1.5 text-xs font-mono rounded bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 focus:outline-none focus:border-indigo-500"
                    />
                  </div>
                  <div className="sm:col-span-2 flex items-center justify-end gap-2">
                    <button
                      type="submit"
                      disabled={!newName.trim() || !newValue || isSubmitting}
                      className="btn-primary text-xs w-full py-1.5 flex items-center justify-center gap-1"
                    >
                      {isSubmitting ? <Loader2 className="h-3 w-3 animate-spin" /> : <Plus className="h-3.5 w-3.5" />}
                      Add
                    </button>
                  </div>
                </div>
              </form>

              {/* Variables Table */}
              <div className="border border-slate-200 dark:border-slate-800 rounded-lg overflow-hidden">
                <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800 text-xs">
                  <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500">
                    <tr>
                      <th className="px-4 py-2 text-left font-medium">Variable</th>
                      <th className="px-4 py-2 text-left font-medium">Value</th>
                      <th className="px-4 py-2 text-center font-medium">Enabled</th>
                      <th className="px-4 py-2 text-right font-medium">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200 dark:divide-slate-800 font-mono">
                    {loading ? (
                      <tr>
                        <td colSpan={4} className="text-center py-8 text-slate-400">Loading variables...</td>
                      </tr>
                    ) : variables.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="text-center py-8 text-slate-400">
                          No environment variables configured for {activeEnv}
                        </td>
                      </tr>
                    ) : (
                      variables.map((v) => {
                        const isRevealed = revealedValues[v.name] !== undefined;
                        const displayVal = isRevealed ? revealedValues[v.name] : v.masked_value;

                        return (
                          <tr key={v.name} className="hover:bg-slate-50/60 dark:hover:bg-slate-800/40">
                            <td className="px-4 py-2 font-medium text-slate-900 dark:text-slate-100">
                              {v.name}
                            </td>
                            <td className="px-4 py-2 text-slate-600 dark:text-slate-300">
                              <div className="flex items-center gap-1.5">
                                <span className={cx("truncate max-w-[280px]", !isRevealed && "tracking-widest")}>
                                  {displayVal}
                                </span>
                                <button
                                  type="button"
                                  title={isRevealed ? "Hide Value" : "Reveal Value"}
                                  className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                                  onClick={() => handleReveal(v.name)}
                                >
                                  {isRevealed ? <EyeOff className="h-3.5 w-3.5 text-indigo-500" /> : <Eye className="h-3.5 w-3.5" />}
                                </button>
                                {isRevealed && (
                                  <button
                                    type="button"
                                    title="Copy Value"
                                    className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
                                    onClick={() => navigator.clipboard.writeText(displayVal)}
                                  >
                                    <Copy className="h-3.5 w-3.5" />
                                  </button>
                                )}
                              </div>
                            </td>
                            <td className="px-4 py-2 text-center">
                              <input
                                type="checkbox"
                                checked={v.enabled}
                                onChange={() => handleToggleEnabled(v)}
                                className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                              />
                            </td>
                            <td className="px-4 py-2 text-right">
                              <button
                                type="button"
                                title="Delete Variable"
                                className="p-1 rounded text-slate-400 hover:text-red-500"
                                onClick={() => handleDeleteVariable(v.name)}
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            /* Template Comparison View */
            <div className="space-y-4">
              <div className="flex items-center justify-between p-3 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-200 dark:border-slate-800 text-xs">
                <div>
                  <span className="font-semibold text-slate-700 dark:text-slate-300">
                    Template Source:
                  </span>{" "}
                  <code className="text-indigo-600 dark:text-indigo-400 font-mono">
                    {template?.template_source || "Standard Defaults"}
                  </code>
                </div>
                <div className="text-slate-500">
                  {template?.total_configured || 0} / {template?.total_required || 0} required variables configured
                </div>
              </div>

              {template && template.missing_variables.length > 0 && (
                <div className="border border-amber-200 dark:border-amber-900/60 bg-amber-50/50 dark:bg-amber-950/20 rounded-lg p-4 space-y-2">
                  <h4 className="text-xs font-semibold text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
                    <AlertCircle className="h-4 w-4 text-amber-500" />
                    Missing Required Variables ({template.missing_variables.length})
                  </h4>
                  <p className="text-[11px] text-slate-500">
                    The following variables are defined in the template but have not yet been configured:
                  </p>
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {template.missing_variables.map((v) => (
                      <button
                        key={v}
                        type="button"
                        className="px-2 py-0.5 rounded font-mono text-[11px] bg-amber-100 dark:bg-amber-900/60 text-amber-800 dark:text-amber-200 hover:bg-amber-200"
                        onClick={() => {
                          setNewName(v);
                          setActiveTab("variables");
                        }}
                      >
                        + {v}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {template && (
                <div className="border border-slate-200 dark:border-slate-800 rounded-lg p-4 space-y-2">
                  <h4 className="text-xs font-semibold text-emerald-700 dark:text-emerald-400 flex items-center gap-1.5">
                    <Check className="h-4 w-4" />
                    Configured Variables ({template.matched_variables.length})
                  </h4>
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {template.matched_variables.map((v) => (
                      <span
                        key={v}
                        className="px-2 py-0.5 rounded font-mono text-[11px] bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800"
                      >
                        {v}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Footer actions: Apply to .env / Import from .env */}
        <div className="flex items-center justify-between px-6 py-3 border-t border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950/60">
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="btn-secondary text-xs flex items-center gap-1"
              title="Write active variables into .env in the project workspace"
              onClick={handleApplyToWorkspace}
            >
              <Upload className="h-3.5 w-3.5" /> Apply to Workspace (.env)
            </button>
            <button
              type="button"
              className="btn-secondary text-xs flex items-center gap-1"
              title="Parse .env in workspace root into centralized configuration"
              onClick={handleImportFromWorkspace}
            >
              <Download className="h-3.5 w-3.5" /> Import from Workspace (.env)
            </button>
          </div>

          <button
            type="button"
            className="btn-primary text-xs"
            onClick={onClose}
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
