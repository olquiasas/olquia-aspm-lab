import { useEffect, useRef, useState } from 'react'
import RFB from '@novnc/novnc'
import { Maximize, Minimize, PanelRightClose, PanelRightOpen } from 'lucide-react'

type Estado = 'conectando' | 'vivo' | 'caido'
const ETIQUETA: Record<Estado, string> = { conectando: 'Conectando…', vivo: 'En vivo', caido: 'Sin señal' }

// Pantalla del navegador del agente (noVNC embebido, solo lectura). Se reconecta sola:
// `make aspm-reset` reinicia aspm-browser y la conexion se cae.
type Props = { wsUrl: string; ampliado: boolean; onAmpliar: () => void }

export default function Vivo({ wsUrl, ampliado, onAmpliar }: Props) {
  const pantalla = useRef<HTMLDivElement>(null)
  const ventana = useRef<HTMLDivElement>(null)
  const [estado, setEstado] = useState<Estado>('conectando')
  const [completa, setCompleta] = useState(false)

  useEffect(() => {
    const cambio = () => setCompleta(document.fullscreenElement === ventana.current)
    document.addEventListener('fullscreenchange', cambio)
    return () => document.removeEventListener('fullscreenchange', cambio)
  }, [])
  const alternarCompleta = () => {
    if (document.fullscreenElement) void document.exitFullscreen()
    else void ventana.current?.requestFullscreen()
  }

  useEffect(() => {
    let activo = true
    let rfb: RFB | null = null
    let reintento = 0
    const conectar = () => {
      if (!activo || !pantalla.current) return
      setEstado('conectando')
      rfb = new RFB(pantalla.current, wsUrl)
      rfb.viewOnly = true
      rfb.scaleViewport = true
      rfb.background = 'transparent'
      rfb.addEventListener('connect', () => setEstado('vivo'))
      rfb.addEventListener('disconnect', () => {
        if (!activo) return
        setEstado('caido')
        reintento = window.setTimeout(conectar, 2000)
      })
    }
    conectar()
    return () => {
      activo = false
      clearTimeout(reintento)
      rfb?.disconnect()
    }
  }, [wsUrl])

  return (
    <div className="marco">
      <div className="ventana" ref={ventana}>
        <div className="cromo">
          <span className="puntos">
            <i />
            <i />
            <i />
          </span>
          <span>Navegador del agente</span>
          <span className={`senal ${estado}`}>
            <i /> {ETIQUETA[estado]}
          </span>
          {!completa && (
            <button className="icono" onClick={onAmpliar} title={ampliado ? 'Mostrar resultados' : 'Ampliar'}>
              {ampliado ? <PanelRightOpen size={14} /> : <PanelRightClose size={14} />}
            </button>
          )}
          <button className="icono" onClick={alternarCompleta} title={completa ? 'Salir (Esc)' : 'Pantalla completa'}>
            {completa ? <Minimize size={14} /> : <Maximize size={14} />}
          </button>
        </div>
        {/* noVNC escribe su canvas dentro del div del ref: React no le pone hijos */}
        <div className="pantalla" onDoubleClick={alternarCompleta}>
          <div className="rfb" ref={pantalla} />
          {estado !== 'vivo' && <p className="aviso">{ETIQUETA[estado]}</p>}
        </div>
      </div>
    </div>
  )
}
