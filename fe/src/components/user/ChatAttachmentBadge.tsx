import React from 'react';
import { FileCode, FileText, Image as ImageIcon, X, Eye } from 'lucide-react';
import type { ChatAttachment } from '../../types';
import { resolveMediaUrl } from '../../api/client';

interface ChatAttachmentBadgeProps {
  attachment: ChatAttachment;
  removable?: boolean;
  onRemove?: (id: string) => void;
  onViewImage?: (url: string, name: string) => void;
  onViewDocument?: (attachment: ChatAttachment) => void;
}

function formatBytes(bytes: number): string {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const ChatAttachmentBadge: React.FC<ChatAttachmentBadgeProps> = ({
  attachment,
  removable = false,
  onRemove,
  onViewImage,
  onViewDocument,
}) => {
  const isImage = attachment.type === 'image';

  const resolvedUrl = resolveMediaUrl(attachment.url);

  const handleClick = () => {
    if (isImage && resolvedUrl && onViewImage) {
      onViewImage(resolvedUrl, attachment.name);
    } else if (!isImage && onViewDocument) {
      onViewDocument(attachment);
    }
  };

  if (isImage && resolvedUrl) {
    return (
      <div
        style={{
          position: 'relative',
          display: 'inline-flex',
          alignItems: 'center',
          gap: '8px',
          padding: '4px 10px 4px 4px',
          borderRadius: '10px',
          border: '1px solid var(--border-medium)',
          backgroundColor: 'var(--bg-elevated)',
          maxWidth: '210px',
        }}
      >
        <img
          src={resolvedUrl}
          alt={attachment.name}
          onClick={handleClick}
          style={{
            width: '36px',
            height: '36px',
            objectFit: 'cover',
            borderRadius: '7px',
            cursor: 'pointer',
            flexShrink: 0,
            border: '1px solid var(--border-subtle)',
          }}
        />
        <div
          onClick={handleClick}
          style={{ minWidth: 0, cursor: 'pointer', display: 'flex', flexDirection: 'column' }}
        >
          <span
            style={{
              fontSize: '12px',
              fontWeight: 600,
              color: 'var(--text-primary)',
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              maxWidth: '124px',
            }}
            title={attachment.name}
          >
            {attachment.name}
          </span>
          <span style={{ fontSize: '10.5px', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '4px' }}>
            <ImageIcon size={10} /> {formatBytes(attachment.sizeBytes)}
          </span>
        </div>

        {removable && onRemove && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onRemove(attachment.id);
            }}
            title="Gỡ ảnh"
            style={{
              position: 'absolute',
              top: '-6px',
              right: '-6px',
              width: '18px',
              height: '18px',
              borderRadius: '999px',
              border: '1px solid var(--border-medium)',
              backgroundColor: 'var(--bg-surface)',
              color: 'var(--text-primary)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              cursor: 'pointer',
            }}
          >
            <X size={11} />
          </button>
        )}
      </div>
    );
  }

  const isCode = ['python', 'javascript', 'typescript', 'cpp', 'c', 'java', 'notebook', 'sql', 'json'].includes(
    (attachment.language || '').toLowerCase(),
  );

  return (
    <div
      style={{
        position: 'relative',
        display: 'inline-flex',
        alignItems: 'center',
        gap: '8px',
        padding: '6px 10px',
        borderRadius: '10px',
        border: '1px solid var(--accent-indigo-border)',
        backgroundColor: 'var(--accent-indigo-subtle)',
        color: 'var(--accent-indigo-text)',
        maxWidth: '230px',
      }}
    >
      <div
        onClick={handleClick}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '8px',
          minWidth: 0,
          cursor: onViewDocument ? 'pointer' : 'default',
        }}
      >
        {isCode ? <FileCode size={15} /> : <FileText size={15} />}
        <div style={{ minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          <span
            style={{
              fontSize: '12px',
              fontWeight: 600,
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              maxWidth: '140px',
            }}
            title={attachment.name}
          >
            {attachment.name}
          </span>
          <span style={{ fontSize: '10.5px', opacity: 0.85 }}>
            {attachment.language?.toUpperCase() || 'DOC'} • {formatBytes(attachment.sizeBytes)}
          </span>
        </div>
        {onViewDocument && <Eye size={13} style={{ opacity: 0.8, flexShrink: 0 }} />}
      </div>

      {removable && onRemove && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onRemove(attachment.id);
          }}
          title="Gỡ tệp"
          style={{
            marginLeft: '2px',
            width: '18px',
            height: '18px',
            borderRadius: '999px',
            border: 'none',
            backgroundColor: 'rgba(15, 23, 42, 0.14)',
            color: 'inherit',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            cursor: 'pointer',
          }}
        >
          <X size={11} />
        </button>
      )}
    </div>
  );
};
