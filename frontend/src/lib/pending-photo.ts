// A photo picked on Today travels to Clue in memory only (never storage, logs or the URL).
let pending: File | null = null;

export function setPendingPhoto(file: File) { pending = file; }

export function takePendingPhoto(): File | null {
  const file = pending;
  pending = null;
  return file;
}
