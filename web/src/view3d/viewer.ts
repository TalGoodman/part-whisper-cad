import * as THREE from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { CUT, LEFT_OUT, LOOKS, OVERHANG, STRESS_STEPS, TAPE, type LookName } from './colors.ts'
import type { DimensionLine } from '../api/schema.ts'
import { layoutDimensions, type DimensionWish, type DrawnDimension } from './dimensions.ts'
import { bent, boxOf, center, isHidden, joinBoxes, radius, smoothNormals, type Box, type PartShape, type StressShape, type Vec3 } from './mesh.ts'
import { t } from '../i18n/text.ts'
import { drawDimensions, drawNotes, setDimensionFont, type Note } from './overlay.ts'
import { gridLines, gridStep, matShape, sizeObject, type SizeObject } from './props.ts'

export type ViewMode = 'normal' | 'stress' | 'bending' | 'print' | 'cut' | 'compare'

/** Everything the 3D view shows. It is replaced as a whole when something changes. */
export interface Scene {
  part: PartShape | null
  mode: ViewMode
  /** The older version, for before/after */
  before: PartShape | null
  stress: StressShape | null
  exaggeration: number
  /** Direction that points up while printing */
  printUp: Vec3 | null
  /** Triangles of the part that hang over */
  overhang: Uint32Array | null
  bed: Vec3
  cut: { axis: 0 | 1 | 2; share: number; flip: boolean }
  /** Names of the faces that the chosen slider changes */
  faces: ReadonlySet<string>
  dimensions: DimensionWish[]
  /** Parameters whose dimensions are marked */
  active: ReadonlySet<string>
  weakSpot: Vec3 | null
  size: SizeObject
  /** The sliders are ahead of the shape, or the newest sizes can't be built */
  faded: boolean
}

export const EMPTY_SCENE: Scene = {
  part: null,
  mode: 'normal',
  before: null,
  stress: null,
  exaggeration: 1,
  printUp: null,
  overhang: null,
  bed: [220, 220, 250],
  cut: { axis: 0, share: 0.5, flip: false },
  faces: new Set(),
  dimensions: [],
  active: new Set(),
  weakSpot: null,
  size: 'none',
  faded: false,
}

export interface ViewerOptions {
  look?: LookName
  /** Flat view without perspective, for pictures with dimensions */
  flat?: boolean
  /** Without mouse and touch control */
  still?: boolean
  mat?: boolean
}

/** Where the camera stands at first: in front, a little to the right and above. */
export const FIRST_VIEW: Vec3 = [0.62, -1, 0.62]

const STRIPES = {
  overhang: 'mod(gl_FragCoord.x + gl_FragCoord.y, 10.0) < 3.0',
  cut: 'mod(gl_FragCoord.x - gl_FragCoord.y, 9.0) < 1.6',
}

/** Adds stripes, so that a marked surface differs by pattern and not only by color. */
function striped(material: THREE.Material, rule: string, strength: number): void {
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      '#include <dithering_fragment>',
      `#include <dithering_fragment>\nif (${rule}) gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(1.0), ${strength.toFixed(2)});`,
    )
  }
  material.customProgramCacheKey = () => rule + strength
}

/** Shows the layers of a printed part. `up` is the print direction in the coordinates of the part. */
function layered(material: THREE.Material, up: Vec3, height: number): void {
  material.onBeforeCompile = (shader) => {
    shader.uniforms.layerUp = { value: new THREE.Vector3(...up) }
    shader.uniforms.layerHeight = { value: height }
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nuniform vec3 layerUp;\nvarying float vLayer;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvLayer = dot(position, layerUp);')
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform float layerHeight;\nvarying float vLayer;')
      .replace(
        '#include <dithering_fragment>',
        '#include <dithering_fragment>\nfloat layer = fract(vLayer / layerHeight);\ngl_FragColor.rgb *= 1.0 - 0.13 * smoothstep(0.55, 0.95, layer);',
      )
  }
  material.customProgramCacheKey = () => 'layers'
}

function stressTexture(): THREE.DataTexture {
  const data = new Uint8Array(STRESS_STEPS.length * 2 * 4)
  const write = (x: number, y: number, color: string) => {
    const value = Number.parseInt(color.slice(1), 16)
    data.set([value >> 16, (value >> 8) & 255, value & 255, 255], (y * STRESS_STEPS.length + x) * 4)
  }
  STRESS_STEPS.forEach((color, x) => {
    write(x, 0, color)
    write(x, 1, LEFT_OUT)
  })
  const texture = new THREE.DataTexture(data, STRESS_STEPS.length, 2)
  texture.colorSpace = THREE.SRGBColorSpace
  texture.needsUpdate = true
  return texture
}

const geometry = (positions: Float32Array, normals?: Float32Array): THREE.BufferGeometry => {
  const made = new THREE.BufferGeometry()
  made.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  if (normals) made.setAttribute('normal', new THREE.BufferAttribute(normals, 3))
  return made
}

/** The 3D view. It draws only when something changed, so an idle app needs no graphics power. */
export class Viewer {
  readonly canvas: HTMLCanvasElement
  readonly overlay: HTMLCanvasElement
  onPick: ((parameter: string | null, click: boolean) => void) | null = null
  #renderer: THREE.WebGLRenderer
  #scene = new THREE.Scene()
  #camera: THREE.PerspectiveCamera | THREE.OrthographicCamera
  #controls: OrbitControls | null = null
  #content: THREE.Group | null = null
  #stage: THREE.Group | null = null
  #stageKey = ''
  #partGroup = new THREE.Group()
  #sun: THREE.DirectionalLight
  #look: LookName
  #options: ViewerOptions
  #shown: Scene = EMPTY_SCENE
  #drawn: DrawnDimension[] = []
  #notes: { at: THREE.Vector3; text: string; pin: boolean }[] = []
  #width = 1
  #height = 1
  #ratio = 1
  #frame = 0
  #flight = 0
  #stress = stressTexture()
  /** What `lookFrom` fitted into the free area, until the user moves the camera. */
  #fitted: { way: THREE.Vector3; room: number } | null = null
  /** The mouse or a finger holds the camera. */
  #held = false
  #home = { target: new THREE.Vector3(), radius: 50 }
  #hovered: string | null = null
  #room = { top: 0, bottom: 0 }

  constructor(options: ViewerOptions = {}) {
    this.#options = options
    this.#look = options.look ?? 'mat'
    this.canvas = document.createElement('canvas')
    this.overlay = document.createElement('canvas')
    this.#renderer = new THREE.WebGLRenderer({ canvas: this.canvas, antialias: true, alpha: false })
    this.#renderer.localClippingEnabled = true
    this.#renderer.shadowMap.enabled = true
    this.#renderer.shadowMap.type = THREE.PCFShadowMap
    this.#scene.background = new THREE.Color(LOOKS[this.#look].background)
    this.#camera = options.flat ? new THREE.OrthographicCamera() : new THREE.PerspectiveCamera(32, 1, 0.1, 10000)
    this.#camera.up.set(0, 0, 1)
    this.#scene.add(new THREE.HemisphereLight('#ffffff', '#8fa59b', 1.7))
    this.#sun = new THREE.DirectionalLight('#fffaf0', 2.1)
    this.#sun.castShadow = true
    this.#sun.shadow.mapSize.set(1024, 1024)
    this.#sun.shadow.intensity = 0.45
    this.#sun.shadow.bias = -0.0004
    this.#scene.add(this.#sun, this.#sun.target)
    const fill = new THREE.DirectionalLight('#dfeaff', 0.55)
    fill.position.set(1, -0.4, 0.3)
    this.#scene.add(fill)
    if (!options.still) {
      this.#controls = new OrbitControls(this.#camera, this.canvas)
      this.#controls.enableDamping = false
      this.#controls.addEventListener('start', () => {
        this.#held = true
        // A flight that is stopped halfway leaves the camera where nothing was fitted.
        if (this.#flight) this.#fitted = null
        this.#land()
      })
      this.#controls.addEventListener('change', () => {
        // A click without a movement does not choose another view.
        if (this.#held) this.#fitted = null
        this.#requestFrame()
      })
      this.#controls.addEventListener('end', () => {
        this.#held = false
      })
      this.canvas.addEventListener('pointermove', this.#move)
      this.canvas.addEventListener('pointerleave', this.#leave)
      this.canvas.addEventListener('click', this.#click)
    }
    this.canvas.addEventListener('webglcontextrestored', () => this.#requestFrame())
  }

  dispose(): void {
    this.#fitted = null
    cancelAnimationFrame(this.#frame)
    this.#land()
    this.#controls?.dispose()
    this.#clear(this.#content)
    this.#clear(this.#stage)
    this.#stress.dispose()
    this.#renderer.dispose()
    this.#renderer.forceContextLoss()
  }

  #clear(group: THREE.Object3D | null): void {
    if (!group) return
    group.removeFromParent()
    group.traverse((object) => {
      if (object instanceof THREE.Mesh || object instanceof THREE.LineSegments) {
        ;(object.geometry as THREE.BufferGeometry).dispose()
        const materials = object.material as THREE.Material | THREE.Material[]
        for (const material of Array.isArray(materials) ? materials : [materials]) material.dispose()
      }
    })
  }

  // ------------------------------------------------------------------ size and camera

  resize(width: number, height: number, ratio = Math.min(window.devicePixelRatio || 1, 2)): void {
    if (width < 1 || height < 1) return
    const isNew = this.#width !== width || this.#height !== height
    this.#width = width
    this.#height = height
    this.#ratio = ratio
    this.#renderer.setPixelRatio(ratio)
    this.#renderer.setSize(width, height, false)
    this.overlay.width = Math.round(width * ratio)
    this.overlay.height = Math.round(height * ratio)
    this.#frameCamera()
    if (isNew) this.#fitAgain()
    this.#requestFrame()
  }

  /** Space at the top and the bottom that controls cover. The part is shown in what is left. */
  setRoom(top: number, bottom: number): void {
    if (this.#room.top === top && this.#room.bottom === bottom) return
    this.#room = { top, bottom }
    this.#frameCamera()
    this.#fitAgain()
    this.#requestFrame()
  }

  #frameCamera(): void {
    if (!(this.#camera instanceof THREE.PerspectiveCamera)) return
    this.#camera.aspect = this.#width / this.#height
    this.#camera.setViewOffset(this.#width, this.#height, 0, (this.#room.bottom - this.#room.top) / 2, this.#width, this.#height)
    this.#camera.updateProjectionMatrix()
  }

  /**
   * The free area has another size: the window, a bar above the view or the controls over it, also when
   * a font arrives late. The part is fitted into it again, unless the user has moved the camera.
   */
  #fitAgain(): void {
    if (this.#fitted) this.lookFrom(this.#fitted.way.toArray(), this.#flight !== 0, this.#fitted.room)
  }

  /** Ends a flight of the camera where it is. */
  #land(): void {
    cancelAnimationFrame(this.#flight)
    this.#flight = 0
  }

  /** Looks at the whole part from a direction. Without a direction the current one is kept. */
  lookFrom(direction: Vec3 | null, animate = false, room = 1.28): void {
    const { target, radius: size } = this.#home
    const from = this.#camera.position.clone()
    const oldTarget = this.#controls?.target.clone() ?? target.clone()
    const way = direction ? new THREE.Vector3(...direction) : (this.#fitted?.way.clone() ?? from.clone().sub(oldTarget))
    if (way.lengthSq() < 1e-9) way.set(...FIRST_VIEW)
    way.normalize()
    this.#fitted = { way: way.clone(), room }
    // Straight from above the camera needs a hint where the top of the picture is.
    if (Math.abs(way.z) > 0.9999) way.add(new THREE.Vector3(0, -0.0005, 0)).normalize()
    let distance = size * 4
    if (this.#camera instanceof THREE.PerspectiveCamera) {
      const half = THREE.MathUtils.degToRad(this.#camera.fov / 2)
      const free = Math.max(0.35, 1 - (this.#room.top + this.#room.bottom) / this.#height)
      const narrow = Math.atan(Math.tan(half) * Math.min(free, this.#camera.aspect))
      distance = (size / Math.sin(narrow)) * room
    }
    const to = target.clone().addScaledVector(way, distance)
    const place = (position: THREE.Vector3, look: THREE.Vector3) => {
      this.#camera.position.copy(position)
      if (this.#controls) {
        this.#controls.target.copy(look)
        this.#controls.update()
      } else this.#camera.lookAt(look)
      this.#requestFrame()
    }
    this.#camera.near = Math.max(0.05, distance / 200)
    this.#camera.far = distance * 30
    if (this.#camera instanceof THREE.OrthographicCamera) {
      // As large as the outline allows, with space for dimension lines around it.
      const { min, max } = this.#shown.part?.box ?? { min: [-size, -size, -size], max: [size, size, size] }
      const right = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 0, 1), way).normalize()
      const over = new THREE.Vector3().crossVectors(way, right)
      const reach = (axis: THREE.Vector3) => axis.toArray().reduce((sum, v, i) => sum + (Math.abs(v) * (max[i]! - min[i]!)) / 2, 0) + size * (room - 1)
      const tall = Math.max(reach(over), (reach(right) * this.#height) / this.#width)
      const wide = (tall * this.#width) / this.#height
      Object.assign(this.#camera, { left: -wide, right: wide, top: tall, bottom: -tall })
    }
    this.#camera.updateProjectionMatrix()
    this.#land()
    if (!animate || matchMedia('(prefers-reduced-motion: reduce)').matches) return place(to, target)
    const begin = performance.now()
    const fly = (now: number) => {
      const t = Math.min(1, (now - begin) / 380)
      const k = 1 - (1 - t) ** 3
      // Around the part, not through it.
      const a = from.clone().sub(oldTarget)
      const b = to.clone().sub(target)
      const length = THREE.MathUtils.lerp(a.length(), b.length(), k)
      const turn = new THREE.Quaternion().setFromUnitVectors(a.clone().normalize(), b.clone().normalize())
      const step = a.clone().normalize().applyQuaternion(new THREE.Quaternion().slerp(turn, k))
      const look = oldTarget.clone().lerp(target, k)
      place(look.clone().addScaledVector(step, length), look)
      this.#flight = t < 1 ? requestAnimationFrame(fly) : 0
    }
    this.#flight = requestAnimationFrame(fly)
  }

  /** Turns or zooms by keyboard. */
  turn(around: number, up: number, zoom = 1): void {
    this.#fitted = null
    this.#land()
    const target = this.#controls?.target ?? this.#home.target
    const way = new THREE.Spherical().setFromVector3(
      this.#camera.position.clone().sub(target).applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), new THREE.Vector3(0, 1, 0))),
    )
    way.theta += around
    way.phi = THREE.MathUtils.clamp(way.phi - up, 0.02, Math.PI - 0.02)
    way.radius *= zoom
    const back = new THREE.Vector3().setFromSpherical(way).applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), new THREE.Vector3(0, 0, 1)))
    this.#camera.position.copy(target).add(back)
    if (this.#controls) this.#controls.update()
    else this.#camera.lookAt(target)
    this.#requestFrame()
  }

  get cameraWay(): Vec3 {
    const way = this.#camera.position.clone().sub(this.#controls?.target ?? this.#home.target).normalize()
    return [way.x, way.y, way.z]
  }

  // ------------------------------------------------------------------ content

  show(scene: Scene): void {
    this.#shown = scene
    this.#clear(this.#content)
    this.#notes = []
    const content = new THREE.Group()
    this.#content = content
    this.#partGroup = new THREE.Group()
    content.add(this.#partGroup)
    this.#scene.add(content)
    const { part, mode } = scene
    if (!part) {
      this.#requestFrame()
      return
    }
    let box = part.box
    if (mode === 'stress' && scene.stress) this.#addStress(scene.stress, scene, 0)
    else if (mode === 'bending' && scene.stress) box = joinBoxes(box, this.#addStress(scene.stress, scene, scene.exaggeration))
    else if (mode === 'cut') this.#addCut(part, scene)
    else this.#addPart(part, scene)
    if (mode === 'compare' && scene.before) {
      this.#addBefore(scene.before)
      box = joinBoxes(box, scene.before.box)
    }
    if (mode === 'print' && scene.printUp) box = this.#standOnBed(part, scene.printUp)
    this.#addStage(box, scene)
    this.#requestFrame()
  }

  #partMaterial(faded: boolean): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({
      color: LOOKS[this.#look].part,
      roughness: 0.62,
      vertexColors: true,
      side: THREE.DoubleSide,
      transparent: faded,
      opacity: faded ? 0.45 : 1,
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    })
  }

  #partGeometry(part: PartShape, faces: ReadonlySet<string>): THREE.BufferGeometry {
    const made = geometry(part.positions, part.normals)
    const marked = part.faceNames.map((name) => name !== '' && faces.has(name))
    // Brighter than white paint allows, so that the yellow also stays yellow on the shaded side.
    const tape = new THREE.Color(TAPE).multiplyScalar(1.55)
    const colors = new Float32Array(part.positions.length).fill(1)
    for (let t = 0; t < part.faces.length; t++) {
      if (!marked[part.faces[t]!]) continue
      for (let c = 0; c < 3; c++) colors.set([tape.r, tape.g, tape.b], (t * 3 + c) * 3)
    }
    made.setAttribute('color', new THREE.BufferAttribute(colors, 3))
    return made
  }

  #edges(positions: Float32Array, opacity = 1, color: string = LOOKS[this.#look].edge, planes: THREE.Plane[] = []): THREE.LineSegments {
    return new THREE.LineSegments(
      geometry(positions),
      new THREE.LineBasicMaterial({ color, transparent: opacity < 1, opacity, clippingPlanes: planes }),
    )
  }

  #addPart(part: PartShape, scene: Scene): void {
    const material = this.#partMaterial(scene.faded)
    const printing = scene.mode === 'print' && scene.printUp
    if (printing) layered(material, scene.printUp!, Math.max(0.6, radius(part.box) / 30))
    const mesh = new THREE.Mesh(this.#partGeometry(part, scene.faces), material)
    mesh.castShadow = !scene.faded
    mesh.receiveShadow = !scene.faded
    this.#partGroup.add(mesh, this.#edges(part.edges, scene.faded ? 0.35 : 1))
    if (printing && scene.overhang?.length) {
      const positions = new Float32Array(scene.overhang.length * 9)
      const normals = new Float32Array(scene.overhang.length * 9)
      scene.overhang.forEach((t, i) => {
        positions.set(part.positions.subarray(t * 9, t * 9 + 9), i * 9)
        normals.set(part.normals.subarray(t * 9, t * 9 + 9), i * 9)
      })
      const marked = new THREE.MeshStandardMaterial({ color: OVERHANG, roughness: 0.8, side: THREE.DoubleSide })
      striped(marked, STRIPES.overhang, 0.75)
      this.#partGroup.add(new THREE.Mesh(geometry(positions, normals), marked))
    }
  }

  #addStress(shape: StressShape, scene: Scene, factor: number): Box {
    const positions = factor ? bent(shape, factor) : shape.positions
    const made = geometry(positions, smoothNormals(positions))
    made.setAttribute('uv', new THREE.BufferAttribute(shape.colors, 2))
    const material = new THREE.MeshStandardMaterial({
      map: this.#stress,
      roughness: 0.75,
      side: THREE.DoubleSide,
      transparent: scene.faded,
      opacity: scene.faded ? 0.45 : 1,
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    })
    const mesh = new THREE.Mesh(made, material)
    mesh.castShadow = true
    this.#partGroup.add(mesh)
    if (scene.part) this.#partGroup.add(factor ? this.#edges(scene.part.edges, 0.75, LOOKS[this.#look].line) : this.#edges(scene.part.edges, 0.55))
    if (scene.weakSpot && !factor) this.#notes.push({ at: new THREE.Vector3(...scene.weakSpot), text: t('weakSpot'), pin: true })
    return factor ? boxOf(positions) : shape.box
  }

  #addCut(part: PartShape, scene: Scene): void {
    const { axis, share, flip } = scene.cut
    const at = part.box.min[axis] + (part.box.max[axis] - part.box.min[axis]) * share
    const sign = flip ? 1 : -1
    const normal = new THREE.Vector3().setComponent(axis, sign)
    const planes = [new THREE.Plane(normal, -sign * at)]
    const outside = this.#partMaterial(scene.faded)
    outside.side = THREE.FrontSide
    outside.clippingPlanes = planes
    // The part is closed, so wherever its inner side can be seen, the view looks into solid material.
    const inside = new THREE.MeshBasicMaterial({ color: CUT, side: THREE.BackSide, clippingPlanes: planes })
    striped(inside, STRIPES.cut, 0.45)
    const made = this.#partGeometry(part, scene.faces)
    this.#partGroup.add(new THREE.Mesh(made, outside), new THREE.Mesh(made, inside), this.#edges(part.edges, 1, LOOKS[this.#look].edge, planes))
  }

  #addBefore(before: PartShape): void {
    const color = LOOKS[this.#look].ghost
    const material = new THREE.MeshStandardMaterial({
      color,
      transparent: true,
      opacity: 0.38,
      depthWrite: false,
      roughness: 0.9,
      polygonOffset: true,
      polygonOffsetFactor: 3,
      polygonOffsetUnits: 3,
    })
    const mesh = new THREE.Mesh(geometry(before.positions, before.normals), material)
    mesh.renderOrder = 2
    const lines = this.#edges(before.edges, 0.9, color)
    lines.renderOrder = 3
    this.#partGroup.add(mesh, lines)
  }

  /** Turns the part so that the print direction points up. Returns its new box. */
  #standOnBed(part: PartShape, up: Vec3): Box {
    const turn = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(...up).normalize(), new THREE.Vector3(0, 0, 1))
    const turned = new THREE.Box3()
    const point = new THREE.Vector3()
    for (let i = 0; i < part.positions.length; i += 3) turned.expandByPoint(point.fromArray(part.positions, i).applyQuaternion(turn))
    this.#partGroup.quaternion.copy(turn)
    const middle = turned.getCenter(new THREE.Vector3())
    this.#partGroup.position.set(-middle.x, -middle.y, -turned.min.z)
    this.#partGroup.updateMatrixWorld(true)
    turned.translate(this.#partGroup.position)
    return { min: turned.min.toArray(), max: turned.max.toArray() }
  }

  // ------------------------------------------------------------------ mat, print bed and things for size

  #addStage(box: Box, scene: Scene): void {
    const size = radius(box)
    const middle = center(box)
    this.#home = { target: new THREE.Vector3(...middle), radius: size }
    const printing = scene.mode === 'print'
    let seen = box
    const objects = scene.size === 'none' || printing ? null : sizeObject(scene.size)
    if (objects) {
      const x = box.max[0] + size * 0.3 + objects.width / 2
      objects.object.position.set(x, box.min[1] + objects.depth / 2, box.min[2])
      this.#content!.add(objects.object)
      this.#notes.push({ at: new THREE.Vector3(x, box.min[1] - 3, box.min[2]), text: objects.label, pin: false })
      seen = joinBoxes(box, { min: [box.min[0], box.min[1], box.min[2]], max: [x + objects.width / 2, box.min[1] + objects.depth, box.min[2] + objects.height] })
      this.#home = { target: new THREE.Vector3(...center(seen)), radius: radius(seen) }
    }
    const light = new THREE.Vector3(-0.45, -0.75, 1.25).normalize()
    this.#sun.target.position.set(...middle)
    this.#sun.position.set(...middle).addScaledVector(light, size * 5)
    this.#sun.shadow.normalBias = size * 0.012
    const shadow = this.#sun.shadow.camera
    Object.assign(shadow, { left: -size * 1.6, right: size * 1.6, top: size * 1.6, bottom: -size * 1.6, near: size, far: size * 10 })
    shadow.updateProjectionMatrix()
    if (this.#options.mat === false) return

    const step = gridStep(size)
    const round = (value: number) => Math.ceil(value / (step * 5)) * step * 5
    const width = printing ? scene.bed[0] : round(radius(seen) * 4)
    const depth = printing ? scene.bed[1] : round(size * 3.4)
    const key = [width, depth, step, printing].join()
    if (key !== this.#stageKey) {
      this.#clear(this.#stage)
      this.#stageKey = key
      this.#stage = this.#makeStage(width, depth, step)
      this.#scene.add(this.#stage)
    }
    // Lines of the mat stay on full steps, so that the grid can be read like a ruler.
    const snap = (value: number) => (printing ? value : Math.round(value / step) * step)
    this.#stage!.position.set(snap(center(seen)[0]), snap(middle[1]), box.min[2] - size * 0.002)
  }

  #makeStage(width: number, depth: number, step: number): THREE.Group {
    const colors = LOOKS[this.#look]
    const stage = new THREE.Group()
    const mat = new THREE.Mesh(matShape(width, depth, step * 0.8), new THREE.MeshBasicMaterial({ color: colors.mat, polygonOffset: true, polygonOffsetFactor: 4, polygonOffsetUnits: 4 }))
    const shade = new THREE.Mesh(matShape(width, depth, step * 0.8), new THREE.ShadowMaterial({ opacity: this.#look === 'mat' ? 0.55 : 0.22, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2 }))
    shade.receiveShadow = true
    const { thin, strong } = gridLines(width, depth, step)
    stage.add(
      mat,
      shade,
      new THREE.LineSegments(thin, new THREE.LineBasicMaterial({ color: colors.grid, transparent: true, opacity: 0.55 })),
      new THREE.LineSegments(strong, new THREE.LineBasicMaterial({ color: colors.gridStrong, transparent: true, opacity: 0.7 })),
    )
    return stage
  }

  get gridStep(): number {
    return this.#shown.part ? gridStep(radius(this.#shown.part.box)) : 10
  }

  // ------------------------------------------------------------------ drawing

  #requestFrame(): void {
    if (this.#options.still || this.#frame) return
    this.#frame = requestAnimationFrame(() => {
      this.#frame = 0
      this.draw()
    })
  }

  /** False when both ends of a dimension lie behind the part or in the piece that is cut away. */
  #canBeSeen(part: PartShape, { start, end }: DimensionLine): boolean {
    const { mode, cut } = this.#shown
    if (mode === 'cut') {
      const { axis, share, flip } = cut
      const at = part.box.min[axis] + (part.box.max[axis] - part.box.min[axis]) * share
      return [start, end].every((point) => (flip ? point[axis] >= at - 1e-3 : point[axis] <= at + 1e-3))
    }
    if (this.#options.flat) return true
    const eye = this.#partGroup.worldToLocal(this.#camera.position.clone()).toArray()
    return !isHidden(part, start, eye) || !isHidden(part, end, eye)
  }

  #project = (point: Vec3): { x: number; y: number; visible: boolean } => {
    const seen = new THREE.Vector3(...point).applyMatrix4(this.#partGroup.matrixWorld).project(this.#camera)
    return { x: ((seen.x + 1) / 2) * this.#width, y: ((1 - seen.y) / 2) * this.#height, visible: seen.z < 1 }
  }

  draw(): void {
    this.#scene.updateMatrixWorld()
    this.#camera.updateMatrixWorld()
    this.#renderer.render(this.#scene, this.#camera)
    const context = this.overlay.getContext('2d')
    if (!context) return
    context.setTransform(this.#ratio, 0, 0, this.#ratio, 0, 0)
    context.clearRect(0, 0, this.#width, this.#height)
    const { part, dimensions, active } = this.#shown
    this.#drawn = part
      ? layoutDimensions(
          dimensions.flatMap((wish) => {
            const side = [wish.line, wish.other].find((line) => line && this.#canBeSeen(part, line))
            if (side) return [{ ...wish, line: side }]
            return active.has(wish.line.parameter ?? '') ? [wish] : []
          }),
          part.box,
          this.#project,
          (text) => {
            setDimensionFont(context, true)
            return context.measureText(text).width
          },
          active,
          { width: this.#width, top: this.#room.top, bottom: this.#height - this.#room.bottom },
        )
      : []
    drawDimensions(context, this.#drawn, this.#look)
    const notes: Note[] = this.#notes.map(({ at, text, pin }) => {
      const seen = at.clone()
      if (pin) seen.applyMatrix4(this.#partGroup.matrixWorld)
      seen.project(this.#camera)
      return { at: { x: ((seen.x + 1) / 2) * this.#width, y: ((1 - seen.y) / 2) * this.#height + (pin ? 0 : 16) }, text, pin }
    })
    drawNotes(context, notes, this.#look, this.#width)
  }

  /** The 3D view and the dimensions in one picture. */
  picture(): HTMLCanvasElement {
    const result = document.createElement('canvas')
    result.width = this.overlay.width
    result.height = this.overlay.height
    const context = result.getContext('2d')!
    this.draw()
    context.drawImage(this.canvas, 0, 0, result.width, result.height)
    context.drawImage(this.overlay, 0, 0)
    return result
  }

  /** Dimensions in the picture, for tests and for descriptions. */
  get drawn(): readonly DrawnDimension[] {
    return this.#drawn
  }

  // ------------------------------------------------------------------ pointing at a dimension

  #at(event: MouseEvent): string | null {
    const area = this.canvas.getBoundingClientRect()
    const x = event.clientX - area.left
    const y = event.clientY - area.top
    const hit = this.#drawn.find(({ label }) => Math.abs(label.x - x) * 2 < label.width && Math.abs(label.y - y) * 2 < label.height)
    return hit?.parameter ?? null
  }

  #move = (event: PointerEvent): void => {
    if (event.buttons) return
    const found = this.#at(event)
    if (found === this.#hovered) return
    this.#hovered = found
    this.canvas.style.cursor = found ? 'pointer' : ''
    this.onPick?.(found, false)
  }

  #leave = (): void => {
    if (this.#hovered) this.onPick?.(null, false)
    this.#hovered = null
  }

  #click = (event: MouseEvent): void => {
    const found = this.#at(event)
    if (found) this.onPick?.(found, true)
  }
}
