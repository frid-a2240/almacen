import { useEffect, useState } from 'react'
import { Box, TextField } from '@mui/material'
import WarningAmberIcon from '@mui/icons-material/WarningAmber'
import { verificarNumeroEconomico } from '../api/productos.js'

// Campo "Número económico" que, al dejar de escribir, revisa si ese número
// ya es de otra herramienta (o ya está prestado) y lo avisa debajo. Solo es
// un aviso: se puede guardar de todos modos.
export default function CampoNumeroEconomico({
  value, onChange, sku = '', enVale = false, excluirRowId, revisar = true, helperText, ...props
}) {
  const [aviso, setAviso] = useState('')

  useEffect(() => {
    setAviso('')
    if (!revisar || !value?.trim()) return undefined
    let vigente = true
    const espera = setTimeout(() => {
      verificarNumeroEconomico({ numero: value, sku, en_vale: enVale, excluir_row_id: excluirRowId })
        .then((r) => { if (vigente) setAviso(r.mensaje || '') })
        .catch(() => {})
    }, 600)
    return () => { vigente = false; clearTimeout(espera) }
  }, [value, sku, enVale, excluirRowId, revisar])

  return (
    <TextField
      label="Número económico" fullWidth {...props}
      value={value}
      onChange={onChange}
      color={aviso ? 'warning' : undefined}
      focused={aviso ? true : undefined}
      helperText={aviso ? (
        <Box component="span" sx={{ color: 'warning.main', display: 'flex', gap: 0.5, alignItems: 'flex-start' }}>
          <WarningAmberIcon sx={{ fontSize: 16, mt: '1px' }} />
          <span>{aviso} Puedes guardar de todos modos.</span>
        </Box>
      ) : helperText}
    />
  )
}
