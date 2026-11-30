import { randomFillSync } from 'node:crypto'
import { deflateSync } from 'node:zlib'

const crcTable = Uint32Array.from({ length: 256 }, (_, value) => {
  for (let bit = 0; bit < 8; bit += 1) value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1
  return value
})

function chunk(kind, data) {
  const name = Buffer.from(kind)
  let crc = 0xffffffff
  for (const bytes of [name, data]) {
    for (const byte of bytes) crc = crcTable[(crc ^ byte) & 255] ^ (crc >>> 8)
  }
  const length = Buffer.alloc(4)
  length.writeUInt32BE(data.length)
  const checksum = Buffer.alloc(4)
  checksum.writeUInt32BE((crc ^ 0xffffffff) >>> 0)
  return Buffer.concat([length, name, data, checksum])
}

export function noisyPng(width, height) {
  const rowBytes = 1 + 3 * width
  const pixels = randomFillSync(Buffer.allocUnsafe(height * rowBytes))
  for (let row = 0; row < height; row += 1) pixels[row * rowBytes] = 0  // unfiltered PNG row
  const header = Buffer.alloc(13)
  header.writeUInt32BE(width)
  header.writeUInt32BE(height, 4)
  header[8] = 8
  header[9] = 2  // RGB
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', header),
    chunk('IDAT', deflateSync(pixels, { level: 0 })), chunk('IEND', Buffer.alloc(0))])
}
