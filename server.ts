import path from 'node:path';
import express from 'express';
import multer from 'multer';
import { createServer as createViteServer } from 'vite';
import { AgentTools, CodingAgent } from './server/agent.ts';
import { ConversationStore } from './server/conversations.ts';
import {
  formatAttachmentsForPrompt,
  getFormatRegistrySnapshot,
  UploadAnalyzerStore,
  VALIDATION_RULES,
} from './server/fileAnalyzer.ts';
import {
  isQuotaOrKeyError,
  PROVIDER_PRESETS,
  ProviderRegistry,
} from './server/providers.ts';
import type { ChatMessageInput } from './server/types.ts';
import { BACKUPS_ROOT, SANDBOX_ROOT, WorkspaceManager } from './server/workspace.ts';

const PORT = 3000;
const isProduction = process.env.NODE_ENV === 'production';

const app = express();
app.use(express.json({ limit: '5mb' }));

const uploadMiddleware = multer({
  storage: multer.memoryStorage(),
  limits: {
    fileSize: VALIDATION_RULES.maxFileSizeBytes,
    files: VALIDATION_RULES.maxFilesPerUpload,
  },
});

const conversations = new ConversationStore();
const providers = new ProviderRegistry();
const workspace = new WorkspaceManager();
const uploadStore = new UploadAnalyzerStore();

function resolveAtMentions(text: string): Array<{ path: string; content: string }> {
  const active = workspace.getActivePath();
  if (!active) return [];
  const refs: Array<{ path: string; content: string }> = [];
  const seen = new Set<string>();
  const regex = /@([A-Za-z0-9_./\\-]+)/g;
  let match: RegExpExecArray | null;
  while ((match = regex.exec(text)) !== null) {
    const rel = match[1].trim();
    if (!rel || seen.has(rel)) continue;
    seen.add(rel);
    try {
      let content = workspace.readFile(rel, active);
      if (content.length > 40_000) {
        content = content.slice(0, 40_000) + '\n... [truncado]';
      }
      refs.push({ path: rel, content });
    } catch {
      continue;
    }
  }
  return refs;
}

// --- Status & Settings ---
app.get('/api/status', (_req, res) => {
  const available = providers.availableProviders();
  const active = workspace.getActivePath();
  res.json({
    availableProviders: available,
    activeProject: active
      ? { name: path.basename(active), path: active }
      : null,
    paths: {
      sandboxRoot: SANDBOX_ROOT,
      backupsRoot: BACKUPS_ROOT,
      storageMode: 'Memoria de sesión + Sandbox efímero (/tmp)',
    },
  });
});

// --- Providers ---
app.get('/api/providers', (_req, res) => {
  res.json({
    providers: providers.listPublic(),
    available: providers.availableProviders(),
    presets: PROVIDER_PRESETS,
  });
});

app.post('/api/providers', (req, res) => {
  try {
    const {
      name,
      oldName,
      type,
      url,
      model,
      key,
      backupKeys,
      keepExistingKey,
      enabled,
      priority,
    } = req.body || {};
    providers.upsert(name, {
      oldName,
      type,
      url,
      model,
      key,
      backupKeys: Array.isArray(backupKeys) ? backupKeys : undefined,
      keepExistingKey: Boolean(keepExistingKey),
      enabled: enabled !== false,
      priority: Number(priority || 100),
    });
    res.json({
      providers: providers.listPublic(),
      available: providers.availableProviders(),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/providers/sync', (req, res) => {
  try {
    const list = Array.isArray(req.body?.providers) ? req.body.providers : [];
    for (const item of list) {
      if (!item || typeof item !== 'object') continue;
      const name = String(item.name || '').trim();
      const url = String(item.url || '').trim();
      const model = String(item.model || '').trim();
      if (!name || !url || !model) continue;
      providers.upsert(name, {
        oldName: name,
        type: item.type || 'auto',
        url,
        model,
        key: typeof item.key === 'string' ? item.key : '',
        backupKeys: Array.isArray(item.backupKeys) ? item.backupKeys : undefined,
        keepExistingKey: typeof item.key !== 'string' || !item.key,
        enabled: item.enabled !== false,
        priority: Number(item.priority || 100),
      });
    }
    res.json({
      providers: providers.listPublic(),
      available: providers.availableProviders(),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/providers/rotate-key', (req, res) => {
  try {
    const {
      name,
      newKey,
      backupIndex,
      label,
      archiveOldKey,
      markOldExhausted,
      reactivateBackupIndex,
      deleteBackupIndex,
    } = req.body || {};
    const rotated = providers.rotateKey(String(name || '').trim(), {
      newKey: typeof newKey === 'string' ? newKey : undefined,
      backupIndex: typeof backupIndex === 'number' ? backupIndex : undefined,
      label: typeof label === 'string' ? label : undefined,
      archiveOldKey: archiveOldKey !== false,
      markOldExhausted: Boolean(markOldExhausted),
      reactivateBackupIndex:
        typeof reactivateBackupIndex === 'number'
          ? reactivateBackupIndex
          : undefined,
      deleteBackupIndex:
        typeof deleteBackupIndex === 'number' ? deleteBackupIndex : undefined,
    });
    res.json({
      ok: true,
      rotated,
      providers: providers.listPublic(),
      available: providers.availableProviders(),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.delete('/api/providers/:name', (req, res) => {
  const ok = providers.delete(req.params.name);
  if (!ok) {
    res.status(404).json({ error: 'Proveedor no encontrado.' });
    return;
  }
  res.json({
    providers: providers.listPublic(),
    available: providers.availableProviders(),
  });
});

app.post('/api/providers/test', async (req, res) => {
  try {
    const { name, type, url, model, key, useStoredKey } = req.body || {};
    const answer = await providers.testConnection(name, {
      type,
      url,
      model,
      key,
      useStoredKey: Boolean(useStoredKey),
    });
    res.json({ ok: true, message: `Conexión correcta.\nRespuesta: ${answer}` });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/providers/models', async (req, res) => {
  try {
    const { name, type, url, key, useStoredKey } = req.body || {};
    const models = await providers.listAvailableModels(name, {
      type,
      url,
      key,
      useStoredKey: Boolean(useStoredKey),
    });
    res.json({ models });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

// --- Conversations & Streaming Chat ---
app.get('/api/conversations', (_req, res) => {
  res.json({ conversations: conversations.listConversations() });
});

app.post('/api/conversations', (req, res) => {
  try {
    const conv = conversations.createConversation(req.body?.title);
    res.json({ conversation: conv });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.patch('/api/conversations/:id', (req, res) => {
  try {
    const id = Number(req.params.id);
    conversations.renameConversation(id, req.body?.title);
    res.json({ conversation: conversations.getConversation(id) });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.delete('/api/conversations/:id', (req, res) => {
  try {
    const id = Number(req.params.id);
    const nextId = conversations.deleteConversation(id);
    res.json({
      nextId,
      conversations: conversations.listConversations(),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.get('/api/conversations/:id/messages', (req, res) => {
  const id = Number(req.params.id);
  const conv = conversations.getConversation(id);
  if (!conv) {
    res.status(404).json({ error: 'Conversación no encontrada.' });
    return;
  }
  res.json({
    conversation: conv,
    messages: conversations.getMessages(id),
  });
});

// --- Universal File Format Registry & Upload Analyzer ---
app.get('/api/formats', (_req, res) => {
  res.json(getFormatRegistrySnapshot());
});

app.post('/api/files/analyze', (req, res) => {
  uploadMiddleware.array('files', VALIDATION_RULES.maxFilesPerUpload)(
    req,
    res,
    async (uploadErr: unknown) => {
      if (uploadErr) {
        const msg =
          uploadErr instanceof Error ? uploadErr.message : String(uploadErr);
        res.status(400).json({ error: `Error al subir archivo(s): ${msg}` });
        return;
      }
      const files = (req.files as Express.Multer.File[]) || [];
      if (files.length === 0) {
        res.status(400).json({ error: 'No se recibieron archivos.' });
        return;
      }
      try {
        const analyzed = await Promise.all(
          files.map((f) =>
            uploadStore.analyzeFile(f.originalname, f.mimetype, f.buffer)
          )
        );
        res.json({
          files: analyzed.map((rec) => uploadStore.toPublicSummary(rec)),
        });
      } catch (err: unknown) {
        res.status(400).json({
          error: err instanceof Error ? err.message : String(err),
        });
      }
    }
  );
});

app.get('/api/files/:id', (req, res) => {
  const rec = uploadStore.get(req.params.id);
  if (!rec) {
    res.status(404).json({ error: 'Archivo analizado no encontrado o expirado.' });
    return;
  }
  res.json({
    file: uploadStore.toPublicSummary(rec),
    extractedText: rec.extractedText,
    truncated: rec.truncated,
  });
});

app.post('/api/chat/stream', async (req, res) => {
  const clientManaged = Boolean(req.body?.clientManaged);
  const rawConvId = Number(req.body?.conversationId);
  const rawText = String(req.body?.message || '').trim();
  const preferred = req.body?.provider ? String(req.body.provider) : undefined;
  const attachmentIds = Array.isArray(req.body?.attachmentIds)
    ? req.body.attachmentIds.map(String).filter(Boolean)
    : [];

  const uploadedRecords = uploadStore.getMany(attachmentIds);
  const text =
    rawText ||
    (uploadedRecords.length > 0
      ? 'Reconoce, valida y analiza el contenido de los archivos adjuntos.'
      : '');

  if (!text) {
    res.status(400).json({ error: 'El mensaje está vacío.' });
    return;
  }

  let convId = rawConvId;
  if (!clientManaged) {
    const existing = Number.isFinite(convId)
      ? conversations.getConversation(convId)
      : null;
    if (!existing) {
      const fallbackConv = conversations.createConversation();
      convId = fallbackConv.id;
    }
  }

  const available = providers.availableProviders();
  if (available.length === 0) {
    res.status(400).json({
      error:
        'No hay proveedores disponibles. Configura una API Key y activa al menos un proveedor.',
    });
    return;
  }

  const rawHistory = Array.isArray(req.body?.history) ? req.body.history : [];
  const clientHistory: Array<{ role: 'user' | 'assistant'; content: string }> =
    rawHistory
      .slice(-30)
      .filter(
        (m: unknown): m is { role: 'user' | 'assistant'; content: string } =>
          Boolean(
            m &&
              typeof m === 'object' &&
              ((m as { role?: unknown }).role === 'user' ||
                (m as { role?: unknown }).role === 'assistant') &&
              typeof (m as { content?: unknown }).content === 'string'
          )
      )
      .map((m: { role: 'user' | 'assistant'; content: string }) => ({
        role: m.role,
        content: m.content.slice(0, 40_000),
      }));

  const serverContext = !clientManaged
    ? conversations.getContextMessages(convId, 30)
    : [];

  let previousContext =
    clientManaged || clientHistory.length > serverContext.length
      ? clientHistory
      : serverContext;

  if (previousContext.length > 0) {
    const lastTurn = previousContext[previousContext.length - 1];
    if (
      lastTurn.role === 'user' &&
      lastTurn.content.trim() === text.trim()
    ) {
      previousContext = previousContext.slice(0, -1);
    }
  }

  const attachedFiles = resolveAtMentions(text);
  const attachmentSummaries = uploadedRecords.map((r) =>
    uploadStore.toPublicSummary(r)
  );
  const { contextText: uploadsContext, images: uploadImages } =
    formatAttachmentsForPrompt(uploadedRecords);

  const chosenName =
    preferred && available.includes(preferred) ? preferred : available[0];
  const chosenModel = providers.get(chosenName)?.model || '';

  if (!clientManaged) {
    const currentMsgs = conversations.getMessages(convId);
    const lastStored = currentMsgs[currentMsgs.length - 1];
    const isDuplicateUserTurn =
      lastStored &&
      lastStored.role === 'user' &&
      lastStored.content.trim() === text.trim();
    if (!isDuplicateUserTurn) {
      conversations.addMessage(
        convId,
        'user',
        text,
        chosenName,
        chosenModel,
        attachmentSummaries
      );
    }
  }

  const promptSections = [text];
  if (attachedFiles.length > 0) {
    const sections = attachedFiles.map(
      (f) => `--- ARCHIVO ADJUNTO DEL WORKSPACE: ${f.path} ---\n${f.content}`
    );
    promptSections.push(`ARCHIVOS DE CONTEXTO DEL PROYECTO:\n${sections.join('\n\n')}`);
  }
  if (uploadsContext) {
    promptSections.push(
      `ARCHIVOS SUBIDOS Y VALIDADOS POR MINATO STUDIO:\n${uploadsContext}`
    );
  }

  const messages: ChatMessageInput[] = [
    {
      role: 'system',
      content:
        'Eres MINATO AI STUDIO, un asistente experto en programación, Linux, análisis universal de archivos y arquitectura de software. ' +
        'REGLA DE CONTINUIDAD ENTRE PROVEEDORES: Todo el historial de mensajes previos (incluidas respuestas anteriores del asistente y archivos adjuntos) pertenece a esta misma conversación activa contigo. Si el usuario cambió de proveedor o modelo entre mensajes, debes continuar exactamente en el mismo punto y tema donde quedó la conversación usando el contexto previo, sin pedirle que repita qué están haciendo ni mencionar cambios internos de proveedor salvo que te lo pregunte. ' +
        'Cuando el usuario adjunte archivos analizados por el sistema, interpreta el formato detectado, el estado de validación, los metadatos y el contenido extraído con precisión. Si un archivo es binario sin capa de texto, corrupto o cifrado, explica claramente qué se pudo leer y sus limitaciones sin inventar contenido.',
    },
    ...previousContext,
    {
      role: 'user',
      content: promptSections.join('\n\n'),
      ...(uploadImages.length > 0 ? { images: uploadImages } : {}),
    },
  ];

  res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
  res.setHeader('Cache-Control', 'no-cache');
  res.setHeader('Connection', 'keep-alive');

  const abortController = new AbortController();
  res.on('close', () => {
    if (!res.writableEnded) {
      abortController.abort();
    }
  });

  const sendEvent = (payload: unknown) => {
    if (res.writableEnded || abortController.signal.aborted) return;
    res.write(`data: ${JSON.stringify(payload)}\n\n`);
  };

  try {
    for await (const ev of providers.askStream(
      messages,
      preferred,
      abortController.signal
    )) {
      if (abortController.signal.aborted) break;
      if (ev.event === 'done') {
        if (clientManaged) {
          sendEvent({
            ...ev,
            attachmentSummaries,
          });
        } else {
          const stored = conversations.addMessage(
            convId,
            'assistant',
            ev.response,
            ev.provider,
            ev.model
          );
          sendEvent({
            ...ev,
            message: stored,
            conversation: conversations.getConversation(convId),
          });
        }
      } else {
        sendEvent(ev);
      }
    }
  } catch (err: unknown) {
    if (!abortController.signal.aborted) {
      const msg = err instanceof Error ? err.message : String(err);
      sendEvent({
        event: 'error',
        error: msg,
        keyError: isQuotaOrKeyError(msg),
        provider: chosenName,
      });
    }
  } finally {
    if (!res.writableEnded) {
      res.end();
    }
  }
});

// --- Workspace & Rollback ---
app.get('/api/workspace', (_req, res) => {
  const active = workspace.getActivePath();
  const query = '';
  const files = active ? workspace.listFiles(query, active) : [];
  res.json({
    activePath: active,
    projects: workspace.listProjects(),
    files,
    operations: workspace.listOperations(50),
  });
});

app.get('/api/workspace/files', (req, res) => {
  try {
    const q = String(req.query.q || '');
    const files = workspace.getActivePath() ? workspace.listFiles(q) : [];
    res.json({ files });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.get('/api/workspace/file', (req, res) => {
  try {
    const rel = String(req.query.path || '');
    const content = workspace.readFile(rel);
    res.json({ path: rel, content });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/workspace/projects/authorize', (req, res) => {
  try {
    const { folderPath, sandboxName } = req.body || {};
    const active = sandboxName
      ? workspace.createSandboxProject(sandboxName)
      : workspace.authorizeProject(folderPath);
    res.json({
      activePath: active,
      projects: workspace.listProjects(),
      files: workspace.listFiles('', active),
      operations: workspace.listOperations(50),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/workspace/projects/remove', (req, res) => {
  const active = workspace.removeProject(req.body?.folderPath);
  res.json({
    activePath: active,
    projects: workspace.listProjects(),
    files: active ? workspace.listFiles('', active) : [],
    operations: workspace.listOperations(50),
  });
});

app.post('/api/workspace/file/create', (req, res) => {
  try {
    const { path: relPath, content = '', approved } = req.body || {};
    workspace.createFile(relPath, content, Boolean(approved));
    res.json({
      ok: true,
      files: workspace.listFiles(''),
      operations: workspace.listOperations(50),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/workspace/file/save', (req, res) => {
  try {
    const { path: relPath, content, approved } = req.body || {};
    const result = workspace.saveFile(relPath, content, Boolean(approved));
    res.json({
      ...result,
      files: workspace.listFiles(''),
      operations: workspace.listOperations(50),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.get('/api/backups', (_req, res) => {
  try {
    res.json({ backups: workspace.listBackups() });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/backups/restore', (req, res) => {
  try {
    const { backupId, approved } = req.body || {};
    const result = workspace.restoreBackup(backupId, Boolean(approved));
    res.json({
      ...result,
      backups: workspace.listBackups(),
      files: workspace.listFiles(''),
      operations: workspace.listOperations(50),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

// --- Coding Agent & Controlled Tools ---
app.post('/api/agent/analyze', async (req, res) => {
  try {
    const agent = new CodingAgent(workspace, providers);
    const result = await agent.analyze(
      String(req.body?.task || ''),
      req.body?.provider
    );
    res.json(result);
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/propose', async (req, res) => {
  try {
    const agent = new CodingAgent(workspace, providers);
    const result = await agent.proposeChanges(
      String(req.body?.task || ''),
      req.body?.provider
    );
    res.json(result);
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/diagnose', async (req, res) => {
  try {
    const agent = new CodingAgent(workspace, providers);
    const result = await agent.diagnoseAndFix(
      String(req.body?.errorOutput || ''),
      String(req.body?.task || ''),
      req.body?.provider
    );
    res.json(result);
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/autonomous', async (req, res) => {
  try {
    const agent = new CodingAgent(workspace, providers);
    const result = await agent.runAutonomousCycle(
      String(req.body?.task || ''),
      req.body?.provider,
      Number(req.body?.maxIterations || 2),
      Boolean(req.body?.approvedWrite),
      Boolean(req.body?.approvedExec)
    );
    res.json(result);
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/preview', (req, res) => {
  try {
    const agent = new CodingAgent(workspace, providers);
    const relPath = String(req.body?.path || '').trim();
    const content = String(req.body?.content ?? '');
    const action = req.body?.action as 'modify' | 'create' | undefined;
    const target = workspace.safePath(relPath);
    const fsExists =
      action === 'create'
        ? false
        : (() => {
            try {
              workspace.readFile(relPath);
              return true;
            } catch {
              return false;
            }
          })();

    const change =
      action === 'create' || !fsExists
        ? agent.prepareCreation(relPath, content)
        : agent.prepareChange(relPath, content);
    void target;
    const diff = agent.previewChange(change);
    res.json({ change, diff });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/apply', (req, res) => {
  try {
    const agent = new CodingAgent(workspace, providers);
    const result = agent.applyChange(req.body?.change, Boolean(req.body?.approved));
    res.json({
      ...result,
      files: workspace.listFiles(''),
      backups: workspace.listBackups(),
      operations: workspace.listOperations(50),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/apply-all', (req, res) => {
  try {
    const agent = new CodingAgent(workspace, providers);
    const results = agent.applyAllChanges(
      req.body?.changes || [],
      Boolean(req.body?.approved)
    );
    res.json({
      results,
      files: workspace.listFiles(''),
      backups: workspace.listBackups(),
      operations: workspace.listOperations(50),
    });
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/command', async (req, res) => {
  try {
    const tools = new AgentTools(workspace.activeRoot());
    const result = await tools.runCommand(
      String(req.body?.command || ''),
      Boolean(req.body?.approved)
    );
    res.json(result);
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/tests', async (req, res) => {
  try {
    const tools = new AgentTools(workspace.activeRoot());
    const result = await tools.runTests(Boolean(req.body?.approved));
    res.json(result);
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.post('/api/agent/analyze-syntax', async (_req, res) => {
  try {
    const tools = new AgentTools(workspace.activeRoot());
    const report = await tools.analyzeCode(workspace);
    res.json(report);
  } catch (err: unknown) {
    res.status(400).json({
      error: err instanceof Error ? err.message : String(err),
    });
  }
});

app.use('/api', (_req, res) => {
  res.status(404).json({ error: 'Endpoint de API no encontrado.' });
});

app.use(
  (
    err: unknown,
    req: express.Request,
    res: express.Response,
    next: express.NextFunction
  ) => {
    if (req.path.startsWith('/api')) {
      const msg = err instanceof Error ? err.message : String(err);
      res.status(500).json({ error: msg || 'Error interno del servidor.' });
      return;
    }
    next(err);
  }
);

async function startServer() {
  if (!isProduction) {
    const vite = await createViteServer({
      server: { middlewareMode: true, hmr: false, ws: false },
      appType: 'spa',
    });
    app.get('/@vite/client', (_req, res) => {
      res.type('application/javascript').send(`
const sheetsMap = new Map();
let lastInsertedStyle;
export function updateStyle(id, content) {
  let style = sheetsMap.get(id);
  if (!style) {
    style = document.createElement('style');
    style.setAttribute('type', 'text/css');
    style.setAttribute('data-vite-dev-id', id);
    style.textContent = content;
    if (!lastInsertedStyle) {
      document.head.appendChild(style);
      setTimeout(() => { lastInsertedStyle = undefined; }, 0);
    } else {
      lastInsertedStyle.insertAdjacentElement('afterend', style);
    }
    lastInsertedStyle = style;
  } else {
    style.textContent = content;
  }
  sheetsMap.set(id, style);
}
export function removeStyle(id) {
  const style = sheetsMap.get(id);
  if (style) {
    document.head.removeChild(style);
    sheetsMap.delete(id);
  }
}
export function createHotContext() {
  return {
    data: {},
    accept() {},
    acceptExports() {},
    dispose() {},
    prune() {},
    invalidate() {},
    on() {},
    off() {},
    send() {},
  };
}
export function injectQuery(url) { return url; }
export class ErrorOverlay {}
`);
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(process.cwd(), 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`MINATO AI STUDIO server running on http://0.0.0.0:${PORT}`);
  });
}

startServer();
