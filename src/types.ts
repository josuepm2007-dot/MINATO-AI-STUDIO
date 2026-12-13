export type TabId =
  | 'chat'
  | 'agent'
  | 'workspace'
  | 'providers'
  | 'rollback'
  | 'settings';

export type ProviderType =
  | 'auto'
  | 'openai_compatible'
  | 'gemini'
  | 'anthropic'
  | 'ollama';

export interface BackupKeyEntry {
  label: string;
  key: string;
  exhausted?: boolean;
}

export interface PublicBackupKey {
  label: string;
  keyPreview: string;
  exhausted: boolean;
}

export interface PublicProvider {
  name: string;
  type: ProviderType;
  url: string;
  model: string;
  hasKey: boolean;
  keyPreview?: string;
  backupKeys?: PublicBackupKey[];
  enabled: boolean;
  priority: number;
  source: 'env' | 'session';
}

export interface ProviderPreset {
  type: ProviderType;
  url: string;
  model: string;
  tier: 'free' | 'paid';
  billingNote: string;
  keyUrl: string;
  keyLabel: string;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export type ValidationStatus =
  | 'valid'
  | 'warning'
  | 'spoofed'
  | 'corrupted'
  | 'encrypted'
  | 'unsupported';

export interface UploadedAttachment {
  id: string;
  filename: string;
  size: number;
  sha256: string;
  formatId: string;
  formatName: string;
  category: string;
  categoryName: string;
  mimeType: string;
  detectionMethod: 'signature' | 'extension' | 'content-heuristic' | 'unknown';
  supportedLevel: 'full' | 'metadata' | 'container' | 'header';
  validationStatus: ValidationStatus;
  warnings: string[];
  errors: string[];
  metadata: Record<string, string | number | boolean>;
  extractedPreview: string;
  extractedLength: number;
  hasInlineImage: boolean;
}

export interface FormatCategoryInfo {
  id: string;
  key: string;
  name: string;
  description: string;
}

export interface FormatDefinitionInfo {
  id: string;
  name: string;
  category: string;
  extensions: string[];
  mime_types: string[];
  signatures: Array<{ offset: number; hex: string }>;
  description: string;
  parser: string;
  text_extraction: boolean;
  metadata_extraction: boolean;
  ai_analysis: boolean;
  encrypted_possible: boolean;
  supported_level: 'full' | 'metadata' | 'container' | 'header';
}

export interface FormatRegistrySnapshot {
  categories: FormatCategoryInfo[];
  formats: FormatDefinitionInfo[];
  stats: {
    totalCategories: number;
    totalFormatSpecs: number;
    totalExtensions: number;
  };
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  content: string;
  provider: string;
  model: string;
  created_at: string;
  attachments?: UploadedAttachment[];
}

export interface WorkspaceProject {
  name: string;
  path: string;
}

export interface WorkspaceFile {
  path: string;
  size: number;
}

export interface OperationLog {
  timestamp: string;
  action: string;
  project: string;
  target: string;
  detail: string;
  status: string;
}

export interface BackupEntry {
  id: string;
  path: string;
  relative_path: string;
  timestamp: string;
  size: number;
  project_path: string;
}

export interface ProposalItem {
  path: string;
  action: 'modify' | 'create';
  reason: string;
  content: string;
  mode: string;
}

export interface PreparedChange {
  path: string;
  action: 'modify' | 'create';
  original_hash: string | null;
  new_content: string;
}

export interface ToolRunResult {
  command: string;
  returncode: number;
  stdout: string;
  stderr: string;
  duration_ms: number;
  ok: boolean;
}

export interface SystemStatus {
  availableProviders: string[];
  activeProject: { name: string; path: string } | null;
  paths: {
    sandboxRoot: string;
    backupsRoot: string;
    storageMode: string;
  };
}
