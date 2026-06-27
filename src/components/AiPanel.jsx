import { Clipboard, Loader2, MessageSquarePlus, RotateCcw, SendHorizontal, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

function formatMessageTime(value) {
  if (!value) return ''
  const normalized = String(value).replace(' ', 'T')
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return String(value).slice(0, 16)

  const now = new Date()
  const isToday = date.toDateString() === now.toDateString()
  const time = date.toLocaleTimeString('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
  })
  if (isToday) return `今天 ${time}`
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function normalizeMarkdown(content) {
  return String(content || '')
    .replaceAll('\\r\\n', '\n')
    .replaceAll('\\n', '\n')
    .replaceAll('\\t', '\t')
}

function contextText(context) {
  if (!context?.symbol) return ''
  const name = context.name ? `${context.name} ` : ''
  const source = context.source ? ` · ${context.source}` : ''
  const updatedAt = context.updated_at ? ` · ${context.updated_at}` : ''
  return `${name}${context.symbol}${source}${updatedAt}`
}

export default function AiPanel({
  activeProjectId,
  actionIcon,
  actionStatusLabels = {},
  currentContext,
  isSending = false,
  isCreatingProject = false,
  messages,
  onAsk,
  onCreateProject,
  onProjectChange,
  onRetry,
  pendingQuestion,
  projects = [],
}) {
  const [question, setQuestion] = useState('')
  const [copiedId, setCopiedId] = useState('')
  const messagesEndRef = useRef(null)
  const hasMessages = messages.some((message) => message.id !== 'welcome')
  const lastMessage = messages.at(-1)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, lastMessage?.content])

  const canSubmit = question.trim() && !isSending

  function handleSubmit(event) {
    event.preventDefault()
    if (!canSubmit) return
    onAsk(question.trim())
    setQuestion('')
  }

  function handleKeyDown(event) {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    if (canSubmit) {
      onAsk(question.trim())
      setQuestion('')
    }
  }

  async function copyMessage(message) {
    await navigator.clipboard?.writeText(normalizeMarkdown(message.content))
    setCopiedId(message.id)
    window.setTimeout(() => setCopiedId(''), 1400)
  }

  return (
    <aside className="ai-panel">
      <div className="ai-panel-sticky">
        <div className="panel-head">
          <div>
            <p className="section-kicker">AI</p>
            <h2>智能分析</h2>
          </div>
          <Sparkles size={20} />
        </div>

        <div className="chat-project-bar">
          <label>
            <span>当前对话</span>
            <select value={activeProjectId} onChange={(event) => onProjectChange(event.target.value)}>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                  {project.message_count ? ` · ${project.message_count}条` : ''}
                </option>
              ))}
            </select>
          </label>
          <button type="button" onClick={onCreateProject} disabled={isCreatingProject}>
            <MessageSquarePlus size={16} />
            新建
          </button>
        </div>
        {contextText(currentContext) && <p className="chat-context-line">上下文：{contextText(currentContext)}</p>}
      </div>

      <div className="message-list">
        {!hasMessages && <p className="empty-copy">这是一个独立对话，新的分析记录会从这里开始。</p>}
        {messages.map((message) => (
          <article className={`message ${message.role} ${message.status || ''}`} key={message.id}>
            <div className="message-meta">
              <strong>{message.role === 'user' ? '你' : 'AI'}</strong>
              {message.created_at && <time>{formatMessageTime(message.created_at)}</time>}
            </div>
            {message.status === 'loading' ? (
              <div className="thinking-steps" aria-label="AI 正在处理">
                {(message.loadingSteps || []).map((step, index) => (
                  <span key={step} style={{ '--delay': `${index * 130}ms` }}>
                    <Loader2 size={14} />
                    {step}
                  </span>
                ))}
              </div>
            ) : (
              <div className="message-markdown">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{normalizeMarkdown(message.content)}</ReactMarkdown>
              </div>
            )}
            {contextText(message.context) && <p className="message-context">依据：{contextText(message.context)}</p>}
            {message.actions?.length > 0 && (
              <div className="command-actions">
                {message.actions.map((action, index) => (
                  <span className={action.status || 'executed'} key={`${action.action}-${action.symbol}-${index}`}>
                    {actionIcon?.(action)}
                    <b>{actionStatusLabels[action.status || 'executed'] || '已执行'}</b>
                    {action.label}
                  </span>
                ))}
              </div>
            )}
            {message.role === 'assistant' && message.id !== 'welcome' && message.status !== 'loading' && (
              <div className="message-tools">
                {message.status === 'error' && message.retryQuestion && (
                  <button type="button" onClick={() => onRetry?.(message.retryQuestion)} disabled={isSending}>
                    <RotateCcw size={14} />
                    重试
                  </button>
                )}
                <button type="button" onClick={() => copyMessage(message)}>
                  <Clipboard size={14} />
                  {copiedId === message.id ? '已复制' : '复制'}
                </button>
              </div>
            )}
          </article>
        ))}
        <div ref={messagesEndRef} aria-hidden="true" />
      </div>

      <form className="ai-form" onSubmit={handleSubmit}>
        {pendingQuestion && <p className="pending-copy">正在处理：{pendingQuestion}</p>}
        <textarea
          disabled={isSending}
          onKeyDown={handleKeyDown}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="输入问题或指令，例如：盯盘 600519 突破 1% 邮箱提醒我"
          rows={4}
        />
        <button type="submit" disabled={!canSubmit}>
          {isSending ? <Loader2 className="spin" size={17} /> : <SendHorizontal size={17} />}
          {isSending ? '分析中' : '发送'}
        </button>
      </form>
    </aside>
  )
}
