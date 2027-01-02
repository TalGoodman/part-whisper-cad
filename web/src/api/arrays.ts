/** The server sends arrays as base64, little endian. Every supported browser is little endian too. */
export function bytes(base64: string): Uint8Array<ArrayBuffer> {
  const text = atob(base64)
  const data = new Uint8Array(text.length)
  for (let i = 0; i < text.length; i++) data[i] = text.charCodeAt(i)
  return data
}

export const floats = (base64: string) => new Float32Array(bytes(base64).buffer)
export const wholeNumbers = (base64: string) => new Uint32Array(bytes(base64).buffer)
export const shortNumbers = (base64: string) => new Uint16Array(bytes(base64).buffer)

export function toBase64(array: ArrayBufferView): string {
  const data = new Uint8Array(array.buffer, array.byteOffset, array.byteLength)
  let text = ''
  for (let i = 0; i < data.length; i += 8192) text += String.fromCharCode(...data.subarray(i, i + 8192))
  return btoa(text)
}
