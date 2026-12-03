import React, { useEffect, useRef, useState } from 'react';
import {
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  DownloadCloud,
  Edit3,
  FolderKanban,
  GraduationCap,
  LayoutDashboard,
  Library,
  MessageSquare,
  Pin,
  Plus,
  Scissors,
  Search,
  Sliders,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import type { AppPersonaMode, ChatConversation } from '../../types';

export type NavTab =
  | 'user-chat'
  | 'user-topics'
  | 'user-quiz'
  | 'dashboard'
  | 'documents'
  | 'chunking'
  | 'export'
  | 'playground';

interface SidebarProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  personaMode: AppPersonaMode;
  conversations: ChatConversation[];
  activeConversationId: string;
  onSelectConversation: (id: string) => void;
  onNewConversation: () => void;
  onDeleteConversation: (id: string) => void;
  onRenameConversation: (id: string, title: string) => void;
  onTogglePinConversation: (id: string) => void;
  onOpenSettings: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  onTabChange,
  collapsed,
  onToggleCollapse,
  personaMode,
  conversations,
  activeConversationId,
  onSelectConversation,
  onNewConversation,
  onDeleteConversation,
  onRenameConversation,
  onTogglePinConversation,
  onOpenSettings,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const editInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editingId) {
      editInputRef.current?.focus();
      editInputRef.current?.select();
    }
  }, [editingId]);

  const userSecondaryTabs: { id: NavTab; label: string; icon: React.ReactNode }[] = [
    { id: 'user-chat', label: 'Hỏi đáp AI', icon: <MessageSquare size={15} /> },
    { id: 'user-topics', label: 'Chuyên đề', icon: <BookOpen size={15} /> },
    { id: 'user-quiz', label: 'Trắc nghiệm', icon: <GraduationCap size={15} /> },
  ];

  const techNavItems: { id: NavTab; label: string; icon: React.ReactNode }[] = [
    { id: 'dashboard', label: 'Tổng quan kho dữ liệu', icon: <LayoutDashboard size={17} /> },
    { id: 'documents', label: 'Tài liệu & MinerU', icon: <FolderKanban size={17} /> },
    { id: 'chunking', label: 'Trực quan hóa Chunking', icon: <Scissors size={17} /> },
    { id: 'playground', label: 'RAG Playground', icon: <Sparkles size={17} /> },
    { id: 'export', label: 'Kiểm định & Xuất file', icon: <DownloadCloud size={17} /> },
  ];

  const sortedConversations = [...conversations].sort((a, b) => {
    if (a.isPinned && !b.isPinned) return -1;
    if (!a.isPinned && b.isPinned) return 1;
    return new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime();
  });

  const filteredConversations = sortedConversations.filter((c) =>
    c.title.toLowerCase().includes(searchQuery.trim().toLowerCase()),
  );

  const commitRename = (id: string) => {
    const trimmed = editTitle.trim();
    if (trimmed) onRenameConversation(id, trimmed);
    setEditingId(null);
  };

  return (
    <aside
      style={{
        width: collapsed ? '64px' : '256px',
        backgroundColor: 'var(--bg-sidebar)',
        borderRight: '1px solid var(--border-subtle)',
        display: 'flex',
        flexDirection: 'column',
        transition: 'width 0.2s ease',
        position: 'sticky',
        top: 0,
        height: '100vh',
        zIndex: 50,
        flexShrink: 0,
      }}
    >
      {/* Brand Header */}
      <div
        style={{
          height: '52px',
          padding: collapsed ? '0 14px' : '0 16px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: collapsed ? 'center' : 'space-between',
          borderBottom: '1px solid var(--border-subtle)',
          flexShrink: 0,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', overflow: 'hidden' }}>
          <div
            style={{
              width: '30px',
              height: '30px',
              borderRadius: '8px',
              background: 'linear-gradient(135deg, #4f46e5, #059669)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              color: '#ffffff',
              flexShrink: 0,
            }}
          >
            <Library size={15} />
          </div>
          {!collapsed && (
            <span
              style={{
                fontSize: '14px',
                fontWeight: 700,
                color: 'var(--text-primary)',
                whiteSpace: 'nowrap',
              }}
            >
              RAG AI Tutor
            </span>
          )}
        </div>

        {!collapsed && (
          <button
            type="button"
            onClick={onToggleCollapse}
            className="btn btn-ghost"
            style={{ padding: '4px', color: 'var(--text-muted)' }}
            title="Thu gọn sidebar"
          >
            <ChevronLeft size={16} />
          </button>
        )}
      </div>

      {/* USER MODE: New Chat + Conversations History + Quick Nav */}
      {personaMode === 'USER' ? (
        <>
          <div style={{ padding: collapsed ? '10px' : '12px 12px 8px' }}>
            <button
              type="button"
              onClick={() => {
                onNewConversation();
                onTabChange('user-chat');
              }}
              className="btn btn-primary"
              style={{
                width: '100%',
                justifyContent: collapsed ? 'center' : 'flex-start',
                padding: collapsed ? '8px' : '8px 12px',
                borderRadius: '10px',
                fontSize: '13px',
                fontWeight: 600,
              }}
              title="Cuộc trò chuyện mới"
            >
              <Plus size={16} />
              {!collapsed && <span>Chat mới</span>}
            </button>
          </div>

          {!collapsed && (
            <div
              style={{
                flex: 1,
                minHeight: 0,
                display: 'flex',
                flexDirection: 'column',
                padding: '2px 10px 8px',
              }}
            >
              {conversations.length > 3 && (
                <div
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '5px 9px',
                    borderRadius: '8px',
                    backgroundColor: 'var(--bg-elevated)',
                    marginBottom: '6px',
                  }}
                >
                  <Search size={13} color="var(--text-muted)" />
                  <input
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Tìm hội thoại..."
                    style={{
                      border: 'none',
                      outline: 'none',
                      background: 'transparent',
                      color: 'var(--text-primary)',
                      fontSize: '12px',
                      flex: 1,
                      minWidth: 0,
                    }}
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
                    >
                      <X size={12} />
                    </button>
                  )}
                </div>
              )}

              <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '2px' }}>
                {filteredConversations.map((conv) => {
                  const isSelected = conv.id === activeConversationId && activeTab === 'user-chat';
                  const isEditing = editingId === conv.id;
                  return (
                    <div
                      key={conv.id}
                      className={`conv-item-row ${isSelected ? 'active' : ''}`}
                      onClick={() => {
                        if (!isEditing) {
                          onSelectConversation(conv.id);
                          onTabChange('user-chat');
                        }
                      }}
                    >
                      {conv.isPinned ? (
                        <Pin size={12} color="var(--accent-indigo)" style={{ flexShrink: 0 }} />
                      ) : (
                        <MessageSquare size={12} color="var(--text-faint)" style={{ flexShrink: 0 }} />
                      )}

                      {isEditing ? (
                        <div
                          style={{ display: 'flex', alignItems: 'center', gap: '4px', flex: 1, minWidth: 0 }}
                          onClick={(e) => e.stopPropagation()}
                        >
                          <input
                            ref={editInputRef}
                            value={editTitle}
                            onChange={(e) => setEditTitle(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') commitRename(conv.id);
                              if (e.key === 'Escape') setEditingId(null);
                            }}
                            style={{
                              flex: 1,
                              minWidth: 0,
                              fontSize: '12px',
                              padding: '2px 5px',
                              borderRadius: '5px',
                              border: '1px solid var(--accent-indigo)',
                              background: 'var(--bg-surface)',
                              color: 'var(--text-primary)',
                              outline: 'none',
                            }}
                          />
                          <button
                            type="button"
                            onClick={() => commitRename(conv.id)}
                            style={{ background: 'none', border: 'none', color: 'var(--accent-emerald)', cursor: 'pointer' }}
                          >
                            <Check size={13} />
                          </button>
                        </div>
                      ) : (
                        <>
                          <span
                            style={{
                              flex: 1,
                              minWidth: 0,
                              fontSize: '12.5px',
                              fontWeight: isSelected ? 600 : 400,
                              color: isSelected ? 'var(--accent-indigo-text)' : 'var(--text-primary)',
                              whiteSpace: 'nowrap',
                              overflow: 'hidden',
                              textOverflow: 'ellipsis',
                            }}
                            title={conv.title}
                          >
                            {conv.title}
                          </span>

                          <div className="conv-item-actions" onClick={(e) => e.stopPropagation()}>
                            <button
                              type="button"
                              onClick={() => onTogglePinConversation(conv.id)}
                              title={conv.isPinned ? 'Bỏ ghim' : 'Ghim'}
                              style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', padding: '2px' }}
                            >
                              <Pin size={12} />
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setEditingId(conv.id);
                                setEditTitle(conv.title);
                              }}
                              title="Đổi tên"
                              style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', padding: '2px' }}
                            >
                              <Edit3 size={12} />
                            </button>
                            <button
                              type="button"
                              onClick={() => onDeleteConversation(conv.id)}
                              title="Xóa"
                              style={{ background: 'none', border: 'none', color: 'var(--accent-rose)', cursor: 'pointer', padding: '2px' }}
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {collapsed && <div style={{ flex: 1 }} />}

          {/* Compact Footer Tabs + Settings */}
          <div
            style={{
              padding: '8px 10px',
              borderTop: '1px solid var(--border-subtle)',
              display: 'flex',
              flexDirection: 'column',
              gap: '2px',
            }}
          >
            {userSecondaryTabs.map((item) => {
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onTabChange(item.id)}
                  title={item.label}
                  className="btn btn-ghost"
                  style={{
                    width: '100%',
                    justifyContent: collapsed ? 'center' : 'flex-start',
                    padding: '7px 10px',
                    fontSize: '12.5px',
                    fontWeight: isActive ? 600 : 500,
                    backgroundColor: isActive ? 'var(--accent-indigo-subtle)' : 'transparent',
                    color: isActive ? 'var(--accent-indigo-text)' : 'var(--text-secondary)',
                  }}
                >
                  {item.icon}
                  {!collapsed && <span>{item.label}</span>}
                </button>
              );
            })}

            <button
              type="button"
              onClick={onOpenSettings}
              className="btn btn-ghost"
              style={{
                width: '100%',
                justifyContent: collapsed ? 'center' : 'flex-start',
                padding: '7px 10px',
                fontSize: '12.5px',
              }}
              title="Cài đặt RAG & Trợ giảng"
            >
              <Sliders size={15} />
              {!collapsed && <span>Cài đặt</span>}
            </button>

            {collapsed && (
              <button
                type="button"
                onClick={onToggleCollapse}
                className="btn btn-ghost"
                style={{ width: '100%', justifyContent: 'center', padding: '7px' }}
                title="Mở rộng sidebar"
              >
                <ChevronRight size={15} />
              </button>
            )}
          </div>
        </>
      ) : (
        /* TECH STUDIO NAVIGATION */
        <>
          <nav style={{ padding: '12px 10px', flex: 1, display: 'flex', flexDirection: 'column', gap: '3px' }}>
            {techNavItems.map((item) => {
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onTabChange(item.id)}
                  title={item.label}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: collapsed ? 'center' : 'flex-start',
                    gap: '10px',
                    padding: '9px 10px',
                    width: '100%',
                    borderRadius: '9px',
                    backgroundColor: isActive ? 'var(--accent-indigo-subtle)' : 'transparent',
                    color: isActive ? 'var(--accent-indigo-text)' : 'var(--text-secondary)',
                    border: '1px solid',
                    borderColor: isActive ? 'var(--accent-indigo-border)' : 'transparent',
                    cursor: 'pointer',
                    fontSize: '13px',
                    fontWeight: isActive ? 600 : 500,
                    textAlign: 'left',
                  }}
                >
                  {item.icon}
                  {!collapsed && <span>{item.label}</span>}
                </button>
              );
            })}
          </nav>

          {collapsed && (
            <div style={{ padding: '8px 10px', borderTop: '1px solid var(--border-subtle)' }}>
              <button
                type="button"
                onClick={onToggleCollapse}
                className="btn btn-ghost"
                style={{ width: '100%', justifyContent: 'center', padding: '7px' }}
                title="Mở rộng sidebar"
              >
                <ChevronRight size={15} />
              </button>
            </div>
          )}
        </>
      )}
    </aside>
  );
};
