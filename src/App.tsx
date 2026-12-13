import React, { useCallback, useEffect, useState } from 'react';
import {
  Bot,
  FolderTree,
  MessageSquare,
  Plug,
  RotateCcw,
  Settings,
} from 'lucide-react';
import { AgentTab } from './components/AgentTab';
import { ChatTab } from './components/ChatTab';
import { ModalDialog, type ModalRequest } from './components/ModalDialog';
import { ProvidersTab } from './components/ProvidersTab';
import { RollbackTab } from './components/RollbackTab';
import { SettingsTab } from './components/SettingsTab';
import { WorkspaceTab } from './components/WorkspaceTab';
import type {
  BackupEntry,
  ChatMessage,
  Conversation,
  OperationLog,
  ProviderPreset,
  PublicProvider,
  SystemStatus,
  TabId,
  UploadedAttachment,
  WorkspaceFile,
  WorkspaceProject,
} from './types';

const NAV_ITEMS: Array<{
  id: TabId;
  label: string;
  icon: React.ComponentType<{ size?: number; className?: string }>;
}> = [
  { id: 'chat', label: 'Chat IA', icon: MessageSquare },
  { id: 'agent', label: 'Agente', icon: Bot },
  { id: 'workspace', label: 'Workspace', icon: FolderTree },
  { id: 'providers', label: 'Proveedores', icon: Plug },
  { id: 'rollback', label: 'Restauración', icon: RotateCcw },
  { id: 'settings', label: 'Configuración', icon: Settings },
];

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>('chat');
  const [statusMessage, setStatusMessage] = useState('Listo');
  const [busy, setBusy] = useState(false);

  // Providers & status
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [providers, setProviders] = useState<PublicProvider[]>([]);
  const [availableProviders, setAvailableProviders] = useState<string[]>([]);
  const [presets, setPresets] = useState<Record<string, ProviderPreset>>({});
  const [selectedProvider, setSelectedProvider] = useState('');

  // Conversations & Chat
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<
    number | null
  >(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatDraft, setChatDraft] = useState('');

  // Workspace & Backups
  const [activeProjectPath, setActiveProjectPath] = useState('');
  const [projects, setProjects] = useState<WorkspaceProject[]>([]);
  const [workspaceFiles, setWorkspaceFiles] = useState<WorkspaceFile[]>([]);
  const [operations, setOperations] = useState<OperationLog[]>([]);
  const [backups, setBackups] = useState<BackupEntry[]>([]);

  // Modal state
  const [modal, setModal] = useState<ModalRequest | null>(null);

  const showAlert = useCallback((title: string, message: string) => {
    return new Promise<void>((resolve) => {
      setModal({
        mode: 'alert',
        title,
        message,
        variant: 'info',
        resolve: () => resolve(),
      });
    });
  }, []);

  const showConfirm = useCallback(
    (
      title: string,
      message: string,
      variant: 'info' | 'warning' | 'danger' = 'info'
    ) => {
      return new Promise<boolean>((resolve) => {
        setModal({
          mode: 'confirm',
          title,
          message,
          variant,
          resolve: (v) => resolve(Boolean(v)),
        });
      });
    },
    []
  );

  const showPrompt = useCallback(
    (title: string, message: string, defaultValue = '') => {
      return new Promise<string | null>((resolve) => {
        setModal({
          mode: 'prompt',
          title,
          message,
          defaultValue,
          resolve: (v) => resolve(typeof v === 'string' ? v : null),
        });
      });
    },
    []
  );

  const showSelect = useCallback(
    (title: string, message: string, options: string[]) => {
      return new Promise<string | null>((resolve) => {
        setModal({
          mode: 'select',
          title,
          message,
          options,
          resolve: (v) => resolve(typeof v === 'string' ? v : null),
        });
      });
    },
    []
  );

  const refreshStatus = useCallback(async () => {
    const res = await fetch('/api/status');
    if (res.ok) {
      setSystemStatus(await res.json());
    }
  }, []);

  const refreshProviders = useCallback(async () => {
    const res = await fetch('/api/providers');
    if (!res.ok) return;
    const data = await res.json();
    setProviders(data.providers || []);
    const avail: string[] = data.available || [];
    setAvailableProviders(avail);
    setPresets(data.presets || {});
    setSelectedProvider((prev) =>
      prev && avail.includes(prev) ? prev : avail[0] || ''
    );
    await refreshStatus();
  }, [refreshStatus]);

  const refreshWorkspace = useCallback(
    async (query = '') => {
      const res = await fetch('/api/workspace');
      if (!res.ok) return;
      const data = await res.json();
      setActiveProjectPath(data.activePath || '');
      setProjects(data.projects || []);
      setOperations(data.operations || []);
      if (query.trim()) {
        const fRes = await fetch(
          `/api/workspace/files?q=${encodeURIComponent(query)}`
        );
        if (fRes.ok) {
          const fData = await fRes.json();
          setWorkspaceFiles(fData.files || []);
        }
      } else {
        setWorkspaceFiles(data.files || []);
      }
      await refreshStatus();
    },
    [refreshStatus]
  );

  const refreshBackups = useCallback(async () => {
    const res = await fetch('/api/backups');
    if (res.ok) {
      const data = await res.json();
      setBackups(data.backups || []);
    }
  }, []);

  const loadConversationMessages = useCallback(async (id: number) => {
    const res = await fetch(`/api/conversations/${id}/messages`);
    if (!res.ok) return;
    const data = await res.json();
    setActiveConversationId(id);
    setMessages(data.messages || []);
  }, []);

  const refreshConversations = useCallback(
    async (selectId?: number) => {
      const res = await fetch('/api/conversations');
      if (!res.ok) return;
      const data = await res.json();
      const list: Conversation[] = data.conversations || [];
      setConversations(list);
      const targetId =
        selectId ?? activeConversationId ?? (list[0] ? list[0].id : null);
      if (targetId !== null) {
        await loadConversationMessages(targetId);
      }
    },
    [activeConversationId, loadConversationMessages]
  );

  useEffect(() => {
    refreshProviders();
    refreshWorkspace();
    refreshBackups();
    refreshConversations();
  }, []);

  const handleCreateConversation = async () => {
    const res = await fetch('/api/conversations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    if (res.ok) {
      const data = await res.json();
      await refreshConversations(data.conversation.id);
    }
  };

  const handleRenameConversation = async () => {
    const conv = conversations.find((c) => c.id === activeConversationId);
    if (!conv) return;
    const newTitle = await showPrompt(
      'Renombrar conversación',
      'Nuevo título:',
      conv.title
    );
    if (newTitle === null) return;
    const res = await fetch(`/api/conversations/${conv.id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: newTitle }),
    });
    const data = await res.json();
    if (!res.ok) {
      await showAlert('Minato AI', data.error || 'Error al renombrar.');
      return;
    }
    await refreshConversations(conv.id);
  };

  const handleDeleteConversation = async () => {
    const conv = conversations.find((c) => c.id === activeConversationId);
    if (!conv) return;
    const ok = await showConfirm(
      'Eliminar conversación',
      `¿Eliminar la conversación '${conv.title}' y su historial?`,
      'danger'
    );
    if (!ok) return;
    const res = await fetch(`/api/conversations/${conv.id}`, {
      method: 'DELETE',
    });
    const data = await res.json();
    if (res.ok) {
      await refreshConversations(data.nextId);
    }
  };

  const handleSendMessage = async (
    text: string,
    onStreamUpdate: (info: {
      provider: string;
      model: string;
      text: string;
    }) => void,
    attachments: UploadedAttachment[] = []
  ) => {
    if (!activeConversationId) return;
    setBusy(true);
    const displayText =
      text ||
      (attachments.length > 0
        ? 'Reconoce, valida y analiza el contenido de los archivos adjuntos.'
        : '');
    const optimisticUser: ChatMessage = {
      id: Date.now(),
      conversation_id: activeConversationId,
      role: 'user',
      content: displayText,
      provider: selectedProvider,
      model: '',
      created_at: new Date().toISOString(),
      attachments: attachments.length > 0 ? attachments : undefined,
    };
    setMessages((prev) => [...prev, optimisticUser]);

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          conversationId: activeConversationId,
          message: text,
          provider: selectedProvider || undefined,
          attachmentIds: attachments.map((a) => a.id),
        }),
      });

      if (!res.ok) {
        const errJson = await res.json();
        throw new Error(errJson.error || 'Error al enviar mensaje.');
      }

      const reader = res.body?.getReader();
      if (!reader) throw new Error('Stream no disponible.');
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      let streamProvider = selectedProvider;
      let streamModel = '';
      let streamText = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() ?? '';

        for (const rawEvent of events) {
          const line = rawEvent.trim();
          if (!line.startsWith('data:')) continue;
          const payload = JSON.parse(line.slice(5).trim());
          if (payload.event === 'start') {
            streamProvider = payload.provider || streamProvider;
            streamModel = payload.model || '';
            onStreamUpdate({
              provider: streamProvider,
              model: streamModel,
              text: '',
            });
          } else if (payload.event === 'chunk') {
            streamText += payload.delta || '';
            onStreamUpdate({
              provider: streamProvider,
              model: streamModel,
              text: streamText,
            });
          } else if (payload.event === 'done') {
            const info = payload.model
              ? `${payload.provider} (${payload.model})`
              : payload.provider;
            setStatusMessage(`Respuesta recibida de ${info}`);
          } else if (payload.event === 'error') {
            throw new Error(payload.error || 'Error en proveedor.');
          }
        }
      }

      await refreshConversations(activeConversationId);
    } catch (err: unknown) {
      await refreshConversations(activeConversationId);
      await showAlert(
        'Minato AI - Error',
        err instanceof Error ? err.message : String(err)
      );
    } finally {
      setBusy(false);
    }
  };

  const handleSendSelectionToChat = (fileRef: string, snippet: string) => {
    const block = `Archivo \`${fileRef}\`:\n\`\`\`\n${snippet}\n\`\`\`\n`;
    setChatDraft((prev) => (prev.trim() ? `${prev.trim()}\n\n${block}` : block));
    setActiveTab('chat');
  };

  const projectName = activeProjectPath
    ? activeProjectPath.split('/').pop() || activeProjectPath
    : '';
  const activeNavItem = NAV_ITEMS.find((n) => n.id === activeTab);

  return (
    <div className="flex h-screen overflow-hidden bg-[#090c14] text-slate-100">
      {/* Left Navigation Rail */}
      <aside className="flex w-56 shrink-0 flex-col border-r border-slate-800/80 bg-[#0c101b]">
        <div className="flex h-12 shrink-0 items-center gap-2.5 border-b border-slate-800/80 px-4">
          <img
            src="/minato-icon.svg"
            alt="Minato AI Studio"
            className="h-6 w-6 shrink-0 rounded-md"
          />
          <span className="truncate text-[14px] font-bold tracking-tight text-slate-100">
            Minato AI Studio
          </span>
        </div>

        <nav className="min-h-0 flex-1 space-y-1 overflow-y-auto p-2.5">
          {NAV_ITEMS.map((item) => {
            const active = activeTab === item.id;
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-left text-[13px] whitespace-nowrap transition-colors ${
                  active
                    ? 'bg-indigo-500/15 font-semibold text-slate-100'
                    : 'font-medium text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'
                }`}
              >
                <Icon
                  size={15}
                  className={
                    active ? 'shrink-0 text-indigo-400' : 'shrink-0 text-slate-500'
                  }
                />
                <span className="truncate">{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="border-t border-slate-800/80 px-4 py-3 text-[12px]">
          <div className="truncate font-medium text-slate-300">
            {projectName || 'Sin proyecto'}
          </div>
          <div className="tabular-nums mt-0.5 truncate text-slate-500">
            {availableProviders.length > 0
              ? `${availableProviders.length} activo(s) · ${availableProviders[0]}`
              : 'Sin proveedores activos'}
          </div>
        </div>
      </aside>

      {/* Main Content Shell */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center justify-between gap-4 border-b border-slate-800/80 bg-[#0c101b] px-5">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="shrink-0 text-[13.5px] font-semibold text-slate-100">
              {activeNavItem?.label}
            </span>
            <span className="text-slate-600" aria-hidden="true">
              ·
            </span>
            <span className="truncate text-[12.5px] text-slate-400">
              {statusMessage}
            </span>
          </div>

          <div className="hidden items-center gap-2 text-[12px] md:flex">
            {availableProviders.length > 0 ? (
              <span className="whitespace-nowrap font-mono text-slate-300">
                {selectedProvider || availableProviders[0]}
              </span>
            ) : (
              <button
                type="button"
                onClick={() => setActiveTab('providers')}
                className="whitespace-nowrap font-medium text-sky-400 transition-colors hover:text-sky-300"
              >
                Configurar proveedor
              </button>
            )}
          </div>
        </header>

        <div className="h-0.5 w-full shrink-0 overflow-hidden bg-transparent">
          {busy && (
            <div className="minato-progress-bar h-full w-1/3 bg-sky-400" />
          )}
        </div>

        <main className="min-h-0 flex-1 overflow-hidden">
          {activeTab === 'chat' && (
            <ChatTab
              conversations={conversations}
              activeConversationId={activeConversationId}
              messages={messages}
              availableProviders={availableProviders}
              selectedProvider={selectedProvider}
              onSelectProvider={setSelectedProvider}
              onSelectConversation={loadConversationMessages}
              onCreateConversation={handleCreateConversation}
              onRenameConversation={handleRenameConversation}
              onDeleteConversation={handleDeleteConversation}
              onSendMessage={handleSendMessage}
              workspaceFiles={workspaceFiles}
              activeProjectPath={activeProjectPath}
              draftInput={chatDraft}
              setDraftInput={setChatDraft}
              onShowAlert={showAlert}
              onSelectItem={showSelect}
              onStatusMessage={setStatusMessage}
              onOpenProviders={() => setActiveTab('providers')}
              busy={busy}
            />
          )}

          {activeTab === 'agent' && (
            <AgentTab
              activeProjectPath={activeProjectPath}
              selectedProvider={selectedProvider}
              backups={backups}
              onRefreshWorkspace={() => refreshWorkspace()}
              onRefreshBackups={refreshBackups}
              onConfirm={showConfirm}
              onAlert={showAlert}
              onBusyChange={setBusy}
            />
          )}

          {activeTab === 'workspace' && (
            <WorkspaceTab
              activePath={activeProjectPath}
              projects={projects}
              files={workspaceFiles}
              operations={operations}
              onRefresh={refreshWorkspace}
              onRefreshBackups={refreshBackups}
              onSendSelectionToChat={handleSendSelectionToChat}
              onConfirm={showConfirm}
              onPrompt={showPrompt}
              onAlert={showAlert}
            />
          )}

          {activeTab === 'providers' && (
            <ProvidersTab
              providers={providers}
              presets={presets}
              onRefresh={refreshProviders}
              onConfirm={showConfirm}
              onAlert={showAlert}
            />
          )}

          {activeTab === 'rollback' && (
            <RollbackTab
              backups={backups}
              onRefresh={refreshBackups}
              onRefreshWorkspace={() => refreshWorkspace()}
              onConfirm={showConfirm}
              onAlert={showAlert}
            />
          )}

          {activeTab === 'settings' && (
            <SettingsTab
              status={systemStatus}
              onRefreshWorkspace={() => refreshWorkspace()}
              onRefreshProviders={refreshProviders}
              onRefreshBackups={refreshBackups}
            />
          )}
        </main>
      </div>

      <ModalDialog modal={modal} onClose={() => setModal(null)} />
    </div>
  );
}

export default App;
