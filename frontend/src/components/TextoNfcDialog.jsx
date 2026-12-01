import { useState } from 'react'
import { Dialog, DialogTitle, DialogContent, DialogActions, Button, Box, Typography } from '@mui/material'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'

// Texto que se graba en la etiqueta NFC de la herramienta (diapositiva 7 de
// la propuesta). Al devolverla, la etiqueta queda "SIN ASIGNAR".
export function textoNfc(m) {
  const devuelta = m.tipo_movimiento !== 'SALIDA'
  return [
    `Herramienta: ${m.descripcion || ''}`,
    `No. económico: ${m.numero_economico || 'S/N'}`,
    `Empleado: ${devuelta ? 'SIN ASIGNAR' : (m.nombre_de_empleado || '')}`,
    `No. empleado: ${devuelta ? '-' : (m.id_numero_empleado || '')}`,
    `No. de vale: ${devuelta ? '-' : (m.numero_de_vale || '')}`,
  ].join('\n')
}

const CAPACIDAD_NTAG215 = 492 // bytes útiles para un registro de texto

// En http (sin https) el navegador no deja usar navigator.clipboard: se copia
// con el método viejo de seleccionar un texto oculto.
function copiar(texto) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(texto)
  const area = document.createElement('textarea')
  area.value = texto
  area.style.position = 'fixed'
  area.style.opacity = '0'
  document.body.appendChild(area)
  area.select()
  document.execCommand('copy')
  area.remove()
  return Promise.resolve()
}

export default function TextoNfcDialog({ open, onClose, movimiento }) {
  const [copiado, setCopiado] = useState(false)
  if (!movimiento) return null
  const texto = textoNfc(movimiento)
  const bytes = new TextEncoder().encode(texto).length

  const alCopiar = async () => {
    await copiar(texto)
    setCopiado(true)
    setTimeout(() => setCopiado(false), 2000)
  }

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="xs">
      <DialogTitle>Texto para la etiqueta NFC</DialogTitle>
      <DialogContent>
        <Box
          component="pre"
          sx={{
            m: 0, p: 2, borderRadius: 1, border: '1px solid', borderColor: 'divider',
            whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontFamily: 'inherit', fontSize: 15, userSelect: 'all',
          }}
        >
          {texto}
        </Box>
        <Typography variant="caption" color={bytes > CAPACIDAD_NTAG215 ? 'error' : 'text.secondary'} sx={{ display: 'block', mt: 1 }}>
          {bytes} de {CAPACIDAD_NTAG215} bytes de una NTAG215
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>
          En NFC Tools: Escribir → Agregar un registro → Texto → pegar → OK → Escribir, y acercar la etiqueta.
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
        <Button variant="contained" disableElevation startIcon={<ContentCopyIcon />} onClick={alCopiar}>
          {copiado ? 'Copiado' : 'Copiar texto'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
