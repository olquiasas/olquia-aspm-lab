import { useEffect, useState } from 'react'
import Consola from './Consola'
import Proyectos from './Proyectos'

// Rutas por hash: #/ proyectos, #/p/<id> prueba nueva, #/p/<id>/c/<thread> conversacion guardada
function leer() {
  const m = location.hash.match(/^#\/p\/(\d+)(?:\/c\/([\w-]+))?/)
  return m ? { proyecto: Number(m[1]), thread: m[2] ?? null } : null
}

export default function App() {
  const [ruta, setRuta] = useState(leer)
  useEffect(() => {
    const cambio = () => setRuta(leer())
    window.addEventListener('hashchange', cambio)
    return () => window.removeEventListener('hashchange', cambio)
  }, [])
  if (!ruta) return <Proyectos />
  // key: cambiar de conversacion monta una consola limpia
  return <Consola key={`${ruta.proyecto}/${ruta.thread ?? 'nueva'}`} proyectoId={ruta.proyecto} threadInicial={ruta.thread} />
}
