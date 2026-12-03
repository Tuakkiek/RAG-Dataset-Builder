import React, { useEffect, useState } from 'react';
import { 
  Send, 
  BookOpen, 
  Copy, 
  Check, 
  ExternalLink, 
  X, 
  FileText,
  BookmarkCheck,
  Sparkles
} from 'lucide-react';
import type { ChatMessage, Citation } from '../../types';
import { ragApi } from '../../api/client';

interface UserChatViewProps {
  initialQuery?: string;
}

const FormattedMessageText: React.FC<{ content: string }> = ({ content }) => {
  const renderInline = (text: string) => {
    const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g);
    return parts.map((part, idx) => {
      if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
        return <strong key={idx} style={{ fontWeight: 600 }}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
        return <em key={idx} style={{ fontStyle: 'italic' }}>{part.slice(1, -1)}</em>;
      }
      if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
        return (
          <code
            key={idx}
            style={{
              backgroundColor: 'rgba(79, 70, 229, 0.08)',
              color: 'var(--accent-indigo-text)',
              padding: '1px 5px',
              borderRadius: '4px',
              fontSize: '0.9em',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      return <React.Fragment key={idx}>{part}</React.Fragment>;
    });
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
      {content.split('\n').map((line, i) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={i} style={{ height: '4px' }} />;
        if (trimmed.startsWith('### ')) {
          return (
            <div key={i} style={{ fontSize: '15px', fontWeight: 700, color: 'var(--text-primary)', marginTop: '6px' }}>
              {renderInline(trimmed.slice(4))}
            </div>
          );
        }
        if (trimmed.startsWith('- ')) {
          return (
            <div key={i} style={{ paddingLeft: '14px', display: 'flex', gap: '8px' }}>
              <span>•</span>
              <span>{renderInline(trimmed.slice(2))}</span>
            </div>
          );
        }
        return <div key={i}>{renderInline(line)}</div>;
      })}
    </div>
  );
};

export const UserChatView: React.FC<UserChatViewProps> = ({ initialQuery = '' }) => {
  const [totalChunksCount, setTotalChunksCount] = useState<number>(82604);
  const [totalDocsCount, setTotalDocsCount] = useState<number>(380);
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'msg_1',
      sender: 'assistant',
      content: `Hệ thống đã lập chỉ mục **380 tài liệu học thuật (82,604 chunks)** môn Trí tuệ Nhân tạo vào **ChromaDB** (sách kinh điển, giáo trình, bài báo khoa học, bài giảng MIT, Cornell, Maryland và UC Berkeley).

Mọi câu trả lời đều được **trích dẫn số trang, chunk ID và tên tài liệu cụ thể** để bạn đối soát. Bạn có thể đặt câu hỏi về giải thuật tìm kiếm, CSP, lý thuyết trò chơi, học tăng cường hoặc học sâu.`,
      timestamp: 'Sẵn sàng',
      suggestedFollowUps: [
        'Thuật toán A* hoạt động như thế nào và điều kiện tối ưu?',
        'Quy trình thuật toán Contrastive Divergence (CD) huấn luyện RBM?',
        'How is Information or Entropy defined in decision tree learning?'
      ]
    }
  ]);

  const [input, setInput] = useState<string>(initialQuery);
  const [isTyping, setIsTyping] = useState<boolean>(false);
  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [knowledgeScope, setKnowledgeScope] = useState<string>('ALL');

  useEffect(() => {
    if (initialQuery) {
      setInput(initialQuery);
    }
  }, [initialQuery]);

  useEffect(() => {
    ragApi.getAnalyticsOverview()
      .then((stats) => {
        if (stats.totalChunks > 0) setTotalChunksCount(stats.totalChunks);
        if (stats.totalDocuments > 0) setTotalDocsCount(stats.totalDocuments);
      })
      .catch(() => {});
  }, []);

  const handleSend = async (queryText?: string) => {
    const textToSend = (queryText || input).trim();
    if (!textToSend || isTyping) return;

    const userMsg: ChatMessage = {
      id: `usr_${Date.now()}`,
      sender: 'user',
      content: textToSend,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    setMessages(prev => [...prev, userMsg]);
    if (!queryText) setInput('');
    setIsTyping(true);

    try {
      const historyPayload = messages.slice(-6).map((m) => ({
        sender: m.sender,
        content: m.content,
      }));
      const res = await ragApi.chatCompletion({
        message: textToSend,
        knowledgeScope,
        conversationHistory: historyPayload,
        topK: 5,
      });

      const aiResponse: ChatMessage = {
        id: `ai_${Date.now()}`,
        sender: 'assistant',
        content: res.answer,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        citations: res.citations,
        suggestedFollowUps: res.suggestedFollowUps,
      };
      setMessages(prev => [...prev, aiResponse]);
    } catch (err) {
      const aiErr: ChatMessage = {
        id: `err_${Date.now()}`,
        sender: 'assistant',
        content: `Không thể kết nối tới Backend RAG (http://localhost:8000). Vui lòng kiểm tra server FastAPI đang chạy.\n\nChi tiết: ${String(err)}`,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };
      setMessages(prev => [...prev, aiErr]);
    } finally {
      setIsTyping(false);
    }
  };

  const handleCopy = (id: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  return (
    <div className="page-wrapper" style={{ maxWidth: '920px', margin: '0 auto', gap: '20px' }}>
      {/* Scope Filter Bar (Academic Slate Style) */}
      <div 
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          padding: '12px 18px',
          backgroundColor: '#ffffff',
          borderRadius: 'var(--radius-md)',
          border: '1px solid var(--border-subtle)',
          boxShadow: 'var(--shadow-card)',
          fontSize: '13px'
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <BookOpen size={16} color="var(--accent-indigo)" />
          <span style={{ color: 'var(--text-secondary)', fontWeight: 600 }}>Nguồn tra cứu:</span>
          <select
            value={knowledgeScope}
            onChange={(e) => setKnowledgeScope(e.target.value)}
            className="input-control"
            style={{ width: 'auto', padding: '5px 12px', fontSize: '13px', height: '34px', borderColor: 'var(--border-medium)' }}
          >
            <option value="ALL">Toàn bộ {totalDocsCount} tài liệu & giáo trình</option>
            <option value="VI_TEXTBOOKS">Sách & Giáo trình (Books & Textbooks)</option>
            <option value="INTL_UNIVERSITIES">ĐH Quốc tế (Cornell, MIT, UCB, Maryland)</option>
            <option value="PAPERS">Bài báo KH & Báo cáo kỹ thuật</option>
            <option value="GUIDES">Hướng dẫn thực hành & Ghi chú</option>
          </select>
        </div>

        <div className="badge badge-indigo">
          <span>Kho tài liệu: <strong>{totalChunksCount.toLocaleString()} chunks</strong></span>
        </div>
      </div>

      {/* Messages Stream */}
      <div 
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: '24px',
          minHeight: '440px',
          maxHeight: '620px',
          overflowY: 'auto',
          paddingRight: '6px'
        }}
      >
        {messages.map((msg) => {
          const isUser = msg.sender === 'user';
          return (
            <div 
              key={msg.id}
              style={{
                display: 'flex',
                flexDirection: 'column',
                alignItems: isUser ? 'flex-end' : 'flex-start',
                gap: '6px'
              }}
            >
              {/* Sender label & time */}
              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                {isUser ? 'Bạn' : 'Hệ thống tra cứu'} • {msg.timestamp}
              </div>

              {/* Message Box */}
              <div 
                style={{
                  maxWidth: isUser ? '80%' : '100%',
                  backgroundColor: isUser ? 'var(--accent-indigo-subtle)' : '#ffffff',
                  border: isUser ? '1px solid var(--accent-indigo-border)' : '1px solid var(--border-subtle)',
                  borderRadius: 'var(--radius-lg)',
                  padding: '18px 22px',
                  color: isUser ? 'var(--accent-indigo-text)' : 'var(--text-primary)',
                  fontSize: '14.5px',
                  lineHeight: '1.75',
                  boxShadow: 'var(--shadow-card)'
                }}
              >
                <FormattedMessageText content={msg.content} />

                {/* Academic Footnotes / Citations (Perplexity Style with Emerald) */}
                {msg.citations && msg.citations.length > 0 && (
                  <div style={{ marginTop: '18px', paddingTop: '14px', borderTop: '1px solid var(--border-subtle)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '12px', fontWeight: 600, color: 'var(--accent-emerald-text)', marginBottom: '10px' }}>
                      <BookmarkCheck size={14} color="var(--accent-emerald)" />
                      <span>NGUỒN THAM CHIẾU ĐỐI SOÁT TỪ GIÁO TRÌNH:</span>
                    </div>

                    <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                      {msg.citations.map((cite, cIdx) => (
                        <div
                          key={cite.id}
                          onClick={() => setActiveCitation(cite)}
                          style={{
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'space-between',
                            padding: '10px 14px',
                            borderRadius: '8px',
                            backgroundColor: '#ffffff',
                            border: '1px solid var(--accent-emerald-border)',
                            cursor: 'pointer',
                            fontSize: '13px',
                            transition: 'all 0.15s ease'
                          }}
                          onMouseEnter={(e) => {
                            e.currentTarget.style.backgroundColor = 'var(--accent-emerald-subtle)';
                            e.currentTarget.style.borderColor = 'var(--accent-emerald)';
                          }}
                          onMouseLeave={(e) => {
                            e.currentTarget.style.backgroundColor = '#ffffff';
                            e.currentTarget.style.borderColor = 'var(--accent-emerald-border)';
                          }}
                        >
                          <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                            <span style={{ color: 'var(--accent-emerald)', fontWeight: 700, fontSize: '13px' }}>
                              [{cIdx + 1}]
                            </span>
                            <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
                              {cite.documentTitle}
                            </span>
                            <span style={{ color: 'var(--text-muted)' }}>
                              — Trang {cite.pageNumber}
                            </span>
                          </div>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                            <span className="badge badge-emerald" style={{ fontSize: '11.5px', padding: '2px 8px' }}>
                              {(cite.similarityScore * 100).toFixed(1)}% khớp
                            </span>
                            <ExternalLink size={13} color="var(--accent-emerald)" />
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Follow-up Question Chips */}
              {msg.suggestedFollowUps && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginTop: '4px' }}>
                  {msg.suggestedFollowUps.map((q, qIdx) => (
                    <button
                      key={qIdx}
                      onClick={() => handleSend(q)}
                      style={{
                        fontSize: '12.5px',
                        padding: '6px 14px',
                        borderRadius: '8px',
                        backgroundColor: '#ffffff',
                        border: '1px solid var(--border-medium)',
                        color: 'var(--text-secondary)',
                        cursor: 'pointer',
                        transition: 'all 0.15s ease',
                        boxShadow: '0 1px 2px rgba(15, 23, 42, 0.03)',
                        fontFamily: 'var(--font-sans)',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '6px'
                      }}
                      onMouseEnter={(e) => {
                        e.currentTarget.style.borderColor = 'var(--accent-indigo)';
                        e.currentTarget.style.color = 'var(--accent-indigo)';
                        e.currentTarget.style.backgroundColor = 'var(--accent-indigo-subtle)';
                      }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.borderColor = 'var(--border-medium)';
                        e.currentTarget.style.color = 'var(--text-secondary)';
                        e.currentTarget.style.backgroundColor = '#ffffff';
                      }}
                    >
                      <Sparkles size={12} color="var(--accent-indigo)" />
                      <span>{q}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}

        {isTyping && (
          <div style={{ fontSize: '13px', color: 'var(--accent-indigo)', display: 'flex', alignItems: 'center', gap: '8px', padding: '8px 0', fontWeight: 500 }}>
            <span style={{ width: '8px', height: '8px', borderRadius: '50%', backgroundColor: 'var(--accent-indigo)', display: 'inline-block' }} />
            <span>Đang tra cứu và trích xuất tài liệu đối soát...</span>
          </div>
        )}
      </div>

      {/* Input Form Bar (Crisp Academic Style) */}
      <div 
        style={{
          display: 'flex',
          gap: '10px',
          alignItems: 'center',
          backgroundColor: '#ffffff',
          borderRadius: 'var(--radius-lg)',
          padding: '8px 14px',
          border: '1px solid var(--border-medium)',
          boxShadow: 'var(--shadow-card)'
        }}
      >
        <input
          type="text"
          placeholder="Đặt câu hỏi về môn Trí Tuệ Nhân Tạo (vd: Giải thuật tìm kiếm A*)..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && handleSend()}
          className="input-control"
          style={{ border: 'none', backgroundColor: 'transparent', height: '42px', fontSize: '14px', boxShadow: 'none' }}
        />
        <button
          onClick={() => handleSend()}
          disabled={!input.trim()}
          className="btn btn-primary"
          style={{ height: '40px', padding: '0 20px', borderRadius: '8px' }}
        >
          <Send size={15} />
          <span>Gửi câu hỏi</span>
        </button>
      </div>

      {/* Citation Detail Modal Drawer */}
      {activeCitation && (
        <div
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(15, 23, 42, 0.4)',
            backdropFilter: 'blur(3px)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 100,
            padding: '20px'
          }}
          onClick={() => setActiveCitation(null)}
        >
          <div
            style={{
              width: '620px',
              maxWidth: '100%',
              backgroundColor: '#ffffff',
              borderRadius: 'var(--radius-lg)',
              border: '1px solid var(--border-subtle)',
              boxShadow: 'var(--shadow-dropdown)',
              padding: '28px',
              display: 'flex',
              flexDirection: 'column',
              gap: '18px'
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <div 
                  style={{
                    width: '32px',
                    height: '32px',
                    borderRadius: '8px',
                    backgroundColor: 'var(--accent-emerald-subtle)',
                    border: '1px solid var(--accent-emerald-border)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                    color: 'var(--accent-emerald)'
                  }}
                >
                  <FileText size={16} />
                </div>
                <div>
                  <h3 style={{ fontSize: '15px', fontWeight: 600, color: 'var(--text-primary)' }}>
                    {activeCitation.documentTitle}
                  </h3>
                  <div style={{ display: 'flex', gap: '8px', marginTop: '4px' }}>
                    <span className="badge badge-emerald">
                      Trang {activeCitation.pageNumber}
                    </span>
                    <span className="badge badge-indigo">
                      Mã chunk: {activeCitation.chunkId}
                    </span>
                    <span className="badge badge-blue">
                      {(activeCitation.similarityScore * 100).toFixed(1)}% tương đồng
                    </span>
                  </div>
                </div>
              </div>
              <button
                onClick={() => setActiveCitation(null)}
                className="btn btn-ghost"
                style={{ padding: '6px', borderRadius: '4px' }}
              >
                <X size={16} />
              </button>
            </div>

            {/* Snippet Content */}
            <div
              style={{
                backgroundColor: 'var(--bg-page)',
                padding: '18px 20px',
                borderRadius: 'var(--radius-md)',
                border: '1px solid var(--border-subtle)',
                fontSize: '14px',
                lineHeight: 1.7,
                color: 'var(--text-primary)',
                fontStyle: 'normal',
                borderLeft: '4px solid var(--accent-emerald)'
              }}
            >
              {activeCitation.snippet}
            </div>

            {/* Actions */}
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                Đoạn trích được trích xuất trực tiếp qua pipeline bóc tách văn bản MinerU.
              </span>
              <button
                onClick={() => handleCopy(activeCitation.id, activeCitation.snippet)}
                className="btn btn-secondary"
                style={{ fontSize: '12.5px' }}
              >
                {copiedId === activeCitation.id ? (
                  <>
                    <Check size={13} color="var(--accent-emerald)" />
                    <span>Đã sao chép</span>
                  </>
                ) : (
                  <>
                    <Copy size={13} />
                    <span>Sao chép đoạn trích</span>
                  </>
                )}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
