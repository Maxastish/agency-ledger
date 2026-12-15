import { useEffect, useState } from 'react'
import { ZoomIn } from 'lucide-react'
import { SCALE_OPTIONS, applyScale, readScaleSetting, saveScaleSetting } from '../../utils/uiScale'

// Масштаб интерфейса: Авто (90% на узких экранах) / 90 / 100 / 110%.
export default function ScaleControl() {
  const [setting, setSetting] = useState(readScaleSetting)

  useEffect(() => {
    applyScale(setting)
    const onResize = () => applyScale(setting)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [setting])

  const choose = (value) => {
    saveScaleSetting(value)
    setSetting(value)
  }
  const item = (value, label) => (
    <button
      key={value}
      type="button"
      onClick={() => choose(value)}
      className={`flex-1 py-1 text-xs rounded-md transition-colors ${
        setting === value ? 'bg-gray-700 text-white' : 'text-gray-500 hover:text-gray-200'
      }`}
    >
      {label}
    </button>
  )
  return (
    <div className="px-2 pb-1" title="Масштаб интерфейса. «Авто» — 90% на узких экранах">
      <div className="flex items-center gap-2 px-3 py-1.5 text-sm text-gray-400">
        <ZoomIn size={14} />
        Масштаб
      </div>
      <div className="flex gap-1 px-1 bg-gray-800/60 rounded-lg p-1">
        {item('auto', 'Авто')}
        {SCALE_OPTIONS.map((v) => item(v, `${v}%`))}
      </div>
    </div>
  )
}
