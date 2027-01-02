import { StrictMode, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/atkinson-hyperlegible-next/index.css'
import '../src/styles.css'
import './gallery.css'
import { Explained } from '../src/ui/explain.tsx'
import { Icon, Mark } from '../src/ui/icons.tsx'
import { plain, weightText } from '../src/units.ts'
import type { PartShape } from '../src/view3d/mesh.ts'
import { readStl } from '../src/view3d/stl.ts'
import { EMPTY_SCENE, FIRST_VIEW, Viewer } from '../src/view3d/viewer.ts'
import { readData, type GalleryData, type GalleryPart } from './data.ts'

const chosenInAddress = () => {
  const text = window.location.hash.slice(1)
  try {
    return decodeURIComponent(text)
  } catch {
    return text
  }
}

function View({ part }: { part: GalleryPart }) {
  const frame = useRef<HTMLDivElement>(null)
  const [viewer, setViewer] = useState<Viewer | null>(null)
  const [shape, setShape] = useState<{ id: string; shape: PartShape } | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [withBattery, setWithBattery] = useState(false)

  useEffect(() => {
    const element = frame.current
    if (!element) return
    let made: Viewer
    try {
      made = new Viewer()
    } catch {
      setProblem('This browser can’t show 3D. Try another one, or download the file.')
      return
    }
    made.canvas.className = 'view-3d'
    made.overlay.className = 'view-lines'
    element.append(made.canvas, made.overlay)
    const fit = () => made.resize(element.clientWidth, element.clientHeight)
    fit()
    const watch = new ResizeObserver(fit)
    watch.observe(element)
    setViewer(made)
    return () => {
      watch.disconnect()
      made.canvas.remove()
      made.overlay.remove()
      made.dispose()
      setViewer(null)
    }
  }, [])

  useEffect(() => {
    let old = false
    setShape(null)
    setProblem(null)
    void fetch(part.stl)
      .then(async (answer) => {
        if (!answer.ok) throw new Error()
        const read = readStl(await answer.arrayBuffer())
        if (!old) setShape({ id: part.id, shape: read })
      })
      .catch(() => !old && setProblem('This part could not be loaded. Check the connection and try again.'))
    return () => {
      old = true
    }
  }, [part])

  useEffect(() => {
    if (!viewer) return
    viewer.show({ ...EMPTY_SCENE, part: shape?.shape ?? null, size: withBattery ? 'battery' : 'none' })
    if (shape) viewer.lookFrom(FIRST_VIEW, false, 1.2)
  }, [viewer, shape, withBattery])

  // Round parts are made of flat triangles here, so more digits would be wrong.
  const size = shape?.shape.box.max.map((value, i) => plain(value - shape.shape.box.min[i]!, 1)).join(' x ')
  return (
    <section className="gallery-stage" aria-label="3D view">
      <div
        ref={frame}
        className="stage-frame"
        role="img"
        tabIndex={0}
        aria-label={`${part.name} in 3D. Arrow keys turn it, plus and minus zoom.`}
        data-ready={shape?.id === part.id}
        onKeyDown={(event) => {
          const move = ({ ArrowLeft: [-0.15, 0, 1], ArrowRight: [0.15, 0, 1], ArrowUp: [0, 0.12, 1], ArrowDown: [0, -0.12, 1], '+': [0, 0, 0.88], '-': [0, 0, 1.14] } as Record<string, [number, number, number]>)[event.key]
          if (!move) return
          event.preventDefault()
          viewer?.turn(...move)
        }}
      />
      {problem && (
        <p className="stage-message" role="alert">
          {problem}
        </p>
      )}
      <div className="gallery-tools">
        <button type="button" className="on-stage" onClick={() => viewer?.lookFrom(FIRST_VIEW, true, 1.2)}>
          <Icon name="home" size={16} /> Reset
        </button>
        <button type="button" className="on-stage" aria-pressed={withBattery} onClick={() => setWithBattery(!withBattery)}>
          <Icon name="size" size={16} /> AA battery for size
        </button>
        <span>{size ? `${size} mm` : problem ? '' : 'Loading'}</span>
      </div>
    </section>
  )
}

function Gallery() {
  const [data, setData] = useState<GalleryData | null>(null)
  const [failed, setFailed] = useState(false)
  const [chosen, setChosen] = useState(chosenInAddress)

  useEffect(() => {
    fetch('parts.json')
      .then((answer) => answer.json())
      .then((found: unknown) => setData(readData(found)))
      .catch(() => setFailed(true))
    const moved = () => setChosen(chosenInAddress())
    window.addEventListener('hashchange', moved)
    return () => window.removeEventListener('hashchange', moved)
  }, [])

  const part = data?.parts.find((other) => other.id === chosen) ?? data?.parts[0]
  return (
    <div className="gallery">
      <header className="gallery-head">
        <div className="brand">
          <Mark />
          <h1>PartWhisper</h1>
        </div>
        {data?.repository && <a href={data.repository}>Get the app</a>}
      </header>
      {part ? (
        <View part={part} />
      ) : (
        <section className="gallery-stage">
          <p className="stage-message" role="status">
            {failed ? 'The list of parts could not be loaded. Try again in a moment.' : data ? 'The first parts are on their way.' : 'Loading the parts'}
          </p>
        </section>
      )}
      {part && (
        <section className="gallery-text">
          <h2>{part.name}</h2>
          <p>
            “<Explained text={part.description} />”
          </p>
          <p className="muted">
            {[part.material, part.weight_g === undefined ? null : weightText(part.weight_g)].filter(Boolean).join(', ')}
          </p>
          {part.facts && part.facts.length > 0 && (
            <ul className="gallery-facts">
              {part.facts.map((fact) => (
                <li key={fact}>
                  <Icon name="check" size={16} /> <span><Explained text={fact} /></span>
                </li>
              ))}
            </ul>
          )}
          <a href={part.stl} download>
            Download the STL file
          </a>
        </section>
      )}
      {data && data.parts.length > 0 && (
        <nav className="gallery-list" aria-label="Parts">
          <h2>All parts</h2>
          <ul>
            {data.parts.map(({ id, name, description }) => (
              <li key={id}>
                <a href={`#${encodeURIComponent(id)}`} aria-current={id === part?.id} onClick={() => window.scrollTo({ top: 0 })}>
                  <strong>{name}</strong>
                  <span>{description}</span>
                </a>
              </li>
            ))}
          </ul>
        </nav>
      )}
      <footer className="gallery-foot">
        <p>Each part started as a sentence. The checks are a rough guide and can’t prove that a part is strong enough for real use.</p>
        {data?.feedback && <a href={data.feedback}>Send feedback on GitHub</a>}
        {data?.anonymous_feedback && <a href={data.anonymous_feedback}>Send feedback anonymously</a>}
        <a href="licenses.txt">Licenses of the software in this page</a>
      </footer>
    </div>
  )
}

createRoot(document.getElementById('gallery')!).render(
  <StrictMode>
    <Gallery />
  </StrictMode>,
)
