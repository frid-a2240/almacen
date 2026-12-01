import { Fragment, useEffect, useState } from 'react'
import { Box, Dialog, IconButton, Stack, Typography } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import NfcIcon from '@mui/icons-material/Nfc'
import { escucharEtiquetas, parsearEtiqueta } from '../utils/etiquetaNfc.js'
import { situacionHerramienta } from '../api/movimientos.js'
import { useAuth } from '../context/AuthContext.jsx'
import { formatoFecha } from '../utils/formatters.js'
import useEsMovil from '../hooks/useEsMovil.js'

// Colores fijos (no dependen del tema claro/oscuro de la app): la tarjeta
// siempre se ve igual y con buen contraste, como en la presentación.
// La letra de la app (Mont) solo trae un grosor: aquí se usa la del sistema
// (Roboto en Android) para que los títulos salgan en negritas.
const FUENTE = 'Roboto, "Segoe UI", Arial, sans-serif'

const C = {
  fondo: 'linear-gradient(160deg, #0B1F3A 0%, #12406E 100%)',
  tarjeta: '#FFFFFF',
  titulo: '#0B5CAB',
  numero: '#0B5CAB',
  numeroFondo: '#E3EEFA',
  valor: '#14213D',
  linea: '#E6EAF0',
  asignada: { fondo: '#DCFCE7', texto: '#166534' },
  almacen: { fondo: '#FEF3C7', texto: '#92400E' },
  baja: { fondo: '#FEE2E2', texto: '#991B1B' },
  aviso: { fondo: '#FFF7ED', borde: '#FDBA74', texto: '#9A3412' },
  ok: '#BBF7D0',
}

const simple = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toUpperCase().replace(/[^A-Z0-9]/g, '')

/** ¿Lo grabado en la etiqueta ya no coincide con lo que dice el sistema hoy? */
function desactualizada(d, hoy) {
  if (hoy.estado === 'BAJA') return true
  if (hoy.estado !== 'ASIGNADA') return d.asignada
  if (!d.asignada) return true
  if (d.numero_empleado && d.numero_empleado !== '-') {
    if (simple(d.numero_empleado) !== simple(hoy.empleado_id)) return true
  } else if (simple(d.empleado) !== simple(hoy.empleado_nombre)) return true
  return !!(d.numero_de_vale && d.numero_de_vale !== '-' && hoy.numero_de_vale
    && simple(d.numero_de_vale) !== simple(hoy.numero_de_vale))
}

function HoyEnSistema({ d, consulta }) {
  const nota = (texto) => (
    <Typography sx={{ fontFamily: FUENTE, textAlign: 'center', fontSize: 13, opacity: 0.85, mt: 2.5, px: 1 }}>{texto}</Typography>
  )
  if (consulta.estado === 'sinsesion') return nota('Inicia sesión en TOOL ID (con el Wi-Fi de la empresa) para ver quién la tiene hoy.')
  if (consulta.estado === 'sinred') return nota('Sin conexión al sistema: se muestran solo los datos grabados en la etiqueta.')
  if (consulta.estado === 'cargando') return nota('Consultando quién la tiene hoy…')
  if (consulta.estado !== 'ok') return null
  const hoy = consulta.datos
  if (!hoy.encontrada) return nota('Este número económico no aparece en los vales del sistema.')
  const color = hoy.estado === 'ASIGNADA' ? C.asignada : hoy.estado === 'BAJA' ? C.baja : C.almacen
  const vieja = desactualizada(d, hoy)
  return (
    <Box sx={{ mt: 2.5, bgcolor: C.tarjeta, borderRadius: 4, p: 2.5, textAlign: 'center', boxShadow: '0 12px 32px rgba(0, 0, 0, 0.35)' }}>
      <Typography sx={{ fontFamily: FUENTE, color: C.titulo, fontWeight: 700, fontSize: 13, letterSpacing: 1.2, textTransform: 'uppercase' }}>
        Hoy en el sistema
      </Typography>
      <Box sx={{ display: 'inline-block', mt: 1, px: 2, py: 0.5, borderRadius: 999, bgcolor: color.fondo, color: color.texto, fontWeight: 700, fontSize: 13, letterSpacing: 0.8 }}>
        {hoy.estado}
      </Box>
      {hoy.estado === 'ASIGNADA' && (
        <>
          <Typography sx={{ fontFamily: FUENTE, color: C.valor, fontSize: 19, fontWeight: 700, mt: 1.5, wordBreak: 'break-word' }}>
            {hoy.empleado_nombre}
          </Typography>
          <Typography sx={{ fontFamily: FUENTE, color: '#475569', fontSize: 15, mt: 0.5 }}>
            No. empleado {hoy.empleado_id} · Vale {hoy.numero_de_vale || 's/n'}
            {hoy.fecha ? ` · desde ${formatoFecha(hoy.fecha)}` : ''}
          </Typography>
        </>
      )}
      {hoy.estado === 'EN ALMACÉN' && (
        <Typography sx={{ fontFamily: FUENTE, color: C.valor, fontSize: 17, mt: 1.5 }}>En el almacén, sin asignar</Typography>
      )}
      {hoy.estado === 'BAJA' && (
        <Typography sx={{ fontFamily: FUENTE, color: C.valor, fontSize: 17, mt: 1.5 }}>
          Dada de baja{hoy.baja_folio ? ` (folio ${hoy.baja_folio})` : ''}
        </Typography>
      )}
      {vieja ? (
        <Box sx={{ mt: 2, p: 1.5, borderRadius: 2, bgcolor: C.aviso.fondo, border: '1px solid', borderColor: C.aviso.borde }}>
          <Typography sx={{ fontFamily: FUENTE, color: C.aviso.texto, fontWeight: 700, fontSize: 14 }}>
            ⚠ La etiqueta está desactualizada
          </Typography>
          <Typography sx={{ fontFamily: FUENTE, color: C.aviso.texto, fontSize: 13, mt: 0.5 }}>
            Vuelve a grabarla con el texto del vale vigente.
          </Typography>
        </Box>
      ) : (
        <Typography sx={{ fontFamily: FUENTE, color: C.asignada.texto, fontSize: 13, fontWeight: 600, mt: 1.5 }}>
          ✓ La etiqueta coincide con el sistema
        </Typography>
      )}
    </Box>
  )
}

function Campo({ n, titulo, valor }) {
  return (
    <Box sx={{ textAlign: 'center', py: 1.75 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: 'center', mb: 0.5 }}>
        <Box
          sx={{
            width: 24, height: 24, borderRadius: '50%', bgcolor: C.numeroFondo, color: C.numero,
            fontSize: 13, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
          }}
        >
          {n}
        </Box>
        <Typography sx={{ fontFamily: FUENTE, color: C.titulo, fontWeight: 700, fontSize: 16 }}>{titulo}</Typography>
      </Stack>
      <Typography sx={{ fontFamily: FUENTE, color: C.valor, fontSize: 19, fontWeight: 500, lineHeight: 1.35, wordBreak: 'break-word' }}>
        {valor || '—'}
      </Typography>
    </Box>
  )
}

/**
 * Tarjeta que aparece al acercar el celular a la etiqueta NFC de una
 * herramienta (Android abre la app con el texto de la etiqueta). No depende
 * de la sesión ni de la red: muestra lo que trae grabado la etiqueta.
 */
export default function LectorEtiquetaNfc() {
  const [texto, setTexto] = useState(null)
  const [consulta, setConsulta] = useState({ estado: '' })
  const { usuario } = useAuth()
  const esMovil = useEsMovil()

  useEffect(() => escucharEtiquetas(setTexto), [])

  // Con sesión y red, se pregunta al sistema quién la tiene HOY: la etiqueta
  // guarda lo que se grabó en su momento y puede estar desactualizada.
  useEffect(() => {
    if (!texto) return undefined
    const { numero_economico: numero, herramienta } = parsearEtiqueta(texto)
    if (!numero || !simple(numero) || /^(S\/?N|N\/?A)$/i.test(numero.trim())) { setConsulta({ estado: '' }); return undefined }
    if (!usuario) { setConsulta({ estado: 'sinsesion' }); return undefined }
    let vigente = true
    setConsulta({ estado: 'cargando' })
    situacionHerramienta(numero, herramienta)
      .then((datos) => { if (vigente) setConsulta({ estado: 'ok', datos }) })
      .catch(() => { if (vigente) setConsulta({ estado: 'sinred' }) })
    return () => { vigente = false }
  }, [texto, usuario])

  if (!texto) return null
  const d = parsearEtiqueta(texto)
  const estado = d.asignada ? C.asignada : C.almacen
  const limpio = (v) => (v && v !== '-' ? v : null)

  const campos = [
    ['Herramienta', d.herramienta],
    ['Número económico', d.numero_economico],
    ['Nombre del empleado', d.asignada ? d.empleado : 'Sin asignar'],
    ['Número de empleado', limpio(d.numero_empleado)],
    ['Número de vale', limpio(d.numero_de_vale)],
  ]

  return (
    <Dialog
      open fullScreen={esMovil} fullWidth maxWidth="xs" onClose={() => setTexto(null)}
      slotProps={{ paper: { sx: { background: C.fondo, color: '#FFFFFF', fontFamily: FUENTE } } }}
    >
      <Box sx={{ position: 'relative', px: 2.5, pt: 2.5, pb: 3, minHeight: '100%', boxSizing: 'border-box' }}>
        <IconButton
          onClick={() => setTexto(null)} aria-label="Cerrar"
          sx={{ position: 'absolute', top: 10, right: 10, zIndex: 1, color: '#FFFFFF' }}
        >
          <CloseIcon />
        </IconButton>

        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', justifyContent: 'center', mb: 2.5, mt: 0.5, opacity: 0.9 }}>
          <NfcIcon fontSize="small" />
          <Typography sx={{ fontFamily: FUENTE, fontSize: 13, letterSpacing: 1.5, textTransform: 'uppercase', fontWeight: 600 }}>
            Etiqueta de herramienta
          </Typography>
        </Stack>

        <Box
          sx={{
            bgcolor: C.tarjeta, borderRadius: 4, px: 2.5, py: 1,
            boxShadow: '0 12px 32px rgba(0, 0, 0, 0.35)',
          }}
        >
          {campos.map(([titulo, valor], i) => (
            <Fragment key={titulo}>
              {i > 0 && <Box sx={{ height: '1px', bgcolor: C.linea }} />}
              <Campo n={i + 1} titulo={titulo} valor={valor} />
            </Fragment>
          ))}
          {d.otros.map((o, i) => (
            <Fragment key={`otro-${i}`}>
              <Box sx={{ height: '1px', bgcolor: C.linea }} />
              <Typography sx={{ fontFamily: FUENTE, color: C.valor, textAlign: 'center', py: 1.5, wordBreak: 'break-word' }}>{o}</Typography>
            </Fragment>
          ))}
        </Box>

        <HoyEnSistema d={d} consulta={consulta} />

        {consulta.estado !== 'ok' && (
        <Box sx={{ display: 'flex', justifyContent: 'center', mt: 2.5 }}>
          <Box
            sx={{
              px: 2.5, py: 0.75, borderRadius: 999, bgcolor: estado.fondo, color: estado.texto,
              fontWeight: 700, fontSize: 14, letterSpacing: 0.8,
            }}
          >
            {d.asignada ? 'ASIGNADA' : 'EN ALMACÉN'}
          </Box>
        </Box>
        )}

        <Typography sx={{ fontFamily: FUENTE, textAlign: 'center', fontSize: 12, opacity: 0.7, mt: 2 }}>
          Datos grabados en la etiqueta · TOOL ID
        </Typography>
      </Box>
    </Dialog>
  )
}
