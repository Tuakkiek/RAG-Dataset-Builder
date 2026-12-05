import React, { useEffect, useState } from 'react';
import katex from 'katex';
import {
  BookmarkCheck,
  Bot,
  Check,
  Copy,
  Image as ImageIcon,
  RotateCcw,
  Sparkles,
  Terminal,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  VolumeX,
} from 'lucide-react';
import type { ChatAttachment, ChatMessage, Citation } from '../../types';
import { resolveMediaUrl } from '../../api/client';
import { ChatAttachmentBadge } from './ChatAttachmentBadge';

interface ChatMessageItemProps {
  message: ChatMessage;
  isLastAssistant?: boolean;
  isStreaming?: boolean;
  streamingStatus?: string;
  onViewImage?: (url: string, name: string, subtitle?: string) => void;
  onViewDocument?: (attachment: ChatAttachment) => void;
  onSelectFollowUp?: (query: string) => void;
  onRegenerate?: () => void;
  onReaction?: (id: string, reaction: 'like' | 'dislike') => void;
  onOpenCitation?: (citation: Citation) => void;
}

function renderLatexHtml(tex: string, displayMode: boolean): string {
  try {
    return katex.renderToString(tex.trim(), {
      displayMode,
      throwOnError: false,
      strict: false,
    });
  } catch {
    return tex;
  }
}

const RichMarkdownContent: React.FC<{ content: string }> = ({ content }) => {
  const [copiedBlock, setCopiedBlock] = useState<number | null>(null);

  const renderInline = (text: string): React.ReactNode => {
    const tokens = text.split(/(\$\$[^$]+\$\$|\$[^$\n]+\$|`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g);
    return tokens.map((part, idx) => {
      if (!part) return null;
      if (part.startsWith('$$') && part.endsWith('$$') && part.length > 4) {
        return <span key={idx} dangerouslySetInnerHTML={{ __html: renderLatexHtml(part.slice(2, -2), true) }} />;
      }
      if (part.startsWith('$') && part.endsWith('$') && part.length > 2) {
        return <span key={idx} dangerouslySetInnerHTML={{ __html: renderLatexHtml(part.slice(1, -1), false) }} />;
      }
      if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
        return (
          <code
            key={idx}
            style={{
              backgroundColor: 'var(--accent-indigo-subtle)',
              color: 'var(--accent-indigo-text)',
              padding: '1px 5px',
              borderRadius: '4px',
              fontSize: '0.88em',
              fontFamily: 'var(--font-mono)',
            }}
          >
            {part.slice(1, -1)}
          </code>
        );
      }
      if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
        return <strong key={idx} style={{ fontWeight: 700 }}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
        return <em key={idx}>{part.slice(1, -1)}</em>;
      }
      return <React.Fragment key={idx}>{part}</React.Fragment>;
    });
  };

  const segments = content.split(/(```[\s\S]*?```|\$\$[\s\S]*?\$\$)/g);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '7px' }}>
      {segments.map((seg, sIdx) => {
        if (seg.startsWith('```') && seg.endsWith('```')) {
          const lines = seg.slice(3, -3).replace(/^\n/, '').split('\n');
          const first = (lines[0] || '').trim();
          const hasLang = /^[a-zA-Z0-9_+-]{1,18}$/.test(first);
          const lang = hasLang ? first : 'code';
          const code = hasLang ? lines.slice(1).join('\n') : lines.join('\n');
          return (
            <div
              key={sIdx}
              style={{
                margin: '6px 0',
                borderRadius: '10px',
                overflow: 'hidden',
                border: '1px solid #334155',
                backgroundColor: '#020617',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '6px 12px',
                  backgroundColor: '#0f172a',
                  borderBottom: '1px solid #1e293b',
                  fontSize: '11px',
                  color: '#94a3b8',
                }}
              >
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontWeight: 700, textTransform: 'uppercase' }}>
                  <Terminal size={12} color="#818cf8" /> {lang}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard.writeText(code);
                    setCopiedBlock(sIdx);
                    setTimeout(() => setCopiedBlock(null), 1600);
                  }}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '4px',
                    background: 'transparent',
                    border: 'none',
                    color: '#cbd5e1',
                    cursor: 'pointer',
                    fontSize: '11px',
                  }}
                >
                  {copiedBlock === sIdx ? <Check size={12} color="#34d399" /> : <Copy size={12} />}
                  <span>{copiedBlock === sIdx ? 'Đã chép' : 'Sao chép'}</span>
                </button>
              </div>
              <pre
                style={{
                  margin: 0,
                  padding: '12px 14px',
                  overflowX: 'auto',
                  fontSize: '12.5px',
                  lineHeight: 1.6,
                  color: '#e2e8f0',
                }}
              >
                <code>{code}</code>
              </pre>
            </div>
          );
        }

        if (seg.startsWith('$$') && seg.endsWith('$$') && seg.length > 4) {
          return (
            <div
              key={sIdx}
              style={{
                padding: '6px 10px',
                borderRadius: '8px',
                backgroundColor: 'var(--bg-elevated)',
                overflowX: 'auto',
              }}
              dangerouslySetInnerHTML={{ __html: renderLatexHtml(seg.slice(2, -2), true) }}
            />
          );
        }

        return (
          <React.Fragment key={sIdx}>
            {seg.split('\n').map((line, lIdx) => {
              const trimmed = line.trim();
              if (!trimmed) return <div key={lIdx} style={{ height: '3px' }} />;
              if (trimmed.startsWith('### ')) {
                return (
                  <h4 key={lIdx} style={{ fontSize: '14.5px', fontWeight: 700, marginTop: '6px', color: 'var(--text-primary)' }}>
                    {renderInline(trimmed.slice(4))}
                  </h4>
                );
              }
              if (trimmed.startsWith('## ')) {
                return (
                  <h3 key={lIdx} style={{ fontSize: '15.5px', fontWeight: 700, marginTop: '8px', color: 'var(--text-primary)' }}>
                    {renderInline(trimmed.slice(3))}
                  </h3>
                );
              }
              if (trimmed.startsWith('# ')) {
                return (
                  <h2 key={lIdx} style={{ fontSize: '17px', fontWeight: 800, marginTop: '8px', color: 'var(--text-primary)' }}>
                    {renderInline(trimmed.slice(2))}
                  </h2>
                );
              }
              const numMatch = trimmed.match(/^(\d+)\.\s+(.*)$/);
              if (numMatch) {
                return (
                  <div key={lIdx} style={{ display: 'flex', gap: '8px', paddingLeft: '2px' }}>
                    <span style={{ fontWeight: 700, color: 'var(--accent-indigo)', minWidth: '18px' }}>
                      {numMatch[1]}.
                    </span>
                    <div style={{ flex: 1 }}>{renderInline(numMatch[2])}</div>
                  </div>
                );
              }
              if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
                return (
                  <div key={lIdx} style={{ display: 'flex', gap: '8px', paddingLeft: '4px' }}>
                    <span style={{ color: 'var(--accent-indigo)', fontWeight: 700 }}>•</span>
                    <div style={{ flex: 1 }}>{renderInline(trimmed.slice(2))}</div>
                  </div>
                );
              }
              if (trimmed.startsWith('> ')) {
                return (
                  <blockquote
                    key={lIdx}
                    style={{
                      borderLeft: '3px solid var(--accent-indigo)',
                      paddingLeft: '12px',
                      color: 'var(--text-secondary)',
                      fontStyle: 'italic',
                    }}
                  >
                    {renderInline(trimmed.slice(2))}
                  </blockquote>
                );
              }
              return <div key={lIdx}>{renderInline(line)}</div>;
            })}
          </React.Fragment>
        );
      })}
    </div>
  );
};

export const ChatMessageItem: React.FC<ChatMessageItemProps> = ({
  message,
  isLastAssistant = false,
  isStreaming = false,
  streamingStatus = '',
  onViewImage,
  onViewDocument,
  onSelectFollowUp,
  onRegenerate,
  onReaction,
  onOpenCitation,
}) => {
  const [copied, setCopied] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);

  const isUser = message.sender === 'user';

  useEffect(() => {
    return () => {
      if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  const handleSpeak = () => {
    if (!('speechSynthesis' in window)) return;
    if (isSpeaking) {
      window.speechSynthesis.cancel();
      setIsSpeaking(false);
      return;
    }
    window.speechSynthesis.cancel();
    const cleaned = message.content
      .replace(/```[\s\S]*?```/g, 'Đoạn mã nguồn.')
      .replace(/[*_`#$]/g, '')
      .replace(/\n+/g, ' ');
    const utter = new SpeechSynthesisUtterance(cleaned);
    utter.lang = 'vi-VN';
    utter.rate = 1.05;
    utter.onend = () => setIsSpeaking(false);
    utter.onerror = () => setIsSpeaking(false);
    window.speechSynthesis.speak(utter);
    setIsSpeaking(true);
  };

  if (isUser) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '6px' }}>
        {message.attachments && message.attachments.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', justifyContent: 'flex-end' }}>
            {message.attachments.map((att) => (
              <ChatAttachmentBadge
                key={att.id}
                attachment={att}
                onViewImage={onViewImage}
                onViewDocument={onViewDocument}
              />
            ))}
          </div>
        )}
        <div
          style={{
            maxWidth: '75%',
            backgroundColor: 'var(--accent-indigo-subtle)',
            border: '1px solid var(--accent-indigo-border)',
            borderRadius: '18px 4px 18px 18px',
            padding: '11px 16px',
            color: 'var(--text-primary)',
            fontSize: '14.2px',
            lineHeight: 1.6,
          }}
        >
          <RichMarkdownContent content={message.content} />
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', alignItems: 'flex-start', gap: '12px' }}>
      <div
        style={{
          width: '30px',
          height: '30px',
          borderRadius: '9px',
          backgroundColor: 'var(--accent-emerald-subtle)',
          border: '1px solid var(--accent-emerald-border)',
          color: 'var(--accent-emerald)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
          marginTop: '2px',
        }}
      >
        <Bot size={16} />
      </div>

      <div style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {/* Body */}
        <div style={{ fontSize: '14.5px', lineHeight: 1.7, color: 'var(--text-primary)' }}>
          {isStreaming && !message.content ? (
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '8px', color: 'var(--text-muted)', fontSize: '13.5px', padding: '4px 0' }}>
              <span className="typing-dot" />
              <span className="typing-dot" style={{ animationDelay: '0.2s' }} />
              <span className="typing-dot" style={{ animationDelay: '0.4s' }} />
              <span>{streamingStatus || 'Đang tổng hợp câu trả lời...'}</span>
            </div>
          ) : (
            <>
              {message.content && <RichMarkdownContent content={message.content} />}
              {isStreaming && <span className="streaming-cursor" />}
            </>
          )}
        </div>

        {/* Related Textbook Figures */}
        {!isStreaming && message.relatedImages && message.relatedImages.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '5px', fontSize: '11.5px', fontWeight: 600, color: 'var(--text-muted)' }}>
              <ImageIcon size={13} color="var(--accent-indigo)" />
              <span>Hình minh họa giáo trình</span>
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(155px, 1fr))', gap: '8px' }}>
              {message.relatedImages.map((img, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() =>
                    onViewImage?.(
                      resolveMediaUrl(img.url),
                      img.documentTitle,
                      `Trang ${img.pageNumber}${img.sectionPath ? ` • ${img.sectionPath}` : ''}`,
                    )
                  }
                  style={{
                    textAlign: 'left',
                    padding: '6px',
                    borderRadius: '10px',
                    border: '1px solid var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface)',
                    cursor: 'pointer',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '4px',
                  }}
                >
                  <img
                    src={resolveMediaUrl(img.url)}
                    alt={img.documentTitle}
                    style={{
                      width: '100%',
                      height: '96px',
                      objectFit: 'contain',
                      borderRadius: '6px',
                      backgroundColor: '#ffffff',
                    }}
                  />
                  <div style={{ fontSize: '11px', color: 'var(--text-secondary)', fontWeight: 600 }}>
                    {img.documentTitle.slice(0, 28)}{img.documentTitle.length > 28 ? '…' : ''} · Tr.{img.pageNumber}
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Compact Citations */}
        {!isStreaming && message.citations && message.citations.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
            <BookmarkCheck size={13} color="var(--accent-emerald)" />
            {message.citations.map((cite, idx) => (
              <button
                key={cite.id || idx}
                type="button"
                className="citation-chip"
                onClick={() => onOpenCitation?.(cite)}
                style={{ padding: '2px 8px', fontSize: '11.5px' }}
              >
                <span>[{idx + 1}]</span>
                <span>
                  {cite.documentTitle.length > 24 ? `${cite.documentTitle.slice(0, 24)}…` : cite.documentTitle}
                </span>
                <span style={{ opacity: 0.72 }}>Tr.{cite.pageNumber}</span>
              </button>
            ))}
          </div>
        )}

        {/* Quiet Action Icons */}
        {!isStreaming && (
          <div style={{ display: 'flex', alignItems: 'center', gap: '4px', color: 'var(--text-muted)' }}>
            <button type="button" className="btn btn-ghost" onClick={handleCopy} style={{ padding: '4px 7px', fontSize: '11.5px' }} title="Sao chép">
              {copied ? <Check size={13} color="var(--accent-emerald)" /> : <Copy size={13} />}
            </button>
            <button type="button" className="btn btn-ghost" onClick={handleSpeak} style={{ padding: '4px 7px' }} title={isSpeaking ? 'Tắt đọc' : 'Đọc'}>
              {isSpeaking ? <VolumeX size={13} color="var(--accent-rose)" /> : <Volume2 size={13} />}
            </button>
            {isLastAssistant && onRegenerate && (
              <button type="button" className="btn btn-ghost" onClick={onRegenerate} style={{ padding: '4px 7px' }} title="Tạo lại">
                <RotateCcw size={13} />
              </button>
            )}
            {onReaction && (
              <>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => onReaction(message.id, 'like')}
                  style={{ padding: '4px 7px', color: message.reaction === 'like' ? 'var(--accent-emerald)' : 'inherit' }}
                  title="Hữu ích"
                >
                  <ThumbsUp size={13} />
                </button>
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => onReaction(message.id, 'dislike')}
                  style={{ padding: '4px 7px', color: message.reaction === 'dislike' ? 'var(--accent-rose)' : 'inherit' }}
                  title="Chưa ổn"
                >
                  <ThumbsDown size={13} />
                </button>
              </>
            )}
            {message.retrievalMeta?.visionUsed && (
              <span style={{ fontSize: '11px', color: 'var(--accent-purple-text)', marginLeft: '4px' }}>
                · Gemini Vision
              </span>
            )}
          </div>
        )}

        {/* Follow-ups */}
        {!isStreaming && message.suggestedFollowUps && message.suggestedFollowUps.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
            {message.suggestedFollowUps.slice(0, 2).map((q, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => onSelectFollowUp?.(q)}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '5px',
                  padding: '5px 10px',
                  borderRadius: '999px',
                  border: '1px solid var(--border-subtle)',
                  backgroundColor: 'var(--bg-surface)',
                  color: 'var(--text-secondary)',
                  fontSize: '12px',
                  cursor: 'pointer',
                }}
              >
                <Sparkles size={11} color="var(--accent-indigo)" />
                <span>{q}</span>
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
