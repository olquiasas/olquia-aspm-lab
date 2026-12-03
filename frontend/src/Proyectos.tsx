import { useEffect, useState } from 'react'
import { api, type Proyecto } from './api'
import { Lock, Pencil, ShieldAlert, Trash2 } from 'lucide-react'
import BotonTema from './Tema'

type Datos = { nombre: string; url: string; contexto: string; pruebas_activas: boolean; usuario: string; clave: string; quitar?: boolean }
const VACIO: Datos = { nombre: '', url: '', contexto: '', pruebas_activas: false, usuario: '', clave: '' }

// Mismo formulario para crear y editar
function FormProyecto(props: {
  inicial: Datos
  titulo: string
  boton: string
  onGuardar: (d: Datos) => Promise<void>
  onCancelar?: () => void
  conAcceso?: boolean
}) {
  const [form, setForm] = useState(props.inicial)
  return (
    <form
      className={`tarjeta ${props.onCancelar ? '' : 'nuevo'}`}
      onSubmit={(e) => {
        e.preventDefault()
        void props.onGuardar(form)
      }}
    >
      <b>{props.titulo}</b>
      <input
        required
        placeholder="Nombre (ej. Tienda web)"
        value={form.nombre}
        onChange={(e) => setForm({ ...form, nombre: e.target.value })}
      />
      <input
        placeholder="URL principal (https://…)"
        value={form.url}
        onChange={(e) => setForm({ ...form, url: e.target.value })}
      />
      <textarea
        rows={4}
        placeholder="Contexto para el agente: qué hace la app, flujos críticos, qué no tocar nunca"
        value={form.contexto}
        onChange={(e) => setForm({ ...form, contexto: e.target.value })}
      />
      <label className="activas">
        <input
          type="checkbox"
          checked={form.pruebas_activas}
          onChange={(e) => setForm({ ...form, pruebas_activas: e.target.checked })}
        />
        <span>
          <ShieldAlert size={13} /> Permitir pruebas activas en este sitio
          <small>Solo en webs propias o con permiso. Envía peticiones de prueba al sitio; el agente pide tu aprobación antes de cada una.</small>
        </span>
      </label>
      <fieldset className="acceso">
        <legend>
          <Lock size={13} /> Acceso (opcional, si la app tiene login)
        </legend>
        <input
          placeholder="Usuario o email"
          autoComplete="off"
          value={form.usuario}
          disabled={form.quitar}
          onChange={(e) => setForm({ ...form, usuario: e.target.value })}
        />
        <input
          type="password"
          autoComplete="new-password"
          minLength={6}
          required={!!form.usuario && (!props.conAcceso || form.usuario !== props.inicial.usuario)}
          placeholder={props.conAcceso ? 'Contraseña (sin cambios)' : 'Contraseña'}
          value={form.clave}
          disabled={form.quitar}
          onChange={(e) => setForm({ ...form, clave: e.target.value })}
        />
        {props.conAcceso && (
          <label>
            <input type="checkbox" checked={!!form.quitar} onChange={(e) => setForm({ ...form, quitar: e.target.checked })} />
            Quitar acceso
          </label>
        )}
        <small>El agente nunca ve la contraseña: la escribe el navegador.</small>
      </fieldset>
      <div className="acciones">
        <button className="primario">{props.boton}</button>
        {props.onCancelar && (
          <button type="button" onClick={props.onCancelar}>
            Cancelar
          </button>
        )}
      </div>
    </form>
  )
}

export default function Proyectos() {
  const [proyectos, setProyectos] = useState<Proyecto[] | null>(null)
  const [error, setError] = useState('')
  const [editando, setEditando] = useState<number | null>(null)

  const cargar = () =>
    api
      .proyectos()
      .then(setProyectos)
      .catch((e: Error) => setError(e.message))
  useEffect(() => {
    void cargar()
  }, [])

  const intentar = async (accion: () => Promise<unknown>) => {
    setError('')
    try {
      await accion()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  // Clave nueva: se guarda; vacia: queda la anterior (o ninguna)
  const guardarAcceso = async (id: number, d: Datos) => {
    if (d.quitar) await api.borrarAcceso(id)
    else if (d.usuario && d.clave) await api.guardarAcceso(id, d.usuario, d.clave)
  }

  const crear = (d: Datos) =>
    intentar(async () => {
      const p = await api.crearProyecto(d)
      await guardarAcceso(p.id, d)
      location.hash = `#/p/${p.id}`
    })

  const editar = (id: number, d: Datos) =>
    intentar(async () => {
      await api.editarProyecto(id, d)
      await guardarAcceso(id, d)
      setEditando(null)
      await cargar()
    })

  const borrar = (p: Proyecto) => {
    const n = p.conversaciones as number
    if (!confirm(`¿Eliminar "${p.nombre}" y sus ${n} pruebas con sus hallazgos, capturas y conversaciones? No se puede deshacer.`)) return
    void intentar(async () => {
      await api.borrarProyecto(p.id)
      await cargar()
    })
  }

  return (
    <div className="proyectos">
      <header>
        <BotonTema />
        <h1>Agente de Seguridad</h1>
        <p>Cada proyecto guarda sus auditorías, conversaciones y hallazgos.</p>
      </header>
      {error && <div className="error">Error: {error}</div>}
      <div className="rejilla">
        <FormProyecto inicial={VACIO} titulo="Nuevo proyecto" boton="Crear proyecto" onGuardar={crear} />
        {proyectos?.map((p) =>
          editando === p.id ? (
            <FormProyecto
              key={p.id}
              inicial={{ nombre: p.nombre, url: p.url, contexto: p.contexto, pruebas_activas: !!p.pruebas_activas, usuario: p.acceso_usuario ?? '', clave: '' }}
              conAcceso={p.acceso}
              titulo="Editar proyecto"
              boton="Guardar"
              onGuardar={(d) => editar(p.id, d)}
              onCancelar={() => setEditando(null)}
            />
          ) : (
            <div key={p.id} className="tarjeta proyecto">
              <a href={`#/p/${p.id}`}>
                <b>
                  {p.nombre}
                  {p.acceso && <Lock size={13} className="candado" aria-label="Con acceso configurado" />}
                {p.pruebas_activas && <ShieldAlert size={13} className="candado" aria-label="Pruebas activas habilitadas" />}
                </b>
                <small>{p.url || 'Sin URL'}</small>
                {p.contexto && <p>{p.contexto}</p>}
                <small>
                  {p.conversaciones as number} auditorías · creado {new Date(p.creado).toLocaleDateString()}
                </small>
              </a>
              <div className="acciones">
                <button className="icono" onClick={() => setEditando(p.id)} title="Editar" aria-label={`Editar ${p.nombre}`}>
                  <Pencil size={15} />
                </button>
                <button className="icono peligro" onClick={() => borrar(p)} title="Eliminar" aria-label={`Eliminar ${p.nombre}`}>
                  <Trash2 size={15} />
                </button>
              </div>
            </div>
          ),
        )}
      </div>
      {proyectos?.length === 0 && <p className="vacio">Todavía no hay proyectos: crea el primero.</p>}
    </div>
  )
}
