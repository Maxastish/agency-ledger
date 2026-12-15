import { useMemo, useState } from 'react'

// Сортировка по клику на заголовок колонки — переиспользуется на всех
// страницах со таблицами. accessors — необязательная карта
// {columnKey: (row) => sortable_value} для колонок, где значение не лежит
// прямо в row[key] (например, ФИО сотрудника через employee_id).
export function useSort(data, accessors = {}) {
  const [sortKey, setSortKey] = useState(null)
  const [sortDir, setSortDir] = useState('asc')

  const sorted = useMemo(() => {
    if (!sortKey || !data) return data
    const getValue = accessors[sortKey] || ((row) => row[sortKey])
    return [...data].sort((a, b) => {
      let av = getValue(a)
      let bv = getValue(b)
      if (av === null || av === undefined) av = ''
      if (bv === null || bv === undefined) bv = ''
      if (typeof av === 'string') av = av.toLowerCase()
      if (typeof bv === 'string') bv = bv.toLowerCase()
      if (av < bv) return sortDir === 'asc' ? -1 : 1
      if (av > bv) return sortDir === 'asc' ? 1 : -1
      return 0
    })
  }, [data, sortKey, sortDir, accessors])

  const toggleSort = (key) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortKey(key)
      setSortDir('asc')
    }
  }

  return { sorted, sortKey, sortDir, toggleSort }
}
