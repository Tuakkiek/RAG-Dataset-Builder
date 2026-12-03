import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  ClipboardCheck,
  Mic,
  MicOff,
  Paperclip,
  ArrowUp,
  Sparkles,
  Square,
  X,
} from 'lucide-react';
import type { ChatAttachment, TutorStyle } from '../../types';
import { ChatAttachmentBadge } from './ChatAttachmentBadge';

interface ChatInputProps {
  onSendMessage: (text: string, attachments: ChatAttachment[]) => void;
  onViewImage?: (url: string, name: string) => void;
  onViewDocument?: (attachment: ChatAttachment) => void;
  isGenerating?: boolean;
  onStopGenerating?: () => void;
  externalText?: string;
  droppedFilesBatch?: { id: number; files: File[] } | null;
  knowledgeScope: string;
  onChangeKnowledgeScope: (scope: string) => void;
  tutorStyle: TutorStyle;
  onChangeTutorStyle: (style: TutorStyle) => void;
  totalDocsCount: number;
}

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const MAX_DOC_BYTES = 20 * 1024 * 1024;

const ALLOWED_IMAGE_EXTS = new Set(['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp']);
const ALLOWED_DOC_EXTS = new Set([
  'pdf', 'docx', 'txt', 'md', 'markdown', 'py', 'ipynb', 'js', 'ts', 'tsx', 'jsx',
  'cpp', 'cc', 'c', 'h', 'hpp', 'java', 'json', 'csv', 'sql', 'yaml', 'yml', 'xml', 'html', 'css', 'tex',
]);

export const ChatInput: React.FC<ChatInputProps> = ({
  onSendMessage,
  onViewImage,
  onViewDocument,
  isGenerating = false,
  onStopGenerating,
  externalText,
  droppedFilesBatch,
  knowledgeScope,
  onChangeKnowledgeScope,
  tutorStyle,
  onChangeTutorStyle,
  totalDocsCount,
}) => {
  const [text, setText] = useState('');
  const [stagedAttachments, setStagedAttachments] = useState<ChatAttachment[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [pasteToast, setPasteToast] = useState<string | null>(null);
  const [isListening, setIsListening] = useState(false);

  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const recognitionRef = useRef<any>(null);
  const lastDropIdRef = useRef<number | null>(null);

  const adjustHeight = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 44), 160)}px`;
  }, []);

  useEffect(() => {
    adjustHeight();
  }, [text, adjustHeight]);

  useEffect(() => {
    if (externalText) {
      setText(externalText);
      textareaRef.current?.focus();
    }
  }, [externalText]);

  const addFiles = useCallback((files: FileList | File[]) => {
    const fileArray = Array.from(files);
    if (fileArray.length === 0) return;

    const newErrors: string[] = [];
    const accepted: ChatAttachment[] = [];

    for (const file of fileArray) {
      const ext = file.name.split('.').pop()?.toLowerCase() || '';
      const isImg = file.type.startsWith('image/') || ALLOWED_IMAGE_EXTS.has(ext);
      const isDoc = ALLOWED_DOC_EXTS.has(ext);

      if (!isImg && !isDoc) {
        newErrors.push(`"${file.name}": định dạng .${ext || '?'} chưa hỗ trợ.`);
        continue;
      }
      if (isImg && file.size > MAX_IMAGE_BYTES) {
        newErrors.push(`"${file.name}": ảnh vượt quá 10 MB.`);
        continue;
      }
      if (!isImg && file.size > MAX_DOC_BYTES) {
        newErrors.push(`"${file.name}": tài liệu vượt quá 20 MB.`);
        continue;
      }

      accepted.push({
        id: `att_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        type: isImg ? 'image' : 'document',
        name: file.name,
        sizeBytes: file.size,
        mimeType: file.type || undefined,
        language: isImg ? undefined : ext,
        url: isImg ? URL.createObjectURL(file) : undefined,
        file,
      });
    }

    if (newErrors.length > 0) {
      setErrors((prev) => [...prev, ...newErrors]);
    }
    if (accepted.length > 0) {
      setStagedAttachments((prev) => [...prev, ...accepted].slice(0, 8));
    }
  }, []);

  useEffect(() => {
    if (droppedFilesBatch && droppedFilesBatch.id !== lastDropIdRef.current) {
      lastDropIdRef.current = droppedFilesBatch.id;
      addFiles(droppedFilesBatch.files);
    }
  }, [droppedFilesBatch, addFiles]);

  const handlePaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const pastedImages: File[] = [];
    for (const item of Array.from(items)) {
      if (item.type.startsWith('image/')) {
        const f = item.getAsFile();
        if (f) {
          pastedImages.push(new File([f], `clipboard_${Date.now()}.png`, { type: f.type || 'image/png' }));
        }
      }
    }
    if (pastedImages.length > 0) {
      e.preventDefault();
      addFiles(pastedImages);
      setPasteToast(`Đã dán ${pastedImages.length} ảnh`);
      setTimeout(() => setPasteToast(null), 2000);
    }
  };

  const handleToggleVoice = () => {
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setErrors((prev) => [...prev, 'Trình duyệt chưa hỗ trợ Web Speech API (dùng Chrome hoặc Edge).']);
      return;
    }

    if (isListening && recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {}
      setIsListening(false);
      return;
    }

    const rec = new SpeechRecognition();
    rec.lang = 'vi-VN';
    rec.interimResults = false;
    rec.continuous = false;
    rec.onresult = (event: any) => {
      const transcript = event.results?.[0]?.[0]?.transcript || '';
      if (transcript) setText((prev) => (prev ? `${prev} ${transcript}` : transcript));
    };
    rec.onerror = () => setIsListening(false);
    rec.onend = () => setIsListening(false);
    recognitionRef.current = rec;
    setIsListening(true);
    rec.start();
  };

  const handleSubmit = () => {
    if (isGenerating) return;
    const trimmed = text.trim();
    if (!trimmed && stagedAttachments.length === 0) return;

    onSendMessage(trimmed, stagedAttachments);
    setText('');
    setStagedAttachments([]);
    setErrors([]);
  };

  const canSend = Boolean(text.trim() || stagedAttachments.length > 0);

  return (
    <div className="chat-composer-wrap">
      <div className="chat-composer-box">
        {errors.length > 0 && (
          <div
            style={{
              margin: '10px 14px 0',
              padding: '7px 12px',
              borderRadius: '10px',
              backgroundColor: 'var(--accent-rose-subtle)',
              color: 'var(--accent-rose-text)',
              fontSize: '12px',
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '8px',
            }}
          >
            <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
              <AlertCircle size={14} />
              <span>{errors[errors.length - 1]}</span>
            </div>
            <button
              type="button"
              onClick={() => setErrors([])}
              style={{ background: 'none', border: 'none', color: 'inherit', cursor: 'pointer' }}
            >
              <X size={13} />
            </button>
          </div>
        )}

        {pasteToast && (
          <div
            style={{
              margin: '10px 14px 0',
              padding: '4px 10px',
              borderRadius: '8px',
              backgroundColor: 'var(--accent-emerald-subtle)',
              color: 'var(--accent-emerald-text)',
              fontSize: '11.5px',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '5px',
            }}
          >
            <ClipboardCheck size={13} /> {pasteToast}
          </div>
        )}

        {stagedAttachments.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', padding: '12px 14px 2px' }}>
            {stagedAttachments.map((att) => (
              <ChatAttachmentBadge
                key={att.id}
                attachment={att}
                removable
                onRemove={(id) => setStagedAttachments((prev) => prev.filter((a) => a.id !== id))}
                onViewImage={onViewImage}
                onViewDocument={onViewDocument}
              />
            ))}
          </div>
        )}

        <div style={{ padding: '12px 16px 4px' }}>
          <textarea
            ref={textareaRef}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onPaste={handlePaste}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSubmit();
              }
            }}
            placeholder="Nhập câu hỏi, dán ảnh (Ctrl+V) hoặc kéo-thả PDF / DOCX / Code..."
            rows={1}
            style={{
              width: '100%',
              border: 'none',
              outline: 'none',
              resize: 'none',
              background: 'transparent',
              color: 'var(--text-primary)',
              fontSize: '14.5px',
              lineHeight: 1.55,
              fontFamily: 'var(--font-sans)',
            }}
          />
        </div>

        {/* Clean compact bottom controls */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '4px 12px 10px',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '4px', flexWrap: 'wrap' }}>
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".png,.jpg,.jpeg,.webp,.gif,.bmp,.pdf,.docx,.txt,.md,.py,.ipynb,.js,.ts,.tsx,.jsx,.cpp,.c,.h,.java,.json,.csv,.sql,.yaml,.yml,.xml,.html,.css,.tex"
              style={{ display: 'none' }}
              onChange={(e) => {
                if (e.target.files) addFiles(e.target.files);
                e.target.value = '';
              }}
            />

            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="btn btn-ghost"
              title="Đính kèm ảnh hoặc tài liệu"
              style={{ padding: '5px 9px', fontSize: '12px', borderRadius: '8px' }}
            >
              <Paperclip size={15} />
              <span>Đính kèm</span>
            </button>

            <button
              type="button"
              onClick={handleToggleVoice}
              className="btn btn-ghost"
              title={isListening ? 'Dừng ghi âm' : 'Nói bằng giọng nói'}
              style={{
                padding: '5px 8px',
                borderRadius: '8px',
                color: isListening ? 'var(--accent-rose)' : 'var(--text-secondary)',
              }}
            >
              {isListening ? <MicOff size={15} /> : <Mic size={15} />}
            </button>

            <div
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '3px',
                padding: '3px 7px',
                borderRadius: '8px',
                color: 'var(--text-muted)',
              }}
            >
              <BookOpen size={13} />
              <select
                value={knowledgeScope}
                onChange={(e) => onChangeKnowledgeScope(e.target.value)}
                style={{
                  border: 'none',
                  background: 'transparent',
                  color: 'var(--text-secondary)',
                  fontSize: '12px',
                  fontWeight: 500,
                  outline: 'none',
                  cursor: 'pointer',
                }}
              >
                <option value="ALL">Tất cả ({totalDocsCount} tài liệu)</option>
                <option value="VI_TEXTBOOKS">Sách & Giáo trình</option>
                <option value="INTL_UNIVERSITIES">ĐH Quốc tế</option>
                <option value="PAPERS">Bài báo KH</option>
                <option value="SLIDES">Slide bài giảng</option>
                <option value="GUIDES">Hướng dẫn & Ghi chú</option>
              </select>
            </div>

            <button
              type="button"
              onClick={() => onChangeTutorStyle(tutorStyle === 'academic' ? 'socratic' : 'academic')}
              title="Đổi phong cách: Học thuật vs Gợi mở Socratic"
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '4px',
                padding: '4px 9px',
                borderRadius: '999px',
                border: '1px solid',
                borderColor: tutorStyle === 'socratic' ? 'var(--accent-indigo-border)' : 'transparent',
                background: tutorStyle === 'socratic' ? 'var(--accent-indigo-subtle)' : 'transparent',
                color: tutorStyle === 'socratic' ? 'var(--accent-indigo-text)' : 'var(--text-muted)',
                fontSize: '12px',
                fontWeight: 500,
                cursor: 'pointer',
              }}
            >
              <Sparkles size={12} />
              <span>{tutorStyle === 'socratic' ? 'Socratic' : 'Chuẩn'}</span>
            </button>
          </div>

          {isGenerating ? (
            <button
              type="button"
              onClick={onStopGenerating}
              title="Dừng trả lời"
              style={{
                width: '34px',
                height: '34px',
                borderRadius: '999px',
                border: '1px solid var(--accent-rose-border)',
                backgroundColor: 'var(--accent-rose-subtle)',
                color: 'var(--accent-rose-text)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: 'pointer',
                flexShrink: 0,
              }}
            >
              <Square size={13} fill="currentColor" />
            </button>
          ) : (
            <button
              type="button"
              onClick={handleSubmit}
              disabled={!canSend}
              title="Gửi (Enter)"
              style={{
                width: '34px',
                height: '34px',
                borderRadius: '999px',
                border: 'none',
                backgroundColor: canSend ? 'var(--accent-indigo)' : 'var(--bg-elevated)',
                color: canSend ? '#ffffff' : 'var(--text-faint)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                cursor: canSend ? 'pointer' : 'not-allowed',
                flexShrink: 0,
                transition: 'all 0.15s ease',
              }}
            >
              <ArrowUp size={17} />
            </button>
          )}
        </div>
      </div>

      <div
        style={{
          textAlign: 'center',
          fontSize: '11px',
          color: 'var(--text-faint)',
          marginTop: '6px',
        }}
      >
        Enter gửi · Shift+Enter xuống dòng · Hỗ trợ ảnh Ctrl+V, PDF, DOCX, Code
      </div>
    </div>
  );
};
