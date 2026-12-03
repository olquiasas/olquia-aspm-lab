import { Client } from '@langchain/langgraph-sdk'

// Rutas propias del server (app/api.py): proyectos, conversaciones, eventos y archivos.
export const API_URL = import.meta.env.VITE_QA_API_URL ?? 'http://127.0.0.1:2024'

export type Conversacion = { thread_id: string; titulo: string; creada: string; hallazgos: number }
export type Proyecto = {
  id: number
  nombre: string
  url: string
  contexto: string
  pruebas_activas?: boolean
  creado: string
  conversaciones?: Conversacion[] | number
  acceso?: boolean
  acceso_usuario?: string
}
export type EventoQA = { qa_evento: string; prueba_id: string; datos: Record<string, unknown> }

async function pedir<T>(ruta: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API_URL}${ruta}`, {
    ...init,
    headers: init?.body ? { 'content-type': 'application/json' } : undefined,
  })
  const d = await r.json()
  if (!r.ok) throw new Error(d?.error ?? `HTTP ${r.status}`)
  return d as T
}

export const api = {
  proyectos: () => pedir<Proyecto[]>('/qa/proyectos'),
  proyecto: (id: number) => pedir<Proyecto & { conversaciones: Conversacion[] }>(`/qa/proyectos/${id}`),
  crearProyecto: (p: { nombre: string; url: string; contexto: string; pruebas_activas: boolean }) =>
    pedir<Proyecto>('/qa/proyectos', { method: 'POST', body: JSON.stringify(p) }),
  editarProyecto: (id: number, p: { nombre: string; url: string; contexto: string; pruebas_activas: boolean }) =>
    pedir<Proyecto>(`/qa/proyectos/${id}`, { method: 'PATCH', body: JSON.stringify(p) }),
  // Primero los hilos de LangGraph (se pierde la lista al borrar el proyecto); uno ya borrado no frena.
  borrarProyecto: async (id: number) => {
    const { conversaciones } = await api.proyecto(id)
    const lg = new Client({ apiUrl: API_URL })
    await Promise.allSettled(conversaciones.map((c) => lg.threads.delete(c.thread_id)))
    return pedir(`/qa/proyectos/${id}`, { method: 'DELETE' })
  },
  agregarConversacion: (proyectoId: number, thread_id: string, titulo: string) =>
    pedir(`/qa/proyectos/${proyectoId}/conversaciones`, {
      method: 'POST',
      body: JSON.stringify({ thread_id, titulo }),
    }),
  // La clave va solo al backend: ninguna respuesta la devuelve y nunca entra al chat.
  guardarAcceso: (id: number, usuario: string, clave: string) =>
    pedir(`/qa/proyectos/${id}/acceso`, { method: 'PUT', body: JSON.stringify({ usuario, clave }) }),
  borrarAcceso: (id: number) => pedir(`/qa/proyectos/${id}/acceso`, { method: 'DELETE' }),
  // Antes de cada mensaje: e2e usa la credencial de este proyecto (o ninguna)
  activar: (id: number) => pedir(`/qa/proyectos/${id}/activar`, { method: 'POST' }),
  eventos: (threadId: string) => pedir<EventoQA[]>(`/qa/conversaciones/${threadId}/eventos`),
}

export const urlArchivo = (key: string) => `${API_URL}/qa/archivo?key=${encodeURIComponent(key)}`
