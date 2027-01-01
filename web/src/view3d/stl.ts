import { BufferGeometry, EdgesGeometry, Float32BufferAttribute } from 'three'
import { STLLoader } from 'three/addons/loaders/STLLoader.js'
import { boxOf, smoothNormals, type PartShape } from './mesh.ts'

/** Reads an STL file. It has no face names and no edges, so edges are found by their angle. */
export function readStl(data: ArrayBuffer): PartShape {
  const loaded = new STLLoader().parse(data)
  const positions = new Float32Array(loaded.getAttribute('position').array)
  if (positions.length < 36) throw new Error('This file holds no 3D shape.')
  const plain = new BufferGeometry().setAttribute('position', new Float32BufferAttribute(positions, 3))
  const edges = new EdgesGeometry(plain, 28)
  const shape: PartShape = {
    positions,
    normals: smoothNormals(positions),
    faces: new Uint16Array(positions.length / 9),
    faceNames: [''],
    edges: new Float32Array(edges.getAttribute('position').array),
    box: boxOf(positions),
    triangles: positions.length / 9,
  }
  loaded.dispose()
  plain.dispose()
  edges.dispose()
  return shape
}
