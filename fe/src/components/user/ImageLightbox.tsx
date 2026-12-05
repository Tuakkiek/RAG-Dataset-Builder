import React, { useEffect } from 'react';
import { X, Download, ZoomIn } from 'lucide-react';
import { resolveMediaUrl } from '../../api/client';

interface ImageLightboxProps {
  imageUrl: string | null;
  imageName?: string;
  subtitle?: string;
  onClose: () => void;
}

export const ImageLightbox: React.FC<ImageLightboxProps> = ({
  imageUrl,
  imageName,
  subtitle,
  onClose,
}) => {
  useEffect(() => {
    if (!imageUrl) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [imageUrl, onClose]);

  if (!imageUrl) return null;
  const resolvedUrl = resolveMediaUrl(imageUrl);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          position: 'relative',
          maxWidth: '92vw',
          maxHeight: '90vh',
          backgroundColor: '#0f172a',
          borderRadius: '14px',
          border: '1px solid #334155',
          overflow: 'hidden',
          boxShadow: '0 25px 50px rgba(0, 0, 0, 0.6)',
          display: 'flex',
          flexDirection: 'column',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '10px 16px',
            borderBottom: '1px solid #1e293b',
            color: '#f8fafc',
            gap: '12px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
            <ZoomIn size={16} color="#818cf8" />
            <div style={{ minWidth: 0 }}>
              <div
                style={{
                  fontSize: '13px',
                  fontWeight: 600,
                  whiteSpace: 'nowrap',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  maxWidth: '58vw',
                }}
              >
                {imageName || 'Xem hình ảnh'}
              </div>
              {subtitle && <div style={{ fontSize: '11px', color: '#94a3b8' }}>{subtitle}</div>}
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <a
              href={resolvedUrl}
              download={imageName || 'image.png'}
              target="_blank"
              rel="noreferrer"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '5px',
                padding: '5px 10px',
                borderRadius: '7px',
                backgroundColor: '#1e293b',
                color: '#e2e8f0',
                fontSize: '12px',
                textDecoration: 'none',
              }}
            >
              <Download size={13} /> Tải về
            </a>
            <button
              type="button"
              onClick={onClose}
              style={{
                width: '30px',
                height: '30px',
                borderRadius: '8px',
                border: '1px solid #334155',
                backgroundColor: '#1e293b',
                color: '#f8fafc',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
              }}
            >
              <X size={16} />
            </button>
          </div>
        </div>

        <div
          style={{
            padding: '14px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            backgroundColor: '#020617',
            overflow: 'auto',
          }}
        >
          <img
            src={resolvedUrl}
            alt={imageName || 'Preview'}
            style={{
              maxWidth: '86vw',
              maxHeight: '78vh',
              objectFit: 'contain',
              borderRadius: '6px',
            }}
          />
        </div>
      </div>
    </div>
  );
};
