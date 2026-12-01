import { useState } from 'react'
import { Box, Typography, IconButton, Stack, Tooltip } from '@mui/material'
import HomeOutlinedIcon from '@mui/icons-material/HomeOutlined'
import HowToRegOutlinedIcon from '@mui/icons-material/HowToRegOutlined'
import BuildOutlinedIcon from '@mui/icons-material/BuildOutlined'
import SwapHorizOutlinedIcon from '@mui/icons-material/SwapHorizOutlined'
import NfcOutlinedIcon from '@mui/icons-material/NfcOutlined'
import { useNavigate } from 'react-router-dom'
import DetailPanel from './DetailPanel.jsx'
import RelatedTable from './RelatedTable.jsx'
import Thumbnail from './Thumbnail.jsx'
import TextoNfcDialog from './TextoNfcDialog.jsx'
import { formatoFecha, formatoFechaHora, formatoMoneda } from '../utils/formatters.js'

const COLUMNAS_HISTORIAL = [
  { field: 'fecha', headerName: 'Fecha', renderCell: (h) => formatoFechaHora(h.fecha) },
  { field: 'valor_anterior', headerName: 'Número económico anterior' },
  { field: 'valor_nuevo', headerName: 'Número económico nuevo' },
  { field: 'usuario_nombre', headerName: 'Modificado por' },
]

function ImagenCampo({ label, src, bg }) {
  if (!src) return null
  return (
    <Box sx={{ mb: 2 }}>
      <Typography variant="caption" color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: 0.5 }}>
        {label}
      </Typography>
      <Box sx={{ mt: 0.5 }}>
        <Thumbnail src={src} shape="rounded" size={140} bg={bg} />
      </Box>
    </Box>
  )
}

export default function MovimientoDetailPanel({
  movimiento: m, departamentos = [], onEdit, onDelete, onClose, movimientoRelacionado, onVerRelacionado,
  historialNumEco = [],
}) {
  const navigate = useNavigate()
  const depto = departamentos.find((d) => d.departamento === m.departamento)
  const [nfcAbierto, setNfcAbierto] = useState(false)

  return (
    <>
    <DetailPanel
      title={m.descripcion}
      photo={m.foto_producto_snapshot || m.foto_vale_de_salida}
      onEdit={onEdit}
      onDelete={onDelete}
      onClose={onClose}
      extraActions={
        <Tooltip title="Texto para la etiqueta NFC">
          <IconButton size="small" onClick={() => setNfcAbierto(true)} sx={{ color: 'text.secondary' }}>
            <NfcOutlinedIcon fontSize="small" />
          </IconButton>
        </Tooltip>
      }
      fields={[
        { label: 'Fecha Movimiento', value: formatoFecha(m.fecha_movimiento) },
        { label: 'Hora de inicio (generado)', value: formatoFechaHora(m.creado_en) },
        { label: 'Hora de fin (generado)', value: m.hora_entrega },
        { label: 'Numero de Vale', value: m.numero_de_vale },
        { label: 'Tipo Movimiento', value: m.tipo_movimiento },
        m.id_traspaso && {
          label: 'Traspaso',
          value: movimientoRelacionado
            ? `${movimientoRelacionado.tipo_movimiento === 'SALIDA' ? 'Recibida por' : 'Entregada por'} ${movimientoRelacionado.nombre_de_empleado || ''}`
            : 'Ver el otro lado del traspaso',
          action: movimientoRelacionado && onVerRelacionado && (
            <IconButton size="small" onClick={onVerRelacionado} title="Ir al otro lado del traspaso">
              <SwapHorizOutlinedIcon fontSize="small" />
            </IconButton>
          ),
        },
        {
          label: 'ID Numero Empleado / Nombre de Empleado',
          value: `${m.id_numero_empleado || ''} — ${m.nombre_de_empleado || ''}`,
          action: m.empleado_id && (
            <IconButton size="small" onClick={() => navigate(`/empleados?sel=${m.empleado_id}`)}>
              <HowToRegOutlinedIcon fontSize="small" />
            </IconButton>
          ),
        },
        { label: 'Puesto / Posicion', value: m.puesto_posicion },
        {
          label: 'Departamento',
          value: m.departamento,
          action: depto && (
            <IconButton size="small" onClick={() => navigate(`/departamento?sel=${depto.id}`)}>
              <HomeOutlinedIcon fontSize="small" />
            </IconButton>
          ),
        },
        { label: 'Jefe Inmediato', value: m.jefe_inmediato },
        { label: 'Status', value: m.status },
        {
          label: 'Codigo SAI SKU / Descripcion',
          value: `${m.codigo_sai_sku || ''} — ${m.descripcion || ''}`,
          action: m.producto_sku && (
            <IconButton size="small" onClick={() => navigate(`/productos?sel=${m.producto_sku}`)}>
              <BuildOutlinedIcon fontSize="small" />
            </IconButton>
          ),
        },
        { label: 'UDM', value: m.udm },
        { label: 'Numero Economico', value: m.numero_economico },
        { label: 'Numero de Serie', value: m.numero_serie },
        { label: 'Clase / Familia', value: m.clase_familia },
        { label: 'Costo Unitario', value: formatoMoneda(m.costo_unitario) },
        { label: 'Cantidad', value: m.cantidad },
        { label: 'Observaciones', value: m.observaciones },
      ]}
    >
      <ImagenCampo label="Foto Vale de Salida" src={m.foto_vale_de_salida} />
      <ImagenCampo label="Foto Producto" src={m.foto_producto_snapshot} />
      <ImagenCampo label="Foto # Numero Serie" src={m.foto_numero_serie} />
      <ImagenCampo label="Firma de Recibido y Conformidad" src={m.firma_recibido_conformidad} bg="#FFFFFF" />
      {!!m.fotos?.length && (
        <Box sx={{ mb: 2 }}>
          <Typography variant="caption" color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: 0.5 }}>
            Fotos de la herramienta
          </Typography>
          <Stack direction="row" spacing={1} sx={{ mt: 0.5, gap: 1, flexWrap: 'wrap' }}>
            {m.fotos.map((f) => (
              <Thumbnail key={f.id} src={f.foto} shape="rounded" size={80} />
            ))}
          </Stack>
        </Box>
      )}
      <RelatedTable
        title="Historial de número económico"
        rows={historialNumEco}
        keyFn={(h) => h.id}
        columns={COLUMNAS_HISTORIAL}
      />
    </DetailPanel>
    <TextoNfcDialog open={nfcAbierto} onClose={() => setNfcAbierto(false)} movimiento={m} />
    </>
  )
}
