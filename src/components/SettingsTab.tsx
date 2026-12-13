import React from 'react';
import { RefreshCw } from 'lucide-react';
import type { SystemStatus } from '../types';

interface SettingsTabProps {
  status: SystemStatus | null;
  cloudUserEmail: string | null;
  onRefreshWorkspace: () => Promise<void>;
  onRefreshProviders: () => Promise<void>;
  onRefreshBackups: () => Promise<void>;
}

export function SettingsTab({
  status,
  cloudUserEmail,
  onRefreshWorkspace,
  onRefreshProviders,
  onRefreshBackups,
}: SettingsTabProps) {
  const rows = [
    {
      label: 'Persistencia en la nube',
      value: cloudUserEmail
        ? `Firebase Firestore activo (${cloudUserEmail})`
        : 'Inactivo — inicia sesión con Google para respaldar también en Firestore',
      mono: false,
    },
    {
      label: 'Modo de almacenamiento local',
      value:
        status?.paths.storageMode ||
        'Navegador (localStorage) + Sandbox (/tmp)',
      mono: false,
    },
    {
      label: 'Chats y proveedores',
      value: cloudUserEmail
        ? 'Claves guardadas en navegador + colección privada de Firebase Firestore'
        : 'Claves guardadas permanentemente en el navegador (localStorage); chats en sesión hasta iniciar con Google',
      mono: false,
    },
    {
      label: 'Sandbox de proyectos',
      value: status?.paths.sandboxRoot || '/tmp/minato-workspaces',
      mono: true,
    },
    {
      label: 'Directorio de respaldos',
      value: status?.paths.backupsRoot || '/tmp/minato-backups',
      mono: true,
    },
    {
      label: 'Proyecto activo',
      value: status?.activeProject?.path || 'Ninguno',
      mono: true,
    },
    {
      label: 'Proveedores activos',
      value: status?.availableProviders.length
        ? status.availableProviders.join(' · ')
        : 'Ninguno configurado',
      mono: false,
    },
  ];

  return (
    <div className="flex h-full min-h-0 flex-col bg-[#090c14]">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-800/80 px-6 py-3">
        <div>
          <h2 className="text-[14px] font-semibold text-slate-100">
            Configuración del entorno
          </h2>
          <p className="text-[12px] text-slate-400">
            Rutas de ejecución, aislamiento y sincronización manual
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onRefreshWorkspace}
            className="btn-base py-1.5 text-[12px]"
          >
            <RefreshCw size={13} />
            Explorador
          </button>
          <button
            type="button"
            onClick={onRefreshProviders}
            className="btn-base py-1.5 text-[12px]"
          >
            <RefreshCw size={13} />
            Proveedores
          </button>
          <button
            type="button"
            onClick={onRefreshBackups}
            className="btn-base py-1.5 text-[12px]"
          >
            <RefreshCw size={13} />
            Respaldos
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
        <dl className="mx-auto max-w-3xl divide-y divide-slate-800/80 border-y border-slate-800/80">
          {rows.map((row) => (
            <div
              key={row.label}
              className="grid grid-cols-1 gap-1 py-4 sm:grid-cols-[220px_1fr] sm:items-center sm:gap-4"
            >
              <dt className="text-[13px] font-medium text-slate-400">
                {row.label}
              </dt>
              <dd
                className={`truncate text-[13px] ${
                  row.mono
                    ? 'font-mono text-sky-300'
                    : 'text-slate-100'
                }`}
              >
                {row.value}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}
