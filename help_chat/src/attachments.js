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
 *
 * `t` is the react-i18next translator the widget passes in; without it the
 * returned error is the translation key itself (tests, non-UI callers).
 */
export async function readAttachmentFiles(
  files,
  existingCount = 0,
  t = (key) => key,
) {
  let error = '';
  const accepted = [];
  for (const file of files) {
    if (!ALLOWED_IMAGE_TYPES.includes(file.type)) {
      error = t('validation:attachments.unsupportedType');
      continue;
    }
    if (file.size > MAX_ATTACHMENT_BYTES) {
      error = t('validation:attachments.tooLarge');
      continue;
    }
    if (existingCount + accepted.length >= MAX_ATTACHMENTS) {
      error = t('validation:attachments.tooMany');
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
    error = t('validation:attachments.unreadable');
  }
  return { attachments, error };
}
