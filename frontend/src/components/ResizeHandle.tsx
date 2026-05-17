import { useCallback, useRef } from 'react'

interface Props {
  side: 'left' | 'right'
  onResize: (delta: number) => void
}

export default function ResizeHandle({ side, onResize }: Props) {
  const startX = useRef(0)
  const dragging = useRef(false)

  const onPointerDown = useCallback((e: React.PointerEvent) => {
    e.preventDefault()
    startX.current = e.clientX
    dragging.current = true
    ;(e.target as HTMLElement).setPointerCapture(e.pointerId)
    document.body.style.cursor = 'col-resize'
    document.body.style.userSelect = 'none'
  }, [])

  const onPointerMove = useCallback((e: React.PointerEvent) => {
    if (!dragging.current) return
    const dx = e.clientX - startX.current
    if (dx !== 0) {
      onResize(side === 'left' ? dx : -dx)
      startX.current = e.clientX
    }
  }, [onResize, side])

  const onPointerUp = useCallback(() => {
    dragging.current = false
    document.body.style.cursor = ''
    document.body.style.userSelect = ''
  }, [])

  return (
    <div
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      className="shrink-0 w-1 cursor-col-resize hover:bg-brand/30 active:bg-brand/50 transition-colors"
    />
  )
}
