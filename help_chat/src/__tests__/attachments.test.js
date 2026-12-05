import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MAX_ATTACHMENT_BYTES, readAttachmentFiles } from '../attachments.js';

class MockFileReader {
  readAsDataURL(file) {
    this.result = `data:${file.type};base64,ZmFrZQ==`;
    this.onload();
  }
}

function image(name = 'shot.png', type = 'image/png') {
  return new File(['x'], name, { type });
}

describe('readAttachmentFiles', () => {
  beforeEach(() => {
    vi.stubGlobal('FileReader', MockFileReader);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('reads images into data-url attachments', async () => {
    const { attachments, error } = await readAttachmentFiles([image()]);

    expect(error).toBe('');
    expect(attachments).toEqual([
      {
        name: 'shot.png',
        content_type: 'image/png',
        data: 'data:image/png;base64,ZmFrZQ==',
      },
    ]);
  });

  it('rejects an unsupported type', async () => {
    const { attachments, error } = await readAttachmentFiles([
      image('notes.txt', 'text/plain'),
    ]);

    expect(attachments).toEqual([]);
    expect(error).toBe('Nur PNG, JPEG, WebP oder GIF.');
  });

  it('rejects an oversized image', async () => {
    const big = image('big.png');
    Object.defineProperty(big, 'size', { value: MAX_ATTACHMENT_BYTES + 1 });

    const { attachments, error } = await readAttachmentFiles([big]);

    expect(attachments).toEqual([]);
    expect(error).toBe('Jedes Bild darf höchstens 5 MB groß sein.');
  });

  it('limits the number of images', async () => {
    const { attachments, error } = await readAttachmentFiles([
      image('1.png'),
      image('2.png'),
      image('3.png'),
      image('4.png'),
    ]);

    expect(attachments).toHaveLength(3);
    expect(error).toBe('Maximal 3 Screenshots.');
  });

  it('respects the existing count', async () => {
    const { attachments, error } = await readAttachmentFiles([image()], 3);

    expect(attachments).toEqual([]);
    expect(error).toBe('Maximal 3 Screenshots.');
  });

  it('reports an image that cannot be read', async () => {
    class FailingFileReader {
      readAsDataURL() {
        this.onerror();
      }
    }
    vi.stubGlobal('FileReader', FailingFileReader);

    const { attachments, error } = await readAttachmentFiles([image()]);

    expect(attachments).toEqual([]);
    expect(error).toBe('Ein Bild konnte nicht gelesen werden.');
  });
});
