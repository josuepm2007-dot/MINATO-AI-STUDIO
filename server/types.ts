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

export interface ProviderConfig {
  type: ProviderType;
  url: string;
  model: string;
  key: string;
  backupKeys?: BackupKeyEntry[];
  enabled: boolean;
  priority: number;
  compatible?: boolean;
}

export interface PublicProviderConfig {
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

export interface ChatImagePart {
  mimeType: string;
  base64: string;
  filename?: string;
}

export interface ChatMessageInput {
  role: 'system' | 'user' | 'assistant';
  content: string;
  images?: ChatImagePart[];
}

export type ValidationStatus =
  | 'valid'
  | 'warning'
  | 'spoofed'
  | 'corrupted'
  | 'encrypted'
  | 'unsupported';

export interface StoredAttachmentSummary {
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

export interface AnalyzedUploadRecord extends StoredAttachmentSummary {
  extractedText: string;
  truncated: boolean;
  inlineImage?: ChatImagePart;
  createdAt: number;
}

export interface StoredMessage {
  id: number;
  conversation_id: number;
  role: 'user' | 'assistant';
  content: string;
  provider: string;
  model: string;
  created_at: string;
  attachments?: StoredAttachmentSummary[];
}

export interface Conversation {
  id: number;
  title: string;
  created_at: string;
  updated_at: string;
  message_count?: number;
}

export interface WorkspaceProject {
  name: string;
  path: string;
}

export interface WorkspaceFileEntry {
  path: string;
  size: number;
}

export interface OperationRecord {
  timestamp: string;
  action: string;
  project: string;
  target: string;
  detail: string;
  status: string;
}

export interface BackupRecord {
  id: string;
  path: string;
  relative_path: string;
  timestamp: string;
  size: number;
  project_path: string;
}

export interface AgentProposalItem {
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
