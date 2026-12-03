import { useState } from 'react'
import { Moon, Sun } from 'lucide-react'

// Sin eleccion guardada sigue prefers-color-scheme; al tocar el boton queda fijo en data-theme
type Tema = 'claro' | 'oscuro'

function guardado(): Tema | null {
  try {
    const t = localStorage.getItem('tema')
    return t === 'claro' || t === 'oscuro' ? t : null
  } catch {
    return null
  }
}

const delSistema = (): Tema => (matchMedia('(prefers-color-scheme: dark)').matches ? 'oscuro' : 'claro')

export function aplicarTema(t: Tema | null = guardado()) {
  if (t) document.documentElement.dataset.theme = t === 'claro' ? 'light' : 'dark'
}

export default function BotonTema() {
  const [tema, setTema] = useState<Tema>(() => guardado() ?? delSistema())
  const cambiar = () => {
    const t = tema === 'claro' ? 'oscuro' : 'claro'
    setTema(t)
    aplicarTema(t)
    try {
      localStorage.setItem('tema', t)
    } catch {
      /* sin storage: el tema dura lo que la pestaña */
    }
  }
  const otro = tema === 'claro' ? 'oscuro' : 'claro'
  return (
    <button type="button" className="tema" onClick={cambiar} title={`Cambiar a modo ${otro}`} aria-label={`Cambiar a modo ${otro}`}>
      <Sun size={15} className={tema === 'claro' ? 'on' : ''} />
      <Moon size={15} className={tema === 'oscuro' ? 'on' : ''} />
    </button>
  )
}
