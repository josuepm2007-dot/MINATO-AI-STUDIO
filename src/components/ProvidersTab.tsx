import React, { useEffect, useState } from 'react';
import { PlugZap, Plus, Save, Trash2 } from 'lucide-react';
import type { ProviderPreset, ProviderType, PublicProvider } from '../types';

interface ProvidersTabProps {
  providers: PublicProvider[];
  presets: Record<string, ProviderPreset>;
  onRefresh: () => Promise<void>;
  onConfirm: (
    title: string,
    message: string,
    variant?: 'info' | 'warning' | 'danger'
  ) => Promise<boolean>;
  onAlert: (title: string, message: string) => Promise<void>;
}

export function ProvidersTab({
  providers,
  presets,
  onRefresh,
  onConfirm,
  onAlert,
}: ProvidersTabProps) {
  const presetNames = Object.keys(presets);
  const [selectedPreset, setSelectedPreset] = useState(
    presetNames[0] || 'OpenAI'
  );
  const [currentName, setCurrentName] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [ptype, setPtype] = useState<ProviderType>('auto');
  const [keyInput, setKeyInput] = useState('');
  const [hasStoredKey, setHasStoredKey] = useState(false);
  const [url, setUrl] = useState('');
  const [model, setModel] = useState('');
  const [enabled, setEnabled] = useState(true);
  const [priority, setPriority] = useState(100);
  const [status, setStatus] = useState(
    'Claves almacenadas en memoria de sesión o variables de entorno del servidor'
  );
  const [testing, setTesting] = useState(false);

  const loadProvider = (p: PublicProvider) => {
    setCurrentName(p.name);
    setName(p.name);
    setPtype(p.type);
    setKeyInput('');
    setHasStoredKey(p.hasKey);
    setUrl(p.url);
    setModel(p.model);
    setEnabled(p.enabled);
    setPriority(p.priority);
  };

  useEffect(() => {
    if (!currentName && providers.length > 0 && !name) {
      loadProvider(providers[0]);
    }
  }, [providers]);

  useEffect(() => {
    if (!presets[selectedPreset] && presetNames.length > 0) {
      setSelectedPreset(presetNames[0]);
    }
  }, [presets, presetNames, selectedPreset]);

  const handleApplyPreset = () => {
    const preset = presets[selectedPreset];
    if (!preset) return;
    setCurrentName(null);
    setName(selectedPreset);
    setPtype(preset.type || 'auto');
    setUrl(preset.url || '');
    setModel(preset.model || '');
    setKeyInput('');
    setHasStoredKey(false);
    setEnabled(true);
    setStatus(`Plantilla cargada: ${selectedPreset}`);
  };

  const handleNew = () => {
    setCurrentName(null);
    setName('');
    setPtype('auto');
    setKeyInput('');
    setHasStoredKey(false);
    setUrl('');
    setModel('');
    setEnabled(true);
    setPriority(100);
    setStatus('Editando nuevo proveedor');
  };

  const handleSave = async () => {
    if (!name.trim() || !url.trim() || !model.trim()) {
      await onAlert('Minato AI', 'Nombre, endpoint y modelo son obligatorios.');
      return;
    }
    try {
      const res = await fetch('/api/providers', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim(),
          oldName: currentName || undefined,
          type: ptype,
          url: url.trim(),
          model: model.trim(),
          key: keyInput.trim(),
          keepExistingKey: hasStoredKey && !keyInput.trim(),
          enabled,
          priority,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Error guardando proveedor.');
      setCurrentName(name.trim());
      setKeyInput('');
      setStatus(`Proveedor guardado: ${name.trim()}`);
      await onRefresh();
    } catch (err: unknown) {
      await onAlert(
        'Minato AI',
        err instanceof Error ? err.message : String(err)
      );
    }
  };

  const handleDelete = async () => {
    if (!currentName) return;
    const ok = await onConfirm(
      'Eliminar proveedor',
      `¿Eliminar ${currentName} y su configuración?`,
      'danger'
    );
    if (!ok) return;

    const res = await fetch(
      `/api/providers/${encodeURIComponent(currentName)}`,
      { method: 'DELETE' }
    );
    if (res.ok) {
      setCurrentName(null);
      handleNew();
      setStatus('Proveedor eliminado');
      await onRefresh();
    }
  };

  const handleTest = async () => {
    if (!url.trim() || !model.trim()) {
      await onAlert('Minato AI', 'Completa endpoint y modelo.');
      return;
    }
    setTesting(true);
    setStatus('Probando conexión...');
    try {
      const res = await fetch('/api/providers/test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: name.trim() || 'custom',
          type: ptype,
          url: url.trim(),
          model: model.trim(),
          key: keyInput.trim(),
          useStoredKey: hasStoredKey && !keyInput.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Error de conexión.');
      setStatus('Conexión verificada correctamente');
      await onAlert('Minato AI', data.message);
    } catch (err: unknown) {
      setStatus('Error de conexión con el proveedor');
      await onAlert(
        'Minato AI',
        err instanceof Error ? err.message : String(err)
      );
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col bg-[#090c14]">
      {/* Top Toolbar */}
      <div className="flex min-h-12 flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 px-6 py-2.5">
        <div>
          <h2 className="text-[14px] font-semibold text-slate-100">
            Proveedores de IA
          </h2>
          <p className="text-[12px] text-slate-400">{status}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12px] text-slate-400">Plantilla:</span>
          <select
            value={selectedPreset}
            onChange={(e) => setSelectedPreset(e.target.value)}
            className="field-input py-1.5 text-[12.5px]"
          >
            {presetNames.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={handleApplyPreset}
            className="btn-base py-1.5 text-[12px]"
          >
            Cargar plantilla
          </button>
        </div>
      </div>

      {/* Main Split */}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        {/* Provider List */}
        <aside className="flex w-full shrink-0 flex-col border-b border-slate-800/80 bg-[#0c101b] lg:w-72 lg:border-r lg:border-b-0">
          <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-2.5">
            <span className="tabular-nums text-[12px] font-semibold text-slate-300">
              Configurados ({providers.length})
            </span>
            <button
              type="button"
              onClick={handleNew}
              className="btn-base btn-ghost px-2 py-1 text-[12px] text-sky-400 hover:text-sky-300"
            >
              <Plus size={13} />
              Nuevo
            </button>
          </div>

          <div className="min-h-0 flex-1 space-y-0.5 overflow-y-auto p-2">
            {providers.length === 0 ? (
              <p className="px-3 py-4 text-[12.5px] text-slate-500">
                No hay proveedores registrados todavía.
              </p>
            ) : (
              providers.map((p) => {
                const selected = currentName === p.name;
                return (
                  <button
                    key={p.name}
                    type="button"
                    onClick={() => loadProvider(p)}
                    className={`w-full rounded-md px-3 py-2.5 text-left transition-colors ${
                      selected
                        ? 'bg-indigo-500/15 text-slate-100'
                        : 'text-slate-300 hover:bg-slate-800/50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-[13px] font-medium">
                        {p.name}
                      </span>
                      <span className="tabular-nums shrink-0 font-mono text-[11px] text-slate-500">
                        P{p.priority}
                      </span>
                    </div>
                    <div className="mt-0.5 truncate text-[11.5px] text-slate-400">
                      <span
                        className={
                          p.enabled ? 'text-emerald-400' : 'text-slate-500'
                        }
                      >
                        {p.enabled ? 'Activo' : 'Inactivo'}
                      </span>
                      {' · '}
                      <span
                        className={
                          p.hasKey ? 'text-sky-400' : 'text-slate-500'
                        }
                      >
                        {p.hasKey ? 'Key configurada' : 'Sin key'}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </aside>

        {/* Configuration Form */}
        <div className="min-w-0 flex-1 overflow-y-auto px-6 py-6">
          <div className="mx-auto max-w-2xl space-y-6">
            <div className="grid grid-cols-1 items-center gap-x-4 gap-y-4 text-[13px] sm:grid-cols-[130px_1fr]">
              <label className="font-medium text-slate-300">Nombre</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Ej. Gemini, Anthropic, Ollama"
                className="field-input"
              />

              <label className="font-medium text-slate-300">Adaptador</label>
              <select
                value={ptype}
                onChange={(e) => setPtype(e.target.value as ProviderType)}
                className="field-input"
              >
                <option value="auto">auto</option>
                <option value="openai_compatible">openai_compatible</option>
                <option value="gemini">gemini</option>
                <option value="anthropic">anthropic</option>
                <option value="ollama">ollama</option>
              </select>

              <label className="font-medium text-slate-300">API Key</label>
              <input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder={
                  hasStoredKey
                    ? '•••••••••••• (clave guardada en servidor; escribe para reemplazar)'
                    : 'API Key (no necesaria en Ollama local)'
                }
                className="field-input"
              />

              <label className="font-medium text-slate-300">Endpoint</label>
              <input
                type="text"
                spellCheck={false}
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="Endpoint HTTPS o http://127.0.0.1:11434/api/chat"
                className="field-input font-mono text-[12px]"
              />

              <label className="font-medium text-slate-300">Modelo</label>
              <input
                type="text"
                spellCheck={false}
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="Identificador exacto del modelo"
                className="field-input font-mono text-[12px]"
              />

              <label className="font-medium text-slate-300">Estado</label>
              <label className="flex cursor-pointer items-center gap-2.5 text-slate-200">
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => setEnabled(e.target.checked)}
                  className="h-4 w-4 accent-indigo-500"
                />
                Proveedor activo para fallback automático
              </label>

              <label className="font-medium text-slate-300">Prioridad</label>
              <div className="flex items-center gap-3">
                <input
                  type="number"
                  min={1}
                  max={999}
                  value={priority}
                  onChange={(e) => setPriority(Number(e.target.value) || 100)}
                  className="field-input tabular-nums w-28"
                />
                <span className="text-[12px] text-slate-500">
                  Menor número equivale a mayor prioridad
                </span>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800/80 pt-5">
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={handleSave}
                  className="btn-base btn-primary"
                >
                  <Save size={13} />
                  Guardar cambios
                </button>
                <button
                  type="button"
                  disabled={testing}
                  onClick={handleTest}
                  className="btn-base"
                >
                  <PlugZap size={13} />
                  {testing ? 'Probando...' : 'Probar conexión'}
                </button>
              </div>

              <button
                type="button"
                disabled={!currentName}
                onClick={handleDelete}
                className="btn-base btn-danger"
              >
                <Trash2 size={13} />
                Eliminar
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
