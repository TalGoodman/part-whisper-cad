import * as THREE from 'three'
import { t } from '../i18n/text.ts'

/** Sizes from ISO/IEC 7810 (bank card, ID-1) and IEC 60086 (AA battery, LR6), in millimeters. */
export const CARD = { width: 85.6, height: 53.98, thickness: 0.76, corner: 3.18 }
export const BATTERY = { diameter: 14.5, length: 50.5 }

export type SizeObject = 'none' | 'card' | 'battery'

function roundedRect(width: number, height: number, corner: number): THREE.Shape {
  const x = -width / 2
  const y = -height / 2
  const shape = new THREE.Shape()
  shape.moveTo(x + corner, y)
  shape.lineTo(x + width - corner, y)
  shape.absarc(x + width - corner, y + corner, corner, -Math.PI / 2, 0)
  shape.lineTo(x + width, y + height - corner)
  shape.absarc(x + width - corner, y + height - corner, corner, 0, Math.PI / 2)
  shape.lineTo(x + corner, y + height)
  shape.absarc(x + corner, y + height - corner, corner, Math.PI / 2, Math.PI)
  shape.lineTo(x, y + corner)
  shape.absarc(x + corner, y + corner, corner, Math.PI, Math.PI * 1.5)
  return shape
}

const plain = (color: string, metal = 0) =>
  new THREE.MeshStandardMaterial({ color, roughness: metal ? 0.35 : 0.6, metalness: metal })

/** Lies on the mat with its lower side at z = 0 and its middle at x = y = 0. */
export function sizeObject(kind: Exclude<SizeObject, 'none'>): { object: THREE.Group; width: number; depth: number; height: number; label: string } {
  const group = new THREE.Group()
  if (kind === 'card') {
    const body = new THREE.ExtrudeGeometry(roundedRect(CARD.width, CARD.height, CARD.corner), {
      depth: CARD.thickness,
      bevelEnabled: false,
      curveSegments: 8,
    })
    group.add(new THREE.Mesh(body, plain('#31549b')))
    const flat = (width: number, height: number, x: number, y: number, color: string, corner = 0.6) => {
      const mesh = new THREE.Mesh(new THREE.ShapeGeometry(roundedRect(width, height, corner)), plain(color))
      mesh.position.set(x, y, CARD.thickness + 0.05)
      group.add(mesh)
    }
    flat(12, 9.5, -27, 4, '#d8b45a', 1.5)
    for (let i = 0; i < 4; i++) flat(13, 2.6, -28 + i * 16.5, -9, '#cfdaf0')
    flat(34, 2.2, -19, -18, '#9fb4dd')
    return { object: group, width: CARD.width, depth: CARD.height, height: CARD.thickness, label: t('beside.cardName') }
  }
  const radius = BATTERY.diameter / 2
  const part = (r: number, from: number, to: number, color: string, metal = 0) => {
    const geometry = new THREE.CylinderGeometry(r, r, to - from, 40)
    geometry.translate(0, (from + to) / 2 - BATTERY.length / 2, 0)
    group.add(new THREE.Mesh(geometry, plain(color, metal)))
  }
  part(radius, 0.4, 36, '#22282b')
  part(radius, 36, 48.7, '#d98a3d')
  part(radius - 0.6, 0, 0.4, '#c9cdd0', 0.8)
  part(2.75, 48.7, BATTERY.length, '#c9cdd0', 0.8)
  group.rotation.z = -Math.PI / 2
  const holder = new THREE.Group()
  group.position.z = radius
  holder.add(group)
  return { object: holder, width: BATTERY.length, depth: BATTERY.diameter, height: BATTERY.diameter, label: t('beside.batteryName') }
}

/** Distance between two thin lines of the mat, chosen to fit the part. */
export const gridStep = (radius: number): number => (radius < 9 ? 1 : radius > 420 ? 100 : 10)

/** A cutting mat with a measured grid. Every fifth line is stronger. */
export function gridLines(width: number, depth: number, step: number): { thin: THREE.BufferGeometry; strong: THREE.BufferGeometry } {
  const make = (strong: boolean) => {
    const points: number[] = []
    const add = (half: number, other: number, across: boolean) => {
      const count = Math.floor(half / step + 1e-6)
      for (let i = -count; i <= count; i++) {
        if ((i % 5 === 0) !== strong) continue
        if (across) points.push(-other, i * step, 0, other, i * step, 0)
        else points.push(i * step, -other, 0, i * step, other, 0)
      }
    }
    add(width / 2 - step / 2, depth / 2 - step / 2, false)
    add(depth / 2 - step / 2, width / 2 - step / 2, true)
    return new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(points, 3))
  }
  return { thin: make(false), strong: make(true) }
}

export const matShape = (width: number, depth: number, corner: number): THREE.BufferGeometry =>
  new THREE.ShapeGeometry(roundedRect(width, depth, corner), 6)

