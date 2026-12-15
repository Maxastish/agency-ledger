import { describe, expect, it } from 'vitest'
import { readScaleSetting, resolveScale, saveScaleSetting } from './uiScale'

const memory = () => {
  const data = {}
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = v }, removeItem: (k) => { delete data[k] } }
}

describe('uiScale', () => {
  it('авто: на узком экране 90%, на широком 100%', () => {
    expect(resolveScale('auto', 1235)).toBe(90)
    expect(resolveScale('auto', 1920)).toBe(100)
  })
  it('явный выбор главнее ширины', () => {
    expect(resolveScale(110, 1000)).toBe(110)
    expect(resolveScale(100, 1000)).toBe(100)
  })
  it('сохраняется и читается; чужое значение — авто', () => {
    const s = memory()
    expect(readScaleSetting(s)).toBe('auto')
    saveScaleSetting(110, s)
    expect(readScaleSetting(s)).toBe(110)
    saveScaleSetting('auto', s)
    expect(readScaleSetting(s)).toBe('auto')
    s.setItem('finance.ui.scale', '"x"')
    expect(readScaleSetting(s)).toBe('auto')
  })
})
