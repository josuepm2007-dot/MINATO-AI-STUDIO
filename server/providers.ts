import { GoogleGenAI } from '@google/genai';
import type {
  BackupKeyEntry,
  ChatMessageInput,
  ProviderConfig,
  ProviderType,
  PublicProviderConfig,
} from './types.ts';

const LOCAL_LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);

export interface ProviderPresetInfo {
  type: ProviderType;
  url: string;
  model: string;
  envVar?: string;
  tier: 'free' | 'paid';
  billingNote: string;
  keyUrl: string;
  keyLabel: string;
}

export const PROVIDER_PRESETS: Record<string, ProviderPresetInfo> = {
  Groq: {
    type: 'openai_compatible',
    url: 'https://api.groq.com/openai/v1/chat/completions',
    model: 'openai/gpt-oss-120b',
    envVar: 'GROQ_API_KEY',
    tier: 'free',
    billingNote: 'Gratis sin tarjeta · límites por minuto y día',
    keyUrl: 'https://console.groq.com/keys',
    keyLabel: 'Obtener key gratis en Groq',
  },
  Gemini: {
    type: 'gemini',
    url: 'https://generativelanguage.googleapis.com/v1beta',
    model: 'gemini-3.5-flash-lite',
    envVar: 'GEMINI_API_KEY',
    tier: 'free',
    billingNote: 'Gratis sin tarjeta en Google AI Studio (cuota diaria)',
    keyUrl: 'https://aistudio.google.com/apikey',
    keyLabel: 'Obtener key gratis en AI Studio',
  },
  OpenRouter: {
    type: 'openai_compatible',
    url: 'https://openrouter.ai/api/v1/chat/completions',
    model: 'openrouter/free',
    envVar: 'OPENROUTER_API_KEY',
    tier: 'free',
    billingNote: 'Gratis sin tarjeta usando modelos ":free" o "openrouter/free"',
    keyUrl: 'https://openrouter.ai/keys',
    keyLabel: 'Obtener key gratis en OpenRouter',
  },
  Mistral: {
    type: 'openai_compatible',
    url: 'https://api.mistral.ai/v1/chat/completions',
    model: 'mistral-small-latest',
    envVar: 'MISTRAL_API_KEY',
    tier: 'free',
    billingNote: 'Plan Experiment gratis sin tarjeta (pide verificar teléfono)',
    keyUrl: 'https://console.mistral.ai/api-keys',
    keyLabel: 'Obtener key gratis en Mistral',
  },
  'NVIDIA NIM': {
    type: 'openai_compatible',
    url: 'https://integrate.api.nvidia.com/v1/chat/completions',
    model: 'meta/llama-3.3-70b-instruct',
    envVar: 'NVIDIA_API_KEY',
    tier: 'free',
    billingNote: 'Créditos gratis de prototipado sin tarjeta de crédito',
    keyUrl: 'https://build.nvidia.com/explore/discover',
    keyLabel: 'Obtener key gratis en NVIDIA',
  },
  Cohere: {
    type: 'openai_compatible',
    url: 'https://api.cohere.ai/compatibility/v1/chat/completions',
    model: 'command-r',
    envVar: 'COHERE_API_KEY',
    tier: 'free',
    billingNote: 'Clave Trial gratis sin tarjeta (~1,000 llamadas/mes)',
    keyUrl: 'https://dashboard.cohere.com/api-keys',
    keyLabel: 'Obtener key Trial en Cohere',
  },
  Ollama: {
    type: 'ollama',
    url: 'http://127.0.0.1:11434/api/chat',
    model: 'qwen2.5-coder:7b',
    tier: 'free',
    billingNote: '100% gratis y local en tu PC · sin API Key',
    keyUrl: 'https://ollama.com/download',
    keyLabel: 'Descargar Ollama gratis',
  },
  OpenAI: {
    type: 'openai_compatible',
    url: 'https://api.openai.com/v1/chat/completions',
    model: 'gpt-4o-mini',
    envVar: 'OPENAI_API_KEY',
    tier: 'paid',
    billingNote: 'De pago · requiere añadir saldo o tarjeta en OpenAI',
    keyUrl: 'https://platform.openai.com/api-keys',
    keyLabel: 'Ir a OpenAI API Keys',
  },
  Anthropic: {
    type: 'anthropic',
    url: 'https://api.anthropic.com/v1/messages',
    model: 'claude-3-7-sonnet-latest',
    envVar: 'ANTHROPIC_API_KEY',
    tier: 'paid',
    billingNote: 'De pago · requiere créditos prepago en Anthropic',
    keyUrl: 'https://console.anthropic.com/settings/keys',
    keyLabel: 'Ir a Anthropic Console',
  },
  DeepSeek: {
    type: 'openai_compatible',
    url: 'https://api.deepseek.com/chat/completions',
    model: 'deepseek-chat',
    envVar: 'DEEPSEEK_API_KEY',
    tier: 'paid',
    billingNote: 'De pago · requiere recarga de saldo en DeepSeek',
    keyUrl: 'https://platform.deepseek.com/api_keys',
    keyLabel: 'Ir a DeepSeek Platform',
  },
  Cerebras: {
    type: 'openai_compatible',
    url: 'https://api.cerebras.ai/v1/chat/completions',
    model: 'llama-3.3-70b',
    envVar: 'CEREBRAS_API_KEY',
    tier: 'paid',
    billingNote: 'Prueba gratuita pero exige método de pago verificado',
    keyUrl: 'https://cloud.cerebras.ai/',
    keyLabel: 'Ir a Cerebras Cloud',
  },
};

export function isLocalLoopbackUrl(url: string): boolean {
  try {
    const parsed = new URL(String(url || '').trim());
    return LOCAL_LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase());
  } catch {
    return false;
  }
}

export function validateEndpointUrl(url: string): string {
  const cleaned = String(url || '').trim();
  let parsed: URL;
  try {
    parsed = new URL(cleaned);
  } catch {
    throw new Error('El endpoint debe utilizar HTTPS.');
  }
  if (!parsed.host) {
    throw new Error('El endpoint debe utilizar HTTPS.');
  }
  if (parsed.protocol === 'https:') {
    return cleaned;
  }
  if (
    parsed.protocol === 'http:' &&
    LOCAL_LOOPBACK_HOSTS.has(parsed.hostname.toLowerCase())
  ) {
    return cleaned;
  }
  throw new Error('El endpoint debe utilizar HTTPS.');
}

export function resolveProviderType(
  name: string,
  config: Pick<ProviderConfig, 'type' | 'url'>
): Exclude<ProviderType, 'auto'> {
  const explicit = String(config.type || '').trim().toLowerCase();
  if (
    explicit === 'openai_compatible' ||
    explicit === 'gemini' ||
    explicit === 'anthropic' ||
    explicit === 'ollama'
  ) {
    return explicit;
  }
  const lowered = String(name || '').trim().toLowerCase();
  const urlLower = String(config.url || '').trim().toLowerCase();
  if (
    lowered.includes('gemini') ||
    urlLower.includes('generativelanguage.googleapis.com')
  ) {
    return 'gemini';
  }
  if (
    lowered.includes('anthropic') ||
    lowered.includes('claude') ||
    urlLower.includes('api.anthropic.com')
  ) {
    return 'anthropic';
  }
  if (
    lowered.includes('ollama') ||
    (urlLower.includes('/api/chat') && isLocalLoopbackUrl(urlLower))
  ) {
    return 'ollama';
  }
  return 'openai_compatible';
}

export function sanitizeApiKey(raw: unknown): string {
  let k = String(raw || '').trim();
  if (
    (k.startsWith('"') && k.endsWith('"')) ||
    (k.startsWith("'") && k.endsWith("'"))
  ) {
    k = k.slice(1, -1).trim();
  }
  if (/^bearer\s+/i.test(k)) {
    k = k.replace(/^bearer\s+/i, '').trim();
  }
  return k.replace(/[\r\n\t\s]+/g, '').trim();
}

export function maskApiKey(raw: unknown): string {
  const clean = sanitizeApiKey(raw);
  if (!clean) return '';
  if (clean.length <= 8) {
    return `••••${clean.slice(-2)}`;
  }
  return `${clean.slice(0, 4)}••••${clean.slice(-4)}`;
}

export function isQuotaOrKeyError(message: string): boolean {
  const lower = String(message || '').toLowerCase();
  if (!lower) return false;
  if (
    lower.includes('model_terms_required') ||
    lower.includes('model_not_found') ||
    lower.includes('solo soporta la interactions api') ||
    lower.includes('requiere plan de pago') ||
    lower.includes('límite 0 en el plan gratuito')
  ) {
    return false;
  }
  return (
    lower.includes('429') ||
    lower.includes('rate_limit') ||
    lower.includes('rate limit') ||
    lower.includes('too many requests') ||
    lower.includes('insufficient_quota') ||
    lower.includes('resource_exhausted') ||
    lower.includes('quota') ||
    lower.includes('cuota') ||
    lower.includes('agotad') ||
    lower.includes('tokens per') ||
    lower.includes('requests per') ||
    lower.includes('credits') ||
    lower.includes('billing') ||
    lower.includes('401') ||
    lower.includes('invalid_api_key') ||
    lower.includes('api_key_invalid') ||
    lower.includes('api key not valid') ||
    lower.includes('invalid api key') ||
    lower.includes('error de autenticación') ||
    lower.includes('expired') ||
    lower.includes('deactivated') ||
    lower.includes('permission_denied') ||
    lower.includes('permiso denegado')
  );
}

function formatAuthError(
  code: number,
  detail: string,
  providerName?: string,
  url?: string
): string {
  const lowerUrl = (url || '').toLowerCase();
  const lowerName = (providerName || '').toLowerCase();
  let hint = '';
  if (lowerUrl.includes('groq.com') || lowerName.includes('groq')) {
    hint =
      ' En Groq la clave debe empezar por "gsk_" (creada en console.groq.com/keys), sin comillas ni el texto "Bearer".';
  } else if (lowerUrl.includes('openrouter.ai') || lowerName.includes('openrouter')) {
    hint = ' En OpenRouter la clave suele empezar por "sk-or-".';
  } else if (lowerUrl.includes('mistral.ai') || lowerName.includes('mistral')) {
    hint = ' Verifica que hayas copiado una API Key válida de console.mistral.ai.';
  } else if (lowerUrl.includes('nvidia.com') || lowerName.includes('nvidia')) {
    hint = ' En NVIDIA NIM la clave suele empezar por "nvapi-".';
  }
  return `Error de autenticación (${code}): verifica tu API Key y permisos.${hint} ${detail}`.trim();
}

function isTransientHighDemandError(message: string): boolean {
  const lower = String(message || '').toLowerCase();
  return (
    lower.includes('503') ||
    lower.includes('unavailable') ||
    lower.includes('high demand') ||
    lower.includes('overloaded') ||
    lower.includes('temporarily') ||
    lower.includes('try again later') ||
    lower.includes('502') ||
    lower.includes('504')
  );
}

function throwIfAborted(signal?: AbortSignal): void {
  if (signal?.aborted) {
    throw new Error('Solicitud cancelada por el usuario.');
  }
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  if (!signal) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }
  if (signal.aborted) {
    return Promise.reject(new Error('Solicitud cancelada por el usuario.'));
  }
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      reject(new Error('Solicitud cancelada por el usuario.'));
    };
    signal.addEventListener('abort', onAbort, { once: true });
  });
}

function createLinkedController(
  timeoutMs: number,
  externalSignal?: AbortSignal
): { controller: AbortController; timedOut: () => boolean; cleanup: () => void } {
  const controller = new AbortController();
  let isTimedOut = false;
  const timer = setTimeout(() => {
    isTimedOut = true;
    controller.abort();
  }, timeoutMs);
  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener('abort', onExternalAbort, { once: true });
    }
  }
  return {
    controller,
    timedOut: () => isTimedOut,
    cleanup: () => {
      clearTimeout(timer);
      if (externalSignal) {
        externalSignal.removeEventListener('abort', onExternalAbort);
      }
    },
  };
}

function formatOpenAICompatibleHttpError(
  status: number,
  detail: string,
  url: string
): string {
  const lowerDetail = detail.toLowerCase();
  const lowerUrl = url.toLowerCase();
  if (
    status === 429 ||
    lowerDetail.includes('rate_limit') ||
    lowerDetail.includes('insufficient_quota') ||
    lowerDetail.includes('quota') ||
    lowerDetail.includes('credit')
  ) {
    return `Cuota o límite agotado (HTTP ${status}): esta API Key alcanzó su límite de uso o créditos. Cambia a otra API Key para continuar. (${detail})`;
  }
  if (status === 503 || status === 502 || status === 504) {
    return `Saturación temporal en los servidores del proveedor (HTTP ${status}). Es un pico momentáneo de demanda; inténtalo de nuevo en unos segundos. (${detail})`;
  }
  if (lowerDetail.includes('model_terms_required')) {
    return `Este modelo requiere aceptar términos adicionales en la consola del proveedor (o no es un modelo de chat estándar).${lowerUrl.includes('groq.com') ? ' Para chat en Groq te recomendamos usar "openai/gpt-oss-120b" o "llama-3.1-8b-instant".' : ''} (${detail})`;
  }
  if (lowerDetail.includes('model_not_found') && lowerUrl.includes('groq.com')) {
    return `El modelo seleccionado no existe o fue retirado en Groq. Pulsa "Ver modelos" o usa "openai/gpt-oss-120b". (${detail})`;
  }
  return `Error HTTP ${status}: ${detail}`;
}

async function readUpstreamJson<T>(res: Response, providerName: string): Promise<T> {
  const raw = await res.text();
  const trimmed = raw.trim();
  if (!trimmed) {
    throw new Error(`${providerName} devolvió una respuesta vacía (HTTP ${res.status}).`);
  }
  try {
    return JSON.parse(trimmed) as T;
  } catch {
    if (trimmed.startsWith('<')) {
      throw new Error(
        `${providerName} devolvió HTML en lugar de JSON (HTTP ${res.status}). Verifica que el Endpoint sea correcto.`
      );
    }
    throw new Error(
      `${providerName} devolvió una respuesta que no es JSON válido: ${trimmed.slice(0, 180)}`
    );
  }
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs = 28_000,
  externalSignal?: AbortSignal
): Promise<Response> {
  throwIfAborted(externalSignal);
  const { controller, timedOut, cleanup } = createLinkedController(
    timeoutMs,
    externalSignal
  );
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (err: unknown) {
    if (externalSignal?.aborted) {
      throw new Error('Solicitud cancelada por el usuario.');
    }
    if (timedOut() || (err instanceof Error && err.name === 'AbortError')) {
      throw new Error(
        `Tiempo de espera agotado (${Math.round(timeoutMs / 1000)}s). El proveedor tardó demasiado en responder.`
      );
    }
    throw new Error(
      `Error de conexión: ${err instanceof Error ? err.message : String(err)}`
    );
  } finally {
    cleanup();
  }
}

async function readWithIdleTimeout<T>(
  promise: Promise<T>,
  idleTimeoutMs: number,
  externalSignal?: AbortSignal
): Promise<T> {
  throwIfAborted(externalSignal);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let onAbort: (() => void) | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
          reject(
            new Error(
              `El stream del proveedor dejó de responder durante ${Math.round(idleTimeoutMs / 1000)}s.`
            )
          );
        }, idleTimeoutMs);
        if (externalSignal) {
          onAbort = () => {
            if (timer) clearTimeout(timer);
            reject(new Error('Solicitud cancelada por el usuario.'));
          };
          externalSignal.addEventListener('abort', onAbort, { once: true });
        }
      }),
    ]);
  } finally {
    if (timer) clearTimeout(timer);
    if (externalSignal && onAbort) {
      externalSignal.removeEventListener('abort', onAbort);
    }
  }
}

async function* iterateLines(
  body: ReadableStream<Uint8Array> | null,
  idleTimeoutMs = 28_000,
  externalSignal?: AbortSignal
): AsyncGenerator<string> {
  if (!body) return;
  const reader = body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await readWithIdleTimeout(
        reader.read(),
        idleTimeoutMs,
        externalSignal
      );
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() ?? '';
      for (const line of lines) {
        yield line.trim();
      }
    }
    const tail = buffer.trim();
    if (tail) yield tail;
  } finally {
    reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

// --- Provider Clients ---

function createGeminiClient(apiKey: string, validatedUrl: string) {
  const cleanUrl = validatedUrl.trim().replace(/\/+$/, '');
  const versionMatch = cleanUrl.match(/\/(v1alpha|v1beta|v1)$/i);
  const apiVersion = versionMatch ? versionMatch[1].toLowerCase() : 'v1beta';
  const baseWithoutVersion = versionMatch
    ? cleanUrl.slice(0, -versionMatch[0].length)
    : cleanUrl;
  const isGoogleDefaultHost =
    !baseWithoutVersion ||
    baseWithoutVersion === 'https://generativelanguage.googleapis.com';

  return new GoogleGenAI({
    apiKey,
    apiVersion,
    httpOptions: {
      ...(isGoogleDefaultHost ? {} : { baseUrl: baseWithoutVersion }),
      headers: {
        'User-Agent': 'aistudio-build',
      },
    },
  });
}

function normalizeConversationMessages(
  messages: ChatMessageInput[]
): ChatMessageInput[] {
  const systemParts: string[] = [];
  const chatTurns: ChatMessageInput[] = [];

  for (const msg of messages) {
    const content = String(msg.content || '').trim();
    const images = msg.images && msg.images.length > 0 ? msg.images : undefined;
    if (!content && !images) continue;

    if (msg.role === 'system') {
      if (content) systemParts.push(content);
      continue;
    }

    const last = chatTurns[chatTurns.length - 1];
    if (last && last.role === msg.role) {
      last.content = [last.content, content].filter(Boolean).join('\n\n');
      if (images) {
        last.images = [...(last.images || []), ...images];
      }
    } else {
      chatTurns.push({
        role: msg.role,
        content,
        ...(images ? { images: [...images] } : {}),
      });
    }
  }

  if (chatTurns.length > 0 && chatTurns[0].role === 'assistant') {
    chatTurns.unshift({
      role: 'user',
      content: '[Contexto previo de la conversación activa]',
    });
  }

  const normalized: ChatMessageInput[] = [];
  if (systemParts.length > 0) {
    normalized.push({ role: 'system', content: systemParts.join('\n\n') });
  }
  normalized.push(...chatTurns);
  return normalized;
}

function buildGeminiSdkArgs(
  model: string,
  messages: ChatMessageInput[],
  abortSignal?: AbortSignal
) {
  const systemTexts: string[] = [];
  const contents: Array<{
    role: 'user' | 'model';
    parts: Array<
      | { text: string }
      | { inlineData: { mimeType: string; data: string } }
    >;
  }> = [];
  for (const msg of normalizeConversationMessages(messages)) {
    const text = String(msg.content || '');
    const images = msg.images || [];
    if (!text && images.length === 0) continue;
    if (msg.role === 'system') {
      if (text) systemTexts.push(text);
    } else {
      const parts: Array<
        | { text: string }
        | { inlineData: { mimeType: string; data: string } }
      > = [];
      for (const img of images) {
        parts.push({
          inlineData: { mimeType: img.mimeType, data: img.base64 },
        });
      }
      if (text) parts.push({ text });
      contents.push({
        role: msg.role === 'assistant' ? 'model' : 'user',
        parts,
      });
    }
  }
  if (contents.length === 0) {
    contents.push({ role: 'user', parts: [{ text: '' }] });
  }
  const config: { systemInstruction?: string; abortSignal?: AbortSignal } = {};
  if (systemTexts.length > 0) {
    config.systemInstruction = systemTexts.join('\n\n');
  }
  if (abortSignal) {
    config.abortSignal = abortSignal;
  }
  return {
    model: model.replace(/^models\//, ''),
    contents,
    config: Object.keys(config).length > 0 ? config : undefined,
  };
}

function isInteractionsOnlyError(err: unknown): boolean {
  const msg = err instanceof Error ? err.message : String(err);
  return msg.toLowerCase().includes('interactions api');
}

function isInteractionsModelName(model: string): boolean {
  const clean = model.replace(/^models\//, '').trim().toLowerCase();
  return (
    clean.startsWith('deep-research') ||
    clean.startsWith('antigravity') ||
    clean.includes('gemini-omni')
  );
}

function buildGeminiInteractionPayload(
  model: string,
  messages: ChatMessageInput[]
) {
  const cleanModel = model.replace(/^models\//, '').trim();
  const systemTexts: string[] = [];
  const turns: string[] = [];
  const lastMsg = messages[messages.length - 1];

  for (let i = 0; i < messages.length; i++) {
    const msg = messages[i];
    const text = String(msg.content || '').trim();
    if (!text) continue;
    if (msg.role === 'system') {
      systemTexts.push(text);
    } else if (messages.length > 1) {
      const label = msg.role === 'assistant' ? 'Asistente' : 'Usuario';
      turns.push(`${label}: ${text}`);
    } else {
      turns.push(text);
    }
  }

  const promptText = turns.join('\n\n') || String(lastMsg?.content || '');
  const images = lastMsg?.images || [];
  const input =
    images.length > 0
      ? [
          ...images.map((img) => ({
            type: 'image' as const,
            data: img.base64,
            mime_type: img.mimeType,
          })),
          ...(promptText ? [{ type: 'text' as const, text: promptText }] : []),
        ]
      : promptText;

  const lower = cleanModel.toLowerCase();
  const isAgent =
    lower.startsWith('deep-research') || lower.startsWith('antigravity');

  if (isAgent) {
    return {
      agent: cleanModel,
      input,
      ...(lower.startsWith('antigravity') ? { environment: 'remote' } : {}),
      ...(systemTexts.length
        ? { system_instruction: systemTexts.join('\n\n') }
        : {}),
    };
  }

  return {
    model: cleanModel,
    input,
    ...(systemTexts.length
      ? { system_instruction: systemTexts.join('\n\n') }
      : {}),
  };
}

async function callGeminiInteractionsChat(
  ai: GoogleGenAI,
  model: string,
  messages: ChatMessageInput[]
): Promise<string> {
  const payload = buildGeminiInteractionPayload(model, messages);
  const interaction = await ai.interactions.create(
    payload as Parameters<typeof ai.interactions.create>[0]
  );
  let fullOutput = '';
  const steps = (
    interaction as {
      steps?: Array<{
        type?: string;
        content?: Array<{ type?: string; text?: string }>;
      }>;
      output_text?: string | null;
    }
  ).steps;
  if (Array.isArray(steps)) {
    for (const step of steps) {
      if (step.type === 'model_output' && Array.isArray(step.content)) {
        for (const c of step.content) {
          if (c.type === 'text' && c.text) {
            fullOutput += c.text;
          }
        }
      }
    }
  }
  const finalOutput =
    fullOutput ||
    String((interaction as { output_text?: string | null }).output_text || '');
  if (!finalOutput.trim()) {
    throw new Error('Gemini Interactions devolvió una respuesta vacía.');
  }
  return finalOutput;
}

async function* streamGeminiInteractions(
  ai: GoogleGenAI,
  model: string,
  messages: ChatMessageInput[]
): AsyncGenerator<string> {
  const payload = {
    ...buildGeminiInteractionPayload(model, messages),
    stream: true,
  };
  const stream = await ai.interactions.create(
    payload as Parameters<typeof ai.interactions.create>[0]
  );
  let emitted = false;
  for await (const event of stream as AsyncIterable<{
    event_type?: string;
    delta?: { type?: string; text?: string };
  }>) {
    if (
      event.event_type === 'step.delta' &&
      event.delta?.type === 'text' &&
      event.delta.text
    ) {
      emitted = true;
      yield event.delta.text;
    }
  }
  if (!emitted) {
    throw new Error('Gemini Interactions devolvió un stream vacío.');
  }
}

function toAnthropicMessages(messages: ChatMessageInput[]) {
  const systemTexts: string[] = [];
  const filtered: Array<{
    role: 'user' | 'assistant';
    content:
      | string
      | Array<
          | { type: 'text'; text: string }
          | {
              type: 'image';
              source: { type: 'base64'; media_type: string; data: string };
            }
        >;
  }> = [];
  for (const m of normalizeConversationMessages(messages)) {
    if (m.role === 'system') {
      if (m.content.trim()) systemTexts.push(m.content);
    } else if (m.images && m.images.length > 0) {
      const blocks: Array<
        | { type: 'text'; text: string }
        | {
            type: 'image';
            source: { type: 'base64'; media_type: string; data: string };
          }
      > = m.images.map((img) => ({
        type: 'image',
        source: {
          type: 'base64',
          media_type: img.mimeType,
          data: img.base64,
        },
      }));
      if (m.content) blocks.push({ type: 'text', text: m.content });
      filtered.push({
        role: m.role === 'assistant' ? 'assistant' : 'user',
        content: blocks,
      });
    } else {
      filtered.push({
        role: m.role === 'assistant' ? 'assistant' : 'user',
        content: m.content,
      });
    }
  }
  return { systemTexts, filtered };
}

function toOpenAIMessages(messages: ChatMessageInput[]) {
  return normalizeConversationMessages(messages).map((m) => {
    if (m.images && m.images.length > 0 && m.role === 'user') {
      return {
        role: m.role,
        content: [
          { type: 'text', text: m.content },
          ...m.images.map((img) => ({
            type: 'image_url',
            image_url: { url: `data:${img.mimeType};base64,${img.base64}` },
          })),
        ],
      };
    }
    return { role: m.role, content: m.content };
  });
}

function toOllamaMessages(messages: ChatMessageInput[]) {
  return normalizeConversationMessages(messages).map((m) => ({
    role: m.role,
    content: m.content,
    ...(m.images && m.images.length > 0
      ? { images: m.images.map((img) => img.base64) }
      : {}),
  }));
}

function formatGeminiError(err: unknown, modelName?: string): Error {
  const msg = err instanceof Error ? err.message : String(err);
  const cleanModel = (modelName || '').replace(/^models\//, '').trim();
  const isZeroLimitFreeTier =
    /limit:\s*0\b/i.test(msg) &&
    (/free_tier|freetier|free tier/i.test(msg) || msg.includes('429'));
  if (isZeroLimitFreeTier) {
    return new Error(
      `El modelo "${cleanModel || 'seleccionado'}" tiene límite 0 en el plan gratuito de Gemini (requiere plan de pago / facturación habilitada). Para usar Gemini GRATIS sin pagar, cambia el modelo a "gemini-3.5-flash-lite" o "gemini-4-hydrogen" en Proveedores. (${msg})`
    );
  }
  if (
    msg.includes('RESOURCE_EXHAUSTED') ||
    msg.includes('429') ||
    msg.toLowerCase().includes('quota')
  ) {
    return new Error(
      `Cuota agotada en Gemini (429): esta API Key alcanzó su límite gratuito por minuto o día. Cambia a otra API Key o espera a que se reinicie el límite. (${msg})`
    );
  }
  if (isTransientHighDemandError(msg)) {
    return new Error(
      `Saturación temporal en Gemini (503): el modelo "${cleanModel || 'seleccionado'}" tiene alta demanda en este momento. Tu API Key está bien; vuelve a intentar en unos segundos o prueba con "gemini-4-hydrogen". (${msg})`
    );
  }
  if (msg.includes('API_KEY_INVALID') || msg.includes('API key not valid')) {
    return new Error(
      'API Key de Gemini inválida o no configurada. Verifica GEMINI_API_KEY en Settings > Secrets o ingresa una clave válida en la pestaña Proveedores.'
    );
  }
  if (msg.includes('PERMISSION_DENIED') || msg.includes('403')) {
    return new Error(
      `Permiso denegado en Gemini (403). Verifica tu API Key en Settings > Secrets o en Proveedores. ${msg}`
    );
  }
  if (msg.toLowerCase().includes('interactions api')) {
    return new Error(
      `Este modelo solo soporta la Interactions API de Gemini y no chat estándar. Selecciona un modelo de chat como "gemini-3.5-flash-lite" o "gemini-4-hydrogen" en Proveedores. (${msg})`
    );
  }
  if (msg.includes('NOT_FOUND') || msg.includes('is not found') || msg.includes('no longer available')) {
    return new Error(
      `Modelo no disponible en Gemini (404). Pulsa "Ver modelos" o usa un modelo activo como "gemini-3.5-flash-lite" o "gemini-4-hydrogen". (${msg})`
    );
  }
  return err instanceof Error ? err : new Error(msg);
}

async function callProviderChat(
  name: string,
  config: ProviderConfig,
  messages: ChatMessageInput[],
  externalSignal?: AbortSignal
): Promise<string> {
  throwIfAborted(externalSignal);
  const validatedUrl = validateEndpointUrl(config.url);
  const ptype = resolveProviderType(name, config);

  const cleanKey = sanitizeApiKey(config.key);

  if (
    ptype !== 'ollama' &&
    !isLocalLoopbackUrl(validatedUrl) &&
    !cleanKey
  ) {
    throw new Error(`Configuración incompleta: ${name}`);
  }

  if (ptype === 'gemini') {
    const ai = createGeminiClient(cleanKey, validatedUrl);
    if (isInteractionsModelName(config.model)) {
      try {
        return await readWithIdleTimeout(
          callGeminiInteractionsChat(ai, config.model, messages),
          30_000,
          externalSignal
        );
      } catch (err: unknown) {
        throw formatGeminiError(err, config.model);
      }
    }
    const { controller, cleanup } = createLinkedController(28_000, externalSignal);
    try {
      const response = await ai.models.generateContent(
        buildGeminiSdkArgs(config.model, messages, controller.signal)
      );
      const text = response.text || '';
      if (!text.trim()) throw new Error('Gemini devolvió una respuesta vacía.');
      return text;
    } catch (err: unknown) {
      throwIfAborted(externalSignal);
      const errMsg = err instanceof Error ? err.message : String(err);
      const cleanModel = config.model.replace(/^models\//, '');
      if (
        cleanModel === 'gemini-2.5-flash' &&
        (errMsg.includes('NOT_FOUND') ||
          errMsg.includes('no longer available') ||
          errMsg.includes('is not found'))
      ) {
        const { controller: fbCtrl, cleanup: fbClean } = createLinkedController(
          25_000,
          externalSignal
        );
        try {
          const fallbackRes = await ai.models.generateContent(
            buildGeminiSdkArgs('gemini-3.5-flash-lite', messages, fbCtrl.signal)
          );
          const fallbackText = fallbackRes.text || '';
          if (fallbackText.trim()) return fallbackText;
        } catch (fallbackErr: unknown) {
          throw formatGeminiError(fallbackErr, 'gemini-3.5-flash-lite');
        } finally {
          fbClean();
        }
      }
      if (isTransientHighDemandError(errMsg)) {
        const altModel =
          cleanModel === 'gemini-4-hydrogen'
            ? 'gemini-3.5-flash-lite'
            : 'gemini-4-hydrogen';
        await sleep(500, externalSignal);
        const { controller: altCtrl, cleanup: altClean } = createLinkedController(
          20_000,
          externalSignal
        );
        try {
          const altRes = await ai.models.generateContent(
            buildGeminiSdkArgs(altModel, messages, altCtrl.signal)
          );
          const altText = altRes.text || '';
          if (altText.trim()) return altText;
        } catch {
          // fall through to original formatted error
        } finally {
          altClean();
        }
      }
      if (isInteractionsOnlyError(err)) {
        try {
          return await readWithIdleTimeout(
            callGeminiInteractionsChat(ai, config.model, messages),
            30_000,
            externalSignal
          );
        } catch (interErr: unknown) {
          throw formatGeminiError(interErr, config.model);
        }
      }
      throw formatGeminiError(err, config.model);
    } finally {
      cleanup();
    }
  }

  if (ptype === 'anthropic') {
    const { systemTexts, filtered } = toAnthropicMessages(messages);
    const payload: Record<string, unknown> = {
      model: config.model,
      max_tokens: 4096,
      messages: filtered.length ? filtered : [{ role: 'user', content: '' }],
    };
    if (systemTexts.length > 0) {
      payload.system = systemTexts.join('\n\n');
    }
    const res = await fetchWithTimeout(
      validatedUrl,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'x-api-key': cleanKey,
          'anthropic-version': '2023-06-01',
        },
        body: JSON.stringify(payload),
      },
      28_000,
      externalSignal
    );
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      if (res.status === 401 || res.status === 403) {
        throw new Error(formatAuthError(res.status, detail, name, validatedUrl));
      }
      throw new Error(`Error HTTP ${res.status}: ${detail}`);
    }
    const json = await readUpstreamJson<{
      content?: Array<{ type?: string; text?: string }>;
    }>(res, name);
    const text = (json.content || [])
      .filter((b) => b.type === 'text' && typeof b.text === 'string')
      .map((b) => b.text)
      .join('');
    if (!text.trim()) throw new Error('Anthropic devolvió una respuesta vacía.');
    return text;
  }

  if (ptype === 'ollama') {
    const res = await fetchWithTimeout(
      validatedUrl,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        body: JSON.stringify({
          model: config.model,
          messages: toOllamaMessages(messages),
          stream: false,
        }),
      },
      90_000,
      externalSignal
    );
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      throw new Error(`Error HTTP ${res.status} en Ollama: ${detail}`);
    }
    const json = await readUpstreamJson<{ message?: { content?: string } }>(
      res,
      name
    );
    const text = json.message?.content || '';
    if (!text.trim()) throw new Error('Ollama devolvió una respuesta vacía.');
    return text;
  }

  // openai_compatible
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  };
  if (cleanKey) {
    headers.Authorization = `Bearer ${cleanKey}`;
  }
  const res = await fetchWithTimeout(
    validatedUrl,
    {
      method: 'POST',
      headers,
      body: JSON.stringify({
        model: config.model,
        messages: toOpenAIMessages(messages),
      }),
    },
    28_000,
    externalSignal
  );
  if (!res.ok) {
    const detail = (await res.text()).slice(0, 500);
    if (res.status === 401 || res.status === 403) {
      throw new Error(formatAuthError(res.status, detail, name, validatedUrl));
    }
    throw new Error(formatOpenAICompatibleHttpError(res.status, detail, validatedUrl));
  }
  const json = await readUpstreamJson<{
    choices?: Array<{ message?: { content?: string } }>;
  }>(res, name);
  const content = json.choices?.[0]?.message?.content;
  if (typeof content !== 'string' || !content.trim()) {
    throw new Error('El proveedor devolvió una respuesta vacía.');
  }
  return content;
}

async function* iterateGeminiWithIdleTimeout(
  stream: AsyncIterable<{ text?: string }>,
  idleTimeoutMs = 25_000,
  externalSignal?: AbortSignal
): AsyncGenerator<string> {
  const iterator = stream[Symbol.asyncIterator]();
  try {
    while (true) {
      const next = await readWithIdleTimeout(
        iterator.next(),
        idleTimeoutMs,
        externalSignal
      );
      if (next.done) break;
      const text = next.value?.text;
      if (text) yield text;
    }
  } finally {
    await iterator.return?.().catch(() => {});
  }
}

async function* callProviderStream(
  name: string,
  config: ProviderConfig,
  messages: ChatMessageInput[],
  externalSignal?: AbortSignal
): AsyncGenerator<string> {
  throwIfAborted(externalSignal);
  const validatedUrl = validateEndpointUrl(config.url);
  const ptype = resolveProviderType(name, config);
  const cleanKey = sanitizeApiKey(config.key);

  if (
    ptype !== 'ollama' &&
    !isLocalLoopbackUrl(validatedUrl) &&
    !cleanKey
  ) {
    throw new Error(`Configuración incompleta: ${name}`);
  }

  if (ptype === 'gemini') {
    const ai = createGeminiClient(cleanKey, validatedUrl);
    if (isInteractionsModelName(config.model)) {
      try {
        yield* streamGeminiInteractions(ai, config.model, messages);
        return;
      } catch (err: unknown) {
        throw formatGeminiError(err, config.model);
      }
    }
    let emitted = false;
    const { controller, timedOut, cleanup } = createLinkedController(
      35_000,
      externalSignal
    );
    try {
      const stream = await readWithIdleTimeout(
        ai.models.generateContentStream(
          buildGeminiSdkArgs(config.model, messages, controller.signal)
        ),
        22_000,
        externalSignal
      );
      for await (const text of iterateGeminiWithIdleTimeout(
        stream,
        25_000,
        externalSignal
      )) {
        emitted = true;
        yield text;
      }
      if (!emitted) throw new Error('Gemini devolvió un stream vacío.');
      return;
    } catch (err: unknown) {
      throwIfAborted(externalSignal);
      const errMsg = timedOut()
        ? 'Tiempo de espera agotado en Gemini (25s).'
        : err instanceof Error
          ? err.message
          : String(err);
      const cleanModel = config.model.replace(/^models\//, '');
      if (
        !emitted &&
        cleanModel === 'gemini-2.5-flash' &&
        (errMsg.includes('NOT_FOUND') ||
          errMsg.includes('no longer available') ||
          errMsg.includes('is not found'))
      ) {
        const { controller: fbCtrl, cleanup: fbClean } = createLinkedController(
          25_000,
          externalSignal
        );
        try {
          const fallbackStream = await readWithIdleTimeout(
            ai.models.generateContentStream(
              buildGeminiSdkArgs('gemini-3.5-flash-lite', messages, fbCtrl.signal)
            ),
            20_000,
            externalSignal
          );
          for await (const text of iterateGeminiWithIdleTimeout(
            fallbackStream,
            25_000,
            externalSignal
          )) {
            emitted = true;
            yield text;
          }
          if (emitted) return;
        } catch (fallbackErr: unknown) {
          throw formatGeminiError(fallbackErr, 'gemini-3.5-flash-lite');
        } finally {
          fbClean();
        }
      }
      if (!emitted && isTransientHighDemandError(errMsg)) {
        const altModel =
          cleanModel === 'gemini-4-hydrogen'
            ? 'gemini-3.5-flash-lite'
            : 'gemini-4-hydrogen';
        await sleep(500, externalSignal);
        const { controller: altCtrl, cleanup: altClean } = createLinkedController(
          22_000,
          externalSignal
        );
        try {
          const altStream = await readWithIdleTimeout(
            ai.models.generateContentStream(
              buildGeminiSdkArgs(altModel, messages, altCtrl.signal)
            ),
            18_000,
            externalSignal
          );
          for await (const text of iterateGeminiWithIdleTimeout(
            altStream,
            22_000,
            externalSignal
          )) {
            emitted = true;
            yield text;
          }
          if (emitted) return;
        } catch {
          // fall through to formatted error
        } finally {
          altClean();
        }
      }
      if (!emitted && isInteractionsOnlyError(err)) {
        try {
          yield* streamGeminiInteractions(ai, config.model, messages);
          return;
        } catch (interErr: unknown) {
          throw formatGeminiError(interErr, config.model);
        }
      }
      if (timedOut()) {
        throw new Error(errMsg);
      }
      throw formatGeminiError(err, config.model);
    } finally {
      cleanup();
    }
  }

  if (ptype === 'anthropic') {
    const { systemTexts, filtered } = toAnthropicMessages(messages);
    const payload: Record<string, unknown> = {
      model: config.model,
      max_tokens: 4096,
      stream: true,
      messages: filtered.length ? filtered : [{ role: 'user', content: '' }],
    };
    if (systemTexts.length > 0) payload.system = systemTexts.join('\n\n');
    const res = await fetchWithTimeout(
      validatedUrl,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
          'x-api-key': cleanKey,
          'anthropic-version': '2023-06-01',
        },
        body: JSON.stringify(payload),
      },
      28_000,
      externalSignal
    );
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      if (res.status === 401 || res.status === 403) {
        throw new Error(formatAuthError(res.status, detail, name, validatedUrl));
      }
      throw new Error(`Error HTTP ${res.status}: ${detail}`);
    }
    let emitted = false;
    for await (const line of iterateLines(res.body, 28_000, externalSignal)) {
      if (!line.startsWith('data:')) continue;
      const dataStr = line.slice(5).trim();
      if (!dataStr || dataStr === '[DONE]') continue;
      try {
        const event = JSON.parse(dataStr) as {
          type?: string;
          delta?: { text?: string };
        };
        if (event.type === 'content_block_delta') {
          const chunk = event.delta?.text || '';
          if (chunk) {
            emitted = true;
            yield chunk;
          }
        }
      } catch {
        continue;
      }
    }
    if (!emitted) throw new Error('Anthropic devolvió un stream vacío.');
    return;
  }

  if (ptype === 'ollama') {
    const res = await fetchWithTimeout(
      validatedUrl,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Accept: 'application/json',
        },
        body: JSON.stringify({
          model: config.model,
          messages: toOllamaMessages(messages),
          stream: true,
        }),
      },
      90_000,
      externalSignal
    );
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      throw new Error(`Error HTTP ${res.status} en Ollama: ${detail}`);
    }
    let emitted = false;
    for await (const line of iterateLines(res.body, 45_000, externalSignal)) {
      if (!line) continue;
      try {
        const event = JSON.parse(line) as {
          message?: { content?: string };
          done?: boolean;
        };
        const chunk = event.message?.content || '';
        if (chunk) {
          emitted = true;
          yield chunk;
        }
        if (event.done) break;
      } catch {
        continue;
      }
    }
    if (!emitted) throw new Error('Ollama devolvió un stream vacío.');
    return;
  }

  // openai_compatible
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  };
  if (cleanKey) {
    headers.Authorization = `Bearer ${cleanKey}`;
  }
  const res = await fetchWithTimeout(
    validatedUrl,
    {
      method: 'POST',
      headers,
      body: JSON.stringify({
        model: config.model,
        messages: toOpenAIMessages(messages),
        stream: true,
      }),
    },
    28_000,
    externalSignal
  );
  if (!res.ok) {
    const detail = (await res.text()).slice(0, 500);
    if (res.status === 401 || res.status === 403) {
      throw new Error(formatAuthError(res.status, detail, name, validatedUrl));
    }
    throw new Error(formatOpenAICompatibleHttpError(res.status, detail, validatedUrl));
  }
  const contentType = (res.headers.get('content-type') || '').toLowerCase();
  if (
    contentType.includes('application/json') &&
    !contentType.includes('text/event-stream')
  ) {
    const json = await readUpstreamJson<{
      choices?: Array<{ message?: { content?: string } }>;
    }>(res, name);
    const text = json.choices?.[0]?.message?.content;
    if (typeof text !== 'string' || !text.trim()) {
      throw new Error('El proveedor devolvió una respuesta vacía.');
    }
    yield text;
    return;
  }

  let emitted = false;
  for await (const line of iterateLines(res.body, 28_000, externalSignal)) {
    if (!line) continue;
    if (line.startsWith('data:')) {
      const dataStr = line.slice(5).trim();
      if (dataStr === '[DONE]') break;
      try {
        const event = JSON.parse(dataStr) as {
          choices?: Array<{
            delta?: { content?: string };
            message?: { content?: string };
          }>;
        };
        const choice = event.choices?.[0];
        const chunk = choice?.delta?.content ?? choice?.message?.content;
        if (typeof chunk === 'string' && chunk) {
          emitted = true;
          yield chunk;
        }
      } catch {
        continue;
      }
    } else if (line.startsWith('{') && !emitted) {
      try {
        const event = JSON.parse(line) as {
          choices?: Array<{ message?: { content?: string } }>;
        };
        const chunk = event.choices?.[0]?.message?.content || '';
        if (chunk) {
          emitted = true;
          yield chunk;
        }
      } catch {
        continue;
      }
    }
  }
  if (!emitted) throw new Error('El proveedor devolvió un stream vacío.');
}

// --- Provider Store & AIRouter ---

export class ProviderRegistry {
  private providers = new Map<string, ProviderConfig>();

  constructor() {
    this.seedDefaults();
  }

  private seedDefaults() {
    const defaults: Array<[string, number]> = [
      ['Groq', 10],
      ['Gemini', 20],
      ['OpenRouter', 30],
      ['Mistral', 40],
      ['NVIDIA NIM', 50],
      ['Cohere', 60],
      ['OpenAI', 70],
      ['DeepSeek', 80],
      ['Anthropic', 90],
      ['Cerebras', 100],
    ];
    for (const [name, priority] of defaults) {
      const preset = PROVIDER_PRESETS[name];
      const envKey = preset.envVar ? process.env[preset.envVar] || '' : '';
      this.providers.set(name, {
        type: preset.type,
        url: preset.url,
        model: preset.model,
        key: sanitizeApiKey(envKey),
        enabled: true,
        priority,
        compatible: true,
      });
    }
  }

  private sanitizeBackupKeys(
    raw: BackupKeyEntry[] | undefined,
    activeKey: string
  ): BackupKeyEntry[] {
    if (!Array.isArray(raw)) return [];
    const seen = new Set<string>();
    if (activeKey) seen.add(activeKey);
    const cleaned: BackupKeyEntry[] = [];
    for (const item of raw) {
      if (!item || typeof item !== 'object') continue;
      const k = sanitizeApiKey(item.key);
      if (!k || seen.has(k)) continue;
      seen.add(k);
      cleaned.push({
        label: String(item.label || `Respaldo ${cleaned.length + 1}`)
          .trim()
          .slice(0, 60),
        key: k,
        exhausted: Boolean(item.exhausted),
      });
      if (cleaned.length >= 10) break;
    }
    return cleaned;
  }

  listPublic(): PublicProviderConfig[] {
    const items: PublicProviderConfig[] = [];
    for (const [name, cfg] of this.providers.entries()) {
      const preset = PROVIDER_PRESETS[name];
      const envKey = preset?.envVar
        ? sanitizeApiKey(process.env[preset.envVar] || '')
        : '';
      items.push({
        name,
        type: cfg.type,
        url: cfg.url,
        model: cfg.model,
        hasKey: Boolean(cfg.key),
        keyPreview: maskApiKey(cfg.key),
        backupKeys: (cfg.backupKeys || []).map((b) => ({
          label: b.label,
          keyPreview: maskApiKey(b.key),
          exhausted: Boolean(b.exhausted),
        })),
        enabled: cfg.enabled,
        priority: cfg.priority,
        source: envKey && cfg.key === envKey ? 'env' : 'session',
      });
    }
    return items.sort(
      (a, b) => a.priority - b.priority || a.name.localeCompare(b.name)
    );
  }

  get(name: string): ProviderConfig | undefined {
    return this.providers.get(name);
  }

  upsert(
    name: string,
    input: {
      oldName?: string;
      type: ProviderType;
      url: string;
      model: string;
      key?: string;
      backupKeys?: BackupKeyEntry[];
      keepExistingKey?: boolean;
      enabled: boolean;
      priority: number;
    }
  ) {
    const cleanName = String(name || '').trim();
    const cleanUrl = validateEndpointUrl(input.url);
    const cleanModel = String(input.model || '').trim();
    if (!cleanName || !cleanUrl || !cleanModel) {
      throw new Error('Nombre, endpoint y modelo son obligatorios.');
    }

    const oldName = input.oldName?.trim();
    if (oldName && oldName !== cleanName && this.providers.has(cleanName)) {
      throw new Error('Ya existe un proveedor con ese nombre.');
    }
    if (!oldName && this.providers.has(cleanName) && !input.keepExistingKey && input.key === undefined) {
      throw new Error('Ya existe un proveedor con ese nombre.');
    }

    const prev = oldName ? this.providers.get(oldName) : this.providers.get(cleanName);
    if (oldName && oldName !== cleanName) {
      this.providers.delete(oldName);
    }

    const sanitizedInputKey = sanitizeApiKey(input.key);
    const nextKey =
      input.keepExistingKey && !sanitizedInputKey
        ? sanitizeApiKey(prev?.key || '')
        : sanitizedInputKey;

    const rawBackups =
      input.backupKeys !== undefined ? input.backupKeys : prev?.backupKeys;
    const nextBackupKeys = this.sanitizeBackupKeys(rawBackups, nextKey);

    this.providers.set(cleanName, {
      type: input.type || 'auto',
      url: cleanUrl,
      model: cleanModel,
      key: nextKey,
      backupKeys: nextBackupKeys,
      enabled: Boolean(input.enabled),
      priority: Math.max(1, Math.min(999, Number(input.priority) || 100)),
      compatible: true,
    });
  }

  rotateKey(
    name: string,
    options: {
      newKey?: string;
      backupIndex?: number;
      label?: string;
      archiveOldKey?: boolean;
      markOldExhausted?: boolean;
      reactivateBackupIndex?: number;
      deleteBackupIndex?: number;
    }
  ): { provider: string; keyPreview: string } {
    const cfg = this.providers.get(name);
    if (!cfg) {
      throw new Error(`Proveedor "${name}" no encontrado.`);
    }
    const backups = [...(cfg.backupKeys || [])];

    if (typeof options.deleteBackupIndex === 'number') {
      if (options.deleteBackupIndex >= 0 && options.deleteBackupIndex < backups.length) {
        backups.splice(options.deleteBackupIndex, 1);
      }
      cfg.backupKeys = backups;
      return { provider: name, keyPreview: maskApiKey(cfg.key) };
    }

    if (typeof options.reactivateBackupIndex === 'number') {
      const target = backups[options.reactivateBackupIndex];
      if (target) {
        target.exhausted = false;
      }
      cfg.backupKeys = backups;
      return { provider: name, keyPreview: maskApiKey(cfg.key) };
    }

    if (typeof options.backupIndex === 'number') {
      const idx = options.backupIndex;
      const chosen = backups[idx];
      if (!chosen) {
        throw new Error('La clave de respaldo seleccionada no existe.');
      }
      backups.splice(idx, 1);
      const oldKey = sanitizeApiKey(cfg.key);
      if (oldKey && options.archiveOldKey !== false) {
        backups.unshift({
          label: options.markOldExhausted ? 'Anterior (agotada)' : 'Anterior',
          key: oldKey,
          exhausted: Boolean(options.markOldExhausted),
        });
      }
      cfg.key = sanitizeApiKey(chosen.key);
      cfg.backupKeys = this.sanitizeBackupKeys(backups, cfg.key);
      cfg.enabled = true;
      return { provider: name, keyPreview: maskApiKey(cfg.key) };
    }

    const cleanNewKey = sanitizeApiKey(options.newKey);
    if (!cleanNewKey) {
      throw new Error('Ingresa una nueva API Key válida.');
    }
    const oldKey = sanitizeApiKey(cfg.key);
    if (oldKey && oldKey !== cleanNewKey && options.archiveOldKey !== false) {
      backups.unshift({
        label:
          options.label?.trim() ||
          (options.markOldExhausted ? 'Anterior (agotada)' : 'Respaldo'),
        key: oldKey,
        exhausted: Boolean(options.markOldExhausted),
      });
    }
    cfg.key = cleanNewKey;
    cfg.backupKeys = this.sanitizeBackupKeys(backups, cfg.key);
    cfg.enabled = true;
    return { provider: name, keyPreview: maskApiKey(cfg.key) };
  }

  delete(name: string): boolean {
    return this.providers.delete(name);
  }

  availableProviders(): string[] {
    const list: Array<[string, ProviderConfig]> = [];
    for (const [name, cfg] of this.providers.entries()) {
      if (!cfg.enabled) continue;
      if (!cfg.url || !cfg.model) continue;
      const ptype = resolveProviderType(name, cfg);
      const hasAnyBackup = (cfg.backupKeys || []).some(
        (b) => !b.exhausted && Boolean(b.key)
      );
      if (cfg.key || hasAnyBackup || ptype === 'ollama' || isLocalLoopbackUrl(cfg.url)) {
        list.push([name, cfg]);
      }
    }
    list.sort((a, b) => (a[1].priority ?? 100) - (b[1].priority ?? 100));
    return list.map(([n]) => n);
  }

  async listAvailableModels(
    name: string,
    config: {
      type: ProviderType;
      url: string;
      key?: string;
      useStoredKey?: boolean;
    }
  ): Promise<string[]> {
    const validatedUrl = validateEndpointUrl(config.url);
    const stored = this.providers.get(name);
    const sanitizedInputKey = sanitizeApiKey(config.key);
    const resolvedKey =
      sanitizedInputKey ||
      (config.useStoredKey ? sanitizeApiKey(stored?.key || '') : '');
    const ptype = resolveProviderType(name || 'custom', {
      type: config.type,
      url: validatedUrl,
    });
    if (
      ptype !== 'ollama' &&
      !isLocalLoopbackUrl(validatedUrl) &&
      !resolvedKey
    ) {
      throw new Error('Completa la API Key para consultar los modelos disponibles.');
    }

    const cleanUrl = validatedUrl.trim().replace(/\/+$/, '');
    if (ptype === 'gemini') {
      const modelsUrl = `${cleanUrl}/models`;
      const res = await fetchWithTimeout(
        modelsUrl,
        {
          method: 'GET',
          headers: {
            Accept: 'application/json',
            'x-goog-api-key': resolvedKey,
          },
        },
        20_000
      );
      if (!res.ok) {
        const detail = (await res.text()).slice(0, 400);
        if (res.status === 401 || res.status === 403) {
          throw new Error(formatAuthError(res.status, detail, name, validatedUrl));
        }
        throw new Error(`Error HTTP ${res.status}: ${detail}`);
      }
      const json = await readUpstreamJson<{
        models?: Array<{ name?: string; supportedGenerationMethods?: string[] }>;
      }>(res, name || 'Gemini');
      const excludedPatterns = [
        'embedding',
        'aqa',
        'imagen',
        'veo',
        'lyria',
        '-tts',
        'transcribe',
        '-live',
        'genie',
        'decision',
        'robotics',
        'computer-use',
        'deep-research',
        'antigravity',
        'omni',
        '-image',
        'gemini-1.',
        'gemini-2.0-',
        'gemini-2.5-flash',
      ];
      const rankGeminiModel = (id: string): number => {
        const lower = id.toLowerCase();
        if (lower === 'gemini-3.5-flash-lite') return 0;
        if (lower === 'gemini-4-hydrogen') return 1;
        if (lower.includes('flash-lite')) return 2;
        if (lower.includes('flash') && !lower.includes('pro')) return 3;
        if (lower.startsWith('gemini-3.5-')) return 4;
        if (lower.includes('-pro') || lower.includes('neon') || lower.includes('carbon') || lower.includes('argon')) return 18;
        if (lower.startsWith('gemini-')) return 8;
        return 20;
      };
      return (json.models || [])
        .filter(
          (m) =>
            Array.isArray(m.supportedGenerationMethods) &&
            m.supportedGenerationMethods.includes('generateContent')
        )
        .map((m) => String(m.name || '').replace(/^models\//, ''))
        .filter((id) => {
          if (!id) return false;
          const lower = id.toLowerCase();
          return !excludedPatterns.some((pat) => lower.includes(pat));
        })
        .sort(
          (a, b) => rankGeminiModel(a) - rankGeminiModel(b) || a.localeCompare(b)
        );
    }

    if (ptype === 'ollama') {
      const tagsUrl = cleanUrl.replace(/\/api\/chat$/, '/api/tags');
      const res = await fetchWithTimeout(
        tagsUrl,
        { method: 'GET', headers: { Accept: 'application/json' } },
        15_000
      );
      if (!res.ok) {
        const detail = (await res.text()).slice(0, 400);
        throw new Error(`Error HTTP ${res.status} en Ollama: ${detail}`);
      }
      const json = await readUpstreamJson<{ models?: Array<{ name?: string }> }>(
        res,
        'Ollama'
      );
      return (json.models || [])
        .map((m) => String(m.name || ''))
        .filter(Boolean)
        .sort();
    }

    if (ptype === 'anthropic') {
      const modelsUrl = cleanUrl.replace(/\/messages$/, '/models');
      const res = await fetchWithTimeout(
        modelsUrl,
        {
          method: 'GET',
          headers: {
            Accept: 'application/json',
            'x-api-key': resolvedKey,
            'anthropic-version': '2023-06-01',
          },
        },
        20_000
      );
      if (!res.ok) {
        const detail = (await res.text()).slice(0, 400);
        if (res.status === 401 || res.status === 403) {
          throw new Error(formatAuthError(res.status, detail, name, validatedUrl));
        }
        throw new Error(`Error HTTP ${res.status}: ${detail}`);
      }
      const json = await readUpstreamJson<{ data?: Array<{ id?: string }> }>(
        res,
        name || 'Anthropic'
      );
      return (json.data || [])
        .map((m) => String(m.id || ''))
        .filter(Boolean)
        .sort();
    }

    // openai_compatible
    const modelsUrl = cleanUrl.replace(/\/chat\/completions$|\/completions$/, '/models');
    const headers: Record<string, string> = { Accept: 'application/json' };
    if (resolvedKey) headers.Authorization = `Bearer ${resolvedKey}`;
    const res = await fetchWithTimeout(
      modelsUrl,
      { method: 'GET', headers },
      20_000
    );
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 400);
      if (res.status === 401 || res.status === 403) {
        throw new Error(formatAuthError(res.status, detail, name, validatedUrl));
      }
      throw new Error(`Error HTTP ${res.status}: ${detail}`);
    }
    const json = await readUpstreamJson<{ data?: Array<{ id?: string }> }>(
      res,
      name || 'Proveedor'
    );
    const nonChatPatterns = [
      'whisper',
      'orpheus',
      'playai',
      '-tts',
      'tts-',
      'embedding',
      'embed-',
      'moderation',
      'llama-guard',
      'prompt-guard',
      'safeguard',
      'dall-e',
      'sora',
      'transcribe',
      'rerank',
    ];
    const lowerUrl = cleanUrl.toLowerCase();
    const rankOpenAICompatModel = (id: string): number => {
      const l = id.toLowerCase();
      if (lowerUrl.includes('groq.com')) {
        if (l === 'openai/gpt-oss-120b') return 0;
        if (l === 'openai/gpt-oss-20b') return 1;
        if (l.startsWith('meta-llama/llama-4-')) return 2;
        if (l === 'llama-3.1-8b-instant') return 3;
        if (l.startsWith('qwen/')) return 4;
        if (l.startsWith('moonshotai/')) return 5;
        if (l.startsWith('groq/compound')) return 6;
        return 10;
      }
      if (lowerUrl.includes('openrouter.ai')) {
        if (l === 'openrouter/free') return 0;
        if (l.endsWith(':free')) return 1;
        return 10;
      }
      if (lowerUrl.includes('openai.com')) {
        if (l === 'gpt-4o-mini') return 0;
        if (l === 'gpt-4o') return 1;
        if (l.startsWith('gpt-4.1')) return 2;
        if (l.startsWith('gpt-')) return 3;
        return 10;
      }
      if (lowerUrl.includes('mistral.ai')) {
        if (l === 'mistral-small-latest') return 0;
        if (l.startsWith('mistral-')) return 1;
        if (l.startsWith('codestral')) return 2;
        return 10;
      }
      return 10;
    };
    return (json.data || [])
      .map((m) => String(m.id || ''))
      .filter((id) => {
        if (!id) return false;
        const lower = id.toLowerCase();
        return !nonChatPatterns.some((pat) => lower.includes(pat));
      })
      .sort(
        (a, b) =>
          rankOpenAICompatModel(a) - rankOpenAICompatModel(b) ||
          a.localeCompare(b)
      );
  }

  async testConnection(
    name: string,
    config: {
      type: ProviderType;
      url: string;
      model: string;
      key?: string;
      useStoredKey?: boolean;
    }
  ): Promise<string> {
    const validatedUrl = validateEndpointUrl(config.url);
    const stored = this.providers.get(name);
    const sanitizedInputKey = sanitizeApiKey(config.key);
    const resolvedKey =
      sanitizedInputKey ||
      (config.useStoredKey ? sanitizeApiKey(stored?.key || '') : '');
    const ptype = resolveProviderType(name || 'custom', {
      type: config.type,
      url: validatedUrl,
    });
    if (
      ptype !== 'ollama' &&
      !isLocalLoopbackUrl(validatedUrl) &&
      !resolvedKey
    ) {
      throw new Error('Completa la API Key para proveedores remotos.');
    }
    return callProviderChat(
      name || 'custom',
      {
        type: config.type || 'auto',
        url: validatedUrl,
        model: config.model.trim(),
        key: resolvedKey,
        enabled: true,
        priority: 100,
      },
      [{ role: 'user', content: 'Responde solamente: OK' }]
    );
  }

  private getKeyCandidates(
    name: string,
    cfg: ProviderConfig
  ): Array<{ key: string; backupIndex: number }> {
    const ptype = resolveProviderType(name, cfg);
    if (ptype === 'ollama' || isLocalLoopbackUrl(cfg.url)) {
      return [{ key: cfg.key || '', backupIndex: -1 }];
    }
    const candidates: Array<{ key: string; backupIndex: number }> = [];
    if (cfg.key) {
      candidates.push({ key: cfg.key, backupIndex: -1 });
    }
    (cfg.backupKeys || []).forEach((b, idx) => {
      if (!b.exhausted && b.key && b.key !== cfg.key) {
        candidates.push({ key: b.key, backupIndex: idx });
      }
    });
    return candidates;
  }

  async ask(
    messages: ChatMessageInput[],
    preferred?: string,
    signal?: AbortSignal
  ): Promise<{ provider: string; model: string; response: string }> {
    const available = this.availableProviders();
    if (preferred && available.includes(preferred)) {
      available.splice(available.indexOf(preferred), 1);
      available.unshift(preferred);
    }
    if (available.length === 0) {
      throw new Error(
        'No hay proveedores configurados. Configura una API Key en la pestaña PROVEEDORES.'
      );
    }

    const errors: string[] = [];
    for (const provider of available) {
      throwIfAborted(signal);
      const cfg = this.providers.get(provider);
      if (!cfg) continue;
      const candidates = this.getKeyCandidates(provider, cfg);
      for (const candidate of candidates) {
        try {
          const response = await callProviderChat(
            provider,
            { ...cfg, key: candidate.key },
            messages,
            signal
          );
          if (candidate.backupIndex >= 0) {
            this.rotateKey(provider, {
              backupIndex: candidate.backupIndex,
              archiveOldKey: true,
              markOldExhausted: true,
            });
          }
          return { provider, model: cfg.model, response };
        } catch (err: unknown) {
          if (signal?.aborted) throw err;
          const msg = err instanceof Error ? err.message : String(err);
          errors.push(`${provider}: ${msg}`);
          if (!isQuotaOrKeyError(msg)) {
            break;
          }
        }
      }
    }
    throw new Error(`Todos los proveedores fallaron:\n${errors.join('\n')}`);
  }

  async *askStream(
    messages: ChatMessageInput[],
    preferred?: string,
    signal?: AbortSignal
  ): AsyncGenerator<
    | { event: 'start'; provider: string; model: string }
    | {
        event: 'key_rotated';
        provider: string;
        model: string;
        backupIndex: number;
        newKeyPreview: string;
      }
    | { event: 'chunk'; provider: string; model: string; delta: string }
    | { event: 'done'; provider: string; model: string; response: string }
  > {
    const available = this.availableProviders();
    if (preferred && available.includes(preferred)) {
      available.splice(available.indexOf(preferred), 1);
      available.unshift(preferred);
    }
    if (available.length === 0) {
      throw new Error(
        'No hay proveedores configurados. Configura una API Key en la pestaña PROVEEDORES.'
      );
    }

    const errors: string[] = [];
    for (const provider of available) {
      throwIfAborted(signal);
      const cfg = this.providers.get(provider);
      if (!cfg) continue;
      const candidates = this.getKeyCandidates(provider, cfg);
      for (const candidate of candidates) {
        const chunks: string[] = [];
        try {
          yield { event: 'start', provider, model: cfg.model };
          for await (const delta of callProviderStream(
            provider,
            { ...cfg, key: candidate.key },
            messages,
            signal
          )) {
            if (delta) {
              chunks.push(delta);
              yield { event: 'chunk', provider, model: cfg.model, delta };
            }
          }
          const fullText = chunks.join('');
          if (!fullText.trim()) {
            throw new Error('El proveedor devolvió una respuesta vacía.');
          }
          if (candidate.backupIndex >= 0) {
            const rotated = this.rotateKey(provider, {
              backupIndex: candidate.backupIndex,
              archiveOldKey: true,
              markOldExhausted: true,
            });
            yield {
              event: 'key_rotated',
              provider,
              model: cfg.model,
              backupIndex: candidate.backupIndex,
              newKeyPreview: rotated.keyPreview,
            };
          }
          yield { event: 'done', provider, model: cfg.model, response: fullText };
          return;
        } catch (err: unknown) {
          if (signal?.aborted) throw err;
          const msg = err instanceof Error ? err.message : String(err);
          errors.push(`${provider}: ${msg}`);
          if (!isQuotaOrKeyError(msg) || chunks.length > 0) {
            break;
          }
        }
      }
    }
    throw new Error(`Todos los proveedores fallaron:\n${errors.join('\n')}`);
  }
}
