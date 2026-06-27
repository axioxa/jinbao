import { QueryClient, QueryClientProvider, useMutation, useQuery } from '@tanstack/react-query'
import {
  Bell,
  BarChart3,
  CheckCircle2,
  Clock3,
  Loader2,
  LineChart,
  RefreshCw,
  Plus,
  ShieldAlert,
  Settings2,
  TrendingDown,
  TrendingUp,
  XCircle,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import AlertConfigPanel from './components/AlertConfigPanel'
import AiPanel from './components/AiPanel'
import IntelDashboard from './components/IntelDashboard'
import MarketHeatmap from './components/MarketHeatmap'
import ResearchConfigPage from './components/ResearchConfigPage'
import ResearchDashboard from './components/ResearchDashboard'
import Sidebar from './components/Sidebar'
import StockChart from './components/StockChart'
import WechatBindingPanel from './components/WechatBindingPanel'
import {
  addWatchlistStock,
  askAi,
  clearAlerts,
  collectWatchlistIntel,
  createChatProject,
  createWechatBindCode,
  createAlert,
  createPaperOrder,
  createResearchBrief,
  createResearchIntent,
  deleteAlert,
  getAgentTools,
  getChatProjects,
  getChatMessages,
  getHermesTasks,
  getHistory,
  getNotifications,
  getOverview,
  getQuote,
  getResearchConfig,
  getResearchDowTrend,
  getResearchOverview,
  getResearchSignals,
  getWatchlistIntel,
  getWechatStatus,
  getWebsocketUrl,
  removeWatchlistStock,
  runResearchBacktest,
  saveChatMessage,
  searchStocks,
  simulateWechatMessage,
  testWechatPush,
  unbindWechat,
} from './lib/api'
import './App.css'

const queryClient = new QueryClient()
const USER_ID_STORAGE_KEY = 'jinbao-user-id'
const LEGACY_USER_ID_STORAGE_KEY = 'stock-lobster-user-id'
const CURRENT_SYMBOL_STORAGE_KEY = 'jinbao-current-symbol'
const DEFAULT_CHAT_PROJECT_ID = 'stock-workbench'
const CURRENT_CHAT_PROJECT_STORAGE_KEY = 'jinbao-current-chat-project'
const SYMBOL_RE = /(^|[^\d])(\d{6})(?!\d)/
const HISTORY_REFRESH_INTERVALS = {
  time: 5000,
  five_day: 15000,
  '1m': 5000,
  '5m': 10000,
  '15m': 15000,
  '30m': 30000,
  '60m': 30000,
}
const MAIN_VIEWS = new Set(['market', 'research', 'intel', 'settings'])
const EMPTY_CHAT_PROJECTS = []
const getHistoryRefreshInterval = (period) => HISTORY_REFRESH_INTERVALS[period] || 300000
const nowForMessage = () => {
  const date = new Date()
  const pad = (value) => String(value).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}
const WELCOME_MESSAGE = {
  id: 'welcome',
  role: 'assistant',
  content: '可以直接提问，也可以输入盯盘指令。',
}
const AI_THINKING_STEPS = ['解析目标', '读取行情上下文', '规划工具动作', '生成结构化结果']

const ACTION_LABELS = {
  add_watchlist: '加入自选',
  clear_alerts: '取消全部盯盘',
  collect_watchlist_intel: '采集自选情报',
  create_alert: '创建盯盘',
  get_hermes_tasks: '读取 Hermes 任务',
  get_notifications: '读取通知记录',
  get_research_overview: '读取研究概览',
  get_research_signals: '读取研究信号',
  get_watchlist_intel: '读取自选情报',
  get_wechat_status: '读取微信状态',
  create_research_brief: '生成研究简报',
  create_research_intent: '生成研究意图',
  create_wechat_bind_code: '创建微信绑定码',
  get_history: '读取K线',
  get_quote: '读取行情',
  paper_order: '模拟交易下单',
  remove_watchlist: '移出自选',
  run_backtest: '运行回测',
  run_dow_trend: '道氏趋势分析',
  search_stock: '搜索股票',
  show_stock: '打开行情',
  show_view: '切换页面',
  test_wechat_push: '测试微信推送',
  unbind_wechat: '解绑微信',
  legacy_monitor_started: '旧站盯盘已启动',
  legacy_monitor_triggered: '旧站盯盘已触发',
}

const ACTION_STATUS_LABELS = {
  executed: '已执行',
  suggested: 'AI 建议',
  failed: '未执行',
}

function formatMoney(value) {
  return Number(value || 0).toLocaleString('zh-CN', {
    maximumFractionDigits: 2,
    minimumFractionDigits: 2,
  })
}

function MetricCard({ icon: Icon, label, tone, value }) {
  return (
    <div className={`metric-card ${tone || ''}`}>
      <Icon size={19} />
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  )
}

function describeAction(action) {
  if (action.label) return action.label
  if (action.tool_label) {
    const target = action.symbol || action.keyword || action.view || action.mode || ''
    return `${action.tool_label} ${target}`.trim()
  }
  if (action.action === 'create_alert') {
    const channels = action.channels?.length ? `，通知：${action.channels.join(' / ')}` : ''
    return `${ACTION_LABELS[action.action]} ${action.symbol} ${action.metric} ${action.condition} ${action.threshold}${channels}`
  }
  if (action.action === 'clear_alerts') {
    return ACTION_LABELS[action.action]
  }
  return `${ACTION_LABELS[action.action] || action.action} ${action.symbol || ''}`.trim()
}

function extractSymbol(text) {
  const match = String(text || '').match(SYMBOL_RE)
  return match?.[2] || null
}

function normalizeAnswer(content) {
  return String(content || '')
    .replaceAll('\\r\\n', '\n')
    .replaceAll('\\n', '\n')
    .replaceAll('\\t', '\t')
}

function summarizeToolResult(action, result) {
  if (!result) return ''
  if (action.action === 'show_view') {
    return `已切到 ${action.view}`
  }
  if (action.action === 'show_stock') {
    return `已打开 ${action.symbol}`
  }
  if (action.action === 'add_watchlist') {
    return `${action.symbol} 已加入自选`
  }
  if (action.action === 'remove_watchlist') {
    return `${action.symbol} 已移出自选`
  }
  if (action.action === 'clear_alerts') {
    return '已清空盯盘规则'
  }
  if (action.action === 'search_stock') {
    return `匹配 ${result.items?.length || 0} 只股票`
  }
  if (action.action === 'get_quote') {
    return `${result.name || action.symbol} ${result.price ?? ''} ${result.change_percent ?? ''}%`
  }
  if (action.action === 'get_history') {
    return `${action.symbol} ${action.period || 'day'} ${result.items?.length || 0} 条`
  }
  if (action.action === 'create_research_brief') {
    return result.brief?.title || '研究简报已生成'
  }
  if (action.action === 'run_backtest') {
    return result.ok ? `回测完成：${result.metrics?.total_return ?? '暂无'}%` : result.message || '回测未完成'
  }
  if (action.action === 'run_dow_trend') {
    const trend = result.dow_trend || {}
    return result.ok ? `道氏趋势：${trend.label || trend.state || '已完成'}` : result.message || '趋势分析未完成'
  }
  if (action.action === 'get_research_overview') {
    return `研究概览：${result.signals?.length || 0} 条信号`
  }
  if (action.action === 'get_research_signals') {
    return `研究信号：${result.items?.length || 0} 条`
  }
  if (action.action === 'create_research_intent') {
    return `生成 ${result.items?.length || 0} 条研究意图`
  }
  if (action.action === 'get_hermes_tasks') {
    return `Hermes 任务：${result.items?.length || 0} 个`
  }
  if (action.action === 'get_watchlist_intel') {
    return `自选情报：${result.items?.length || 0} 条`
  }
  if (action.action === 'collect_watchlist_intel') {
    return `情报采集完成：新增 ${result.new_count || 0} 条`
  }
  if (action.action === 'create_wechat_bind_code') {
    return result.ticket?.code ? `绑定码 ${result.ticket.code}` : '绑定码已创建'
  }
  if (action.action === 'get_wechat_status') {
    return result.binding ? '微信已绑定' : '微信未绑定'
  }
  if (action.action === 'test_wechat_push') {
    return result.ok ? '微信测试推送已发送' : result.message || '微信测试推送未发送'
  }
  if (action.action === 'get_notifications') {
    return `通知记录：${result.items?.length || 0} 条`
  }
  if (action.action === 'paper_order') {
    return result.ok ? `模拟下单完成：${result.trade_id}` : result.message || '模拟下单未完成'
  }
  return result.ok ? '执行成功' : '已执行'
}

function actionIcon(action, size = 14) {
  if (action.status === 'failed') return <XCircle size={size} />
  if (action.status === 'suggested') return <Clock3 size={size} />
  return <CheckCircle2 size={size} />
}

function buildContextInfo(command, symbol) {
  const context = command?.context || {}
  return {
    symbol: context.symbol || symbol,
    name: context.name,
    updated_at: context.updated_at,
    source: context.source,
  }
}

function Workspace() {
  const [currentSymbol, setCurrentSymbol] = useState(
    () => extractSymbol(window.localStorage.getItem(CURRENT_SYMBOL_STORAGE_KEY)) || '600519',
  )
  const [chartPeriod, setChartPeriod] = useState('time')
  const [currentUserId, setCurrentUserId] = useState(
    () => {
      const savedUserId =
        window.localStorage.getItem(USER_ID_STORAGE_KEY) ||
        window.localStorage.getItem(LEGACY_USER_ID_STORAGE_KEY)
      if (savedUserId) {
        window.localStorage.setItem(USER_ID_STORAGE_KEY, savedUserId)
      }
      return savedUserId || 'demo-a'
    },
  )
  const [searchText, setSearchText] = useState('')
  const [searchResults, setSearchResults] = useState([])
  const [alertDraft, setAlertDraft] = useState(null)
  const [localAiMessages, setLocalAiMessages] = useState([])
  const [pendingQuestion, setPendingQuestion] = useState(null)
  const [currentChatProjectId, setCurrentChatProjectId] = useState(
    () => window.localStorage.getItem(CURRENT_CHAT_PROJECT_STORAGE_KEY) || DEFAULT_CHAT_PROJECT_ID,
  )
  const [events, setEvents] = useState([])
  const [mainView, setMainView] = useState('market')
  const overviewRefetchRef = useRef(null)

  const overviewQuery = useQuery({
    queryKey: ['overview', currentUserId],
    queryFn: () => getOverview(currentUserId),
    refetchInterval: 30000,
  })

  const agentToolsQuery = useQuery({
    queryKey: ['agent-tools'],
    queryFn: getAgentTools,
  })

  const quoteQuery = useQuery({
    queryKey: ['quote', currentSymbol],
    queryFn: () => getQuote(currentSymbol),
    refetchInterval: 5000,
  })

  const historyQuery = useQuery({
    queryKey: ['history', currentSymbol, chartPeriod],
    queryFn: () => getHistory(currentSymbol, chartPeriod),
    placeholderData: (previousData) => previousData,
    refetchInterval: getHistoryRefreshInterval(chartPeriod),
  })

  const chatProjectsQuery = useQuery({
    queryKey: ['chat-projects', currentUserId],
    queryFn: () => getChatProjects(currentUserId),
  })

  const researchConfigQuery = useQuery({
    queryKey: ['research-config-status', currentUserId],
    queryFn: () => getResearchConfig(currentUserId),
    refetchInterval: 60000,
  })

  const chatProjects = chatProjectsQuery.data?.items || EMPTY_CHAT_PROJECTS
  const activeChatProjectId = useMemo(() => {
    if (chatProjects.some((project) => project.id === currentChatProjectId)) {
      return currentChatProjectId
    }
    return chatProjects[0]?.id || currentChatProjectId
  }, [chatProjects, currentChatProjectId])

  const chatQuery = useQuery({
    queryKey: ['chat-messages', currentUserId, activeChatProjectId],
    queryFn: () =>
      getChatMessages({
        userId: currentUserId,
        projectId: activeChatProjectId,
        limit: 200,
      }),
  })

  const overview = overviewQuery.data
  const quote = quoteQuery.data
  const history = historyQuery.data?.items || []

  useEffect(() => {
    overviewRefetchRef.current = overviewQuery.refetch
  }, [overviewQuery.refetch])

  useEffect(() => {
    window.localStorage.setItem(CURRENT_SYMBOL_STORAGE_KEY, currentSymbol)
  }, [currentSymbol])

  const addWatchMutation = useMutation({
    mutationFn: addWatchlistStock,
    onSuccess: () => overviewQuery.refetch(),
  })

  const removeWatchMutation = useMutation({
    mutationFn: removeWatchlistStock,
    onSuccess: () => overviewQuery.refetch(),
  })

  const deleteAlertMutation = useMutation({
    mutationFn: deleteAlert,
    onSuccess: () => overviewQuery.refetch(),
  })

  const bindCodeMutation = useMutation({
    mutationFn: () => createWechatBindCode(currentUserId),
    onSuccess: () => overviewQuery.refetch(),
  })

  const simulateWechatMutation = useMutation({
    mutationFn: simulateWechatMessage,
    onSuccess: () => overviewQuery.refetch(),
  })

  const unbindWechatMutation = useMutation({
    mutationFn: () => unbindWechat(currentUserId),
    onSuccess: () => overviewQuery.refetch(),
  })

  const testWechatPushMutation = useMutation({
    mutationFn: () =>
      testWechatPush({
        user_id: currentUserId,
        content: `进宝股票工作台测试推送：${overview?.user?.name || currentUserId}，${new Date().toLocaleString('zh-CN')}`,
      }),
    onSuccess: () => overviewQuery.refetch(),
  })

  const chatMessageMutation = useMutation({
    mutationFn: saveChatMessage,
    onSuccess: () => chatProjectsQuery.refetch(),
  })

  const createChatProjectMutation = useMutation({
    mutationFn: createChatProject,
    onSuccess: async (data) => {
      const projectId = data.item.id
      setCurrentChatProjectId(projectId)
      window.localStorage.setItem(CURRENT_CHAT_PROJECT_STORAGE_KEY, projectId)
      setLocalAiMessages([])
      await chatProjectsQuery.refetch()
    },
  })

  async function executeAgentAction(action, fallbackSymbol) {
    const suggested = action.requires_confirmation
    const feedback = {
      ...action,
      label: describeAction(action),
      status: suggested ? 'suggested' : 'executed',
    }
    if (suggested) {
      feedback.detail = feedback.detail || '该工具需要确认后再执行。'
      return { feedback, executed: false, nextSymbol: fallbackSymbol }
    }

    let result = null
    let nextSymbol = fallbackSymbol
    if (action.action === 'show_view') {
      const nextView = MAIN_VIEWS.has(action.view) ? action.view : 'market'
      setMainView(nextView)
      result = { ok: true, view: nextView }
    }
    if (action.action === 'show_stock' && action.symbol) {
      setCurrentSymbol(action.symbol)
      setMainView('market')
      nextSymbol = action.symbol
      result = { ok: true, symbol: action.symbol }
    }
    if (action.action === 'search_stock' && action.keyword) {
      result = await searchStocks(action.keyword)
      setSearchText(action.keyword)
      setSearchResults(result.items || [])
    }
    if (action.action === 'get_quote' && action.symbol) {
      result = await getQuote(action.symbol)
      nextSymbol = action.symbol
    }
    if (action.action === 'get_history' && action.symbol) {
      result = await getHistory(action.symbol, action.period || 'day')
      nextSymbol = action.symbol
      setCurrentSymbol(action.symbol)
      setChartPeriod(action.period || 'day')
      setMainView('market')
    }
    if (action.action === 'add_watchlist' && action.symbol) {
      result = await addWatchlistStock(action.symbol)
      nextSymbol = action.symbol
    }
    if (action.action === 'remove_watchlist' && action.symbol) {
      result = await removeWatchlistStock(action.symbol)
      nextSymbol = action.symbol
    }
    if (action.action === 'create_alert') {
      const alertPayload = {
        symbol: action.symbol,
        metric: action.metric,
        condition: action.condition,
        threshold: action.threshold,
        channels: action.channels || ['browser'],
        cooldown_minutes: action.cooldown_minutes || 30,
      }
      result = await createAlert({ ...alertPayload, user_id: currentUserId })
      setAlertDraft(null)
      nextSymbol = action.symbol || nextSymbol
    }
    if (action.action === 'clear_alerts') {
      result = await clearAlerts(currentUserId)
    }
    if (action.action === 'create_research_brief') {
      result = await createResearchBrief({
        user_id: currentUserId,
        mode: action.mode || 'daily',
        symbols: action.symbols || (action.symbol ? [action.symbol] : undefined),
      })
      setMainView('research')
    }
    if (action.action === 'run_backtest') {
      result = await runResearchBacktest({
        user_id: currentUserId,
        symbol: action.symbol || fallbackSymbol,
        period: action.period || 'day',
        strategy: action.strategy || { type: 'ma_cross' },
      })
      nextSymbol = action.symbol || nextSymbol
      setCurrentSymbol(nextSymbol)
      setMainView('research')
    }
    if (action.action === 'run_dow_trend') {
      result = await getResearchDowTrend({
        user_id: currentUserId,
        symbol: action.symbol || fallbackSymbol,
        period: action.period || 'day',
        lookback_bars: action.lookback_bars || 120,
        projection_bars: action.projection_bars || 18,
        pivot_window: action.pivot_window || 4,
      })
      nextSymbol = action.symbol || nextSymbol
      setCurrentSymbol(nextSymbol)
      setMainView('research')
    }
    if (action.action === 'get_research_overview') {
      result = await getResearchOverview({
        userId: currentUserId,
        symbols: action.symbols?.length ? action.symbols.join(',') : undefined,
      })
      setMainView('research')
    }
    if (action.action === 'get_research_signals') {
      result = await getResearchSignals({
        userId: currentUserId,
        symbols: action.symbols?.length ? action.symbols.join(',') : undefined,
        period: action.period || 'day',
      })
      setMainView('research')
    }
    if (action.action === 'create_research_intent') {
      result = await createResearchIntent({
        user_id: currentUserId,
        symbols: action.symbols || (action.symbol ? [action.symbol] : undefined),
        period: action.period || 'day',
        lookback_bars: action.lookback_bars || 260,
        use_hermes: action.use_hermes ?? true,
      })
      setMainView('research')
    }
    if (action.action === 'get_hermes_tasks') {
      result = await getHermesTasks(currentUserId)
      setMainView('research')
    }
    if (action.action === 'get_watchlist_intel') {
      result = await getWatchlistIntel({
        symbols: action.symbols?.length ? action.symbols.join(',') : undefined,
        credibility: action.credibility,
        limit: action.limit || 120,
      })
      setMainView('intel')
    }
    if (action.action === 'collect_watchlist_intel') {
      result = await collectWatchlistIntel({ mode: action.mode || 'manual' })
      setMainView('intel')
    }
    if (action.action === 'create_wechat_bind_code') {
      result = await createWechatBindCode(currentUserId)
      setMainView('market')
    }
    if (action.action === 'get_wechat_status') {
      result = await getWechatStatus(currentUserId)
      setMainView('market')
    }
    if (action.action === 'test_wechat_push') {
      result = await testWechatPush({
        user_id: currentUserId,
        content: action.content || `进宝股票工作台测试推送：${new Date().toLocaleString('zh-CN')}`,
      })
    }
    if (action.action === 'get_notifications') {
      result = await getNotifications({ userId: currentUserId, limit: action.limit || 20 })
    }
    if (action.action === 'paper_order') {
      result = await createPaperOrder({
        symbol: action.symbol || fallbackSymbol,
        side: action.side,
        quantity: action.quantity,
      })
      nextSymbol = action.symbol || nextSymbol
    }

    feedback.result = summarizeToolResult(action, result)
    return { feedback, executed: true, nextSymbol }
  }

  const aiMutation = useMutation({
    mutationFn: askAi,
    onSuccess: async (data, variables) => {
      const actions = data.command?.actions || []
      const executed = []
      const actionFeedback = []
      let nextSymbol = variables?.symbol || currentSymbol
      for (const action of actions) {
        const outcome = await executeAgentAction(action, nextSymbol)
        actionFeedback.push(outcome.feedback)
        if (outcome.executed) executed.push(action)
        nextSymbol = outcome.nextSymbol || nextSymbol
      }
      if (executed.length) {
        await overviewQuery.refetch()
        await researchConfigQuery.refetch()
      }
      const responseProjectId = variables?.project_id || activeChatProjectId
      const assistantMessage = {
        id: variables?.loading_message_id || `assistant-${Date.now()}`,
        role: 'assistant',
        content: normalizeAnswer(data.answer),
        actions: [...actionFeedback, ...(data.command?.warnings || [])],
        context: buildContextInfo(data.command, nextSymbol),
        symbol: nextSymbol,
        created_at: nowForMessage(),
      }
      if (responseProjectId === activeChatProjectId) {
        setLocalAiMessages((items) =>
          items.map((item) => (item.id === assistantMessage.id ? assistantMessage : item)),
        )
      }
      await chatMessageMutation.mutateAsync({
        user_id: currentUserId,
        project_id: responseProjectId,
        role: assistantMessage.role,
        content: assistantMessage.content,
        actions: assistantMessage.actions,
        symbol: assistantMessage.symbol,
      })
    },
    onError: (error, variables) => {
      const responseProjectId = variables?.project_id || activeChatProjectId
      const errorMessage = {
        id: variables?.loading_message_id || `assistant-error-${Date.now()}`,
        role: 'assistant',
        content: `**这次响应失败**\n\n${error?.message || 'AI 服务暂时没有返回结果。'}\n\n**下一步**\n可以直接重试，我会保留你的原始问题。`,
        status: 'error',
        retryQuestion: variables?.question,
        created_at: nowForMessage(),
      }
      if (responseProjectId === activeChatProjectId) {
        setLocalAiMessages((items) => items.map((item) => (item.id === errorMessage.id ? errorMessage : item)))
      }
    },
    onSettled: (_data, _error, variables) => {
      setPendingQuestion((current) => (current === variables?.question ? null : current))
    },
  })

  useEffect(() => {
    const socket = new WebSocket(getWebsocketUrl(currentUserId))
    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data)
      setEvents((items) => [payload, ...items].slice(0, 8))
      overviewRefetchRef.current?.()
    }
    return () => socket.close()
  }, [currentUserId])

  const marketTone = useMemo(() => {
    if (!overview?.indices?.length) return 'neutral'
    const average =
      overview.indices.reduce((sum, item) => sum + item.change_percent, 0) / overview.indices.length
    return average >= 0 ? 'up' : 'down'
  }, [overview])

  async function handleSearch(event) {
    event.preventDefault()
    if (!searchText.trim()) return
    const data = await searchStocks(searchText.trim())
    setSearchResults(data.items)
  }

  function handlePickStock(symbol) {
    setCurrentSymbol(symbol)
    setSearchResults([])
    setSearchText('')
  }

  function openManualAlertConfig() {
    if (!quote) return
    const direction = quote.change_percent >= 0 ? 'above' : 'below'
    const threshold =
      direction === 'above'
        ? Number((quote.price * 1.02).toFixed(2))
        : Number((quote.price * 0.98).toFixed(2))
    setAlertDraft({
      symbol: quote.symbol,
      metric: 'price',
      condition: direction,
      threshold,
      channels: ['browser'],
      cooldown_minutes: 30,
      source: 'manual',
    })
  }

  async function saveAlert(payload) {
    await createAlert({ ...payload, user_id: currentUserId })
    setAlertDraft(null)
    await overviewQuery.refetch()
  }

  function changeUser(userId) {
    setCurrentUserId(userId)
    window.localStorage.setItem(USER_ID_STORAGE_KEY, userId)
    setCurrentChatProjectId(DEFAULT_CHAT_PROJECT_ID)
    window.localStorage.setItem(CURRENT_CHAT_PROJECT_STORAGE_KEY, DEFAULT_CHAT_PROJECT_ID)
    setEvents([])
    setLocalAiMessages([])
  }

  function changeChatProject(projectId) {
    setCurrentChatProjectId(projectId)
    window.localStorage.setItem(CURRENT_CHAT_PROJECT_STORAGE_KEY, projectId)
    setLocalAiMessages([])
  }

  function startNewChat() {
    const name = `新对话 ${new Date().toLocaleString('zh-CN', {
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    })}`
    createChatProjectMutation.mutate({
      user_id: currentUserId,
      name,
    })
  }

  async function handleAsk(question) {
    if (aiMutation.isPending) return
    const explicitSymbol = extractSymbol(question)
    const askSymbol = explicitSymbol || currentSymbol
    const askProjectId = activeChatProjectId
    const createdAt = nowForMessage()
    const loadingMessageId = `assistant-loading-${Date.now()}`
    const userMessage = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: question,
      symbol: askSymbol,
      created_at: createdAt,
    }
    const loadingMessage = {
      id: loadingMessageId,
      role: 'assistant',
      content: '',
      status: 'loading',
      loadingSteps: AI_THINKING_STEPS,
      symbol: askSymbol,
      created_at: nowForMessage(),
    }
    setPendingQuestion(question)
    setLocalAiMessages((items) => [...items, userMessage, loadingMessage])
    try {
      await chatMessageMutation.mutateAsync({
        user_id: currentUserId,
        project_id: askProjectId,
        role: userMessage.role,
        content: userMessage.content,
        symbol: userMessage.symbol,
      })
      aiMutation.mutate({
        symbol: askSymbol,
        question,
        user_id: currentUserId,
        project_id: askProjectId,
        loading_message_id: loadingMessageId,
      })
    } catch (error) {
      setPendingQuestion(null)
      setLocalAiMessages((items) =>
        items.map((item) =>
          item.id === loadingMessageId
            ? {
                ...item,
                content: `**消息保存失败**\n\n${error?.message || '无法保存本轮对话。'}\n\n**下一步**\n请稍后重试。`,
                status: 'error',
                retryQuestion: question,
              }
            : item,
        ),
      )
    }
  }

  function retryQuestion(question) {
    if (!question || aiMutation.isPending) return
    handleAsk(question)
  }

  if (
    overviewQuery.isLoading ||
    quoteQuery.isLoading ||
    historyQuery.isLoading ||
    chatQuery.isLoading ||
    chatProjectsQuery.isLoading
  ) {
    return (
      <main className="loading-screen">
        <Loader2 className="spin" size={28} />
        <span>正在启动进宝股票工作台</span>
      </main>
    )
  }

  if (!overview || !quote) {
    return (
      <main className="loading-screen">
        <ShieldAlert size={28} />
        <span>数据服务暂时不可用，请确认后端已经启动。</span>
      </main>
    )
  }

  const savedAiMessages = chatQuery.data?.items?.length ? chatQuery.data.items : [WELCOME_MESSAGE]
  const aiMessages = localAiMessages.length ? [...savedAiMessages, ...localAiMessages] : savedAiMessages

  return (
    <main className="app-shell">
      <Sidebar
        alerts={overview.alerts}
        currentSymbol={currentSymbol}
        onAddAlert={openManualAlertConfig}
        onDeleteAlert={(id) => deleteAlertMutation.mutate(id)}
        onPickStock={handlePickStock}
        onRemoveWatch={(symbol) => removeWatchMutation.mutate(symbol)}
        onSearch={handleSearch}
        searchResults={searchResults}
        searchText={searchText}
        setSearchText={setSearchText}
        watchlist={overview.watchlist}
      />

      <section className="main-column">
        <header className="topbar">
          <div>
            <p className="section-kicker">
              {mainView === 'market'
                ? '实时行情'
                : mainView === 'research'
                  ? 'AI Research'
                  : mainView === 'intel'
                    ? 'Watchlist Intel'
                    : '系统配置'}
            </p>
            {mainView === 'market' && (
              <h1>
                {quote.name}
                <span>{quote.symbol}</span>
              </h1>
            )}
            {mainView === 'research' && (
              <h1>
                研究台
                <span>{quote.symbol}</span>
              </h1>
            )}
            {mainView === 'intel' && (
              <h1>
                情报
                <span>ABCD 可信度</span>
              </h1>
            )}
            {mainView === 'settings' && (
              <h1>
                配置
                <span>Hermes Agent / Qlib</span>
              </h1>
            )}
          </div>
          <div className="top-actions">
            <button
              aria-pressed={mainView === 'market'}
              className={mainView === 'market' ? 'active' : ''}
              type="button"
              onClick={() => setMainView('market')}
            >
              <LineChart size={17} />
              行情
            </button>
            <button
              aria-pressed={mainView === 'research'}
              className={mainView === 'research' ? 'active' : ''}
              type="button"
              onClick={() => setMainView('research')}
            >
              <BarChart3 size={17} />
              研究
            </button>
            <button
              aria-pressed={mainView === 'intel'}
              className={mainView === 'intel' ? 'active' : ''}
              type="button"
              onClick={() => setMainView('intel')}
            >
              <Bell size={17} />
              情报
            </button>
            <button
              aria-pressed={mainView === 'settings'}
              className={mainView === 'settings' ? 'active' : ''}
              type="button"
              onClick={() => setMainView('settings')}
            >
              <Settings2 size={17} />
              配置
            </button>
            {mainView === 'market' && (
              <>
            <button type="button" onClick={() => addWatchMutation.mutate(quote.symbol)}>
              <Plus size={17} />
              加自选
            </button>
            <button type="button" onClick={() => quoteQuery.refetch()}>
              <RefreshCw size={17} />
              刷新
            </button>
              </>
            )}
          </div>
        </header>

        {mainView === 'market' && (
          <>
        <section className="quote-strip">
          <div className="price-block">
            <small>最新价</small>
            <strong className={quote.change_percent >= 0 ? 'up' : 'down'}>
              {quote.price.toFixed(2)}
            </strong>
            <span className={quote.change_percent >= 0 ? 'up' : 'down'}>
              {quote.change >= 0 ? '+' : ''}
              {quote.change.toFixed(2)} / {quote.change_percent >= 0 ? '+' : ''}
              {quote.change_percent.toFixed(2)}%
            </span>
          </div>
          <MetricCard icon={LineChart} label="成交量" value={formatMoney(quote.volume)} />
          <MetricCard icon={TrendingUp} label="换手率" value={`${quote.turnover_rate.toFixed(2)}%`} />
          <MetricCard icon={TrendingDown} label="均线状态" value={quote.trend_label} />
          <MetricCard icon={Bell} label="盯盘事件" tone={events.length ? 'active' : ''} value={events.length} />
        </section>

        {alertDraft && (
          <AlertConfigPanel
            draft={alertDraft}
            key={`${alertDraft.source}-${alertDraft.symbol}-${alertDraft.metric}-${alertDraft.condition}-${alertDraft.threshold}`}
            mode={alertDraft.source === 'ai' ? 'ai' : 'manual'}
            onCancel={() => setAlertDraft(null)}
            onSave={saveAlert}
            quote={quote}
            wechatBound={Boolean(overview.wechat?.binding)}
          />
        )}

        <StockChart
          history={history}
          message={historyQuery.data?.message}
          onPeriodChange={setChartPeriod}
          period={chartPeriod}
          source={historyQuery.data?.source}
        />

        <section className="lower-grid">
          <section className="market-panel">
            <div className="panel-head">
              <div>
                <p className="section-kicker">市场全局</p>
                <h2>情绪热力图</h2>
              </div>
              <span className={`market-pill ${marketTone}`}>
                {marketTone === 'up' ? '偏强' : '偏弱'}
              </span>
            </div>
            <MarketHeatmap sectors={overview.sectors} />
          </section>
        </section>

        <WechatBindingPanel
          currentUserId={currentUserId}
          onCreateCode={() => bindCodeMutation.mutate()}
          onSimulateMessage={(payload) => simulateWechatMutation.mutate(payload)}
          onTestPush={() => testWechatPushMutation.mutate()}
          onUnbind={() => unbindWechatMutation.mutate()}
          onUserChange={changeUser}
          users={overview.users}
          wechat={overview.wechat}
        />

        <section className="event-panel">
          <div className="panel-head">
            <div>
              <p className="section-kicker">盯盘记录</p>
              <h2>最近触发</h2>
            </div>
          </div>
          <div className="event-list">
            {events.length === 0 && <span>暂无触发事件。规则命中后会通过 WebSocket 出现在这里。</span>}
            {events.map((event) => (
              <article key={`${event.alert_id}-${event.triggered_at}`}>
                <strong>{event.symbol}</strong>
                <p>{event.message}</p>
                <time>{event.triggered_at}</time>
              </article>
            ))}
          </div>
        </section>
          </>
        )}

        {mainView === 'research' && (
          <ResearchDashboard
            currentSymbol={currentSymbol}
            onPickStock={(symbol) => {
              handlePickStock(symbol)
              setMainView('market')
            }}
            userId={currentUserId}
          />
        )}

        {mainView === 'intel' && <IntelDashboard currentName={quote.name} currentSymbol={currentSymbol} />}

        {mainView === 'settings' && <ResearchConfigPage userId={currentUserId} />}
      </section>

      <AiPanel
        activeProjectId={activeChatProjectId}
        actionIcon={actionIcon}
        actionStatusLabels={ACTION_STATUS_LABELS}
        agentTools={agentToolsQuery.data?.items || []}
        currentContext={{
          symbol: quote.symbol,
          name: quote.name,
          source: quote.source,
          updated_at: quote.updated_at,
        }}
        hermesStatus={researchConfigQuery.data?.capabilities?.hermes}
        isSending={aiMutation.isPending || chatMessageMutation.isPending}
        isCreatingProject={createChatProjectMutation.isPending}
        messages={aiMessages}
        onAsk={handleAsk}
        onCreateProject={startNewChat}
        onProjectChange={changeChatProject}
        onRetry={retryQuestion}
        pendingQuestion={pendingQuestion}
        projects={chatProjects}
      />
    </main>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Workspace />
    </QueryClientProvider>
  )
}
