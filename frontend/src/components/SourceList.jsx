import { safeSourceUrl } from '../api/chatApi';

export const provenanceLabels = {
  official_document: 'Văn bản chính thức', official_web: 'Website chính thức',
  derived_from_official_web: 'Tổng hợp từ nguồn chính thức', unverified: 'Chưa xác minh độc lập',
  scientific_review: 'Bài báo khoa học', pdf_source: 'Tài liệu PDF chính thức',
};

export function formatPageRange(pageNumber, pageEnd) {
  if (pageNumber == null) return null;
  if (pageEnd != null && pageEnd > pageNumber) return `Trang ${pageNumber}–${pageEnd}`;
  return `Trang ${pageNumber}`;
}

export default function SourceList({ sources }) {
  if (!sources.length) return null;
  return <details className="sources" open>
    <summary>Nguồn tham khảo <span>{sources.length}</span></summary>
    <ul>{sources.map((source, index) => {
      const url = safeSourceUrl(source.source_url);
      const title = source.title || `Nguồn ${index + 1}`;
      return <li key={index} className="source-card">
        <span className="source-number">{index + 1}</span>
        <div>
          {url ? <a href={url} target="_blank" rel="noopener noreferrer">{title} <span aria-hidden="true">↗</span><span className="sr-only"> (mở tab mới)</span></a> : <strong>{title}</strong>}
          <p>{[formatPageRange(source.page_number, source.page_end),
            source.publisher || source.issuer, source.year && `Năm ${source.year}`,
            source.audience, source.region, source.version && `Phiên bản ${source.version}`].filter(Boolean).join(' · ')}</p>
          {source.provenance_type && <span className={source.provenance_type === 'unverified' ? 'provenance warning' : 'provenance'}>
            {provenanceLabels[source.provenance_type] || 'Chưa xác định độ tin cậy'}
          </span>}
        </div>
      </li>;
    })}</ul>
  </details>;
}
