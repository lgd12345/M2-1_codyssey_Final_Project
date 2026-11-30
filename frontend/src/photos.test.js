import test from 'node:test'
import assert from 'node:assert/strict'
import { compressPhoto, MAX_PHOTO_BYTES, photoPath, preparePhotos } from './domain/photos.js'

const example = (size, name = 'name.jpg', type = 'image/jpeg') => ({ size, name, type })

test('photo selection accepts large originals and assigns stable retry slots', () => {
  const large = example(MAX_PHOTO_BYTES + 1)
  assert.deepEqual(preparePhotos([large, example(20, 'img.PNG', '')]), [
    { file: large, mediaType: 'image/jpeg', slot: 1 }, { file: example(20, 'img.PNG', ''), mediaType: 'image/png', slot: 2 },
  ])
  assert.throws(() => preparePhotos(Array(4).fill(large)), /최대 3장/)
  assert.throws(() => preparePhotos([example(15, 'a.svg', 'image/svg+xml')]), /JPG/)
  assert.throws(() => preparePhotos([example(0)]), /빈 파일/)
  assert.equal(photoPath('CLM-007', 2), '/service-requests/CLM-007/photos/2')
})

test('compression leaves small originals untouched and rejects a forged large image before decoding', async () => {
  const [photo] = preparePhotos([example(10)])
  assert.equal(await compressPhoto(photo), photo)
  const wrong = new Blob([new Uint8Array(MAX_PHOTO_BYTES + 1)], { type: 'image/jpeg' })
  const [large] = preparePhotos([wrong])
  await assert.rejects(compressPhoto(large), /형식/)
})
