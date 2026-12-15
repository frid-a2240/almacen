import { useEffect, useState } from 'react'
import {
  Dialog, DialogTitle, DialogContent, DialogActions, Button, TextField,
  MenuItem, Stack, Autocomplete, Typography, Alert, IconButton, Box,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import CloseIcon from '@mui/icons-material/Close'
import dayjs from 'dayjs'
import CampoFoto from './CampoFoto.jsx'
import CampoNumeroEconomico from './CampoNumeroEconomico.jsx'
import ConfirmDialog from './ConfirmDialog.jsx'
import FotosMultiples from './FotosMultiples.jsx'
import GaleriaFotosExistentes from './GaleriaFotosExistentes.jsx'
import SignaturePad from './SignaturePad.jsx'
import Thumbnail from './Thumbnail.jsx'
import {
  crearMovimiento, crearSalidaMultiple, actualizarMovimiento, obtenerValePdf,
  subirFotoVale, subirFotoProductoMovimiento, subirFotoNumeroSerie, subirFirma,
  agregarFotoMovimiento, quitarFotoMovimiento,
} from '../api/movimientos.js'
import { mensajeDeError } from '../api/client.js'
import { imprimirPdf, abrirVentanaImpresion } from '../utils/imprimir.js'
import { formatoFechaHora } from '../utils/formatters.js'

// fecha_movimiento de aquí solo sirve de relleno inicial del módulo — se
// recalcula al abrir el diálogo (ver useEffect) porque, si la pestaña se
// queda abierta de un día para otro, esta constante (evaluada una sola vez
// al cargar la página) se queda con la fecha de ayer.
const VACIO = {
  fecha_movimiento: dayjs().format('YYYY-MM-DD'), numero_de_vale: '', tipo_movimiento: 'SALIDA',
  cantidad: 1, status: 'ACTIVO', numero_economico: '', numero_serie: '', observaciones: '',
}
const ITEM_VACIO = {
  producto: null, cantidad: 1, numero_economico: '', numero_serie: '',
  fotoProducto: null, fotoNumeroSerie: null, fotosExtra: [],
}
// 6 por hoja del vale impreso; con más, sale en varias hojas (mismo folio).
const MAX_HERRAMIENTAS = 18

export default function MovimientoFormDialog({ open, onClose, onSaved, movimiento, empleados, productos }) {
  const [form, setForm] = useState(VACIO)
  const [empleadoSel, setEmpleadoSel] = useState(null)
  // Un vale nuevo (SALIDA) puede llevar hasta 18 herramientas — cada una con
  // su propio producto/cantidad/número económico/fotos; al editar o en
  // ENTRADA siempre es un solo elemento (items[0]).
  const [items, setItems] = useState([ITEM_VACIO])
  const [fotoVale, setFotoVale] = useState(null)
  // Solo se usan al editar un movimiento YA existente que no es un vale de
  // SALIDA (ENTRADA) — ahí no hay "items[]", es un solo renglón; se quedan
  // en espera y se suben junto con el resto al darle Guardar (igual que
  // fotoVale/firma), no de inmediato como la galería de fotos adicionales.
  const [fotoProducto, setFotoProducto] = useState(null)
  const [fotoNumeroSerie, setFotoNumeroSerie] = useState(null)
  const [firma, setFirma] = useState(null)
  const [nombreEntrega, setNombreEntrega] = useState('')
  const [fotosExistentes, setFotosExistentes] = useState([])
  const [guardando, setGuardando] = useState(false)
  const [aviso, setAviso] = useState('')
  const [error, setError] = useState('')
  // Mensaje del backend cuando el empleado ya tiene esta herramienta (409) —
  // no es un error duro, se le pregunta si de todos modos quiere asignarla.
  const [confirmarDuplicado, setConfirmarDuplicado] = useState('')

  // Un vale de SALIDA ya hecho solo se puede corregir en nombre/# económico/#
  // serie de entrega, cantidad y su firma — el resto (folio, herramienta, a
  // quién se le entregó) no se edita aquí; para mover la herramienta a otra
  // persona está el traspaso (ver TraspasoDialog). Cantidad se reimprime en
  // el vale y de inmediato ajusta el stock/saldo de resguardo (ambos se
  // calculan sumando MovimientoResguardo.cantidad vigente).
  const esEdicionSalida = !!movimiento && movimiento.tipo_movimiento === 'SALIDA'

  useEffect(() => {
    if (!open) return
    setEmpleadoSel(null)
    setItems([ITEM_VACIO])
    setFotoVale(null)
    setFotoProducto(null)
    setFotoNumeroSerie(null)
    setFirma(null)
    setNombreEntrega(movimiento?.nombre_usuario_entrega || '')
    setFotosExistentes(movimiento?.fotos || [])
    setAviso('')
    setError('')
    setConfirmarDuplicado('')
    setForm(movimiento ? {
      fecha_movimiento: movimiento.fecha_movimiento,
      numero_de_vale: movimiento.numero_de_vale || '',
      tipo_movimiento: movimiento.tipo_movimiento,
      cantidad: movimiento.cantidad,
      status: movimiento.status || 'ACTIVO',
      numero_economico: movimiento.numero_economico || '',
      numero_serie: movimiento.numero_serie || '',
      observaciones: movimiento.observaciones || '',
    } : { ...VACIO, fecha_movimiento: dayjs().format('YYYY-MM-DD') })
  }, [open, movimiento])

  const actualizarItem = (i, cambios) => {
    setItems((prev) => prev.map((it, idx) => (idx === i ? { ...it, ...cambios } : it)))
  }
  // Al elegir la herramienta se pone su número económico; si no tiene, se
  // respeta lo tecleado (salvo que fuera el de la herramienta anterior).
  const elegirProducto = (i, producto) => {
    const { numero_economico: actual, producto: anterior } = items[i]
    const tecleado = actual === anterior?.numero_economico ? '' : actual
    actualizarItem(i, { producto, numero_economico: producto?.numero_economico || tecleado })
  }
  const agregarItem = () => setItems((prev) => [...prev, ITEM_VACIO])
  const quitarItem = (i) => setItems((prev) => prev.filter((_, idx) => idx !== i))

  const cambiarTipoMovimiento = (tipo) => {
    setForm({ ...form, tipo_movimiento: tipo })
    // ENTRADA es siempre una sola herramienta — si venían varias capturadas
    // para una SALIDA y cambian el tipo, se recorta a la primera.
    if (tipo !== 'SALIDA' && items.length > 1) setItems([items[0]])
  }

  // Agregar/quitar una foto "adicional" de un movimiento que YA existe (ya
  // tiene row_id) — se sube/borra de inmediato, no se espera a Guardar.
  const agregarFotoExistente = async (archivo) => {
    const actualizado = await agregarFotoMovimiento(movimiento.row_id, archivo)
    setFotosExistentes(actualizado.fotos || [])
  }
  const quitarFotoExistente = async (fotoId) => {
    const actualizado = await quitarFotoMovimiento(movimiento.row_id, fotoId)
    setFotosExistentes(actualizado.fotos || [])
  }

  const guardar = async (forzarDuplicado = false) => {
    if (esEdicionSalida) {
      // Edición restringida: nombre/# económico/# serie de entrega y firma —
      // el vale ya impreso (folio, herramienta, empleado) no cambia. El
      // backend regenera el PDF ("Foto Vale de Salida") si hace falta.
      setGuardando(true)
      setAviso('')
      setError('')
      try {
        const rowId = movimiento.row_id
        await actualizarMovimiento(rowId, {
          nombre_usuario_entrega: nombreEntrega,
          numero_economico: form.numero_economico || null,
          numero_serie: form.numero_serie || null,
          cantidad: form.cantidad,
        })
        if (firma) await subirFirma(rowId, firma)
        onSaved(rowId)
      } catch (err) {
        setError(mensajeDeError(err) || 'No se pudo guardar el movimiento.')
      } finally {
        setGuardando(false)
      }
      return
    }

    // El vale electrónico solo aplica a una SALIDA nueva. La pestaña de
    // impresión se abre AQUÍ, antes de cualquier await — si se abre después
    // de esperar el guardado/las fotos, el navegador ya no lo cuenta como
    // resultado directo del clic y la bloquea en silencio (sin aviso).
    const esNuevo = !movimiento
    const vaAImprimir = esNuevo && form.tipo_movimiento === 'SALIDA'
    const ventanaImpresion = vaAImprimir ? abrirVentanaImpresion() : null

    setGuardando(true)
    setAviso('')
    setError('')
    setConfirmarDuplicado('')
    let huboProblema = false
    try {
      let rowId = movimiento?.row_id
      let rowIds = [rowId]
      if (movimiento) {
        await actualizarMovimiento(rowId, form)
      } else if (items.length === 1) {
        // Una sola herramienta: el camino de siempre, sin tocar nada.
        const creado = await crearMovimiento({
          ...form,
          numero_economico: items[0].numero_economico,
          numero_serie: items[0].numero_serie,
          cantidad: items[0].cantidad,
          id_numero_empleado: empleadoSel.id_numero_empleado,
          codigo_sai_sku: items[0].producto.codigo_sai_sku,
          confirmar_duplicado: forzarDuplicado,
        })
        rowId = creado.row_id
        rowIds = [rowId]
      } else {
        // Varias herramientas: un solo vale (un solo folio), un renglón por
        // herramienta — ver /movimientos/salida-multiple. El orden de los
        // renglones que regresa coincide con el de "items" (mismo orden en
        // que se mandaron), así que se pueden emparejar 1 a 1 con rowIds.
        const creados = await crearSalidaMultiple({
          fecha_movimiento: form.fecha_movimiento,
          id_numero_empleado: empleadoSel.id_numero_empleado,
          status: form.status,
          observaciones: form.observaciones,
          confirmar_duplicado: forzarDuplicado,
          items: items.map((it) => ({
            codigo_sai_sku: it.producto.codigo_sai_sku,
            cantidad: it.cantidad,
            numero_economico: it.numero_economico || null,
            numero_serie: it.numero_serie || null,
          })),
        })
        rowIds = creados.map((c) => c.row_id)
        rowId = rowIds[0]
      }

      // Imprimir va ANTES de subir las fotos y en su propio try/catch: es lo
      // urgente para la entrega física, y no debe quedar bloqueado ni en
      // silencio si una foto/firma falla al subir (antes, un solo error en
      // el Promise.all de las fotos hacía que TODO el guardado terminara en
      // catch sin avisar nada, saltándose la impresión sin dejar rastro).
      // vale-pdf junta solas todas las herramientas del mismo folio, así que
      // basta con pedirlo con cualquiera de los row_id recién creados.
      if (vaAImprimir) {
        try {
          const pdf = await obtenerValePdf(rowId)
          await imprimirPdf(pdf, `vale_${rowId}`, ventanaImpresion)
        } catch (err) {
          ventanaImpresion?.close()
          huboProblema = true
          setAviso('El movimiento se guardó, pero no se pudo mandar a imprimir el vale. Vuelve a intentarlo desde Control de Resguardo.')
        }
      }

      // En paralelo — no hay dependencia entre ellas, y subirlas una por una
      // sumaba varios segundos extra a cada guardado. Foto de vale y firma
      // son del vale completo (una sola hoja), así que se suben a cada
      // renglón creado; foto de producto/número de serie/fotos extra son por
      // herramienta, así que cada item se sube a SU propio row_id (mismo
      // orden en que se crearon).
      try {
        await Promise.all([
          fotoVale && Promise.all(rowIds.map((id) => subirFotoVale(id, fotoVale))),
          firma && Promise.all(rowIds.map((id) => subirFirma(id, firma))),
          // Al editar un movimiento ENTRADA ya existente (un solo renglón,
          // no hay "items[]" real): foto producto/# serie quedan en espera
          // en el estado global de arriba.
          movimiento && fotoProducto && subirFotoProductoMovimiento(rowId, fotoProducto),
          movimiento && fotoNumeroSerie && subirFotoNumeroSerie(rowId, fotoNumeroSerie),
          // Vale nuevo (uno o varios renglones): cada item sube sus propias
          // fotos a SU row_id (mismo orden en que se crearon).
          ...(!movimiento ? items.flatMap((item, i) => {
            const rid = rowIds[i]
            const tareas = []
            if (item.fotoProducto) tareas.push(subirFotoProductoMovimiento(rid, item.fotoProducto))
            if (item.fotoNumeroSerie) tareas.push(subirFotoNumeroSerie(rid, item.fotoNumeroSerie))
            for (const extra of item.fotosExtra) tareas.push(agregarFotoMovimiento(rid, extra))
            return tareas
          }) : []),
        ])
      } catch (err) {
        huboProblema = true
        setAviso((prev) => prev || 'El movimiento se guardó, pero alguna foto/firma no se pudo subir. Vuelve a intentarlo desde el registro.')
      }

      // Si algo falló (imprimir o subir fotos), el movimiento de todos modos
      // ya se guardó — pero se deja el diálogo abierto con el aviso a la
      // vista en vez de cerrarlo solo, para que no pase desapercibido.
      if (!huboProblema) onSaved(rowId)
    } catch (err) {
      ventanaImpresion?.close()
      if (err.response?.status === 409) {
        // "Ya tiene esta herramienta a resguardo" — no es un error duro, se
        // le pregunta si de todos modos quiere asignarla (ver ConfirmDialog
        // más abajo); si confirma, se reintenta con forzarDuplicado=true.
        setConfirmarDuplicado(mensajeDeError(err) || 'Este colaborador ya tiene esta herramienta a resguardo. ¿Desea asignar otra?')
      } else {
        setError(mensajeDeError(err) || 'No se pudo guardar el movimiento.')
      }
    } finally {
      setGuardando(false)
    }
  }

  const faltaFirma = !movimiento && !firma
  const itemsIncompletos = !movimiento && items.some((it) => !it.producto || !it.cantidad)

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{movimiento ? 'Editar movimiento' : 'Nuevo movimiento'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          {aviso && <Alert severity="warning">{aviso}</Alert>}
          {esEdicionSalida ? (
            <>
              <TextField label="Fecha Movimiento" value={form.fecha_movimiento} disabled fullWidth />
              <TextField label="Número de vale" value={form.numero_de_vale} disabled fullWidth />
              <Stack direction="row" spacing={2}>
                <TextField label="Hora de inicio (generado)" value={formatoFechaHora(movimiento.creado_en)} disabled fullWidth />
                <TextField label="Hora de fin (generado)" value={movimiento.hora_entrega || ''} disabled fullWidth />
              </Stack>
              <Stack spacing={0.5}>
                <Typography variant="caption" color="text.secondary">Nombre de Empleado</Typography>
                <Typography>{movimiento.nombre_de_empleado}</Typography>
              </Stack>
              <Stack spacing={0.5}>
                <Typography variant="caption" color="text.secondary">Producto</Typography>
                <Typography>{movimiento.descripcion}</Typography>
              </Stack>
              <Stack direction="row" spacing={2} sx={{ alignItems: 'flex-start' }}>
                <CampoNumeroEconomico
                  value={form.numero_economico}
                  onChange={(e) => setForm({ ...form, numero_economico: e.target.value })}
                  helperText="Editable — queda registrado en el historial de cambios."
                  sku={movimiento.producto_sku || movimiento.codigo_sai_sku || ''}
                  enVale excluirRowId={movimiento.row_id}
                />
                <TextField
                  label="Cantidad" required type="number" fullWidth
                  value={form.cantidad}
                  onChange={(e) => setForm({ ...form, cantidad: e.target.value })}
                  helperText="Ajusta el stock y el saldo de resguardo — y se reimprime el vale."
                  slotProps={{ htmlInput: { min: 0.01, step: 'any' } }}
                />
              </Stack>
              <TextField
                label="Número de serie" fullWidth
                value={form.numero_serie}
                onChange={(e) => setForm({ ...form, numero_serie: e.target.value })}
              />

              <TextField
                label="Nombre y Firma de Entrega" required fullWidth
                value={nombreEntrega}
                onChange={(e) => setNombreEntrega(e.target.value)}
                helperText="Para mover esta herramienta a otro empleado usa Traspasar, no editar."
              />
              <SignaturePad onChange={setFirma} />

              {movimiento.foto_vale_de_salida && (
                <Stack spacing={0.5}>
                  <Typography variant="caption" color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: 0.5 }}>
                    Vale generado
                  </Typography>
                  <Box sx={{ mt: 0.5 }}>
                    <Thumbnail src={movimiento.foto_vale_de_salida} shape="rounded" size={80} />
                  </Box>
                </Stack>
              )}

              <GaleriaFotosExistentes fotos={fotosExistentes} onAdd={agregarFotoExistente} onDelete={quitarFotoExistente} />

              <TextField label="Observaciones" value={form.observaciones} disabled fullWidth multiline minRows={2} />
            </>
          ) : (
            <>
              <TextField
                label="Fecha Movimiento" required type="date" fullWidth slotProps={{ inputLabel: { shrink: true } }}
                value={form.fecha_movimiento}
                onChange={(e) => setForm({ ...form, fecha_movimiento: e.target.value })}
              />
              {movimiento && (
                <Stack direction="row" spacing={2}>
                  <TextField label="Hora de inicio (generado)" value={formatoFechaHora(movimiento.creado_en)} disabled fullWidth />
                  <TextField label="Hora de fin (generado)" value={movimiento.hora_entrega || ''} disabled fullWidth />
                </Stack>
              )}
              <TextField
                label="Número de vale" fullWidth
                value={form.numero_de_vale}
                onChange={(e) => setForm({ ...form, numero_de_vale: e.target.value })}
                helperText={!movimiento ? 'En blanco: se asigna solo al guardar (folio consecutivo del vale electrónico)' : undefined}
              />

              {movimiento && (
                <CampoFoto
                  label="Foto Vale de Salida"
                  thumb={fotoVale ? URL.createObjectURL(fotoVale) : movimiento?.foto_vale_de_salida}
                  onChange={setFotoVale}
                />
              )}

              <TextField
                label="Tipo de movimiento" required select fullWidth
                value={form.tipo_movimiento}
                onChange={(e) => cambiarTipoMovimiento(e.target.value)}
              >
                <MenuItem value="SALIDA">SALIDA</MenuItem>
                <MenuItem value="ENTRADA">ENTRADA</MenuItem>
              </TextField>

              {movimiento ? (
                <Stack spacing={0.5}>
                  <Typography variant="caption" color="text.secondary">Nombre de Empleado</Typography>
                  <Typography>{movimiento.nombre_de_empleado}</Typography>
                </Stack>
              ) : (
                <Autocomplete
                  options={empleados}
                  getOptionLabel={(e) => `${e.nombre_de_empleado} (${e.id_numero_empleado})`}
                  value={empleadoSel}
                  onChange={(_, v) => setEmpleadoSel(v)}
                  renderInput={(params) => <TextField {...params} label="Nombre de Empleado" required />}
                />
              )}

              <TextField
                label="Status" select fullWidth
                value={form.status}
                onChange={(e) => setForm({ ...form, status: e.target.value })}
              >
                <MenuItem value="ACTIVO">ACTIVO</MenuItem>
                <MenuItem value="INACTIVO">INACTIVO</MenuItem>
              </TextField>

              {movimiento ? (
                <>
                  <Stack spacing={0.5}>
                    <Typography variant="caption" color="text.secondary">Producto</Typography>
                    <Typography>{movimiento.descripcion}</Typography>
                  </Stack>
                  <Stack direction="row" spacing={2} sx={{ alignItems: 'flex-start' }}>
                    <CampoNumeroEconomico
                      value={form.numero_economico}
                      onChange={(e) => setForm({ ...form, numero_economico: e.target.value })}
                      sku={movimiento.producto_sku || movimiento.codigo_sai_sku || ''}
                      enVale excluirRowId={movimiento.row_id}
                      revisar={form.tipo_movimiento === 'SALIDA'}
                    />
                    <TextField
                      label="Cantidad" required type="number" fullWidth
                      value={form.cantidad}
                      onChange={(e) => setForm({ ...form, cantidad: e.target.value })}
                    />
                  </Stack>
                  <TextField
                    label="Número de serie" fullWidth
                    value={form.numero_serie}
                    onChange={(e) => setForm({ ...form, numero_serie: e.target.value })}
                  />
                  <CampoFoto
                    label="Foto Producto"
                    thumb={fotoProducto ? URL.createObjectURL(fotoProducto) : movimiento?.foto_producto_snapshot}
                    onChange={setFotoProducto}
                  />
                  <CampoFoto
                    label="Foto # Numero Serie"
                    thumb={fotoNumeroSerie ? URL.createObjectURL(fotoNumeroSerie) : movimiento?.foto_numero_serie}
                    onChange={setFotoNumeroSerie}
                  />
                  <GaleriaFotosExistentes fotos={fotosExistentes} onAdd={agregarFotoExistente} onDelete={quitarFotoExistente} />
                </>
              ) : (
                <Stack spacing={1.5}>
                  {items.map((item, i) => (
                    <Stack key={i} spacing={1.5} sx={{ p: 1.5, border: '1px solid', borderColor: 'divider', borderRadius: 1 }}>
                      <Stack direction="row" spacing={1} sx={{ alignItems: 'flex-start' }}>
                        <Autocomplete
                          fullWidth
                          options={productos}
                          getOptionLabel={(p) => `${p.descripcion} (${p.codigo_sai_sku})`}
                          value={item.producto}
                          onChange={(_, v) => elegirProducto(i, v)}
                          renderInput={(params) => (
                            <TextField {...params} label={items.length > 1 ? `Producto ${i + 1}` : 'Producto'} required />
                          )}
                        />
                        {items.length > 1 && (
                          <IconButton size="small" onClick={() => quitarItem(i)} sx={{ mt: 1 }}>
                            <CloseIcon fontSize="small" />
                          </IconButton>
                        )}
                      </Stack>
                      <Stack direction="row" spacing={2} sx={{ alignItems: 'flex-start' }}>
                        <CampoNumeroEconomico
                          value={item.numero_economico}
                          onChange={(e) => actualizarItem(i, { numero_economico: e.target.value })}
                          sku={item.producto?.codigo_sai_sku || ''}
                          enVale revisar={form.tipo_movimiento === 'SALIDA'}
                        />
                        <TextField
                          label="Cantidad" required type="number" fullWidth
                          value={item.cantidad}
                          onChange={(e) => actualizarItem(i, { cantidad: e.target.value })}
                        />
                      </Stack>
                      <TextField
                        label="Número de serie" fullWidth
                        value={item.numero_serie}
                        onChange={(e) => actualizarItem(i, { numero_serie: e.target.value })}
                      />
                      <CampoFoto
                        label="Foto Producto"
                        thumb={item.fotoProducto ? URL.createObjectURL(item.fotoProducto) : item.producto?.foto_producto}
                        onChange={(archivo) => actualizarItem(i, { fotoProducto: archivo })}
                      />
                      <CampoFoto
                        label="Foto # Numero Serie"
                        thumb={item.fotoNumeroSerie ? URL.createObjectURL(item.fotoNumeroSerie) : null}
                        onChange={(archivo) => actualizarItem(i, { fotoNumeroSerie: archivo })}
                      />
                      <FotosMultiples
                        label="Fotos adicionales de la herramienta"
                        value={item.fotosExtra}
                        onChange={(fotos) => actualizarItem(i, { fotosExtra: fotos })}
                      />
                    </Stack>
                  ))}
                  {form.tipo_movimiento === 'SALIDA' && items.length < MAX_HERRAMIENTAS && items[items.length - 1].producto && (
                    <Button startIcon={<AddIcon />} onClick={agregarItem} sx={{ alignSelf: 'flex-start' }}>
                      Agregar otra herramienta
                    </Button>
                  )}
                </Stack>
              )}

              <SignaturePad onChange={setFirma} required={!movimiento} />

              <TextField
                label="Observaciones" fullWidth multiline minRows={2}
                value={form.observaciones}
                onChange={(e) => setForm({ ...form, observaciones: e.target.value })}
              />
            </>
          )}
        </Stack>
      </DialogContent>
      {error && <Alert severity="error" sx={{ mx: 3, mt: 1 }}>{error}</Alert>}
      <DialogActions>
        <Button onClick={onClose}>Cancelar</Button>
        <Button
          variant="contained" disableElevation onClick={() => guardar()}
          disabled={
            guardando
            || (esEdicionSalida
              ? !nombreEntrega || !form.cantidad
              : !movimiento && (!empleadoSel || itemsIncompletos || faltaFirma))
          }
        >
          Guardar
        </Button>
      </DialogActions>

      <ConfirmDialog
        open={!!confirmarDuplicado}
        title="Herramienta ya asignada"
        message={confirmarDuplicado}
        confirmLabel="Sí, asignar otra"
        confirmColor="primary"
        onCancel={() => setConfirmarDuplicado('')}
        onConfirm={() => { setConfirmarDuplicado(''); guardar(true) }}
      />
    </Dialog>
  )
}
