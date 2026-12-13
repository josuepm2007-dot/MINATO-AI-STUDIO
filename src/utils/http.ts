export async function readJsonResponse<T = Record<string, unknown>>(
  res: Response,
  fallbackMessage = 'Error en la comunicación con el servidor.'
): Promise<T> {
  const raw = await res.text();
  const trimmed = raw.trim();

  if (!trimmed) {
    if (!res.ok) {
      throw new Error(`${fallbackMessage} (HTTP ${res.status})`);
    }
    return {} as T;
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    const looksLikeHtml =
      trimmed.startsWith('<') || trimmed.toLowerCase().includes('<!doctype');
    if (looksLikeHtml) {
      throw new Error(
        `El servidor devolvió una respuesta HTML inesperada (HTTP ${res.status}). Si el servidor se estaba reiniciando, intenta nuevamente en unos segundos.`
      );
    }
    throw new Error(
      `Respuesta no válida del servidor (HTTP ${res.status}): ${trimmed.slice(0, 180)}`
    );
  }

  if (!res.ok) {
    const errMsg =
      parsed &&
      typeof parsed === 'object' &&
      'error' in parsed &&
      typeof (parsed as { error?: unknown }).error === 'string'
        ? (parsed as { error: string }).error
        : `${fallbackMessage} (HTTP ${res.status})`;
    throw new Error(errMsg);
  }

  return parsed as T;
}
