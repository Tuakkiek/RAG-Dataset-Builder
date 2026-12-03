import React, { useEffect, useRef, useState } from 'react';
import {
  BookmarkCheck,
  FileText,
  Search,
  Sparkles,
  Upload,
  X,
} from 'lucide-react';
import type {
  ChatAttachment,
  ChatConversation,
  ChatMessage,
  Citation,
  TutorStyle,
} from '../../types';
import { ragApi } from '../../api/client';
import { ChatInput } from './ChatInput';
import { ChatMessageItem } from './ChatMessageItem';
import { ImageLightbox } from './ImageLightbox';
import { DocumentViewerModal } from './DocumentViewerModal';

interface UserChatViewProps {
  conversation: ChatConversation;
  onUpdateConversation: (updater: (prev: ChatConversation) => ChatConversation) => void;
  initialQuery?: string;
  onConsumeInitialQuery?: () => void;
  topK: number;
  totalDocsCount: number;
  showSearchBar: boolean;
  onCloseSearchBar: () => void;
}

const STARTER_PROMPTS = [
  {
    title: 'Giải thuật Tìm kiếm A*',
    desc: 'Nguyên lý f(n) = g(n) + h(n) và điều kiện tối ưu',
    query: 'Thuật toán A* hoạt động như thế nào và điều kiện nào đảm bảo tính tối ưu?',
  },
  {
    title: 'Contrastive Divergence (RBM)',
    desc: 'Quy trình k bước Gibbs sampling trong RBM',
    query: 'Quy trình thuật toán Contrastive Divergence (CD) huấn luyện RBM?',
  },
  {
    title: 'Entropy & Decision Tree',
    desc: 'Công thức Information Gain & phân nhánh',
    query: 'How is Information or Entropy defined in decision tree learning?',
  },
  {
    title: 'Cơ chế Self-Attention',
    desc: 'Scaled Dot-Product Attention trong Transformer',
    query: 'Giải thích cơ chế Self-Attention trong Transformer và công thức Scaled Dot-Product Attention.',
  },
];

export const UserChatView: React.FC<UserChatViewProps> = ({
  conversation,
  onUpdateConversation,
  initialQuery = '',
  onConsumeInitialQuery,
  topK,
  totalDocsCount,
  showSearchBar,
  onCloseSearchBar,
}) => {
  const [isGenerating, setIsGenerating] = useState(false);
  const [streamingMsgId, setStreamingMsgId] = useState<string | null>(null);
  const [streamingStatus, setStreamingStatus] = useState<string>('');
  const [inChatSearch, setInChatSearch] = useState('');
  const [externalText, setExternalText] = useState('');

  // Modals
  const [lightbox, setLightbox] = useState<{ url: string; name: string; subtitle?: string } | null>(null);
  const [viewingDoc, setViewingDoc] = useState<ChatAttachment | null>(null);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);

  // Drag & drop + streaming typewriter refs
  const [isDragging, setIsDragging] = useState(false);
  const [droppedFilesBatch, setDroppedFilesBatch] = useState<{ id: number; files: File[] } | null>(null);
  const dragCounterRef = useRef(0);
  const abortControllerRef = useRef<AbortController | null>(null);
  const typewriterTimerRef = useRef<number | null>(null);
  const targetTextRef = useRef<string>('');
  const displayedLenRef = useRef<number>(0);
  const streamFinishedRef = useRef<boolean>(false);
  const bottomAnchorRef = useRef<HTMLDivElement>(null);

  const stopTypewriter = () => {
    if (typewriterTimerRef.current !== null) {
      window.clearInterval(typewriterTimerRef.current);
      typewriterTimerRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      stopTypewriter();
      abortControllerRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (initialQuery) {
      setExternalText(initialQuery);
      onConsumeInitialQuery?.();
    }
  }, [initialQuery, onConsumeInitialQuery]);

  const lastMsgContentLen =
    conversation.messages[conversation.messages.length - 1]?.content?.length || 0;

  useEffect(() => {
    bottomAnchorRef.current?.scrollIntoView({
      behavior: streamingMsgId ? 'auto' : 'smooth',
    });
  }, [conversation.messages.length, lastMsgContentLen, streamingMsgId]);

  const handleSendMessage = async (text: string, attachments: ChatAttachment[]) => {
    if (isGenerating) return;
    const trimmed = text.trim();
    if (!trimmed && attachments.length === 0) return;

    stopTypewriter();
    const controller = new AbortController();
    abortControllerRef.current = controller;
    targetTextRef.current = '';
    displayedLenRef.current = 0;
    streamFinishedRef.current = false;

    const nowTime = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    const userMsgId = `usr_${Date.now()}`;
    const aiMsgId = `ai_${Date.now() + 1}`;

    const serializableAtts: ChatAttachment[] = attachments.map((a) => ({
      id: a.id,
      type: a.type,
      name: a.name,
      sizeBytes: a.sizeBytes,
      mimeType: a.mimeType,
      language: a.language,
      url: a.url,
    }));

    const userMessage: ChatMessage = {
      id: userMsgId,
      sender: 'user',
      content: trimmed || (attachments.length > 0 ? 'Phân tích tài liệu / hình ảnh đính kèm.' : ''),
      timestamp: nowTime,
      attachments: serializableAtts.length > 0 ? serializableAtts : undefined,
    };

    const placeholderAiMessage: ChatMessage = {
      id: aiMsgId,
      sender: 'assistant',
      content: '',
      timestamp: nowTime,
    };

    const autoTitle =
      conversation.messages.length === 0
        ? (trimmed || attachments[0]?.name || 'Hỏi đáp đa phương thức').slice(0, 52)
        : conversation.title;

    const historyPayload = conversation.messages.slice(-6).map((m) => ({
      sender: m.sender,
      content: m.content,
    }));

    onUpdateConversation((prev) => ({
      ...prev,
      title: autoTitle,
      updatedAt: new Date().toISOString(),
      messages: [...prev.messages, userMessage, placeholderAiMessage],
    }));

    setIsGenerating(true);
    setStreamingMsgId(aiMsgId);
    setStreamingStatus(
      attachments.length > 0
        ? 'Đang phân tích ảnh & tài liệu đính kèm...'
        : 'Đang truy xuất ChromaDB...',
    );

    typewriterTimerRef.current = window.setInterval(() => {
      const target = targetTextRef.current;
      const shown = displayedLenRef.current;

      if (shown < target.length) {
        const backlog = target.length - shown;
        const charsPerTick = streamFinishedRef.current
          ? Math.max(5, Math.min(18, Math.ceil(backlog / 16)))
          : Math.max(4, Math.min(10, Math.ceil(backlog / 24)));
        const nextLen = Math.min(target.length, shown + charsPerTick);
        displayedLenRef.current = nextLen;
        const partial = target.slice(0, nextLen);

        onUpdateConversation((prev) => ({
          ...prev,
          updatedAt: new Date().toISOString(),
          messages: prev.messages.map((m) =>
            m.id === aiMsgId ? { ...m, content: partial } : m,
          ),
        }));
      } else if (streamFinishedRef.current) {
        stopTypewriter();
        abortControllerRef.current = null;
        setIsGenerating(false);
        setStreamingMsgId(null);
        setStreamingStatus('');
      }
    }, 16);

    const callbacks = {
      onStatus: (statusText: string) => {
        setStreamingStatus(statusText);
      },
      onMeta: (meta: any) => {
        onUpdateConversation((prev) => ({
          ...prev,
          updatedAt: new Date().toISOString(),
          messages: prev.messages.map((m) => {
            if (m.id === userMsgId && meta.attachments && meta.attachments.length > 0) {
              return { ...m, attachments: meta.attachments };
            }
            if (m.id === aiMsgId) {
              return {
                ...m,
                citations: meta.citations,
                relatedImages: meta.relatedImages,
                suggestedFollowUps: meta.suggestedFollowUps,
                retrievalMeta: meta.retrievalMeta,
              };
            }
            return m;
          }),
        }));
      },
      onDelta: (deltaText: string) => {
        targetTextRef.current += deltaText;
      },
      onError: (errText: string) => {
        targetTextRef.current += `\nLỗi xử lý: ${errText}`;
      },
    };

    try {
      if (attachments.length > 0) {
        const fd = new FormData();
        fd.append('message', trimmed);
        fd.append('knowledgeScope', conversation.knowledgeScope);
        fd.append('persona', conversation.tutorStyle);
        fd.append('topK', String(topK));
        fd.append('conversationHistory', JSON.stringify(historyPayload));

        for (const att of attachments) {
          if (!att.file) continue;
          if (att.type === 'image') {
            fd.append('images', att.file);
          } else {
            fd.append('files', att.file);
          }
        }
        await ragApi.streamMultimodalChat(fd, callbacks, controller.signal);
      } else {
        await ragApi.streamChatCompletion(
          {
            message: trimmed,
            knowledgeScope: conversation.knowledgeScope,
            persona: conversation.tutorStyle,
            conversationHistory: historyPayload,
            topK,
          },
          callbacks,
          controller.signal,
        );
      }
    } catch (err: any) {
      if (err?.name === 'AbortError') {
        stopTypewriter();
        if (!displayedLenRef.current) {
          onUpdateConversation((prev) => ({
            ...prev,
            messages: prev.messages.map((m) =>
              m.id === aiMsgId
                ? { ...m, content: '*(Đã dừng tạo câu trả lời)*' }
                : m,
            ),
          }));
        }
        abortControllerRef.current = null;
        setIsGenerating(false);
        setStreamingMsgId(null);
        setStreamingStatus('');
        return;
      } else {
        targetTextRef.current = `Không thể kết nối tới Backend RAG (\`/api/v1\`). Vui lòng kiểm tra server FastAPI đang chạy.\n\nChi tiết: \`${String(err)}\``;
      }
    } finally {
      streamFinishedRef.current = true;
    }
  };

  const handleRegenerate = () => {
    const msgs = conversation.messages;
    if (msgs.length < 2 || isGenerating) return;
    const lastUser = [...msgs].reverse().find((m) => m.sender === 'user');
    if (!lastUser) return;

    onUpdateConversation((prev) => ({
      ...prev,
      messages: prev.messages.slice(0, -1),
    }));
    handleSendMessage(lastUser.content, []);
  };

  const handleReaction = (msgId: string, reaction: 'like' | 'dislike') => {
    onUpdateConversation((prev) => ({
      ...prev,
      messages: prev.messages.map((m) =>
        m.id === msgId ? { ...m, reaction: m.reaction === reaction ? null : reaction } : m,
      ),
    }));
  };

  const handleChangeScope = (scope: string) => {
    onUpdateConversation((prev) => ({ ...prev, knowledgeScope: scope }));
  };

  const handleChangeStyle = (style: TutorStyle) => {
    onUpdateConversation((prev) => ({ ...prev, tutorStyle: style }));
  };

  const handleDragEnter = (e: React.DragEvent) => {
    e.preventDefault();
    dragCounterRef.current += 1;
    if (e.dataTransfer.types.includes('Files')) setIsDragging(true);
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    dragCounterRef.current -= 1;
    if (dragCounterRef.current <= 0) {
      dragCounterRef.current = 0;
      setIsDragging(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    dragCounterRef.current = 0;
    setIsDragging(false);
    const files = Array.from(e.dataTransfer.files || []);
    if (files.length > 0) setDroppedFilesBatch({ id: Date.now(), files });
  };

  const visibleMessages = inChatSearch.trim()
    ? conversation.messages.filter((m) =>
        m.content.toLowerCase().includes(inChatSearch.trim().toLowerCase()),
      )
    : conversation.messages;

  const lastAssistantId = [...visibleMessages]
    .reverse()
    .find((m) => m.sender === 'assistant')?.id;

  return (
    <div
      className="chat-workspace"
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
    >
      {isDragging && (
        <div className="drag-overlay">
          <div
            style={{
              width: '52px',
              height: '52px',
              borderRadius: '14px',
              backgroundColor: 'var(--accent-indigo)',
              color: '#ffffff',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            <Upload size={24} />
          </div>
          <div style={{ fontSize: '15px', fontWeight: 700, color: 'var(--text-primary)' }}>
            Thả ảnh hoặc tài liệu vào đây
          </div>
          <div style={{ fontSize: '12.5px', color: 'var(--text-secondary)' }}>
            Hỗ trợ PNG, JPG, WebP, PDF, DOCX, TXT, MD, Python, Notebook
          </div>
        </div>
      )}

      {/* Search bar (only shown when triggered from Topbar or Ctrl+F) */}
      {showSearchBar && (
        <div
          style={{
            padding: '8px 24px',
            borderBottom: '1px solid var(--border-subtle)',
            backgroundColor: 'var(--bg-surface)',
            display: 'flex',
            justifyContent: 'center',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              padding: '5px 12px',
              borderRadius: '9px',
              border: '1px solid var(--border-medium)',
              backgroundColor: 'var(--bg-elevated)',
              width: '100%',
              maxWidth: '460px',
            }}
          >
            <Search size={14} color="var(--text-muted)" />
            <input
              value={inChatSearch}
              onChange={(e) => setInChatSearch(e.target.value)}
              placeholder="Tìm từ khóa trong đoạn chat..."
              autoFocus
              style={{
                border: 'none',
                outline: 'none',
                background: 'transparent',
                color: 'var(--text-primary)',
                fontSize: '13px',
                flex: 1,
              }}
            />
            <button
              type="button"
              onClick={() => {
                setInChatSearch('');
                onCloseSearchBar();
              }}
              style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
            >
              <X size={14} />
            </button>
          </div>
        </div>
      )}

      {/* Scrollable Chat Messages or Clean Empty State */}
      <div className="chat-scroll-area">
        <div className="chat-container-inner">
          {visibleMessages.length === 0 ? (
            <div
              style={{
                padding: '44px 12px 16px',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                textAlign: 'center',
                gap: '14px',
              }}
            >
              <div
                style={{
                  width: '48px',
                  height: '48px',
                  borderRadius: '14px',
                  background: 'linear-gradient(135deg, #4f46e5, #059669)',
                  color: '#ffffff',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  boxShadow: '0 8px 20px rgba(79, 70, 229, 0.24)',
                }}
              >
                <Sparkles size={23} />
              </div>

              <div>
                <h1
                  style={{
                    fontSize: '22px',
                    fontWeight: 700,
                    color: 'var(--text-primary)',
                    letterSpacing: '-0.02em',
                  }}
                >
                  Bạn muốn tìm hiểu gì về AI hôm nay?
                </h1>
                <p
                  style={{
                    fontSize: '13.5px',
                    color: 'var(--text-muted)',
                    maxWidth: '520px',
                    margin: '6px auto 0',
                  }}
                >
                  Đối soát trực tiếp trên {totalDocsCount} tài liệu học thuật · Hỗ trợ ảnh, PDF, DOCX & mã nguồn
                </p>
              </div>

              <div
                style={{
                  width: '100%',
                  maxWidth: '680px',
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(250px, 1fr))',
                  gap: '10px',
                  marginTop: '10px',
                  textAlign: 'left',
                }}
              >
                {STARTER_PROMPTS.map((item, idx) => (
                  <button
                    key={idx}
                    type="button"
                    className="card"
                    onClick={() => handleSendMessage(item.query, [])}
                    style={{
                      padding: '13px 15px',
                      cursor: 'pointer',
                      textAlign: 'left',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '3px',
                    }}
                  >
                    <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--text-primary)' }}>
                      {item.title}
                    </div>
                    <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                      {item.desc}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            visibleMessages.map((msg) => (
              <ChatMessageItem
                key={msg.id}
                message={msg}
                isLastAssistant={msg.id === lastAssistantId}
                isStreaming={msg.id === streamingMsgId}
                streamingStatus={msg.id === streamingMsgId ? streamingStatus : ''}
                onViewImage={(url, name, subtitle) => setLightbox({ url, name, subtitle })}
                onViewDocument={(att) => setViewingDoc(att)}
                onSelectFollowUp={(q) => handleSendMessage(q, [])}
                onRegenerate={handleRegenerate}
                onReaction={handleReaction}
                onOpenCitation={(c) => setActiveCitation(c)}
              />
            ))
          )}

          <div ref={bottomAnchorRef} />
        </div>
      </div>

      {/* Multimodal Chat Input */}
      <ChatInput
        onSendMessage={handleSendMessage}
        onViewImage={(url, name) => setLightbox({ url, name })}
        onViewDocument={(att) => setViewingDoc(att)}
        isGenerating={isGenerating}
        onStopGenerating={() => {
          streamFinishedRef.current = true;
          stopTypewriter();
          abortControllerRef.current?.abort();
          setIsGenerating(false);
          setStreamingMsgId(null);
          setStreamingStatus('');
        }}
        externalText={externalText}
        droppedFilesBatch={droppedFilesBatch}
        knowledgeScope={conversation.knowledgeScope}
        onChangeKnowledgeScope={handleChangeScope}
        tutorStyle={conversation.tutorStyle}
        onChangeTutorStyle={handleChangeStyle}
        totalDocsCount={totalDocsCount}
      />

      <ImageLightbox
        imageUrl={lightbox?.url || null}
        imageName={lightbox?.name}
        subtitle={lightbox?.subtitle}
        onClose={() => setLightbox(null)}
      />

      <DocumentViewerModal attachment={viewingDoc} onClose={() => setViewingDoc(null)} />

      {activeCitation && (
        <div className="modal-backdrop" onClick={() => setActiveCitation(null)}>
          <div
            className="card"
            onClick={(e) => e.stopPropagation()}
            style={{
              width: '100%',
              maxWidth: '620px',
              maxHeight: '80vh',
              display: 'flex',
              flexDirection: 'column',
              gap: '12px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <BookmarkCheck size={17} color="var(--accent-emerald)" />
                <div>
                  <div style={{ fontSize: '14px', fontWeight: 700, color: 'var(--text-primary)' }}>
                    {activeCitation.documentTitle}
                  </div>
                  <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                    Trang {activeCitation.pageNumber} • <code>{activeCitation.chunkId}</code> •{' '}
                    <strong>{(activeCitation.similarityScore * 100).toFixed(1)}%</strong>
                  </div>
                </div>
              </div>
              <button
                type="button"
                className="btn btn-ghost"
                onClick={() => setActiveCitation(null)}
                style={{ padding: '4px' }}
              >
                <X size={17} />
              </button>
            </div>

            <div
              style={{
                padding: '14px',
                borderRadius: '10px',
                border: '1px solid var(--border-subtle)',
                backgroundColor: 'var(--bg-elevated)',
                fontSize: '13.5px',
                lineHeight: 1.68,
                color: 'var(--text-primary)',
                overflowY: 'auto',
                whiteSpace: 'pre-wrap',
              }}
            >
              <FileText size={14} style={{ marginRight: '6px', verticalAlign: 'middle', color: 'var(--accent-indigo)' }} />
              {activeCitation.snippet}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
