import { useEffect, useState } from 'react'

// Фильтры страниц запоминаются в браузере (localStorage) и возвращаются при следующем заходе.
// Хранилище может быть недоступно (приватный режим, запрет) — тогда работаем как обычное состояние.

const PREFIX = 'finance.filters.'

export function readStored(key, initial, storage = globalThis.localStorage) {
  try {
    const raw = storage?.getItem(PREFIX + key)
    if (raw === null || raw === undefined) return initial
    const value = JSON.parse(raw)
    // тип сохранённого должен совпадать с типом значения по умолчанию, иначе игнорируем (формат поменялся)
    if (initial !== null && typeof value !== typeof initial) return initial
    return value
  } catch {
    return initial
  }
}

export function writeStored(key, value, storage = globalThis.localStorage) {
  try {
    storage?.setItem(PREFIX + key, JSON.stringify(value))
  } catch {
    // хранилище недоступно — ничего страшного
  }
}

export function clearStored(key, storage = globalThis.localStorage) {
  try {
    storage?.removeItem(PREFIX + key)
  } catch {
    // ignore
  }
}

export function usePersistedState(key, initial) {
  const [value, setValue] = useState(() => readStored(key, initial))
  useEffect(() => {
    writeStored(key, value)
  }, [key, value])
  return [value, setValue]
}
