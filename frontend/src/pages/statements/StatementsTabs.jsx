import { NavLink } from 'react-router-dom'
import { Banknote, Clock } from 'lucide-react'

// Виды ведомостей: на выплату (суммы) и часов (Jira).
export default function StatementsTabs() {
  const tabs = [
    ['/statements', 'На выплату', Banknote, true],
    ['/statements/hours', 'Часы', Clock, false],
  ]
  return (
    <div className="inline-flex p-1 bg-gray-900 border border-gray-800 rounded-xl">
      {tabs.map(([to, label, Icon, end]) => (
        <NavLink
          key={to}
          to={to}
          end={end}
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
