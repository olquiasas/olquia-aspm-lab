// @novnc/novnc no publica tipos: solo lo que usa Vivo.tsx
declare module '@novnc/novnc' {
  export default class RFB extends EventTarget {
    constructor(target: HTMLElement, url: string)
    viewOnly: boolean
    scaleViewport: boolean
    background: string
    disconnect(): void
  }
}
