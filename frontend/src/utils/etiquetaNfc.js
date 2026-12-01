import { Capacitor, registerPlugin } from '@capacitor/core'

// Plugin nativo propio (android/.../EtiquetaNfcPlugin.java): avisa cuando
// Android abre la app porque se acercó una etiqueta NFC con texto.
const EtiquetaNfc = registerPlugin('EtiquetaNfc')

/** Llama a `alLeer(texto)` cada vez que se escanea una etiqueta. En el
 * navegador no hay NFC: se puede simular con
 * window.dispatchEvent(new CustomEvent('etiqueta-nfc', { detail: 'texto' })). */
export function escucharEtiquetas(alLeer) {
  const web = (e) => alLeer(e.detail)
  window.addEventListener('etiqueta-nfc', web)
  let nativo = null
  if (Capacitor.isNativePlatform()) {
    nativo = EtiquetaNfc.addListener('etiqueta', (e) => alLeer(e.texto))
  }
  return () => {
    window.removeEventListener('etiqueta-nfc', web)
    nativo?.then((l) => l.remove())
  }
}

// "Clave: valor" de cada renglón (el texto que arma TextoNfcDialog). Se
// reconoce sin importar mayúsculas ni acentos, por si alguien graba la
// etiqueta a mano.
const CAMPOS = {
  herramienta: 'herramienta',
  'no economico': 'numero_economico',
  'numero economico': 'numero_economico',
  empleado: 'empleado',
  'nombre del empleado': 'empleado',
  'no empleado': 'numero_empleado',
  'numero de empleado': 'numero_empleado',
  'no de vale': 'numero_de_vale',
  'numero de vale': 'numero_de_vale',
  vale: 'numero_de_vale',
}

const sinAcentos = (s) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[.]/g, '').trim()

export function parsearEtiqueta(texto) {
  const datos = { otros: [] }
  for (const renglon of String(texto || '').split(/\r?\n/)) {
    if (!renglon.trim()) continue
    const i = renglon.indexOf(':')
    const campo = i > 0 ? CAMPOS[sinAcentos(renglon.slice(0, i))] : null
    const valor = i > 0 ? renglon.slice(i + 1).trim() : renglon.trim()
    if (campo) datos[campo] = valor
    else datos.otros.push(renglon.trim())
  }
  const sinAsignar = !datos.empleado || /sin asignar/i.test(datos.empleado)
  datos.asignada = !sinAsignar
  return datos
}
