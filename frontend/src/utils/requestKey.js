export function requestKey () {
  // getRandomValues also works on installations served over plain HTTP.
  const key = typeof crypto.randomUUID === 'function' ? crypto.randomUUID()
    : Array.from(crypto.getRandomValues(new Uint32Array(4)), value => value.toString(16).padStart(8, '0')).join('')
  return 'web-' + key
}
