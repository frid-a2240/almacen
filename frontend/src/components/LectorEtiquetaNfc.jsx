import { useEffect, useState } from 'react'
import { Avatar, Box, Chip, Dialog, IconButton, Stack, Typography } from '@mui/material'
import { alpha } from '@mui/material/styles'
import CloseIcon from '@mui/icons-material/Close'
import NfcIcon from '@mui/icons-material/Nfc'
import BuildOutlinedIcon from '@mui/icons-material/BuildOutlined'
import ReceiptLongOutlinedIcon from '@mui/icons-material/ReceiptLongOutlined'
import WarehouseOutlinedIcon from '@mui/icons-material/WarehouseOutlined'
import { escucharEtiquetas, parsearEtiqueta } from '../utils/etiquetaNfc.js'
import useEsMovil from '../hooks/useEsMovil.js'

function iniciales(nombre) {
  return nombre.split(/[\s,]+/).filter(Boolean).slice(0, 2).map((p) => p[0]).join('').toUpperCase()
}

function Seccion({ icono, titulo, children }) {
  return (
    <Box sx={{ p: 2, borderRadius: 2, border: '1px solid', borderColor: 'divider', bgcolor: 'background.paper' }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: 1.5, color: 'text.secondary' }}>
        {icono}
        <Typography variant="caption" sx={{ textTransform: 'uppercase', letterSpacing: 0.8, fontWeight: 600 }}>
          {titulo}
        </Typography>
      </Stack>
      {children}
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
  const esMovil = useEsMovil()

  useEffect(() => escucharEtiquetas(setTexto), [])

  if (!texto) return null
  const d = parsearEtiqueta(texto)

  return (
    <Dialog open fullScreen={esMovil} fullWidth maxWidth="xs" onClose={() => setTexto(null)}>
      <Box
        sx={{
          position: 'relative', px: 3, pt: 3, pb: 4, color: 'primary.contrastText',
          background: (t) => `linear-gradient(135deg, ${t.palette.primary.dark || t.palette.primary.main}, ${t.palette.primary.main})`,
        }}
      >
        <IconButton onClick={() => setTexto(null)} sx={{ position: 'absolute', top: 8, right: 8, zIndex: 1, color: 'inherit' }}>
          <CloseIcon />
        </IconButton>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', opacity: 0.85, mb: 2 }}>
          <NfcIcon fontSize="small" />
          <Typography variant="caption" sx={{ textTransform: 'uppercase', letterSpacing: 1, fontWeight: 600 }}>
            Etiqueta de herramienta
          </Typography>
        </Stack>
        <Typography variant="h5" fontWeight={800} sx={{ lineHeight: 1.25, pr: 4 }}>
          {d.herramienta || 'Herramienta'}
        </Typography>
        <Stack direction="row" spacing={1} sx={{ mt: 2, flexWrap: 'wrap', gap: 1 }}>
          {d.numero_economico && (
            <Chip
              label={d.numero_economico}
              sx={{
                bgcolor: (t) => alpha(t.palette.common.white, 0.18), color: 'inherit',
                fontWeight: 800, fontSize: 16, letterSpacing: 0.5, height: 34,
              }}
            />
          )}
          <Chip
            label={d.asignada ? 'ASIGNADA' : 'EN ALMACÉN'}
            sx={{ bgcolor: 'background.paper', color: d.asignada ? 'primary.main' : 'success.main', fontWeight: 800, height: 34 }}
          />
        </Stack>
      </Box>

      <Stack spacing={2} sx={{ p: 2.5, mt: -2, bgcolor: 'background.default', borderRadius: '16px 16px 0 0', flexGrow: 1 }}>
        {d.asignada ? (
          <Seccion icono={<BuildOutlinedIcon fontSize="small" />} titulo="Responsable">
            <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
              <Avatar sx={{ width: 52, height: 52, bgcolor: 'primary.main', fontWeight: 700 }}>{iniciales(d.empleado)}</Avatar>
              <Box sx={{ minWidth: 0 }}>
                <Typography fontWeight={700} fontSize={17} sx={{ wordBreak: 'break-word' }}>{d.empleado}</Typography>
                {d.numero_empleado && d.numero_empleado !== '-' && (
                  <Typography color="text.secondary">No. empleado {d.numero_empleado}</Typography>
                )}
              </Box>
            </Stack>
          </Seccion>
        ) : (
          <Seccion icono={<WarehouseOutlinedIcon fontSize="small" />} titulo="Responsable">
            <Typography fontWeight={700} fontSize={17}>Sin asignar</Typography>
            <Typography color="text.secondary">La herramienta está en el almacén.</Typography>
          </Seccion>
        )}

        {d.numero_de_vale && d.numero_de_vale !== '-' && (
          <Seccion icono={<ReceiptLongOutlinedIcon fontSize="small" />} titulo="Vale de resguardo">
            <Typography fontWeight={800} fontSize={22}>No. {d.numero_de_vale}</Typography>
          </Seccion>
        )}

        {!!d.otros.length && (
          <Seccion icono={<NfcIcon fontSize="small" />} titulo="Otros datos">
            {d.otros.map((o, i) => <Typography key={i} sx={{ wordBreak: 'break-word' }}>{o}</Typography>)}
          </Seccion>
        )}

        <Typography variant="caption" color="text.secondary" sx={{ textAlign: 'center', pt: 1 }}>
          Datos grabados en la etiqueta. El registro completo está en TOOL ID.
        </Typography>
      </Stack>
    </Dialog>
  )
}
