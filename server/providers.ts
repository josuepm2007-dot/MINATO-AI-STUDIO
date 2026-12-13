import { GoogleGenAI } from '@google/genai';
import type {
  ChatMessageInput,
  ProviderConfig,
  ProviderType,
  PublicProviderConfig,
} from './types.ts';

const LOCAL_LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '::1', '[::1]']);

export const PROVIDER_PRESETS: Record<
  string,
  { type: ProviderType; url: string; model: string; envVar?: string }
> = {
  OpenAI: {
    type: 'openai_compatible',
    url: 'https://api.openai.com/v1/chat/completions',
    model: 'gpt-4o-mini',
    envVar: 'OPENAI_API_KEY',
  },
  DeepSeek: {
    type: 'openai_compatible',
    url: 'https://api.deepseek.com/chat/completions',
    model: 'deepseek-chat',
    envVar: 'DEEPSEEK_API_KEY',
  },
  Groq: {
    type: 'openai_compatible',
    url: 'https://api.groq.com/openai/v1/chat/completions',
    model: 'llama-3.3-70b-versatile',
    envVar: 'GROQ_API_KEY',
  },
  OpenRouter: {
    type: 'openai_compatible',
    url: 'https://openrouter.ai/api/v1/chat/completions',
    model: 'openai/gpt-4o-mini',
    envVar: 'OPENROUTER_API_KEY',
  },
  Gemini: {
    type: 'gemini',
    url: 'https://generativelanguage.googleapis.com/v1beta',
    model: 'gemini-4-hydrogen',
    envVar: 'GEMINI_API_KEY',
  },
  Anthropic: {
    type: 'anthropic',
    url: 'https://api.anthropic.com/v1/messages',
    model: 'claude-3-7-sonnet-latest',
    envVar: 'ANTHROPIC_API_KEY',
  },
  Ollama: {
    type: 'ollama',
    url: 'http://127.0.0.1:11434/api/chat',
    model: 'qwen2.5-coder:7b',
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

function formatAuthError(code: number, detail: string): string {
  return `Error de autenticación (${code}): verifica tu API Key y permisos. ${detail}`.trim();
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs = 90_000
): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(url, { ...init, signal: controller.signal });
  } catch (err: unknown) {
    if (err instanceof Error && err.name === 'AbortError') {
      throw new Error(`Tiempo de espera agotado (${Math.round(timeoutMs / 1000)}s).`);
    }
    throw new Error(
      `Error de conexión: ${err instanceof Error ? err.message : String(err)}`
    );
  } finally {
    clearTimeout(timer);
  }
}

async function* iterateLines(
  body: ReadableStream<Uint8Array> | null
): AsyncGenerator<string> {
  if (!body) return;
  const reader = body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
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
    reader.releaseLock();
  }
}

// --- Provider Clients ---

function createGeminiClient(apiKey: string, validatedUrl: string) {
  const cleanUrl = validatedUrl.trim().replace(/\/+$/, '');
  const isDefaultBase =
    !cleanUrl ||
    cleanUrl === 'https://generativelanguage.googleapis.com/v1beta';
  return new GoogleGenAI({
    apiKey,
    httpOptions: {
      ...(isDefaultBase ? {} : { baseUrl: cleanUrl }),
      headers: {
        'User-Agent': 'aistudio-build',
      },
    },
  });
}

function buildGeminiSdkArgs(model: string, messages: ChatMessageInput[]) {
  const systemTexts: string[] = [];
  const contents: Array<{
    role: 'user' | 'model';
    parts: Array<
      | { text: string }
      | { inlineData: { mimeType: string; data: string } }
    >;
  }> = [];
  for (const msg of messages) {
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
  return {
    model: model.replace(/^models\//, ''),
    contents,
    config: systemTexts.length
      ? { systemInstruction: systemTexts.join('\n\n') }
      : undefined,
  };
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
  for (const m of messages) {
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
  return messages.map((m) => {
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
  return messages.map((m) => ({
    role: m.role,
    content: m.content,
    ...(m.images && m.images.length > 0
      ? { images: m.images.map((img) => img.base64) }
      : {}),
  }));
}

function formatGeminiError(err: unknown): Error {
  const msg = err instanceof Error ? err.message : String(err);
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
  return err instanceof Error ? err : new Error(msg);
}

async function callProviderChat(
  name: string,
  config: ProviderConfig,
  messages: ChatMessageInput[]
): Promise<string> {
  const validatedUrl = validateEndpointUrl(config.url);
  const ptype = resolveProviderType(name, config);

  if (
    ptype !== 'ollama' &&
    !isLocalLoopbackUrl(validatedUrl) &&
    !config.key
  ) {
    throw new Error(`Configuración incompleta: ${name}`);
  }

  if (ptype === 'gemini') {
    try {
      const ai = createGeminiClient(config.key, validatedUrl);
      const response = await ai.models.generateContent(
        buildGeminiSdkArgs(config.model, messages)
      );
      const text = response.text || '';
      if (!text.trim()) throw new Error('Gemini devolvió una respuesta vacía.');
      return text;
    } catch (err: unknown) {
      throw formatGeminiError(err);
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
    const res = await fetchWithTimeout(validatedUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        'x-api-key': config.key,
        'anthropic-version': '2023-06-01',
      },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      if (res.status === 401 || res.status === 403) {
        throw new Error(formatAuthError(res.status, detail));
      }
      throw new Error(`Error HTTP ${res.status}: ${detail}`);
    }
    const json = (await res.json()) as {
      content?: Array<{ type?: string; text?: string }>;
    };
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
      120_000
    );
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      throw new Error(`Error HTTP ${res.status} en Ollama: ${detail}`);
    }
    const json = (await res.json()) as { message?: { content?: string } };
    const text = json.message?.content || '';
    if (!text.trim()) throw new Error('Ollama devolvió una respuesta vacía.');
    return text;
  }

  // openai_compatible
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  };
  if (config.key) {
    headers.Authorization = `Bearer ${config.key}`;
  }
  const res = await fetchWithTimeout(validatedUrl, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      model: config.model,
      messages: toOpenAIMessages(messages),
    }),
  });
  if (!res.ok) {
    const detail = (await res.text()).slice(0, 500);
    if (res.status === 401 || res.status === 403) {
      throw new Error(formatAuthError(res.status, detail));
    }
    throw new Error(`Error HTTP ${res.status}: ${detail}`);
  }
  const json = (await res.json()) as {
    choices?: Array<{ message?: { content?: string } }>;
  };
  const content = json.choices?.[0]?.message?.content;
  if (typeof content !== 'string' || !content.trim()) {
    throw new Error('El proveedor devolvió una respuesta vacía.');
  }
  return content;
}

async function* callProviderStream(
  name: string,
  config: ProviderConfig,
  messages: ChatMessageInput[]
): AsyncGenerator<string> {
  const validatedUrl = validateEndpointUrl(config.url);
  const ptype = resolveProviderType(name, config);

  if (
    ptype !== 'ollama' &&
    !isLocalLoopbackUrl(validatedUrl) &&
    !config.key
  ) {
    throw new Error(`Configuración incompleta: ${name}`);
  }

  if (ptype === 'gemini') {
    try {
      const ai = createGeminiClient(config.key, validatedUrl);
      const stream = await ai.models.generateContentStream(
        buildGeminiSdkArgs(config.model, messages)
      );
      let emitted = false;
      for await (const chunk of stream) {
        const text = chunk.text;
        if (text) {
          emitted = true;
          yield text;
        }
      }
      if (!emitted) throw new Error('Gemini devolvió un stream vacío.');
      return;
    } catch (err: unknown) {
      throw formatGeminiError(err);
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
    const res = await fetchWithTimeout(validatedUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        'x-api-key': config.key,
        'anthropic-version': '2023-06-01',
      },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      if (res.status === 401 || res.status === 403) {
        throw new Error(formatAuthError(res.status, detail));
      }
      throw new Error(`Error HTTP ${res.status}: ${detail}`);
    }
    let emitted = false;
    for await (const line of iterateLines(res.body)) {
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
      120_000
    );
    if (!res.ok) {
      const detail = (await res.text()).slice(0, 500);
      throw new Error(`Error HTTP ${res.status} en Ollama: ${detail}`);
    }
    let emitted = false;
    for await (const line of iterateLines(res.body)) {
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
  if (config.key) {
    headers.Authorization = `Bearer ${config.key}`;
  }
  const res = await fetchWithTimeout(validatedUrl, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      model: config.model,
      messages: toOpenAIMessages(messages),
      stream: true,
    }),
  });
  if (!res.ok) {
    const detail = (await res.text()).slice(0, 500);
    if (res.status === 401 || res.status === 403) {
      throw new Error(formatAuthError(res.status, detail));
    }
    throw new Error(`Error HTTP ${res.status}: ${detail}`);
  }
  const contentType = (res.headers.get('content-type') || '').toLowerCase();
  if (
    contentType.includes('application/json') &&
    !contentType.includes('text/event-stream')
  ) {
    const json = (await res.json()) as {
      choices?: Array<{ message?: { content?: string } }>;
    };
    const text = json.choices?.[0]?.message?.content;
    if (typeof text !== 'string' || !text.trim()) {
      throw new Error('El proveedor devolvió una respuesta vacía.');
    }
    yield text;
    return;
  }

  let emitted = false;
  for await (const line of iterateLines(res.body)) {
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
      ['Gemini', 10],
      ['OpenAI', 20],
      ['DeepSeek', 30],
      ['Groq', 40],
      ['OpenRouter', 50],
      ['Anthropic', 60],
    ];
    for (const [name, priority] of defaults) {
      const preset = PROVIDER_PRESETS[name];
      const envKey = preset.envVar ? process.env[preset.envVar] || '' : '';
      this.providers.set(name, {
        type: preset.type,
        url: preset.url,
        model: preset.model,
        key: envKey.trim(),
        enabled: true,
        priority,
        compatible: true,
      });
    }
  }

  listPublic(): PublicProviderConfig[] {
    const items: PublicProviderConfig[] = [];
    for (const [name, cfg] of this.providers.entries()) {
      const preset = PROVIDER_PRESETS[name];
      const envKey = preset?.envVar ? (process.env[preset.envVar] || '').trim() : '';
      items.push({
        name,
        type: cfg.type,
        url: cfg.url,
        model: cfg.model,
        hasKey: Boolean(cfg.key),
        enabled: cfg.enabled,
        priority: cfg.priority,
        source: envKey && cfg.key === envKey ? 'env' : 'session',
      });
    }
    return items.sort((a, b) => a.name.localeCompare(b.name));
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

    const nextKey =
      input.keepExistingKey && !input.key
        ? prev?.key || ''
        : String(input.key || '').trim();

    this.providers.set(cleanName, {
      type: input.type || 'auto',
      url: cleanUrl,
      model: cleanModel,
      key: nextKey,
      enabled: Boolean(input.enabled),
      priority: Math.max(1, Math.min(999, Number(input.priority) || 100)),
      compatible: true,
    });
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
      if (cfg.key || ptype === 'ollama' || isLocalLoopbackUrl(cfg.url)) {
        list.push([name, cfg]);
      }
    }
    list.sort((a, b) => (a[1].priority ?? 100) - (b[1].priority ?? 100));
    return list.map(([n]) => n);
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
    const resolvedKey =
      config.key?.trim() || (config.useStoredKey ? stored?.key || '' : '');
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

  async ask(
    messages: ChatMessageInput[],
    preferred?: string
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
      const cfg = this.providers.get(provider);
      if (!cfg) continue;
      try {
        const response = await callProviderChat(provider, cfg, messages);
        return { provider, model: cfg.model, response };
      } catch (err: unknown) {
        errors.push(
          `${provider}: ${err instanceof Error ? err.message : String(err)}`
        );
      }
    }
    throw new Error(`Todos los proveedores fallaron:\n${errors.join('\n')}`);
  }

  async *askStream(
    messages: ChatMessageInput[],
    preferred?: string
  ): AsyncGenerator<
    | { event: 'start'; provider: string; model: string }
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
      const cfg = this.providers.get(provider);
      if (!cfg) continue;
      const chunks: string[] = [];
      try {
        yield { event: 'start', provider, model: cfg.model };
        for await (const delta of callProviderStream(provider, cfg, messages)) {
          if (delta) {
            chunks.push(delta);
            yield { event: 'chunk', provider, model: cfg.model, delta };
          }
        }
        const fullText = chunks.join('');
        if (!fullText.trim()) {
          throw new Error('El proveedor devolvió una respuesta vacía.');
        }
        yield { event: 'done', provider, model: cfg.model, response: fullText };
        return;
      } catch (err: unknown) {
        errors.push(
          `${provider}: ${err instanceof Error ? err.message : String(err)}`
        );
      }
    }
    throw new Error(`Todos los proveedores fallaron:\n${errors.join('\n')}`);
  }
}
