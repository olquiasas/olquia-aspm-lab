import { useEffect, useRef, useState } from 'react'
import { useStream } from '@langchain/langgraph-sdk/react'
import {
  ArrowLeft, ArrowUpDown, Download, Bot, Bug, Camera, CircleCheck, CircleX, Compass, Crosshair, DoorClosed,
  FileText, FlaskConical, ListChecks, PanelRightClose, PanelRightOpen, Globe, Hand, Hourglass, KeyRound, Keyboard, ListTodo, MessageSquare,
  MousePointerClick, Search, SendHorizontal, Settings, Square, Target, ThumbsUp, Timer, TriangleAlert,
  Undo2, User, Wrench, type LucideIcon,
} from 'lucide-react'
import Md from './Md'
import BotonTema from './Tema'
import Vivo from './Vivo'
import { API_URL, api, urlArchivo, type Conversacion, type EventoQA, type Proyecto } from './api'

const VNC_PORT = import.meta.env.VITE_QA_VNC_PORT ?? '6080'
const VNC_WS = `ws://127.0.0.1:${VNC_PORT}/websockify`

type Tab = 'hallazgos' | 'casos' | 'tests' | 'informe'
const TABS: Tab[] = ['hallazgos', 'casos', 'tests', 'informe']
const ICONO_TAB: Record<Tab, LucideIcon> = { hallazgos: Bug, casos: ListChecks, tests: FlaskConical, informe: FileText }

// Interrupt de HumanInTheLoopMiddleware: value = {action_requests: [{name, args, description?}], review_configs}
type Hitl = { action_requests?: { name: string; args?: { accion?: string; motivo?: string }; description?: string }[] }

// tono: clase de color del icono (ok, mal)
type Entrada = { id: string; tipo: 'tu' | 'agente' | 'accion' | 'evento'; icono: LucideIcon; tono?: string; texto: string }
type ToolCall = { name: string; args?: Record<string, unknown> }
type Mensaje = { id?: string; type?: string; content?: unknown; tool_calls?: ToolCall[] }

function texto(c: unknown): string {
  if (typeof c === 'string') return c
  if (Array.isArray(c)) return c.map((p) => (typeof p === 'string' ? p : (p?.text ?? ''))).join('')
  return ''
}

const str = (v: unknown) => (typeof v === 'string' ? v : '')
const lista = (v: unknown) => (Array.isArray(v) ? v.map(String) : [])
const corto = (v: unknown) => {
  const s = typeof v === 'string' ? v : JSON.stringify(v ?? '')
  return s.length > 60 ? s.slice(0, 60) + '…' : s
}

const ICONO_E2E: Record<string, LucideIcon> = {
  observe: Search, tap: MousePointerClick, type: Keyboard, type_secret: KeyRound, navigate: Compass,
  screenshot: Camera, scroll: ArrowUpDown, locate: Crosshair, wait: Hourglass, back: Undo2,
}

// Una linea legible de bitacora por tool call; null = no mostrar (lo cubre otro evento)
function describir(tc: ToolCall): [LucideIcon, string] | null {
  const a = tc.args ?? {}
  switch (tc.name) {
    case 'call': {
      const tool = str(a.tool)
      const args = (a.args ?? {}) as Record<string, unknown>
      const detalle = args.text ?? args.url ?? args.target ?? args.id ?? ''
      return [ICONO_E2E[tool] ?? Settings, `${tool}${detalle ? ' ' + corto(detalle) : ''}`]
    }
    case 'task':
      return [Bot, 'Delegó al agente de seguridad']
    case 'write_todos':
      return [ListTodo, 'Planificó los pasos']
    case 'preparar_target':
      return [Target, `Preparó ${corto(a.url)}`]
    case 'open_session':
      return [Globe, 'Abrió el navegador']
    case 'close_session':
      return [DoorClosed, 'Cerró el navegador']
    case 'tools':
      return [Wrench, 'Consultó herramientas']
    case 'registrar_caso':
    case 'registrar_hallazgo':
    case 'analizar_http':
    case 'chequear_rutas':
    case 'finalizar_prueba':
    case 'pedir_credencial':
      return null
    default:
      return [Settings, tc.name]
  }
}

function eventoAEntrada(e: EventoQA, id: string): Entrada | null {
  const d = e.datos
  if (e.qa_evento === 'hallazgo') return { id, tipo: 'evento', icono: Bug, tono: 'mal', texto: `Hallazgo ${str(d.severidad)}: ${str(d.titulo)}` }
  if (e.qa_evento === 'caso')
    return { id, tipo: 'evento', icono: d.resultado === 'paso' ? CircleCheck : CircleX, tono: d.resultado === 'paso' ? 'ok' : 'mal', texto: `Caso: ${str(d.titulo)}` }
  if (e.qa_evento === 'test') return { id, tipo: 'evento', icono: FlaskConical, texto: `Test guardado: ${str(d.nombre)}` }
  if (e.qa_evento === 'informe') return { id, tipo: 'evento', icono: FileText, texto: 'Informe listo' }
  return null
}

function descargar(nombre: string, contenido: string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([contenido], { type: 'text/plain' }))
  a.download = nombre
  a.click()
  URL.revokeObjectURL(a.href)
}

function Pasos({ pasos }: { pasos: string[] }) {
  if (!pasos.length) return null
  return (
    <details>
      <summary>Pasos ({pasos.length})</summary>
      <ol>
        {pasos.map((p, i) => (
          <li key={i}>{p}</li>
        ))}
      </ol>
    </details>
  )
}

const BotonDescargar = ({ onClick }: { onClick: () => void }) => (
  <button className="icono descargar" onClick={onClick} title="Descargar" aria-label="Descargar">
    <Download size={15} />
  </button>
)

// Todo como nodos de texto de React (sin innerHTML)
function Tarjeta({ e }: { e: EventoQA }) {
  const d = e.datos
  if (e.qa_evento === 'hallazgo') {
    const sev = str(d.severidad)
    return (
      <article className={`tarjeta sev-${sev}`}>
        <header>
          <b className={`badge ${sev}`}>{sev}</b> {str(d.titulo)}
        </header>
        {str(d.captura) && (
          <a href={urlArchivo(str(d.captura))} target="_blank" rel="noreferrer">
            <img className="captura" src={urlArchivo(str(d.captura))} alt={`Captura: ${str(d.titulo)}`} />
          </a>
        )}
        <Pasos pasos={lista(d.pasos)} />
        <dl>
          <dt>Esperado</dt>
          <dd>{str(d.esperado)}</dd>
          <dt>Real</dt>
          <dd>{str(d.real)}</dd>
        </dl>
        <small>{str(d.url)}</small>
      </article>
    )
  }
  if (e.qa_evento === 'caso') {
    const res = str(d.resultado)
    return (
      <article className="tarjeta">
        <header>
          <b className={`badge ${res}`}>{res}</b> {str(d.titulo)}
        </header>
        <Pasos pasos={lista(d.pasos)} />
      </article>
    )
  }
  const nombre = str(d.nombre)
  return (
    <article className="tarjeta">
      <header>
        <FlaskConical size={16} className="ico" />
        <span className="titulo">{nombre}</span>
        <BotonDescargar onClick={() => descargar(`${nombre}.e2e.ts`, str(d.codigo))} />
      </header>
      <small className="ruta" title={str(d.key)}>
        {str(d.key)}
      </small>
      <details>
        <summary>Código</summary>
        <pre>{str(d.codigo)}</pre>
      </details>
    </article>
  )
}

function useReloj(activo: boolean) {
  const [inicio, setInicio] = useState<number | null>(null)
  const [ahora, setAhora] = useState(Date.now())
  useEffect(() => {
    if (!activo) return
    setInicio((i) => i ?? Date.now())
    const t = setInterval(() => setAhora(Date.now()), 1000)
    return () => clearInterval(t)
  }, [activo])
  const seg = inicio ? Math.floor((ahora - inicio) / 1000) : 0
  return { texto: `${Math.floor(seg / 60)}:${String(seg % 60).padStart(2, '0')}`, reiniciar: () => setInicio(null) }
}

type Props = { proyectoId: number; threadInicial: string | null }

export default function Consola({ proyectoId, threadInicial }: Props) {
  const [proyecto, setProyecto] = useState<(Proyecto & { conversaciones: Conversacion[] }) | null>(null)
  const [url, setUrl] = useState('')
  const [foco, setFoco] = useState('')
  const [tab, setTab] = useState<Tab>('hallazgos')
  const [eventos, setEventos] = useState<EventoQA[]>([])
  const [bitacora, setBitacora] = useState<Entrada[]>([])
  const [indicacion, setIndicacion] = useState('')
  // El navegador arranca ampliado: la barra de resultados empieza cerrada en el riel
  const [ampliado, setAmpliado] = useState(true)
  const vistos = useRef(new Set<string>())
  const fin = useRef<HTMLDivElement>(null)

  const [threadId, setThreadId] = useState<string | null>(threadInicial)
  const [pendiente, setPendiente] = useState(false)
  // Thread cuya historia ya se cargo en la bitacora (los creados aca llegan en vivo)
  const sembrado = useRef<string | null>(null)
  const pedido = useRef('')

  const cargarProyecto = () =>
    api.proyecto(proyectoId).then((p) => {
      setProyecto(p)
      setUrl((u) => u || p.url)
    })
  useEffect(() => {
    void cargarProyecto()
  }, [proyectoId])

  // Conversacion guardada: resultados desde Postgres (la conversacion la trae useStream)
  useEffect(() => {
    if (!threadInicial) return
    void api.eventos(threadInicial).then((evs) => {
      setEventos(evs)
      evs.forEach((e, i) => {
        const entrada = eventoAEntrada(e, `db-${i}`)
        if (entrada) agregar(entrada)
      })
    })
  }, [threadInicial])

  const agregar = (e: Entrada) => {
    if (vistos.current.has(e.id)) return
    vistos.current.add(e.id)
    setBitacora((b) => [...b, e])
  }

  const stream = useStream({
    apiUrl: API_URL,
    threadId,
    assistantId: 'agent',
    // al recargar con una corrida en curso, se vuelve a enganchar a su stream
    reconnectOnMount: true,
    onThreadId: (t) => {
      setThreadId(t)
      sembrado.current = t
      history.replaceState(null, '', `#/p/${proyectoId}/c/${t}`)
      void api.agregarConversacion(proyectoId, t, pedido.current.slice(0, 120)).then(cargarProyecto)
    },
    onCustomEvent: (d) => {
      const e = d as Partial<EventoQA> | null
      if (!e || typeof e !== 'object' || !e.qa_evento) return
      setEventos((p) => [...p, e as EventoQA])
      const entrada = eventoAEntrada(e as EventoQA, `ev-${crypto.randomUUID()}`)
      if (entrada) agregar(entrada)
    },
    // Updates de todos los nodos (subagente incluido): de aqui sale la bitacora
    onUpdateEvent: (data) => {
      for (const nodo of Object.values(data ?? {})) {
        const msgs = (nodo as { messages?: Mensaje[] } | null)?.messages
        if (!Array.isArray(msgs)) continue
        for (const m of msgs) {
          if (m.type !== 'ai' || !m.id) continue
          const t = texto(m.content).trim()
          if (t) agregar({ id: `${m.id}-t`, tipo: 'agente', icono: MessageSquare, texto: t })
          ;(m.tool_calls ?? []).forEach((tc, i) => {
            const d = describir(tc)
            if (d) agregar({ id: `${m.id}-${i}`, tipo: 'accion', icono: d[0], texto: d[1] })
          })
        }
      }
    },
  })

  // Historia de una conversacion guardada: tus mensajes y las respuestas del orquestador
  useEffect(() => {
    if (!threadId || sembrado.current === threadId || stream.isLoading || !stream.messages.length) return
    sembrado.current = threadId
    for (const m of stream.messages as Mensaje[]) {
      const t = texto(m.content).trim()
      if (!t || !m.id) continue
      if (m.type === 'human') agregar({ id: `${m.id}-h`, tipo: 'tu', icono: User, texto: t })
      if (m.type === 'ai') agregar({ id: `${m.id}-t`, tipo: 'agente', icono: MessageSquare, texto: t })
    }
  }, [threadId, stream.isLoading, stream.messages])

  const hitl = stream.interrupt?.value as Hitl | undefined
  const pedidas = hitl?.action_requests ?? []
  const reloj = useReloj(stream.isLoading)

  useEffect(() => {
    fin.current?.scrollIntoView({ behavior: 'smooth' })
  }, [bitacora.length, pedidas.length])

  // Aviso en la pestaña del navegador cuando el agente espera aprobacion
  useEffect(() => {
    if (!pedidas.length) return
    let on = false
    const t = setInterval(() => (document.title = (on = !on) ? '● Aprobación pendiente' : 'Agente de Seguridad'), 1000)
    return () => {
      clearInterval(t)
      document.title = 'Agente de Seguridad'
    }
  }, [pedidas.length])

  const auditar = () => {
    setEventos([])
    setBitacora([])
    vistos.current.clear()
    reloj.reiniciar()
    // hilo nuevo por prueba: el historial anterior no se arrastra. El submit se hace en el
    // efecto, ya con threadId null (submit usa el threadId del render en que se creo).
    setThreadId(null)
    setPendiente(true)
  }
  useEffect(() => {
    if (!pendiente || threadId != null) return
    setPendiente(false)
    const msg = `Auditá la seguridad de ${url}.${foco ? ` Foco: ${foco}` : ''}`
    pedido.current = msg
    agregar({ id: `tu-${crypto.randomUUID()}`, tipo: 'tu', icono: User, texto: msg })
    // El contexto del proyecto viaja con el pedido; en la bitacora solo se ve el pedido
    const contexto = proyecto?.contexto ? `Proyecto "${proyecto.nombre}". Contexto: ${proyecto.contexto}\n\n` : ''
    const enviar = () => stream.submit({ messages: [{ type: 'human', content: contexto + msg }] }, { streamSubgraphs: true })
    void api.activar(proyectoId).finally(enviar)
  }, [pendiente, threadId, stream, url, foco, proyecto, proyectoId])

  // Mismo hilo: el agente conserva el contexto. Si esta trabajando, corta el run y sigue con esto.
  const indicar = () => {
    const msg = indicacion.trim()
    if (!msg || !threadId) return
    setIndicacion('')
    agregar({ id: `tu-${crypto.randomUUID()}`, tipo: 'tu', icono: User, texto: msg })
    void api.activar(proyectoId).finally(() =>
      stream.submit(
        { messages: [{ type: 'human', content: msg }] },
        { streamSubgraphs: true, multitaskStrategy: 'interrupt' },
      ),
    )
  }

  // Tarjeta de credencial: la clave va al backend (api.guardarAcceso), al agente solo "aprobado"
  const [cred, setCred] = useState({ usuario: '', clave: '' })
  const pideCredencial = pedidas.some((a) => a.name === 'pedir_credencial')
  const enviarCredencial = async () => {
    try {
      await api.guardarAcceso(proyectoId, cred.usuario.trim(), cred.clave)
    } catch (err) {
      alert((err as Error).message)
      return
    }
    setCred({ usuario: '', clave: '' })
    decidir('approve', 'Credencial cargada')
  }

  const decidir = (type: 'approve' | 'reject', texto?: string) => {
    agregar({
      id: `tu-${crypto.randomUUID()}`,
      tipo: 'tu',
      icono: type === 'approve' ? ThumbsUp : Hand,
      texto: texto ?? (type === 'approve' ? 'Aprobado' : 'Rechazado'),
    })
    stream.submit(undefined, {
      // una decision por cada action_request, en orden
      command: {
        resume: {
          decisions: pedidas.map(() =>
            type === 'approve' ? { type } : { type, message: 'Rechazado por el usuario' },
          ),
        },
      },
      streamSubgraphs: true,
    })
  }

  const de = (tipo: string) => {
    const l = eventos.filter((e) => e.qa_evento === tipo)
    // Guardar un test con el mismo nombre lo reemplaza en Garage: mostrar solo la ultima version
    return tipo === 'test' ? [...new Map(l.map((e) => [e.datos.key, e])).values()] : l
  }
  const hallazgos = de('hallazgo')
  const informe = de('informe').at(-1)
  const conteo: Record<Tab, number> = {
    hallazgos: hallazgos.length,
    casos: de('caso').length,
    tests: de('test').length,
    informe: informe ? 1 : 0,
  }
  const estado = pedidas.length
    ? ['espera', 'Esperando tu aprobación']
    : stream.isLoading
      ? ['trabaja', 'Trabajando']
      : bitacora.length
        ? ['listo', 'Terminado']
        : ['quieto', 'Listo para auditar']

  return (
    <div className="app">
      <header className="barra">
        <a className="volver" href="#/" title="Proyectos">
          <ArrowLeft size={18} />
        </a>
        <b className="nombre">{proyecto?.nombre ?? '…'}</b>
        <select
          value={threadId ?? ''}
          onChange={(e) => (location.hash = e.target.value ? `#/p/${proyectoId}/c/${e.target.value}` : `#/p/${proyectoId}`)}
          disabled={stream.isLoading}
        >
          <option value="">+ Nueva auditoría</option>
          {proyecto?.conversaciones.map((c) => (
            <option key={c.thread_id} value={c.thread_id}>
              {new Date(c.creada).toLocaleString()} · {c.titulo} ({c.hallazgos} hallazgos)
            </option>
          ))}
        </select>
        <span className={`estado ${estado[0]}`}>
          <i /> {estado[1]}
        </span>
        <span className="metricas">
          <Timer size={13} /> {reloj.texto} · {conteo.casos} casos · {hallazgos.length} hallazgos
        </span>
        <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="URL a auditar" />
        <input value={foco} onChange={(e) => setFoco(e.target.value)} placeholder="Foco (opcional)" />
        <button className="primario" onClick={auditar} disabled={stream.isLoading || !url}>
          Auditar
        </button>
        {stream.isLoading && (
          <button onClick={() => stream.stop()} title="Detener" aria-label="Detener">
            <Square size={14} fill="currentColor" />
          </button>
        )}
        <BotonTema />
      </header>
      {stream.error != null && (
        <div className="error">Error: {stream.error instanceof Error ? stream.error.message : String(stream.error)}</div>
      )}
      <main>
        <aside className="bitacora">
          <h2>Bitácora</h2>
          <div className="entradas">
            {bitacora.length === 0 && <p className="vacio">Pega una URL y aprieta Auditar.</p>}
            {bitacora.map((e) => (
              <div key={e.id} className={`entrada ${e.tipo}`}>
                <e.icono size={16} className={`icono-entrada ${e.tono ?? ''}`} aria-hidden />
                {e.tipo === 'agente' ? <Md texto={e.texto} /> : <p>{e.texto}</p>}
              </div>
            ))}
            {pideCredencial && (
              <form
                className="aprobacion credencial"
                onSubmit={(e) => {
                  e.preventDefault()
                  void enviarCredencial()
                }}
              >
                <b>
                  <KeyRound size={16} /> El agente necesita iniciar sesión
                </b>
                {pedidas.map((a, i) => (
                  <p key={i}>{a.args?.motivo ?? a.description}</p>
                ))}
                <input
                  required
                  autoComplete="off"
                  placeholder="Usuario o email"
                  value={cred.usuario}
                  onChange={(e) => setCred({ ...cred, usuario: e.target.value })}
                />
                <input
                  required
                  type="password"
                  minLength={6}
                  autoComplete="new-password"
                  placeholder="Contraseña"
                  value={cred.clave}
                  onChange={(e) => setCred({ ...cred, clave: e.target.value })}
                />
                <small>Se guarda en el proyecto. El agente nunca ve la contraseña: la escribe el navegador.</small>
                <div>
                  <button className="primario">Guardar y seguir</button>
                  <button type="button" className="peligro" onClick={() => decidir('reject', 'Sin credencial')}>
                    No tengo
                  </button>
                </div>
              </form>
            )}
            {pedidas.length > 0 && !pideCredencial && (
              <div className="aprobacion">
                <b>
                  <TriangleAlert size={16} /> El agente pide permiso
                </b>
                {pedidas.map((a, i) => (
                  <p key={i}>{a.args?.accion ?? a.description ?? a.name}</p>
                ))}
                <div>
                  <button className="primario" onClick={() => decidir('approve')}>
                    Aprobar
                  </button>
                  <button className="peligro" onClick={() => decidir('reject')}>
                    Rechazar
                  </button>
                </div>
              </div>
            )}
            <div ref={fin} />
          </div>
          <form
            className="indicacion"
            onSubmit={(e) => {
              e.preventDefault()
              indicar()
            }}
          >
            <input
              value={indicacion}
              onChange={(e) => setIndicacion(e.target.value)}
              disabled={!threadId || pedidas.length > 0}
              placeholder={
                pedidas.length
                  ? 'Responde la aprobación primero'
                  : stream.isLoading
                    ? 'Corrige al agente (corta lo que hace y sigue con esto)'
                    : 'Pregúntale algo o pide más chequeos'
              }
            />
            <button disabled={!indicacion.trim() || !threadId || pedidas.length > 0} aria-label="Enviar">
              <SendHorizontal size={16} />
            </button>
          </form>
        </aside>
        <section className="panel">
          <Vivo wsUrl={VNC_WS} ampliado={ampliado} onAmpliar={() => setAmpliado((a) => !a)} />
        </section>
        {ampliado ? (
          // Barra lateral cerrada: un riel con los contadores; cada icono la abre en su pestaña
          <aside className="riel">
            <button className="abrir" onClick={() => setAmpliado(false)} title="Mostrar panel" aria-label="Mostrar panel">
              <PanelRightOpen size={18} />
            </button>
            {TABS.map((t) => {
              const Icono = ICONO_TAB[t]
              return (
                <button
                  key={t}
                  title={`Ver ${t}`}
                  aria-label={`Ver ${t}`}
                  onClick={() => {
                    setTab(t)
                    setAmpliado(false)
                  }}
                >
                  <Icono size={18} />
                  <small className={t === 'hallazgos' && conteo[t] ? 'hay' : ''}>{conteo[t]}</small>
                </button>
              )
            })}
          </aside>
        ) : (
          <aside className="resultados">
            <nav>
              <button className="cerrar" onClick={() => setAmpliado(true)} title="Ocultar panel" aria-label="Ocultar panel">
                <PanelRightClose size={16} />
              </button>
              {TABS.map((t) => {
                const Icono = ICONO_TAB[t]
                return (
                  <button key={t} className={t === tab ? 'on' : ''} onClick={() => setTab(t)}>
                    <Icono size={15} /> {t[0].toUpperCase() + t.slice(1)} <small>{conteo[t]}</small>
                  </button>
                )
              })}
            </nav>
            <div className="tarjetas">
              {tab === 'informe' ? (
                informe ? (
                  <article className="tarjeta">
                    <header>
                      <FileText size={16} className="ico" />
                      <span className="titulo">Informe</span>
                      <BotonDescargar onClick={() => descargar('informe.md', str(informe.datos.markdown))} />
                    </header>
                    <small className="ruta" title={str(informe.datos.key)}>
                      {str(informe.datos.key)}
                    </small>
                    <Md className="informe" texto={str(informe.datos.markdown)} />
                  </article>
                ) : (
                  <p className="vacio">El informe aparece cuando el agente termina.</p>
                )
              ) : de(tab.slice(0, -1)).length ? (
                de(tab.slice(0, -1)).map((e, i) => <Tarjeta key={i} e={e} />)
              ) : (
                <p className="vacio">Todavía no hay {tab}.</p>
              )}
            </div>
          </aside>
        )}
      </main>
    </div>
  )
}
