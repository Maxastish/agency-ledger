// Масштаб интерфейса: меняем размер шрифта страницы — всё в rem (Tailwind) масштабируется целиком.
// Настройка: 'auto' (на узких экранах 90%) или 90 / 100 / 110. Хранится в браузере.

export const SCALE_OPTIONS = [90, 100, 110]
export const NARROW_WIDTH = 1400
const KEY = 'finance.ui.scale'

export function resolveScale(setting, width) {
  if (SCALE_OPTIONS.includes(setting)) return setting
  return width < NARROW_WIDTH ? 90 : 100
}

export function readScaleSetting(storage = globalThis.localStorage) {
  try {
    const value = JSON.parse(storage?.getItem(KEY))
    return SCALE_OPTIONS.includes(value) ? value : 'auto'
  } catch {
    return 'auto'
  }
}

export function saveScaleSetting(setting, storage = globalThis.localStorage) {
  try {
    if (setting === 'auto') storage?.removeItem(KEY)
    else storage?.setItem(KEY, JSON.stringify(setting))
  } catch {
    // хранилище недоступно — масштаб просто не запомнится
  }
}

export function applyScale(setting = readScaleSetting(), width = globalThis.innerWidth) {
  const percent = resolveScale(setting, width)
  globalThis.document.documentElement.style.fontSize = `${(16 * percent) / 100}px`
  return percent
}
