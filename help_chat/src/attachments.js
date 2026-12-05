export const MAX_ATTACHMENTS = 3;
export const MAX_ATTACHMENT_BYTES = 5 * 1024 * 1024;
export const ALLOWED_IMAGE_TYPES = [
  'image/png',
  'image/jpeg',
  'image/webp',
  'image/gif',
];

/**
 * Read the selected image files as data URLs for the next chat message.
 * Returns the accepted attachments plus the first validation error.
 */
export async function readAttachmentFiles(files, existingCount = 0) {
  let error = '';
  const accepted = [];
  for (const file of files) {
    if (!ALLOWED_IMAGE_TYPES.includes(file.type)) {
      error = 'Nur PNG, JPEG, WebP oder GIF.';
      continue;
    }
    if (file.size > MAX_ATTACHMENT_BYTES) {
      error = 'Jedes Bild darf höchstens 5 MB groß sein.';
      continue;
    }
    if (existingCount + accepted.length >= MAX_ATTACHMENTS) {
      error = 'Maximal 3 Screenshots.';
      break;
    }
    accepted.push(file);
  }

  const attachments = (
    await Promise.all(
      accepted.map(
        (file) =>
          new Promise((resolve) => {
            const reader = new FileReader();
            reader.onload = () =>
              resolve({
                name: file.name,
                content_type: file.type,
                data: reader.result,
              });
            reader.onerror = () => resolve(null);
            reader.readAsDataURL(file);
          }),
      ),
    )
  ).filter(Boolean);

  if (attachments.length < accepted.length) {
    error = 'Ein Bild konnte nicht gelesen werden.';
  }
  return { attachments, error };
}
