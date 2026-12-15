import { ArrowUp, ArrowDown } from 'lucide-react'

export default function SortableTh({ label, sortKey, currentKey, currentDir, onSort, className = '', align = 'left' }) {
  const active = sortKey === currentKey
  return (
    <th
      onClick={() => onSort(sortKey)}
      className={`px-4 py-3 font-medium cursor-pointer select-none hover:text-gray-300 transition-colors ${className}`}
    >
      <span className={`inline-flex items-center gap-1 ${align === 'right' ? 'flex-row-reverse' : ''}`}>
        {label}
        {active && (currentDir === 'asc' ? <ArrowUp size={11} /> : <ArrowDown size={11} />)}
      </span>
    </th>
  )
}
