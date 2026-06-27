import {
  Bot,
  CheckCircle2,
  Clipboard,
  Clock3,
  FileText,
  Loader2,
  MessageSquarePlus,
  Play,
  Radar,
  RotateCcw,
  SendHorizontal,
  Settings2,
  Sparkles,
  TerminalSquare,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const AGENT_MODES = [
  { value: 'ask', label: 'Ask', icon: Bot, prompt: '' },
  { value: 'analyze', label: 'Analyze', icon: Radar, prompt: '按 Hermes Agent 研究流分析：' },
  { value: 'watch', label: 'Watch', icon: Clock3, prompt: '创建盯盘任务：' },
  { value: 'brief', label: 'Brief', icon: FileText, prompt: '生成结构化简报：' },
]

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

function pairAgentRuns(messages) {
  const runs = []
  messages.forEach((message) => {
    if (message.id === 'welcome') {
      runs.push({ id: message.id, assistant: message })
      return
    }

    if (message.role === 'user') {
      runs.push({ id: message.id, user: message })
      return
    }

    const lastRun = runs.at(-1)
    if (lastRun && !lastRun.assistant && lastRun.user) {
      lastRun.assistant = message
      lastRun.id = `${lastRun.user.id}-${message.id}`
      return
    }

    runs.push({ id: message.id, assistant: message })
  })
  return runs
}

function runStatus(run) {
  if (run.assistant?.status === 'loading') return 'running'
  if (run.assistant?.status === 'error') return 'error'
  if (run.assistant) return 'done'
  return 'queued'
}

function statusLabel(status) {
  if (status === 'running') return '运行中'
  if (status === 'error') return '失败'
  if (status === 'queued') return '等待中'
  return '完成'
}

function statusIcon(status) {
  if (status === 'running') return <Loader2 className="spin" size={14} />
  if (status === 'error') return <RotateCcw size={14} />
  if (status === 'queued') return <Clock3 size={14} />
  return <CheckCircle2 size={14} />
}

function HermesRun({
  actionIcon,
  actionStatusLabels,
  copiedId,
  isSending,
  onCopy,
  onRetry,
  run,
}) {
  const status = runStatus(run)
  const assistant = run.assistant
  const user = run.user
  const actions = assistant?.actions || []
  const context = assistant?.context || user?.context

  return (
    <article className={`agent-run ${status}`}>
      <div className="agent-run-head">
        <span className="agent-run-state">
          {statusIcon(status)}
          {statusLabel(status)}
        </span>
        <time>{formatMessageTime(assistant?.created_at || user?.created_at)}</time>
      </div>

      {user?.content && (
        <section className="agent-goal">
          <span>目标</span>
          <p>{user.content}</p>
        </section>
      )}

      {contextText(context) && (
        <section className="agent-context">
          <span>上下文</span>
          <p>{contextText(context)}</p>
        </section>
      )}

      {assistant?.status === 'loading' ? (
        <section className="agent-steps" aria-label="Hermes Agent 正在处理">
          {(assistant.loadingSteps || []).map((step, index) => (
            <span key={step} style={{ '--delay': `${index * 130}ms` }}>
              <Loader2 size={14} />
              {step}
            </span>
          ))}
        </section>
      ) : (
        assistant?.content && (
          <section className="agent-answer">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{normalizeMarkdown(assistant.content)}</ReactMarkdown>
          </section>
        )
      )}

      {actions.length > 0 && (
        <section className="agent-tools">
          {actions.map((action, index) => (
            <span className={action.status || 'executed'} key={`${action.action}-${action.symbol}-${index}`}>
              {actionIcon?.(action)}
              <b>{actionStatusLabels[action.status || 'executed'] || '已执行'}</b>
              <em>{action.risk || 'low'}</em>
              <strong>{action.label}</strong>
              {action.result && <small>{action.result}</small>}
              {action.detail && <small>{action.detail}</small>}
            </span>
          ))}
        </section>
      )}

      {assistant && assistant.id !== 'welcome' && assistant.status !== 'loading' && (
        <div className="agent-run-actions">
          {assistant.status === 'error' && assistant.retryQuestion && (
            <button type="button" onClick={() => onRetry?.(assistant.retryQuestion)} disabled={isSending}>
              <RotateCcw size={14} />
              重试
            </button>
          )}
          <button type="button" onClick={() => onCopy(assistant)}>
            <Clipboard size={14} />
            {copiedId === assistant.id ? '已复制' : '复制结果'}
          </button>
        </div>
      )}
    </article>
  )
}

export default function AiPanel({
  activeProjectId,
  actionIcon,
  actionStatusLabels = {},
  agentTools = [],
  currentContext,
  hermesStatus,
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
  const agentProfile = hermesStatus?.agent || {}
  const configuredMode = agentProfile.default_mode || 'ask'
  const [mode, setMode] = useState(configuredMode)
  const runsEndRef = useRef(null)
  const configuredModeRef = useRef(configuredMode)
  const runs = useMemo(() => pairAgentRuns(messages), [messages])
  const hasRuns = runs.some((run) => run.id !== 'welcome')
  const currentMode = AGENT_MODES.find((item) => item.value === mode) || AGENT_MODES[0]
  const ModeIcon = currentMode.icon
  const runtimeReady = Boolean(hermesStatus?.available)
  const canSubmit = question.trim() && !isSending

  useEffect(() => {
    if (configuredMode && configuredMode !== configuredModeRef.current) {
      configuredModeRef.current = configuredMode
      setMode(configuredMode)
    }
  }, [configuredMode])

  useEffect(() => {
    runsEndRef.current?.scrollIntoView({ block: 'end' })
  }, [runs.length, pendingQuestion])

  function buildQuestion() {
    const text = question.trim()
    if (!currentMode.prompt || text.startsWith(currentMode.prompt)) return text
    return `${currentMode.prompt}${text}`
  }

  function handleSubmit(event) {
    event.preventDefault()
    if (!canSubmit) return
    onAsk(buildQuestion())
    setQuestion('')
  }

  function handleKeyDown(event) {
    if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
    event.preventDefault()
    if (canSubmit) {
      onAsk(buildQuestion())
      setQuestion('')
    }
  }

  async function copyMessage(message) {
    await navigator.clipboard?.writeText(normalizeMarkdown(message.content))
    setCopiedId(message.id)
    window.setTimeout(() => setCopiedId(''), 1400)
  }

  return (
    <aside className="ai-panel agent-panel">
      <div className="agent-header">
        <div className="agent-title">
          <div>
            <p className="section-kicker">{agentProfile.source || 'NousResearch/hermes-agent'}</p>
            <h2>{agentProfile.name || 'Hermes Agent'}</h2>
          </div>
          <Sparkles size={20} />
        </div>

        <div className="agent-runtime">
          <span className={runtimeReady ? 'ready' : 'missing'}>
            <TerminalSquare size={15} />
            CLI：{runtimeReady ? '已检测' : '未检测'}
          </span>
          <span>
            <Settings2 size={15} />
            {hermesStatus?.enabled ? '调度启用' : '调度关闭'}
          </span>
          <span>
            <Bot size={15} />
            {agentProfile.model || 'gpt-4o-mini'}
          </span>
          <span>
            <FileText size={15} />
            工具 {agentTools.length}
          </span>
        </div>

        <div className="agent-project-bar">
          <label>
            <span>Workspace</span>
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

        {contextText(currentContext) && (
          <div className="agent-live-context">
            <span>Market Context</span>
            <strong>{contextText(currentContext)}</strong>
          </div>
        )}
        {agentProfile.system_role && (
          <div className="agent-live-context">
            <span>Agent Role</span>
            <strong>{agentProfile.system_role}</strong>
          </div>
        )}
      </div>

      <div className="agent-runs">
        {!hasRuns && (
          <div className="agent-empty">
            <Bot size={20} />
            <p>选择任务模式，交给 Hermes Agent 读取行情上下文、规划动作并返回结构化结果。</p>
          </div>
        )}
        {runs.map((run) => (
          <HermesRun
            actionIcon={actionIcon}
            actionStatusLabels={actionStatusLabels}
            copiedId={copiedId}
            isSending={isSending}
            key={run.id}
            onCopy={copyMessage}
            onRetry={onRetry}
            run={run}
          />
        ))}
        <div ref={runsEndRef} aria-hidden="true" />
      </div>

      <form className="agent-composer" onSubmit={handleSubmit}>
        <div className="agent-mode-switch" aria-label="任务模式">
          {AGENT_MODES.map((item) => {
            const Icon = item.icon
            return (
              <button
                aria-pressed={mode === item.value}
                className={mode === item.value ? 'active' : ''}
                key={item.value}
                onClick={() => setMode(item.value)}
                type="button"
              >
                <Icon size={15} />
                {item.label}
              </button>
            )
          })}
        </div>
        {pendingQuestion && <p className="pending-copy">正在运行：{pendingQuestion}</p>}
        <label>
          <span>
            <ModeIcon size={15} />
            {currentMode.label} Run
          </span>
          <textarea
            disabled={isSending}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="输入目标，例如：结合上海电力近几年趋势判断 6 月用电高峰影响"
            rows={4}
            value={question}
          />
        </label>
        <button type="submit" disabled={!canSubmit}>
          {isSending ? <Loader2 className="spin" size={17} /> : <Play size={17} />}
          {isSending ? '运行中' : '启动'}
          <SendHorizontal size={15} />
        </button>
      </form>
    </aside>
  )
}
