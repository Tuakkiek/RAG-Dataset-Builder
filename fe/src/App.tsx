import { useCallback, useEffect, useMemo, useState } from 'react';
import { Moon, Sliders, Sun, X } from 'lucide-react';
import { Sidebar, type NavTab } from './components/layout/Sidebar';
import { Topbar } from './components/layout/Topbar';
import { UserChatView } from './components/user/UserChatView';
import { UserTopicsView } from './components/user/UserTopicsView';
import { UserQuizView } from './components/user/UserQuizView';
import { DashboardView } from './components/views/DashboardView';
import { DocumentsView } from './components/views/DocumentsView';
import { ChunkingStudioView } from './components/views/ChunkingStudioView';
import { ExportView } from './components/views/ExportView';
import { PlaygroundView } from './components/views/PlaygroundView';
import { ragApi } from './api/client';
import type { AppPersonaMode, ChatConversation, TutorStyle } from './types';

const STORAGE_CONVS_KEY = 'rag_academic_conversations_v1';
const STORAGE_ACTIVE_KEY = 'rag_academic_active_conv_v1';
const STORAGE_THEME_KEY = 'rag_academic_theme_v1';
const STORAGE_TOPK_KEY = 'rag_academic_topk_v1';

function createEmptyConversation(defaultStyle: TutorStyle = 'academic'): ChatConversation {
  const now = new Date().toISOString();
  return {
    id: `conv_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    title: 'Chat mới',
    createdAt: now,
    updatedAt: now,
    isPinned: false,
    knowledgeScope: 'ALL',
    tutorStyle: defaultStyle,
    messages: [],
  };
}

export function App() {
  const [personaMode, setPersonaMode] = useState<AppPersonaMode>('USER');
  const [activeTab, setActiveTab] = useState<NavTab>('user-chat');
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false);
  const [prefilledChatQuery, setPrefilledChatQuery] = useState<string>('');
  const [showInChatSearch, setShowInChatSearch] = useState<boolean>(false);

  const [totalDocsCount, setTotalDocsCount] = useState<number>(380);
  const [totalChunksCount, setTotalChunksCount] = useState<number>(82604);

  const [isDarkMode, setIsDarkMode] = useState<boolean>(() => {
    try {
      return localStorage.getItem(STORAGE_THEME_KEY) === 'dark';
    } catch {
      return false;
    }
  });
  const [topK, setTopK] = useState<number>(() => {
    try {
      const saved = Number(localStorage.getItem(STORAGE_TOPK_KEY) || '5');
      return saved >= 1 && saved <= 12 ? saved : 5;
    } catch {
      return 5;
    }
  });
  const [defaultStyle, setDefaultStyle] = useState<TutorStyle>('academic');
  const [isSettingsOpen, setIsSettingsOpen] = useState<boolean>(false);

  const [conversations, setConversations] = useState<ChatConversation[]>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_CONVS_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed) && parsed.length > 0) return parsed;
      }
    } catch {}
    return [createEmptyConversation()];
  });

  const [activeConversationId, setActiveConversationId] = useState<string>(() => {
    try {
      return localStorage.getItem(STORAGE_ACTIVE_KEY) || '';
    } catch {
      return '';
    }
  });

  const activeConversation = useMemo(() => {
    return conversations.find((c) => c.id === activeConversationId) || conversations[0];
  }, [conversations, activeConversationId]);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', isDarkMode);
    try {
      localStorage.setItem(STORAGE_THEME_KEY, isDarkMode ? 'dark' : 'light');
    } catch {}
  }, [isDarkMode]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.key.toLowerCase() === 'f' && activeTab === 'user-chat') {
        e.preventDefault();
        setShowInChatSearch((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [activeTab]);

  useEffect(() => {
    try {
      const clean = conversations.map((c) => ({
        ...c,
        messages: c.messages.map((m) => ({
          ...m,
          attachments: m.attachments?.map(({ file: _f, ...rest }) => ({
            ...rest,
            url: rest.url?.startsWith('blob:') ? undefined : rest.url,
          })),
        })),
      }));
      localStorage.setItem(STORAGE_CONVS_KEY, JSON.stringify(clean));
    } catch {}
  }, [conversations]);

  useEffect(() => {
    if (activeConversation?.id) {
      try {
        localStorage.setItem(STORAGE_ACTIVE_KEY, activeConversation.id);
      } catch {}
    }
  }, [activeConversation?.id]);

  useEffect(() => {
    ragApi
      .getReady()
      .then((res) => {
        if (res.chroma_text_vectors > 0) setTotalChunksCount(res.chroma_text_vectors);
      })
      .catch(() => {});
    ragApi
      .getAnalyticsOverview()
      .then((ov) => {
        if (ov.totalDocuments > 0) setTotalDocsCount(ov.totalDocuments);
        if (ov.totalChunks > 0) setTotalChunksCount(ov.totalChunks);
      })
      .catch(() => {});
  }, []);

  const handlePersonaChange = (mode: AppPersonaMode) => {
    setPersonaMode(mode);
    setActiveTab(mode === 'USER' ? 'user-chat' : 'dashboard');
  };

  const handleNewConversation = useCallback(() => {
    const fresh = createEmptyConversation(defaultStyle);
    setConversations((prev) => [fresh, ...prev]);
    setActiveConversationId(fresh.id);
    setShowInChatSearch(false);
  }, [defaultStyle]);

  const handleDeleteConversation = (id: string) => {
    setConversations((prev) => {
      const next = prev.filter((c) => c.id !== id);
      if (next.length === 0) {
        const fresh = createEmptyConversation(defaultStyle);
        setActiveConversationId(fresh.id);
        return [fresh];
      }
      if (id === activeConversation?.id) {
        setActiveConversationId(next[0].id);
      }
      return next;
    });
  };

  const handleRenameConversation = (id: string, title: string) => {
    setConversations((prev) => prev.map((c) => (c.id === id ? { ...c, title } : c)));
  };

  const handleTogglePinConversation = (id: string) => {
    setConversations((prev) =>
      prev.map((c) => (c.id === id ? { ...c, isPinned: !c.isPinned } : c)),
    );
  };

  const handleUpdateActiveConversation = useCallback(
    (updater: (prev: ChatConversation) => ChatConversation) => {
      const targetId = activeConversation?.id;
      if (!targetId) return;
      setConversations((prev) =>
        prev.map((c) => (c.id === targetId ? updater(c) : c)),
      );
    },
    [activeConversation?.id],
  );

  const handleExportActiveChat = () => {
    if (!activeConversation) return;
    const lines = activeConversation.messages.map((m) => {
      const who = m.sender === 'user' ? 'BẠN' : 'RAG AI TUTOR';
      return `[${m.timestamp}] ${who}:\n${m.content}\n`;
    });
    const blob = new Blob([`# ${activeConversation.title}\n\n${lines.join('\n---\n\n')}`], {
      type: 'text/plain;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${activeConversation.title.replace(/[^a-zA-Z0-9_-]/g, '_') || 'chat'}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleSelectTopicQuestion = (query: string) => {
    setPrefilledChatQuery(query);
    setActiveTab('user-chat');
  };

  const renderActiveView = () => {
    switch (activeTab) {
      case 'user-chat':
        return (
          <UserChatView
            conversation={activeConversation}
            onUpdateConversation={handleUpdateActiveConversation}
            initialQuery={prefilledChatQuery}
            onConsumeInitialQuery={() => setPrefilledChatQuery('')}
            topK={topK}
            totalDocsCount={totalDocsCount}
            showSearchBar={showInChatSearch}
            onCloseSearchBar={() => setShowInChatSearch(false)}
          />
        );
      case 'user-topics':
        return <UserTopicsView onSelectQuestion={handleSelectTopicQuestion} />;
      case 'user-quiz':
        return <UserQuizView />;
      case 'dashboard':
        return <DashboardView onNavigate={setActiveTab} />;
      case 'documents':
        return <DocumentsView onNavigate={setActiveTab} />;
      case 'chunking':
        return <ChunkingStudioView />;
      case 'export':
        return <ExportView />;
      case 'playground':
        return <PlaygroundView />;
      default:
        return null;
    }
  };

  return (
    <div className="app-container">
      <Sidebar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed(!sidebarCollapsed)}
        personaMode={personaMode}
        conversations={conversations}
        activeConversationId={activeConversation?.id || ''}
        onSelectConversation={(id) => {
          setActiveConversationId(id);
          setShowInChatSearch(false);
        }}
        onNewConversation={handleNewConversation}
        onDeleteConversation={handleDeleteConversation}
        onRenameConversation={handleRenameConversation}
        onTogglePinConversation={handleTogglePinConversation}
        onOpenSettings={() => setIsSettingsOpen(true)}
      />

      <main className="main-content">
        <Topbar
          activeTab={activeTab}
          activeChatTitle={activeConversation?.title}
          hasChatMessages={(activeConversation?.messages?.length || 0) > 0}
          personaMode={personaMode}
          onPersonaChange={handlePersonaChange}
          isDarkMode={isDarkMode}
          onToggleDarkMode={() => setIsDarkMode(!isDarkMode)}
          onToggleSearch={() => setShowInChatSearch((v) => !v)}
          onExportActiveChat={handleExportActiveChat}
          totalChunksCount={totalChunksCount}
        />
        {renderActiveView()}
      </main>

      {isSettingsOpen && (
        <div className="modal-backdrop" onClick={() => setIsSettingsOpen(false)}>
          <div
            className="card"
            onClick={(e) => e.stopPropagation()}
            style={{ width: '100%', maxWidth: '430px', display: 'flex', flexDirection: 'column', gap: '16px' }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontWeight: 700, fontSize: '15px' }}>
                <Sliders size={16} color="var(--accent-indigo)" />
                <span>Cài đặt RAG & Giao diện</span>
              </div>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setIsSettingsOpen(false)}
                style={{ padding: '4px' }}
              >
                <X size={17} />
              </button>
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
                Số đoạn trích xuất (Top-K: {topK})
              </label>
              <input
                type="range"
                min={2}
                max={10}
                value={topK}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  setTopK(val);
                  try {
                    localStorage.setItem(STORAGE_TOPK_KEY, String(val));
                  } catch {}
                }}
                style={{ width: '100%' }}
              />
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
                Phong cách trả lời mặc định
              </label>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  className={defaultStyle === 'academic' ? 'btn btn-primary' : 'btn btn-secondary'}
                  onClick={() => setDefaultStyle('academic')}
                  style={{ flex: 1 }}
                >
                  Học thuật chuẩn
                </button>
                <button
                  type="button"
                  className={defaultStyle === 'socratic' ? 'btn btn-primary' : 'btn btn-secondary'}
                  onClick={() => setDefaultStyle('socratic')}
                  style={{ flex: 1 }}
                >
                  Gợi mở Socratic
                </button>
              </div>
            </div>

            <div>
              <label style={{ display: 'block', fontSize: '13px', fontWeight: 600, marginBottom: '6px' }}>
                Màu nền giao diện
              </label>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  className={!isDarkMode ? 'btn btn-primary' : 'btn btn-secondary'}
                  onClick={() => setIsDarkMode(false)}
                  style={{ flex: 1 }}
                >
                  <Sun size={14} /> Nền Sáng
                </button>
                <button
                  type="button"
                  className={isDarkMode ? 'btn btn-primary' : 'btn btn-secondary'}
                  onClick={() => setIsDarkMode(true)}
                  style={{ flex: 1 }}
                >
                  <Moon size={14} /> Nền Tối
                </button>
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button type="button" className="btn btn-primary" onClick={() => setIsSettingsOpen(false)}>
                Xong
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
