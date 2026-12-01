import { useState } from 'react'
import { Alert, Dialog, DialogTitle, DialogContent, DialogActions, Button, Box, Typography } from '@mui/material'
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

// En http (sin https, como en el servidor) el navegador no deja usar
// navigator.clipboard: se copia con el método viejo de seleccionar un texto.
// El texto oculto va DENTRO del diálogo: si se pone fuera, el diálogo le
// quita el foco y en el celular no se copia nada. Regresa si sí se copió.
async function copiar(texto, contenedor) {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(texto)
      return true
    } catch {
      // sigue con el método viejo
    }
  }
  const area = document.createElement('textarea')
  area.value = texto
  area.setAttribute('readonly', '') // que no abra el teclado en el celular
  area.style.position = 'fixed'
  area.style.top = '0'
  area.style.opacity = '0'
  contenedor.appendChild(area)
  area.focus()
  area.select()
  area.setSelectionRange(0, texto.length)
  let ok = false
  try {
    ok = document.execCommand('copy')
  } catch {
    ok = false
  }
  area.remove()
  return ok
}

export default function TextoNfcDialog({ open, onClose, movimiento }) {
  const [estado, setEstado] = useState('') // '' | 'copiado' | 'fallo'
  if (!movimiento) return null
  const texto = textoNfc(movimiento)
  const bytes = new TextEncoder().encode(texto).length

  const alCopiar = async (e) => {
    const ok = await copiar(texto, e.currentTarget.closest('[role=dialog]') || document.body)
    setEstado(ok ? 'copiado' : 'fallo')
    if (ok) setTimeout(() => setEstado(''), 2000)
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
        {estado === 'fallo' && (
          <Alert severity="warning" sx={{ mt: 2 }}>
            No se pudo copiar solo. Mantén presionado el texto del cuadro y elige Copiar.
          </Alert>
        )}
        <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>
          En NFC Tools: Escribir → Agregar un registro → Texto → pegar → OK → Escribir, y acercar la etiqueta.
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cerrar</Button>
        <Button variant="contained" disableElevation startIcon={<ContentCopyIcon />} onClick={alCopiar}>
          {estado === 'copiado' ? 'Copiado' : 'Copiar texto'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
