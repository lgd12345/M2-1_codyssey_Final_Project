export const MAX_PHOTOS = 3
export const MAX_PHOTO_BYTES = 5 * 1024 * 1024
export const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const TYPE_BY_EXTENSION = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp' }

export function preparePhotos(files) {
  if (files.length > MAX_PHOTOS) throw new Error('사진은 최대 3장까지 첨부할 수 있습니다.')
  return Array.from(files, (file, index) => {
    const mediaType = file.type || TYPE_BY_EXTENSION[file.name.split('.').at(-1).toLowerCase()]
    if (!PHOTO_TYPES.includes(mediaType)) throw new Error('JPG, PNG, WebP 사진만 첨부할 수 있습니다.')
    if (file.size < 1) throw new Error('빈 파일은 첨부할 수 없습니다.')
    return { file, mediaType, slot: index + 1 }
  })
}

const QUALITY = [0.9, 0.84, 0.76, 0.68]
const MAX_CANVAS_SIDE = 4500
const MAX_CANVAS_PIXELS = 20_000_000

async function hasSignature(file, mediaType) {
  const bytes = new Uint8Array(await file.slice(0, 12).arrayBuffer())
  if (mediaType === 'image/jpeg') return bytes[0] === 255 && bytes[1] === 216 && bytes[2] === 255
  if (mediaType === 'image/png') return [137, 80, 78, 71, 13, 10, 26, 10].every((value, index) => bytes[index] === value)
  return String.fromCharCode(...bytes.slice(0, 4)) === 'RIFF' && String.fromCharCode(...bytes.slice(8, 12)) === 'WEBP'
}

async function openImage(file) {
  if (typeof createImageBitmap === 'function') {
    try {
      const image = await createImageBitmap(file)
      return { image, width: image.width, height: image.height, release: () => image.close() }
    } catch { /* fall back for formats the browser handles only in an image element */ }
  }
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    return { image, width: image.naturalWidth, height: image.naturalHeight, release: () => URL.revokeObjectURL(url) }
  } catch (error) {
    URL.revokeObjectURL(url)
    throw error
  }
}

// Do not send a large original to the network. Lower encoding quality before repeatedly resizing,
// preserving small text as long as possible. The server independently validates and strips metadata.
export async function compressPhoto(photo) {
  if (photo.file.size <= MAX_PHOTO_BYTES) return photo
  if (!await hasSignature(photo.file, photo.mediaType)) throw new Error('사진 파일의 형식을 확인해 주세요.')
  let source
  const canvas = document.createElement('canvas')
  const encode = (type, quality) => new Promise(resolve => canvas.toBlob(resolve, type, quality))
  try {
    source = await openImage(photo.file)
    const { image, width, height } = source
    let scale = Math.min(1, MAX_CANVAS_SIDE / Math.max(width, height), Math.sqrt(MAX_CANVAS_PIXELS / (width * height)))
    let type = photo.mediaType === 'image/jpeg' ? 'image/jpeg' : 'image/webp'
    for (let attempt = 0; attempt < 8; attempt += 1) {
      canvas.width = Math.max(1, Math.floor(width * scale))
      canvas.height = Math.max(1, Math.floor(height * scale))
      const context = canvas.getContext('2d')
      if (!context) break
      const draw = () => {
        if (type === 'image/jpeg') {
          context.fillStyle = '#fff'
          context.fillRect(0, 0, canvas.width, canvas.height)
        }
        context.drawImage(image, 0, 0, canvas.width, canvas.height)
      }
      draw()
      for (const quality of QUALITY) {
        let compressed = await encode(type, quality)
        if (type === 'image/webp' && compressed?.type !== type) {
          type = 'image/jpeg'  // Canvas implementations may fall back to PNG instead of WebP.
          draw()
          compressed = await encode(type, quality)
        }
        if (compressed?.type === type && compressed.size > 0 && compressed.size <= MAX_PHOTO_BYTES) {
          return { ...photo, file: compressed, mediaType: type }
        }
      }
      scale *= 0.8
    }
  } catch { /* all decode/encoder failures are actionable at the photo retry screen */ }
  finally {
    source?.release()
    canvas.width = canvas.height = 1
  }
  throw new Error('사진을 자동 압축하지 못했습니다. 다른 사진을 선택하거나 사진 없이 진행해 주세요.')
}

export const photosPath = id => '/service-requests/' + encodeURIComponent(id) + '/photos'
export const photoPath = (id, slot) => photosPath(id) + '/' + encodeURIComponent(slot)
