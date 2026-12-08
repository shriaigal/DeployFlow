export interface FileNode {
  name: string;
  path: string;
  is_directory: boolean;
  size: number;
  modified_at: string;
  extension: string;
  children?: FileNode[];
}

export interface FileContent {
  path: string;
  name: string;
  is_binary: boolean;
  content: string | null;
  size: number;
  mtime: number;
  hash: string;
  mime_type: string;
}

export interface SaveFileResult {
  conflict?: boolean;
  message?: string;
  disk_mtime?: number;
  disk_content?: string;
  success?: boolean;
  path?: string;
  mtime?: number;
  size?: number;
  hash?: string;
}

export interface SearchResult {
  type: "file" | "content";
  path: string;
  filename: string;
  line: number | null;
  preview: string | null;
}

export interface WorkspaceProject {
  id: string;
  name: string;
  environment: string;
  detected_language?: string;
  detected_framework?: string;
  workspace_path?: string;
  has_workspace: boolean;
  status: string;
}

export interface TerminalSessionInfo {
  session_id: string;
  project_id: string;
  project_name: string;
  workspace: string;
  created_at: string;
  active: boolean;
}

export interface EnvVariableItem {
  name: string;
  masked_value: string;
  value?: string;
  enabled: boolean;
}

export interface TemplateComparison {
  environment: string;
  template_source: string;
  required_variables: string[];
  missing_variables: string[];
  matched_variables: string[];
  extra_variables: string[];
  total_required: number;
  total_configured: number;
}
