import SourceList from './SourceList';
import { formatInlineText, formatMessageContent } from './formatMessageContent';
import { groupLabels, routeLabels } from '../labels';

function FormattedContent({ content }) {
  return formatMessageContent(content).map((block, index) => {
    if (block.type === 'list') {
      return <ul className="message-list" key={index}>
        {block.items.map((item, itemIndex) => <li key={itemIndex}>
          {formatInlineText(item).map((segment, segmentIndex) => segment.bold
            ? <strong key={segmentIndex}>{segment.text}</strong>
            : <span key={segmentIndex}>{segment.text}</span>)}
        </li>)}
      </ul>;
    }
    return <p key={index}>
      {formatInlineText(block.text).map((segment, segmentIndex) => segment.bold
        ? <strong key={segmentIndex}>{segment.text}</strong>
        : <span key={segmentIndex}>{segment.text}</span>)}
    </p>;
  });
}

export default function ChatMessage({ message }) {
  const user = message.role === 'user';
  const content = user ? message.content : <FormattedContent content={message.content} />;
  return <article className={`message ${user ? 'user-message' : 'assistant-message'} ${message.status === 'error' ? 'error-message' : ''}`}>
    <div className="message-label">{user ? 'Bạn' : 'Trợ lý dinh dưỡng'}</div>
    <div className="message-content">{content}</div>
    {!user && (message.route || message.policyGroup) && <div className="message-info">
      {message.route && <span className="route-badge">{routeLabels[message.route]}</span>}
      {message.policyGroup && <span className={`policy-badge risk-${message.riskLevel || 'low'}`}>
        {groupLabels[message.policyGroup] || message.policyGroup}
      </span>}
      {message.toolUsed && <span className="tool-badge">Đã tra cứu dữ liệu</span>}
      {message.model && <span>Mô hình: {message.model}</span>}
      {message.responseTime != null && <span>Phản hồi trong {(message.responseTime / 1000).toFixed(1)} giây</span>}
    </div>}
    {!user && <SourceList sources={message.sources || []} />}
    {!user && message.disclaimer && <p className="message-disclaimer">{message.disclaimer}</p>}
    {message.status === 'error' && message.requestId && <details className="error-detail"><summary>Chi tiết hỗ trợ</summary><p>Mã yêu cầu: {message.requestId}</p></details>}
  </article>;
}
