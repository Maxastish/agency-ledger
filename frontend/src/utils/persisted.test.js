import { describe, expect, it } from 'vitest'
import { clearStored, readStored, writeStored } from './persisted'

function fakeStorage(initial = {}) {
  const data = { ...initial }
  return {
    getItem: (k) => (k in data ? data[k] : null),
    setItem: (k, v) => {
      data[k] = String(v)
    },
    removeItem: (k) => {
      delete data[k]
    },
    data,
  }
}

describe('persisted filters', () => {
  it('возвращает значение по умолчанию, пока ничего не сохранено', () => {
    expect(readStored('page.search', '', fakeStorage())).toBe('')
  })
  it('сохраняет и читает строки, булевы и числа', () => {
    const s = fakeStorage()
    writeStored('a', 'Иван', s)
    writeStored('b', true, s)
    writeStored('c', 2026, s)
    expect(readStored('a', '', s)).toBe('Иван')
    expect(readStored('b', false, s)).toBe(true)
    expect(readStored('c', 0, s)).toBe(2026)
  })
  it('значение другого типа или битый JSON игнорируются', () => {
    const s = fakeStorage({ 'finance.filters.x': '"строка"', 'finance.filters.y': '{не json' })
    expect(readStored('x', 5, s)).toBe(5)
    expect(readStored('y', 'all', s)).toBe('all')
  })
  it('недоступное хранилище не ломает страницу', () => {
    const broken = {
      getItem: () => {
        throw new Error('denied')
      },
      setItem: () => {
        throw new Error('denied')
      },
    }
    expect(readStored('z', 'all', broken)).toBe('all')
    expect(() => writeStored('z', 'v', broken)).not.toThrow()
    expect(readStored('z', 'all', undefined)).toBe('all')
  })
  it('clearStored убирает сохранённое', () => {
    const s = fakeStorage()
    writeStored('k', 'v', s)
    clearStored('k', s)
    expect(readStored('k', 'def', s)).toBe('def')
  })
})
