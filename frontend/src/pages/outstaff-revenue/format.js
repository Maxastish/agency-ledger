export function fmt(n) {
  if (n === null || n === undefined) return '—'
  return Number(n).toLocaleString('ru-RU', { maximumFractionDigits: 2 })
}

// маржинальность в источнике хранится долей (0.5 = 50%), не готовым процентом
export function fmtPct(n) {
  if (n === null || n === undefined) return '—'
  return `${fmt(Number(n) * 100)}%`
}

// Пояснение к ячейке с ошибкой в Google-таблице — что это значит и что с этим
// делать. Значение в приложении при этом остаётся пустым (не подменяется).
export function describeWarning(w) {
  const raw = String(w.raw_value ?? '')
  let reason
  if (raw.startsWith('#REF!')) {
    reason = raw.includes('desktop web browser')
      ? 'в таблице бухгалтера не подключена связь с другим файлом (IMPORTRANGE) — нужно открыть таблицу и нажать «Разрешить доступ»'
      : 'в таблице бухгалтера формула ссылается на удалённую или недоступную ячейку/файл'
  } else if (raw.startsWith('#DIV/0!')) {
    reason = 'в таблице бухгалтера деление на ноль (например, маржинальность при нулевом доходе)'
  } else if (raw.startsWith('#N/A')) {
    reason = 'в таблице бухгалтера формула не нашла нужное значение'
  } else {
    reason = `в таблице бухгалтера ячейка содержит «${raw}» вместо числа`
  }
  return `${w.column}: ${reason}`
}

const normTabName = (s) => String(s ?? '').toLowerCase().replace(/ё/g, 'е').replace(/[^a-z0-9а-я]/g, '')

// Клиенты, чья вкладка названа иначе, чем клиент в данных (другая раскладка,
// сокращение) — автоматически такое не угадать, поэтому явно. Ключ и значение
// сравниваются так же, как имена вкладок (регистр/пробелы/дефисы не важны).
const CLIENT_TAB_ALIASES = {
  'Вега': 'Vega', // вкладка латиницей
  'Зелёный Город': 'ЗГ', // вкладка по инициалам
}

// Вкладка клиента в таблице «Бюджет Аутсорса»: явное соответствие из
// CLIENT_TAB_ALIASES, иначе точное совпадение имени без учёта регистра/пробелов/
// дефисов, иначе — единственная вкладка, в имени которой содержится имя клиента
// (или наоборот; только для имён от 4 символов — короткие совпадают случайно).
// Неоднозначное совпадение ссылкой не считается — лучше открыть файл целиком,
// чем не ту вкладку.
export function findClientTab(tabs, clientName) {
  const target = normTabName(clientName)
  if (!target || !tabs?.length) return null
  const aliasKey = Object.keys(CLIENT_TAB_ALIASES).find((k) => normTabName(k) === target)
  if (aliasKey) {
    const alias = normTabName(CLIENT_TAB_ALIASES[aliasKey])
    return tabs.find((t) => normTabName(t.title) === alias) ?? null
  }
  const exact = tabs.filter((t) => normTabName(t.title) === target)
  if (exact.length === 1) return exact[0]
  if (exact.length > 1) return null
  const partial = tabs.filter((t) => {
    const n = normTabName(t.title)
    return n.length >= 4 && target.length >= 4 && (n.includes(target) || target.includes(n))
  })
  return partial.length === 1 ? partial[0] : null
}
