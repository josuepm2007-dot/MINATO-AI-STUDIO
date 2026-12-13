import React, { useCallback, useEffect, useRef, useState } from 'react';
import { onAuthStateChanged, type User } from 'firebase/auth';
import {
  Bot,
  Cloud,
  FolderTree,
  LogIn,
  LogOut,
  MessageSquare,
  Plug,
  RotateCcw,
  Settings,
} from 'lucide-react';
import { AgentTab } from './components/AgentTab';
import { ChatTab } from './components/ChatTab';
import {
  KeySwitchModal,
  type KeySwitchRequest,
} from './components/KeySwitchModal';
import { ModalDialog, type ModalRequest } from './components/ModalDialog';
import { ProvidersTab } from './components/ProvidersTab';
import { RollbackTab } from './components/RollbackTab';
import { SettingsTab } from './components/SettingsTab';
import { WorkspaceTab } from './components/WorkspaceTab';
import { auth, signInWithGoogle, signOutUser } from './firebase';
import {
  addUserMessage,
  createUserConversation,
  deleteUserConversation,
  deleteUserProvider,
  ensureUserProfile,
  listConversationMessages,
  listUserConversations,
  listUserProviders,
  renameUserConversation,
  saveSelectedProviderPref,
  saveUserProvider,
} from './services/firestoreStore';
import type {
  BackupEntry,
  ChatMessage,
  Conversation,
  OperationLog,
  ProviderPreset,
  ProviderType,
  PublicProvider,
  SystemStatus,
  TabId,
  UploadedAttachment,
  WorkspaceFile,
  WorkspaceProject,
} from './types';
import {
  deleteLocalConversationData,
  formatHistoryForApi,
  loadLocalConversations,
  loadLocalMessagesMap,
  loadSelectedProviderLocal,
  saveLocalConversations,
  saveLocalMessagesForConversation,
  saveSelectedProviderLocal,
} from './utils/conversationStorage';
import { readJsonResponse } from './utils/http';
import {
  deleteLocalProvider,
  isQuotaOrKeyErrorMessage,
  loadLocalProviders,
  mergeProviderLists,
  rotateLocalProviderKey,
  type SavedProviderRecord,
  upsertLocalProvider,
} from './utils/providerStorage';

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

  // Firebase Auth & Cloud sync
  const [authReady, setAuthReady] = useState(false);
  const [cloudUser, setCloudUser] = useState<User | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  // Providers & status
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [providers, setProviders] = useState<PublicProvider[]>([]);
  const [availableProviders, setAvailableProviders] = useState<string[]>([]);
  const [presets, setPresets] = useState<Record<string, ProviderPreset>>({});
  const [selectedProvider, setSelectedProvider] = useState(() =>
    loadSelectedProviderLocal()
  );

  // Conversations & Chat
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<
    string | null
  >(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatDraft, setChatDraft] = useState('');

  // Workspace & Backups
  const [activeProjectPath, setActiveProjectPath] = useState('');
  const [projects, setProjects] = useState<WorkspaceProject[]>([]);
  const [workspaceFiles, setWorkspaceFiles] = useState<WorkspaceFile[]>([]);
  const [operations, setOperations] = useState<OperationLog[]>([]);
  const [backups, setBackups] = useState<BackupEntry[]>([]);

  // Modal & Key Switch state
  const [modal, setModal] = useState<ModalRequest | null>(null);
  const [keySwitchModal, setKeySwitchModal] =
    useState<KeySwitchRequest | null>(null);

  // Authoritative client-side cache of saved providers (localStorage + Firestore)
  const savedProvidersRef = useRef<SavedProviderRecord[]>(loadLocalProviders());
  const providersSyncedRef = useRef(false);
  const chatAbortRef = useRef<AbortController | null>(null);
  const activeStreamTextRef = useRef('');
  const pendingAttemptRef = useRef<{
    conversationId: string;
    text: string;
    attachments: UploadedAttachment[];
    onStreamUpdate: (info: {
      provider: string;
      model: string;
      text: string;
    }) => void;
  } | null>(null);
  const pendingRetryRef = useRef<{
    text: string;
    attachments: UploadedAttachment[];
    onStreamUpdate: (info: {
      provider: string;
      model: string;
      text: string;
    }) => void;
  } | null>(null);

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
      setSystemStatus(
        await readJsonResponse<SystemStatus>(res, 'Error cargando estado.')
      );
    }
  }, []);

  const pushProvidersToServer = useCallback(
    async (records: SavedProviderRecord[]) => {
      if (records.length === 0) {
        providersSyncedRef.current = true;
        return null;
      }
      const syncRes = await fetch('/api/providers/sync', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ providers: records }),
      });
      if (!syncRes.ok) return null;
      providersSyncedRef.current = true;
      return readJsonResponse<{
        providers?: PublicProvider[];
        available?: string[];
      }>(syncRes, 'Error sincronizando proveedores.');
    },
    []
  );

  const refreshProviders = useCallback(async () => {
    const res = await fetch('/api/providers');
    if (!res.ok) return;
    let data = await readJsonResponse<{
      providers?: PublicProvider[];
      available?: string[];
      presets?: Record<string, ProviderPreset>;
    }>(res, 'Error cargando proveedores.');

    const saved = savedProvidersRef.current;
    const serverList = data.providers || [];
    const serverNeedsResync = saved.some((s) => {
      if (!s.key && s.backupKeys.length === 0) return false;
      const match = serverList.find((sp) => sp.name === s.name);
      return !match || (!match.hasKey && Boolean(s.key));
    });

    if (serverNeedsResync && saved.length > 0) {
      const synced = await pushProvidersToServer(saved);
      if (synced) {
        data = {
          ...data,
          providers: synced.providers || data.providers,
          available: synced.available || data.available,
        };
      }
    } else {
      providersSyncedRef.current = true;
    }

    setProviders(data.providers || []);
    const avail: string[] = data.available || [];
    setAvailableProviders(avail);
    if (data.presets) setPresets(data.presets);
    setSelectedProvider((prev) => {
      const candidate = prev || loadSelectedProviderLocal();
      const next = candidate && avail.includes(candidate) ? candidate : avail[0] || '';
      saveSelectedProviderLocal(next);
      return next;
    });
    await refreshStatus();
  }, [pushProvidersToServer, refreshStatus]);

  const refreshWorkspace = useCallback(
    async (query = '') => {
      const res = await fetch('/api/workspace');
      if (!res.ok) return;
      const data = await readJsonResponse<{
        activePath?: string;
        projects?: WorkspaceProject[];
        operations?: OperationLog[];
        files?: WorkspaceFile[];
      }>(res, 'Error cargando workspace.');
      setActiveProjectPath(data.activePath || '');
      setProjects(data.projects || []);
      setOperations(data.operations || []);
      if (query.trim()) {
        const fRes = await fetch(
          `/api/workspace/files?q=${encodeURIComponent(query)}`
        );
        if (fRes.ok) {
          const fData = await readJsonResponse<{ files?: WorkspaceFile[] }>(
            fRes,
            'Error filtrando archivos.'
          );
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
      const data = await readJsonResponse<{ backups?: BackupEntry[] }>(
        res,
        'Error cargando backups.'
      );
      setBackups(data.backups || []);
    }
  }, []);

  const loadConversationMessages = useCallback(
    async (id: string, userOverride?: User | null) => {
      const activeUser = userOverride !== undefined ? userOverride : cloudUser;
      if (activeUser) {
        const msgs = await listConversationMessages(activeUser.uid, id);
        setActiveConversationId(id);
        setMessages(msgs);
        return;
      }
      const localMap = loadLocalMessagesMap();
      const localMsgs = localMap[id];
      if (Array.isArray(localMsgs)) {
        setActiveConversationId(String(id));
        setMessages(localMsgs);
        return;
      }
      const res = await fetch(`/api/conversations/${id}/messages`);
      if (!res.ok) {
        setActiveConversationId(String(id));
        setMessages([]);
        return;
      }
      const data = await readJsonResponse<{ messages?: ChatMessage[] }>(
        res,
        'Error cargando mensajes.'
      );
      const normalized = (data.messages || []).map((m: ChatMessage) => ({
        ...m,
        id: String(m.id),
        conversation_id: String(m.conversation_id),
      }));
      saveLocalMessagesForConversation(String(id), normalized);
      setActiveConversationId(String(id));
      setMessages(normalized);
    },
    [cloudUser]
  );

  const refreshConversations = useCallback(
    async (selectId?: string, userOverride?: User | null) => {
      const activeUser = userOverride !== undefined ? userOverride : cloudUser;
      if (activeUser) {
        let list = await listUserConversations(activeUser.uid);
        if (list.length === 0) {
          const created = await createUserConversation(
            activeUser.uid,
            'Nueva conversación'
          );
          list = [created];
        }
        setConversations(list);
        const targetId =
          selectId && list.some((c) => c.id === selectId)
            ? selectId
            : activeConversationId &&
                list.some((c) => c.id === activeConversationId)
              ? activeConversationId
              : list[0].id;
        await loadConversationMessages(targetId, activeUser);
        return;
      }

      let list = loadLocalConversations();
      if (list.length === 0) {
        try {
          const res = await fetch('/api/conversations');
          if (res.ok) {
            const data = await readJsonResponse<{ conversations?: Conversation[] }>(
              res,
              'Error cargando conversaciones.'
            );
            list = (data.conversations || []).map((c: Conversation) => ({
              ...c,
              id: String(c.id),
            }));
          }
        } catch {
          // ignore network errors
        }
      }
      if (list.length === 0) {
        const now = new Date().toISOString();
        list = [
          {
            id: `local_${Date.now()}`,
            title: 'Nueva conversación',
            created_at: now,
            updated_at: now,
            message_count: 0,
          },
        ];
      }
      saveLocalConversations(list);
      setConversations(list);
      const targetId =
        selectId && list.some((c) => c.id === selectId)
          ? selectId
          : activeConversationId &&
              list.some((c) => c.id === activeConversationId)
            ? activeConversationId
            : list[0].id;
      await loadConversationMessages(targetId, null);
    },
    [activeConversationId, cloudUser, loadConversationMessages]
  );

  useEffect(() => {
    (async () => {
      if (savedProvidersRef.current.length > 0) {
        await pushProvidersToServer(savedProvidersRef.current);
      }
      await refreshProviders();
    })();
    refreshWorkspace();
    refreshBackups();
  }, []);

  useEffect(() => {
    const unsubscribe = onAuthStateChanged(auth, async (user) => {
      setCloudUser(user);
      setAuthReady(true);
      if (user) {
        try {
          setStatusMessage('Sincronizando con Firebase Firestore...');
          const profile = await ensureUserProfile(user);
          const cloudProviders = await listUserProviders(user.uid);
          const localProviders = loadLocalProviders();
          const { merged, toUploadToCloud } = mergeProviderLists(
            cloudProviders.map((cp) => ({
              name: cp.name,
              type: cp.type,
              url: cp.url,
              model: cp.model,
              key: cp.key,
              backupKeys: cp.backupKeys || [],
              enabled: cp.enabled,
              priority: cp.priority,
            })),
            localProviders
          );
          savedProvidersRef.current = merged;

          for (const item of toUploadToCloud) {
            try {
              await saveUserProvider(user.uid, item);
            } catch {
              // non-blocking upload of local pre-login keys
            }
          }

          if (merged.length > 0) {
            await pushProvidersToServer(merged);
          }
          await refreshProviders();
          if (profile.selectedProvider) {
            saveSelectedProviderLocal(profile.selectedProvider);
            setSelectedProvider(profile.selectedProvider);
          }
          await refreshConversations(undefined, user);
          setStatusMessage(`Nube activa (${user.email || 'Google'})`);
        } catch (err: unknown) {
          setStatusMessage('Error al sincronizar con Firestore');
          await showAlert(
            'Error de sincronización',
            err instanceof Error ? err.message : String(err)
          );
        }
      } else {
        const localProviders = loadLocalProviders();
        savedProvidersRef.current = localProviders;
        if (localProviders.length > 0) {
          await pushProvidersToServer(localProviders);
        }
        await refreshProviders();
        await refreshConversations(undefined, null);
        setStatusMessage('Sesión local lista (claves guardadas en navegador)');
      }
    });
    return unsubscribe;
  }, []);

  const handleGoogleSignIn = async () => {
    setAuthBusy(true);
    try {
      await signInWithGoogle();
    } catch (err: unknown) {
      await showAlert(
        'Inicio de sesión',
        err instanceof Error ? err.message : String(err)
      );
    } finally {
      setAuthBusy(false);
    }
  };

  const handleGoogleSignOut = async () => {
    const ok = await showConfirm(
      'Cerrar sesión de nube',
      'Tus datos seguirán guardados de forma segura en Firebase Firestore. ¿Desconectar esta sesión?',
      'info'
    );
    if (!ok) return;
    setAuthBusy(true);
    try {
      await signOutUser();
    } finally {
      setAuthBusy(false);
    }
  };


  const handleCreateConversation = async () => {
    if (cloudUser) {
      const created = await createUserConversation(cloudUser.uid);
      await refreshConversations(created.id, cloudUser);
      return;
    }
    const now = new Date().toISOString();
    const created: Conversation = {
      id: `local_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      title: 'Nueva conversación',
      created_at: now,
      updated_at: now,
      message_count: 0,
    };
    const next = [created, ...loadLocalConversations()];
    saveLocalConversations(next);
    saveLocalMessagesForConversation(created.id, []);
    setConversations(next);
    setActiveConversationId(created.id);
    setMessages([]);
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
    if (cloudUser) {
      try {
        await renameUserConversation(cloudUser.uid, conv.id, newTitle);
        await refreshConversations(conv.id, cloudUser);
      } catch (err: unknown) {
        await showAlert(
          'Minato AI',
          err instanceof Error ? err.message : String(err)
        );
      }
      return;
    }
    const clean = newTitle.trim();
    if (!clean) {
      await showAlert(
        'Minato AI',
        'El título de la conversación no puede estar vacío.'
      );
      return;
    }
    const next = loadLocalConversations().map((c) =>
      c.id === conv.id
        ? { ...c, title: clean, updated_at: new Date().toISOString() }
        : c
    );
    saveLocalConversations(next);
    setConversations(next);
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
    if (cloudUser) {
      await deleteUserConversation(cloudUser.uid, conv.id);
      await refreshConversations(undefined, cloudUser);
      return;
    }
    deleteLocalConversationData(conv.id);
    await refreshConversations(undefined, null);
  };

  const handlePersistProvider = useCallback(
    async (input: {
      name: string;
      oldName?: string;
      type: ProviderType;
      url: string;
      model: string;
      key?: string;
      keepExistingKey?: boolean;
      enabled: boolean;
      priority: number;
    }) => {
      const { list, saved } = upsertLocalProvider(
        savedProvidersRef.current,
        input
      );
      savedProvidersRef.current = list;
      if (cloudUser) {
        await saveUserProvider(cloudUser.uid, {
          name: saved.name,
          oldName: input.oldName,
          type: saved.type,
          url: saved.url,
          model: saved.model,
          key: saved.key,
          backupKeys: saved.backupKeys,
          enabled: saved.enabled,
          priority: saved.priority,
        });
      }
    },
    [cloudUser]
  );

  const handleDeletePersistedProvider = useCallback(
    async (name: string) => {
      savedProvidersRef.current = deleteLocalProvider(
        savedProvidersRef.current,
        name
      );
      if (cloudUser) {
        await deleteUserProvider(cloudUser.uid, name);
      }
    },
    [cloudUser]
  );

  const handleRotateProviderKey = useCallback(
    async (input: {
      name: string;
      newKey?: string;
      backupIndex?: number;
      label?: string;
      archiveOldKey?: boolean;
      markOldExhausted?: boolean;
      reactivateBackupIndex?: number;
      deleteBackupIndex?: number;
      fallbackMeta?: {
        type: ProviderType;
        url: string;
        model: string;
        enabled: boolean;
        priority: number;
      };
    }) => {
      // Ensure server has the provider record before rotating if server restarted
      if (savedProvidersRef.current.length > 0) {
        await pushProvidersToServer(savedProvidersRef.current);
      }
      const res = await fetch('/api/providers/rotate-key', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(input),
      });
      await readJsonResponse(res, 'No se pudo cambiar la clave del proveedor.');

      const existingProvider = providers.find((p) => p.name === input.name);
      const meta =
        input.fallbackMeta ||
        (existingProvider
          ? {
              type: existingProvider.type,
              url: existingProvider.url,
              model: existingProvider.model,
              enabled: existingProvider.enabled,
              priority: existingProvider.priority,
            }
          : undefined);

      const { list, updated } = rotateLocalProviderKey(
        savedProvidersRef.current,
        input.name,
        input,
        meta
      );
      savedProvidersRef.current = list;
      if (cloudUser && updated) {
        await saveUserProvider(cloudUser.uid, updated);
      }
      await refreshProviders();
    },
    [cloudUser, providers, pushProvidersToServer, refreshProviders]
  );

  const sendChatAttempt = useCallback(
    async (
      text: string,
      onStreamUpdate: (info: {
        provider: string;
        model: string;
        text: string;
      }) => void,
      attachments: UploadedAttachment[] = [],
      options?: {
        skipUserAppend?: boolean;
        providerOverride?: string;
        conversationIdOverride?: string;
      }
    ) => {
      const targetConvId =
        options?.conversationIdOverride || activeConversationId;
      if (!targetConvId) return;

      if (chatAbortRef.current) {
        chatAbortRef.current.abort();
      }
      const abortController = new AbortController();
      chatAbortRef.current = abortController;
      activeStreamTextRef.current = '';
      pendingAttemptRef.current = {
        conversationId: targetConvId,
        text,
        attachments,
        onStreamUpdate,
      };

      setBusy(true);
      const activeProviderName =
        options?.providerOverride ?? selectedProvider;
      const activeConv = conversations.find((c) => c.id === targetConvId);
      const displayText =
        text ||
        (attachments.length > 0
          ? 'Reconoce, valida y analiza el contenido de los archivos adjuntos.'
          : '');

      // Build complete prior conversation history (never drops context across providers!)
      let historySource = messages;
      if (options?.skipUserAppend && historySource.length > 0) {
        const lastMsg = historySource[historySource.length - 1];
        if (
          lastMsg.role === 'user' &&
          lastMsg.content.trim() === displayText.trim()
        ) {
          historySource = historySource.slice(0, -1);
        }
      }
      const previousHistory = formatHistoryForApi(historySource, 30);

      let autoTitle: string | undefined;
      if (activeConv && activeConv.title === 'Nueva conversación') {
        const base =
          displayText.trim() ||
          (attachments[0]?.filename
            ? `Archivo: ${attachments[0].filename}`
            : '');
        const singleLine = base.split(/\s+/).join(' ').trim();
        if (singleLine) {
          autoTitle =
            singleLine.slice(0, 45) + (singleLine.length > 45 ? '...' : '');
        }
      }

      if (!options?.skipUserAppend) {
        const optimisticUser: ChatMessage = {
          id: `local_${Date.now()}`,
          conversation_id: targetConvId,
          role: 'user',
          content: displayText,
          provider: activeProviderName,
          model: '',
          created_at: new Date().toISOString(),
          attachments: attachments.length > 0 ? attachments : undefined,
        };
        const nextLocalMsgs = [...messages, optimisticUser];
        setMessages(nextLocalMsgs);
        if (!cloudUser) {
          saveLocalMessagesForConversation(targetConvId, nextLocalMsgs);
          const nowIso = new Date().toISOString();
          const updatedConvs = loadLocalConversations().map((c) =>
            c.id === targetConvId
              ? {
                  ...c,
                  title: autoTitle || c.title,
                  updated_at: nowIso,
                  message_count: nextLocalMsgs.length,
                }
              : c
          );
          saveLocalConversations(updatedConvs);
          setConversations(updatedConvs);
        }
      }

      let failedProviderName =
        activeProviderName || availableProviders[0] || '';
      let isKeyError = false;
      setStatusMessage(
        `Conectando con ${activeProviderName || availableProviders[0] || 'IA'}...`
      );

      try {
        if (!providersSyncedRef.current && savedProvidersRef.current.length > 0) {
          await pushProvidersToServer(savedProvidersRef.current);
        }

        if (cloudUser && !options?.skipUserAppend) {
          await addUserMessage(
            cloudUser.uid,
            targetConvId,
            {
              role: 'user',
              content: displayText,
              provider: activeProviderName,
              model: '',
              attachments,
            },
            autoTitle
          );
        }

        const requestStream = async () =>
          fetch('/api/chat/stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            signal: abortController.signal,
            body: JSON.stringify({
              clientManaged: true,
              conversationId: targetConvId,
              history: previousHistory,
              message: text,
              provider: activeProviderName || undefined,
              attachmentIds: attachments.map((a) => a.id),
            }),
          });

        let res = await requestStream();
        if (res.status === 400 && savedProvidersRef.current.length > 0) {
          // If server restarted in memory, resync keys and retry immediately
          await pushProvidersToServer(savedProvidersRef.current);
          res = await requestStream();
        }

        if (!res.ok) {
          await readJsonResponse(res, 'Error al enviar mensaje.');
        }

        const reader = res.body?.getReader();
        if (!reader) throw new Error('Stream no disponible.');
        const decoder = new TextDecoder('utf-8');
        let buffer = '';
        let streamProvider = activeProviderName;
        let streamModel = '';
        let streamText = '';
        let donePayload: {
          provider: string;
          model: string;
          response: string;
        } | null = null;

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const events = buffer.split(/\r?\n\r?\n/);
          buffer = events.pop() ?? '';

          for (const rawEvent of events) {
            for (const rawLine of rawEvent.split(/\r?\n/)) {
              const line = rawLine.trim();
              if (!line.startsWith('data:')) continue;
              const jsonStr = line.slice(5).trim();
              if (!jsonStr || jsonStr === '[DONE]') continue;
              let payload: {
                event?: string;
                provider?: string;
                model?: string;
                delta?: string;
                response?: string;
                error?: string;
                keyError?: boolean;
                backupIndex?: number;
                newKeyPreview?: string;
              };
              try {
                payload = JSON.parse(jsonStr);
              } catch {
                continue;
              }
              if (payload.event === 'start') {
                streamProvider = payload.provider || streamProvider;
                streamModel = payload.model || '';
                setStatusMessage(
                  `Generando respuesta con ${streamProvider}${streamModel ? ` (${streamModel})` : ''}...`
                );
                onStreamUpdate({
                  provider: streamProvider,
                  model: streamModel,
                  text: streamText,
                });
              } else if (payload.event === 'key_rotated') {
                const rotProv = payload.provider || streamProvider;
                if (typeof payload.backupIndex === 'number') {
                  const { list, updated } = rotateLocalProviderKey(
                    savedProvidersRef.current,
                    rotProv,
                    {
                      backupIndex: payload.backupIndex,
                      archiveOldKey: true,
                      markOldExhausted: true,
                    }
                  );
                  savedProvidersRef.current = list;
                  if (cloudUser && updated) {
                    saveUserProvider(cloudUser.uid, updated).catch(() => {});
                  }
                  refreshProviders().catch(() => {});
                }
                setStatusMessage(
                  `Clave anterior agotada en ${rotProv}; rotada a ${payload.newKeyPreview || 'respaldo'}`
                );
              } else if (payload.event === 'chunk') {
                streamText += payload.delta || '';
                activeStreamTextRef.current = streamText;
                onStreamUpdate({
                  provider: streamProvider,
                  model: streamModel,
                  text: streamText,
                });
              } else if (payload.event === 'done') {
                donePayload = {
                  provider: payload.provider || streamProvider,
                  model: payload.model || streamModel,
                  response: payload.response || streamText,
                };
                const info = donePayload.model
                  ? `${donePayload.provider} (${donePayload.model})`
                  : donePayload.provider;
                setStatusMessage(`Respuesta recibida de ${info}`);
              } else if (payload.event === 'error') {
                failedProviderName = payload.provider || failedProviderName;
                isKeyError = Boolean(payload.keyError);
                throw new Error(payload.error || 'Error en proveedor.');
              }
            }
          }
        }

        if (donePayload) {
          if (cloudUser) {
            await addUserMessage(cloudUser.uid, targetConvId, {
              role: 'assistant',
              content: donePayload.response,
              provider: donePayload.provider,
              model: donePayload.model,
            });
            await refreshConversations(targetConvId, cloudUser);
          } else {
            const assistantMsg: ChatMessage = {
              id: `local_ast_${Date.now()}`,
              conversation_id: targetConvId,
              role: 'assistant',
              content: donePayload.response,
              provider: donePayload.provider,
              model: donePayload.model,
              created_at: new Date().toISOString(),
            };
            const existingLocal = loadLocalMessagesMap()[targetConvId] || messages;
            const updatedMsgs = [...existingLocal, assistantMsg];
            saveLocalMessagesForConversation(targetConvId, updatedMsgs);
            setMessages(updatedMsgs);
            const nowIso = new Date().toISOString();
            const updatedConvs = loadLocalConversations().map((c) =>
              c.id === targetConvId
                ? {
                    ...c,
                    updated_at: nowIso,
                    message_count: updatedMsgs.length,
                  }
                : c
            );
            saveLocalConversations(updatedConvs);
            setConversations(updatedConvs);
          }
        }

        pendingRetryRef.current = null;
        pendingAttemptRef.current = null;
      } catch (err: unknown) {
        if (
          abortController.signal.aborted ||
          (err instanceof DOMException && err.name === 'AbortError')
        ) {
          return;
        }
        const msg = err instanceof Error ? err.message : String(err);
        if (cloudUser) {
          await refreshConversations(targetConvId, cloudUser);
        }
        if (isKeyError || isQuotaOrKeyErrorMessage(msg)) {
          pendingRetryRef.current = {
            text,
            attachments,
            onStreamUpdate,
          };
          setKeySwitchModal({
            providerName:
              failedProviderName ||
              activeProviderName ||
              availableProviders[0] ||
              'Groq',
            reason: msg,
            exhaustedMode: true,
            hasRetry: true,
          });
        } else {
          setStatusMessage('Error al generar respuesta');
          await showAlert('Minato AI - Error', msg);
        }
      } finally {
        if (chatAbortRef.current === abortController) {
          chatAbortRef.current = null;
          pendingAttemptRef.current = null;
          activeStreamTextRef.current = '';
          setBusy(false);
        }
      }
    },
    [
      activeConversationId,
      availableProviders,
      cloudUser,
      conversations,
      messages,
      pushProvidersToServer,
      refreshConversations,
      refreshProviders,
      selectedProvider,
      showAlert,
    ]
  );

  const handleStopGeneration = useCallback(() => {
    if (chatAbortRef.current) {
      chatAbortRef.current.abort();
      chatAbortRef.current = null;
    }
    pendingAttemptRef.current = null;
    activeStreamTextRef.current = '';
    setBusy(false);
    setStatusMessage('Generación detenida');
  }, []);

  const handleSelectProvider = async (name: string) => {
    setSelectedProvider(name);
    saveSelectedProviderLocal(name);
    setStatusMessage(`Proveedor activo: ${name} (continúa el historial actual)`);
    if (cloudUser) {
      saveSelectedProviderPref(cloudUser.uid, name).catch(() => {});
    }

    // If a previous provider was stuck loading with no output yet, switch and retry immediately!
    const pending = pendingAttemptRef.current;
    if (chatAbortRef.current && pending && !activeStreamTextRef.current) {
      chatAbortRef.current.abort();
      chatAbortRef.current = null;
      pendingAttemptRef.current = null;
      await sendChatAttempt(
        pending.text,
        pending.onStreamUpdate,
        pending.attachments,
        {
          skipUserAppend: true,
          providerOverride: name,
          conversationIdOverride: pending.conversationId,
        }
      );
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
    await sendChatAttempt(text, onStreamUpdate, attachments, {
      skipUserAppend: false,
    });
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

        {/* Personal Firestore Cloud Account Box */}
        <div className="border-t border-slate-800/80 px-3 py-3 text-[12px]">
          {!authReady ? (
            <div className="text-slate-500">Conectando nube...</div>
          ) : cloudUser ? (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-emerald-400">
                <Cloud size={13} className="shrink-0" />
                <span className="truncate font-medium">Firestore activo</span>
              </div>
              <div className="truncate text-[11.5px] text-slate-300">
                {cloudUser.email || cloudUser.displayName}
              </div>
              <button
                type="button"
                disabled={authBusy}
                onClick={handleGoogleSignOut}
                className="btn-base w-full justify-center py-1 text-[11.5px]"
              >
                <LogOut size={12} />
                Desconectar
              </button>
            </div>
          ) : (
            <div className="space-y-2">
              <div className="text-[11.5px] leading-snug text-slate-400">
                Guarda tus chats y claves en tu Firebase Firestore privado.
              </div>
              <button
                type="button"
                disabled={authBusy}
                onClick={handleGoogleSignIn}
                className="btn-base btn-primary w-full justify-center py-1.5 text-[12px]"
              >
                <LogIn size={12} />
                {authBusy ? 'Conectando...' : 'Entrar con Google'}
              </button>
            </div>
          )}
        </div>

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
              onSelectProvider={handleSelectProvider}
              onSelectConversation={(id) => loadConversationMessages(id)}
              onCreateConversation={handleCreateConversation}
              onRenameConversation={handleRenameConversation}
              onDeleteConversation={handleDeleteConversation}
              onSendMessage={handleSendMessage}
              onStopGeneration={handleStopGeneration}
              workspaceFiles={workspaceFiles}
              activeProjectPath={activeProjectPath}
              draftInput={chatDraft}
              setDraftInput={setChatDraft}
              onShowAlert={showAlert}
              onSelectItem={showSelect}
              onStatusMessage={setStatusMessage}
              onOpenProviders={() => setActiveTab('providers')}
              onOpenKeySwitch={(providerName) =>
                setKeySwitchModal({
                  providerName,
                  exhaustedMode: false,
                  hasRetry: false,
                })
              }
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
              onKeyError={(providerName, reason) =>
                setKeySwitchModal({
                  providerName,
                  reason,
                  exhaustedMode: true,
                  hasRetry: false,
                })
              }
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
              cloudActive={Boolean(cloudUser)}
              selectedProvider={selectedProvider}
              onUseInChat={async (providerName) => {
                await handleSelectProvider(providerName);
                setActiveTab('chat');
              }}
              onPersistProvider={handlePersistProvider}
              onDeletePersistedProvider={handleDeletePersistedProvider}
              onRotateKey={handleRotateProviderKey}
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
              cloudUserEmail={cloudUser?.email || null}
              onRefreshWorkspace={() => refreshWorkspace()}
              onRefreshProviders={refreshProviders}
              onRefreshBackups={refreshBackups}
            />
          )}
        </main>
      </div>

      <ModalDialog modal={modal} onClose={() => setModal(null)} />
      <KeySwitchModal
        request={keySwitchModal}
        providers={providers}
        availableProviders={availableProviders}
        presets={presets}
        onClose={() => setKeySwitchModal(null)}
        onApplyNewKey={async ({
          providerName,
          newKey,
          archiveOldKey,
          markOldExhausted,
          retry,
        }) => {
          await handleRotateProviderKey({
            name: providerName,
            newKey,
            archiveOldKey,
            markOldExhausted,
          });
          setKeySwitchModal(null);
          setStatusMessage(`Nueva clave guardada para ${providerName}`);
          if (retry && pendingRetryRef.current) {
            const pending = pendingRetryRef.current;
            pendingRetryRef.current = null;
            await sendChatAttempt(
              pending.text,
              pending.onStreamUpdate,
              pending.attachments,
              { skipUserAppend: true, providerOverride: providerName }
            );
          }
        }}
        onSelectBackupKey={async ({
          providerName,
          backupIndex,
          markOldExhausted,
          retry,
        }) => {
          await handleRotateProviderKey({
            name: providerName,
            backupIndex,
            archiveOldKey: true,
            markOldExhausted,
          });
          setKeySwitchModal(null);
          setStatusMessage(`Clave de respaldo activada en ${providerName}`);
          if (retry && pendingRetryRef.current) {
            const pending = pendingRetryRef.current;
            pendingRetryRef.current = null;
            await sendChatAttempt(
              pending.text,
              pending.onStreamUpdate,
              pending.attachments,
              { skipUserAppend: true, providerOverride: providerName }
            );
          }
        }}
        onSwitchProvider={async (altProvider, retry) => {
          await handleSelectProvider(altProvider);
          setKeySwitchModal(null);
          setStatusMessage(`Cambiado a ${altProvider}`);
          if (retry && pendingRetryRef.current) {
            const pending = pendingRetryRef.current;
            pendingRetryRef.current = null;
            await sendChatAttempt(
              pending.text,
              pending.onStreamUpdate,
              pending.attachments,
              { skipUserAppend: true, providerOverride: altProvider }
            );
          }
        }}
        onOpenProvidersTab={() => setActiveTab('providers')}
      />
    </div>
  );
}

export default App;
