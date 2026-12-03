import Markdown, { defaultUrlTransform } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { urlArchivo } from './api'

// Markdown del agente: sin HTML crudo (react-markdown lo ignora); keys de Garage (aspm/...) a /aspm/archivo
const url = (u: string) => (u.startsWith('aspm/') ? urlArchivo(u) : defaultUrlTransform(u))

export default function Md({ texto, className = '' }: { texto: string; className?: string }) {
  return (
    <div className={`md ${className}`}>
      <Markdown
        remarkPlugins={[remarkGfm]}
        urlTransform={url}
        components={{ a: ({ node: _, ...p }) => <a {...p} target="_blank" rel="noopener noreferrer" /> }}
      >
        {texto}
      </Markdown>
    </div>
  )
}
