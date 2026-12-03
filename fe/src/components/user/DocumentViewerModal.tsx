import React, { useEffect, useState } from 'react';
import { X, FileText, Copy, Check } from 'lucide-react';
import type { ChatAttachment } from '../../types';

interface DocumentViewerModalProps {
  attachment: ChatAttachment | null;
  onClose: () => void;
}

export const DocumentViewerModal: React.FC<DocumentViewerModalProps> = ({ attachment, onClose }) => {
  const [content, setContent] = useState<string>('');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!attachment) return;
    if (attachment.extractedText) {
      setContent(attachment.extractedText);
      return;
    }
    if (attachment.preview) {
      setContent(attachment.preview);
      return;
    }
    if (attachment.file) {
      const ext = attachment.name.split('.').pop()?.toLowerCase() || '';
      if (['pdf', 'docx'].includes(ext)) {
        setContent('Tệp PDF/DOCX sẽ được Backend trích xuất toàn bộ nội dung ngay sau khi gửi.');
      } else {
        attachment.file
          .text()
          .then((txt) => setContent(txt.slice(0, 20000)))
          .catch(() => setContent('Không thể đọc trước tệp này trên trình duyệt.'));
      }
    } else {
      setContent('Không có nội dung xem trước.');
    }
  }, [attachment]);

  useEffect(() => {
    if (!attachment) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [attachment, onClose]);

  if (!attachment) return null;

  const handleCopy = () => {
    navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="card"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '100%',
          maxWidth: '760px',
          maxHeight: '85vh',
          display: 'flex',
          flexDirection: 'column',
          padding: 0,
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '14px 20px',
            borderBottom: '1px solid var(--border-subtle)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
            <FileText size={18} color="var(--accent-indigo)" />
            <div style={{ minWidth: 0 }}>
              <div style={{ fontSize: '14px', fontWeight: 700, color: 'var(--text-primary)' }}>
                {attachment.name}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>
                {attachment.language?.toUpperCase() || 'Tài liệu'}
                {attachment.pageCount ? ` • ${attachment.pageCount} trang` : ''}
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <button type="button" className="btn btn-secondary" onClick={handleCopy} style={{ padding: '6px 12px' }}>
              {copied ? <Check size={14} color="var(--accent-emerald)" /> : <Copy size={14} />}
              <span>{copied ? 'Đã sao chép' : 'Sao chép'}</span>
            </button>
            <button type="button" className="btn btn-ghost" onClick={onClose} style={{ padding: '6px' }}>
              <X size={18} />
            </button>
          </div>
        </div>

        <pre
          style={{
            flex: 1,
            overflow: 'auto',
            padding: '18px 20px',
            margin: 0,
            fontSize: '12.5px',
            lineHeight: 1.65,
            backgroundColor: 'var(--bg-elevated)',
            color: 'var(--text-primary)',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-word',
          }}
        >
          {content}
        </pre>
      </div>
    </div>
  );
};
