import React from 'react';
import type { NavTab } from './Sidebar';
import {
  Download,
  GraduationCap,
  Moon,
  Search,
  SlidersHorizontal,
  Sun,
} from 'lucide-react';
import type { AppPersonaMode } from '../../types';

interface TopbarProps {
  activeTab: NavTab;
  activeChatTitle?: string;
  hasChatMessages?: boolean;
  personaMode: AppPersonaMode;
  onPersonaChange: (mode: AppPersonaMode) => void;
  isDarkMode: boolean;
  onToggleDarkMode: () => void;
  onToggleSearch?: () => void;
  onExportActiveChat?: () => void;
  totalChunksCount: number;
}

export const Topbar: React.FC<TopbarProps> = ({
  activeTab,
  activeChatTitle,
  hasChatMessages = false,
  personaMode,
  onPersonaChange,
  isDarkMode,
  onToggleDarkMode,
  onToggleSearch,
  onExportActiveChat,
  totalChunksCount,
}) => {
  const getTabLabel = () => {
    switch (activeTab) {
      case 'user-chat':
        return activeChatTitle || 'Chat mới';
      case 'user-topics':
        return 'Chuyên đề học tập';
      case 'user-quiz':
        return 'Ôn tập trắc nghiệm';
      case 'dashboard':
        return 'Thống kê tổng quan';
      case 'documents':
        return 'Kho tài liệu & MinerU';
      case 'chunking':
        return 'Trực quan hóa Chunking';
      case 'export':
        return 'Kiểm định & Xuất dữ liệu';
      case 'playground':
        return 'RAG Playground';
      default:
        return 'RAG Platform';
    }
  };

  return (
    <header
      style={{
        height: '52px',
        borderBottom: '1px solid var(--border-subtle)',
        backgroundColor: 'var(--bg-surface)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 20px',
        position: 'sticky',
        top: 0,
        zIndex: 40,
        gap: '12px',
      }}
    >
      {/* Left: Title & compact RAG counter */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
        <span
          style={{
            fontSize: '14px',
            color: 'var(--text-primary)',
            fontWeight: 700,
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            maxWidth: '42vw',
          }}
        >
          {getTabLabel()}
        </span>
        <span
          style={{
            fontSize: '11px',
            fontWeight: 600,
            color: 'var(--accent-emerald-text)',
            backgroundColor: 'var(--accent-emerald-subtle)',
            border: '1px solid var(--accent-emerald-border)',
            padding: '2px 8px',
            borderRadius: '999px',
            flexShrink: 0,
          }}
          title={`ChromaDB đang trực tuyến với ${totalChunksCount.toLocaleString()} chunks`}
        >
          {(totalChunksCount / 1000).toFixed(1)}k chunks
        </span>
      </div>

      {/* Right: Chat tools + Theme Toggle + Mode Switcher */}
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
        {activeTab === 'user-chat' && hasChatMessages && (
          <>
            {onToggleSearch && (
              <button
                type="button"
                onClick={onToggleSearch}
                className="btn btn-ghost"
                title="Tìm trong đoạn chat (Ctrl+F)"
                style={{ padding: '6px 8px' }}
              >
                <Search size={15} />
              </button>
            )}
            {onExportActiveChat && (
              <button
                type="button"
                onClick={onExportActiveChat}
                className="btn btn-ghost"
                title="Xuất hội thoại ra file .txt"
                style={{ padding: '6px 8px' }}
              >
                <Download size={15} />
              </button>
            )}
          </>
        )}

        <button
          type="button"
          onClick={onToggleDarkMode}
          className="btn btn-secondary"
          title={isDarkMode ? 'Chuyển sang nền Sáng' : 'Chuyển sang nền Tối'}
          style={{
            padding: '5px 11px',
            borderRadius: '8px',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            fontSize: '12px',
            fontWeight: 600,
          }}
        >
          {isDarkMode ? <Sun size={14} color="#fbbf24" /> : <Moon size={14} color="var(--accent-indigo)" />}
          <span>{isDarkMode ? 'Sáng' : 'Tối'}</span>
        </button>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            backgroundColor: 'var(--bg-elevated)',
            padding: '3px',
            borderRadius: '8px',
            border: '1px solid var(--border-subtle)',
          }}
        >
          <button
            type="button"
            onClick={() => onPersonaChange('USER')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '5px',
              padding: '4px 10px',
              borderRadius: '6px',
              border: personaMode === 'USER' ? '1px solid var(--border-medium)' : '1px solid transparent',
              fontSize: '12px',
              fontWeight: personaMode === 'USER' ? 600 : 500,
              cursor: 'pointer',
              backgroundColor: personaMode === 'USER' ? 'var(--bg-surface)' : 'transparent',
              color: personaMode === 'USER' ? 'var(--accent-indigo)' : 'var(--text-muted)',
            }}
          >
            <GraduationCap size={13} />
            <span>Trợ lý</span>
          </button>

          <button
            type="button"
            onClick={() => onPersonaChange('TECH')}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '5px',
              padding: '4px 10px',
              borderRadius: '6px',
              border: personaMode === 'TECH' ? '1px solid var(--border-medium)' : '1px solid transparent',
              fontSize: '12px',
              fontWeight: personaMode === 'TECH' ? 600 : 500,
              cursor: 'pointer',
              backgroundColor: personaMode === 'TECH' ? 'var(--bg-surface)' : 'transparent',
              color: personaMode === 'TECH' ? 'var(--accent-indigo)' : 'var(--text-muted)',
            }}
          >
            <SlidersHorizontal size={13} />
            <span>Studio</span>
          </button>
        </div>
      </div>
    </header>
  );
};
