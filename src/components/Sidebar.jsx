import { BellRing, Plus, Search, Trash2 } from 'lucide-react'

const assetBase = import.meta.env.BASE_URL

export default function Sidebar({
  alerts,
  currentSymbol,
  onAddAlert,
  onDeleteAlert,
  onPickStock,
  onRemoveWatch,
  onSearch,
  searchResults,
  setSearchText,
  searchText,
  watchlist,
}) {
  return (
    <aside className="sidebar">
      <div className="brand-block">
        <div className="brand-mark" aria-hidden="true">
          <img src={`${assetBase}jinbao-ingot-mark.png`} alt="" />
        </div>
        <div>
          <strong>进宝股票工作台</strong>
          <span>智能盯盘 · 自选交易</span>
        </div>
      </div>

      <form className="search-box" onSubmit={onSearch}>
        <Search size={18} />
        <input
          value={searchText}
          onChange={(event) => setSearchText(event.target.value)}
          placeholder="输入代码或名称"
          aria-label="搜索股票"
        />
        <button type="submit">搜索</button>
      </form>

      {searchResults.length > 0 && (
        <div className="search-results">
          {searchResults.map((stock) => (
            <button key={stock.symbol} type="button" onClick={() => onPickStock(stock.symbol)}>
              <span>{stock.name}</span>
              <small>{stock.symbol}</small>
            </button>
          ))}
        </div>
      )}

      <section className="side-section">
        <div className="side-title">
          <span>自选股</span>
          <small>{watchlist.length}</small>
        </div>
        <div className="watch-list">
          {watchlist.map((stock) => (
            <button
              className={stock.symbol === currentSymbol ? 'watch-item active' : 'watch-item'}
              key={stock.symbol}
              type="button"
              onClick={() => onPickStock(stock.symbol)}
            >
              <span>
                <strong>{stock.name}</strong>
                <small>{stock.symbol}</small>
              </span>
              <em className={stock.change_percent >= 0 ? 'up' : 'down'}>
                {Number.isFinite(stock.change_percent)
                  ? `${stock.change_percent >= 0 ? '+' : ''}${stock.change_percent.toFixed(2)}%`
                  : '暂无'}
              </em>
              <Trash2
                aria-label="移除自选股"
                size={16}
                onClick={(event) => {
                  event.stopPropagation()
                  onRemoveWatch(stock.symbol)
                }}
              />
            </button>
          ))}
        </div>
      </section>

      <section className="side-section">
        <div className="side-title">
          <span>盯盘规则</span>
          <button className="icon-action" type="button" onClick={onAddAlert} aria-label="新增盯盘">
            <Plus size={16} />
          </button>
        </div>
        <div className="alert-list">
          {alerts.length === 0 && <p className="empty-copy">暂无规则，先为当前股票添加一个价格提醒。</p>}
          {alerts.map((alert) => (
            <div className="alert-item" key={alert.id}>
              <BellRing size={16} />
              <span>
                <strong>{alert.symbol}</strong>
                <small>
                  {alert.metric_label} {alert.condition_label} {alert.threshold}
                </small>
                {alert.channels?.length > 0 && <small>{alert.channels.join(' / ')}</small>}
              </span>
              <button type="button" onClick={() => onDeleteAlert(alert.id)} aria-label="删除盯盘">
                <Trash2 size={15} />
              </button>
            </div>
          ))}
        </div>
      </section>
    </aside>
  )
}
