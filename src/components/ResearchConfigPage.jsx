import { useMutation, useQuery } from '@tanstack/react-query'
import { Check, Loader2, Save, Settings2 } from 'lucide-react'
import { useState } from 'react'
import { getResearchConfig, saveResearchConfig } from '../lib/api'

const CHANNELS = [
  { value: 'browser', label: '浏览器' },
  { value: 'wechat', label: '微信' },
  { value: 'email', label: '邮箱' },
  { value: 'sms', label: '短信' },
]

function cloneConfig(config) {
  return JSON.parse(JSON.stringify(config || {}))
}

function updatePath(config, path, value) {
  const next = cloneConfig(config)
  let cursor = next
  path.slice(0, -1).forEach((key) => {
    cursor[key] = cursor[key] || {}
    cursor = cursor[key]
  })
  cursor[path.at(-1)] = value
  return next
}

function Section({ children, title }) {
  return (
    <section className="border-t border-slate-700/60 py-5">
      <h2 className="m-0 mb-4 text-lg font-bold leading-normal text-slate-50">{title}</h2>
      {children}
    </section>
  )
}

function Field({ children, label }) {
  return (
    <label className="flex flex-col gap-2">
      <span className="text-sm font-semibold text-slate-400">{label}</span>
      {children}
    </label>
  )
}

function inputClass() {
  return 'min-h-10 rounded-lg border border-slate-600/40 bg-slate-950/70 px-3 text-sm text-slate-100 outline-none focus:border-amber-300/60'
}

function CapabilityList({ capabilities }) {
  return (
    <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
      {(capabilities?.items || []).map((item) => (
        <div
          className="flex min-h-16 items-center justify-between gap-3 rounded-lg border border-slate-600/20 bg-slate-900/35 px-4 py-3"
          key={item.key}
        >
          <span>
            <strong className="block text-sm text-slate-100">{item.label}</strong>
            <small className="block leading-normal text-slate-400">{item.detail}</small>
          </span>
          <span className={item.available ? 'text-emerald-300' : 'text-slate-500'}>
            <Check size={18} />
          </span>
        </div>
      ))}
    </div>
  )
}

function ResearchConfigForm({ initialData, onSaved, userId }) {
  const [serverData, setServerData] = useState(initialData)
  const [config, setConfig] = useState(() => cloneConfig(initialData.config))
  const saveMutation = useMutation({
    mutationFn: saveResearchConfig,
    onSuccess: (data) => {
      setServerData(data)
      setConfig(cloneConfig(data.config))
      onSaved?.()
    },
  })

  function setValue(path, value) {
    setConfig((current) => updatePath(current, path, value))
  }

  function toggleChannel(channel) {
    const channels = config.hermes?.channels || ['browser']
    const next = channels.includes(channel)
      ? channels.filter((item) => item !== channel)
      : [...channels, channel]
    setValue(['hermes', 'channels'], next.length ? next : ['browser'])
  }

  function updateTask(taskId, field, value) {
    const tasks = (config.hermes?.tasks || []).map((task) =>
      task.id === taskId ? { ...task, [field]: value } : task,
    )
    setValue(['hermes', 'tasks'], tasks)
  }

  function save() {
    saveMutation.mutate({
      user_id: userId,
      config,
    })
  }

  const qlib = serverData?.capabilities?.qlib
  const hermes = serverData?.capabilities?.hermes
  const agent = config.hermes?.agent || {}

  return (
    <div className="rounded-lg border border-slate-600/20 bg-slate-900/40 p-5">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="section-kicker">Settings</p>
          <h1 className="m-0 flex items-center gap-2 text-2xl font-bold leading-normal text-slate-50">
            <Settings2 size={22} />
            研究配置
          </h1>
        </div>
        <button
          className="inline-flex min-h-10 items-center gap-2 rounded-lg border border-amber-300/40 bg-amber-400/15 px-3 text-sm font-bold text-slate-50 disabled:opacity-50"
          disabled={saveMutation.isPending}
          onClick={save}
          type="button"
        >
          {saveMutation.isPending ? <Loader2 className="spin" size={16} /> : <Save size={16} />}
          保存配置
        </button>
      </div>

      <Section title="数据源">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <Field label="主数据源">
            <select
              className={inputClass()}
              onChange={(event) => setValue(['data', 'primary_source'], event.target.value)}
              value={config.data?.primary_source || 'current'}
            >
              <option value="current">当前行情服务</option>
              <option value="akshare">AKShare</option>
              <option value="openbb">OpenBB</option>
            </select>
          </Field>
          <Field label="市场区域">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['data', 'market_region'], event.target.value)}
              value={config.data?.market_region || 'cn'}
            />
          </Field>
          <Field label="基准">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['data', 'benchmark'], event.target.value)}
              value={config.data?.benchmark || '000300'}
            />
          </Field>
          <Field label="回看 K 线数">
            <input
              className={inputClass()}
              min="80"
              onChange={(event) => setValue(['data', 'lookback_bars'], Number(event.target.value))}
              type="number"
              value={config.data?.lookback_bars || 260}
            />
          </Field>
        </div>
        <Field label="固定研究池">
          <textarea
            className={`${inputClass()} min-h-24 py-3`}
            onChange={(event) => setValue(['data', 'symbols'], event.target.value)}
            placeholder="600519, 300750, 000001"
            value={Array.isArray(config.data?.symbols) ? config.data.symbols.join(', ') : config.data?.symbols || ''}
          />
        </Field>
      </Section>

      <Section title="技术指标">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <Field label="均线窗口">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'ma_windows'], event.target.value)}
              value={
                Array.isArray(config.indicators?.ma_windows)
                  ? config.indicators.ma_windows.join(', ')
                  : config.indicators?.ma_windows || ''
              }
            />
          </Field>
          <Field label="RSI 周期">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'rsi_window'], Number(event.target.value))}
              type="number"
              value={config.indicators?.rsi_window || 14}
            />
          </Field>
          <Field label="布林周期">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'boll_window'], Number(event.target.value))}
              type="number"
              value={config.indicators?.boll_window || 20}
            />
          </Field>
          <Field label="ATR 周期">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'atr_window'], Number(event.target.value))}
              type="number"
              value={config.indicators?.atr_window || 14}
            />
          </Field>
          <Field label="MACD Fast">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'macd_fast'], Number(event.target.value))}
              type="number"
              value={config.indicators?.macd_fast || 12}
            />
          </Field>
          <Field label="MACD Slow">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'macd_slow'], Number(event.target.value))}
              type="number"
              value={config.indicators?.macd_slow || 26}
            />
          </Field>
          <Field label="MACD Signal">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'macd_signal'], Number(event.target.value))}
              type="number"
              value={config.indicators?.macd_signal || 9}
            />
          </Field>
          <Field label="量能均线">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['indicators', 'volume_window'], Number(event.target.value))}
              type="number"
              value={config.indicators?.volume_window || 20}
            />
          </Field>
        </div>
      </Section>

      <Section title="回测">
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          <Field label="初始资金">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['backtest', 'initial_cash'], Number(event.target.value))}
              type="number"
              value={config.backtest?.initial_cash || 100000}
            />
          </Field>
          <Field label="手续费率">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['backtest', 'fee_rate'], Number(event.target.value))}
              step="0.0001"
              type="number"
              value={config.backtest?.fee_rate ?? 0.0003}
            />
          </Field>
          <Field label="滑点率">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['backtest', 'slippage_rate'], Number(event.target.value))}
              step="0.0001"
              type="number"
              value={config.backtest?.slippage_rate ?? 0.0005}
            />
          </Field>
          <Field label="默认策略">
            <select
              className={inputClass()}
              onChange={(event) => setValue(['backtest', 'default_strategy'], event.target.value)}
              value={config.backtest?.default_strategy || 'ma_cross'}
            >
              <option value="ma_cross">均线交叉</option>
              <option value="macd_trend">MACD 趋势</option>
              <option value="rsi_reversion">RSI 回归</option>
              <option value="boll_breakout">布林突破</option>
            </select>
          </Field>
        </div>
      </Section>

      <Section title="Hermes Agent 调度">
        <div className="mb-4 flex flex-wrap items-center gap-4">
          <label className="inline-flex items-center gap-2 text-sm text-slate-200">
            <input
              checked={Boolean(config.hermes?.enabled)}
              onChange={(event) => setValue(['hermes', 'enabled'], event.target.checked)}
              type="checkbox"
            />
            启用 NousResearch/hermes-agent
          </label>
          <span className={hermes?.available ? 'text-sm text-emerald-300' : 'text-sm text-amber-200'}>
            CLI：{hermes?.available ? '已检测' : '未检测'}
          </span>
          {CHANNELS.map((channel) => (
            <label className="inline-flex items-center gap-2 text-sm text-slate-300" key={channel.value}>
              <input
                checked={(config.hermes?.channels || []).includes(channel.value)}
                onChange={() => toggleChannel(channel.value)}
                type="checkbox"
              />
              {channel.label}
            </label>
          ))}
        </div>
        <div className="mb-4 grid gap-3 text-sm leading-normal text-slate-400 lg:grid-cols-2">
          <p className="m-0">
            仓库：
            <a
              className="text-amber-200 hover:text-amber-100"
              href={hermes?.repo_url || 'https://github.com/NousResearch/hermes-agent'}
              rel="noreferrer"
              target="_blank"
            >
              NousResearch/hermes-agent
            </a>
          </p>
          <p className="m-0">
            安装：
            <code className="break-all text-slate-200">
              {hermes?.install_command_windows || 'iex (irm https://hermes-agent.nousresearch.com/install.ps1)'}
            </code>
          </p>
        </div>
        <div className="mb-5 grid gap-4 border-t border-slate-700/50 pt-4 md:grid-cols-2">
          <Field label="智能体名称">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'name'], event.target.value)}
              value={agent.name || 'Hermes Agent'}
            />
          </Field>
          <Field label="实现来源">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'source'], event.target.value)}
              value={agent.source || 'NousResearch/hermes-agent'}
            />
          </Field>
          <Field label="仓库地址">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'repo_url'], event.target.value)}
              value={agent.repo_url || ''}
            />
          </Field>
          <Field label="文档地址">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'docs_url'], event.target.value)}
              value={agent.docs_url || ''}
            />
          </Field>
          <Field label="CLI 命令">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'cli_command'], event.target.value)}
              value={agent.cli_command || 'hermes'}
            />
          </Field>
          <Field label="默认模式">
            <select
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'default_mode'], event.target.value)}
              value={agent.default_mode || 'ask'}
            >
              <option value="ask">Ask</option>
              <option value="analyze">Analyze</option>
              <option value="watch">Watch</option>
              <option value="brief">Brief</option>
            </select>
          </Field>
          <Field label="接口类型">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'api_provider'], event.target.value)}
              value={agent.api_provider || 'OpenAI Compatible'}
            />
          </Field>
          <Field label="OpenAI 接口地址">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'api_base_url'], event.target.value)}
              value={agent.api_base_url || 'https://api.sublyx.org'}
            />
          </Field>
          <Field label="模型">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'model'], event.target.value)}
              value={agent.model || 'gpt-4o-mini'}
            />
          </Field>
          <Field label="API Key 环境变量">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'api_key_env'], event.target.value)}
              value={agent.api_key_env || 'STOCK_LOBSTER_AI_API_KEY'}
            />
          </Field>
          <Field label="初始化命令">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'setup_command'], event.target.value)}
              value={agent.setup_command || 'hermes setup --portal'}
            />
          </Field>
          <Field label="网关命令">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['hermes', 'agent', 'gateway_command'], event.target.value)}
              value={agent.gateway_command || 'hermes gateway'}
            />
          </Field>
          <label className="flex items-center gap-2 self-end text-sm text-slate-300">
            <input
              checked={Boolean(agent.use_cli_runtime)}
              onChange={(event) => setValue(['hermes', 'agent', 'use_cli_runtime'], event.target.checked)}
              type="checkbox"
            />
            启用真实 CLI runtime
          </label>
          <div className="md:col-span-2">
            <Field label="系统角色">
              <textarea
                className={`${inputClass()} min-h-24 py-3`}
                onChange={(event) => setValue(['hermes', 'agent', 'system_role'], event.target.value)}
                value={agent.system_role || ''}
              />
            </Field>
          </div>
        </div>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {(config.hermes?.tasks || []).map((task) => (
            <div className="rounded-lg border border-slate-600/20 bg-slate-950/35 p-4" key={task.id}>
              <label className="mb-3 inline-flex items-center gap-2 text-sm font-bold text-slate-100">
                <input
                  checked={Boolean(task.enabled)}
                  onChange={(event) => updateTask(task.id, 'enabled', event.target.checked)}
                  type="checkbox"
                />
                {task.name}
              </label>
              <input
                className={inputClass()}
                onChange={(event) => updateTask(task.id, 'time', event.target.value)}
                type="time"
                value={task.time || '09:00'}
              />
            </div>
          ))}
        </div>
      </Section>

      <Section title="Qlib">
        <div className="mb-4 flex flex-wrap items-center gap-4">
          <label className="inline-flex items-center gap-2 text-sm text-slate-200">
            <input
              checked={Boolean(config.qlib?.enabled)}
              onChange={(event) => setValue(['qlib', 'enabled'], event.target.checked)}
              type="checkbox"
            />
            启用 Qlib 研究配置
          </label>
          <span className="text-sm text-slate-400">
            包状态：{qlib?.available ? '可用' : '未安装'} · 数据：{qlib?.provider_exists ? '已检测' : '未检测'}
          </span>
        </div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <Field label="Provider URI">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['qlib', 'provider_uri'], event.target.value)}
              value={config.qlib?.provider_uri || ''}
            />
          </Field>
          <Field label="Region">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['qlib', 'region'], event.target.value)}
              value={config.qlib?.region || 'cn'}
            />
          </Field>
          <Field label="Market">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['qlib', 'market'], event.target.value)}
              value={config.qlib?.market || 'csi300'}
            />
          </Field>
          <Field label="Benchmark">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['qlib', 'benchmark'], event.target.value)}
              value={config.qlib?.benchmark || 'SH000300'}
            />
          </Field>
          <Field label="Experiment">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['qlib', 'experiment_name'], event.target.value)}
              value={config.qlib?.experiment_name || ''}
            />
          </Field>
          <Field label="Model">
            <input
              className={inputClass()}
              onChange={(event) => setValue(['qlib', 'model_name'], event.target.value)}
              value={config.qlib?.model_name || 'LightGBM'}
            />
          </Field>
        </div>
      </Section>

      <Section title="工具状态">
        <CapabilityList capabilities={serverData?.capabilities} />
      </Section>
    </div>
  )
}

export default function ResearchConfigPage({ userId }) {
  const configQuery = useQuery({
    queryKey: ['research-config', userId],
    queryFn: () => getResearchConfig(userId),
  })

  if (configQuery.isLoading || !configQuery.data?.config) {
    return (
      <section className="grid min-h-96 place-items-center text-slate-300">
        <span className="inline-flex items-center gap-2">
          <Loader2 className="spin" size={18} />
          正在读取配置
        </span>
      </section>
    )
  }

  return (
    <ResearchConfigForm
      initialData={configQuery.data}
      key={userId}
      onSaved={() => configQuery.refetch()}
      userId={userId}
    />
  )
}
