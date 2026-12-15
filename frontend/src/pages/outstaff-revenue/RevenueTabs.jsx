import { NavLink } from 'react-router-dom'
import { BarChart3, Building2, Coins, Receipt, Users } from 'lucide-react'

// Подвкладки раздела «Выручка» — общие для страниц выручки и счетов.
export const REVENUE_TABS = [
  { key: 'specialists', label: 'Аутстафф', to: '/revenue/outstaff', icon: Users },
  { key: 'clients', label: 'Аутсорс', to: '/revenue/outsource', icon: Building2 },
  { key: 'company', label: 'P&L компании', to: '/revenue/company-pnl', icon: BarChart3 },
  { key: 'invoices', label: 'Счета', to: '/revenue/invoices', icon: Receipt },
  { key: 'rates', label: 'Ставки', to: '/revenue/rates', icon: Coins },
]

export default function RevenueTabs() {
  return (
    <div className="inline-flex p-1 bg-gray-900 border border-gray-800 rounded-xl">
      {REVENUE_TABS.map(({ key, label, to, icon: Icon }) => (
        <NavLink
          key={key}
          to={to}
          className={({ isActive }) =>
            `flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-sm transition-colors ${
              isActive ? 'bg-blue-600 text-white shadow' : 'text-gray-400 hover:text-gray-200'
            }`
          }
        >
          <Icon size={14} />
          {label}
        </NavLink>
      ))}
    </div>
  )
}
